# Turns JaCoCo's report into the lines of the submitted code that the tests did not reach.
import re

from app.chunker import class_lines

# mi and ci: instructions that were missed and covered. mb and cb: the same for branches, like the two sides of an if.
# Only numbers get through this pattern. The report comes from a sandbox that ran untrusted code,
# so no text from it may end up in a prompt.
LINE = re.compile(r'<line nr="(\d{1,7})" mi="(\d{1,7})" ci="(\d{1,7})" mb="(\d{1,7})" cb="(\d{1,7})"/>')

# Java adds a constructor to a class that has none, and JaCoCo counts it on the line of the class.
# It has exactly 3 instructions. Nobody wrote it, so nobody has to test it.
HIDDEN_CONSTRUCTOR = 3


def read_report(report: str, code: str) -> dict | None:
    """Counts lines and branches, and lists what was missed. None when nothing was measured."""
    classes = class_lines(code)
    total = {"lines": 0, "lines_covered": 0, "branches": 0, "branches_covered": 0}
    never_ran, half_tested = [], []
    for found in LINE.findall(report):
        line, missed, covered, branches_missed, branches_covered = map(int, found)
        if line in classes and missed == HIDDEN_CONSTRUCTOR and covered == 0:
            continue
        total["lines"] += 1
        total["lines_covered"] += covered > 0
        total["branches"] += branches_missed + branches_covered
        total["branches_covered"] += branches_covered
        if covered == 0:
            never_ran.append(line)
        elif branches_missed:
            half_tested.append(line)
    if not total["lines"]:
        return None
    return total | {"never_ran": never_ran, "half_tested": half_tested}


def score(coverage: dict | None) -> int:
    # A line that runs and a branch that is taken both count as progress.
    return coverage["lines_covered"] + coverage["branches_covered"] if coverage else 0


def has_gaps(coverage: dict | None) -> bool:
    return bool(coverage and (coverage["never_ran"] or coverage["half_tested"]))


def summary(coverage: dict) -> str:
    text = f"{coverage['lines_covered']} of {coverage['lines']} lines"
    if coverage["branches"]:
        text += f" and {coverage['branches_covered']} of {coverage['branches']} branches"
    return text


def list_gaps(coverage: dict, code: str) -> str:
    """The missed lines with their text, because a model is bad at counting lines."""
    source = re.split(r"\r\n|\r|\n", code)
    reasons = dict.fromkeys(coverage["never_ran"], "never runs")
    reasons |= dict.fromkeys(coverage["half_tested"], "runs, but not every outcome of its condition is tested")
    return "\n".join(
        f"line {line} ({reasons[line]}): {source[line - 1].strip()}" for line in sorted(reasons) if line <= len(source)
    )
