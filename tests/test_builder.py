"""Building a twin from the page: scan, consent, uploads, and the job of steps.

Uses the synthetic persona and a fake LLM. The face step has no models here, so
it is skipped, as it would be on a machine without them.
"""

import io
import json
import re
import struct
import time
import zipfile
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from psy_fake import profile_for

import ditto_llm
from ditto_analyze import analyzer
from ditto_builder import consent, uploads
from ditto_ingest.people import load_people
from ditto_ingest.scan import scan
from ditto_schema.persona import (
    DecisionPattern,
    KnowledgeItem,
    PersonaSections,
    Preference,
    StyleProfile,
)
from ditto_schema.psychometrics import PsychometricSections

REPO = Path(__file__).resolve().parent.parent
PERSONA = REPO / "demo" / "persona"
WHATSAPP_CHAT = (
    "12/03/2026, 21:04 - Νίκος Π.: pame gia kafe?\n"
    "12/03/2026, 21:05 - Εγώ Ο Ίδιος: nai, stis 6\n"
    "12/03/2026, 21:06 - Νίκος Π.: teleia\n"
)


class FakeLLM:
    name = "fake:test"

    def structured(self, system, prompt, schema, effort="high"):
        if schema is PsychometricSections:
            return profile_for(prompt)
        refs = re.findall(r"\[(m\d+)\]", prompt)[:2]
        return PersonaSections(
            knowledge=[KnowledgeItem(topic="δουλειά", statement="Γράφει backend.", evidence=refs)],
            style=[
                StyleProfile(
                    audience="everyone", summary="Σύντομα.", markers=["πεζά"], evidence=refs
                )
            ],
            preferences=[Preference(statement="Το βαρετό κερδίζει.", evidence=refs)],
            decision_patterns=[
                DecisionPattern(pattern="Φτηνό πείραμα.", when="Αγορές.", evidence=refs)
            ],
        )


# --- Scan and consent ---------------------------------------------------------


def test_scan_finds_everyone_who_takes_part_and_suggests_the_subject():
    found = scan(PERSONA / "raw")

    assert set(found["sources"]) == {"whatsapp", "email"}  # documents and notes have no people
    assert found["suggested"]["whatsapp"] == "Άρης Δελής"
    assert found["suggested"]["email"].startswith("aris.delis@")
    whatsapp = {row["alias"]: row for row in found["sources"]["whatsapp"]}
    assert whatsapp["Μυρτώ Σαρρή"]["messages"] > 0
    assert not found["errors"]


def test_consent_rows_round_trip_to_the_same_list():
    current = load_people(PERSONA / "consent")
    found = scan(PERSONA / "raw")

    rows = consent.rows_for(found, current)
    rebuilt = consent.build_people(rows, current)

    for source, items in found["sources"].items():
        for item in items:
            before = current.resolve(source, item["alias"])
            after = rebuilt.resolve(source, item["alias"])
            assert (before is None) == (after is None) or before is None
            if before is not None:
                assert after.id == before.id  # ids of known people are kept
                assert current.has_consented(before) == rebuilt.has_consented(after)
    assert rebuilt.subject.id == current.subject.id


def test_consent_needs_the_subject_and_merges_people_by_name():
    rows = [
        consent.Row(source="whatsapp", alias="Εγώ", name="Άρης", me=True),
        consent.Row(source="email", alias="aris@x.example", me=True),
        consent.Row(source="whatsapp", alias="Μυρτώ", name="Μυρτώ Σαρρή", consent=True),
        consent.Row(source="email", alias="myrto@x.example", name="μυρτώ σαρρή", consent=True),
        consent.Row(source="whatsapp", alias="Νίκος", name="Νίκος", consent=True),
        consent.Row(source="email", alias="nikos@x.example", name="Νίκος", consent=False),
    ]

    people = consent.build_people(rows)

    assert people.subject.name == "Άρης" and set(people.subject.aliases) == {"whatsapp", "email"}
    by_name = {person.name: person for person in people.people}
    assert by_name["Μυρτώ Σαρρή"].aliases == {
        "whatsapp": ["Μυρτώ"],
        "email": ["myrto@x.example"],
    }
    assert by_name["Μυρτώ Σαρρή"].id == "myrto-sarri"
    assert by_name["Νίκος"].consent is False  # one unticked row means no consent
    with pytest.raises(consent.ConsentError):
        consent.build_people([row for row in rows if not row.me])


# --- Uploads ------------------------------------------------------------------


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_loose_files_go_where_their_connector_reads(tmp_path):
    raw = tmp_path / "raw"
    chat = write(tmp_path / "in" / "chat.txt", WHATSAPP_CHAT.encode())
    note = write(tmp_path / "in" / "Λίστα.md", "# Βιβλία\n- ένα\n".encode())
    mail = write(tmp_path / "in" / "all.mbox", b"From x\n")

    assert uploads.place(chat, "WhatsApp Chat with Νίκος.txt", "auto", raw)["kind"] == "whatsapp"
    assert uploads.place(note, "Λίστα.md", "notes", raw)["kind"] == "notes"
    assert uploads.place(mail, "all.mbox", "auto", raw)["kind"] == "email"
    assert uploads.inventory(raw) == {"whatsapp": 1, "email": 1, "notes": 1}
    with pytest.raises(uploads.UploadError):
        uploads.place(write(tmp_path / "in" / "x.exe", b"MZ"), "x.exe", "auto", raw)
    with pytest.raises(uploads.UploadError):
        uploads.place(write(tmp_path / "in" / "a.mbox", b"x"), "a.mbox", "whatsapp", raw)


def zipped(path: Path, entries: dict[str, bytes]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as bundle:
        for name, data in entries.items():
            bundle.writestr(name, data)
    return path


def test_an_instagram_zip_keeps_photos_the_profile_list_and_dms(tmp_path):
    raw = tmp_path / "raw"
    archive = zipped(
        tmp_path / "in" / "instagram-someone.zip",
        {
            "media/other/1.heic": b"photo",
            "media/other/2.jpg": b"photo",
            "your_instagram_activity/media/profile_photos.json": b"{}",
            "your_instagram_activity/messages/inbox/friend_1/message_1.json": b"secret",
            "your_instagram_activity/messages/inbox/friend_1/photos/3.jpg": b"their photo",
            "personal_information/personal_information/personal_information.json": b"email",
            "security_and_login_information/login_and_profile_creation/x.json": b"ip",
        },
    )

    result = uploads.place(archive, "instagram-someone.zip", "auto", raw)

    # The DMs are kept (they reach the twin only with everyone's consent); the photos sent
    # in them, and the account's details, are not.
    assert result == {"kind": "instagram", "files": 4, "dropped": 3}
    kept = sorted(p.relative_to(raw).as_posix() for p in raw.rglob("*") if p.is_file())
    assert kept == [
        "instagram/instagram-someone/media/other/1.heic",
        "instagram/instagram-someone/media/other/2.jpg",
        "instagram/instagram-someone/your_instagram_activity/media/profile_photos.json",
        "instagram/instagram-someone/your_instagram_activity/messages/inbox/friend_1/message_1.json",
    ]


def test_a_file_named_zip_that_is_not_one_is_a_cross_not_an_error(client, tmp_path):
    client.post("/workspace", json={"active": "own"})
    files = [
        ("files", ("photos.zip", io.BytesIO(b"Rar!\x1a\x07\x01\x00 made-up rar"))),
        ("files", ("half.zip", io.BytesIO(b"PK\x03\x04 cut short"))),
        ("files", ("chat.txt", io.BytesIO(WHATSAPP_CHAT.encode()))),
    ]

    body = client.post("/upload", files=files)

    assert body.status_code == 200
    results = {row["name"]: row for row in body.json()["results"]}
    # A RAR is read as one whatever its name; this one is damaged.
    assert results["photos.zip"]["reason"] == "the rar could not be read"
    assert not results["photos.zip"]["ok"]
    assert results["half.zip"]["reason"] == "not a valid zip"
    assert results["chat.txt"]["ok"]  # the other files go in as usual


def test_a_zip_cannot_write_outside_its_folder(tmp_path):
    archive = zipped(tmp_path / "in" / "evil.zip", {"../../escaped.txt": WHATSAPP_CHAT.encode()})

    with pytest.raises(uploads.UploadError):
        uploads.place(archive, "evil.zip", "whatsapp", tmp_path / "raw")
    assert not (tmp_path / "escaped.txt").exists()
    assert uploads.safe_name("..\\..\\a/b/c.txt") == "c.txt"


def test_a_whatsapp_zip_keeps_the_chat_not_the_media(tmp_path):
    archive = zipped(
        tmp_path / "in" / "WhatsApp Chat - Νίκος.zip",
        {"_chat.txt": WHATSAPP_CHAT.encode(), "IMG-001.jpg": b"photo", "PTT-002.opus": b"voice"},
    )

    result = uploads.place(archive, "WhatsApp Chat - Νίκος.zip", "auto", tmp_path / "raw")

    assert result == {"kind": "whatsapp", "files": 1, "dropped": 2}
    assert (tmp_path / "raw" / "whatsapp" / "WhatsApp Chat - Νίκος" / "_chat.txt").is_file()


def rarred(path: Path, entries: dict[str, bytes]) -> Path:
    """A RAR 4 archive with its files stored, not compressed: rarfile reads it with no tool."""

    def block(kind: int, flags: int, body: bytes) -> bytes:
        header = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
        return struct.pack("<H", zlib.crc32(header) & 0xFFFF) + header

    when = (46 << 25) | (3 << 21) | (12 << 16) | (21 << 11) | (4 << 5)  # 12/03/2026 21:04
    out = b"Rar!\x1a\x07\x00" + block(0x73, 0, bytes(6))
    for name, data in entries.items():
        encoded = name.encode()
        size, crc = len(data), zlib.crc32(data)
        fields = struct.pack("<LLBLLBBHL", size, size, 2, crc, when, 20, 0x30, len(encoded), 0x20)
        out += block(0x74, 0x8000, fields + encoded) + data
    out += block(0x7B, 0, b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out)
    return path


def test_a_whatsapp_rar_keeps_the_chat_not_the_media(tmp_path):
    archive = rarred(
        tmp_path / "in" / "WhatsApp Chat - Νίκος.rar",
        {"_chat.txt": WHATSAPP_CHAT.encode(), "IMG-001.jpg": b"photo", "PTT-002.opus": b"voice"},
    )

    result = uploads.place(archive, "WhatsApp Chat - Νίκος.rar", "auto", tmp_path / "raw")

    assert result == {"kind": "whatsapp", "files": 1, "dropped": 2}
    chat = tmp_path / "raw" / "whatsapp" / "WhatsApp Chat - Νίκος" / "_chat.txt"
    assert chat.read_text(encoding="utf-8") == WHATSAPP_CHAT


def test_a_rar_named_zip_is_read_as_a_rar(tmp_path):
    archive = rarred(tmp_path / "in" / "chats.zip", {"_chat.txt": WHATSAPP_CHAT.encode()})

    result = uploads.place(archive, "chats.zip", "auto", tmp_path / "raw")

    assert result == {"kind": "whatsapp", "files": 1, "dropped": 0}
    assert (tmp_path / "raw" / "whatsapp" / "chats" / "_chat.txt").is_file()


def test_a_rar_cannot_write_outside_its_folder(tmp_path):
    archive = rarred(tmp_path / "in" / "evil.rar", {"../../escaped.txt": WHATSAPP_CHAT.encode()})

    with pytest.raises(uploads.UploadError, match="unsafe path"):
        uploads.place(archive, "evil.rar", "whatsapp", tmp_path / "raw")
    assert not (tmp_path / "escaped.txt").exists()


def test_a_broken_rar_is_refused(tmp_path):
    archive = tmp_path / "in" / "broken.rar"
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"not a rar at all")

    with pytest.raises(uploads.UploadError, match="the rar could not be read"):
        uploads.place(archive, "broken.rar", "auto", tmp_path / "raw")


# --- Cost ---------------------------------------------------------------------


def test_cost_is_known_only_for_checked_prices():
    assert ditto_llm.cost_usd("openai:gpt-6-luna", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert ditto_llm.cost_usd("gpt-6-luna", 20_000, 16_000) == pytest.approx(0.01)
    assert ditto_llm.cost_usd("anthropic:some-model", 1, 1) is None


# --- The API and the job ------------------------------------------------------


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DITTO_DEMO_ROOT", str(tmp_path / "work"))
    monkeypatch.setenv("DITTO_OWN_ROOT", str(tmp_path / "own"))
    monkeypatch.setenv("DITTO_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("DITTO_BUILD_DEMO", str(PERSONA))
    monkeypatch.delenv("DITTO_OWN_IS_FOLDER", raising=False)
    monkeypatch.delenv("SUBJECT_ID", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    from ditto_builder import app as builder_app

    builder_app.jobs = builder_app.Jobs()
    return TestClient(builder_app.app)


def finished(client: TestClient) -> dict:
    for _ in range(600):
        status = client.get("/status").json()
        if not status["running"]:
            return status
        time.sleep(0.05)
    raise AssertionError("the job did not finish")


def test_demo_build_from_the_page(client, tmp_path, monkeypatch):
    info = client.get("/info").json()
    assert info["mode"] == "demo" and not info["can_upload"] and info["llm"] is None
    assert info["raw"]["whatsapp"] > 0 and info["raw"]["instagram"] > 0
    assert client.post("/upload", files={"files": ("a.txt", b"x")}).status_code == 403
    assert client.post("/run").status_code == 409  # no consent list saved yet

    rows = client.get("/people").json()["rows"]
    assert any(row["me"] for row in rows)
    assert {row["alias"]: row["consent"] for row in rows}["Μυρτώ Σαρρή"] is True
    saved = client.post("/people", json={"rows": rows}).json()
    assert saved["saved"] and saved["consented"] >= 4

    client.post("/run")
    steps = {step["name"]: step for step in finished(client)["steps"]}
    assert [steps[name]["state"] for name in ("ingest", "split", "dataset")] == ["done"] * 3
    assert steps["face"]["state"] in {"done", "skipped"}
    assert steps["ingest"]["report"]["whatsapp"]["kept"] > 0
    assert steps["split"]["report"]["held_out"] > 0
    work = tmp_path / "work"
    assert (work / "normalized" / "messages.jsonl").is_file()
    assert (work / "raw" / "whatsapp").is_dir()  # the demo's exports, copied in

    estimate = client.get("/estimate").json()
    # The Persona Model and the psychometric profile: one call each.
    assert estimate["calls"] == 2 and estimate["input_tokens"] > 1000 and estimate["usd"] is None
    assert estimate["psychometrics"]["calls"] == 1
    assert client.post("/analyze").status_code == 409  # no key

    monkeypatch.setattr(ditto_llm, "from_env", lambda: FakeLLM())
    client.post("/analyze")
    analysis = finished(client)["steps"][0]
    assert analysis["state"] == "done" and analysis["report"]["model"] == "fake:test"
    assert analysis["progress"] == {"done": 2, "total": 2}  # the page's progress bar
    snapshot = json.loads((work / "analysis" / "mind_snapshot.json").read_text(encoding="utf-8"))
    assert snapshot["knowledge"]
    assert (work / "analysis" / "psychometrics.json").is_file()

    # Only the profile, for a twin analysed before it existed.
    (work / "analysis" / "psychometrics.json").unlink()
    client.post("/psychometrics")
    profile = finished(client)["steps"][0]
    assert profile["name"] == "psychometrics" and profile["state"] == "done"
    assert profile["report"] == {"model": "fake:test", "traits": 1, "situations": 1}
    assert (work / "analysis" / "psychometrics.json").is_file()


def test_own_data_is_uploaded_and_scanned(client, tmp_path, monkeypatch):
    # "own" is what the page sent before profiles: your first twin.
    assert client.post("/workspace", json={"active": "own"}).json()["active"] == "subject_01"

    sent = client.post(
        "/upload",
        data={"kind": "auto"},
        files=[
            ("files", ("WhatsApp Chat with Νίκος Π..txt", io.BytesIO(WHATSAPP_CHAT.encode()))),
            ("files", ("virus.exe", io.BytesIO(b"MZ"))),
        ],
    ).json()

    assert [result["ok"] for result in sent["results"]] == [True, False]
    assert sent["raw"] == {"whatsapp": 1}
    rows = client.get("/people").json()["rows"]
    assert {row["alias"] for row in rows} == {"Νίκος Π.", "Εγώ Ο Ίδιος"}
    # One chat: no telling who exported it, so nobody is marked as the person.
    assert not any(row["me"] for row in rows)
    assert client.get("/info").json()["can_upload"]
    # Your own data lives in its own place, never in the synthetic persona's.
    assert (tmp_path / "own" / "subject_01" / "raw" / "whatsapp").is_dir()
    assert not (tmp_path / "work" / "raw").exists()


def test_switching_workspaces_and_forgetting_your_data(client, tmp_path):
    assert client.get("/workspace").json() == {
        "active": "demo",
        "kind": "demo",
        "has_data": True,
        "own_has_data": False,
        "storage": "volume",
    }
    assert client.post("/workspace", json={"active": "nobody"}).status_code == 400

    client.post("/workspace", json={"active": "own"})
    client.post("/upload", files={"files": ("chat.txt", io.BytesIO(WHATSAPP_CHAT.encode()))})
    assert client.get("/workspace").json()["own_has_data"]
    # The choice is shared through the state folder, so the twin API sees it too.
    assert (tmp_path / "state" / "active").read_text(encoding="utf-8").strip() == "subject_01"

    assert client.post("/own/forget", json={}).status_code == 400  # needs confirming
    after = client.post("/own/forget", json={"confirm": True}).json()
    assert after["active"] == "subject_01" and not after["has_data"]
    assert list((tmp_path / "own" / "subject_01").iterdir()) == []
    # The synthetic persona's files are untouched.
    assert (PERSONA / "raw" / "whatsapp").is_dir()


def test_twins_of_your_own_are_profiles_side_by_side(client, tmp_path):
    made = client.post("/profiles", json={"label": "  Η   Μυρτώ  "}).json()
    profile = made["active"]
    assert profile.startswith("twin-") and made["kind"] == "own" and not made["has_data"]
    folder = tmp_path / "own" / profile
    assert json.loads((folder / "profile.json").read_text(encoding="utf-8"))["label"] == "Η Μυρτώ"
    assert (folder / "raw").is_dir() and (folder / "consent").is_dir()

    # Uploads go to the twin shown, and only there.
    client.post("/upload", files={"files": ("chat.txt", io.BytesIO(WHATSAPP_CHAT.encode()))})
    assert any((folder / "raw" / "whatsapp").iterdir())
    assert not (tmp_path / "own" / "subject_01" / "raw" / "whatsapp").exists()
    assert client.get("/info").json()["profile"] == profile

    # Back to the demo and then to this twin again: its data is still there.
    client.post("/workspace", json={"active": "demo"})
    assert client.post("/workspace", json={"active": profile}).json()["has_data"]

    # Ids that are not twins of your own are refused, and nothing outside the data is touched.
    for wrong in ("../etc", "demo", "Twin", "a" * 41):
        assert client.post(f"/profiles/{wrong}/forget", json={"confirm": True}).status_code in (
            400,
            404,
        )
    gone = client.post(f"/profiles/{profile}/forget", json={"confirm": True}).json()
    assert not folder.exists()
    assert gone["active"] == "demo"  # the twin shown was deleted: back to the demo


def test_in_a_data_dir_folder_only_twins_the_page_made_are_deleted(client, tmp_path, monkeypatch):
    monkeypatch.setenv("DITTO_OWN_IS_FOLDER", "yes")

    assert client.get("/workspace").json()["active"] == "subject_01"  # DATA_DIR set: starts there
    # The first twin is the person's own folder: never deleted from the page.
    assert client.post("/own/forget", json={"confirm": True}).status_code == 403
    assert client.post("/profiles/subject_01/forget", json={"confirm": True}).status_code == 403

    # A twin made with "Νέο twin" is a folder the page made: it can be deleted.
    made = client.post("/profiles", json={"label": "Δοκιμή"}).json()["active"]
    assert (tmp_path / "own" / made).is_dir()
    assert client.post(f"/profiles/{made}/forget", json={"confirm": True}).status_code == 200
    assert not (tmp_path / "own" / made).exists()


def test_estimate_counts_what_the_analysis_would_send(tmp_path):
    with pytest.raises(FileNotFoundError):
        analyzer.estimate(tmp_path)


def test_uploads_are_listed_and_deleted_one_by_one(tmp_path):
    raw = tmp_path / "raw"
    (raw / "whatsapp" / "chats").mkdir(parents=True)
    (raw / "whatsapp" / "chats" / "a.txt").write_text("x", encoding="utf-8")
    (raw / "whatsapp" / "chats" / "b.txt").write_text("yy", encoding="utf-8")
    (raw / "documents").mkdir()
    (raw / "documents" / "cv.docx").write_bytes(b"made-up")

    rows = {(row["kind"], row["name"]): row for row in uploads.listing(raw)}
    assert rows[("whatsapp", "chats")]["files"] == 2 and rows[("whatsapp", "chats")]["bytes"] == 3
    assert rows[("documents", "cv.docx")]["files"] == 1

    # Nothing outside the folder of its kind, whatever the name says.
    for kind, name in (("whatsapp", "../documents"), ("whatsapp", ".."), ("nope", "chats")):
        with pytest.raises(uploads.UploadError):
            uploads.remove(raw, kind, name)
    uploads.remove(raw, "whatsapp", "chats")
    assert not (raw / "whatsapp" / "chats").exists() and (raw / "documents" / "cv.docx").exists()
    with pytest.raises(uploads.UploadError):
        uploads.remove(raw, "documents", "missing.docx")


def test_deleting_an_upload_builds_the_twin_again_and_notes_can_be_pasted(client, tmp_path):
    made = client.post("/profiles", json={"label": "Δοκιμή"}).json()["active"]
    sent = client.post("/upload", files={"files": ("chat.txt", io.BytesIO(WHATSAPP_CHAT.encode()))})
    assert sent.status_code == 200

    saved = client.post("/notes", json={"title": "Για μένα", "text": "Πάντα στην ώρα μου."}).json()
    assert saved["result"]["name"] == "Για μένα.txt" and saved["raw"]["notes"] == 1
    again = client.post("/notes", json={"title": "Για μένα", "text": "Και πάλι."}).json()
    assert again["result"]["name"] == "Για μένα-2.txt"  # never over an earlier note
    assert client.post("/notes", json={"text": "   "}).status_code == 400

    listed = client.get("/files").json()
    assert {"id": made, "name": "Δοκιμή"} in listed["twins"]
    names = {(row["kind"], row["name"]) for row in listed["files"] if row["twin"] == made}
    assert ("whatsapp", "chat.txt") in names and ("notes", "Για μένα.txt") in names

    request = {"twin": made, "kind": "whatsapp", "name": "chat.txt"}
    assert client.post("/files/delete", json=request).status_code == 400  # needs confirming
    gone = client.post("/files/delete", json=request | {"confirm": True}).json()
    assert gone == {"deleted": True, "rebuilding": False}  # no consent list yet: nothing to build
    assert not (tmp_path / "own" / made / "raw" / "whatsapp" / "chat.txt").exists()
    wrong = client.post("/files/delete", json=request | {"confirm": True, "twin": "demo"})
    assert wrong.status_code == 400

    # The synthetic persona takes no notes: its data comes from the repo.
    client.post("/workspace", json={"active": "demo"})
    assert client.post("/notes", json={"text": "x"}).status_code == 403


def test_a_portrait_is_chosen_from_the_page_and_shown_everywhere(client, tmp_path):
    face = tmp_path / "work" / "face"
    for number, picture in enumerate([b"first", b"second"]):
        choice = face / "choices" / str(number)
        choice.mkdir(parents=True)
        (choice / "portrait.jpg").write_bytes(picture)
        mesh = {"size": 512, "landmarks": [[number, 0, 0]]}
        (choice / "face_mesh.json").write_text(json.dumps(mesh))
        (choice / "key.txt").write_text(f"{number:016x}\n")
    (face / "portrait.jpg").write_bytes(b"first")
    (face / "face_mesh.json").write_text(json.dumps({"size": 512, "landmarks": [[0, 0, 0]]}))

    found = client.get("/face/choices").json()
    assert [(c["number"], c["chosen"]) for c in found["choices"]] == [(0, True), (1, False)]
    assert client.get("/face/choices/1.jpg").content == b"second"
    assert client.get("/face/choices/5.jpg").status_code == 404

    after = client.post("/face/choose", json={"number": 1}).json()
    assert [(c["number"], c["chosen"]) for c in after["choices"]] == [(0, False), (1, True)]
    # The same picture for the profile photo and the 3D face: one portrait, and its points.
    assert (face / "portrait.jpg").read_bytes() == b"second"
    assert json.loads((face / "face_mesh.json").read_text())["landmarks"] == [[1, 0, 0]]
    assert json.loads((face / "chosen.json").read_text()) == {"key": "0000000000000001"}
    assert client.post("/face/choose", json={"number": 7}).status_code == 404


def test_an_example_twin_is_shown_but_never_built_or_changed(client, tmp_path, monkeypatch):
    from ditto_schema import workspace

    monkeypatch.setenv(
        "DITTO_EXAMPLES_ROOT", str(Path(__file__).resolve().parent.parent / "demo" / "examples")
    )
    workspace.set_active("maria")

    assert client.get("/info").json()["mode"] == "example"
    for url in ("/run", "/analyze", "/psychometrics", "/face/run"):
        assert client.post(url).status_code == 409, url
    assert client.post("/face/choose", json={"number": 0}).status_code == 409
