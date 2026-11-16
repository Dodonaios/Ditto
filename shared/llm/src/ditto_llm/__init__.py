"""One interface to a large LLM, whoever provides it (PLAN.md: provider-agnostic).

The rest of Ditto asks for two things only: a structured answer that fits a
schema, or plain text. Which provider and model answer is decided by the
environment: LLM_PROVIDER, LLM_MODEL, LLM_API_KEY.
"""

import os
from typing import Protocol

from pydantic import BaseModel

__version__ = "0.2.0"

PROVIDERS = ("openai", "anthropic")
DEFAULT_MODELS = {"openai": "gpt-6-luna", "anthropic": "claude-opus-5-5"}
DEFAULT_PROVIDER = "anthropic"


class LLMError(RuntimeError):
    """The model did not give a usable answer. The message never quotes the prompt."""


class LLM(Protocol):
    name: str  # "provider:model", written into what the model produces

    def structured[T: BaseModel](
        self, system: str, prompt: str, schema: type[T], effort: str = "high"
    ) -> T:
        """An answer that validates against `schema`. Lower effort answers faster."""
        ...

    def text(self, system: str, prompt: str) -> str:
        """A plain text answer."""
        ...


def provider_for(key: str) -> str:
    """The provider a key belongs to, from its prefix, when LLM_PROVIDER is not set."""
    if key.startswith("sk-ant-"):
        return "anthropic"
    if key.startswith("sk-"):
        return "openai"
    return DEFAULT_PROVIDER


def from_env() -> LLM | None:
    """The configured model, or None when no key is set (a clean clone has none)."""
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        return None
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower() or provider_for(key)
    if provider not in PROVIDERS:
        raise LLMError(f"Unknown LLM_PROVIDER: {provider!r}. Supported: {', '.join(PROVIDERS)}.")
    model = os.environ.get("LLM_MODEL", "").strip() or DEFAULT_MODELS[provider]
    if provider == "openai":
        from .openai import OpenAILLM

        return OpenAILLM(model=model, api_key=key)
    from .anthropic import AnthropicLLM

    return AnthropicLLM(model=model, api_key=key)
