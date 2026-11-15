"""Reading and writing the normalized data: one JSON object per line."""

from collections.abc import Iterable, Iterator
from pathlib import Path

from pydantic import BaseModel

from .models import Conversation, Message, Participants

CONVERSATIONS_FILE = "conversations.jsonl"
MESSAGES_FILE = "messages.jsonl"
# Counts per source from the last ingest run. Numbers only.
REPORT_FILE = "ingest_report.json"
# Display names of the subject and of the people in the kept conversations.
PARTICIPANTS_FILE = "participants.json"


def write_jsonl(path: Path, rows: Iterable[BaseModel]) -> int:
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as out:
        for row in rows:
            out.write(row.model_dump_json() + "\n")
            count += 1
    return count


def read_jsonl[T: BaseModel](path: Path, model: type[T]) -> Iterator[T]:
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield model.model_validate_json(line)


def read_conversations(normalized: Path) -> list[Conversation]:
    return list(read_jsonl(normalized / CONVERSATIONS_FILE, Conversation))


def read_messages(normalized: Path) -> Iterator[Message]:
    return read_jsonl(normalized / MESSAGES_FILE, Message)


def read_participants(normalized: Path) -> Participants | None:
    path = normalized / PARTICIPANTS_FILE
    if not path.is_file():
        return None
    return Participants.model_validate_json(path.read_text(encoding="utf-8"))
