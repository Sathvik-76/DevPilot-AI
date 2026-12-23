import os

import pytest

from app import langsmith_setup


@pytest.mark.parametrize("key, setting, on", [
    (None, None, False),
    (None, "true", False),  # without a key, asking for traces is not enough
    ("a-key", None, True),
    ("a-key", "false", False),
])
def test_traces_only_leave_with_a_key(monkeypatch, key, setting, on):
    # First, so that monkeypatch puts all of them back after the test.
    for name in ("LANGSMITH_API_KEY", "LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGSMITH_PROJECT"):
        monkeypatch.setenv(name, "")
    if key:
        monkeypatch.setenv("LANGSMITH_API_KEY", key)
    if setting:
        monkeypatch.setenv("LANGSMITH_TRACING", setting)
    assert langsmith_setup.setup() is on
    assert os.environ["LANGSMITH_TRACING"] == os.environ["LANGSMITH_TRACING_V2"] == str(on).lower()
