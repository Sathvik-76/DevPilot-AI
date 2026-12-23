import json
import os
from concurrent.futures import ThreadPoolExecutor
from functools import cache

import boto3
from botocore.config import Config

from app import tracing

MODEL_ID = "amazon.titan-embed-text-v2:0"
DIMENSIONS = 1024
MAX_CHARS = 16_000  # Titan refuses more than 8,192 tokens. Code has about 3 characters per token.


@cache
def client():
    retries = Config(retries={"mode": "standard", "max_attempts": 6})  # wait and retry when throttled
    return boto3.Session().client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "us-east-1"), config=retries)


def embed(text: str) -> list[float]:
    body = {"inputText": text[:MAX_CHARS], "dimensions": DIMENSIONS, "normalize": True}
    response = client().invoke_model(modelId=MODEL_ID, body=json.dumps(body))
    answer = json.loads(response["body"].read())
    tracing.count(MODEL_ID, answer["inputTextTokenCount"], 0)
    return answer["embedding"]


def embed_all(texts: list[str]) -> list[list[float]]:
    # Titan takes one text per call, so we send a few calls at the same time.
    client()  # create it before the threads start
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(embed, texts))
