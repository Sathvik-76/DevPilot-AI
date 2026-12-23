import os
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://devpilot:devpilot@localhost:5433/devpilot")


@contextmanager
def open_db():
    # PostgresSaver needs autocommit and dict rows on every connection.
    options = {"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0}
    # Replaces connections that died, e.g. after a database restart.
    check = ConnectionPool.check_connection
    with ConnectionPool(DATABASE_URL, kwargs=options, check=check, min_size=1, max_size=10, timeout=10) as pool:
        saver = PostgresSaver(pool)
        saver.setup()  # creates the checkpoint tables the first time
        yield pool, saver


@contextmanager
def run_lock(pool: ConnectionPool, run_id: str):
    # Postgres drops this lock by itself if our process dies, so a crash can't leave it stuck.
    with pool.connection() as conn:
        row = conn.execute("SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS locked", (run_id,)).fetchone()
        try:
            yield row["locked"]
        finally:
            if row["locked"]:
                conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (run_id,))


def locked_runs(pool: ConnectionPool, run_ids: list[str]) -> set[str]:
    """The runs that some server is working on right now."""
    # Only looks. Trying to take the lock here could make a real request for it fail.
    # Postgres shows the lock's 64-bit number as two halves, so we put them back together.
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT id FROM unnest(%s::text[]) AS id JOIN pg_locks "
            "ON (classid::bigint << 32) | objid::bigint = hashtextextended(id, 0) "
            "WHERE locktype = 'advisory' AND granted AND objsubid = 1 "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())",
            (run_ids,),
        ).fetchall()
    return {row["id"] for row in rows}
