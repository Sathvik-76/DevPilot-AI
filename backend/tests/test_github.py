import json

import httpx
import pytest

from app import github

PULL = {"repo": "o/r", "number": 7, "commit": "abc1234def", "changed_files": 6}


@pytest.fixture
def web(monkeypatch):
    # Real httpx requests, answered by our own function instead of the network.
    real_client, sent, answers = httpx.Client, [], {}

    def answer(request):
        sent.append(request)
        reply = answers.get((request.method, request.url.path), httpx.Response(404))
        return reply(request) if callable(reply) else reply

    monkeypatch.setattr(httpx, "Client", lambda **options: real_client(transport=httpx.MockTransport(answer), **options))
    monkeypatch.delenv(github.TOKEN, raising=False)
    return sent, answers


@pytest.mark.parametrize("url, expected", [
    ("https://github.com/o/r.x/pull/7", ("o/r.x", 7)),
    ("https://github.com/o/r/pull/7/files?w=1", ("o/r", 7)),
    ("https://github.com.evil.example/o/r/pull/7", None),
    ("https://evil.example/https://github.com/o/r/pull/7", None),
    ("http://169.254.169.254/latest/meta-data", None),
    ("https://github.com/o/r/issues/7", None),
])
def test_only_github_links(url, expected):
    assert github.parse_url(url) == expected


def test_loads_changed_java_files(web):
    sent, answers = web
    answers["GET", "/repos/o/r/pulls/7/files"] = httpx.Response(200, json=[
        {"filename": "src/A b.java", "status": "modified", "patch": "@@ -1 +1 @@\n-x\n+y"},
        {"filename": "Gone.java", "status": "removed", "patch": "@@ -1 +0,0 @@\n-x"},
        {"filename": "Moved.java", "status": "renamed"},
        {"filename": "Huge.java", "status": "added", "patch": "@@ -0,0 +1 @@\n+x"},
        {"filename": "README.md", "status": "modified", "patch": "@@ -1 +1 @@\n-x\n+y"},
    ])
    answers["GET", "/repos/o/r/contents/src/A b.java"] = httpx.Response(200, text="y")
    answers["GET", "/repos/o/r/contents/Huge.java"] = httpx.Response(200, text="x" * (github.MAX_BYTES + 1))
    files, skipped = github.load_java_files(PULL)
    assert files == [{"path": "src/A b.java", "code": "y", "patch": "@@ -1 +1 @@\n-x\n+y"}]
    assert skipped == ["1 files after the first 5", "Moved.java: GitHub shows no changed lines", "Huge.java: too big"]
    assert sent[1].url.params["ref"] == "abc1234def"  # the pinned commit, not the newest one
    assert "Authorization" not in sent[0].headers


def test_posts_once(web, monkeypatch):
    sent, answers = web
    monkeypatch.setenv(github.TOKEN, "secret")
    path, reviews = "/repos/o/r/pulls/7/reviews", []

    def create(request):
        review = json.loads(request.content)
        reviews.append({"body": review["body"], "html_url": f"https://github.com/o/r/pull/7#{len(reviews)}"})
        return httpx.Response(200, json=reviews[-1])

    answers["GET", path] = lambda r: httpx.Response(200, json=reviews if r.url.params["page"] == "1" else [])
    answers["POST", path] = create
    comments = [{"path": "A.java", "line": 1, "body": "x"}]
    first = github.post_review(PULL, "hi", comments, "run-1")
    assert github.post_review(PULL, "hi", comments, "run-1") == first  # resumed after a crash: not posted again
    assert len(reviews) == 1
    assert github.post_review(PULL, "hi", comments, "run-2") != first
    posted = json.loads(next(request for request in sent if request.method == "POST").content)
    assert (posted["event"], posted["commit_id"]) == ("COMMENT", "abc1234def")
    assert posted["comments"] == [{"path": "A.java", "line": 1, "body": "x", "side": "RIGHT"}]
    assert sent[0].headers["Authorization"] == "Bearer secret"
