# The one place that talks to Claude on Bedrock, through LangChain. Every call says which job it is for,
# and each job can have its own model.
import json
import logging
import os
from contextlib import closing

from langchain_aws import ChatBedrockConverse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app import bedrock, langsmith_setup, tracing

log = logging.getLogger("devpilot.llm")
langsmith_setup.setup()  # before the first call: LangChain reads the setting once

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


def chat_model(job: str, max_tokens: int, schema: dict | None, runtime) -> ChatBedrockConverse:
    model = model_for(job)
    options, output = {}, {}
    if "claude-haiku-4-5" in model:
        options["temperature"] = 0        # steadier answers, but newer models refuse this setting
    else:
        output["effort"] = EFFORT[job]    # the newer setting, which Haiku 4.5 refuses
    if schema:
        # Bedrock then only lets the model write JSON that fits the schema.
        json_schema = {"name": job, "schema": json.dumps(schema)}
        output["textFormat"] = {"type": "json_schema", "structure": {"jsonSchema": json_schema}}
    return ChatBedrockConverse(
        model=model,
        max_tokens=max_tokens,            # for newer models, this includes their thinking
        output_config=output or None,
        client=runtime,
        bedrock_client=runtime,           # only used for a kind of model we don't have, but it would create one per call
        **options,
    )


def send(job: str, model: ChatBedrockConverse, messages: list) -> AIMessage:
    reply = model.invoke(messages, {"run_name": job})  # the name LangSmith shows
    used = reply.usage_metadata
    log.info("%s: %s, %s tokens in, %s out", job, model.model_id, used["input_tokens"], used["output_tokens"])
    tracing.count(model.model_id, used["input_tokens"], used["output_tokens"])
    return reply


def ask(job: str, system_prompt: str, prompt: str, max_tokens: int, schema: dict | None = None):
    """Returns the answer as text, or as a dict when a JSON schema is given."""
    with closing(client(max_tokens)) as runtime:
        model = chat_model(job, max_tokens, schema, runtime)
        # Plain messages, not a prompt template: a template would read the { } in Java code as its own placeholders.
        reply = send(job, model, [SystemMessage(system_prompt), HumanMessage(prompt)])

    text = reply.text  # without the thinking, which some models send first
    stop = reply.response_metadata["stopReason"]
    if not text:
        raise BadReply(f"{model.model_id} gave no answer for {job} (stop reason: {stop})")
    if not schema:
        return text
    try:
        return json.loads(text)
    except json.JSONDecodeError:  # cut off at max_tokens, for example
        raise BadReply(f"{model.model_id} gave broken JSON for {job} (stop reason: {stop})")
