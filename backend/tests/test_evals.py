import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app import llm
from app.sandbox import SandboxResult, run_tests
from evals import run
from evals.cases import CASES
from evals.hard_cases import HARD_CASES
from evals.debug import error_log
from evals.debug_cases import DEBUG_CASES
from evals.mock_cases import MOCK_CASES
from tests.test_sandbox import junit, needs_docker


@needs_docker
def test_every_case_has_a_real_bug():
    cases = CASES + HARD_CASES + MOCK_CASES + [case for case in DEBUG_CASES if case.bug]
    # If this fails, the eval case is wrong, not the agent.
    def check(case):
        proof = junit(case.proof)
        return case.name, run_tests(case.code, proof).status, run_tests(case.fixed, proof).status
    # Docker can be slow to start its first container. Don't let that count against a case.
    run_tests(CASES[0].fixed, "class WarmUp {}")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(check, cases))
    assert results == [(case.name, "test_failure", "passed") for case in cases]


@pytest.mark.parametrize("on_buggy, on_fixed, outcome", [
    ("test_failure", "passed", "caught"),
    ("passed", "passed", "missed"),
    ("passed", "test_failure", "protects_bug"),
    ("test_failure", "test_failure", "wrong_test"),
    ("test_compile_error", "not_run", "did_not_run"),
])
def test_score(on_buggy, on_fixed, outcome):
    assert run.score(on_buggy, on_fixed) == outcome


@needs_docker
def test_error_logs_name_the_exception_and_the_line():
    logs = {case.name: error_log(case) for case in DEBUG_CASES if case.trigger}
    assert logs["list_never_created"].startswith("java.lang.NullPointerException")
    assert "(Parcel.java:23)" in logs["list_never_created"]
    assert logs["ring_buffer"].startswith("java.lang.ArrayIndexOutOfBoundsException")
    assert "(Readings.java:13)" in logs["ring_buffer"]
    assert logs["remove_in_for_each"].startswith("java.util.ConcurrentModificationException")
    assert "StackOverflowError" in logs["endless_recursion"]


def test_too_few_caught_fails_the_run(monkeypatch, tmp_path):
    # The fake sandbox says "passed" for everything, so every bug counts as missed.
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setattr(llm, "send", llm.send)  # main() wraps llm.send; this undoes it afterwards
    monkeypatch.setattr(run, "run_tests", lambda code, test_code, project_files=(): SandboxResult("passed", ""))
    monkeypatch.setattr(sys, "argv", ["run", "--min-caught", "1"])
    with pytest.raises(SystemExit, match="FAILED"):
        run.main()
    assert f'"missed": {len(CASES + HARD_CASES)}' in (tmp_path / "with_review.json").read_text()


def test_evals_measure_the_model_that_runs_on_aws():
    # Otherwise a new model could go live while the evals keep testing the old one.
    root = Path(__file__).parents[2]
    texts = [(root / file).read_text(encoding="utf-8") for file in ("infra/app/main.tf", ".github/workflows/evals.yml")]
    on_aws, in_evals = (dict(re.findall(r'(\w*MODEL_ID)\s*[=:]\s*"?([\w.:-]+)', text)) for text in texts)
    assert on_aws == in_evals != {}
