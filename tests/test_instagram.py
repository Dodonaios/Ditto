"""Direct messages from Instagram and Messenger exports. Made-up people and messages only."""

import json
import zipfile

from ditto_builder import uploads
from ditto_ingest import pipeline
from ditto_ingest.connectors import meta
from ditto_ingest.people import People, Person
from ditto_ingest.scan import scan

INBOX = "your_instagram_activity/messages/inbox"


def mangled(text: str) -> str:
    """What Meta writes: the UTF-8 bytes, each stored as if it were a Latin-1 character."""
    return text.encode("utf-8").decode("latin-1")


def thread(
    participants: list[str], messages: list[tuple[str, int, dict]], title: str, **extra
) -> str:
    """A message_1.json as Meta writes it: names and text mangled, newest message first."""
    return json.dumps(
        {
            "participants": [{"name": mangled(name)} for name in participants],
            "messages": [
                {"sender_name": mangled(sender), "timestamp_ms": ms, **fields}
                for sender, ms, fields in sorted(messages, key=lambda m: -m[1])
            ],
            "title": mangled(title),
            **extra,
        },
        ensure_ascii=True,
    )


def text(value: str) -> dict:
    return {"content": mangled(value)}


def write_export(root):
    """A made-up Instagram export: a chat with a friend, a group, and a message request."""
    friend = root / INBOX / "lydiamarkou_1234567890"
    friend.mkdir(parents=True)
    (friend / "message_1.json").write_text(
        thread(
            ["Λυδία Μάρκου", "Νίκος Αλεξίου"],
            [
                ("Λυδία Μάρκου", 1_763_000_000_000, text("καλημέρα! πάμε θάλασσα;")),
                ("Νίκος Αλεξίου", 1_763_000_060_000, text("pame")),
                ("Νίκος Αλεξίου", 1_763_000_065_000, text("se 1 wra")),
                ("Λυδία Μάρκου", 1_763_000_100_000, {"photos": [{"uri": "x.jpg"}]}),
                ("Νίκος Αλεξίου", 1_763_000_120_000, {"is_unsent": True}),
            ],
            "Λυδία Μάρκου",
        ),
        encoding="utf-8",
    )
    group = root / INBOX / "ksadelfia_9876543210"
    group.mkdir(parents=True)
    (group / "message_1.json").write_text(
        thread(
            ["Νίκος Αλεξίου", "Λυδία Μάρκου", "Ρένα Πάλλη"],
            [("Ρένα Πάλλη", 1_763_100_000_000, text("ποιος φέρνει παγωτό;"))],
            "ξαδέρφια",
        ),
        encoding="utf-8",
    )
    request = root / "your_instagram_activity/messages/message_requests/agnostos_111"
    request.mkdir(parents=True)
    (request / "message_1.json").write_text(
        thread(["Άγνωστος", "Νίκος Αλεξίου"], [("Άγνωστος", 1, text("γεια"))], "Άγνωστος"),
        encoding="utf-8",
    )


def test_meta_text_is_turned_back_into_greek():
    assert meta.fix_text(mangled("Καλημέρα, τι κάνεις;")) == "Καλημέρα, τι κάνεις;"
    assert meta.fix_text("already fine") == "already fine"
    assert meta.fix_text("Καλημέρα") == "Καλημέρα"  # real Greek is left alone


def test_instagram_dms_are_read_in_order_without_media_or_requests(tmp_path):
    write_export(tmp_path)

    found = {c.key: c for c in meta.read_instagram(tmp_path)}

    assert set(found) == {"lydiamarkou_1234567890", "ksadelfia_9876543210"}  # no request
    chat = found["lydiamarkou_1234567890"]
    assert chat.title == "Λυδία Μάρκου" and chat.source == "instagram" and not chat.is_group
    assert [(m.author, m.content, m.type) for m in chat.messages] == [
        ("Λυδία Μάρκου", "καλημέρα! πάμε θάλασσα;", "text"),
        ("Νίκος Αλεξίου", "pame", "text"),
        ("Νίκος Αλεξίου", "se 1 wra", "text"),
        ("Λυδία Μάρκου", "", "image"),  # the photo itself is never kept
    ]
    assert all(m.media_path is None for m in chat.messages)
    assert found["ksadelfia_9876543210"].is_group


def test_upload_keeps_photos_and_dms_but_not_their_media_or_requests(tmp_path):
    archive = tmp_path / "instagram-nikos-2026.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("media/posts/202611/p1.jpg", b"jpg")
        bundle.writestr("your_instagram_activity/media/profile_photos.json", "{}")
        bundle.writestr(f"{INBOX}/lydia_1/message_1.json", "{}")
        bundle.writestr(f"{INBOX}/lydia_1/message_2.json", "{}")
        bundle.writestr(f"{INBOX}/lydia_1/photos/sent.jpg", b"jpg")
        bundle.writestr(
            "your_instagram_activity/messages/message_requests/x_1/message_1.json", "{}"
        )
        bundle.writestr("personal_information/personal_information.json", "{}")

    done = uploads.unpack(archive, "auto", tmp_path / "raw")

    kept = sorted(
        p.relative_to(tmp_path / "raw" / "instagram" / "instagram-nikos-2026").as_posix()
        for p in (tmp_path / "raw").rglob("*")
        if p.is_file()
    )
    assert done["kind"] == "instagram"
    assert kept == sorted(
        [
            f"{INBOX}/lydia_1/message_1.json",
            f"{INBOX}/lydia_1/message_2.json",
            "media/posts/202611/p1.jpg",
            "your_instagram_activity/media/profile_photos.json",
        ]
    )


def test_dms_reach_the_twin_only_with_everyone_s_consent(tmp_path):
    write_export(tmp_path / "raw" / "instagram")
    assert {row["alias"] for row in scan(tmp_path / "raw")["sources"]["instagram"]} == {
        "Νίκος Αλεξίου",
        "Λυδία Μάρκου",
        "Ρένα Πάλλη",
    }
    people = People(
        subject=Person(id="nikos", name="Νίκος Αλεξίου", aliases={"instagram": ["Νίκος Αλεξίου"]}),
        people=[
            Person(
                id="lydia",
                name="Λυδία Μάρκου",
                consent=True,
                aliases={"instagram": ["Λυδία Μάρκου"]},
            ),
            Person(
                id="rena", name="Ρένα Πάλλη", consent=False, aliases={"instagram": ["Ρένα Πάλλη"]}
            ),
        ],
    )
    (tmp_path / "consent").mkdir()
    (tmp_path / "normalized").mkdir()
    (tmp_path / "consent" / "people.json").write_text(people.model_dump_json(), encoding="utf-8")

    report = pipeline.run(tmp_path)

    counts = report["instagram"]
    assert counts["found"] == 2 and counts["kept"] == 1  # the group has Ρένα, who said no
    assert counts["rejected_no_consent"] == 1
    written = (tmp_path / "normalized" / "messages.jsonl").read_text(encoding="utf-8")
    assert "πάμε θάλασσα" in written and "παγωτό" not in written
