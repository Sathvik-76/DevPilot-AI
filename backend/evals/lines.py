# Checks that the review names the right line of a known bug. Makes real, paid Bedrock calls: one per case, no Docker.
# Usage: python -m evals.lines
import json
import re
from pathlib import Path

from app import llm
from app.agents.review import review
from evals.cases import CASES

SHOP = Path(__file__).parent / "shop" / "com" / "shop"
RESULTS = Path(__file__).parent / "results"

# From the run on AWS that showed the problem: the review said line 9.
# The bug is that pack() ignores the answer of reserve(), and only Warehouse shows that there is one.
PACKING = """package com.shop.stock;

/** Prepares parcels. */
public class Packing {
    private final Warehouse warehouse;

    public Packing(Warehouse warehouse) {
        this.warehouse = warehouse;
    }

    /** Takes the pieces out of stock and says how to ship them. Throws IllegalStateException when there are too few. */
    public String pack(String sku, int amount, boolean express) {
        if (amount <= 0) {
            throw new IllegalArgumentException("amount must be positive");
        }
        warehouse.reserve(sku, amount);
        if (express) {
            return amount > 20 ? "express pallet" : "express box";
        }
        if (amount > 20) {
            return "pallet";
        }
        return amount == 1 ? "letter" : "box";
    }
}
"""


def line_of(code: str, piece: str) -> int:
    return code[:code.index(piece)].count("\n") + 1


def first_line(text: str) -> int | None:
    # Real bugs come first in a review, and each issue starts with its line.
    found = re.search(r"\bline\W{0,3}(\d+)", text, re.IGNORECASE)
    return int(found[1]) if found else None


def load_cases() -> list[tuple[str, str, str, set[int]]]:
    """Name, code, related code, and the lines that count as right."""
    cases = [
        (case.name, case.code, "", {line_of(case.code, case.bug)})
        for case in CASES if case.name != "equals_without_hashcode"  # a missing method has no line
    ]
    for name, code, _, right in cases:
        if name == "remove_while_looping":
            right.add(line_of(code, "for (int i"))  # the loop is just as good a place for the fix
    path = "com/shop/stock/Warehouse.java"
    warehouse = (SHOP / "stock" / "Warehouse.java").read_text(encoding="utf-8")
    # The same form that the retrieval agent gives, with a line number of another file in it.
    related = f"// {path} line 1, class Warehouse\n{warehouse}"
    return [*cases, ("packing", PACKING, related, {line_of(PACKING, "warehouse.reserve(")})]


def main():
    rows = []
    for name, code, related, right in load_cases():
        text = review({"task": "review this code", "code": code, "related_code": related})["results"][0]
        said = first_line(text)
        rows.append({"case": name, "said": said, "right": sorted(right), "ok": said in right, "review": text})
        wanted = " or ".join(map(str, sorted(right)))
        print(f"{name:22} {'ok   ' if said in right else 'WRONG'} said line {said}, bug is on line {wanted}", flush=True)
    print(f"\nright line in {sum(row['ok'] for row in rows)} of {len(rows)}")

    RESULTS.mkdir(exist_ok=True)
    file = RESULTS / "lines.json"
    file.write_text(json.dumps({"model": llm.model_for("review"), "cases": rows}, indent=2), encoding="utf-8")
    print(f"saved to {file}")


if __name__ == "__main__":
    main()
