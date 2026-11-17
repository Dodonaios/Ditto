"""Direct messages from Meta's «Download your information» exports: Instagram and Messenger.

Both write each conversation to a folder of its own, as JSON, in one or more files:

    your_instagram_activity/messages/inbox/<thread>/message_1.json
    your_facebook_activity/messages/inbox/<thread>/message_1.json   (also e2ee_cutover/)

Each file has the participants, a title and the messages, newest first. Message requests
(people the person never answered) are not read.

Meta writes the text wrongly encoded: UTF-8 bytes stored as if each were a Latin-1
character, so Greek comes out as «ÎÎ±Î»Î·Î¼Î­ÏÎ±». Every string is turned back into the
UTF-8 it was before anything else is done with it.
"""

import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from .base import RawConversation, RawMessage

INSTAGRAM_SOURCE = "instagram"
MESSENGER_SOURCE = "messenger"

# Folders of conversations the person took part in; not "message_requests".
THREAD_FOLDERS = ("inbox", "e2ee_cutover")

# What a message without text carries, and what kind of message that makes it.
_MEDIA = (
    ("photos", "image"),
    ("videos", "video"),
    ("audio_files", "voice"),
    ("gifs", "video"),
    ("files", "file"),
    ("sticker", "sticker"),
)


def fix_text(value: str) -> str:
    """Undo Meta's encoding: the UTF-8 bytes that were stored as Latin-1 characters."""
    try:
        return value.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return value  # already right, or not this mistake


def read_instagram(folder: Path) -> Iterator[RawConversation]:
    return _read(folder, INSTAGRAM_SOURCE)


def read_messenger(folder: Path) -> Iterator[RawConversation]:
    return _read(folder, MESSENGER_SOURCE)


def _read(folder: Path, source: str) -> Iterator[RawConversation]:
    threads: dict[Path, list[Path]] = {}
    for path in sorted(folder.rglob("message_*.json")):
        parts = path.parts
        if len(parts) >= 3 and parts[-3] in THREAD_FOLDERS and "messages" in parts:
            threads.setdefault(path.parent, []).append(path)
    for thread, files in sorted(threads.items()):
        conversation = _thread(source, thread.name, files)
        if conversation is not None and conversation.messages:
            yield conversation


def _thread(source: str, key: str, files: list[Path]) -> RawConversation | None:
    participants: set[str] = set()
    messages: list[RawMessage] = []
    title: str | None = None
    group = False
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        title = title or fix_text(str(data.get("title") or "")).strip() or None
        group = group or str(data.get("thread_type", "")).endswith("Group")
        for person in data.get("participants", []):
            name = fix_text(str(person.get("name", ""))).strip()
            if name:
                participants.add(name)
        for item in data.get("messages", []):
            message = _message(item)
            if message is not None:
                messages.append(message)
    if not messages:
        return None
    messages.sort(key=lambda message: message.timestamp)
    authors = {message.author for message in messages if message.author}
    return RawConversation(
        source=source,
        key=key,
        title=title,
        messages=messages,
        participants=participants | authors,
        is_group=group or len(participants | authors) > 2,
    )


def _message(item: dict) -> RawMessage | None:
    try:
        timestamp = datetime.fromtimestamp(int(item["timestamp_ms"]) / 1000)
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    author = fix_text(str(item.get("sender_name") or "")).strip() or None
    if item.get("is_unsent") or item.get("is_geoblocked_for_viewer"):
        return None
    if "call_duration" in item:
        return RawMessage(timestamp, None, "call", "system")
    content = fix_text(str(item.get("content") or "")).strip()
    for field, kind in _MEDIA:
        if item.get(field):
            # The media itself stays out: it is often of other people, and never needed.
            return RawMessage(timestamp, author, "", kind)
    if not content:
        return None
    return RawMessage(timestamp, author, content)
