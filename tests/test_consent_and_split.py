"""The two rules that are never relaxed: the consent filter and the one split."""

from datetime import datetime

from ditto_ingest.connectors import RawConversation, RawMessage
from ditto_ingest.people import People
from ditto_ingest.pipeline import normalize
from ditto_schema import Conversation, Split

NOW = datetime(2026, 3, 14, 21, 45)

PEOPLE = People.model_validate(
    {
        "subject": {
            "id": "me",
            "name": "Εγώ",
            "aliases": {"whatsapp": ["Εγώ"], "email": ["me@x.gr"]},
        },
        "people": [
            {"id": "lena", "name": "Λένα", "consent": True, "aliases": {"whatsapp": ["Λένα Δ."]}},
            {"id": "nikos", "name": "Νίκος", "consent": True, "aliases": {"whatsapp": ["Νίκος"]}},
            {
                "id": "petros",
                "name": "Πέτρος",
                "consent": False,
                "aliases": {"whatsapp": ["Πέτρος"]},
            },
        ],
    }
)


def chat(*authors: str, title: str = "x", group: bool = False, extra: set[str] | None = None):
    return RawConversation(
        source="whatsapp",
        key=title,
        title=title,
        messages=[RawMessage(NOW, author, "γεια") for author in authors],
        participants=set(authors) | (extra or set()),
        is_group=group,
    )


# --- Consent ------------------------------------------------------------------


def test_conversation_with_consenting_person_is_kept():
    conversation, messages = normalize(chat("Εγώ", "  λένα δ. "), PEOPLE)

    assert conversation.kind == "dm"
    assert conversation.participants == ["lena", "me"]
    assert [(m.author, m.is_subject, m.sequence) for m in messages] == [
        ("me", True, 0),
        ("lena", False, 1),
    ]
    assert messages[1].id == f"{conversation.conversation_id}:000001"


def test_unknown_person_rejects_the_whole_conversation():
    assert normalize(chat("Εγώ", "Λένα Δ.", "Άγνωστος"), PEOPLE) is None


def test_person_who_did_not_consent_rejects_the_whole_conversation():
    assert normalize(chat("Εγώ", "Πέτρος"), PEOPLE) is None


def test_silent_participant_without_consent_also_rejects():
    # Someone who only received an email, and never wrote, still counts.
    assert normalize(chat("Εγώ", "Λένα Δ.", extra={"Πέτρος"}), PEOPLE) is None


def test_consent_is_per_source():
    # "Λένα Δ." is a known name on WhatsApp only: elsewhere the same text proves nothing.
    raw = chat("Εγώ", "Λένα Δ.")
    raw.source = "email"

    assert normalize(raw, PEOPLE) is None


def test_group_needs_everyone_who_wrote():
    members = ("Εγώ", "Λένα Δ.", "Νίκος")

    assert normalize(chat(*members, "Πέτρος", group=True), PEOPLE) is None
    conversation, _ = normalize(chat(*members, group=True), PEOPLE)
    assert conversation.kind == "group"
    # A group where only two people wrote is still a group.
    conversation, _ = normalize(chat("Εγώ", "Νίκος", group=True), PEOPLE)
    assert conversation.kind == "group"


def test_monologue_belongs_to_the_subject():
    raw = RawConversation(
        "note", "idea.md", "idea", [RawMessage(NOW, None, "σκέψη")], monologue=True
    )

    conversation, messages = normalize(raw, PEOPLE)

    assert conversation.kind == "monologue"
    assert conversation.participants == ["me"]
    assert messages[0].author == "me" and messages[0].is_subject


# --- Split --------------------------------------------------------------------


def conversation(kind: str = "dm", cid: str = "whatsapp:abc") -> Conversation:
    return Conversation(
        conversation_id=cid, subject="me", source="whatsapp", kind=kind, participants=["me"]
    )


def test_split_holds_out_the_tail_of_a_dialog():
    split = Split()
    split.extend(conversation(), 100)

    assert all(split.in_train("whatsapp:abc", sequence) for sequence in range(90))
    assert not any(split.in_train("whatsapp:abc", sequence) for sequence in range(90, 100))
    assert split.counts() == (90, 10)


def test_anything_the_split_does_not_cover_is_not_train():
    split = Split()
    split.extend(conversation(), 100)

    assert not split.in_train("whatsapp:abc", 100)  # arrived after the split
    assert not split.in_train("whatsapp:other", 0)  # a conversation the split never saw


def test_extending_never_moves_held_out_messages_into_train():
    split = Split()
    split.extend(conversation(), 100)
    split.extend(conversation(), 150)

    held = [s for s in range(150) if not split.in_train("whatsapp:abc", s)]
    assert held == [*range(90, 100), *range(145, 150)]

    split.extend(conversation(), 150)  # running the step again changes nothing
    assert split.counts() == (135, 15)


def test_monologues_and_short_conversations_hold_nothing_out():
    split = Split()
    split.extend(conversation("monologue", "note:1"), 1)
    split.extend(conversation("dm", "whatsapp:short"), 9)

    assert split.counts() == (10, 0)
