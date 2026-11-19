"""How the person writes, measured from their own messages: the style fingerprint.

Numbers only, never text: for each person they write to (and for their emails), how
often they write Greek in Latin letters, how long their messages are, how many they send
in a row, how often they use emoji, and how often they start with a capital. Only the
train part of the split counts, like everything else the twin learns from.
"""

import re
from collections import defaultdict
from pathlib import Path

from ditto_schema import Message, load_split
from ditto_schema.io import read_conversations, read_messages, read_participants
from ditto_schema.protocol import message_text

GREEK = re.compile(r"[Ͱ-Ͽἀ-῿]")
LATIN = re.compile(r"[A-Za-z]")
EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿]")
MIN_MESSAGES = 5  # fewer than this says nothing about how someone writes to a person

_cache: dict[str, tuple[tuple, dict | None]] = {}


def _stamp(root: Path) -> tuple:
    files = [root / "normalized" / "messages.jsonl", root / "split" / "split.json"]
    return tuple(f.stat().st_mtime_ns if f.is_file() else None for f in files)


def fingerprint(root: Path, messages: list[Message] | None = None) -> dict | None:
    """The fingerprint of the twin in root, or None before its data is built. Cached by mtime.
    Messages the caller has already read are measured instead of reading them again: tens of
    thousands take seconds."""
    key, stamp = str(root), _stamp(root)
    cached = _cache.get(key)
    if cached is None or cached[0] != stamp:
        cached = (stamp, _measure(root, messages))
        _cache[key] = cached
    return cached[1]


def _measure(root: Path, messages: list[Message] | None = None) -> dict | None:
    normalized = root / "normalized"
    participants = read_participants(normalized)
    split = load_split(root / "split")
    if participants is None or split is None:
        return None
    conversations = {c.conversation_id: c for c in read_conversations(normalized)}

    # Who each conversation is "to": the other person of a chat, or all emails, or groups.
    def audience(conversation_id: str) -> tuple[str, str] | None:
        conversation = conversations.get(conversation_id)
        if conversation is None or conversation.kind == "monologue":
            return None
        if conversation.source == "email":
            return "emails", "Emails"
        if conversation.kind == "group":
            return "groups", "Ομαδικά"
        others = [p for p in conversation.participants if p != participants.subject.id]
        return (others[0], participants.name(others[0])) if others else None

    texts: dict[str, list[str]] = defaultdict(list)
    bursts: dict[str, list[int]] = defaultdict(list)
    names: dict[str, str] = {}
    previous: dict[str, bool] = {}  # per conversation: was the last message the subject's?
    every = messages if messages is not None else read_messages(normalized)
    for message in sorted(every, key=lambda m: (m.conversation_id, m.sequence)):
        if not split.in_train(message.conversation_id, message.sequence):
            continue
        found = audience(message.conversation_id)
        if found is None or message.author is None:
            continue
        key, name = found
        if message.is_subject:
            text = message_text(message).strip()
            if not text:
                continue
            names[key] = name
            texts[key].append(text)
            if previous.get(message.conversation_id):
                bursts[key][-1] += 1
            else:
                bursts[key].append(1)
        previous[message.conversation_id] = message.is_subject

    def measures(lines: list[str], runs: list[int]) -> dict:
        lettered = [t for t in lines if GREEK.search(t) or LATIN.search(t)]
        latin = [t for t in lettered if LATIN.search(t) and not GREEK.search(t)]
        capitals = [t for t in lettered if t[:1].isupper()]
        return {
            "messages": len(lines),
            "greeklish": round(len(latin) / len(lettered), 2) if lettered else 0.0,
            "words": round(sum(len(t.split()) for t in lines) / len(lines), 1),
            "burst": round(sum(runs) / len(runs), 2) if runs else 1.0,
            "emoji": round(sum(bool(EMOJI.search(t)) for t in lines) / len(lines), 2),
            "capitals": round(len(capitals) / len(lettered), 2) if lettered else 0.0,
        }

    people = [
        {"id": key, "name": names[key], **measures(texts[key], bursts[key])}
        for key in texts
        if len(texts[key]) >= MIN_MESSAGES
    ]
    people.sort(key=lambda row: row["messages"], reverse=True)
    # Everyone together, in chats: emails are far longer and have their own row, and with
    # them in, a person who writes four words in a chat would look like one who writes eight.
    chats = [key for key in texts if key != "emails"]
    everything = [t for key in chats for t in texts[key]]
    runs = [r for key in chats for r in bursts[key]]
    return {
        "overall": measures(everything, runs) if everything else None,
        "people": people,
    }
