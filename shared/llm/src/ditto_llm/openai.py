"""OpenAI models through the official OpenAI SDK and the Responses API."""

import openai
from pydantic import BaseModel, ValidationError

from . import LLMError, Retryable, ledger

MAX_OUTPUT_TOKENS = 64000
# A long footprint with a long answer can take minutes.
TIMEOUT_SECONDS = 900


class OpenAILLM:
    def __init__(self, model: str, api_key: str) -> None:
        self.model = model
        self.name = f"openai:{model}"
        self._client = openai.OpenAI(api_key=api_key, timeout=TIMEOUT_SECONDS)

    def structured[T: BaseModel](
        self, system: str, prompt: str, schema: type[T], effort: str = "high"
    ) -> T:
        response = self._call(
            self._client.responses.parse, system, prompt, effort, text_format=schema
        )
        if response.output_parsed is None:
            raise LLMError(f"The answer did not fit {schema.__name__}.")
        return response.output_parsed

    def text(self, system: str, prompt: str) -> str:
        return self._call(self._client.responses.create, system, prompt, "medium").output_text

    def _call(self, method, system: str, prompt: str, effort: str, **extra):
        try:
            response = method(
                model=self.model,
                instructions=system,
                input=prompt,
                reasoning={"effort": effort},
                max_output_tokens=MAX_OUTPUT_TOKENS,
                # Do not keep the conversation on OpenAI's side: it may hold personal data.
                store=False,
                **extra,
            )
        except openai.AuthenticationError as error:
            raise LLMError("The LLM API key was rejected.") from error
        except openai.RateLimitError as error:
            raise Retryable("The LLM API rate limit was hit. Try again later.") from error
        except openai.APIStatusError as error:
            busy = error.status_code >= 500
            raise (Retryable if busy else LLMError)(
                f"The LLM API answered with status {error.status_code}."
            ) from error
        except openai.APIConnectionError as error:
            raise Retryable("The LLM API could not be reached.") from error
        except openai.LengthFinishReasonError as error:
            raise LLMError("The answer was cut off at the token limit.") from error
        except openai.ContentFilterFinishReasonError as error:
            raise LLMError("The model declined the request.") from error
        except ValidationError as error:
            raise LLMError("The answer did not fit the expected schema.") from error

        # What the call really used, whether or not its answer can be used.
        usage = getattr(response, "usage", None)
        if usage is not None:
            ledger.record(
                self.name,
                getattr(usage, "input_tokens", 0) or 0,
                getattr(usage, "output_tokens", 0) or 0,
            )
        if response.status == "incomplete":
            reason = getattr(response.incomplete_details, "reason", None)
            if reason == "max_output_tokens":
                raise LLMError("The answer was cut off at the token limit.")
            raise LLMError("The model declined the request.")
        for item in response.output:
            for content in getattr(item, "content", None) or []:
                if getattr(content, "type", None) == "refusal":
                    raise LLMError("The model declined the request.")
        return response
