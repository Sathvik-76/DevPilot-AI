# Stores a project's code chunks with their embeddings in Postgres, and searches them.
import hashlib

import psycopg
from psycopg.rows import dict_row

from app import embeddings
from app.chunker import Chunk, chunk_file, names_in
from app.db import DATABASE_URL

# No vector index on purpose. Postgres compares the query with every chunk of one project, which is
# exact and fast for thousands of chunks. An HNSW index is faster for millions, but can miss results.
SCHEMA = f"""
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS source_files (
    project text NOT NULL,
    path    text NOT NULL,
    content text NOT NULL,
    PRIMARY KEY (project, path)
);
CREATE TABLE IF NOT EXISTS code_chunks (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    project    text NOT NULL,
    path       text NOT NULL,
    class_name text NOT NULL,
    name       text NOT NULL,
    kind       text NOT NULL,
    line       int  NOT NULL,
    text       text NOT NULL,
    hash       text NOT NULL,
    embedding  vector({embeddings.DIMENSIONS}) NOT NULL
);
CREATE INDEX IF NOT EXISTS code_chunks_project ON code_chunks (project);
"""

COLUMNS = "id, path, class_name, name, kind, line, text"


def connect():
    # Its own connection, so a search never waits for one that a running graph is holding.
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10)


def setup():
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(42)")  # two servers may start at the same time
        conn.execute(SCHEMA)


def chunk_hash(chunk: Chunk) -> str:
    # The model is part of the hash: vectors from different models can't be compared.
    return hashlib.sha256(f"{embeddings.MODEL_ID}\n{chunk.embed_text}".encode()).hexdigest()


def to_sql(vector: list[float]) -> str:
    return "[" + ",".join(map(str, vector)) + "]"


def index_project(project: str, files: dict[str, str]) -> dict:
    """Replaces everything stored for this project. Only pays for chunks that changed."""
    chunks = [chunk for path, code in files.items() for chunk in chunk_file(path, code)]
    hashes = [chunk_hash(chunk) for chunk in chunks]
    with connect() as conn:
        rows = conn.execute("SELECT hash, embedding::text FROM code_chunks WHERE project = %s", (project,))
        vectors = {row["hash"]: row["embedding"] for row in rows}

    new = {h: chunk.embed_text for h, chunk in zip(hashes, chunks) if h not in vectors}
    vectors |= dict(zip(new, map(to_sql, embeddings.embed_all(list(new.values())))))

    # One transaction: a search sees the old version or the new one, never half of each.
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('index ' || %s, 0))", (project,))
        conn.execute("DELETE FROM code_chunks WHERE project = %s", (project,))
        conn.execute("DELETE FROM source_files WHERE project = %s", (project,))
        with conn.cursor() as cursor:
            cursor.executemany("INSERT INTO source_files VALUES (%s, %s, %s)", [(project, *f) for f in files.items()])
            cursor.executemany(
                "INSERT INTO code_chunks (project, path, class_name, name, kind, line, text, hash, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)",
                [(project, c.path, c.class_name, c.name, c.kind, c.line, c.text, h, vectors[h])
                 for c, h in zip(chunks, hashes)],
            )
    return {"files": len(files), "chunks": len(chunks), "embedded": len(new)}


def load_files(project: str) -> list[str]:
    with connect() as conn:
        rows = conn.execute("SELECT content FROM source_files WHERE project = %s ORDER BY path", (project,))
        return [row["content"] for row in rows]


def exists(project: str) -> bool:
    with connect() as conn:
        return bool(conn.execute("SELECT 1 FROM source_files WHERE project = %s LIMIT 1", (project,)).fetchone())


def by_meaning(conn, project: str, code: str, limit: int = 20) -> list[dict]:
    """Embedding search: finds code that does something similar, whatever it is called."""
    vector = to_sql(embeddings.embed(code))
    return conn.execute(
        f"SELECT {COLUMNS} FROM code_chunks WHERE project = %s AND class_name <> ALL(%s) "
        "ORDER BY embedding <=> %s::vector, id LIMIT %s",  # <=> is cosine distance
        (project, list(names_in(code).declared), vector, limit),
    ).fetchall()


def by_name(conn, project: str, code: str, limit: int = 20) -> list[dict]:
    """Name search: finds the classes and methods this code uses. Free, no model involved."""
    names = names_in(code)
    return conn.execute(
        f"SELECT {COLUMNS} FROM ("
        "  SELECT *, 2 * (class_name = ANY(%s))::int + (kind = 'method' AND name = ANY(%s))::int AS score"
        "  FROM code_chunks WHERE project = %s AND class_name <> ALL(%s)"
        ") scored WHERE score > 0 ORDER BY score DESC, kind, id LIMIT %s",
        (list(names.types), list(names.calls), project, list(names.declared), limit),
    ).fetchall()


def merge(*rankings: list[dict]) -> list[dict]:
    """Reciprocal rank fusion: adds 1 / (60 + rank) from each list, so being high in both lists wins."""
    scores, chunks = {}, {}
    for ranking in rankings:
        for rank, chunk in enumerate(ranking, start=1):
            chunks[chunk["id"]] = chunk
            scores[chunk["id"]] = scores.get(chunk["id"], 0) + 1 / (60 + rank)
    return [chunks[i] for i in sorted(chunks, key=lambda i: -scores[i])]


def search(project: str, code: str, limit: int = 5) -> list[dict]:
    with connect() as conn:
        return merge(by_name(conn, project, code), by_meaning(conn, project, code))[:limit]
