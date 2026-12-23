# Measures how often DevPilot's tests catch a known bug. Makes real, paid Bedrock calls.
# Usage: python -m evals.run [--no-review] [--only NAME] [--min-caught N] [--label NAME] [--mocks]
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
from evals.hard_cases import HARD_CASES
from evals.mock_cases import MOCK_CASES

RESULTS = Path(__file__).parent / "results"
ALL_CASES = CASES + HARD_CASES


def score(on_buggy: str, on_fixed: str) -> str:
    # Good tests fail on the buggy code and pass once the bug is fixed.
    outcomes = {
        ("test_failure", "passed"): "caught",
        ("passed", "passed"): "missed",               # the tests never touch the bug
        ("passed", "test_failure"): "protects_bug",   # the tests expect the wrong behaviour
        ("test_failure", "test_failure"): "wrong_test",  # a test fails even on correct code
    }
    return outcomes.get((on_buggy, on_fixed), "did_not_run")


def run_case(case: Case, task: str, plan: list[str]) -> dict:
    # The same graph the API uses. It stops at the approval step, where the tests are ready.
    state = build_graph(InMemorySaver()).invoke(
        # With a fixed plan the supervisor picks nothing. This measures the agents; evals.routing measures the plan.
        {"task": task, "code": case.code, "plan": plan, "plan_reason": "", "done": [], "results": []},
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
    parser.add_argument("--mocks", action="store_true", help="use the cases that need stand-ins for other classes")
    parser.add_argument("--only", choices=[case.name for case in ALL_CASES + MOCK_CASES], help="run one case")
    parser.add_argument("--min-caught", type=int, default=0, help="exit with an error below this number")
    parser.add_argument("--label", help="save to a file with this name, to compare models")
    args = parser.parse_args()

    used = {}  # per job: model, calls and tokens. The tokens are what you pay for.
    real_send = llm.send

    def counted_send(job, model, messages):
        reply = real_send(job, model, messages)
        row = used.setdefault(job, {"model": model.model_id, "calls": 0, "tokens_in": 0, "tokens_out": 0})
        row["calls"] += 1
        row["tokens_in"] += reply.usage_metadata["input_tokens"]
        row["tokens_out"] += reply.usage_metadata["output_tokens"]
        return reply

    llm.send = counted_send

    task = "write tests" if args.no_review else "review this code and write tests"
    plan = ["test_gen"] if args.no_review else ["review", "test_gen"]
    chosen = ALL_CASES + MOCK_CASES if args.only else MOCK_CASES if args.mocks else ALL_CASES
    cases = [case for case in chosen if args.only in (None, case.name)]
    # Docker can be slow to start its first container. Don't let that count against a case.
    run_tests(CASES[0].fixed, "class WarmUp {}")
    rows = []
    for case in cases:
        rows.append(run_case(case, task, plan))
        mocks = "  uses Mockito" if "org.mockito" in rows[-1]["test_code"] else ""
        print(f"{case.name:25} {rows[-1]['outcome']}{mocks}", flush=True)

    counts = Counter(row["outcome"] for row in rows)
    print(f"\ncaught {counts['caught']} of {len(rows)}")
    for job, row in used.items():
        print(f"{job:9} {row['calls']:3} calls {row['tokens_in']:7} tokens in {row['tokens_out']:7} out  {row['model']}")

    if not args.only:
        RESULTS.mkdir(exist_ok=True)
        default = ("mocks_" if args.mocks else "") + ("without_review" if args.no_review else "with_review")
        file = RESULTS / f"{args.label or default}.json"
        file.write_text(json.dumps({"counts": counts, "used": used, "cases": rows}, indent=2), encoding="utf-8")
        print(f"saved to {file}")

    if counts["caught"] < args.min_caught:
        sys.exit(f"FAILED: expected at least {args.min_caught} caught")


if __name__ == "__main__":
    main()
