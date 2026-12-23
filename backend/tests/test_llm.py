import json

import boto3
import pytest
from botocore.stub import Stubber

from app import llm, tracing

HAIKU_45 = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
SONNET = "global.anthropic.claude-sonnet-5-6"
SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}
ask = llm.ask  # the real one: conftest replaces it in every test


@pytest.fixture
def bedrock(monkeypatch):
    # boto3's own client without the network, so a misspelled field still fails the test.
    client = boto3.client("bedrock-runtime", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="x")
    monkeypatch.setattr(llm, "client", lambda max_tokens: client)
    monkeypatch.setenv("BEDROCK_MODEL_ID", HAIKU_45)
    for job in llm.EFFORT:
        monkeypatch.delenv(f"{job.upper()}_MODEL_ID", raising=False)
    sent = []  # what LangChain really gives to boto3
    client.meta.events.register("provide-client-params.bedrock-runtime.Converse", lambda params, **_: sent.append(params))
    with Stubber(client) as stub:
        def answer(*blocks, stop="end_turn"):
            stub.add_response("converse", {
                "output": {"message": {"role": "assistant", "content": list(blocks)}},
                "stopReason": stop,
                "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
                "metrics": {"latencyMs": 1},
            })
            return sent
        yield answer


def test_each_job_can_have_its_own_model(bedrock, monkeypatch):
    monkeypatch.setenv("REVIEW_MODEL_ID", SONNET)
    assert llm.model_for("review") == SONNET
    assert llm.model_for("test_gen") == HAIKU_45


def test_tokens_are_counted_for_the_step(bedrock):
    bedrock({"text": "hi"})
    token = tracing.calls.set([])
    ask("review", "system", "prompt", max_tokens=50)
    assert tracing.calls.get() == [{"model": HAIKU_45, "in": 1, "out": 1, "cost": pytest.approx(0.000006)}]
    tracing.calls.reset(token)


def test_haiku_45_gets_a_temperature_and_no_effort(bedrock):
    sent = bedrock({"text": "hi"})
    assert ask("review", "system", "prompt", max_tokens=50) == "hi"
    assert sent[0]["inferenceConfig"] == {"maxTokens": 50, "temperature": 0}
    assert "outputConfig" not in sent[0]


def test_newer_models_get_an_effort_and_no_temperature(bedrock, monkeypatch):
    monkeypatch.setenv("REVIEW_MODEL_ID", SONNET)
    thinking = {"reasoningContent": {"reasoningText": {"text": "", "signature": "abc"}}}
    sent = bedrock(thinking, {"text": "hi"})
    assert ask("review", "system", "prompt", max_tokens=50) == "hi"  # not the thinking
    assert sent[0]["inferenceConfig"] == {"maxTokens": 50}
    assert sent[0]["outputConfig"] == {"effort": "medium"}


def test_schema_gives_a_dict(bedrock):
    sent = bedrock({"text": '{"agents": []}'})
    assert ask("supervisor", "system", "prompt", max_tokens=50, schema=SCHEMA) == {"agents": []}
    assert json.loads(sent[0]["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["schema"]) == SCHEMA


@pytest.mark.parametrize("blocks, message", [
    ([], "no answer"),
    ([{"text": '{"agents": ["rev'}], "broken JSON"),
])
def test_unusable_answers(bedrock, blocks, message):
    bedrock(*blocks, stop="max_tokens")
    with pytest.raises(llm.BadReply, match=message):
        ask("supervisor", "system", "prompt", max_tokens=5, schema=SCHEMA)
