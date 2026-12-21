import pytest

import app.agents.review as review_module


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    # Replace the real Bedrock call so tests are free, fast and offline.
    monkeypatch.setattr(review_module, "ask", lambda prompt: "fake review")