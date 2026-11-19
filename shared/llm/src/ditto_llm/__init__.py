"""One interface to a large LLM, whoever provides it (PLAN.md: provider-agnostic).

The rest of Ditto asks for two things only: a structured answer that fits a
schema, or plain text. Which provider and model answer is decided by the
environment: LLM_PROVIDER, LLM_MODEL, LLM_API_KEY.
"""

import os
import time
from collections.abc import Callable
from typing import Protocol

from pydantic import BaseModel

__version__ = "0.2.0"

PROVIDERS = ("openai", "anthropic")
DEFAULT_MODELS = {"openai": "gpt-6-luna", "anthropic": "claude-opus-5-5"}
DEFAULT_PROVIDER = "anthropic"

# US dollars per million tokens (input, output), for the cost shown before a paid step.
# Only models whose price we have checked; for others the cost is shown as unknown.
PRICES_PER_MILLION: dict[str, tuple[float, float]] = {"gpt-6-luna": (0.10, 0.50)}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """The price of that many tokens on `model` ("gpt-6-luna" or "openai:gpt-6-luna")."""
    price = PRICES_PER_MILLION.get(model.split(":", 1)[-1])
    if price is None:
        return None
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000


class LLMError(RuntimeError):
    """The model did not give a usable answer. The message never quotes the prompt."""


class Retryable(LLMError):
    """Worth trying again in a moment: a rate limit, a busy server, a dropped connection."""


# The pauses before each new try of a call the provider was too busy for, in seconds.
RETRY_PAUSES = (4, 10, 25, 60)


def patiently[T](call: Callable[[], T], pauses: tuple[float, ...] | None = None) -> T:
    """The call, tried again after growing pauses while the provider is too busy for it
    (Retryable). Any other error is raised at once, and so is the last Retryable."""
    for pause in (*(RETRY_PAUSES if pauses is None else pauses), None):
        try:
            return call()
        except Retryable:
            if pause is None:
                raise
            time.sleep(pause)
    raise AssertionError("unreachable")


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


from . import ledger as ledger  # noqa: E402  (what each call really used)
