# Measures whether the search finds the code a reviewer needs, for each way of searching.
# Makes about 60 embedding calls the first time and 10 after that. Needs Postgres and AWS.
# Usage: python -m evals.retrieval [--min-recall 0.8]
import argparse
import json
import sys
from pathlib import Path

from app import code_index
from evals.retrieval_cases import CASES

PROJECT = "eval-shop"
SHOP = Path(__file__).parent / "shop"
RESULTS = Path(__file__).parent / "results"
TOP = 5  # what the retrieval agent uses


def shop_files() -> dict[str, str]:
    return {path.relative_to(SHOP).as_posix(): path.read_text(encoding="utf-8") for path in sorted(SHOP.rglob("*.java"))}


def label(chunk: dict) -> str:
    return chunk["class_name"] if chunk["kind"] == "class" else f"{chunk['class_name']}.{chunk['name']}"


def score(found: list[str], expected: set[str]) -> tuple[float, float]:
    # Recall: how much of what we need is in the top 5. Reciprocal rank: how high the first hit is.
    recall = len(expected & set(found[:TOP])) / len(expected)
    first = next((rank for rank, name in enumerate(found, start=1) if name in expected), None)
    return recall, 1 / first if first else 0.0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-recall", type=float, default=0, help="exit with an error if both together score lower")
    args = parser.parse_args()

    code_index.setup()
    print(code_index.index_project(PROJECT, shop_files()), "\n")
    print(f"{'recall in the top ' + str(TOP):28} {'names':>8} {'meaning':>8} {'both':>8}")

    rows = []
    with code_index.connect() as conn:
        for case in CASES:
            names = code_index.by_name(conn, PROJECT, case.code)
            meaning = code_index.by_meaning(conn, PROJECT, case.code)
            row = {"case": case.name, "expected": sorted(case.expected)}
            for mode, chunks in (("names", names), ("meaning", meaning), ("both", code_index.merge(names, meaning))):
                found = [label(chunk) for chunk in chunks]
                recall, reciprocal_rank = score(found, case.expected)
                row[mode] = {"recall": recall, "reciprocal_rank": reciprocal_rank, "found": found[:TOP]}
            rows.append(row)
            print(f"{case.name:28} " + " ".join(f"{row[mode]['recall']:8.2f}" for mode in ("names", "meaning", "both")))

    averages = {
        metric: {mode: sum(row[mode][metric] for row in rows) / len(rows) for mode in ("names", "meaning", "both")}
        for metric in ("recall", "reciprocal_rank")
    }
    for metric, values in averages.items():
        print(f"{'average ' + metric:28} " + " ".join(f"{value:8.2f}" for value in values.values()))

    RESULTS.mkdir(exist_ok=True)
    file = RESULTS / "retrieval.json"
    file.write_text(json.dumps({"averages": averages, "cases": rows}, indent=2), encoding="utf-8")
    print(f"saved to {file}")

    if averages["recall"]["both"] < args.min_recall:
        sys.exit(f"FAILED: expected a recall of at least {args.min_recall}")


if __name__ == "__main__":
    main()
