import os

os.environ["LANGSMITH_TRACING"] = "false"  # before the app is imported: tests must never send traces anywhere

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app import llm, storage
from app.agents import debug, supervisor, test_gen
from app.graph import build_graph
from app.sandbox import SandboxResult
from tests.fakes import pick_agents


@pytest.fixture(autouse=True)
def fakes(monkeypatch, tmp_path):
    # No Bedrock, S3 or Docker in graph tests: free, fast and offline.
    monkeypatch.delenv("FILES_BUCKET", raising=False)
    monkeypatch.setattr(storage, "FOLDER", tmp_path)
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: "fake reply")
    monkeypatch.setattr(supervisor, "pick_agents", pick_agents)
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code, project_files=(): SandboxResult("passed", "ok"))
    monkeypatch.setattr(debug, "run_tests", lambda code, test_code, project_files=(): SandboxResult("passed", "ok"))


@pytest.fixture
def graph():
    return build_graph(InMemorySaver())