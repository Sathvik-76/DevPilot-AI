# The list of runs and their steps, in two tables of their own. LangGraph's checkpoints hold what a run needs to
# go on. These tables hold what people want to look at later, so one simple query can add up all runs.
from psycopg_pool import ConnectionPool

from app.db import locked_runs

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id         text PRIMARY KEY,
    kind       text NOT NULL,  -- code or pull_request
    title      text NOT NULL,
    status     text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS runs_newest ON runs (created_at DESC);
CREATE TABLE IF NOT EXISTS steps (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      text NOT NULL REFERENCES runs ON DELETE CASCADE,
    name        text NOT NULL,
    status      text NOT NULL,  -- running, done, failed, stopped, waiting or answered
    detail      text NOT NULL,
    started_at  timestamptz NOT NULL DEFAULT now(),
    ended_at    timestamptz,
    models      text[] NOT NULL DEFAULT '{}',
    tokens_in   int NOT NULL DEFAULT 0,
    tokens_out  int NOT NULL DEFAULT 0,
    cost        double precision NOT NULL DEFAULT 0,  -- dollars, with the prices of that day
    cost_known  boolean NOT NULL DEFAULT true         -- false when a model has no price in tracing.py
);
CREATE INDEX IF NOT EXISTS steps_run ON steps (run_id);
"""

HUMAN = ("waiting", "answered")  # time that a person needed, not DevPilot


def setup(pool: ConnectionPool):
    with pool.connection() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(43)")  # two servers may start at the same time
        conn.execute(SCHEMA, prepare=False)  # several commands at once can't be prepared


def add_run(pool: ConnectionPool, run_id: str, kind: str, title: str):
    with pool.connection() as conn:
        conn.execute("INSERT INTO runs (id, kind, title, status) VALUES (%s, %s, %s, 'running')", (run_id, kind, title))


def set_status(pool: ConnectionPool, run_id: str, status: str):
    with pool.connection() as conn, conn.transaction():
        conn.execute("UPDATE runs SET status = %s WHERE id = %s", (status, run_id))
        # Nothing of this run is going on at this moment. A step that still says so died with its server.
        conn.execute("UPDATE steps SET status = 'stopped' WHERE run_id = %s AND status = 'running'", (run_id,))


def start_step(pool: ConnectionPool, run_id: str, name: str, detail: str) -> tuple[int | None, bool]:
    """Returns the id of the step, and whether it was waiting for a human."""
    with pool.connection() as conn:
        row = conn.execute(
            "UPDATE steps SET status = 'answered', ended_at = now() "
            "WHERE run_id = %s AND name = %s AND status = 'waiting' RETURNING id",
            (run_id, name),
        ).fetchone()
        if row:
            return row["id"], True
        # Runs from before these tables existed have no row in runs. They still work, but nothing is noted for them.
        row = conn.execute(
            "INSERT INTO steps (run_id, name, status, detail) SELECT id, %s, 'running', %s FROM runs WHERE id = %s "
            "RETURNING id",
            (name, detail, run_id),
        ).fetchone()
        return (row["id"] if row else None), False


def end_step(pool: ConnectionPool, step_id: int | None, status: str, detail: str, calls: list[dict]):
    with pool.connection() as conn:
        conn.execute(
            "UPDATE steps SET status = %s, detail = %s, models = %s, tokens_in = %s, tokens_out = %s, cost = %s, "
            "cost_known = %s, ended_at = CASE WHEN %s = 'waiting' THEN NULL ELSE coalesce(ended_at, now()) END "
            "WHERE id = %s",
            (
                status, detail, list(dict.fromkeys(call["model"] for call in calls)),
                sum(call["in"] for call in calls), sum(call["out"] for call in calls),
                sum(call["cost"] or 0 for call in calls), all(call["cost"] is not None for call in calls),
                status, step_id,
            ),
        )


def lay_out(steps: list[dict]) -> float:
    """Gives each step its place on a clock that runs only while DevPilot works. Returns the total on that clock.

    Steps can overlap (files of a pull request), and a human can take days to answer. So adding up the steps would
    be too much, and the time from start to end would be far too much.
    """
    clock, busy_until = 0.0, None
    for step in steps:
        start, seconds = step["started"], step["seconds"]
        if step["status"] in HUMAN:
            step["at"] = clock
            continue
        overlap = max(0.0, busy_until - start) if busy_until is not None else 0.0
        step["at"] = clock - overlap
        clock = max(clock, step["at"] + seconds)
        busy_until = max(busy_until or 0.0, start + seconds)
    return clock


def load_steps(pool: ConnectionPool, run_ids: list[str], running: set[str]) -> dict[str, list[dict]]:
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT run_id, name, status, detail, models, tokens_in, tokens_out, cost, cost_known, "
            "extract(epoch FROM started_at)::float AS started, "
            "extract(epoch FROM coalesce(ended_at, now()) - started_at)::float AS seconds "
            "FROM steps WHERE run_id = ANY(%s) ORDER BY started_at, id",
            (run_ids,),
        ).fetchall()
    steps = {run_id: [] for run_id in run_ids}
    for row in rows:
        run_id = row.pop("run_id")
        if row["status"] == "running" and run_id not in running:
            row["status"] = "stopped"
        if row["status"] == "stopped":
            row["seconds"] = 0.0  # nobody knows when its server died
        steps[run_id].append(row)
    return steps


def summary(steps: list[dict]) -> dict:
    return {
        "seconds": lay_out(steps),
        "tokens_in": sum(step["tokens_in"] for step in steps),
        "tokens_out": sum(step["tokens_out"] for step in steps),
        "cost": sum(step["cost"] for step in steps),
        "cost_known": all(step["cost_known"] for step in steps),
    }


def newest_runs(pool: ConnectionPool, limit: int) -> list[dict]:
    with pool.connection() as conn:
        ids = [row["id"] for row in conn.execute("SELECT id FROM runs ORDER BY created_at DESC LIMIT %s", (limit,))]
    # Look at the locks first. The other way round, a run that ends in between would look unfinished.
    running = locked_runs(pool, ids)
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id AS run_id, kind, title, status, created_at FROM runs WHERE id = ANY(%s) ORDER BY created_at DESC",
            (ids,),
        ).fetchall()
    steps = load_steps(pool, ids, running)
    for run in rows:
        run |= summary(steps[run["run_id"]])
        # What the sandbox said last. A finished run can still have tests that never ran.
        said = [step["detail"] for step in steps[run["run_id"]] if step["name"] == "run_in_sandbox"]
        run["test_status"] = said[-1] if said else ""
        if run["run_id"] in running:
            run["status"] = "running"
        elif run["status"] == "running":  # its server died before it could write the end
            run["status"] = "unfinished"
    return rows


def totals(pool: ConnectionPool) -> dict:
    """All runs ever, not only the newest ones."""
    with pool.connection() as conn:
        runs = conn.execute("SELECT count(*) AS runs FROM runs").fetchone()["runs"]
        by_step = conn.execute(
            "SELECT name, count(*) AS times, sum(tokens_in) AS tokens_in, sum(tokens_out) AS tokens_out, "
            "sum(cost) AS cost, bool_and(cost_known) AS cost_known "
            "FROM steps WHERE models <> '{}' GROUP BY name ORDER BY cost DESC, name"
        ).fetchall()
    return {
        "runs": runs,
        "cost": sum(step["cost"] for step in by_step),
        "cost_known": all(step["cost_known"] for step in by_step),
        "by_step": by_step,
    }
