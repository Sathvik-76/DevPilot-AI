import subprocess
import os
import sys
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import llm
from app.agents import supervisor
from app.db import DATABASE_URL, run_lock
from app.main import app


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


def start(client):
    return client.post("/runs", json={"task": "review and write tests", "code": "class A {}"}).json()


def test_approve(client):
    run = start(client)
    assert run["status"] == "waiting_for_approval"
    url = f"/runs/{run['run_id']}"
    done = client.post(f"{url}/decision", json={"approved": True}).json()
    assert done["status"] == "finished"
    assert done["agents_run"] == ["review", "test_gen"]
    assert client.post(f"{url}/decision", json={"approved": True}).status_code == 409


def test_approval_survives_a_restart():
    with TestClient(app) as client:
        run = start(client)
    with TestClient(app) as client:  # new database pool, new graph
        done = client.post(f"/runs/{run['run_id']}/decision", json={"approved": True}).json()
    assert done["status"] == "finished"


def test_resume_after_crash(client, monkeypatch):
    run_id = str(uuid.uuid4())
    crashed = subprocess.run([sys.executable, "-m", "tests.crash_run", run_id], capture_output=True, text=True)
    assert crashed.returncode == 1, crashed.stderr
    assert client.get(f"/runs/{run_id}").json()["status"] == "unfinished"

    calls = []
    monkeypatch.setattr(llm, "ask", lambda *args, **kwargs: calls.append(args) or "new reply")
    monkeypatch.setattr(supervisor, "pick_agents", lambda task: calls.append(task))
    run = client.post(f"/runs/{run_id}/resume").json()
    assert run["status"] == "waiting_for_approval"
    assert run["plan"] == ["review", "test_gen"]
    assert run["results"] == ["review: reply from before the crash"]
    assert run["approval"]["test_code"] == "reply from before the crash"
    assert calls == []  # nothing that finished before the crash is paid for twice


def test_unusable_answer_can_be_resumed(client, monkeypatch):
    def cut_off(task):
        raise llm.BadReply("broken JSON")

    with monkeypatch.context() as broken:
        broken.setattr(supervisor, "pick_agents", cut_off)
        response = client.post("/runs", json={"task": "review", "code": "class A {}"})
    assert response.status_code == 502
    run_id = response.json()["detail"].split()[1]
    assert client.get(f"/runs/{run_id}").json()["plan"] == []
    assert client.post(f"/runs/{run_id}/resume").json()["agents_run"] == ["review"]


def test_run_in_progress_is_refused(client):
    run = start(client)
    with run_lock(app.state.pool, run["run_id"]):
        response = client.post(f"/runs/{run['run_id']}/decision", json={"approved": True})
    assert response.status_code == 409


def test_bad_requests(client):
    run = start(client)
    assert client.post(f"/runs/{run['run_id']}/decision", json={"approved": False}).status_code == 422
    assert client.get("/runs/unknown").status_code == 404
    assert client.post("/runs/unknown/resume").status_code == 404