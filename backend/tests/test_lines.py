import pytest

from evals.lines import first_line, load_cases


@pytest.mark.parametrize("text, line", [
    ("## Real Bugs\n\n**Line 16: ignores the answer**\nLine 3 is fine", 16),
    ("1. **Line 8-9: skips items**", 8),
    ("Line: 5 is wrong", 5),
    ("The baseline 7 is fine", None),
    ("No bugs found", None),
])
def test_first_line(text, line):
    assert first_line(text) == line


def test_the_right_lines_hold_the_bug():
    right = {name: lines for name, _, _, lines in load_cases()}
    assert len(right) == 12
    assert right["packing"] == {16}
    assert right["string_equality"] == {5}  # the code of these cases starts with an empty line
    assert right["remove_while_looping"] == {9, 10}
