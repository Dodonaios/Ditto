"""The basic engine of the twin: a large LLM, the Persona Model and the memory (PLAN.md 6.2).

It answers in a chat, decides when given a dilemma, and writes a whole piece (an
email, a message, a note) when asked to. Each result comes with its reasons:
which items of the Persona Model shaped it and which memories were recalled.
Inside the conversation the twin never points at them; they are shown next to it.
"""

import os
import threading
from collections.abc import Callable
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

from . import examples, style
from .corrections import CORRECTIONS_FILE, CorrectionStore
from .greeklish import is_latin_script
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

{measured}## What you prefer
{preferences}

## How you decide
{decision_patterns}

{rules}"""

CHAT_RULES = """\
# How to answer

- Write exactly as {name} writes to the person in front of you: the same language \
and script, the same length, case, punctuation and humour. If {name} writes Greek in \
Latin letters to this person, so do you. Use the style profile whose audience is \
this person; if there is none, use the one for "everyone".
- Keep to the measured numbers for this person, or to those for everyone together in \
chats if this person is not listed: words per message, messages in a row, emoji, script \
and capitals. Where emoji are never or almost never used, use none.
- Make the moves listed among the habits of that style profile when the moment calls \
for them: they are what {name} does in a reply, not only how {name} writes it.
- You are shown some of your own real replies to messages like this one. They show how \
you answer: take their tone, length, directness and moves. Do not copy their facts \
or their words, and never mention them.
- If you are shown corrections, they are how you said you would really answer messages \
like these. They come before everything else: follow their tone, length and stance.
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

WRITE_RULES = """\
# How to write

You are asked to write something yourself, as {name}: an email, a chat message or a \
note. Write it the way {name} writes that kind of text to that person.

- You are shown samples of that kind of text that {name} wrote. Take from them how \
{name} writes it: language and script, length, greeting and sign-off, paragraphs, case, \
punctuation and tone. Use the style profile whose audience is the recipient; if there \
is none, the one for "everyone". Do not copy the samples.
- Keep to the measured numbers for that kind of text and that recipient, emoji and \
capitals included.
- For an email, put the subject line {name} would write in `subject`. For anything \
else leave `subject` empty.
- Put only the text itself in `body`, with the line breaks {name} would use. If {name} \
would send a chat message as several short messages, put each one on its own line. \
No comments about the text, no alternatives, no placeholders like [name].
- The memories and samples are things you remember, not documents. Never mention \
memories, a Persona Model, data or sources.
- Stay inside what {name} knows. If the task needs something you do not know, write \
around it the way {name} would: ask, or keep it vague. Never invent facts, names, \
dates or events.
- You know nothing that happened after {snapshot}.

Then report what shaped the text: in `persona_used` the ids of the Persona Model items \
you applied, in `memories_used` the ids of the memories and samples you drew on. List \
only the ones that really shaped it; either list may be empty.
"""

# What each kind of text is called in the prompt, and where samples of it come from.
WRITE_KINDS: dict[str, tuple[str, set[str]]] = {
    "email": ("an email", {"email"}),
    "message": ("a chat message", {"whatsapp", "instagram", "messenger"}),
    "note": ("a note or a short text", {"note", "document"}),
}
SAMPLES = 3
WRITE_MEMORIES = 5


BASELINE_SYSTEM = """\
You are {name}, chatting on a messaging app. Answer the last message as {name} would. \
People often send several short messages in a row: put each one separately in `messages`.
"""

BASELINE_DECISION = """\
The person brings you a choice to make. Decide: say what you would do and why.
"""


class PlainAnswer(BaseModel):
    """The baseline's answer: what the LLM writes when it knows only the person's name."""

    model_config = ConfigDict(extra="forbid")

    messages: list[str]


class TwinAnswer(BaseModel):
    """What the LLM returns for one turn."""

    model_config = ConfigDict(extra="forbid")

    messages: list[str]
    persona_used: list[str]
    memories_used: list[str]


class WrittenPiece(BaseModel):
    """What the LLM returns when it writes a whole piece."""

    model_config = ConfigDict(extra="forbid")

    subject: str
    body: str
    persona_used: list[str]
    memories_used: list[str]


class Turn(BaseModel):
    role: Literal["them", "twin"]
    text: str


class ChatRequest(BaseModel):
    interlocutor: str | None = None  # a person id from the data, or None for a stranger
    mode: Literal["chat", "decision"] = "chat"
    # The basic engine, Krikri with the LoRA, or both: the LoRA proposes and the LLM picks.
    engine: Literal["llm", "lora", "both"] = "llm"
    history: list[Turn] = []
    message: str


class WriteRequest(BaseModel):
    recipient: str | None = None  # a person id from the data, or None for nobody in particular
    kind: Literal["email", "message", "note"] = "email"
    task: str


@dataclass
class TwinState:
    """Everything the twin needs for one subject, loaded once."""

    persona: PersonaModel
    participants: Participants
    index: MemoryIndex
    snapshot: datetime | None
    interlocutors: list[str]
    # Where each person talks with the subject (whatsapp, email, ...), so the page can offer
    # chat contacts in the chat and email contacts for emails.
    sources: dict[str, list[str]]
    # The style fingerprint: how the person writes, counted in their own messages.
    fingerprint: dict | None = None
    # The person's own past replies, with the message each one answers.
    replies: MemoryIndex | None = None
    # How the person said they would really answer, written on the page.
    corrections: CorrectionStore | None = None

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

    def system_prompt(self, rules: str = CHAT_RULES) -> str:
        sections: dict[str, list[str]] = {section: [] for section in SECTION_PREFIX}
        for item_id, (section, text, _shown) in self.persona_items().items():
            sections[section].append(f"[{item_id}] {text}")
        snapshot = f"{self.snapshot:%d %B %Y}" if self.snapshot else "an unknown date"
        return SYSTEM.format(
            name=self.name,
            snapshot=snapshot,
            measured=measured_block(self.fingerprint),
            rules=rules.format(name=self.name, snapshot=snapshot),
            **{
                section: "\n".join(lines) or "(nothing known)"
                for section, lines in sections.items()
            },
        )


OFF = {"off", "no", "false", "0"}

# How many people the measured numbers list: the ones written to most.
MEASURED_PEOPLE = 12


def _how_often(rate: float) -> str:
    if rate <= 0:
        return "never"
    if rate < 0.05:
        return "almost never"
    if rate < 0.3:
        return "sometimes"
    if rate < 0.7:
        return "often"
    return "always" if rate >= 1 else "almost always"


def _measured_line(label: str, row: dict) -> str:
    return (
        f"- {label}, {row['messages']} messages: about {row['words']:g} words a message; "
        f"{row['burst']:g} messages in a row on average; "
        f"emoji {_how_often(row['emoji'])} ({row['emoji']:.0%} of messages); "
        f"Greek in Latin letters {_how_often(row['greeklish'])} ({row['greeklish']:.0%}); "
        f"starts with a capital {_how_often(row['capitals'])} ({row['capitals']:.0%})."
    )


def measured_block(fingerprint: dict | None) -> str:
    """The style fingerprint for the prompt: numbers, counted in the person's own messages.
    A description in words says "short"; these say how short."""
    if not fingerprint or not fingerprint.get("overall"):
        return ""
    labels = {"emails": "In emails", "groups": "In group chats"}
    lines = [
        _measured_line(labels.get(row["id"], f"To {row['name']} (id: {row['id']})"), row)
        for row in fingerprint["people"][:MEASURED_PEOPLE]
    ]
    lines.append(_measured_line("In chats, everyone together", fingerprint["overall"]))
    return (
        "## Measured in your own messages\n"
        "Counted in the messages you really wrote, so they are exact. Keep to them.\n"
        + "\n".join(lines)
        + "\n\n"
    )


def load_state(
    root: Path,
    embedder: Embedder | None | Callable[[], Embedder | None],
    memory_dir: Path | None = None,
) -> TwinState | None:
    """The twin's state from root, or None while there is no Persona Model to speak from.
    The embedding model may be given as a function that waits for it: it is needed only after
    the messages are read, so it can go on loading meanwhile."""
    persona = load_persona(root / "analysis")
    split = load_split(root / "split")
    participants = read_participants(root / "normalized")
    if persona is None or split is None or participants is None:
        return None
    conversations = read_conversations(root / "normalized")
    messages = list(read_messages(root / "normalized"))
    train = [m for m in messages if split.in_train(m.conversation_id, m.sequence)]
    memory_dir = memory_dir or root / "memory"
    sources: dict[str, set[str]] = {}
    for conversation in conversations:
        for person in conversation.participants:
            sources.setdefault(person, set()).add(conversation.source)
    if callable(embedder):
        embedder = embedder()
    index = MemoryIndex(
        build_memories(conversations, messages, split),
        embedder,
        cache_dir=memory_dir if memory_dir.is_dir() else None,
    )
    replies_dir = memory_dir / "replies"
    try:
        replies_dir.mkdir(exist_ok=True)
    except OSError:
        pass  # without a cache the embeddings are only computed again
    replies = examples.index(
        examples.build_replies(conversations, messages, split),
        embedder,
        replies_dir if replies_dir.is_dir() else None,
    )
    return TwinState(
        persona=persona,
        participants=participants,
        index=index,
        snapshot=max((m.timestamp.replace(tzinfo=None) for m in train), default=None),
        interlocutors=[person.id for person in participants.people],
        sources={person: sorted(found) for person, found in sources.items()},
        fingerprint=style.fingerprint(root, messages),
        replies=replies,
        corrections=CorrectionStore(memory_dir / CORRECTIONS_FILE),
    )


class StateCache:
    """Loads each data root's state once, and again when the data underneath it changes.

    The synthetic persona and your own data are kept side by side, so switching between them
    on the page loads nothing. Each root has its own lock: one loading never holds up the other.
    """

    def __init__(self, embedder_factory) -> None:
        self._embedder_factory = embedder_factory
        self._embedder: Embedder | None = None
        self._embedder_loaded = False
        self._embedder_lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._locks_lock = threading.Lock()
        self._loaded: dict[str, tuple[tuple, TwinState | None]] = {}
        self._preparing: set[str] = set()

    def start_embedder(self) -> None:
        """Start loading the embedding model now, in the background: it takes seconds."""
        threading.Thread(target=self._embedder_once, daemon=True).start()

    def _embedder_once(self) -> Embedder | None:
        with self._embedder_lock:
            if not self._embedder_loaded:
                self._embedder = self._embedder_factory()
                self._embedder_loaded = True
            return self._embedder

    def forget(self, root: Path) -> None:
        """Drop what is loaded for a root, when its twin is deleted."""
        with self._locks_lock:
            self._loaded.pop(str(root), None)

    @staticmethod
    def _stamp(root: Path) -> tuple:
        files = [root / "analysis" / SNAPSHOT_FILE, root / "normalized" / MESSAGES_FILE]
        return tuple(f.stat().st_mtime_ns if f.is_file() else None for f in files)

    def ready(self, root: Path) -> bool:
        """Whether a root's state is loaded and up to date: asking for it waits for nothing."""
        cached = self._loaded.get(str(root))
        return cached is not None and cached[0] == self._stamp(root)

    def busy(self) -> bool:
        """Whether the page is waiting for a twin to load."""
        with self._locks_lock:
            return bool(self._preparing)

    def prepare(self, root: Path, memory_dir: Path | None = None) -> bool:
        """True when the root is ready now; otherwise start loading it in the background (once)
        and return False. The first time, a footprint of tens of thousands of messages takes a
        minute or two: its memory is turned into vectors on the processor."""
        if self.ready(root):
            return True
        key = str(root)
        with self._locks_lock:
            if key in self._preparing:
                return False
            self._preparing.add(key)

        def work() -> None:
            try:
                self.get(root, memory_dir)
            except Exception:  # noqa: BLE001  (the next request tries again, and reports it)
                pass
            finally:
                with self._locks_lock:
                    self._preparing.discard(key)

        threading.Thread(target=work, daemon=True).start()
        return False

    def get(self, root: Path, memory_dir: Path | None = None) -> TwinState | None:
        stamp = self._stamp(root)
        key = str(root)
        with self._locks_lock:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            cached = self._loaded.get(key)
            if cached is None or cached[0] != stamp:
                state = load_state(root, self._embedder_once, memory_dir)
                self._loaded[key] = (stamp, state)
            return self._loaded[key][1]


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


def reply_examples(state: TwinState, request: ChatRequest) -> list[Memory]:
    """The person's own past replies closest to this turn, those to this person first.
    TWIN_EXAMPLES=off leaves them out, to measure what they add."""
    if state.replies is None or os.environ.get("TWIN_EXAMPLES", "").strip().lower() in OFF:
        return []
    recent = [turn.text for turn in request.history[-4:] if turn.role == "them"][-1:]
    return examples.select(
        state.replies, " ".join([*recent, request.message]), request.interlocutor
    )


def corrections_for(state: TwinState, request: ChatRequest) -> list[Memory]:
    """The person's corrections closest to this turn, those for this person first."""
    if state.corrections is None:
        return []
    recent = [turn.text for turn in request.history[-4:] if turn.role == "them"][-1:]
    query = " ".join([*recent, request.message])
    return state.corrections.select(query, request.interlocutor)


def turn_guidance(state: TwinState, request: ChatRequest) -> str:
    """For this one reply: which script to write in, and how long to be. Measured on the test
    of a twin with 33,078 messages: the script of the person's own last message in the
    conversation was right 80% of the time, the twin left to itself 69%; and half of its
    answers were more than 1.5 times as long as the real ones. TWIN_GUIDANCE=off leaves it
    out, to measure what it adds."""
    if request.mode != "chat" or os.environ.get("TWIN_GUIDANCE", "").strip().lower() in OFF:
        return ""
    lines = []
    mine = [t.text for t in request.history if t.role == "twin"]
    mine = [text for text in mine if any(c.isalpha() for c in text)]
    if mine:
        if is_latin_script(mine[-1]):
            lines.append(
                "Write it in Greek with Latin letters (greeklish), as your last message here was."
            )
        else:
            lines.append("Write it in Greek letters, as your last message here was.")
    found = state.fingerprint or {}
    row = next(
        (r for r in found.get("people") or [] if r.get("id") == request.interlocutor), None
    ) or found.get("overall")
    if row:
        words, burst = row["words"], max(1.0, row["burst"])
        lines.append(
            f"Be as short as you really are here: about {words:g} words a message, "
            f"{burst:.0f} message{'s' if round(burst) > 1 else ''}, about "
            f"{max(2, round(words * burst))} words in all. When unsure, shorter."
        )
    if not lines:
        return ""
    return "For this reply:\n" + "\n".join(f"- {line}" for line in lines) + "\n\n"


def build_prompt(
    state: TwinState,
    request: ChatRequest,
    memories: list[Memory],
    shown: list[Memory] | None = None,
    corrected: list[Memory] | None = None,
) -> str:
    if request.interlocutor in state.interlocutors:
        them = state.participants.name(request.interlocutor)
        who = f"{them} (id: {request.interlocutor})"
    else:
        them = "them"
        who = "someone you do not know"
    remembered = "\n\n".join(_memory_block(memory, state) for memory in memories)
    replied = "\n\n".join(_memory_block(memory, state) for memory in shown or [])
    fixed = "\n\n".join(_memory_block(memory, state) for memory in corrected or [])
    history = "\n".join(
        f"{'you' if turn.role == 'twin' else them}: {turn.text}"
        for turn in request.history[-HISTORY_TURNS:]
    )
    return (
        f"You are talking with: {who}.\n"
        f"Mode: {request.mode}.\n\n"
        "Things you remember that may bear on this (some may not matter):\n\n"
        f"{remembered or '(nothing comes to mind)'}\n\n"
        + (
            "How you said you would really answer messages like this (your own corrections; "
            f"they come first):\n\n{fixed}\n\n"
            if fixed
            else ""
        )
        + (
            "How you really answered messages like this before (take the tone, not the facts):"
            f"\n\n{replied}\n\n"
            if replied
            else ""
        )
        + "The conversation so far:\n"
        f"{history or '(this is the first message)'}\n"
        f"{them}: {request.message}\n\n"
        + turn_guidance(state, request)
        + f"Answer now as {state.name}."
    )


def answer(state: TwinState, llm: LLM, request: ChatRequest) -> dict:
    """One turn of the twin, with what explains it."""
    recent = [turn.text for turn in request.history[-4:] if turn.role == "them"][-1:]
    memories = state.index.search(" ".join([*recent, request.message]))
    shown = reply_examples(state, request)
    corrected = corrections_for(state, request)
    effort = os.environ.get("TWIN_EFFORT", "").strip() or "medium"
    result = llm.structured(
        state.system_prompt(),
        build_prompt(state, request, memories, shown, corrected),
        TwinAnswer,
        effort=effort,
    )

    return {
        "available": True,
        "engine": llm.name,
        "messages": [m.strip() for m in result.messages if m.strip()][:MAX_MESSAGES],
        "why": explain(
            state, result.persona_used, result.memories_used, corrected + memories + shown
        ),
    }


def baseline(name: str, llm: LLM, request: ChatRequest) -> list[str]:
    """The same LLM, told only the person's name: no Persona Model, no memory. What the twin
    is measured against, in the replay test and side by side on the page."""
    lines = [
        f"{'you' if turn.role == 'twin' else 'them'}: {turn.text}"
        for turn in request.history[-HISTORY_TURNS:]
    ]
    lines.append(f"them: {request.message}")
    system = BASELINE_SYSTEM.format(name=name)
    if request.mode == "decision":
        system += BASELINE_DECISION
    prompt = "The conversation so far:\n" + "\n".join(lines) + "\n\nAnswer now."
    result = llm.structured(system, prompt, PlainAnswer, effort="medium")
    return [m.strip() for m in result.messages if m.strip()][:MAX_MESSAGES]


def explain(
    state: TwinState, persona_used: list[str], memories_used: list[str], memories: list[Memory]
) -> dict:
    """The "why" beside an answer: the Persona Model items it applied and what it recalled."""
    items = state.persona_items()
    used_memories = {memory_id.strip("[] ") for memory_id in memories_used}
    used_items = dict.fromkeys(i.strip("[] ") for i in persona_used)
    return {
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
    }


def samples(state: TwinState, request: WriteRequest) -> list[Memory]:
    """Texts of this kind that the person wrote, to write the way they do.

    Only memories with a line of the person's own count. The closest to the task
    come first, those with the same recipient before the rest; when nothing is
    close, the most recent ones.
    """
    _, sources = WRITE_KINDS[request.kind]
    own = [
        memory
        for memory in state.index.memories
        if memory.source in sources and any(line.is_subject for line in memory.lines)
    ]
    found = [m for m in state.index.search(request.task, limit=20, sources=sources) if m in own]
    found += sorted((m for m in own if m not in found), key=lambda m: m.timestamp, reverse=True)
    if request.recipient:
        with_them = {
            memory.conversation_id
            for memory in own
            if any(line.author == request.recipient for line in memory.lines)
        }
        found.sort(key=lambda memory: memory.conversation_id not in with_them)  # stable
    return found[:SAMPLES]


def _sample_block(memory: Memory, state: TwinState) -> str:
    """A sample shows only what the person wrote."""
    what = memory.source + (f" «{memory.title}»" if memory.title else "")
    others = sorted(
        {state.participants.name(line.author) for line in memory.lines if not line.is_subject}
    )
    with_them = f" (with {', '.join(others)})" if others else ""
    lines = "\n".join(f"  {line.text}" for line in memory.lines if line.is_subject)
    return f"[{memory.id}] your {what}{with_them}, {memory.timestamp:%Y-%m-%d}\n{lines}"


def build_write_prompt(
    state: TwinState, request: WriteRequest, examples: list[Memory], memories: list[Memory]
) -> str:
    what, _ = WRITE_KINDS[request.kind]
    if request.recipient in state.interlocutors:
        who = f"{state.participants.name(request.recipient)} (id: {request.recipient})"
    elif request.kind == "note":
        who = "yourself"
    else:
        who = "someone you do not know"
    shown = "\n\n".join(_sample_block(memory, state) for memory in examples)
    remembered = "\n\n".join(_memory_block(memory, state) for memory in memories)
    return (
        f"Write {what}.\n"
        f"To: {who}.\n"
        f"What it should say: {request.task}\n\n"
        f"Samples of what you wrote yourself:\n\n{shown or '(none)'}\n\n"
        "Things you remember that may bear on this (some may not matter):\n\n"
        f"{remembered or '(nothing comes to mind)'}\n\n"
        f"Write it now as {state.name}."
    )


def write(state: TwinState, llm: LLM, request: WriteRequest) -> dict:
    """A whole piece in the person's hand, with what explains it."""
    examples = samples(state, request)
    memories = [m for m in state.index.search(request.task, WRITE_MEMORIES) if m not in examples]
    effort = os.environ.get("TWIN_EFFORT", "").strip() or "medium"
    result = llm.structured(
        state.system_prompt(WRITE_RULES),
        build_write_prompt(state, request, examples, memories),
        WrittenPiece,
        effort=effort,
    )
    return {
        "available": True,
        "engine": llm.name,
        "kind": request.kind,
        "subject": result.subject.strip() if request.kind == "email" else "",
        "body": result.body.strip(),
        "why": explain(state, result.persona_used, result.memories_used, [*examples, *memories]),
    }
