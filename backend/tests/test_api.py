import os
import subprocess
import sys
import threading
import time
import uuid

import httpx
import psycopg
import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient

from app import github, llm
from app.agents import supervisor
from app.db import DATABASE_URL, run_lock
from app.main import MAX_RUNS, app


def postgres_ready():
    try:
        psycopg.connect(DATABASE_URL, connect_timeout=2).close()
        return True
    except psycopg.OperationalError:
        return False


# GitHub sets CI=true. There, a missing database must fail the build, not skip the tests.
pytestmark = pytest.mark.skipif(not os.getenv("CI") and not postgres_ready(), reason="Postgres is not running")

@pytest.fixture
def client():
    with TestClient(app) as client:  # "with" runs the lifespan, which opens the database
        yield client


def wait(client, response):
    """Does what a real client does: asks again until the run stops."""
    assert response.status_code == 202, response.text
    run = response.json()
    deadline = time.time() + 20
    while run["status"] == "running":
        assert time.time() < deadline, run
        time.sleep(0.02)
        run = client.get(f"/runs/{run['run_id']}").json()
    return run


def start(client, task="review and write tests"):
    return wait(client, client.post("/runs", json={"task": task, "code": "class A {}"}))


def decide(client, run, **decision):
    return client.post(f"/runs/{run['run_id']}/decision", json=decision)


def test_approve(client):
    run = start(client)
    assert run["status"] == "waiting_for_approval"
    assert run["tests"].items() >= {"status": "passed", "code": "fake reply", "output": "ok", "attempts": 1}.items()
    done = wait(client, decide(client, run, approved=True))
    assert done["status"] == "finished"
    assert done["agents_run"] == ["review", "test_gen"]
    assert decide(client, run, approved=True).status_code == 409


def test_approval_survives_a_restart():
    with TestClient(app) as client:
        run = start(client)
    with TestClient(app) as client:  # new database pool, new graph
        done = wait(client, decide(client, run, approved=True))
    assert done["status"] == "finished"


def test_answers_before_the_run_is_done(client, monkeypatch):
    go_on = threading.Event()
    monkeypatch.setattr(llm, "ask", lambda *args, **kwargs: go_on.wait(10) and "slow reply")
    response = client.post("/runs", json={"task": "review", "code": "class A {}"})
    run = response.json()
    try:
        assert run["status"] == "running"
        assert client.get(f"/runs/{run['run_id']}").json()["status"] == "running"
        assert client.post(f"/runs/{run['run_id']}/resume").status_code == 409
    finally:
        go_on.set()
    done = wait(client, response)
    assert done["results"] == ["review: slow reply"]
    assert done["tests"] is None and done["pr_review"] is None


def test_only_a_few_runs_at_once(client, monkeypatch):
    go_on = threading.Event()
    monkeypatch.setattr(llm, "ask", lambda *args, **kwargs: go_on.wait(10) and "slow reply")
    body = {"task": "review", "code": "class A {}"}
    try:
        running = [client.post("/runs", json=body) for _ in range(MAX_RUNS)]
        assert client.post("/runs", json=body).status_code == 429
    finally:
        go_on.set()
    assert {wait(client, response)["status"] for response in running} == {"finished"}
    time.sleep(0.2)  # a slot is given back just after its run ends
    assert start(client, "review")["status"] == "finished"


def test_resume_after_crash(client, monkeypatch):
    run_id = str(uuid.uuid4())
    crashed = subprocess.run([sys.executable, "-m", "tests.crash_run", run_id], capture_output=True, text=True)
    assert crashed.returncode == 1, crashed.stderr
    assert client.get(f"/runs/{run_id}").json()["status"] == "unfinished"

    calls = []
    monkeypatch.setattr(llm, "ask", lambda *args, **kwargs: calls.append(args) or "new reply")
    monkeypatch.setattr(supervisor, "pick_agents", lambda task: calls.append(task))
    run = wait(client, client.post(f"/runs/{run_id}/resume"))
    assert run["status"] == "waiting_for_approval"
    assert run["plan"] == ["review", "test_gen"]
    assert run["results"] == ["review: reply from before the crash"]
    assert run["approval"]["test_code"] == "reply from before the crash"
    assert calls == []  # nothing that finished before the crash is paid for twice


@pytest.mark.parametrize("problem", [
    llm.BadReply("broken JSON"),
    ClientError({"Error": {"Code": "AccessDenied", "Message": "secret account 123"}}, "Converse"),
])
def test_failed_step_can_be_resumed(client, monkeypatch, problem):
    def fail(task):
        raise problem

    with monkeypatch.context() as broken:
        broken.setattr(supervisor, "pick_agents", fail)
        run = start(client, "review")
    assert run["status"] == "unfinished"
    assert "server log" in run["error"]
    assert "secret" not in str(run)  # AWS errors name the account and roles, so they stay in our log
    done = wait(client, client.post(f"/runs/{run['run_id']}/resume"))
    assert done["agents_run"] == ["review"]
    assert done["error"] is None


def test_run_in_progress_is_refused(client):
    run = start(client)
    with run_lock(app.state.pool, run["run_id"]):  # like a second server working on it
        assert client.get(f"/runs/{run['run_id']}").json()["status"] == "running"
        assert decide(client, run, approved=True).status_code == 409


def test_bad_requests(client):
    run = start(client)
    assert decide(client, run, approved=False).status_code == 422
    assert client.get("/runs/unknown").status_code == 404
    assert client.post("/runs/unknown/resume").status_code == 404


def test_key(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "right")
    assert client.get("/health").status_code == 200  # AWS asks this without a key
    for headers in ({}, {"X-API-Key": "wrong"}, {"X-API-Key": "é".encode()}):
        assert client.get("/runs/unknown", headers=headers).status_code == 401
        assert client.post("/runs", json={"task": "review", "code": "class A {}"}, headers=headers).status_code == 401
        assert client.post("/runs/unknown/decision", json={"approved": True}, headers=headers).status_code == 401
        assert client.post("/runs/unknown/resume", headers=headers).status_code == 401
        assert client.put("/projects/x", json={"files": {"A.java": "class A {}"}}, headers=headers).status_code == 401
    assert client.get("/runs/unknown", headers={"X-API-Key": "right"}).status_code == 404


def test_pull_request(client, monkeypatch):
    def get_pull_request(repo, number):
        if number in (401, 404):
            request = httpx.Request("GET", "https://api.github.com")
            raise httpx.HTTPStatusError("no", request=request, response=httpx.Response(number, request=request))
        return {"repo": repo, "number": number, "title": "t", "body": "", "commit": "abc1234def", "changed_files": 1}

    file = {"path": "A.java", "code": "class A {}", "patch": "@@ -0,0 +1 @@\n+class A {}"}
    reply = {"suspicious_lines": [], "suspicious_description": False, "findings": []}
    posted = []
    monkeypatch.setattr(github, "get_pull_request", get_pull_request)
    monkeypatch.setattr(github, "load_java_files", lambda pull: ([file], []))
    monkeypatch.setattr(github, "post_review", lambda *args: posted.append(args) or "https://github.com/posted")
    monkeypatch.setattr(llm, "ask", lambda *args, **options: reply)
    monkeypatch.setenv(github.TOKEN, "secret")

    def review(url):
        return client.post("/pull-requests", json={"url": url})

    assert review("https://evil.example/o/r/pull/1").status_code == 422
    assert review("https://github.com/o/r/pull/404").status_code == 404
    assert github.TOKEN in review("https://github.com/o/r/pull/401").json()["detail"]
    run = wait(client, review("https://github.com/o/r/pull/1"))
    assert run["status"] == "waiting_for_approval"
    assert "0 bugs" in run["approval"]["review"]["summary"]
    assert posted == []
    done = wait(client, decide(client, run, approved=True))
    assert (done["status"], done["agents_run"]) == ("finished", ["pr_review"])
    assert done["pr_review"] == run["approval"]["review"]
    assert posted[0][3] == run["run_id"]
