"""The second engine of the twin: Krikri with the LoRA, behind a model server (PLAN.md 6.2).

The server speaks the OpenAI chat API (`/v1/chat/completions`). The messages are
built exactly as they were for training: a name, who the twin is talking to, and
the conversation. Nothing about personality is sent: that is in the weights.

This engine has no Persona Model and no memory to point at, so its answers come
without a "why". LoRA v0 was trained on dialogs only.
"""

import json
import os
import urllib.error
import urllib.request

from ditto_schema import workspace
from ditto_schema.protocol import chat_messages, split_turn

from .engine import HISTORY_TURNS, MAX_MESSAGES, ChatRequest, TwinState

NAME = "lora:krikri-v0"
TIMEOUT_SECONDS = 120


class LoraError(RuntimeError):
    """The model server did not give a usable answer."""


def serves() -> str:
    """Which twin the model server's LoRA was trained for: TWIN_MODEL_PROFILE, or else the one
    the training reads by default (your first twin with a DATA_DIR, the synthetic one without)."""
    explicit = os.environ.get("TWIN_MODEL_PROFILE", "").strip()
    if explicit:
        return explicit
    if os.environ.get("DITTO_OWN_IS_FOLDER"):
        return os.environ.get("SUBJECT_ID", "").strip() or "subject_01"
    return workspace.DEMO


def endpoint(profile: str | None = None) -> str | None:
    """The model server's base URL (ending in /v1), or None if none is configured, or if its
    LoRA belongs to another twin than the one shown (or named): one person's LoRA must never
    answer as another."""
    base = os.environ.get("TWIN_MODEL_ENDPOINT", "").strip().rstrip("/") or None
    if base is None or os.environ.get("DITTO_DATA_ROOT"):
        return base  # one fixed root (tests, the command line): the model was trained on it
    return base if (profile or workspace.active()) == serves() else None


def build_messages(state: TwinState, request: ChatRequest) -> list[dict[str, str]]:
    known = request.interlocutor in state.interlocutors
    them = state.participants.name(request.interlocutor) if known else "άγνωστος"
    turns = [
        {
            "name": state.name if turn.role == "twin" else them,
            "is_subject": turn.role == "twin",
            "text": turn.text,
        }
        for turn in request.history[-HISTORY_TURNS:]
    ]
    turns.append({"name": them, "is_subject": False, "text": request.message})
    return chat_messages(state.name, [them] if known else [], turns, group=False)


def _complete(
    state: TwinState, request: ChatRequest, count: int = 1, temperature: float = 0.7
) -> list[str]:
    """The model server's answers to this turn: up to `count` texts, one per choice."""
    base = endpoint()
    if base is None:
        raise LoraError("No model server: set TWIN_MODEL_ENDPOINT.")
    body = {
        "model": os.environ.get("TWIN_MODEL_NAME", "").strip() or "ditto-lora",
        "messages": build_messages(state, request),
        "max_tokens": 256,
        "temperature": temperature,
        "n": count,
    }
    headers = {"Content-Type": "application/json"}
    key = os.environ.get("TWIN_MODEL_API_KEY", "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    call = urllib.request.Request(  # noqa: S310  (the URL comes from our own configuration)
        f"{base}/chat/completions", data=json.dumps(body).encode("utf-8"), headers=headers
    )
    try:
        with urllib.request.urlopen(call, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            choices = json.load(response)["choices"]
            texts = [choice["message"]["content"] or "" for choice in choices[:count]]
    except urllib.error.HTTPError as error:
        raise LoraError(f"The model server answered with status {error.code}.") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise LoraError("The model server could not be reached.") from error
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise LoraError("The model server's answer was not understood.") from error
    if not texts:
        raise LoraError("The model server's answer was not understood.")
    return texts


def answer(state: TwinState, request: ChatRequest) -> dict:
    """One turn from the LoRA engine. Same shape as the basic engine's answer."""
    return {
        "available": True,
        "engine": NAME,
        "messages": split_turn(_complete(state, request)[0])[:MAX_MESSAGES],
        "why": None,
    }


def proposals(state: TwinState, request: ChatRequest, count: int) -> list[list[str]]:
    """A few different answers to this turn, each a burst of messages, for the LLM to pick from.

    Sampled a little warmer than a single answer, so they differ. A server that returns
    fewer than asked (an older one gives one) is asked again until there are enough.
    """
    found: list[list[str]] = []
    for _ in range(count):
        for text in _complete(state, request, count - len(found), temperature=0.9):
            burst = split_turn(text)[:MAX_MESSAGES]
            if burst and burst not in found:
                found.append(burst)
        if len(found) >= count:
            break
    if not found:
        raise LoraError("The model server gave only empty answers.")
    return found[:count]
