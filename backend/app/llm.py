# The one place that talks to Claude on Bedrock. Every call says which job it is for,
# and each job can have its own model.
import json
import logging
import os
from contextlib import closing

from app import bedrock, tracing

log = logging.getLogger("devpilot.llm")

# How hard a model thinks before it answers. Picking agents is easy, reading code is not.
EFFORT = {"supervisor": "low", "review": "medium", "test_gen": "medium", "debug": "medium", "docs": "low",
          "pr_review": "medium"}


class BadReply(Exception):
    """The model answered, but not with something we can use."""


def model_for(job: str) -> str:
    # REVIEW_MODEL_ID and so on. A job without its own setting uses BEDROCK_MODEL_ID.
    return os.getenv(f"{job.upper()}_MODEL_ID") or os.environ["BEDROCK_MODEL_ID"]


def client(max_tokens: int):
    # The whole answer comes at once, so the wait depends on how long it may get. Haiku 4.5 writes about 200 tokens
    # a second. We count with half of that, plus time to start. After that the call hangs, and is tried again.
    # Bedrock may need 90 seconds for a schema it sees for the first time. The four attempts together leave room for that.
    return bedrock.new_client(read_timeout=30 + max_tokens / 100, attempts=4)


def send(job: str, request: dict) -> dict:
    with closing(client(request["inferenceConfig"]["maxTokens"])) as runtime:
        response = runtime.converse(**request)
    used = response["usage"]
    log.info("%s: %s, %s tokens in, %s out", job, request["modelId"], used["inputTokens"], used["outputTokens"])
    tracing.count(request["modelId"], used["inputTokens"], used["outputTokens"])
    return response


def ask(job: str, system_prompt: str, prompt: str, max_tokens: int, schema: dict | None = None):
    """Returns the answer as text, or as a dict when a JSON schema is given."""
    model = model_for(job)
    limits = {"maxTokens": max_tokens}  # for newer models, this includes their thinking
    output = {}
    if "claude-haiku-4-5" in model:
        limits["temperature"] = 0         # steadier answers, but newer models refuse this setting
    else:
        output["effort"] = EFFORT[job]    # the newer setting, which Haiku 4.5 refuses
    if schema:
        # Bedrock then only lets the model write JSON that fits the schema.
        json_schema = {"name": job, "schema": json.dumps(schema)}
        output["textFormat"] = {"type": "json_schema", "structure": {"jsonSchema": json_schema}}

    request = {
        "modelId": model,
        "system": [{"text": system_prompt}],
        "messages": [{"role": "user", "content": [{"text": prompt}]}],
        "inferenceConfig": limits,
    }
    if output:
        request["outputConfig"] = output
    response = send(job, request)

    # A model that thinks first sends its thinking as an extra block, so we pick the text blocks.
    text = "".join(block.get("text", "") for block in response["output"]["message"]["content"])
    if not text:
        raise BadReply(f"{model} gave no answer for {job} (stop reason: {response['stopReason']})")
    if not schema:
        return text
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # cut off at max_tokens, for example
        raise BadReply(f"{model} gave broken JSON for {job} (stop reason: {response['stopReason']})")
