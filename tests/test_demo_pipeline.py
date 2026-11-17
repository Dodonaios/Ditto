"""The synthetic persona in demo/ goes through the whole pipeline, as on a clean clone."""

import filecmp
import importlib.util
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ditto_dataset.__main__ import main as dataset_main
from ditto_ingest.__main__ import main as ingest_main
from ditto_schema import load_split
from ditto_schema.io import read_conversations, read_messages

REPO = Path(__file__).resolve().parent.parent
PERSONA = REPO / "demo" / "persona"


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def root(tmp_path, monkeypatch):
    shutil.copytree(PERSONA / "raw", tmp_path / "raw")
    shutil.copytree(PERSONA / "consent", tmp_path / "consent")
    (tmp_path / "normalized").mkdir()
    (tmp_path / "split").mkdir()
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))
    return tmp_path


def test_committed_demo_files_match_their_sources(tmp_path):
    load_script("build_demo").build(tmp_path)

    for built in (p for p in tmp_path.rglob("*") if p.is_file()):
        committed = PERSONA / "raw" / built.relative_to(tmp_path)
        assert committed.is_file(), f"run scripts/build_demo.py: missing {committed.name}"
        assert filecmp.cmp(built, committed, shallow=False), (
            f"run scripts/build_demo.py: {committed.name} is out of date"
        )


def test_ingest_keeps_only_fully_consented_conversations(root, capsys):
    assert ingest_main(["run"]) == 0

    report = json.loads((root / "normalized" / "ingest_report.json").read_text(encoding="utf-8"))
    assert report["whatsapp"]["kept"] == 4
    assert report["whatsapp"]["rejected_no_consent"] == 2  # the landlord, the school group
    assert report["email"]["rejected_no_consent"] == 4  # recruiter, two newsletters, the CTO
    assert report["document"]["kept"] == 5
    assert report["note"]["kept"] == 15

    conversations = read_conversations(root / "normalized")
    assert {c.source for c in conversations} == {"whatsapp", "email", "document", "note"}
    allowed = {"aris", "myrto", "eleni", "stelios", "fotis", "ioanna"}
    assert all(set(c.participants) <= allowed for c in conversations)

    # Nothing from a rejected conversation reaches the output, in any file.
    written = "".join(
        p.read_text(encoding="utf-8") for p in (root / "normalized").iterdir() if p.is_file()
    )
    for leaked in ("Θανάση", "Λύκειο", "reunion", "nefelilabs", "coffeeweekly", "dimitris"):
        assert leaked not in written

    # The log is counts only.
    out = capsys.readouterr().out
    assert "Μυρτώ" not in out and "example" not in out


def test_ingest_refuses_to_run_without_a_consent_list(root, capsys):
    (root / "consent" / "people.json").unlink()

    assert ingest_main(["run"]) == 1
    assert not (root / "normalized" / "messages.jsonl").exists()


def test_split_covers_every_message_once(root):
    ingest_main(["run"])
    assert dataset_main(["split"]) == 0

    split = load_split(root / "split")
    messages = list(read_messages(root / "normalized"))
    kinds = {c.conversation_id: c.kind for c in read_conversations(root / "normalized")}
    train, held_out = split.counts()
    assert train + held_out == len(messages)
    assert held_out > 0
    held = [m for m in messages if not split.in_train(m.conversation_id, m.sequence)]
    assert len(held) == held_out
    assert all(kinds[m.conversation_id] != "monologue" for m in held)

    before = (root / "split" / "split.json").read_text(encoding="utf-8")
    dataset_main(["split"])
    assert (root / "split" / "split.json").read_text(encoding="utf-8") == before


def test_twin_reports_the_footprint(root):
    from ditto_twin.app import app

    client = TestClient(app)
    assert client.get("/footprint").json() == {
        "available": False,
        "data_source": "demo",
        "profile": None,
    }

    ingest_main(["run"])
    dataset_main(["split"])
    body = client.get("/footprint").json()

    assert body["available"] is True
    assert body["subject"] == "aris"
    assert body["sources"]["whatsapp"]["kept"] == 4
    assert body["split"]["defined"] and body["split"]["held_out"] > 0
