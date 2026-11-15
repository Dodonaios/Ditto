"""The one train / held-out split (PLAN.md 3.2).

It is defined once, right after ingest, and only ever extended. A message is in
the train part only if the split says so: anything the split does not cover yet
counts as held out, so nothing can reach training by accident.
"""

import math
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .models import DIALOG_KINDS, SCHEMA_VERSION, Conversation

SPLIT_FILE = "split.json"
HELD_OUT_FRACTION = 0.1
# A stretch of fewer messages than this is too short to hold anything out.
MIN_MESSAGES = 10


class ConversationSplit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_count: int  # how many messages the split covers: sequences 0 .. count-1
    held_out: list[tuple[int, int]] = []  # sequence ranges, start included, end excluded


class Split(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = SCHEMA_VERSION
    held_out_fraction: float = HELD_OUT_FRACTION
    conversations: dict[str, ConversationSplit] = {}

    def in_train(self, conversation_id: str, sequence: int) -> bool:
        entry = self.conversations.get(conversation_id)
        if entry is None or not 0 <= sequence < entry.message_count:
            return False
        return not any(start <= sequence < end for start, end in entry.held_out)

    def extend(self, conversation: Conversation, message_count: int) -> None:
        """Cover a new conversation, or the new tail of a known one.

        The last part of the new stretch is held out. Ranges that were already
        held out never change.
        """
        entry = self.conversations.setdefault(
            conversation.conversation_id, ConversationSplit(message_count=0)
        )
        new = message_count - entry.message_count
        if new <= 0:
            return
        if conversation.kind in DIALOG_KINDS and new >= MIN_MESSAGES:
            held = math.ceil(new * self.held_out_fraction)
            entry.held_out.append((message_count - held, message_count))
        entry.message_count = message_count

    def counts(self) -> tuple[int, int]:
        """(train messages, held-out messages)."""
        total = sum(entry.message_count for entry in self.conversations.values())
        held = sum(
            end - start for entry in self.conversations.values() for start, end in entry.held_out
        )
        return total - held, held


def load_split(split_dir: Path) -> Split | None:
    path = split_dir / SPLIT_FILE
    if not path.is_file():
        return None
    return Split.model_validate_json(path.read_text(encoding="utf-8"))


def save_split(split_dir: Path, split: Split) -> None:
    text = split.model_dump_json(indent=1)
    (split_dir / SPLIT_FILE).write_text(text + "\n", encoding="utf-8", newline="\n")
