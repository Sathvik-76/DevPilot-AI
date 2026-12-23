import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from app import bedrock, tracing

MODEL_ID = "amazon.titan-embed-text-v2:0"
DIMENSIONS = 1024
MAX_CHARS = 16_000  # Titan refuses more than 8,192 tokens. Code has about 3 characters per token.


def client():
    # Titan answers in less than a second. Six attempts, because many calls at once can be refused for a moment.
    return bedrock.new_client(read_timeout=10, attempts=6)


def send(runtime, text: str) -> list[float]:
    body = {"inputText": text[:MAX_CHARS], "dimensions": DIMENSIONS, "normalize": True}
    response = runtime.invoke_model(modelId=MODEL_ID, body=json.dumps(body))
    answer = json.loads(response["body"].read())
    tracing.count(MODEL_ID, answer["inputTextTokenCount"], 0)
    return answer["embedding"]


def embed(text: str) -> list[float]:
    with closing(client()) as runtime:
        return send(runtime, text)


def embed_all(texts: list[str]) -> list[list[float]]:
    # Titan takes one text per call, so we send a few calls at the same time. They share one client.
    with closing(client()) as runtime, ThreadPoolExecutor(8) as pool:
        return list(pool.map(lambda text: send(runtime, text), texts))
