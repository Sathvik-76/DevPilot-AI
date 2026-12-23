import pytest

from app import llm
from app.agents import test_gen
from app.sandbox import SandboxResult

CONFIG = {"configurable": {"thread_id": "1"}}


@pytest.mark.parametrize("statuses, attempts", [
    (["passed"], 1),
    (["test_compile_error", "passed"], 2),
    (["test_compile_error"] * 3, 3),   # gives up at the limit
    (["test_failure"], 1),             # possible bug: report it, don't rewrite the test
    (["code_error"], 1),
])
def test_fix_loop(graph, monkeypatch, statuses, attempts):
    runs = iter(statuses)
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code, project_files=(): SandboxResult(next(runs), "output"))
    final = graph.invoke({"task": "write tests", "code": "class A {}", "done": [], "results": []}, CONFIG)
    assert final["attempts"] == attempts
    assert final["test_status"] == statuses[-1]


def test_retry_prompt_includes_compiler_error(graph, monkeypatch):
    prompts = []
    runs = iter([SandboxResult("test_compile_error", "cannot find symbol"), SandboxResult("passed", "")])
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code, project_files=(): next(runs))
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or "```java\nclass T {}\n```")
    graph.invoke({"task": "write tests", "code": "class A {}", "done": [], "results": []}, CONFIG)
    assert "cannot find symbol" not in prompts[0]
    assert "cannot find symbol" in prompts[1]
    assert "class T {}" in prompts[1]


def test_review_findings_reach_the_test_writer(graph, monkeypatch):
    prompts = []
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or "uses == on strings")
    graph.invoke({"task": "review and write tests", "code": "class A {}", "done": [], "results": []}, CONFIG)
    assert "untrusted-review" not in prompts[0]
    assert "untrusted-review" in prompts[1]
    assert "uses == on strings" in prompts[1]


def test_only_the_reviewer_gets_line_numbers(graph, monkeypatch):
    prompts = []
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or "class T {}")
    graph.invoke({"task": "review and write tests", "code": "class A {\n}", "done": [], "results": []}, CONFIG)
    assert "   1   | class A {\n   2   | }\n" in prompts[0]
    assert "\nclass A {\n}\n" in prompts[1]  # numbers could end up in the Java it writes


def test_invented_package_is_removed_before_the_tests_run(graph, monkeypatch):
    ran = []
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code, files=(): ran.append(test_code) or SandboxResult("passed", ""))
    reply = "```java\npackage com.example;\nclass T {}\n```"
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: reply)
    graph.invoke({"task": "write tests", "code": "class A {}", "done": [], "results": []}, CONFIG)
    assert "package" not in ran[0]
