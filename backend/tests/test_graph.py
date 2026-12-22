from langgraph.types import Command

from app import llm
from app.agents import test_gen
from app.sandbox import SandboxResult

CONFIG = {"configurable": {"thread_id": "1"}}
APPROVE = Command(resume={"approved": True, "feedback": ""})


def start(graph, task):
    return graph.invoke({"task": task, "code": "class A {}", "done": [], "results": []}, CONFIG)


def test_review_only(graph):
    assert start(graph, "review this code")["done"] == ["review"]


def test_unknown_task_runs_nothing(graph):
    assert start(graph, "say hello")["done"] == []


def test_waits_for_approval_then_finishes(graph):
    paused = start(graph, "review and write tests")
    assert paused["done"] == ["review"]
    assert paused["__interrupt__"][0].value["test_status"] == "passed"
    assert graph.invoke(APPROVE, CONFIG)["done"] == ["review", "test_gen"]


def test_rejection_rewrites_tests_and_asks_again(graph, monkeypatch):
    prompts = []
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or "class T {}")
    start(graph, "write tests")
    again = graph.invoke(Command(resume={"approved": False, "feedback": "cover null input"}), CONFIG)
    assert "cover null input" in prompts[1]
    assert "__interrupt__" in again
    assert graph.invoke(APPROVE, CONFIG)["done"] == ["test_gen"]


def test_feedback_survives_a_compile_error(graph, monkeypatch):
    prompts = []
    runs = iter([SandboxResult(status, "") for status in ("passed", "test_compile_error", "passed")])
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code, project_files=(): next(runs))
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or "class T {}")
    start(graph, "write tests")
    graph.invoke(Command(resume={"approved": False, "feedback": "cover null input"}), CONFIG)
    assert len(prompts) == 3
    assert "cover null input" in prompts[2]