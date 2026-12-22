import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app import llm
from app.agents import test_gen
from app.graph import build_graph
from app.sandbox import SandboxResult


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    # No Bedrock and no Docker in graph tests: free, fast and offline.
    monkeypatch.setattr(llm, "ask", lambda system_prompt, prompt, max_tokens=1500: "fake reply")
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code, project_files=(): SandboxResult("passed", "ok"))


@pytest.fixture
def graph():
    return build_graph(InMemorySaver())