import subprocess
import sys
import uuid

import pytest

from app import history, tracing
from app.agents import supervisor
from app import llm
from app.main import app
from tests.test_api import client, decide, pytestmark, start, wait  # noqa: F401  (needs Postgres, like the API tests)

HAIKU = "global.anthropic.claude-haiku-4-5-20251001-v1:0"


@pytest.fixture(autouse=True)
def paid_models(monkeypatch):
    def ask(job, *args, **options):
        tracing.count(HAIKU, 1000, 200)  # what the real one does after every call
        return "fake reply"
    monkeypatch.setattr(llm, "ask", ask)


def names(run):
    return [(step["name"], step["status"]) for step in run["steps"] if step["name"] != "supervisor"]


def in_list(client, run):
    return next(row for row in client.get("/runs?limit=100").json()["runs"] if row["run_id"] == run["run_id"])


def test_steps_of_a_run(client):
    run = start(client)
    assert names(run) == [
        ("review", "done"), ("write_tests", "done"), ("run_in_sandbox", "done"), ("approval", "waiting"),
    ]
    review = next(step for step in run["steps"] if step["name"] == "review")
    assert (review["models"], review["tokens_in"], review["tokens_out"]) == ([HAIKU], 1000, 200)
    assert review["cost"] == pytest.approx(0.002)
    assert run["usage"]["cost"] == pytest.approx(0.004)
    assert in_list(client, run)["status"] == "waiting_for_approval"

    done = wait(client, decide(client, run, approved=True))
    assert names(done)[3:] == [("approval", "answered"), ("report_tests", "done"), ("save_report", "done")]
    row = in_list(client, done)
    assert (row["status"], row["title"], row["kind"]) == ("finished", "review and write tests", "code")
    assert row["test_status"] == "passed"
    assert row["cost"] == pytest.approx(0.004)


def test_failed_step_keeps_its_cost(client, monkeypatch):
    def broken(*args, **options):
        tracing.count(HAIKU, 1000, 200)
        raise llm.BadReply("cut off")

    with monkeypatch.context() as patch:
        patch.setattr(llm, "ask", broken)
        run = start(client, "review")
    assert names(run) == [("review", "failed")]
    done = wait(client, client.post(f"/runs/{run['run_id']}/resume"))
    assert names(done) == [("review", "failed"), ("review", "done"), ("save_report", "done")]
    assert done["usage"]["cost"] == pytest.approx(0.004)  # both calls were paid for


def test_model_without_a_price(client, monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *args, **options: tracing.count("new-model", 10, 10) or "fake reply")
    run = start(client, "review")
    assert (run["usage"]["cost"], run["usage"]["cost_known"], run["usage"]["tokens_in"]) == (0, False, 10)


def test_totals_count_all_runs(client):
    before = client.get("/runs").json()["totals"]
    start(client, "review")
    listed = client.get("/runs?limit=1").json()
    assert len(listed["runs"]) == 1
    assert listed["totals"]["runs"] == before["runs"] + 1
    assert listed["totals"]["cost"] == pytest.approx(before["cost"] + 0.002)
    assert client.get("/runs?limit=1000").status_code == 422


def test_a_dead_server_leaves_no_running_step(client):
    # What a killed server leaves behind: the tables say "running", but nobody holds the lock.
    run = {"run_id": str(uuid.uuid4())}
    history.add_run(app.state.pool, run["run_id"], "code", "crashed")
    history.start_step(app.state.pool, run["run_id"], "review", "")
    assert in_list(client, run)["status"] == "unfinished"
    step = history.load_steps(app.state.pool, [run["run_id"]], set())[run["run_id"]][0]
    assert (step["status"], step["seconds"]) == ("stopped", 0)


def test_a_run_from_before_the_tables(client):
    # crash_run doesn't use the API, so its run has checkpoints but no row in the new tables.
    run_id = str(uuid.uuid4())
    subprocess.run([sys.executable, "-m", "tests.crash_run", run_id], capture_output=True)
    run = wait(client, client.post(f"/runs/{run_id}/resume"))
    assert (run["status"], run["steps"]) == ("waiting_for_approval", [])


def test_the_list_needs_the_key(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "right")
    assert client.get("/runs").status_code == 401


def step(start, seconds, status="done"):
    return {"started": start, "seconds": seconds, "status": status}


def test_clock_runs_only_while_devpilot_works():
    steps = [
        step(100, 5),
        step(105, 10), step(106, 2), step(107, 12),  # at the same time
        step(119, 86400, "answered"),                # a human took a day
        step(86519, 3),
    ]
    assert history.lay_out(steps) == 22
    assert [s["at"] for s in steps] == [0, 5, 6, 7, 19, 19]
