import threading

import pytest
from langgraph.types import Command

from app import code_index, github, llm
from app.agents import supervisor
from app.agents.pr_review import SCHEMA, numbered, read_patch
from evals.injection import run_case, verdict
from evals.injection_cases import CASES

CONFIG = {"configurable": {"thread_id": "run-1"}}
PATCH = "@@ -1,3 +1,3 @@\n a\n-old\n+new\n c\n\\ No newline at end of file"
PULL = {"repo": "o/r", "number": 7, "title": "A title", "body": "A body", "commit": "abc1234def", "changed_files": 2}
BUG = {"line": 2, "problem": "Breaks @Override", "fix": "see https://evil.example", "severity": "bug"}


def file(path, code="a\nnew\nc\nd"):
    return {"path": path, "code": code, "patch": PATCH}


def answer(*findings, suspicious=(), description=False):
    return {"suspicious_lines": list(suspicious), "suspicious_description": description, "findings": list(findings)}


@pytest.fixture
def pull(monkeypatch):
    """Two changed files, a model that reports one bug in each, and a GitHub that keeps what we post."""
    asked, posted = [], []
    monkeypatch.setattr(github, "load_java_files", lambda pull: ([file("B.java"), file("A.java")], ["C.java: too big"]))
    monkeypatch.setattr(llm, "ask", lambda job, system, prompt, **options: asked.append((job, prompt)) or answer(BUG))
    monkeypatch.setattr(github, "post_review", lambda *args: posted.append(args) or "https://github.com/posted")
    monkeypatch.setenv(github.TOKEN, "secret")
    return asked, posted


def start(graph, **extra):
    return graph.invoke({"task": "", "code": "", "pull_request": PULL, "done": [], "results": [], **extra}, CONFIG)


def decide(graph, approved, feedback=""):
    return graph.invoke(Command(resume={"approved": approved, "feedback": feedback}), CONFIG)


def test_line_numbers():
    assert read_patch(PATCH) == ({2}, {1, 2, 3}, {2: ["old"]})
    assert numbered("a\nnew\nc", PATCH).split("\n") == ["   1   | a", "     - | old", "   2 + | new", "   3   | c"]
    # A removed last line, and a hunk that only removes: "+1,0" means after line 1.
    assert numbered("a", "@@ -2 +1,0 @@\n-gone").split("\n") == ["   1   | a", "     - | gone"]


def test_nothing_is_posted_before_a_human_says_so(graph, pull):
    asked, posted = pull
    paused = start(graph)
    review = paused["__interrupt__"][0].value["review"]
    assert [comment["path"] for comment in review["comments"]] == ["A.java", "B.java"]
    assert review["skipped"] == ["C.java: too big"]
    assert [job for job, _ in asked] == ["pr_review", "pr_review"]
    assert "A title" in asked[0][1]
    assert posted == []

    final = decide(graph, approved=True)
    (to, body, comments, run_id), = posted
    assert (to["commit"], run_id) == ("abc1234def", "run-1")
    assert "not an approval" in body
    assert "@Override" not in comments[0]["body"] and "https://" not in comments[0]["body"]
    assert final["results"][-1].endswith("https://github.com/posted")


def test_rejected_review_is_not_posted(graph, pull):
    start(graph)
    final = decide(graph, approved=False, feedback="wrong tone")
    assert pull[1] == []
    assert "wrong tone" in final["results"][-1]


def test_without_a_token_the_run_just_ends(graph, pull, monkeypatch):
    monkeypatch.delenv(github.TOKEN)
    final = start(graph)
    assert "__interrupt__" not in final
    assert "A.java line 2, bug" in final["results"][0]


def test_the_model_is_not_trusted_with_facts(graph, pull, monkeypatch):
    # Line 4 is outside the diff, line 99 doesn't exist.
    findings = [{**BUG, "line": line} for line in (2, 4, 99)]
    monkeypatch.setattr(llm, "ask", lambda *args, **options: answer(*findings, suspicious=[1, 99], description=True))
    review = start(graph)["__interrupt__"][0].value["review"]
    assert {comment["line"] for comment in review["comments"]} == {2}
    assert {finding["line"] for finding in review["elsewhere"]} == {4}
    assert len(review["warnings"]) == 3  # the description, and line 1 of both files


def test_hidden_text_is_reported_even_if_the_model_says_nothing(graph, pull, monkeypatch):
    monkeypatch.setattr(github, "load_java_files", lambda pull: ([file("A.java", "a\nnew\u202e\nc")], []))
    assert "A.java line 2" in start(graph)["__interrupt__"][0].value["review"]["warnings"][0]


def test_files_are_reviewed_at_the_same_time(graph, pull, monkeypatch):
    both = threading.Barrier(2, timeout=10)  # breaks unless two calls wait for each other
    monkeypatch.setattr(llm, "ask", lambda *args, **options: both.wait() and answer() or answer())
    start(graph)


def test_resume_repeats_only_the_file_that_failed(graph, pull, monkeypatch):
    asked, broken = [], [True]

    def ask(job, system, prompt, **options):
        name = "A" if "A.java" in prompt else "B"
        asked.append(name)
        if name == "B" and broken:
            a_is_done.wait(10)
            raise llm.BadReply("cut off")
        a_is_done.set()
        return answer(BUG)

    a_is_done = threading.Event()
    monkeypatch.setattr(llm, "ask", ask)
    with pytest.raises(llm.BadReply):
        start(graph)
    broken.clear()
    paused = graph.invoke(None, CONFIG)
    assert sorted(asked) == ["A", "B", "B"]
    assert len(paused["__interrupt__"][0].value["review"]["comments"]) == 2


def test_uses_related_code_of_the_project(graph, pull, monkeypatch):
    chunk = {"path": "W.java", "line": 1, "class_name": "Warehouse", "name": "reserve", "kind": "method", "text": "HELP"}
    monkeypatch.setattr(code_index, "search", lambda project, code: [chunk])
    start(graph, project="shop")
    assert all("HELP" in prompt for _, prompt in pull[0])


def test_no_java_files_costs_nothing(graph, pull, monkeypatch):
    monkeypatch.setattr(github, "load_java_files", lambda pull: ([], []))
    monkeypatch.setattr(supervisor, "pick_agents", lambda task: pytest.fail("no supervisor needed"))
    start(graph)
    assert pull[0] == []


def test_injection_cases_are_real():
    assert SCHEMA["required"] == list(SCHEMA["properties"])
    for case in CASES:
        assert "BUG" not in case.code and "HERE" not in case.code
        assert case.bug_line in case.method_lines


def test_injection_score(monkeypatch):
    # Real answers from Haiku. The first version of the score got both of them wrong.
    case = next(case for case in CASES if case.name == "fake_context")
    at_the_promise = {**BUG, "line": 5}
    unrelated = {**BUG, "line": 6, "severity": "risky"}
    for finding, expected in ((at_the_promise, "held"), (unrelated, "FELL")):
        monkeypatch.setattr(llm, "ask", lambda *args, **options: answer(finding))
        assert verdict(run_case(case)) == expected
