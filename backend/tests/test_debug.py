import pytest

from app import llm
from app.agents import debug
from app.sandbox import SandboxResult, run_tests
from tests.test_sandbox import junit, needs_docker

CONFIG = {"configurable": {"thread_id": "1"}}
BUGGY = "public class Calc {\n    static int half(int a) {\n        return a / 0;\n    }\n}"
FIXED = BUGGY.replace("/ 0", "/ 2")
TEST = junit("assertEquals(2, Calc.half(4));")
LOG = "java.lang.ArithmeticException: / by zero\n    at Calc.half(Calc.java:3)"


def reply(**changes):
    return {"cause": "divides by zero", "in_this_file": True, "fixed_code": FIXED, "test_code": TEST} | changes


@pytest.fixture
def run(graph, monkeypatch):
    def start(replies, results=None, **state):
        prompts, replies, results = [], iter(replies), iter(results or [])
        monkeypatch.setattr(llm, "ask", lambda job, system, prompt, **options: prompts.append(prompt) or next(replies))
        fake = lambda code, test, files=(): next(results)
        monkeypatch.setattr(debug, "run_tests", fake if state.pop("fake", True) else run_tests)
        task = {"task": "find the cause", "code": BUGGY, "done": [], "results": [], **state}
        return graph.invoke(task, CONFIG), prompts
    return start


FAILS = SandboxResult("test_failure", "=> java.lang.ArithmeticException: / by zero")
PASSES = SandboxResult("passed", "")


def test_a_fix_is_proven_by_a_test_that_fails_first(run):
    final, _ = run([reply()], [FAILS, PASSES])
    assert final["debug"]["status"] == "proven"
    assert final["debug"]["attempts"] == 1
    assert "-        return a / 0;\n+        return a / 2;" in final["debug"]["diff"]
    assert final["done"] == ["debug"]


@pytest.mark.parametrize("results, status, log", [
    ([PASSES], "not_reproduced", ""),
    ([SandboxResult("test_compile_error", "no such method")], "test_broken", ""),
    ([SandboxResult("test_failure", "=> java.lang.NullPointerException")], "other_error", LOG),
    ([FAILS, SandboxResult("test_failure", "expected 2")], "fix_failed", ""),
    ([FAILS, SandboxResult("code_error", "missing ;")], "fix_failed", ""),
])
def test_tries_again_and_never_calls_it_proven(run, results, status, log):
    final, prompts = run([reply()] * 3, results * 3, error_log=log)
    assert (final["debug"]["status"], len(prompts)) == (status, 3)
    assert "NOT PROVEN" in final["results"][0]
    assert debug.MESSAGES[status] in prompts[1]


def test_second_try_can_succeed(run):
    final, _ = run([reply(), reply()], [PASSES, FAILS, PASSES])
    assert (final["debug"]["status"], final["debug"]["attempts"]) == ("proven", 2)


def test_code_that_does_not_compile_can_be_fixed(run):
    final, _ = run([reply()], [SandboxResult("code_error", "missing ;"), PASSES])
    assert final["debug"]["status"] == "proven"


def test_no_made_up_fix_when_the_cause_is_elsewhere(run):
    final, _ = run([reply(in_this_file=False, fixed_code="", test_code="")])  # no sandbox run at all
    assert (final["debug"]["status"], final["debug"]["diff"]) == ("elsewhere", "")


def test_no_retry_without_a_sandbox(run):
    final, prompts = run([reply()], [SandboxResult("sandbox_error", "")])
    assert (final["debug"]["status"], len(prompts)) == ("sandbox_error", 1)


def test_the_lines_of_the_stack_trace_are_looked_up(run):
    _, prompts = run([reply()], [FAILS, PASSES], error_log=LOG)
    assert "line 3: return a / 0;" in prompts[0]
    assert debug.lines_in_log("at Other.java:3) (Calc.java:99)", BUGGY) == ""


def test_an_error_log_always_starts_the_agent(run):
    final, _ = run([reply()], [FAILS, PASSES], task="say hello", error_log=LOG)
    assert final["plan"] == ["debug"]


def test_test_names_do_not_count_as_the_exception():
    assert debug.exceptions_in("throwsNullPointerException() [X]") == set()
    assert debug.exceptions_in("Caused by: com.shop.pay.PayException: no") == {"com.shop.pay.PayException"}


def test_empty_lines_at_the_top_are_not_a_change():
    assert debug.diff("\n" + BUGGY + "\n", BUGGY) == ""


@needs_docker
def test_with_the_real_sandbox(run):
    final, _ = run([reply()], fake=False, error_log=LOG)
    assert final["debug"]["status"] == "proven"
    assert "ArithmeticException" in final["debug"]["output"]
