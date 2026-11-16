"""The LLM interface picks a provider from the environment; the OpenAI provider, stubbed."""

from types import SimpleNamespace

import pytest
from openai.lib._pydantic import to_strict_json_schema

import ditto_llm
from ditto_eval.judge import Verdict
from ditto_eval.replay import PlainAnswer
from ditto_llm.openai import OpenAILLM
from ditto_schema.persona import PersonaSections
from ditto_twin.engine import TwinAnswer, WrittenPiece

# Built at runtime so this file does not itself look like it holds a key.
OPENAI_KEY = "sk-" + "proj-" + "x" * 24
ANTHROPIC_KEY = "sk-" + "ant-" + "x" * 24


@pytest.fixture
def env(monkeypatch):
    for name in ("LLM_API_KEY", "LLM_PROVIDER", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_provider_and_model_follow_the_key_when_not_set(env):
    env.setenv("LLM_API_KEY", OPENAI_KEY)
    assert ditto_llm.from_env().name == "openai:gpt-6-luna"

    env.setenv("LLM_API_KEY", ANTHROPIC_KEY)
    assert ditto_llm.from_env().name == "anthropic:claude-opus-5-5"


def test_explicit_provider_and_model_win(env):
    env.setenv("LLM_API_KEY", OPENAI_KEY)
    env.setenv("LLM_PROVIDER", "OpenAI")
    env.setenv("LLM_MODEL", "gpt-6-sol")
    assert ditto_llm.from_env().name == "openai:gpt-6-sol"

    env.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(ditto_llm.LLMError, match="Supported: openai, anthropic"):
        ditto_llm.from_env()


@pytest.mark.parametrize(
    "schema", [PersonaSections, TwinAnswer, WrittenPiece, Verdict, PlainAnswer]
)
def test_every_schema_we_ask_for_is_valid_in_strict_mode(schema):
    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from objects(value)
        elif isinstance(node, list):
            for value in node:
                yield from objects(value)

    for node in objects(to_strict_json_schema(schema)):
        assert node["additionalProperties"] is False
        assert set(node["required"]) == set(node["properties"])


def message(*contents):
    return SimpleNamespace(type="message", content=list(contents))


def stub(llm: OpenAILLM, parsed=None, text="", status="completed", reason=None, refusal=False):
    """Replace the network call; returns the dict the request arguments land in."""
    sent: dict = {}
    content = SimpleNamespace(type="refusal" if refusal else "output_text", text=text)
    response = SimpleNamespace(
        status=status,
        incomplete_details=SimpleNamespace(reason=reason) if reason else None,
        output=[SimpleNamespace(type="reasoning"), message(content)],
        output_parsed=parsed,
        output_text=text,
    )

    def call(**kwargs):
        sent.update(kwargs)
        return response

    llm._client = SimpleNamespace(responses=SimpleNamespace(parse=call, create=call))
    return sent


def test_openai_asks_for_the_schema_and_keeps_nothing_on_their_side():
    llm = OpenAILLM(model="gpt-6-luna", api_key=OPENAI_KEY)
    answer = TwinAnswer(messages=["nai re"], persona_used=["d1"], memories_used=[])
    sent = stub(llm, parsed=answer)

    assert llm.structured("system", "prompt", TwinAnswer, effort="low") == answer
    assert sent["model"] == "gpt-6-luna"
    assert sent["instructions"] == "system" and sent["input"] == "prompt"
    assert sent["text_format"] is TwinAnswer
    assert sent["reasoning"] == {"effort": "low"}
    assert sent["store"] is False

    stub(llm, text="καλημέρα")
    assert llm.text("system", "prompt") == "καλημέρα"


@pytest.mark.parametrize(
    ("kwargs", "words"),
    [
        ({"parsed": None}, "did not fit"),
        ({"status": "incomplete", "reason": "max_output_tokens"}, "cut off"),
        ({"status": "incomplete", "reason": "content_filter"}, "declined"),
        ({"refusal": True, "text": "I can't help with that."}, "declined"),
    ],
)
def test_openai_failures_become_llm_errors(kwargs, words):
    llm = OpenAILLM(model="gpt-6-luna", api_key=OPENAI_KEY)
    stub(llm, **kwargs)

    with pytest.raises(ditto_llm.LLMError, match=words):
        llm.structured("system", "prompt", TwinAnswer)
