"""One interface to a large LLM, whoever provides it (PLAN.md: provider-agnostic).

The rest of Ditto asks for two things only: a structured answer that fits a
schema, or plain text. Which provider and model answer is decided by the
environment: LLM_PROVIDER, LLM_MODEL, LLM_API_KEY.
"""

import os
from typing import Protocol

from pydantic import BaseModel

__version__ = "0.1.0"

DEFAULT_PROVIDER = "anthropic"
DEFAULT_MODEL = "claude-opus-5-5"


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


def from_env() -> LLM | None:
    """The configured model, or None when no key is set (a clean clone has none)."""
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        return None
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower() or DEFAULT_PROVIDER
    model = os.environ.get("LLM_MODEL", "").strip() or DEFAULT_MODEL
    if provider == "anthropic":
        from .anthropic import AnthropicLLM

        return AnthropicLLM(model=model, api_key=key)
    raise LLMError(f"Unknown LLM_PROVIDER: {provider!r}. Supported: anthropic.")
