# Measures what the extra rounds for missed code are worth. Makes real, paid Bedrock calls: 1 to 5 per case.
# Usage: python -m evals.coverage [--larger] [--only NAME]
import argparse
import json
import re
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from app import llm
from app.coverage import has_gaps, list_gaps, summary
from app.graph import build_graph
from app.sandbox import run_tests
from evals.coverage_cases import CASES, larger_cases

RESULTS = Path(__file__).parent / "results"


def failed(output: str) -> int:
    # The code is correct, so every failing test expects the wrong thing.
    found = re.search(r"(\d+) tests failed", output)
    return int(found.group(1)) if found else 0


def run_case(name: str, code: str) -> dict:
    first = {}
    task = {"task": "write tests", "code": code, "plan": ["test_gen"], "plan_reason": "", "done": [], "results": []}
    graph, config = build_graph(InMemorySaver()), {"configurable": {"thread_id": name}}
    for step in graph.stream(task, config, stream_mode="updates"):
        if "run_in_sandbox" in step:  # the last one is the first version of the tests that compiles
            first = step["run_in_sandbox"]
    state = graph.get_state(config).values
    return {
        "case": name,
        "first": state["first_coverage"], "final": state["coverage"],
        "first_status": first["test_status"], "final_status": state["test_status"],
        "first_wrong_tests": failed(first["test_output"]), "final_wrong_tests": failed(state["test_output"]),
        "extra_rounds": state["more_rounds"], "attempts": state["attempts"],
        "set_aside": state["set_aside"],
        "gaps": list_gaps(state["coverage"], code) if has_gaps(state["coverage"]) else "",
        "test_code": state["test_code"], "test_output": state["test_output"],
    }


def show(coverage: dict | None) -> str:
    return summary(coverage) if coverage else "nothing measured"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--larger", action="store_true", help="use bigger classes from a real library")
    parser.add_argument("--only", help="run one case")
    args = parser.parse_args()
    cases = larger_cases() if args.larger else CASES
    if args.only and args.only not in cases:
        parser.error(f"choose from {', '.join(cases)}")

    run_tests("class WarmUp {}", "class WarmUpTest {}")  # Docker can be slow to start its first container
    rows = []
    for name in [args.only] if args.only else cases:
        row = run_case(name, cases[name])
        rows.append(row)
        for when in ("first", "final"):
            wrong = f"{row[f'{when}_wrong_tests']} wrong tests"
            print(f"{name:14} {when}: {show(row[when])}, {row[f'{when}_status']}, {wrong}")
        print(f"{'':14} {row['attempts']} attempts, {row['extra_rounds']} extra rounds, "
              f"{len(row['set_aside'])} failing extra tests set aside", flush=True)
        if row["gaps"]:
            print(f"{'':14} still missed: {len(row['gaps'].splitlines())} lines")

    if not args.only:
        RESULTS.mkdir(exist_ok=True)
        file = RESULTS / ("coverage_larger.json" if args.larger else "coverage.json")
        file.write_text(json.dumps({"model": llm.model_for("test_gen"), "cases": rows}, indent=2), encoding="utf-8")
        print(f"saved to {file}")


if __name__ == "__main__":
    main()
