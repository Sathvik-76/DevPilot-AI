# Gives other AI tools, like Claude Code or VS Code, DevPilot's abilities through MCP, the Model Context Protocol.
# It is a thin layer over our own HTTP API, so every rule of the API also holds here: the key, the limits, the approval.
# The AI tool starts it itself, as set in .mcp.json. Usage: python -m app.mcp_server
import os
import time
from urllib.parse import quote

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.untrusted import RULE, wrap

URL = os.getenv("DEVPILOT_URL") or "http://localhost:8000"
WAIT_SECONDS = 40  # less than the minute after which many AI tools give up on a call

server = MCPServer("devpilot", instructions=(
    "DevPilot reviews Java code and GitHub pull requests, debugs, documents, writes JUnit tests and runs them in a sandbox. "
    "start_run and review_pull_request answer at once with a run id. Then call get_run until the run stops. "
    # There is no approval tool on purpose. Otherwise one model would approve what another one wrote.
    f"Only a person can approve a result, on the page {URL}. You can't do it for them. "
    + RULE
))


def call(method: str, path: str, body: dict | None = None) -> dict:
    headers = {"X-API-Key": key} if (key := os.getenv("DEVPILOT_API_KEY")) else {}
    try:
        response = httpx.request(method, URL + path, json=body, headers=headers, timeout=35)
    except httpx.HTTPError as error:
        raise ToolError(f"DevPilot doesn't answer at {URL} ({type(error).__name__}). Is it running?")
    if response.is_error:
        raise ToolError(f"DevPilot refused this ({response.status_code}): {response.text[:500]}")
    return response.json()


@server.tool()
def search_code(project: str, query: str) -> str:
    """Finds the methods and classes of an indexed Java project that fit a question or a piece of code."""
    return wrap("code", call("POST", f"/projects/{quote(project, safe='')}/search", {"query": query})["code"])


@server.tool()
def start_run(task: str, code: str, project: str | None = None, error_log: str = "") -> str:
    """Starts agents on one Java file. The task says what you want: a review, tests, documentation or the cause of an error.
    For an error, add the stack trace as error_log. With the name of an indexed project, the agents also see related code."""
    run = call("POST", "/runs", {"task": task, "code": code, "project": project, "error_log": error_log})
    return f"Started run {run['run_id']}"


@server.tool()
def review_pull_request(url: str, project: str | None = None) -> str:
    """Starts a review of the changed Java files of a GitHub pull request. Nothing is posted without a person."""
    run = call("POST", "/pull-requests", {"url": url, "project": project})
    return f"Started run {run['run_id']}"


@server.tool()
def get_run(run_id: str) -> str:
    """Says how a run is doing and what it found. Waits a while for a run that is still going."""
    deadline = time.monotonic() + WAIT_SECONDS
    while (run := call("GET", f"/runs/{run_id}"))["status"] == "running" and time.monotonic() < deadline:
        time.sleep(2)
    lines = [f"Status: {run['status']}"]
    if run["status"] == "running":
        lines.append("Call get_run again.")
    if run["error"]:
        lines.append(run["error"])
    if run["approval"]:
        lines.append(f"A person has to decide at {URL}/#/run/{run_id}: {run['approval']['question']}")
    found = list(run["results"])
    if run["approval"] and run["tests"]:  # they only become a result once they are approved
        found.append(f"Tests ({run['tests']['status']}):\n{run['tests']['code']}\n\n{run['tests']['output']}")
    if found:
        # Written by a model that read code from strangers. The AI tool that gets this can often do more than ours can.
        lines.append(wrap("results", "\n\n".join(found)))
    return "\n".join(lines)


if __name__ == "__main__":
    server.run()
