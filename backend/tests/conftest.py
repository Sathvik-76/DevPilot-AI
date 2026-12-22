import pytest

from app import llm
from app.agents import test_gen
from app.sandbox import SandboxResult


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    # No Bedrock and no Docker in graph tests: free, fast and offline.
    monkeypatch.setattr(llm, "ask", lambda system_prompt, prompt, max_tokens=1500: "fake reply")
    monkeypatch.setattr(test_gen, "run_tests", lambda code, test_code: SandboxResult("passed", "ok"))