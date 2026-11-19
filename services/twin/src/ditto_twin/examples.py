"""The person's own past replies, shown to the twin as examples of how they answer.

A description of a style ("short, direct") and its numbers (about 9 words) still leave
the twin to guess the rest. Real replies show it: for the message the twin must answer,
the closest messages other people sent the person, with what the person really wrote
back. Those from the person in front of the twin come first: people answer each other
in their own way.

Only chats, and only the train part of the split: the twin never sees a held-out reply.
"""

from collections import defaultdict
from pathlib import Path

from ditto_schema import Conversation, Message, Split
from ditto_schema.protocol import message_text

from .greeklish import is_latin_script, to_greek
from .memory import Embedder, Line, Memory, MemoryIndex

CHAT_SOURCES = {"whatsapp", "instagram", "messenger"}
SHOWN = 5  # examples in a prompt
SAME_PERSON = 2  # at least this many from the person in front of the twin, when there are
THEIRS_CHARS = 300  # of the message being answered: its end
REPLY_CHARS = 400
# The most recent replies only: tens of thousands would take minutes to index and much memory,
# and the latest show best how the person writes now.
MAX_REPLIES = 3000


def _turns(messages: list[Message]) -> list[list[Message]]:
    """Consecutive messages by the same author, as one turn each."""
    turns: list[list[Message]] = []
    for message in messages:
        if turns and turns[-1][0].author == message.author:
            turns[-1].append(message)
        else:
            turns.append([message])
    return turns


def _lines(messages: list[Message], limit: int, keep_end: bool) -> list[Line]:
    lines = [
        Line(m.author, m.is_subject, text, m.id, m.timestamp)
        for m in messages
        if (text := message_text(m).strip())
    ]
    kept, size = [], 0
    for line in reversed(lines) if keep_end else lines:
        if kept and size + len(line.text) > limit:
            break
        kept.append(line)
        size += len(line.text)
    return list(reversed(kept)) if keep_end else kept


def build_replies(
    conversations: list[Conversation], messages: list[Message], split: Split
) -> list[Memory]:
    """Every reply of the person in a chat of the train part, with the turn it answers."""
    grouped: dict[str, list[Message]] = defaultdict(list)
    for message in messages:
        if split.in_train(message.conversation_id, message.sequence) and message.type != "system":
            grouped[message.conversation_id].append(message)

    replies: list[Memory] = []
    for conversation in conversations:
        if conversation.source not in CHAT_SOURCES or conversation.kind == "monologue":
            continue
        ordered = sorted(grouped[conversation.conversation_id], key=lambda m: m.sequence)
        turns = _turns(ordered)
        for theirs, reply in zip(turns, turns[1:], strict=False):
            if theirs[0].is_subject or not reply[0].is_subject:
                continue
            asked = _lines(theirs, THEIRS_CHARS, keep_end=True)
            answered = _lines(reply, REPLY_CHARS, keep_end=False)
            if not asked or not any(c.isalnum() for line in answered for c in line.text):
                continue  # a photo or a sticker shows nothing of how they answer
            memory = Memory(
                id="",
                conversation_id=conversation.conversation_id,
                source=conversation.source,
                kind=conversation.kind,
                title=conversation.title,
                lines=asked + answered,
            )
            # Found by what they were answering, not by what they said.
            texts = [line.text for line in asked]
            if conversation.source in CHAT_SOURCES:
                texts = [to_greek(t) if is_latin_script(t) else t for t in texts]
            memory.search_text = "\n".join(texts)
            replies.append(memory)
    replies.sort(key=lambda memory: memory.lines[-1].timestamp)
    replies = replies[-MAX_REPLIES:]
    for number, memory in enumerate(replies, start=1):
        memory.id = f"e{number}"
    return replies


def index(replies: list[Memory], embedder: Embedder | None, cache_dir: Path | None) -> MemoryIndex:
    return MemoryIndex(replies, embedder, cache_dir=cache_dir, match_search_text=True)


def _with(memory: Memory) -> set[str]:
    return {line.author for line in memory.lines if not line.is_subject and line.author}


def select(replies: MemoryIndex, query: str, interlocutor: str | None) -> list[Memory]:
    """The examples for one turn: the closest replies, those to this person first, and
    a few of the latest replies to this person when none of theirs is close."""
    found = replies.search(query, limit=4 * SHOWN)
    same = [m for m in found if interlocutor in _with(m)] if interlocutor else []
    if interlocutor and len(same) < SAME_PERSON:
        latest = sorted(
            (m for m in replies.memories if interlocutor in _with(m) and m not in same),
            key=lambda m: m.timestamp,
            reverse=True,
        )
        same += latest[: SAME_PERSON - len(same)]
    others = [m for m in found if m not in same]
    return (same + others)[:SHOWN]
