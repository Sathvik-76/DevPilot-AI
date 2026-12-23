import io

import pytest
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app import code_index, embeddings, storage
from tests.test_api import client, decide, pytestmark, start, wait  # noqa: F401  (needs Postgres, like the API tests)
from tests.test_retrieval import FILES, USES_MONEY, embedded  # noqa: F401


def test_the_report_has_everything(client):  # noqa: F811
    run = start(client)
    assert client.get(f"/runs/{run['run_id']}/report").status_code == 404  # it still waits for a human
    wait(client, decide(client, run, approved=True))
    report = client.get(f"/runs/{run['run_id']}/report")
    assert report.headers["content-type"].startswith("text/markdown")
    for part in ("# review and write tests", "review: fake reply", "test_gen: tests pass", "class A {}"):
        assert part in report.text


def test_only_run_ids_have_a_report(client, tmp_path):  # noqa: F811
    (tmp_path / "secret").write_text("secret")
    for run_id in ("..%2Fsecret", "unknown"):
        assert client.get(f"/runs/{run_id}/report").status_code in (404, 422)


def test_a_failed_save_can_be_resumed(client, monkeypatch):  # noqa: F811
    def fail(key, text):
        raise ClientError({"Error": {"Code": "SlowDown"}}, "PutObject")

    with monkeypatch.context() as broken:
        broken.setattr(storage, "write", fail)
        run = start(client, "review")
    assert run["status"] == "unfinished"
    done = wait(client, client.post(f"/runs/{run['run_id']}/resume"))
    assert (done["status"], len(done["results"])) == ("finished", 1)  # the review was not paid for again
    assert client.get(f"/runs/{run['run_id']}/report").status_code == 200


def test_a_lost_index_is_made_again_from_the_upload(client):  # noqa: F811
    client.put("/projects/test-lost", json={"files": FILES})
    with code_index.connect() as conn:  # what "devpilot.sh down" does
        conn.execute("DELETE FROM code_chunks WHERE project = 'test-lost'")
        conn.execute("DELETE FROM source_files WHERE project = 'test-lost'")
    assert "half" in client.post("/projects/test-lost/search", json={"query": USES_MONEY}).json()["code"]
    request = {"task": "review", "code": USES_MONEY, "project": "test-lost"}
    assert wait(client, client.post("/runs", json=request))["results"][0].startswith("retrieval: Money.half")
    assert client.post("/runs", json=request | {"project": "test-never"}).status_code == 404


def test_a_project_name_is_never_a_path(tmp_path):
    storage.save_project("../../escaped", {"A.java": "class Ä {}"})
    assert [file.parent for file in tmp_path.rglob("*.json")] == [tmp_path / "projects"]
    assert storage.load_project("../../escaped") == {"A.java": "class Ä {}"}


def test_s3(monkeypatch):
    monkeypatch.setenv("FILES_BUCKET", "files")
    monkeypatch.setenv("FILES_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "fake")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "fake")
    storage.client.cache_clear()
    where = {"Bucket": "files", "Key": "a.md"}
    with Stubber(storage.client()) as s3:
        s3.add_response("put_object", {}, where | {"Body": "é".encode()})
        s3.add_response("get_object", {"Body": StreamingBody(io.BytesIO("é".encode()), 2)}, where)
        s3.add_client_error("get_object", "NoSuchKey")
        s3.add_client_error("get_object", "AccessDenied")
        storage.write("a.md", "é")
        assert storage.read("a.md") == "é"
        assert storage.read("a.md") is None
        with pytest.raises(ClientError):  # a missing right must not look like a missing file
            storage.read("a.md")
    storage.client.cache_clear()
