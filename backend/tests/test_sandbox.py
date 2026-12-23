import io
import json
import os
import subprocess

import pytest

import app.sandbox as sandbox
from app.sandbox import class_name, run_tests
from sandbox.lambda_handler import handler

GOOD = "public class Calc { public static int add(int a, int b) { return a + b; } }"


def junit(body):
    return f"""
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class CalcTest {{ @Test void check() throws Exception {{ {body} }} }}
"""


def docker_ready(image=sandbox.IMAGE):
    try:
        return subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


needs_docker = pytest.mark.skipif(not os.getenv("CI") and not docker_ready(), reason="devpilot-sandbox image not built")


# Built from sandbox/Dockerfile.lambda. GitHub always builds it; on your machine it's optional.
LAMBDA_IMAGE = "devpilot-sandbox-lambda"
needs_lambda_image = pytest.mark.skipif(
    not os.getenv("CI") and not docker_ready(LAMBDA_IMAGE), reason=f"{LAMBDA_IMAGE} image not built")


def test_class_name():
    assert class_name("public final class Foo {}") == "Foo"
    assert class_name("class Helper {} public class Foo {}") == "Foo"


CASES = pytest.mark.parametrize("code, body, status", [
    (GOOD, "assertEquals(3, Calc.add(1, 2));", "passed"),
    (GOOD, """var two = org.mockito.Mockito.mock(java.util.function.IntSupplier.class);
        org.mockito.Mockito.when(two.getAsInt()).thenReturn(2); assertEquals(3, Calc.add(1, two.getAsInt()));
        org.mockito.Mockito.verify(two).getAsInt();""", "passed"),
    (GOOD, "org.mockito.Mockito.verify(org.mockito.Mockito.mock(Runnable.class)).run();", "test_failure"),
    (GOOD.replace("+", "-"), "assertEquals(3, Calc.add(1, 2));", "test_failure"),
    (GOOD, "assertEquals(3, Calc.sum(1, 2));", "test_compile_error"),
    (GOOD, "System.exit(0);", "test_failure"),
    ("public int add() { return 1 }", "", "code_error"),
])


@needs_docker
@CASES
def test_status(code, body, status):
    assert run_tests(code, junit(body)).status == status


@needs_docker
def test_no_network():
    result = run_tests(GOOD, junit('new java.net.Socket("1.1.1.1", 443);'))
    assert result.status == "test_failure"
    assert "unreachable" in result.output.lower()


@needs_docker
def test_endless_loop_is_stopped(monkeypatch):
    monkeypatch.setattr(sandbox, "TIMEOUT_SECONDS", 8)
    assert run_tests(GOOD, junit("while (true) {}")).status == "timeout"
    running = subprocess.run(["docker", "ps", "-q", "--filter", f"ancestor={sandbox.IMAGE}"], capture_output=True, text=True)
    assert running.stdout == ""


MONEY = "package com.shop; public class Money { public static int half(int cents) { return cents / 2; } }"
SALE = "package com.shop; public class Sale { public static int price(int cents) { return Money.half(cents); } }"


@needs_docker
@pytest.mark.parametrize("files, status", [
    ([MONEY], "passed"),
    ([], "code_error"),
    ([MONEY, "package com.shop; class Unused { broken"], "passed"),  # not used, so not compiled
    ([MONEY, SALE.replace("Money.half(cents)", "0")], "passed"),     # the submitted code wins over the stored one
])
def test_code_can_use_its_project(files, status):
    test = "package com.shop;\n" + junit("assertEquals(5, Sale.price(10));")
    assert run_tests(SALE, test, files).status == status


GATEWAY = "public class Shop { private final Gate gate; public Shop(Gate gate) { this.gate = gate; } " \
          "public boolean buy() { return gate.pay(5); } } interface Gate { boolean pay(int cents); }"
ANNOTATIONS = """
import org.junit.jupiter.api.*; import org.mockito.*; import static org.mockito.Mockito.*;
@org.junit.jupiter.api.extension.ExtendWith(org.mockito.junit.jupiter.MockitoExtension.class)
class ShopTest {
    @Mock Gate gate; @InjectMocks Shop shop;
    @Test void buys() { when(gate.pay(5)).thenReturn(true); Assertions.assertTrue(shop.buy()); }
}
"""


@needs_docker
def test_mocks_and_coverage_work_together():
    # Both change classes while Java loads them. The prompt advises against annotations, but models like them.
    result = run_tests(GATEWAY, ANNOTATIONS)
    assert result.status == "passed", result.output
    assert result.coverage["lines_covered"] == result.coverage["lines"] == 1


class FakeLambda:
    def __init__(self, answer, **extra):
        self.answer, self.extra, self.calls = answer, extra, []

    def invoke(self, **request):
        self.calls.append(request)
        return {"Payload": io.BytesIO(json.dumps(self.answer).encode()), **self.extra}


@pytest.mark.parametrize("fake, status", [
    (FakeLambda({"exit_code": 0, "output": "ok"}), "passed"),
    (FakeLambda({"exit_code": 12, "output": "1 tests failed"}), "test_failure"),
    (FakeLambda({"exit_code": None, "output": ""}), "timeout"),
    (FakeLambda({"exit_code": 137, "output": ""}), "sandbox_error"),
    (FakeLambda({"errorMessage": "out of memory"}, FunctionError="Unhandled"), "sandbox_error"),
])
def test_lambda_answers(monkeypatch, fake, status):
    monkeypatch.setenv("SANDBOX_FUNCTION", "devpilot-sandbox")
    monkeypatch.setattr(sandbox, "lambda_client", lambda: fake)
    assert run_tests(GOOD, junit("")).status == status


def test_lambda_gets_every_file(monkeypatch):
    fake = FakeLambda({"exit_code": 0, "output": ""})
    monkeypatch.setenv("SANDBOX_FUNCTION", "devpilot-sandbox")
    monkeypatch.setattr(sandbox, "lambda_client", lambda: fake)
    run_tests(GOOD, junit(""), [MONEY])
    assert set(json.loads(fake.calls[0]["Payload"])["files"]) == {
        "main/Calc.java", "test/CalcTest.java", "project/com/shop/Money.java"}


def test_lambda_client_uses_its_own_region(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("SANDBOX_REGION", "ap-south-1")
    assert sandbox.lambda_client().meta.region_name == "ap-south-1"


def test_lambda_handler():
    def run(script, timeout=10):
        return handler({"script": script, "files": {"main/A.java": "class A {}"}, "timeout": timeout}, None)

    assert run("cat $SRC/main/A.java; exit 11") == {"exit_code": 11, "output": "class A {}"}
    assert run("sleep 30 & sleep 30", timeout=1)["exit_code"] is None


def test_lambda_handler_hides_credentials(monkeypatch):
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    assert "secret" not in handler({"script": "env", "files": {}, "timeout": 10}, None)["output"]


def in_lambda_image(python, stdin):
    # Read-only except /tmp, no network and not root, like the real thing.
    command = ["docker", "run", "--rm", "-i", "--network", "none", "--read-only", "--tmpfs", "/tmp:mode=1777",
               "--user", "1000", "-e", "AWS_LAMBDA_FUNCTION_NAME=test", "--entrypoint", "python3", LAMBDA_IMAGE]
    code = "import json, sys; from lambda_handler import handler; " + python
    done = subprocess.run([*command, "-c", code], input=stdin, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


class LocalLambda:
    """Runs the real image and handler, without AWS."""
    def invoke(self, FunctionName, Payload):
        answer = in_lambda_image("print(json.dumps(handler(json.load(sys.stdin), None)))", Payload)
        return {"Payload": io.BytesIO(answer.encode())}


LEAVE_THINGS = """
(sh -c 'sleep 4242 & sleep 4242' > /dev/null 2>&1 &)
echo x > /tmp/file; mkdir -p /tmp/folder/inside; ln -s /etc /tmp/link
mkdir -p /tmp/locked/inside; chmod 000 /tmp/locked
sleep 0.5
"""
LOOK_AROUND = """
for name in file folder link locked; do [ -e /tmp/$name ] && echo $name; done
for process in /proc/[0-9]*; do
  case "$(tr '\\0' ' ' < $process/cmdline)" in *"sleep 4242 ") echo process;; esac
done
true
"""


@needs_lambda_image
def test_nothing_survives_a_run():
    # Lambda can use one machine for two runs, and the first may try to stay around.
    runs = [{"script": script, "files": {}, "timeout": 10} for script in (LEAVE_THINGS + LOOK_AROUND, LOOK_AROUND)]
    answers = in_lambda_image("print(json.dumps([handler(run, None) for run in json.load(sys.stdin)]))", json.dumps(runs))
    first, second = json.loads(answers)
    assert set(first["output"].split()) == {"file", "folder", "link", "locked", "process"}  # so the check itself works
    assert second["output"] == ""


@needs_lambda_image
@CASES
def test_status_in_lambda_image(monkeypatch, code, body, status):
    monkeypatch.setenv("SANDBOX_FUNCTION", LAMBDA_IMAGE)
    monkeypatch.setattr(sandbox, "lambda_client", LocalLambda)
    result = run_tests(code, junit(body))
    assert result.status == status, result.output
