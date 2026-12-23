import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread

import pytest

from app import embeddings, llm
from tests.test_llm import HAIKU_45


@pytest.fixture
def forgetful_network(monkeypatch):
    """A Bedrock behind a network that drops idle connections: only the first call on each one gets an answer."""
    stop = Event()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # keeps connections open, like the real one
        answered = False

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.answered:
                stop.wait(30)
                return
            self.answered = True
            answer = {"embedding": [0.5], "inputTextTokenCount": 1} if "titan" in self.path else {
                "output": {"message": {"role": "assistant", "content": [{"text": "hi"}]}}, "stopReason": "end_turn",
                "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2}, "metrics": {"latencyMs": 1},
            }
            body = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    Thread(target=server.serve_forever, daemon=True).start()
    for name, value in {
        "AWS_ENDPOINT_URL_BEDROCK_RUNTIME": f"http://127.0.0.1:{server.server_port}", "NO_PROXY": "127.0.0.1",
        "AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x",
    }.items():
        monkeypatch.setenv(name, value)
    yield
    stop.set()
    server.shutdown()


def test_no_call_uses_an_old_connection(forgetful_network, monkeypatch):
    monkeypatch.setattr(llm.bedrock, "session", llm.bedrock.boto3.Session)  # not one with other credentials
    request = {
        "modelId": HAIKU_45, "messages": [{"role": "user", "content": [{"text": "hi"}]}],
        "inferenceConfig": {"maxTokens": 10},
    }
    for _ in range(3):
        assert llm.send("review", request)["stopReason"] == "end_turn"
        assert embeddings.embed("class A {}") == [0.5]


def test_long_answers_get_more_time():
    waits = [llm.client(tokens).meta.config.read_timeout for tokens in (1000, 12000)]
    assert waits == [40, 150]
