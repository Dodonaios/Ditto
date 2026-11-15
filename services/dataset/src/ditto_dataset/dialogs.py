"""Dialog dataset v0: what came before -> what the subject answered (PLAN.md 3.4).

Built from the train part of the split only, and only from conversations that
have someone to answer. Consecutive messages by one author are one turn, kept
apart with the protocol's marker, so the bursts survive. One example per turn of
the subject, with the turns before it as context. Greeklish, emoji and spelling
stay exactly as written.
"""

from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

from ditto_schema import DIALOG_KINDS, Conversation, Message, Participants, Split, load_split
from ditto_schema.io import read_conversations, read_messages, read_participants, write_jsonl
from ditto_schema.protocol import join_turn, message_text

DIALOGS_FILE = "dialogs_v0.jsonl"
CONTEXT_TURNS = 12


class Turn(BaseModel):
    author: str
    name: str  # the author's display name
    is_subject: bool
    text: str  # one or more messages, joined with the protocol's marker


class DialogExample(BaseModel):
    id: str  # the id of the first message of the reply
    conversation_id: str
    source: str
    kind: str
    subject_name: str
    others: list[str]  # who the subject is talking to: ids
    other_names: list[str]
    context: list[Turn]
    reply: str


def turns(messages: list[Message], names: Participants) -> list[tuple[Turn, Message]]:
    """Messages grouped into turns, each with its first message."""
    grouped: list[tuple[str, Message, list[str]]] = []
    for message in messages:
        text = message_text(message)
        if message.type == "system" or message.author is None or not text:
            continue
        if grouped and grouped[-1][0] == message.author:
            grouped[-1][2].append(text)
        else:
            grouped.append((message.author, message, [text]))
    return [
        (
            Turn(
                author=author,
                name=names.name(author),
                is_subject=first.is_subject,
                text=join_turn(texts),
            ),
            first,
        )
        for author, first, texts in grouped
    ]


def examples(
    conversation: Conversation, messages: list[Message], names: Participants
) -> list[DialogExample]:
    out = []
    sequence = turns(messages, names)
    others = [p for p in conversation.participants if p != conversation.subject]
    for index, (turn, first) in enumerate(sequence):
        # A reply needs something to reply to, and some words of its own.
        if not turn.is_subject or index == 0 or not any(c.isalnum() for c in turn.text):
            continue
        context = [earlier for earlier, _ in sequence[max(0, index - CONTEXT_TURNS) : index]]
        out.append(
            DialogExample(
                id=first.id,
                conversation_id=conversation.conversation_id,
                source=conversation.source,
                kind=conversation.kind,
                subject_name=names.subject.name,
                others=others,
                other_names=[names.name(other) for other in others],
                context=context,
                reply=turn.text,
            )
        )
    return out


def build(
    conversations: list[Conversation], messages: list[Message], split: Split, names: Participants
):
    grouped: dict[str, list[Message]] = defaultdict(list)
    for message in messages:
        if split.in_train(message.conversation_id, message.sequence):
            grouped[message.conversation_id].append(message)
    for conversation in conversations:
        if conversation.kind in DIALOG_KINDS:
            train = sorted(grouped[conversation.conversation_id], key=lambda m: m.sequence)
            yield from examples(conversation, train, names)


def run(root: Path) -> tuple[int, int]:
    """Write root/datasets/dialogs_v0.jsonl. Returns (examples, conversations with examples)."""
    split = load_split(root / "split")
    conversations = read_conversations(root / "normalized")
    names = read_participants(root / "normalized")
    built = list(build(conversations, list(read_messages(root / "normalized")), split, names))
    write_jsonl(root / "datasets" / DIALOGS_FILE, built)
    return len(built), len({example.conversation_id for example in built})
