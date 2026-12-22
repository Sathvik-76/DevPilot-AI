from concurrent.futures import ThreadPoolExecutor

from app.sandbox import run_tests
from evals.cases import CASES
from tests.test_sandbox import junit, needs_docker


@needs_docker
def test_every_case_has_a_real_bug():
    # If this fails, the eval case is wrong, not the agent.
    def check(case):
        proof = junit(case.proof)
        return case.name, run_tests(case.code, proof).status, run_tests(case.fixed, proof).status

    with ThreadPoolExecutor(1) as pool:
        results = list(pool.map(check, CASES))
    assert results == [(case.name, "test_failure", "passed") for case in CASES]