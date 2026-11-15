"""What every connector returns."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawMessage:
    timestamp: datetime
    # The name or address as it appears in the export. None for system lines,
    # and for files the subject wrote alone (documents, notes).
    author: str | None
    content: str = ""
    type: str = "text"
    media_path: str | None = None


@dataclass
class RawConversation:
    source: str
    key: str  # stable inside the source: the same chat gets the same key on a re-export
    title: str | None
    messages: list[RawMessage]
    # Everyone who takes part, as they appear in the export (authors are added to this).
    participants: set[str] = field(default_factory=set)
    monologue: bool = False  # written by the subject alone
    # A group chat, even if only two people wrote: the export shows only those who wrote.
    is_group: bool = False
