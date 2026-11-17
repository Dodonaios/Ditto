"""Connectors: one module per source, all producing the same raw shape.

A connector only reads files and reports what it found. It knows nothing about
consent or person ids: the pipeline resolves names and decides what is kept.
"""

from collections.abc import Callable, Iterator
from pathlib import Path

from . import files, mbox, meta, whatsapp
from .base import RawConversation, RawMessage

# Source name -> (folder under raw/, reader).
CONNECTORS: dict[str, tuple[str, Callable[[Path], Iterator[RawConversation]]]] = {
    whatsapp.SOURCE: ("whatsapp", whatsapp.read),
    mbox.SOURCE: ("email", mbox.read),
    files.DOCUMENT_SOURCE: ("documents", files.read_documents),
    files.NOTE_SOURCE: ("notes", files.read_notes),
    # Direct messages from Meta's exports; the photos in the same folders go to the face step.
    meta.INSTAGRAM_SOURCE: ("instagram", meta.read_instagram),
    meta.MESSENGER_SOURCE: ("facebook", meta.read_messenger),
}

__all__ = ["CONNECTORS", "RawConversation", "RawMessage"]
