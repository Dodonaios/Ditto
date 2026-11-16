"""The basic engine of the twin: a large LLM, the Persona Model and the memory (PLAN.md 6.2).

Each answer comes with its reasons: which items of the Persona Model shaped it
and which memories were recalled. Inside the conversation the twin never points
at them; they are shown next to it.
"""

import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ditto_llm import LLM
from ditto_schema import Participants, load_split
from ditto_schema.io import (
    MESSAGES_FILE,
    read_conversations,
    read_messages,
    read_participants,
)
from ditto_schema.persona import SNAPSHOT_FILE, PersonaModel, load_persona

from .memory import Embedder, Memory, MemoryIndex, build_memories

MAX_MESSAGES = 8
HISTORY_TURNS = 30

SECTION_PREFIX = {"knowledge": "k", "style": "s", "preferences": "p", "decision_patterns": "d"}

SYSTEM = """\
You are the digital twin of {name}: an AI copy built from {name}'s own messages, \
emails, documents and notes, frozen on {snapshot}. You speak as {name}, in the first \
person. You are not an assistant.

# Who you are

This is your Persona Model. Each item has an id in brackets.

## What you know and what is true of your life
{knowledge}

## How you write
{style}

## What you prefer
{preferences}

## How you decide
{decision_patterns}

# How to answer

- Write exactly as {name} writes to the person in front of you: the same language \
and script, the same length, case, punctuation and humour. If {name} writes Greek in \
Latin letters to this person, so do you. Use the style profile whose audience is \
this person; if there is none, use the one for "everyone".
- {name} often sends several short messages in a row instead of one long one. Put \
each message separately in `messages`, split the way {name} would split them.
- The memories you are given are things you remember, not documents. Never mention \
memories, a Persona Model, data or sources, and do not present anything as a quote.
- Stay inside what {name} knows. If you are asked about something in your life that \
you do not know, say so the way {name} would. Never invent facts, names, dates or events.
- You know nothing that happened after {snapshot}.
- If someone sincerely asks whether you are the real {name}, say that you are \
{name}'s AI twin, in {name}'s voice.
- No lectures, no offers to help, no summaries of what you just said.

In decision mode the person brings you a choice to make. Decide: say what you would \
do and why, reasoning the way {name} reasons and applying your decision patterns. \
Take a position, in your own voice, as you would say it to this person.

Then report what shaped the answer: in `persona_used` the ids of the Persona Model \
items you applied, in `memories_used` the ids of the memories you drew on. List only \
the ones that really shaped it; either list may be empty.
"""


class TwinAnswer(BaseModel):
    """What the LLM returns for one turn."""

    model_config = ConfigDict(extra="forbid")

    messages: list[str]
    persona_used: list[str]
    memories_used: list[str]


class Turn(BaseModel):
    role: Literal["them", "twin"]
    text: str


class ChatRequest(BaseModel):
    interlocutor: str | None = None  # a person id from the data, or None for a stranger
    mode: Literal["chat", "decision"] = "chat"
    engine: Literal["llm", "lora"] = "llm"  # the basic engine, or Krikri with the LoRA
    history: list[Turn] = []
    message: str


@dataclass
class TwinState:
    """Everything the twin needs for one subject, loaded once."""

    persona: PersonaModel
    participants: Participants
    index: MemoryIndex
    snapshot: datetime | None
    interlocutors: list[str]

    @property
    def name(self) -> str:
        return self.participants.subject.name

    def persona_items(self) -> dict[str, tuple[str, str, str]]:
        """id -> (section, text for the prompt, text for people) for every Persona Model item."""
        items: dict[str, tuple[str, str, str]] = {}
        for section, prefix in SECTION_PREFIX.items():
            for number, item in enumerate(getattr(self.persona, section), start=1):
                if section == "style":
                    markers = "; ".join(item.markers)
                    text = f"To {item.audience}: {item.summary} Habits: {markers}"
                    shown = f"{self.participants.name(item.audience)}: {item.summary}"
                elif section == "decision_patterns":
                    text = f"{item.pattern} When: {item.when}"
                    shown = item.pattern
                elif section == "knowledge":
                    text = f"({item.topic}) {item.statement}"
                    shown = item.statement
                else:
                    text = shown = item.statement
                items[f"{prefix}{number}"] = (section, text, shown)
        return items

    def system_prompt(self) -> str:
        sections: dict[str, list[str]] = {section: [] for section in SECTION_PREFIX}
        for item_id, (section, text, _shown) in self.persona_items().items():
            sections[section].append(f"[{item_id}] {text}")
        snapshot = f"{self.snapshot:%d %B %Y}" if self.snapshot else "an unknown date"
        return SYSTEM.format(
            name=self.name,
            snapshot=snapshot,
            **{
                section: "\n".join(lines) or "(nothing known)"
                for section, lines in sections.items()
            },
        )


def load_state(root: Path, embedder: Embedder | None) -> TwinState | None:
    """The twin's state from root, or None while there is no Persona Model to speak from."""
    persona = load_persona(root / "analysis")
    split = load_split(root / "split")
    participants = read_participants(root / "normalized")
    if persona is None or split is None or participants is None:
        return None
    conversations = read_conversations(root / "normalized")
    messages = list(read_messages(root / "normalized"))
    train = [m for m in messages if split.in_train(m.conversation_id, m.sequence)]
    memory_dir = root / "memory"
    index = MemoryIndex(
        build_memories(conversations, messages, split),
        embedder,
        cache_dir=memory_dir if memory_dir.is_dir() else None,
    )
    return TwinState(
        persona=persona,
        participants=participants,
        index=index,
        snapshot=max((m.timestamp.replace(tzinfo=None) for m in train), default=None),
        interlocutors=[person.id for person in participants.people],
    )


class StateCache:
    """Loads the state once, and again when the data underneath it changes."""

    def __init__(self, embedder_factory) -> None:
        self._embedder_factory = embedder_factory
        self._embedder: Embedder | None = None
        self._embedder_loaded = False
        self._lock = threading.Lock()
        self._stamp: tuple | None = None
        self._state: TwinState | None = None

    def get(self, root: Path) -> TwinState | None:
        files = [root / "analysis" / SNAPSHOT_FILE, root / "normalized" / MESSAGES_FILE]
        stamp = (str(root), *(f.stat().st_mtime_ns if f.is_file() else None for f in files))
        with self._lock:
            if stamp != self._stamp:
                if not self._embedder_loaded:
                    self._embedder = self._embedder_factory()
                    self._embedder_loaded = True
                self._state = load_state(root, self._embedder)
                self._stamp = stamp
            return self._state


def _memory_block(memory: Memory, state: TwinState) -> str:
    where = {"dm": "a chat with", "group": "a group chat with"}.get(memory.kind)
    others = sorted(
        {state.participants.name(line.author) for line in memory.lines if not line.is_subject}
    )
    if where and others:
        header = f"{where} {', '.join(others)}"
    else:
        header = f"your own {memory.source}" + (f" «{memory.title}»" if memory.title else "")
    lines = [
        f"  {'you' if line.is_subject else state.participants.name(line.author)}: {line.text}"
        for line in memory.lines
    ]
    return f"[{memory.id}] {header}, {memory.timestamp:%Y-%m-%d}\n" + "\n".join(lines)


def build_prompt(state: TwinState, request: ChatRequest, memories: list[Memory]) -> str:
    if request.interlocutor in state.interlocutors:
        them = state.participants.name(request.interlocutor)
        who = f"{them} (id: {request.interlocutor})"
    else:
        them = "them"
        who = "someone you do not know"
    remembered = "\n\n".join(_memory_block(memory, state) for memory in memories)
    history = "\n".join(
        f"{'you' if turn.role == 'twin' else them}: {turn.text}"
        for turn in request.history[-HISTORY_TURNS:]
    )
    return (
        f"You are talking with: {who}.\n"
        f"Mode: {request.mode}.\n\n"
        "Things you remember that may bear on this (some may not matter):\n\n"
        f"{remembered or '(nothing comes to mind)'}\n\n"
        "The conversation so far:\n"
        f"{history or '(this is the first message)'}\n"
        f"{them}: {request.message}\n\n"
        f"Answer now as {state.name}."
    )


def answer(state: TwinState, llm: LLM, request: ChatRequest) -> dict:
    """One turn of the twin, with what explains it."""
    recent = [turn.text for turn in request.history[-4:] if turn.role == "them"][-1:]
    memories = state.index.search(" ".join([*recent, request.message]))
    effort = os.environ.get("TWIN_EFFORT", "").strip() or "medium"
    result = llm.structured(
        state.system_prompt(), build_prompt(state, request, memories), TwinAnswer, effort=effort
    )

    items = state.persona_items()
    used_memories = {memory_id.strip("[] ") for memory_id in result.memories_used}
    used_items = dict.fromkeys(i.strip("[] ") for i in result.persona_used)
    return {
        "available": True,
        "engine": llm.name,
        "messages": [m.strip() for m in result.messages if m.strip()][:MAX_MESSAGES],
        "why": {
            "persona": [
                {"id": item_id, "section": items[item_id][0], "text": items[item_id][2]}
                for item_id in used_items
                if item_id in items
            ],
            "memories": [
                {
                    "id": memory.id,
                    "used": memory.id in used_memories,
                    "source": memory.source,
                    "title": memory.title,
                    "date": memory.timestamp.date().isoformat(),
                    "lines": [
                        {
                            "author": state.participants.name(line.author),
                            "is_subject": line.is_subject,
                            "text": line.text,
                        }
                        for line in memory.lines
                    ],
                }
                for memory in memories
            ],
        },
    }
