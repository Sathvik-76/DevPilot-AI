# Measures how often DevPilot's tests catch a known bug. Makes real, paid Bedrock calls.
# Usage: python -m evals.run [--no-review] [--only NAME] [--min-caught N]
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from app import llm
from app.graph import build_graph
from app.sandbox import run_tests
from evals.cases import CASES, Case

RESULTS = Path(__file__).parent / "results"


def score(on_buggy: str, on_fixed: str) -> str:
    # Good tests fail on the buggy code and pass once the bug is fixed.
    outcomes = {
        ("test_failure", "passed"): "caught",
        ("passed", "passed"): "missed",               # the tests never touch the bug
        ("passed", "test_failure"): "protects_bug",   # the tests expect the wrong behaviour
        ("test_failure", "test_failure"): "wrong_test",  # a test fails even on correct code
    }
    return outcomes.get((on_buggy, on_fixed), "did_not_run")


def run_case(case: Case, task: str) -> dict:
    # The same graph the API uses. It stops at the approval step, where the tests are ready.
    state = build_graph(InMemorySaver()).invoke(
        {"task": task, "code": case.code, "done": [], "results": []},
        {"configurable": {"thread_id": case.name}},
    )
    on_buggy = state["test_status"]
    on_fixed = "not_run"
    if on_buggy in ("passed", "test_failure"):
        on_fixed = run_tests(case.fixed, state["test_code"]).status
    return {
        "case": case.name,
        "outcome": score(on_buggy, on_fixed),
        "on_buggy": on_buggy,
        "on_fixed": on_fixed,
        "attempts": state["attempts"],
        "review": state["results"],
        "test_code": state["test_code"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-review", action="store_true", help="write tests without review findings")
    parser.add_argument("--only", choices=[case.name for case in CASES], help="run one case")
    parser.add_argument("--min-caught", type=int, default=0, help="exit with an error below this number")
    args = parser.parse_args()

    calls = 0
    real_ask = llm.ask

    def counted_ask(*ask_args, **kwargs):
        nonlocal calls
        calls += 1
        return real_ask(*ask_args, **kwargs)

    llm.ask = counted_ask

    task = "write tests" if args.no_review else "review this code and write tests"
    cases = [case for case in CASES if args.only in (None, case.name)]
    # Docker can be slow to start its first container. Don't let that count against a case.
    run_tests(CASES[0].fixed, "class WarmUp {}")
    rows = []
    for case in cases:
        rows.append(run_case(case, task))
        print(f"{case.name:25} {rows[-1]['outcome']}", flush=True)

    counts = Counter(row["outcome"] for row in rows)
    print(f"\ncaught {counts['caught']} of {len(rows)}, {calls} Bedrock calls")

    if not args.only:
        RESULTS.mkdir(exist_ok=True)
        file = RESULTS / ("without_review.json" if args.no_review else "with_review.json")
        file.write_text(json.dumps({"counts": counts, "cases": rows}, indent=2), encoding="utf-8")
        print(f"saved to {file}")

    if counts["caught"] < args.min_caught:
        sys.exit(f"FAILED: expected at least {args.min_caught} caught")


if __name__ == "__main__":
    main()