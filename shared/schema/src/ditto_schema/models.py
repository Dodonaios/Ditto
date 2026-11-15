"""The common schema every connector writes and every later step reads (PLAN.md 3.1)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

SCHEMA_VERSION = "1"

Kind = Literal["dm", "group", "monologue"]
MessageType = Literal[
    "text", "voice", "image", "video", "sticker", "file", "media", "reaction", "system"
]

# Conversation kinds that have someone to answer. Only these are replayed by the eval.
DIALOG_KINDS: frozenset[str] = frozenset({"dm", "group"})


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str
    subject: str
    source: str  # the connector that produced it: whatsapp, email, document, note
    kind: Kind
    participants: list[str]  # stable person ids, the subject included
    title: str | None = None  # group name, email subject, file name
    schema_version: str = SCHEMA_VERSION


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    conversation_id: str
    # Chat exports carry the phone's local time with no zone; emails carry an offset.
    timestamp: datetime
    sequence: int  # order inside the conversation, from 0
    author: str | None  # stable person id; None for system lines
    is_subject: bool
    reply_to: str | None = None
    type: MessageType = "text"
    content: str = ""
    media_path: str | None = None


class Participant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str


class Participants(BaseModel):
    """Who is who in the normalized data: ids to display names. Consenting people only."""

    model_config = ConfigDict(extra="forbid")

    subject: Participant
    people: list[Participant] = []

    def name(self, person_id: str | None) -> str:
        for person in [self.subject, *self.people]:
            if person.id == person_id:
                return person.name
        return person_id or ""


def message_id(conversation_id: str, sequence: int) -> str:
    return f"{conversation_id}:{sequence:06d}"
