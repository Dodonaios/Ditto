"""WhatsApp «Export chat» text files, from Android and from iPhone.

Android:  14/03/2026, 21:45 - Name: text
iPhone:   [14/03/2026, 21:45:10] Name: text

One .txt file is one chat. Lines that do not start with a date continue the
previous message. The export has no time zone and (on Android) no seconds, and
it does not say which message a reply answers.
"""

import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from .base import RawConversation, RawMessage

SOURCE = "whatsapp"

_MARKS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\ufeff"))

_LINE = re.compile(
    r"""^\[?
    (?P<a>\d{1,4})[./-](?P<b>\d{1,2})[./-](?P<c>\d{1,4}),?\s
    (?P<hour>\d{1,2})[:.](?P<minute>\d{2})(?:[:.](?P<second>\d{2}))?
    (?:\s?(?P<half>[AaPp]\.?\s?[Mm]\.?|[πμ]\.\s?μ\.))?
    (?:\]\s|\s-\s)
    (?P<rest>.*)$""",
    re.VERBOSE,
)

_TITLE_PREFIXES = ("WhatsApp Chat with ", "WhatsApp Chat - ", "Συνομιλία WhatsApp με ")

# System lines that only a group chat has.
_GROUP_EVENTS = (
    "created group", "added", "joined using", "changed the group", "changed this group",
    "δημιούργησε την ομάδα", "πρόσθεσε", "άλλαξε το θέμα", "άλλαξε την εικόνα",
)  # fmt: skip
_ENCRYPTION_NOTICE = ("end-to-end encrypted", "κρυπτογράφηση από άκρο σε άκρο")
_DELETED = (
    "this message was deleted",
    "you deleted this message",
    "αυτό το μήνυμα διαγράφηκε",
    "διαγράψατε αυτό το μήνυμα",
)
_EDITED = re.compile(r"\s*<(This message was edited|Αυτό το μήνυμα έχει υποστεί επεξεργασία)>$")

# Android: "IMG-20260314-WA0003.jpg (file attached)". iPhone: "<attached: 0001-PHOTO-....jpg>".
_ATTACHED = (
    re.compile(r"^(?P<file>\S.*\.\w{2,5}) \((?:file attached|επισυνάπτεται αρχείο)\)$"),
    re.compile(r"^<(?:attached|συνημμένο): (?P<file>.+)>$"),
)
# Media that the export left out. Android does not say what kind it was.
_OMITTED = {
    "<media omitted>": "media",
    "<εξαιρέθηκαν τα πολυμέσα>": "media",
    "image omitted": "image",
    "video omitted": "video",
    "audio omitted": "voice",
    "sticker omitted": "sticker",
    "gif omitted": "video",
    "document omitted": "file",
}
_TYPE_BY_EXTENSION = {
    "opus": "voice", "ogg": "voice", "m4a": "voice", "mp3": "voice", "aac": "voice",
    "jpg": "image", "jpeg": "image", "png": "image", "heic": "image",
    "mp4": "video", "3gp": "video", "mov": "video",
    "webp": "sticker",
}  # fmt: skip


def read(folder: Path) -> Iterator[RawConversation]:
    for path in sorted(folder.rglob("*.txt")):
        conversation = parse(path.read_text(encoding="utf-8", errors="replace"), _title(path))
        if conversation.messages:
            _attach_media(conversation, path.parent, folder)
            yield conversation


def parse(text: str, title: str) -> RawConversation:
    entries: list[tuple[re.Match, list[str]]] = []
    for line in text.splitlines():
        line = line.replace("\u202f", " ").replace("\u00a0", " ")
        match = _LINE.match(line.lstrip("\u200e\u200f\u202a\ufeff"))
        if match:
            entries.append((match, [match["rest"]]))
        elif entries:
            entries[-1][1].append(line)

    day_first = _day_first([match for match, _ in entries])
    messages: list[RawMessage] = []
    group_event = False
    for match, lines in entries:
        try:
            timestamp = _timestamp(match, day_first)
        except ValueError:
            continue  # not a real date: a message line that only looked like one
        body = "\n".join(lines).strip()
        author, separator, content = body.partition(": ")
        # iPhone marks what WhatsApp wrote itself with an invisible character, and in a
        # group it signs those lines with the group's name.
        marked = content.startswith("\u200e")
        author = author.translate(_MARKS).strip()
        content = _EDITED.sub("", content.translate(_MARKS).strip())
        if not separator or "\n" in author:
            # No "Name: " in front: a line WhatsApp wrote itself (joined, left, renamed...).
            body = body.translate(_MARKS)
            group_event = group_event or _contains(body, _GROUP_EVENTS)
            messages.append(RawMessage(timestamp, None, body, "system"))
        elif _contains(content, _ENCRYPTION_NOTICE) or (
            marked and author == title and _message(timestamp, author, content).type == "text"
        ):
            group_event = group_event or _contains(content, _GROUP_EVENTS)
            messages.append(RawMessage(timestamp, None, content, "system"))
        elif content.casefold() in _DELETED:
            continue
        else:
            messages.append(_message(timestamp, author, content))

    authors = {message.author for message in messages if message.author}
    return RawConversation(
        source=SOURCE,
        key=title,
        title=title,
        messages=messages,
        participants=authors,
        is_group=len(authors) > 2 or group_event,
    )


def _message(timestamp: datetime, author: str, content: str) -> RawMessage:
    kind = _OMITTED.get(content.casefold())
    if kind:
        return RawMessage(timestamp, author, "", kind)
    for pattern in _ATTACHED:
        match = pattern.match(content)
        if match:
            name = match["file"].strip()
            extension = name.rsplit(".", 1)[-1].lower()
            kind = _TYPE_BY_EXTENSION.get(extension, "file")
            return RawMessage(timestamp, author, "", kind, media_path=name)
    return RawMessage(timestamp, author, content)


def _contains(text: str, needles: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(needle in lowered for needle in needles)


def _day_first(matches: list[re.Match]) -> bool:
    """Is it day/month or month/day? Decided from the whole file, default day first."""
    if any(int(match["a"]) > 12 for match in matches if len(match["a"]) <= 2):
        return True
    if any(int(match["b"]) > 12 for match in matches):
        return False
    return True


def _timestamp(match: re.Match, day_first: bool) -> datetime:
    a, b, c = int(match["a"]), int(match["b"]), int(match["c"])
    if len(match["a"]) == 4:  # 2026-03-14
        year, month, day = a, b, c
    else:
        day, month = (a, b) if day_first else (b, a)
        year = c + 2000 if c < 100 else c
    hour = int(match["hour"])
    half = (match["half"] or "").replace(".", "").replace(" ", "").casefold()
    if half in ("pm", "μμ") and hour < 12:
        hour += 12
    elif half in ("am", "πμ") and hour == 12:
        hour = 0
    return datetime(year, month, day, hour, int(match["minute"]), int(match["second"] or 0))


def _title(path: Path) -> str:
    """The chat name, from the file name (Android) or from the folder (iPhone's _chat.txt)."""
    name = path.parent.name if path.stem == "_chat" else path.stem
    for prefix in _TITLE_PREFIXES:
        if name.startswith(prefix):
            return name[len(prefix) :].strip()
    return name.strip()


def _attach_media(conversation: RawConversation, chat_folder: Path, raw_folder: Path) -> None:
    """Keep the path of a media file only if the export really contains it."""
    for message in conversation.messages:
        if message.media_path:
            file = chat_folder / message.media_path
            if file.is_file():
                message.media_path = file.relative_to(raw_folder.parent).as_posix()
            else:
                message.media_path = None
