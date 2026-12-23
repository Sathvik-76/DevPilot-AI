import json
import sys

import pytest
from langchain_core.messages import AIMessage

from app import llm
from evals import compare, one_prompt
from evals.cases import CASES
from evals.hard_cases import HARD_CASES
from evals.reviews import real_bugs, right_lines
from tests.test_sandbox import needs_docker

BOUNDARY = next(case for case in CASES if case.name == "boundary")

REVIEW = """# Code Review

## Real Bugs

**Line 4: Wrong boundary**
```java
return euros > 50; // Line 9 in a quote doesn't count
```
Line numbers in the middle of a sentence, such as line 7, don't count either.

1. **Lines 6-7: Another one**

## Risky Code

**Line 3: No check for negative amounts**
"""


@pytest.mark.parametrize("review, lines", [
    (REVIEW, [4, 6]),
    ("## Real bugs\n\nNone.\n\n## Risky code\n- Line 3: no check", []),
    ("**Real Bugs**\n\nNo real bugs found.\n\n**Style**\nLine 1: no Javadoc", []),
    ("No real bugs. The code keeps its promises.", []),
    ("## Real Bugs\n\nThe class has no hashCode.\n", None),  # an issue without a line: a human has to read it
    ("Looks good to me!", None),
])
def test_real_bugs(review, lines):
    assert real_bugs(review) == lines


def test_reads_every_saved_review():
    # Real answers of Haiku 4.5. Each of these files has a bug, and the review found it every time.
    saved = json.loads((compare.FILE.parent / "haiku_tests.json").read_text(encoding="utf-8"))
    assert all(real_bugs(row["review"][0]) for row in saved["cases"])


@pytest.mark.parametrize("case", HARD_CASES, ids=lambda case: case.name)
def test_right_lines_are_one_method(case):
    lines = right_lines(case)
    first = case.code[:case.code.index(case.bug)].count("\n") + 1
    assert first in lines
    assert len(lines) < len(case.code.split("\n")) - 5


def test_one_prompt_answer_is_split():
    tests = "class ShippingTest {\n    @Test void free() {}\n}\n"
    review, found = one_prompt.split(f"{REVIEW}\n## Tests\n\n```java\n{tests}```", BOUNDARY.code)
    assert found == tests
    assert review.strip() == REVIEW.strip()
    assert one_prompt.split(f"{REVIEW}\n```java\n{tests}", BOUNDARY.code)[1] == tests  # cut off at the end
    assert one_prompt.split(REVIEW, BOUNDARY.code) == (REVIEW, "")                     # no tests at all


GOOD_TESTS = """```java
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
class ShippingTest {
    @Test void atLimit() { assertTrue(Shipping.isFree(50)); }
    @Test void below() { assertFalse(Shipping.isFree(49)); }
}
```"""


def reply(text):
    used = {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200}
    return AIMessage(text, usage_metadata=used, response_metadata={"stopReason": "end_turn"})


REAL_ASK = llm.ask


@pytest.fixture
def real_ask(monkeypatch):
    # conftest replaces llm.ask for the graph tests. Here the real one runs, on top of a fake Bedrock.
    monkeypatch.setattr(llm, "ask", REAL_ASK)
    monkeypatch.setenv("BEDROCK_MODEL_ID", "global.anthropic.claude-haiku-4-5-20251001-v1:0")


@needs_docker
def test_whole_comparison(monkeypatch, tmp_path, real_ask):
    # One prompt first writes tests that don't compile, then repairs them. It also raises a false alarm on correct code.
    # The agents get it right at once, and their extra tests add nothing.
    def fake_bedrock(job, model, messages):
        system, prompt = (message.content for message in messages)
        if system == one_prompt.SYSTEM_PROMPT:
            if "They did not compile" in prompt:
                return reply(GOOD_TESTS)
            return reply(f"{REVIEW}\n## Tests\n{GOOD_TESTS.replace('Shipping.isFree', 'Shipping.free')}")
        if job == "review":
            return reply(REVIEW if "euros > 50" in prompt else "## Real Bugs\n\nNone.\n")
        return reply(GOOD_TESTS)

    monkeypatch.setattr(compare, "real_send", fake_bedrock)
    monkeypatch.setattr(compare, "ALL_CASES", [BOUNDARY])
    monkeypatch.setattr(compare, "FILE", tmp_path / "compare.json")
    monkeypatch.setattr(sys, "argv", ["compare"])
    compare.main()

    saved = json.loads(compare.FILE.read_text(encoding="utf-8"))
    ways = saved["cases"][0]["ways"]
    assert [ways[way]["outcome"] for way in compare.WAYS] == ["did_not_run", "caught", "caught", "caught"]
    assert [ways[way]["calls"] for way in compare.WAYS] == [1, 2, 2, 3]  # one extra round for coverage
    assert ways["agents"]["dollars"] == pytest.approx(0.006)  # 3 calls: 3000 tokens in for $1, 600 out for $5 a million
    assert saved["summary"]["review of one prompt"] == {
        "found_bug": 1, "false_alarms": 2, "files_with_false_alarm": 1, "unreadable": 0}
    assert saved["summary"]["review of agents"] == {
        "found_bug": 1, "false_alarms": 0, "files_with_false_alarm": 0, "unreadable": 0}


def test_a_failed_case_can_be_run_again(monkeypatch, tmp_path):
    ran = []

    def fake_case(case):
        ran.append(case.name)
        if case.name == "leap_year" and ran.count("leap_year") == 1:
            raise RuntimeError("Bedrock is busy")
        way = {"outcome": "caught", "on_buggy": "test_failure", "on_fixed": "passed", "wrong_tests": 0, "calls": 1,
               "dollars": 0.01, "model_seconds": 1}
        side = {"found_bug": True, "said_on_buggy": [1], "said_on_correct": []}
        return {"case": case.name, "hard": False, "ways": dict.fromkeys(compare.WAYS, way),
                "reviews": {"one prompt": side, "agents": side}, "dollars_for_correct_code": 0.01}

    monkeypatch.setattr(compare, "run_case", fake_case)
    monkeypatch.setattr(compare, "run_tests", lambda *args: None)
    monkeypatch.setattr(compare, "FILE", tmp_path / "compare.json")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "fake")
    monkeypatch.setattr(sys, "argv", ["compare"])
    with pytest.raises(SystemExit, match="NOT COMPLETE"):
        compare.main()
    monkeypatch.setattr(sys, "argv", ["compare", "--missing"])
    compare.main()
    assert ran.count("leap_year") == 2
    assert len(ran) == len(compare.ALL_CASES) + 1
    assert len(json.loads(compare.FILE.read_text(encoding="utf-8"))["cases"]) == len(compare.ALL_CASES)
