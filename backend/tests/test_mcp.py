import asyncio
import re

import pytest
from fastapi.testclient import TestClient
from mcp import Client

from app import mcp_server
from app.main import app
from tests.test_api import pytestmark  # noqa: F401  these need Postgres too


@pytest.fixture
def tool(monkeypatch):
    """Calls a tool the way an AI tool does, with the real API behind it."""
    monkeypatch.setattr(mcp_server, "WAIT_SECONDS", 10)

    async def ask(name, arguments):
        async with Client(mcp_server.server) as client:
            result = await client.call_tool(name, arguments)
            return result.content[0].text, bool(result.is_error)

    with TestClient(app) as api:
        def request(method, url, timeout, **options):
            return api.request(method, url.removeprefix(mcp_server.URL), **options)
        monkeypatch.setattr(mcp_server.httpx, "request", request)
        yield lambda name, **arguments: asyncio.run(ask(name, arguments))


def test_there_is_no_tool_to_approve():
    async def names():
        async with Client(mcp_server.server) as client:
            return {tool.name for tool in (await client.list_tools()).tools}
    assert asyncio.run(names()) == {"search_code", "start_run", "review_pull_request", "get_run"}


def test_a_run_stops_for_a_person(tool):
    started, _ = tool("start_run", task="review and write tests", code="class A {}")
    run_id = started.split()[-1]
    text, failed = tool("get_run", run_id=run_id)
    assert not failed
    assert "Status: waiting_for_approval" in text
    assert f"/#/run/{run_id}: Keep these tests?" in text
    # The part from the models sits in a tag that the reviewed code can't guess.
    assert re.search(r"<(untrusted-results-\w+)>\nreview: fake reply\n\nTests \(passed\):\nfake reply\n\nok\n</\1>", text)


def test_an_error_log_starts_the_debugging_agent(tool, monkeypatch):
    found = {"cause": "The list is empty.", "in_this_file": False, "fixed_code": "", "test_code": ""}
    monkeypatch.setattr("app.llm.ask", lambda *args, **options: found)
    started, _ = tool("start_run", task="help", code="class A {}", error_log="java.lang.NullPointerException")
    text, _ = tool("get_run", run_id=started.split()[-1])
    assert "Status: finished" in text and "The list is empty." in text


def test_search(tool, monkeypatch):
    chunk = {"path": "A.java", "line": 3, "class_name": "A", "name": "a", "kind": "method", "text": "void a() {}"}
    monkeypatch.setattr("app.code_index.exists", lambda project: project == "my shop")
    monkeypatch.setattr("app.code_index.search", lambda project, query: [chunk])
    text, failed = tool("search_code", project="missing", query="who calls a?")
    assert failed and "No project with this name" in text
    text, failed = tool("search_code", project="my shop", query="who calls a?")
    assert not failed and "// A.java line 3, class A\nvoid a() {}" in text


def test_the_api_key_is_needed(tool, monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    monkeypatch.delenv("DEVPILOT_API_KEY", raising=False)
    text, failed = tool("start_run", task="review", code="class A {}")
    assert failed and "401" in text
    monkeypatch.setenv("DEVPILOT_API_KEY", "secret")
    assert not tool("start_run", task="review", code="class A {}")[1]
