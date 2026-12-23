import io
import json

from app import embeddings


def test_embed_request(monkeypatch):
    sent = {}

    class FakeBedrock:
        def invoke_model(self, modelId, body):
            sent.update(json.loads(body), model=modelId)
            return {"body": io.BytesIO(b'{"embedding": [0.5, 0.5], "inputTextTokenCount": 7}')}

        def close(self):
            pass

    monkeypatch.setattr(embeddings, "client", FakeBedrock)
    assert embeddings.embed("x" * 100_000) == [0.5, 0.5]
    assert len(sent.pop("inputText")) == embeddings.MAX_CHARS
    assert sent == {"dimensions": 1024, "normalize": True, "model": "amazon.titan-embed-text-v2:0"}
