"""The split step: runs once after ingest, and again whenever new data arrives (PLAN.md 3.2)."""

from collections import Counter
from pathlib import Path

from ditto_schema import Split, load_split, save_split
from ditto_schema.io import read_conversations, read_messages


def run(root: Path) -> Split:
    normalized = root / "normalized"
    counts = Counter(message.conversation_id for message in read_messages(normalized))
    split = load_split(root / "split") or Split()
    for conversation in read_conversations(normalized):
        split.extend(conversation, counts[conversation.conversation_id])
    save_split(root / "split", split)
    return split
