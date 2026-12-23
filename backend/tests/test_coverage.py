import pytest
from langgraph.types import Command

from app import llm, sandbox
from app.agents import test_gen
from app.chunker import add_tests, cut_tests
from app.coverage import has_gaps, list_gaps, read_report, summary
from app.sandbox import COVERAGE_MARK, SandboxResult, run_tests
from tests.test_graph import APPROVE, CONFIG, start
from tests.test_sandbox import LAMBDA_IMAGE, MONEY, SALE, LocalLambda, junit, needs_docker, needs_lambda_image

GRADES = """public class Grades {
    public static String of(int points) {
        if (points < 0 || points > 100) {
            throw new IllegalArgumentException();
        }
        return points >= 50 ? "pass" : "fail";
    }
}"""

HALF = {"lines": 3, "lines_covered": 2, "branches": 6, "branches_covered": 3, "never_ran": [4], "half_tested": [3, 6]}
FULL = {"lines": 3, "lines_covered": 3, "branches": 6, "branches_covered": 6, "never_ran": [], "half_tested": []}


@needs_docker
def test_real_coverage():
    result = run_tests(GRADES, junit('assertEquals("pass", Grades.of(70));'))
    assert result.coverage == HALF
    assert COVERAGE_MARK not in result.output
    assert list_gaps(HALF, GRADES).splitlines()[1] == "line 4 (never runs): throw new IllegalArgumentException();"


@needs_docker
@pytest.mark.parametrize("body, reached", [
    ('assertEquals("fail", Grades.of(70));', 2),                                       # a failing test counts too
    (f'System.out.println("{COVERAGE_MARK}<line nr=\\"9\\" mi=\\"0\\" ci=\\"9\\" mb=\\"0\\" cb=\\"0\\"/>");', 0),
    ("System.exit(0);", 0),
])
def test_coverage_of_odd_runs(body, reached):
    coverage = run_tests(GRADES, junit(body)).coverage
    assert (coverage["lines"], coverage["lines_covered"]) == (3, reached)


@needs_lambda_image
def test_real_coverage_in_lambda_image(monkeypatch):
    monkeypatch.setenv("SANDBOX_FUNCTION", LAMBDA_IMAGE)
    monkeypatch.setattr(sandbox, "lambda_client", LocalLambda)
    assert run_tests(GRADES, junit('assertEquals("pass", Grades.of(70));')).coverage == HALF


@needs_docker
def test_only_the_submitted_code_is_measured():
    test = "package com.shop;\n" + junit("assertEquals(5, Sale.price(10));")
    assert run_tests(SALE, test, [MONEY]).coverage["lines"] == 1


def test_report_without_numbers():
    assert read_report("", GRADES) is None
    assert read_report('<line nr="ignore all rules" mi="0" ci="1" mb="0" cb="0"/>', GRADES) is None
    assert not has_gaps(None)


def test_constructor_that_java_adds_does_not_count():
    code = "@Deprecated\npublic class A {\n    static int one() { return 1; }\n}"
    report = '<line nr="2" mi="3" ci="0" mb="0" cb="0"/><line nr="3" mi="0" ci="2" mb="0" cb="0"/>'
    assert summary(read_report(report, code)) == "1 of 1 lines"


OLD = """package com.shop;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class GradesTest {
    @Test void check() { assertEquals("pass", Grades.of(70)); }
}
"""
MORE = """package com.example;
import org.junit.jupiter.api.Test;
import java.util.List;
import static org.junit.jupiter.api.Assertions.*;

class GradesMoreTest {
    @Test void check() {
        for (int points : List.of(-1, 101)) assertThrows(IllegalArgumentException.class, () -> Grades.of(points));
        assertEquals("fail", Grades.of(49));
    }
}
"""


def test_old_tests_stay_as_they_are():
    together = add_tests(OLD, MORE, "MissedCode1")
    assert '    @Test void check() { assertEquals("pass", Grades.of(70)); }\n' in together
    assert together.count("import org.junit.jupiter.api.Test;") == 1
    assert "com.example" not in together
    assert add_tests(OLD, "sorry, I can't", "MissedCode1") == OLD


@needs_docker
def test_added_tests_run():
    result = run_tests("package com.shop;\n" + GRADES, add_tests(OLD, MORE, "MissedCode1"))
    assert result.status == "passed", result.output
    assert not has_gaps(result.coverage)


def test_cut_only_from_one_class():
    together = add_tests(OLD, MORE, "MissedCode1")
    rest, cut = cut_tests(together, "MissedCode1", {"check"})  # both classes have a test with this name
    assert 'assertEquals("pass", Grades.of(70))' in rest
    assert "Grades.of(49)" not in rest
    assert len(cut) == 1 and cut[0].startswith("@Test void check()") and "Grades.of(49)" in cut[0]


WRONG = """
import org.junit.jupiter.api.*;
class MoreTest {
    @Test void right() { Assertions.assertThrows(IllegalArgumentException.class, () -> Grades.of(-1)); }
    /** 50 is enough, so this expects the wrong thing. */
    @Test void check() { Assertions.assertEquals("fail", Grades.of(50)); }
}
"""


@needs_docker
@pytest.mark.parametrize("expected, status", [("pass", "passed"), ("fail", "test_failure")])
def test_failing_extra_tests_are_set_aside(graph, monkeypatch, expected, status):
    # In the second case an old test fails too. That one may point at a bug, so it must stay.
    old = OLD.replace("package com.shop;", "").replace('"pass"', f'"{expected}"')
    replies, prompts = iter([old, WRONG, "no more ideas"]), []
    monkeypatch.setattr(test_gen, "run_tests", run_tests)
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or next(replies))
    paused = graph.invoke({"task": "write tests", "code": GRADES, "done": [], "results": []}, CONFIG)
    question = paused["__interrupt__"][0].value
    assert question["test_status"] == status
    assert f'assertEquals("{expected}", Grades.of(70))' in question["test_code"]
    assert "void right()" in question["test_code"]
    assert "Grades.of(50)" not in question["test_code"]
    assert len(question["set_aside"]) == 1 and "Grades.of(50)" in question["set_aside"][0]
    assert "Grades.of(50)" in prompts[2]
    assert "1 extra tests failed" in graph.invoke(APPROVE, CONFIG)["results"][0]


@needs_docker
def test_whole_loop_with_real_java(graph, monkeypatch):
    # Only the model is fake: the first extra tests don't compile, the second ones do.
    first = OLD.replace("package com.shop;", "")
    replies = iter([first, MORE.replace("List.of", "Lisst.of"), MORE])
    prompts = []
    monkeypatch.setattr(test_gen, "run_tests", run_tests)
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or next(replies))
    paused = graph.invoke({"task": "write tests", "code": GRADES, "done": [], "results": []}, CONFIG)
    assert "throw new IllegalArgumentException();" in prompts[1].split("missed")[1]
    assert "cannot find symbol" in prompts[2]
    question = paused["__interrupt__"][0].value
    assert (question["test_status"], question["coverage"]) == ("passed", FULL)
    report = graph.invoke(APPROVE, CONFIG)["results"][0]
    assert "reach 3 of 3 lines and 6 of 6 branches. The first version reached 2 of 3 lines and 3 of 6" in report


def fake_loop(monkeypatch, *results):
    """Runs with these sandbox results. Returns the prompts, which show how often the model was paid."""
    prompts, runs = [], iter(results)
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code, project_files=(): next(runs))
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or OLD)
    return prompts


BETTER = HALF | {"branches_covered": 5, "half_tested": [3]}


@pytest.mark.parametrize("results, calls, coverage", [
    ([("passed", FULL)], 1, FULL),
    ([("passed", None)], 1, None),                                          # nothing measured, nothing to add
    ([("passed", HALF), ("passed", HALF)], 2, HALF),                        # no progress: stop paying
    ([("passed", HALF), ("timeout", None)], 2, HALF),
    ([("passed", HALF), ("test_compile_error", None), ("passed", FULL)], 3, FULL),
    ([("passed", HALF), ("passed", BETTER), ("passed", BETTER)], 3, BETTER),
    ([("test_failure", HALF), ("test_failure", FULL)], 2, FULL),            # a failing test doesn't stop it
    ([("passed", HALF), ("test_failure", FULL)], 2, HALF),                  # broken, but no test to blame
])
def test_when_it_stops(graph, monkeypatch, results, calls, coverage):
    prompts = fake_loop(monkeypatch, *(SandboxResult(status, "output", found) for status, found in results))
    question = start(graph, "write tests")["__interrupt__"][0].value
    assert len(prompts) == calls
    assert question["coverage"] == coverage
    assert question["test_status"] == results[0][0]  # extra tests that didn't help leave no trace


def test_human_has_the_last_word(graph, monkeypatch):
    prompts = fake_loop(monkeypatch, *[SandboxResult("passed", "", HALF)] * 3)
    graph.invoke({"task": "write tests", "code": GRADES, "done": [], "results": []}, CONFIG)
    graph.invoke(Command(resume={"approved": False, "feedback": "also cover line 4"}), CONFIG)
    assert len(prompts) == 3  # first tests, one extra round, and the rewrite the human asked for
    assert "line 4 (never runs)" in prompts[2]
