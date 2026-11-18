"""The twin's third way to answer: the LoRA proposes, the LLM picks (PLAN.md 6.2).

Krikri with the LoRA writes a few answers in the person's own voice: the style is in
its weights, learned from their dialogs. The basic engine's LLM, with the Persona Model
and the memories, picks the one the person would most likely send, and says why. The
words are always the LoRA's; the LLM only chooses. So the answer keeps the person's
natural, often terse voice, and the choice keeps it to what they know and would say.
"""

import os

from pydantic import BaseModel, ConfigDict

from ditto_llm import LLM

from . import lora_engine
from .engine import (
    ChatRequest,
    TwinState,
    build_prompt,
    corrections_for,
    explain,
    reply_examples,
)

PROPOSALS = 3

PICK_RULES = """\
# How to choose

You are not writing this time. You are shown a few answers that you might send to the \
person in front of you, each numbered. Choose the one you, {name}, would really send.

- Judge them by what is true of you: what you know, what you prefer and how you decide, \
in your Persona Model and in what you remember. An answer that states something you do \
not know, or that you would not say, loses, however well it is written.
- Then by how you write to this person: length, language and script, tone, humour. \
Shorter is not worse: if you would answer in two words, the two-word answer wins.
- In decision mode, prefer the answer that takes the position you would take.
- Put the number of the answer you choose in `choice`.
- In `reason`, say in one short sentence, in Greek, why that answer is the one you would \
send. This is shown next to the conversation, never inside it.
- In `persona_used`, the ids of the Persona Model items that decided it; in \
`memories_used`, the ids of the memories that decided it. Either list may be empty.
"""


class Pick(BaseModel):
    """What the LLM returns when it chooses among the LoRA's answers."""

    model_config = ConfigDict(extra="forbid")

    choice: int
    reason: str
    persona_used: list[str]
    memories_used: list[str]


def name(llm: LLM) -> str:
    return f"{lora_engine.NAME} + {llm.name}"


def build_pick_prompt(
    state: TwinState,
    request: ChatRequest,
    memories: list,
    proposals: list[list[str]],
    past_replies: list | None = None,
    corrected: list | None = None,
) -> str:
    """The usual prompt of a turn, with the answers to choose from instead of a request to write."""
    shown = "\n\n".join(
        f"Answer {number}:\n" + "\n".join(f"  {message}" for message in burst)
        for number, burst in enumerate(proposals, start=1)
    )
    prompt = build_prompt(state, request, memories, past_replies, corrected)
    turn = prompt.rsplit("\n\nAnswer now as ", 1)[0]
    return f"{turn}\n\nThe answers you might send:\n\n{shown}\n\nChoose now, as {state.name}."


def answer(state: TwinState, llm: LLM, request: ChatRequest) -> dict:
    """One turn: the LoRA's answers, the one the LLM picked, and why."""
    proposals = lora_engine.proposals(state, request, PROPOSALS)
    recent = [turn.text for turn in request.history[-4:] if turn.role == "them"][-1:]
    memories = state.index.search(" ".join([*recent, request.message]))
    shown = reply_examples(state, request)
    corrected = corrections_for(state, request)
    if len(proposals) == 1:
        # Nothing to choose between: no call, and no reasons to show.
        chosen, reason, persona_used, memories_used = 0, "", [], []
    else:
        effort = os.environ.get("TWIN_PICK_EFFORT", "").strip() or "low"
        result = llm.structured(
            state.system_prompt(PICK_RULES),
            build_pick_prompt(state, request, memories, proposals, shown, corrected),
            Pick,
            effort=effort,
        )
        chosen = min(max(result.choice, 1), len(proposals)) - 1
        reason, persona_used, memories_used = (
            result.reason.strip(),
            result.persona_used,
            result.memories_used,
        )
    why = explain(state, persona_used, memories_used, corrected + memories + shown)
    why["pick"] = {"proposals": proposals, "chosen": chosen, "reason": reason}
    return {
        "available": True,
        "engine": name(llm),
        "messages": proposals[chosen],
        "why": why,
    }
