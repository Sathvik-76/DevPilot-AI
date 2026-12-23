# Measures how often the supervisor picks exactly the right agents, next to the keyword rules it replaced.
# Makes one small, paid Bedrock call per case.
# Usage: python -m evals.routing [--min-correct N]
import argparse
import json
import sys
from pathlib import Path

from app import llm
from app.agents.supervisor import pick_agents
from evals.routing_cases import CASES

RESULTS = Path(__file__).parent / "results"


def by_keywords(task: str) -> set[str]:
    # The old supervisor, kept here to compare with. The words for debug and docs were added later, in the same style.
    task = task.lower()
    wanted = set()
    if "review" in task or "bug" in task:
        wanted.add("review")
    if "test" in task:
        wanted.add("test_gen")
    if "error" in task or "exception" in task or "debug" in task:
        wanted.add("debug")
    if "document" in task or "javadoc" in task:
        wanted.add("docs")
    return wanted


def names(agents: set[str]) -> str:
    return "+".join(sorted(agents)) or "none"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-correct", type=int, default=0, help="exit with an error below this number")
    args = parser.parse_args()

    model = llm.model_for("supervisor")
    print(f"model: {model}\n\n{'task':58} {'expected':20} {'keywords':20} model")
    rows = []
    for task, expected in CASES:
        keywords, answer = by_keywords(task), pick_agents(task)
        picked = set(answer["agents"])
        rows.append({
            "task": task, "expected": names(expected), "keywords": names(keywords), "model": names(picked),
            "reason": answer["reason"],
        })
        marks = [names(found) + ("" if found == expected else " X") for found in (keywords, picked)]
        print(f"{task:58} {names(expected):20} {marks[0]:20} {marks[1]}", flush=True)
        if picked != expected:
            print(f"    its reason: {answer['reason']}")

    correct = {way: sum(row[way] == row["expected"] for row in rows) for way in ("keywords", "model")}
    print(f"\ncorrect of {len(rows)}: keywords {correct['keywords']}, model {correct['model']}")

    RESULTS.mkdir(exist_ok=True)
    file = RESULTS / "routing.json"
    text = json.dumps({"model": model, "correct": correct, "cases": rows}, indent=2, ensure_ascii=False)
    file.write_text(text, encoding="utf-8")
    print(f"saved to {file}")

    if correct["model"] < args.min_correct:
        sys.exit(f"FAILED: expected at least {args.min_correct} correct")


if __name__ == "__main__":
    main()
