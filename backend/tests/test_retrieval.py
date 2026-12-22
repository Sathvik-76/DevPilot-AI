import hashlib

import pytest

from app import code_index, embeddings, llm
from app.code_index import index_project, merge, search
from evals import retrieval
from evals.retrieval_cases import CASES
from tests.test_api import client, pytestmark, wait  # noqa: F401  (needs Postgres, like the API tests)

FILES = {
    "Money.java": "public class Money { static int half(int cents) { return cents / 2; } }",
    "Mail.java": "public class Mail { void send(String to) { } }",
}
USES_MONEY = "class Shop { int sale(int price) { return Money.half(price); } }"


def fake_embed(text):
    # Not a real embedding: the same text gives the same vector, and that's enough here.
    digest = hashlib.sha256(text.encode()).digest()
    return [byte / 255 for byte in digest] * (embeddings.DIMENSIONS // 32)


@pytest.fixture(autouse=True)
def embedded(monkeypatch):
    texts = []
    monkeypatch.setattr(embeddings, "embed", lambda text: texts.append(text) or fake_embed(text))
    monkeypatch.setattr(embeddings, "client", lambda: None)
    code_index.setup()
    with code_index.connect() as conn:
        conn.execute("DELETE FROM code_chunks WHERE project LIKE 'test-%'")
        conn.execute("DELETE FROM source_files WHERE project LIKE 'test-%'")
    return texts


def test_only_changed_chunks_are_embedded_again(embedded):
    assert index_project("test-a", FILES) == {"files": 2, "chunks": 4, "embedded": 4}
    changed = FILES | {"Mail.java": FILES["Mail.java"].replace("{ }", "{ to.trim(); }")}
    assert index_project("test-a", changed)["embedded"] == 1  # the method, not the overview
    assert len(embedded) == 5


def test_reindexing_removes_deleted_files():
    index_project("test-a", FILES)
    index_project("test-a", {"Money.java": FILES["Money.java"]})
    assert {chunk["class_name"] for chunk in search("test-a", USES_MONEY)} == {"Money"}


def test_failed_indexing_keeps_the_old_version(monkeypatch):
    index_project("test-a", FILES)

    def refuse(text):
        raise RuntimeError("Bedrock refused")

    monkeypatch.setattr(embeddings, "embed", refuse)
    with pytest.raises(RuntimeError):
        index_project("test-a", {"New.java": "class New {}"})
    assert len(code_index.load_files("test-a")) == 2


def test_search_by_meaning_puts_the_closest_vector_first():
    index_project("test-a", FILES)
    query = "// Mail.java, method Mail.send\nvoid send(String to) { }"  # exactly what was embedded
    with code_index.connect() as conn:
        assert code_index.by_meaning(conn, "test-a", query)[0]["name"] == "send"


def test_search_by_name_puts_the_called_method_first():
    index_project("test-a", FILES)
    with code_index.connect() as conn:
        assert [c["name"] for c in code_index.by_name(conn, "test-a", USES_MONEY)] == ["half", "Money"]


def test_projects_are_separate():
    index_project("test-a", FILES)
    index_project("test-b", {"Other.java": "class Other {}"})
    assert [chunk["class_name"] for chunk in search("test-b", USES_MONEY)] == ["Other"]


def test_the_submitted_class_is_not_its_own_context():
    index_project("test-a", FILES)
    assert {chunk["class_name"] for chunk in search("test-a", FILES["Money.java"])} == {"Mail"}


def test_merge_prefers_what_both_lists_found():
    a, b, c = ({"id": i} for i in "abc")
    assert merge([a, b], [c, b]) == [b, a, c]


def test_agents_get_the_related_code(client, monkeypatch):  # noqa: F811
    prompts = []
    monkeypatch.setattr(llm, "ask", lambda job, system_prompt, prompt, **options: prompts.append(prompt) or "reply")
    assert client.put("/projects/test-a", json={"files": FILES}).json()["chunks"] == 4
    request = {"task": "review and write tests", "code": USES_MONEY, "project": "test-a"}
    run = wait(client, client.post("/runs", json=request))
    assert run["agents_run"] == ["retrieval", "review"]
    assert run["results"][0].startswith("retrieval: Money.half")
    assert len(prompts) == 2 and all("return cents / 2;" in prompt for prompt in prompts)


def test_unknown_project(client):  # noqa: F811
    request = {"task": "review", "code": USES_MONEY, "project": "test-missing"}
    assert client.post("/runs", json=request).status_code == 404


def test_every_expected_chunk_exists():
    index_project("test-shop", retrieval.shop_files())
    with code_index.connect() as conn:
        rows = conn.execute("SELECT class_name, name, kind FROM code_chunks WHERE project = 'test-shop'").fetchall()
    assert set().union(*(case.expected for case in CASES)) <= {retrieval.label(row) for row in rows}


def test_score():
    assert retrieval.score(["x", "a"], {"a", "b"}) == (0.5, 0.5)
    assert retrieval.score(["x"], {"a"}) == (0.0, 0.0)
