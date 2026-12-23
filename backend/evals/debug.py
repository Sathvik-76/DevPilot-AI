# Measures whether the debugging agent finds the cause of a reported problem. Makes real, paid Bedrock calls:
# 1 to 3 per case. Hidden checks, which the agent never sees, decide whether its fix is right.
# Usage: python -m evals.debug [--only NAME]
import argparse
import json
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from app import llm
from app.graph import build_graph
from app.sandbox import run_tests
from evals.debug_cases import DEBUG_CASES, DebugCase

RESULTS = Path(__file__).parent / "results"

CHECK = """
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class HiddenTest {{ @Test void check() throws Exception {{ {body} }} }}
"""


def error_log(case: DebugCase) -> str:
    """A real error message with its stack trace, made by running the code."""
    if not case.trigger:
        return case.log
    output = run_tests(case.code, CHECK.format(body=case.trigger)).output
    return output.split("=> ")[1].split("\n\n")[0]


def judge(status: str, case: DebugCase, fixed_code: str) -> str:
    if not case.bug:
        return "right" if status == "elsewhere" else "wrong"
    if not fixed_code:
        return "wrong"
    return "right" if run_tests(fixed_code, CHECK.format(body=case.proof)).status == "passed" else "wrong"


def run_case(case: DebugCase) -> dict:
    log = error_log(case)
    state = build_graph(InMemorySaver()).invoke(
        {
            "task": case.task, "code": case.code, "error_log": log,
            "plan": ["debug"], "plan_reason": "", "done": [], "results": [],
        },
        {"configurable": {"thread_id": case.name}},
    )
    found = state["debug"]
    return {"case": case.name, "error_log": log, "outcome": judge(found["status"], case, found["fixed_code"]), **found}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=[case.name for case in DEBUG_CASES], help="run one case")
    args = parser.parse_args()

    run_tests("class WarmUp {}", "class WarmUpTest {}")  # Docker can be slow to start its first container
    rows = []
    for case in DEBUG_CASES:
        if args.only in (None, case.name):
            row = run_case(case)
            rows.append(row)
            print(f"{case.name:24} {row['outcome']:6} it says: {row['status']}, attempts: {row['attempts']}", flush=True)

    right = sum(row["outcome"] == "right" for row in rows)
    # The number that matters most: a wrong fix that the user is told to trust.
    fooled = sum(row["outcome"] == "wrong" and row["status"] == "proven" for row in rows)
    print(f"\nright {right} of {len(rows)}, wrong but called proven: {fooled}")
    if not args.only:
        RESULTS.mkdir(exist_ok=True)
        file = RESULTS / "debug.json"
        result = {"model": llm.model_for("debug"), "right": right, "wrong_but_proven": fooled, "cases": rows}
        file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"saved to {file}")


if __name__ == "__main__":
    main()
