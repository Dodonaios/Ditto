"""Ditto shared data schema: conversations, messages and the train / held-out split."""

from .models import (
    DIALOG_KINDS,
    SCHEMA_VERSION,
    Conversation,
    Kind,
    Message,
    MessageType,
    message_id,
)
from .split import Split, load_split, save_split

__version__ = "0.1.0"

__all__ = [
    "DIALOG_KINDS",
    "SCHEMA_VERSION",
    "Conversation",
    "Kind",
    "Message",
    "MessageType",
    "Split",
    "__version__",
    "load_split",
    "message_id",
    "save_split",
]
