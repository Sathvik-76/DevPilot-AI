import os
import subprocess

import pytest

import app.sandbox as sandbox
from app.sandbox import class_name, run_tests

GOOD = "public class Calc { public static int add(int a, int b) { return a + b; } }"


def junit(body):
    return f"""
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class CalcTest {{ @Test void check() throws Exception {{ {body} }} }}
"""


def docker_ready():
    try:
        return subprocess.run(["docker", "image", "inspect", sandbox.IMAGE], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


needs_docker = pytest.mark.skipif(not os.getenv("CI") and not docker_ready(), reason="devpilot-sandbox image not built")


def test_class_name():
    assert class_name("public final class Foo {}") == "Foo"
    assert class_name("class Helper {} public class Foo {}") == "Foo"


@needs_docker
@pytest.mark.parametrize("code, body, status", [
    (GOOD, "assertEquals(3, Calc.add(1, 2));", "passed"),
    (GOOD.replace("+", "-"), "assertEquals(3, Calc.add(1, 2));", "test_failure"),
    (GOOD, "assertEquals(3, Calc.sum(1, 2));", "test_compile_error"),
    (GOOD, "System.exit(0);", "test_failure"),
    ("public int add() { return 1 }", "", "code_error"),
])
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
