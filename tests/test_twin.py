"""Day 17: the twin's memory and its basic engine, with a fake LLM and a fake embedder."""

import json
import os
import re
import shutil
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from psy_fake import profile_for

import ditto_llm
from ditto_analyze import analyzer
from ditto_dataset.__main__ import main as dataset_main
from ditto_ingest.__main__ import main as ingest_main
from ditto_schema import load_split
from ditto_schema.io import read_conversations, read_messages
from ditto_schema.persona import (
    DecisionPattern,
    KnowledgeItem,
    PersonaSections,
    Preference,
    StyleProfile,
)
from ditto_schema.psychometrics import PsychometricSections
from ditto_twin import engine
from ditto_twin.greeklish import is_latin_script, phonetic_key, to_greek
from ditto_twin.memory import CACHE_FILE, WINDOW_LINES, MemoryIndex, build_memories

REPO = Path(__file__).resolve().parent.parent
PERSONA = REPO / "demo" / "persona"


class FakeLLM:
    """Writes a small Persona Model, and answers a chat turn citing what it was shown."""

    name = "fake:test"

    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def structured(self, system, prompt, schema, effort="high"):
        if schema is PsychometricSections:
            return profile_for(prompt)
        self.calls.append((system, prompt))
        if schema is PersonaSections:
            refs = re.findall(r"\[(m\d+)\]", prompt)[:2]
            return PersonaSections(
                knowledge=[
                    KnowledgeItem(topic="δουλειά", statement="Γράφει backend.", evidence=refs)
                ],
                style=[
                    StyleProfile(
                        audience="myrto", summary="Greeklish.", markers=["πεζά"], evidence=refs
                    )
                ],
                preferences=[Preference(statement="Το βαρετό κερδίζει.", evidence=refs)],
                decision_patterns=[
                    DecisionPattern(pattern="Φτηνό πείραμα.", when="Αγορές.", evidence=refs)
                ],
            )
        memories = re.findall(r"^\[(r\d+)\]", prompt, flags=re.MULTILINE)
        if schema is engine.PlainAnswer:
            return engine.PlainAnswer(messages=["Φυσικά! Ας το σκεφτούμε μαζί 😊"])
        if schema is engine.WrittenPiece:
            return engine.WrittenPiece(
                subject="  Το ενοίκιο ",
                body="  Καλησπέρα,\nθα αργήσω λίγο.\n",
                persona_used=["s1", "k1"],
                memories_used=memories[:1],
            )
        return engine.TwinAnswer(
            messages=["ela", "  ", "nai re"],
            persona_used=["d1", "[s1]", "d1", "zz9"],
            memories_used=memories[:1] + ["r99999"],
        )

    def text(self, system, prompt):
        return "ok"


class FakeEmbedder:
    """Deterministic vectors, and a count of how many texts it was asked to embed."""

    name = "fake-embedder"

    def __init__(self):
        self.embedded = 0

    def embed(self, texts):
        self.embedded += len(texts)
        rows = []
        for text in texts:
            seed = sum(ord(char) for char in text) % (2**32)
            vector = np.random.default_rng(seed).normal(size=8).astype(np.float32)
            rows.append(vector / np.linalg.norm(vector))
        return np.array(rows)


@pytest.fixture
def root(tmp_path, monkeypatch):
    """The demo persona: ingested, split, and analyzed by the fake LLM."""
    shutil.copytree(PERSONA / "raw", tmp_path / "raw")
    shutil.copytree(PERSONA / "consent", tmp_path / "consent")
    for folder in ("normalized", "split", "analysis", "datasets", "memory"):
        (tmp_path / folder).mkdir()
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("DITTO_EMBEDDINGS", "off")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert ingest_main(["run"]) == 0
    assert dataset_main(["split"]) == 0
    analyzer.run(tmp_path, FakeLLM())
    return tmp_path


def memories_of(root: Path):
    return build_memories(
        read_conversations(root / "normalized"),
        list(read_messages(root / "normalized")),
        load_split(root / "split"),
    )


# --- Greeklish ----------------------------------------------------------------


def test_greek_and_greeklish_share_a_phonetic_key():
    assert phonetic_key("τηλέφωνα") == phonetic_key("thlefwna") == phonetic_key("tilefona")
    assert phonetic_key("θέλω") == phonetic_key("thelw") == phonetic_key("8elw")
    assert phonetic_key("Μεταχειρισμένο!") == phonetic_key("metaxeirismeno")
    assert phonetic_key("γάμο") != phonetic_key("δουλειά")


def test_greeklish_is_turned_into_greek_letters():
    assert is_latin_script("pame gia kafe?")
    assert not is_latin_script("πάμε για καφέ;")
    assert not is_latin_script("12:30 !!")
    assert to_greek("thelw kafe") == "θελω καφε"
    assert to_greek("pame volo") == "παμε βολο"


# --- Memory -------------------------------------------------------------------


def test_memories_are_short_stretches_of_the_train_part(root):
    split = load_split(root / "split")
    messages = {m.id: m for m in read_messages(root / "normalized")}
    memories = memories_of(root)

    assert len(memories) > 100
    assert len({memory.id for memory in memories}) == len(memories)
    for memory in memories:
        assert 1 <= len(memory.lines) <= WINDOW_LINES
        for line in memory.lines:
            message = messages[line.message_id]
            assert split.in_train(message.conversation_id, message.sequence)
            assert message.type != "system"
            assert line.is_subject == message.is_subject  # a memory knows who said each line
    sources = {memory.source for memory in memories}
    assert sources == {"whatsapp", "email", "document", "note"}


def test_word_search_matches_greek_questions_to_greeklish_memories(root):
    index = MemoryIndex(memories_of(root))

    def first_lines(query):
        return " | ".join(line.text for memory in index.search(query, 3) for line in memory.lines)

    assert "thlefwna" in first_lines("τι γνώμη έχεις για τα τηλέφωνα;")
    assert "gamo" in first_lines("θα παίξετε σε γάμο;")
    assert "volo" in first_lines("πότε γυρνάς από τον Βόλο;")
    assert index.search("   ") == []


def test_embeddings_are_computed_once_and_cached(root):
    memories = memories_of(root)
    first = FakeEmbedder()
    index = MemoryIndex(memories, first, cache_dir=root / "memory")

    assert first.embedded == len(memories)
    assert (root / "memory" / CACHE_FILE).is_file()
    assert len(index.search("thelw na allaksw douleia")) > 0
    assert first.embedded == len(memories) + 2  # a Latin question is read two ways

    second = FakeEmbedder()
    MemoryIndex(memories, second, cache_dir=root / "memory")
    assert second.embedded == 0  # same texts, same model: read from the cache

    third = FakeEmbedder()
    MemoryIndex(memories[:-1], third, cache_dir=root / "memory")
    assert third.embedded == len(memories) - 1  # the data changed: rebuilt


# --- Engine -------------------------------------------------------------------


def test_twin_answers_in_bursts_and_explains_itself(root):
    state = engine.load_state(root, None)
    llm = FakeLLM()
    request = engine.ChatRequest(
        interlocutor="myrto",
        mode="decision",
        history=[engine.Turn(role="them", text="ela"), engine.Turn(role="twin", text="pes")],
        message="να πάρω καινούργιο ποδήλατο ή μεταχειρισμένο;",
    )

    result = engine.answer(state, llm, request)

    assert result["messages"] == ["ela", "nai re"]  # empty messages are dropped
    assert result["engine"] == "fake:test"
    # Only real Persona Model items are shown, once each, in the order they were named.
    assert [item["id"] for item in result["why"]["persona"]] == ["d1", "s1"]
    assert result["why"]["persona"][0]["section"] == "decision_patterns"
    memories = result["why"]["memories"]
    assert memories and [m["used"] for m in memories].count(True) == 1
    assert any("podhlato" in line["text"] for m in memories for line in m["lines"])

    system, prompt = llm.calls[-1]
    assert "digital twin of Άρης Δελής" in system
    assert "[d1] Φτηνό πείραμα. When: Αγορές." in system
    assert "Μυρτώ Σαρρή (id: myrto)" in prompt and "Mode: decision." in prompt
    assert "Μυρτώ Σαρρή: ela\nyou: pes\n" in prompt


def test_prompt_never_holds_anything_held_out(root):
    split = load_split(root / "split")
    kinds = {c.conversation_id: c.kind for c in read_conversations(root / "normalized")}
    held = [
        m.content
        for m in read_messages(root / "normalized")
        if kinds[m.conversation_id] != "monologue"
        and not split.in_train(m.conversation_id, m.sequence)
        and len(m.content) > 25
    ]
    state = engine.load_state(root, None)
    llm = FakeLLM()
    for content in held:
        engine.answer(state, llm, engine.ChatRequest(message=content))

    assert held
    everything = "\n".join(system + prompt for system, prompt in llm.calls)
    # The question itself is in the prompt once; no memory may repeat it.
    assert all(everything.count(content) == 1 for content in held)


def test_memory_search_can_keep_to_some_sources(root):
    index = MemoryIndex(memories_of(root))

    found = index.search("ενοίκιο σπίτι δουλειά", limit=20, sources={"email"})

    assert found and all(memory.source == "email" for memory in found)
    assert index.search("ενοίκιο", sources=set()) == []


# --- Writing ------------------------------------------------------------------


def test_twin_writes_an_email_from_samples_of_its_own_emails(root):
    state = engine.load_state(root, None)
    llm = FakeLLM()
    request = engine.WriteRequest(recipient="stelios", kind="email", task="θα λείπω την Παρασκευή")

    result = engine.write(state, llm, request)

    assert result["kind"] == "email"
    assert result["subject"] == "Το ενοίκιο" and result["body"] == "Καλησπέρα,\nθα αργήσω λίγο."
    assert [item["id"] for item in result["why"]["persona"]] == ["s1", "k1"]
    system, prompt = llm.calls[-1]
    assert "# How to write" in system and "# How to answer" not in system
    assert prompt.startswith("Write an email.\nTo: Στέλιος Ράπτης (id: stelios).\n")
    assert "What it should say: θα λείπω την Παρασκευή" in prompt
    # The samples are the person's own emails, and they show only what the person wrote.
    samples = engine.samples(state, request)
    assert len(samples) == engine.SAMPLES
    assert all(m.source == "email" and any(line.is_subject for line in m.lines) for m in samples)
    for memory in samples:
        assert f"[{memory.id}] your email" in prompt
    shown = {m["id"] for m in result["why"]["memories"]}
    assert {m.id for m in samples} <= shown


def test_samples_follow_the_kind_and_prefer_the_recipient(root):
    state = engine.load_state(root, None)

    message = engine.samples(
        state, engine.WriteRequest(recipient="myrto", kind="message", task="x")
    )
    note = engine.samples(state, engine.WriteRequest(kind="note", task="ποδήλατο"))

    assert all(memory.source == "whatsapp" for memory in message)
    with_myrto = [any(line.author == "myrto" for line in m.lines) for m in message]
    assert with_myrto[0]
    assert all(memory.source in {"note", "document"} for memory in note)


def test_a_note_is_to_yourself_and_has_no_subject(root):
    state = engine.load_state(root, None)
    llm = FakeLLM()

    result = engine.write(state, llm, engine.WriteRequest(kind="note", task="τι έμαθα"))

    assert result["subject"] == ""
    assert "Write a note or a short text.\nTo: yourself." in llm.calls[-1][1]


def test_writing_never_shows_anything_held_out(root):
    split = load_split(root / "split")
    held = [
        m.content
        for m in read_messages(root / "normalized")
        if not split.in_train(m.conversation_id, m.sequence) and len(m.content) > 25
    ]
    state = engine.load_state(root, None)
    llm = FakeLLM()
    for kind in ("email", "message", "note"):
        for recipient in (None, "myrto", "stelios"):
            engine.write(
                state, llm, engine.WriteRequest(recipient=recipient, kind=kind, task="γεια")
            )

    everything = "\n".join(system + prompt for system, prompt in llm.calls)
    assert held and not any(content in everything for content in held)


def test_stranger_is_not_given_a_name(root):
    state = engine.load_state(root, None)
    llm = FakeLLM()
    engine.answer(state, llm, engine.ChatRequest(interlocutor="nobody", message="γεια"))

    assert "someone you do not know" in llm.calls[-1][1]


# --- API ----------------------------------------------------------------------


def test_twin_api_without_and_with_a_key(root, monkeypatch):
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    info = client.get("/twin").json()
    assert info["available"] and not info["can_answer"]
    assert info["subject"] == {"id": "aris", "name": "Άρης Δελής"}
    people = {person["id"]: person for person in info["interlocutors"]}
    assert people["myrto"]["name"] == "Μυρτώ Σαρρή"
    assert people["myrto"]["sources"] == ["email", "whatsapp"]
    assert people["ioanna"]["sources"] == ["email"]  # only in emails: not offered in the chat
    assert "dimitris" not in people  # no consent
    assert info["search"] == "words" and info["memories"] > 100
    assert info["snapshot"].startswith("2026-")

    refused = client.post("/chat", json={"message": "ela"}).json()
    assert refused == {"available": False, "reason": "no_llm_key"}

    monkeypatch.setattr(ditto_llm, "from_env", lambda: FakeLLM())
    assert client.get("/twin").json()["can_answer"]
    body = client.post("/chat", json={"interlocutor": "myrto", "message": "pame vrahos?"}).json()
    assert body["available"] and body["messages"] == ["ela", "nai re"]
    assert client.post("/chat", json={"message": "  "}).json()["reason"] == "empty_message"


def test_write_api(root, monkeypatch):
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    task = {"recipient": "stelios", "kind": "email", "task": "θα λείπω"}
    assert client.post("/write", json=task).json() == {"available": False, "reason": "no_llm_key"}

    monkeypatch.setattr(ditto_llm, "from_env", lambda: FakeLLM())
    body = client.post("/write", json=task).json()
    assert body["available"] and body["subject"] == "Το ενοίκιο" and body["why"]["memories"]
    empty = client.post("/write", json={**task, "task": "  "}).json()
    assert empty["reason"] == "empty_message"
    assert client.post("/write", json={**task, "kind": "poem"}).status_code == 422


def test_twin_api_follows_the_workspace_chosen_on_the_page(root, tmp_path, monkeypatch):
    from ditto_schema import workspace
    from ditto_twin import app as twin_app

    # As in the container: no fixed root; the synthetic persona and your own data side by side.
    monkeypatch.delenv("DITTO_DATA_ROOT")
    monkeypatch.setenv("DITTO_DEMO_ROOT", str(root))
    monkeypatch.setenv("DITTO_OWN_ROOT", str(tmp_path / "own"))
    monkeypatch.setenv("DITTO_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("DITTO_MEMORY", str(tmp_path / "memory"))
    monkeypatch.delenv("DITTO_OWN_IS_FOLDER", raising=False)
    client = TestClient(twin_app.app)

    demo = client.get("/footprint").json()
    assert demo["available"] and demo["data_source"] == "demo"
    assert client.get("/twin").json()["available"]

    workspace.set_active("own")  # what the builder does when you press "my own twin"
    own = client.get("/footprint").json()
    assert own == {"available": False, "data_source": "own", "profile": "subject_01"}
    assert client.get("/twin").json() == {"available": False}
    assert client.get("/eval").json() == {"available": False}  # no synthetic report here

    workspace.set_active("demo")
    assert client.get("/twin").json()["available"]
    assert (tmp_path / "memory" / "demo").is_dir()  # the index is kept apart from the data


def test_switching_back_and_forth_loads_each_side_only_once(tmp_path, monkeypatch):
    from ditto_twin import engine

    loads: list[str] = []

    def load_state(root, _embedder, _memory):
        loads.append(root.name)

    monkeypatch.setattr(engine, "load_state", load_state)
    cache = engine.StateCache(lambda: None)
    demo, own = tmp_path / "demo", tmp_path / "own"
    for side in (demo, own):
        (side / "normalized").mkdir(parents=True)

    for side in (demo, own, demo, own, demo):
        cache.get(side)
    assert loads == ["demo", "own"]  # the page switched five times; each side was read once

    (own / "normalized" / engine.MESSAGES_FILE).write_text("", encoding="utf-8")
    cache.get(own)
    assert loads == ["demo", "own", "own"]  # new data underneath: read again


def test_the_first_screen_lists_every_twin_as_a_profile(root, tmp_path, monkeypatch):
    from ditto_schema import workspace
    from ditto_twin import app as twin_app

    monkeypatch.delenv("DITTO_DATA_ROOT")
    monkeypatch.setenv("DITTO_DEMO_ROOT", str(root))
    monkeypatch.setenv("DITTO_OWN_ROOT", str(tmp_path / "own"))
    monkeypatch.setenv("DITTO_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("DITTO_MEMORY", str(tmp_path / "memory"))
    monkeypatch.delenv("DITTO_OWN_IS_FOLDER", raising=False)
    other = tmp_path / "own" / "twin-abc123"
    (other / "raw" / "whatsapp").mkdir(parents=True)
    (other / "raw" / "whatsapp" / "chat.txt").write_text("x", encoding="utf-8")
    (other / "profile.json").write_text('{"label": "Η Μυρτώ"}', encoding="utf-8")
    client = TestClient(twin_app.app)

    listed = client.get("/profiles").json()
    assert listed["active"] == "demo"
    cards = {card["id"]: card for card in listed["profiles"]}
    assert list(cards) == ["demo", "subject_01", "twin-abc123"]

    demo = cards["demo"]
    assert demo["name"] == "Άρης Δελής" and demo["kind"] == "demo"
    assert demo["messages"] > 0 and demo["findings"] == 4
    assert demo["style"]["greeklish"] > 0.5  # mostly greeklish, as his chats are
    assert all(demo["progress"].values())

    mine = cards["twin-abc123"]
    assert mine["label"] == "Η Μυρτώ" and mine["kind"] == "own" and mine["name"] is None
    assert mine["progress"] == {"data": True, "consent": False, "built": False, "persona": False}
    assert cards["subject_01"]["progress"]["data"] is False  # your first twin, still empty

    workspace.set_active("twin-abc123")  # what the builder does when you open a card
    assert client.get("/footprint").json()["profile"] == "twin-abc123"
    assert client.get("/face/portrait.jpg?profile=nobody").status_code == 404
    assert client.get("/face/portrait.jpg?profile=../../etc").status_code == 404


def test_style_fingerprint_measures_how_he_writes_to_each_person(root):
    from ditto_twin import app as twin_app

    found = TestClient(twin_app.app).get("/style").json()

    assert found["available"]
    people = {row["id"]: row for row in found["people"]}
    assert people["myrto"]["greeklish"] == 1.0  # greeklish with friends
    assert people["eleni"]["greeklish"] == 0.0  # Greek with his mother
    assert people["emails"]["capitals"] > 0.9 and people["emails"]["words"] > 20
    assert found["overall"]["emoji"] == 0.0
    # Everyone together is in chats: his long emails do not make him look wordy in a chat.
    assert found["overall"]["words"] < 6
    assert all("text" not in row for row in found["people"])  # numbers only


def test_compare_puts_the_twin_beside_the_baseline(root, monkeypatch):
    from ditto_twin import app as twin_app

    fake = FakeLLM()
    monkeypatch.setattr(ditto_llm, "from_env", lambda: fake)
    client = TestClient(twin_app.app)

    body = client.post(
        "/compare",
        json={"message": "να δεχτώ δουλειά στην Αθήνα;", "left": "demo", "right": "baseline"},
    ).json()

    assert body["available"]
    twin, base = body["answers"]
    assert twin["who"] == "demo" and twin["messages"] == ["ela", "nai re"]
    assert base["who"] == "baseline" and base["messages"] == ["Φυσικά! Ας το σκεφτούμε μαζί 😊"]
    # The baseline is told only the name, and that this is a choice to make.
    system, prompt = fake.calls[-1]
    assert system.startswith("You are Άρης Δελής, chatting") and "Decide" in system
    assert "Persona" not in system and prompt.endswith("Answer now.")

    nobody = client.post("/compare", json={"message": "ela", "left": "demo", "right": "baseline"})
    assert nobody.json()["available"]
    monkeypatch.setattr(ditto_llm, "from_env", lambda: None)
    assert (
        client.post("/compare", json={"message": "ela", "left": "demo", "right": "x"}).json()[
            "reason"
        ]
        == "no_llm_key"
    )


def test_compare_knows_who_is_writing_and_never_a_twin_against_itself(root, monkeypatch):
    from ditto_twin import app as twin_app

    fake = FakeLLM()
    monkeypatch.setattr(ditto_llm, "from_env", lambda: fake)
    client = TestClient(twin_app.app)

    sent = {"message": "pame vrahos?", "mode": "chat", "left": "demo", "right": "baseline"}
    assert client.post("/compare", json=sent | {"interlocutor": "myrto"}).json()["available"]
    twin_prompt = fake.calls[-2][1]
    assert "You are talking with: Μυρτώ Σαρρή (id: myrto)" in twin_prompt

    # Someone the twin does not know is a stranger, not a name passed through.
    client.post("/compare", json=sent | {"interlocutor": "nobody-here"})
    assert "someone you do not know" in fake.calls[-2][1]

    same = client.post("/compare", json=sent | {"right": "demo"}).json()
    assert same == {"available": False, "reason": "same_twin"}

    # Either side's people, for the page to offer who is writing.
    people = client.get("/twin?profile=demo").json()["interlocutors"]
    assert any(person["id"] == "myrto" for person in people)


def test_face_comes_with_the_mask_that_leaves_out_the_background(root):
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    face = root / "face"
    face.mkdir(exist_ok=True)
    (face / "face_mesh.json").write_text('{"size": 512, "landmarks": []}', encoding="utf-8")
    (face / "portrait.jpg").write_bytes(b"jpeg")
    assert "mask" not in client.get("/face").json()  # an older face step: no mask, still a face

    (face / "portrait_mask.png").write_bytes(b"png")
    found = client.get("/face").json()
    assert found["available"] and found["mask"].startswith("/api/face/portrait_mask.png?v=")
    served = client.get("/face/portrait_mask.png")
    assert served.status_code == 200 and served.headers["cache-control"] == "no-store"


def test_twin_api_before_there_is_a_persona(root):
    from ditto_twin import app as twin_app

    (root / "analysis" / "mind_snapshot.json").unlink()
    client = TestClient(twin_app.app)

    assert client.get("/twin").json() == {"available": False}
    assert client.post("/chat", json={"message": "ela"}).json()["reason"] == "no_persona"
    assert client.post("/write", json={"task": "x"}).json()["reason"] == "no_persona"


def test_prompt_holds_the_measured_style_for_each_person(root):
    state = engine.load_state(root, None)

    system = state.system_prompt()

    assert "## Measured in your own messages" in system
    friend = next(line for line in system.splitlines() if "(id: myrto)" in line)
    assert "Greek in Latin letters always (100%)" in friend and "emoji never" in friend
    mother = next(line for line in system.splitlines() if "(id: eleni)" in line)
    assert "Greek in Latin letters never (0%)" in mother
    assert "In chats, everyone together" in system
    assert engine.measured_block(None) == ""  # before the data is split, no numbers


def test_the_twin_is_shown_his_own_replies_to_similar_messages(root):
    state = engine.load_state(root, None)
    split = load_split(root / "split")
    train = {
        m.id
        for m in read_messages(root / "normalized")
        if split.in_train(m.conversation_id, m.sequence)
    }

    replies = state.replies.memories
    assert replies
    # Only the train part, and each one is someone's turn, then his reply to it.
    assert all(line.message_id in train for m in replies for line in m.lines)
    assert all(not m.lines[0].is_subject and m.lines[-1].is_subject for m in replies)

    llm = FakeLLM()
    request = engine.ChatRequest(interlocutor="eleni", message="Πότε θα έρθεις για φαγητό;")
    engine.answer(state, llm, request)

    _system, prompt = llm.calls[-1]
    block = prompt.split("How you really answered messages like this before")[1]
    block = block.split("The conversation so far")[0]
    shown = re.findall(r"^\[e\d+\] a chat with ([^,]+),", block, flags=re.MULTILINE)
    assert shown and shown[0] == "Ελένη Δελή"  # replies to his mother come first
    assert "\n  you: " in block


def test_the_past_replies_can_be_switched_off(root, monkeypatch):
    state = engine.load_state(root, None)
    request = engine.ChatRequest(interlocutor="eleni", message="Πότε θα έρθεις για φαγητό;")
    assert engine.reply_examples(state, request)

    monkeypatch.setenv("TWIN_EXAMPLES", "off")
    assert engine.reply_examples(state, request) == []


def test_each_twin_has_its_own_picture_address(root, monkeypatch):
    from ditto_twin import app as twin_app

    face = root / "face"
    face.mkdir(exist_ok=True)
    (face / "portrait.jpg").write_bytes(b"made-up jpeg")
    (face / "portrait_mask.png").write_bytes(b"made-up png")
    (face / "face_mesh.json").write_text('{"size": 1, "landmarks": []}', encoding="utf-8")
    monkeypatch.setattr(twin_app, "_profile", lambda: "twin-abc123")

    found = TestClient(twin_app.app).get("/face").json()

    # Otherwise the browser keeps the last twin's picture after a switch.
    version = (face / "portrait.jpg").stat().st_mtime_ns
    assert found["portrait"] == f"/api/face/portrait.jpg?profile=twin-abc123&v={version}"
    assert found["mask"] == f"/api/face/portrait_mask.png?profile=twin-abc123&v={version}"

    # Another photo chosen: another address, so the page shows it at once.
    time.sleep(0.01)
    (face / "portrait.jpg").write_bytes(b"another made-up jpeg")
    assert TestClient(twin_app.app).get("/face").json()["portrait"] != found["portrait"]


def test_corrections_come_first_and_can_be_deleted(root, monkeypatch):
    from ditto_twin import app as twin_app

    fake = FakeLLM()
    monkeypatch.setattr(ditto_llm, "from_env", lambda: fake)
    client = TestClient(twin_app.app)
    sent = {
        "interlocutor": "myrto",
        "mode": "chat",
        "message": "pame gia bira apopse?",
        "answer": ["ok"],
        "corrected": "den mporw simera\nisws avrio",
    }

    saved = client.post("/corrections", json=sent).json()
    assert saved["available"] and saved["count"] == 1
    assert (root / "memory" / "corrections.jsonl").is_file()

    client.post("/chat", json={"interlocutor": "myrto", "message": "pame gia bira?"})
    prompt = fake.calls[-1][1]
    block = prompt.split("your own corrections; they come first):")[1]
    assert "you: den mporw simera" in block and "you: isws avrio" in block
    # Before the past replies: the person's own word comes first.
    assert prompt.index("your own corrections") < prompt.index("How you really answered")

    items = client.get("/corrections").json()["items"]
    assert items[0]["name"] == "Μυρτώ Σαρρή"
    assert items[0]["corrected"] == ["den mporw simera", "isws avrio"]
    empty = client.post("/corrections", json=sent | {"corrected": "  "}).json()
    assert empty == {"available": False, "reason": "empty_message"}

    assert client.delete(f"/corrections/{items[0]['id']}").json() == {"deleted": True}
    assert client.get("/corrections").json()["items"] == []
    client.post("/chat", json={"interlocutor": "myrto", "message": "pame gia bira?"})
    assert "your own corrections" not in fake.calls[-1][1]


def test_corrections_of_the_same_person_come_first(tmp_path):
    from ditto_twin.corrections import CorrectionStore

    store = CorrectionStore(tmp_path / "corrections.jsonl")
    store.add("myrto", "chat", "pame vrahos?", [], ["nai"])
    store.add("eleni", "chat", "pame vrahos?", [], ["oxi"])

    assert store.select("pame vrahos", "eleni")[0].lines[-1].text == "oxi"
    # Nothing close: the latest one of the same person, still.
    assert store.select("kati entelws allo", "myrto")[0].lines[-1].text == "nai"
    assert store.select("kati entelws allo", None) == []  # no stranger was ever corrected


def test_deleting_a_twin_drops_its_memory_corrections_and_tests(tmp_path, monkeypatch):
    from ditto_schema import workspace
    from ditto_twin import app as twin_app

    monkeypatch.delenv("DITTO_DATA_ROOT", raising=False)
    monkeypatch.setenv("DITTO_OWN_ROOT", str(tmp_path / "own"))
    monkeypatch.setenv("DITTO_MEMORY", str(tmp_path / "memory"))
    monkeypatch.setenv("DITTO_REPORTS", str(tmp_path / "reports"))
    for folder in ("memory/twin-abc123", "reports/twin-abc123", "own/twin-abc123"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "memory/twin-abc123/corrections.jsonl").write_text("{}\n", encoding="utf-8")
    client = TestClient(twin_app.app)

    # While the twin's data is still there (the builder has not deleted it), nothing goes.
    assert client.post("/profiles/twin-abc123/forget").json() == {"forgotten": False}
    assert (tmp_path / "memory/twin-abc123").is_dir()

    (tmp_path / "own/twin-abc123").rmdir()
    assert client.post("/profiles/twin-abc123/forget").json() == {"forgotten": True}
    assert not (tmp_path / "memory/twin-abc123").exists()
    assert not (tmp_path / "reports/twin-abc123").exists()
    assert client.post("/profiles/..%2Fetc/forget").status_code in (200, 404)
    assert workspace.is_profile_id("twin-abc123")


def test_a_card_says_personality_and_fidelity_in_words(root, tmp_path):
    from ditto_twin import app as twin_app

    (root / "eval").mkdir(exist_ok=True)
    report = {"judge": {"pairs": {"twin vs baseline": {"twin": 9, "baseline": 4, "tie": 3}}}}
    (root / "eval" / "replay_report.json").write_text(json.dumps(report), encoding="utf-8")
    profile = {
        "subject": "aris",
        "generated_by": "fake:test",
        "traits": [
            {"trait": t, "level": lv, "certainty": c, "statement": "x", "evidence": ["m1"]}
            for t, lv, c in (
                ("openness", "medium", "high"),
                ("conscientiousness", "high", "high"),
                ("extraversion", "low", "medium"),
                ("agreeableness", "high", "low"),
                ("neuroticism", "unknown", "low"),
            )
        ],
        "situations": [],
    }
    (root / "analysis" / "psychometrics.json").write_text(json.dumps(profile), encoding="utf-8")

    card = twin_app._card("demo", root, "demo")

    # The two traits that stand out most, surest first; a medium one is not "standing out".
    assert card["traits"] == [
        {"trait": "conscientiousness", "level": "high"},
        {"trait": "extraversion", "level": "low"},
    ]
    assert card["fidelity"] == {"engine": "twin", "wins": 9, "losses": 4, "ties": 3}
    assert card["deletable"] is False  # the synthetic persona is never deleted


def test_what_stands_out_across_twins_rests_on_real_numbers():
    from ditto_schema.psychometrics import TRAITS
    from ditto_twin import analytics

    def twin(name, level, words, wins, losses):
        traits = [{"trait": t, "level": level} for t in TRAITS]
        return {
            "id": name,
            "personality": {"traits": traits},
            "style": {"words": words},
            "fidelity": {"wins": wins, "losses": losses},
        }

    high, low = twin("a", "high", 9.0, 9, 4), twin("b", "low", 4.5, 3, 3)
    empty = {"id": "c", "personality": None, "style": None, "fidelity": None}

    found = analytics.highlights([high, low, empty])

    assert found["most_different"] == {"twins": ["a", "b"], "distance": 2.0}
    assert "most_alike" not in found  # one pair with known traits is not two
    assert found["tersest"] == {"twin": "b", "words": 4.5}
    assert found["most_faithful"] == {"twin": "a", "wins": 9, "losses": 4}
    assert analytics.distance(high, empty) is None  # no profile: no distance


def test_analytics_shows_each_built_twin_in_numbers(root):
    from ditto_twin import app as twin_app

    body = TestClient(twin_app.app).get("/analytics").json()

    (twin,) = body["twins"]
    assert twin["name"] == "Άρης Δελής" and twin["messages"] > 0
    traits = {row["trait"]: row["level"] for row in twin["personality"]["traits"]}
    assert traits["conscientiousness"] == "high" and traits["neuroticism"] == "unknown"
    assert twin["persona"]["knowledge"] >= 1 and twin["style"]["words"] > 0
    assert twin["memories"] > 0 and twin["corrections"] == 0
    assert twin["fidelity"] is None  # no replay test yet
    assert body["highlights"]["tersest"]["twin"] == twin["id"]


def test_the_test_summary_says_how_each_engine_and_the_person_write():
    from ditto_twin import analytics

    report = {
        "cases": 2,
        "engines": {"twin": {}, "baseline": {}},
        "judge": {
            "pairs": {"twin vs baseline": {"twin": 1, "baseline": 1, "tie": 0}},
            "engines": {"twin": {"meaning": 2.5, "style": 3.5}, "baseline": {"meaning": 2.0}},
        },
        "rows": [
            {
                "reference": ["nai", "ela"],
                "answers": {"twin": ["nai re"], "baseline": ["Ναι, φυσικά! 😊 Θα έρθω."]},
            },
            {"reference": ["oxi"], "answers": {"twin": ["oxi", "avrio"], "baseline": []}},
        ],
    }
    found = analytics.test_summary(report)

    assert found["real"] == {
        "words": 1.0,
        "burst": 1.5,
        "emoji": 0.0,
        "greeklish": 1.0,
        "capitals": 0.0,
    }
    twin, base = found["engines"]["twin"], found["engines"]["baseline"]
    assert twin["writes"]["burst"] == 1.5 and twin["wins"] == 1 and twin["losses"] == 1
    assert twin["style"] == 3.5 and base["meaning"] == 2.0 and base["wins"] is None
    # An empty answer is not an answer: it counts in no average.
    assert base["writes"]["burst"] == 1.0 and base["writes"]["emoji"] == 1.0
    assert analytics.test_summary(None) is None


def test_moves_unknown_is_not_zero(root):
    from ditto_twin import analytics

    # The fake analysis writes no "Move:" markers: unknown, not "none".
    assert analytics.persona_counts(root)["moves"] is None


def test_the_first_twins_stores_go_only_once_it_is_emptied(tmp_path, monkeypatch):
    from ditto_twin import app as twin_app

    monkeypatch.delenv("DITTO_DATA_ROOT", raising=False)
    monkeypatch.delenv("SUBJECT_ID", raising=False)
    monkeypatch.setenv("DITTO_OWN_ROOT", str(tmp_path / "own"))
    monkeypatch.setenv("DITTO_MEMORY", str(tmp_path / "memory"))
    monkeypatch.setenv("DITTO_REPORTS", str(tmp_path / "reports"))
    (tmp_path / "own/subject_01/raw").mkdir(parents=True)
    (tmp_path / "memory/subject_01").mkdir(parents=True)
    client = TestClient(twin_app.app)

    # Still holding data: nothing goes.
    assert client.post("/profiles/subject_01/forget").json() == {"forgotten": False}
    (tmp_path / "own/subject_01/raw").rmdir()
    assert client.post("/profiles/subject_01/forget").json() == {"forgotten": True}
    assert not (tmp_path / "memory/subject_01").exists()


def test_the_ledger_counts_what_calls_really_used(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from ditto_llm import ledger
    from ditto_llm.openai import OpenAILLM

    monkeypatch.setenv("DITTO_LEDGER", str(tmp_path / "ledger"))
    monkeypatch.setenv("DITTO_SERVICE", "twin")
    llm = OpenAILLM(model="gpt-6-luna", api_key="sk-test-" + "x" * 30)
    response = SimpleNamespace(
        status="completed",
        incomplete_details=None,
        output=[],
        output_parsed=None,
        output_text="ok",
        usage=SimpleNamespace(input_tokens=1_000_000, output_tokens=200_000),
    )
    llm._client = SimpleNamespace(responses=SimpleNamespace(create=lambda **kwargs: response))

    assert llm.text("system", "prompt") == "ok"
    ledger.record("anthropic:some-model", 10, 5)  # no known price: counted, not priced

    found = ledger.summary()
    assert found["calls"] == 2 and found["unpriced_calls"] == 1
    assert found["input_tokens"] == 1_000_010 and found["output_tokens"] == 200_005
    assert found["usd"] == round(0.10 + 0.2 * 0.50, 4)  # gpt-6-luna: 0.10 $ in, 0.50 $ out
    assert found["by_service"]["twin"]["calls"] == 2
    # Counts only: no prompt, no answer.
    written = (tmp_path / "ledger" / "twin.jsonl").read_text(encoding="utf-8")
    assert "prompt" not in written and "system" not in written

    monkeypatch.delenv("DITTO_LEDGER")
    ledger.record("openai:gpt-6-luna", 1, 1)  # without a ledger folder, nothing is written
    assert ledger.summary()["calls"] == 0


def test_a_twin_is_prepared_in_the_background_and_then_ready(root):
    from ditto_twin import app as twin_app

    cache = engine.StateCache(lambda: None)
    assert not cache.ready(root)
    assert cache.prepare(root) is False  # starts loading, waits for nothing
    for _ in range(600):
        if cache.ready(root):
            break
        time.sleep(0.05)
    assert cache.ready(root) and cache.prepare(root) is True

    client = TestClient(twin_app.app)
    for _ in range(600):
        if client.get("/twin/ready").json()["ready"]:
            break
        time.sleep(0.05)
    assert client.get("/twin/ready").json() == {"ready": True}


def test_only_the_latest_past_replies_are_kept(root, monkeypatch):
    from ditto_twin import examples

    every = examples.build_replies(
        read_conversations(root / "normalized"),
        list(read_messages(root / "normalized")),
        load_split(root / "split"),
    )
    monkeypatch.setattr(examples, "MAX_REPLIES", 10)
    kept = examples.build_replies(
        read_conversations(root / "normalized"),
        list(read_messages(root / "normalized")),
        load_split(root / "split"),
    )

    assert len(every) > 10 and len(kept) == 10
    latest = sorted(m.lines[-1].timestamp for m in every)[-10:]
    assert sorted(m.lines[-1].timestamp for m in kept) == latest
    assert [m.id for m in kept] == [f"e{n}" for n in range(1, 11)]


def test_the_style_fingerprint_is_the_same_from_messages_already_read(root):
    from ditto_twin import style

    read_again = style._measure(root)
    given = style._measure(root, list(read_messages(root / "normalized")))
    assert read_again is not None and given == read_again


def test_the_evidence_shown_is_read_once_and_kept(root, monkeypatch):
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    first = client.get("/persona").json()
    assert first["available"]

    reads = []
    real = twin_app.read_messages
    monkeypatch.setattr(twin_app, "read_messages", lambda folder: reads.append(1) or real(folder))
    assert client.get("/persona").json() == first
    assert reads == []  # the same evidence again: nothing read

    # New messages: read again.
    messages = root / "normalized" / "messages.jsonl"
    stat = messages.stat()
    os.utime(messages, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert client.get("/persona").json() == first
    assert reads == [1]


def test_each_reply_is_told_its_script_and_length(root, monkeypatch):
    state = engine.load_state(root, None)
    person = state.interlocutors[0]
    latin = engine.ChatRequest(
        interlocutor=person,
        history=[
            engine.Turn(role="them", text="ti kaneis?"),
            engine.Turn(role="twin", text="kala esy"),
        ],
        message="ola kala",
    )
    told = engine.turn_guidance(state, latin)
    assert "greeklish" in told and "words in all" in told
    greek = latin.model_copy(update={"history": [engine.Turn(role="twin", text="Καλά, εσύ;")]})
    assert "Greek letters" in engine.turn_guidance(state, greek)
    first = engine.turn_guidance(state, latin.model_copy(update={"history": []}))
    assert "greeklish" not in first and "Greek letters" not in first and "words in all" in first
    assert engine.turn_guidance(state, latin.model_copy(update={"mode": "decision"})) == ""
    assert "For this reply" in engine.build_prompt(state, latin, [])

    monkeypatch.setenv("TWIN_GUIDANCE", "off")
    assert engine.turn_guidance(state, latin) == ""


def test_maria_ships_ready_with_the_repo(root, tmp_path, monkeypatch):
    from ditto_schema import workspace
    from ditto_twin import app as twin_app

    monkeypatch.delenv("DITTO_DATA_ROOT")
    monkeypatch.setenv("DITTO_DEMO_ROOT", str(root))
    monkeypatch.setenv("DITTO_EXAMPLES_ROOT", str(REPO / "demo" / "examples"))
    monkeypatch.setenv("DITTO_OWN_ROOT", str(tmp_path / "own"))
    monkeypatch.setenv("DITTO_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("DITTO_MEMORY", str(tmp_path / "memory"))
    monkeypatch.setenv("DITTO_REPORTS", str(tmp_path / "reports"))
    monkeypatch.delenv("DITTO_OWN_IS_FOLDER", raising=False)
    client = TestClient(twin_app.app)

    cards = {card["id"]: card for card in client.get("/profiles").json()["profiles"]}
    maria = cards["maria"]
    assert maria["kind"] == "demo" and not maria["deletable"]  # an invented person, read-only
    assert maria["messages"] > 500 and maria["findings"] and maria["fidelity"]
    assert not workspace.is_profile_id("maria")  # never one of your own twins

    workspace.set_active("maria")
    assert client.get("/twin").json()["available"]
    assert client.get("/persona").json()["available"]
    assert client.get("/psychometrics").json()["available"]
    assert client.get("/eval").json()["available"]  # its own test, not the synthetic persona's
    assert (tmp_path / "memory" / "maria").is_dir()  # its memory is kept outside the repo
