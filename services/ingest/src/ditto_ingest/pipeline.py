"""Raw exports -> consent filter -> normalized data in the common schema.

The filter runs before anything is written: a conversation with even one
participant who has not consented leaves no trace in the output. The report
holds counts only, never names, titles or text.
"""

import hashlib
import json
from collections import Counter
from pathlib import Path

from ditto_schema import Conversation, Message, Participant, Participants, message_id
from ditto_schema.io import (
    CONVERSATIONS_FILE,
    MESSAGES_FILE,
    PARTICIPANTS_FILE,
    REPORT_FILE,
    write_jsonl,
)

from .connectors import CONNECTORS, RawConversation
from .people import People, load_people


def conversation_id(raw: RawConversation) -> str:
    digest = hashlib.sha1(raw.key.encode("utf-8")).hexdigest()[:12]
    return f"{raw.source}:{digest}"


def normalize(raw: RawConversation, people: People) -> tuple[Conversation, list[Message]] | None:
    """The conversation in the common schema, or None if it may not be kept."""
    subject = people.subject
    aliases = raw.participants | {m.author for m in raw.messages if m.author}
    resolved = {alias: people.resolve(raw.source, alias) for alias in aliases}
    if not all(people.has_consented(person) for person in resolved.values()):
        return None

    participants = {subject.id} | {person.id for person in resolved.values()}
    if raw.monologue or participants == {subject.id}:
        kind = "monologue"
    elif raw.is_group or len(participants) > 2:
        kind = "group"
    else:
        kind = "dm"

    cid = conversation_id(raw)
    conversation = Conversation(
        conversation_id=cid,
        subject=subject.id,
        source=raw.source,
        kind=kind,
        participants=sorted(participants),
        title=raw.title,
    )
    messages = []
    for sequence, message in enumerate(raw.messages):
        if message.author is None:
            author = subject.id if raw.monologue else None
        else:
            author = resolved[message.author].id
        messages.append(
            Message(
                id=message_id(cid, sequence),
                conversation_id=cid,
                timestamp=message.timestamp,
                sequence=sequence,
                author=author,
                is_subject=author == subject.id,
                type=message.type,
                content=message.content,
                media_path=message.media_path,
            )
        )
    return conversation, messages


def run(root: Path) -> dict:
    """Run every connector under root/raw and write root/normalized. Returns the report."""
    people = load_people(root / "consent")
    kept: dict[str, tuple[Conversation, list[Message]]] = {}
    report: dict[str, Counter] = {}
    errors: dict[str, str] = {}

    for source, (folder, read) in CONNECTORS.items():
        counts = report.setdefault(source, Counter())
        if not (root / "raw" / folder).is_dir():
            continue
        try:
            for raw in read(root / "raw" / folder):
                counts["found"] += 1
                result = normalize(raw, people)
                if result is None:
                    counts["rejected_no_consent"] += 1
                    continue
                conversation, messages = result
                previous = kept.get(conversation.conversation_id)
                if previous is not None:
                    # The same chat exported twice: keep the longer copy.
                    counts["duplicates"] += 1
                    if len(previous[1]) >= len(messages):
                        continue
                kept[conversation.conversation_id] = (conversation, messages)
        except Exception as error:  # noqa: BLE001
            # A file the connector could not read stops this source, not the whole run.
            # Only the kind of error is kept: its message could quote the file.
            counts["stopped_by_error"] += 1
            errors[source] = type(error).__name__

    for conversation, messages in kept.values():
        counts = report[conversation.source]
        counts["kept"] += 1
        counts["messages"] += len(messages)
        counts["messages_by_subject"] += sum(message.is_subject for message in messages)

    out = root / "normalized"
    write_jsonl(out / CONVERSATIONS_FILE, (conversation for conversation, _ in kept.values()))
    write_jsonl(out / MESSAGES_FILE, (m for _, messages in kept.values() for m in messages))
    present = {p for conversation, _ in kept.values() for p in conversation.participants}
    participants = Participants(
        subject=Participant(id=people.subject.id, name=people.subject.name),
        people=[Participant(id=p.id, name=p.name) for p in people.people if p.id in present],
    )
    (out / PARTICIPANTS_FILE).write_text(
        participants.model_dump_json(indent=1) + "\n", encoding="utf-8"
    )
    summary: dict = {source: dict(counts) for source, counts in report.items()}
    for source, error in errors.items():
        summary[source]["error"] = error
    (out / REPORT_FILE).write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    return summary
