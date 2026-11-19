"""Claude through the official Anthropic SDK."""

import anthropic
from pydantic import BaseModel, ValidationError

from . import LLMError, Retryable, ledger

# If the model declines a request, the API retries it on a fallback model in the same call.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 64000


class AnthropicLLM:
    def __init__(self, model: str, api_key: str) -> None:
        self.model = model
        self.name = f"anthropic:{model}"
        self._client = anthropic.Anthropic(api_key=api_key)

    def structured[T: BaseModel](
        self, system: str, prompt: str, schema: type[T], effort: str = "high"
    ) -> T:
        text = self._ask(
            system,
            prompt,
            output_config={
                "effort": effort,
                "format": {"type": "json_schema", "schema": schema.model_json_schema()},
            },
        )
        try:
            return schema.model_validate_json(text)
        except ValidationError as error:
            raise LLMError(f"The answer did not fit {schema.__name__}.") from error

    def text(self, system: str, prompt: str) -> str:
        return self._ask(system, prompt, output_config={"effort": "medium"})

    def _ask(self, system: str, prompt: str, output_config: dict) -> str:
        # Streamed, because a long input with a long answer can outlast an HTTP timeout.
        # The system prompt is the stable part, so it is the part that is cached.
        try:
            with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                thinking={"type": "adaptive"},
                output_config=output_config,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": prompt}],
            ) as stream:
                message = stream.get_final_message()
            usage = getattr(message, "usage", None)
            if usage is not None:
                # Cached input is counted as input: an upper bound, since it costs less.
                ledger.record(
                    self.name,
                    (getattr(usage, "input_tokens", 0) or 0)
                    + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
                    + (getattr(usage, "cache_read_input_tokens", 0) or 0),
                    getattr(usage, "output_tokens", 0) or 0,
                )
        except anthropic.AuthenticationError as error:
            raise LLMError("The LLM API key was rejected.") from error
        except anthropic.RateLimitError as error:
            raise Retryable("The LLM API rate limit was hit. Try again later.") from error
        except anthropic.APIStatusError as error:
            busy = error.status_code >= 500
            raise (Retryable if busy else LLMError)(
                f"The LLM API answered with status {error.status_code}."
            ) from error
        except anthropic.APIConnectionError as error:
            raise Retryable("The LLM API could not be reached.") from error

        if message.stop_reason == "refusal":
            raise LLMError("The model declined the request.")
        if message.stop_reason == "max_tokens":
            raise LLMError("The answer was cut off at the token limit.")
        return "".join(block.text for block in message.content if block.type == "text")
