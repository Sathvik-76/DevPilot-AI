# Reads what a review calls a real bug, with plain code instead of another model.
import re

from app.chunker import METHODS, parse, walk
from evals.cases import Case

HEADING = re.compile(r"\W*(real bugs?|risky|style|tests?)\b[\w\s()]*\W*$", re.IGNORECASE)
ISSUE = re.compile(r"\W*(?:\d+[.)])?\W*lines?\W{0,3}(\d+)", re.IGNORECASE)
NOTHING = re.compile(r"\W*(?:none|no|nothing|not)\b", re.IGNORECASE)


def real_bugs(review: str) -> list[int] | None:
    """The line of every issue listed as a real bug. None when the review has another form than we can read."""
    text = re.sub(r"```.*?(```|\Z)", "", review, flags=re.DOTALL)
    section, found = None, []
    for line in text.split("\n"):
        heading = HEADING.match(line)
        if heading:
            section = heading[1].lower()
            if section.startswith("real"):
                found.append("")
        elif section and section.startswith("real"):
            found[-1] += line + "\n"
    if not found:
        return [] if re.search(r"\bno real bugs\b", text, re.IGNORECASE) else None
    issues = [int(match[1]) for line in found[0].split("\n") if (match := ISSUE.match(line))]
    if not issues and found[0].strip() and not NOTHING.match(found[0].strip()):
        return None
    return issues


def right_lines(case: Case) -> set[int]:
    """The lines of the method with the bug. A review rarely names the exact line when a fix needs several."""
    lines = len(case.code.split("\n"))
    if case.name == "equals_without_hashcode":  # the bug is a missing method, so any line can be meant
        return set(range(1, lines + 1))
    at = len(case.code[:case.code.index(case.bug)].encode())
    method = next(n for n in walk(parse(case.code)) if n.type in METHODS and n.start_byte <= at < n.end_byte)
    comment = method.prev_named_sibling
    start = comment if comment and comment.type == "block_comment" else method
    return set(range(start.start_point[0] + 1, method.end_point[0] + 2))
