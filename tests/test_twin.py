"""Day 17: the twin's memory and its basic engine, with a fake LLM and a fake embedder."""

import re
import shutil
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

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
    assert {"id": "myrto", "name": "Μυρτώ Σαρρή"} in info["interlocutors"]
    assert "dimitris" not in {person["id"] for person in info["interlocutors"]}  # no consent
    assert info["search"] == "words" and info["memories"] > 100
    assert info["snapshot"].startswith("2026-")

    refused = client.post("/chat", json={"message": "ela"}).json()
    assert refused == {"available": False, "reason": "no_llm_key"}

    monkeypatch.setattr(ditto_llm, "from_env", lambda: FakeLLM())
    assert client.get("/twin").json()["can_answer"]
    body = client.post("/chat", json={"interlocutor": "myrto", "message": "pame vrahos?"}).json()
    assert body["available"] and body["messages"] == ["ela", "nai re"]
    assert client.post("/chat", json={"message": "  "}).json()["reason"] == "empty_message"


def test_twin_api_before_there_is_a_persona(root):
    from ditto_twin import app as twin_app

    (root / "analysis" / "mind_snapshot.json").unlink()
    client = TestClient(twin_app.app)

    assert client.get("/twin").json() == {"available": False}
    assert client.post("/chat", json={"message": "ela"}).json()["reason"] == "no_persona"
