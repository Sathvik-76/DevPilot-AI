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