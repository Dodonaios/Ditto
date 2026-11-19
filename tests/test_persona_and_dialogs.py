"""Day 16: the Persona Model and the dialog dataset, with a fake LLM (no key, no network)."""

import re
import shutil
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from psy_fake import profile_for

import ditto_llm
from ditto_analyze import analyzer
from ditto_analyze.__main__ import main as analyze_main
from ditto_dataset import dialogs
from ditto_dataset.__main__ import main as dataset_main
from ditto_ingest.__main__ import main as ingest_main
from ditto_llm.anthropic import AnthropicLLM
from ditto_schema import load_split
from ditto_schema.io import read_conversations, read_jsonl, read_messages
from ditto_schema.persona import (
    DecisionPattern,
    KnowledgeItem,
    PersonaSections,
    Preference,
    StyleProfile,
    load_persona,
)
from ditto_schema.protocol import MESSAGE_BREAK, join_turn, split_turn
from ditto_schema.psychometrics import PsychometricSections, load_profile

REPO = Path(__file__).resolve().parent.parent
PERSONA = REPO / "demo" / "persona"


class FakeLLM:
    """Answers with a fixed Persona Model that cites the first references it was shown."""

    name = "fake:test"

    def __init__(self):
        self.prompts: list[str] = []

    def structured(self, system, prompt, schema):
        if schema is PsychometricSections:
            return profile_for(prompt)
        self.prompts.append(prompt)
        refs = re.findall(r"\[(m\d+)\]", prompt)[:3] or re.findall(r'"(m\d+)"', prompt)[:3]
        return PersonaSections(
            knowledge=[
                KnowledgeItem(topic="δουλειά", statement="Γράφει backend.", evidence=refs),
                KnowledgeItem(topic="x", statement="Επινοημένο.", evidence=["m999999"]),
            ],
            style=[
                StyleProfile(
                    audience="everyone", summary="Σύντομα.", markers=["πεζά"], evidence=refs
                )
            ],
            preferences=[Preference(statement="Το βαρετό κερδίζει.", evidence=[*refs, "nope"])],
            decision_patterns=[
                DecisionPattern(pattern="Φτηνό πείραμα.", when="Αγορές.", evidence=refs)
            ],
        )

    def text(self, system, prompt):
        return "ok"


@pytest.fixture
def root(tmp_path, monkeypatch):
    """The demo persona, ingested and split."""
    shutil.copytree(PERSONA / "raw", tmp_path / "raw")
    shutil.copytree(PERSONA / "consent", tmp_path / "consent")
    for folder in ("normalized", "split", "analysis", "datasets"):
        (tmp_path / folder).mkdir()
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert ingest_main(["run"]) == 0
    assert dataset_main(["split"]) == 0
    return tmp_path


def load_corpus(root: Path) -> analyzer.Corpus:
    return analyzer.Corpus(
        read_conversations(root / "normalized"),
        list(read_messages(root / "normalized")),
        load_split(root / "split"),
    )


# --- Analysis -----------------------------------------------------------------


def test_corpus_holds_only_train_messages(root):
    split = load_split(root / "split")
    messages = {m.id: m for m in read_messages(root / "normalized")}
    corpus = load_corpus(root)
    text = "\n\n".join(corpus.batches())

    refs = re.findall(r"\[(m\d+)\]", text)
    assert len(refs) == len(corpus) > 400
    for message_id in corpus.message_ids(refs):
        message = messages[message_id]
        assert split.in_train(message.conversation_id, message.sequence)
        assert message.type != "system"
    assert "aris*:" in text  # the subject's lines are marked
    assert "end-to-end encrypted" not in text


def test_corpus_batches_keep_conversations_whole(root):
    corpus = load_corpus(root)
    one = list(corpus.batches())
    many = list(corpus.batches(max_chars=5_000))

    assert len(one) == 1
    assert len(many) > 3
    assert "\n\n".join(many) == one[0]


def test_analysis_drops_what_has_no_real_evidence(root):
    llm = FakeLLM()
    persona = analyzer.run(root, llm)

    assert len(llm.prompts) == 1
    assert [item.statement for item in persona.knowledge] == ["Γράφει backend."]
    real = {m.id for m in read_messages(root / "normalized")}
    for item in persona.items():
        assert item.evidence and set(item.evidence) <= real
    assert len(persona.preferences[0].evidence) == 3  # the invented reference is gone
    assert persona.subject == "aris"
    assert persona.generated_by == "fake:test"
    assert load_persona(root / "analysis") == persona
    report = (root / "analysis" / "behavior_architecture.md").read_text(encoding="utf-8")
    assert "Το βαρετό κερδίζει." in report and "## Decision patterns" in report


def test_large_footprint_is_analyzed_in_parts_and_merged(root, monkeypatch):
    monkeypatch.setattr(analyzer, "BATCH_CHARS", 5_000)
    llm = FakeLLM()
    corpus = load_corpus(root)
    parts = len(list(corpus.batches(5_000)))
    monkeypatch.setattr(
        analyzer.Corpus, "batches", lambda self, max_chars=5_000: _batches(self, max_chars)
    )

    seen: list[tuple[int, int]] = []
    persona = analyzer.analyze(corpus, llm, lambda done, total: seen.append((done, total)))

    assert len(llm.prompts) == parts + 1  # one per part, then the merge
    assert persona.knowledge
    # The progress the page shows: nothing done yet, then each part, then the merge.
    assert seen == [(done, parts + 1) for done in range(parts + 2)]


_batches = analyzer.Corpus.batches


def test_analyze_run_needs_a_key_and_restore_fills_in(root, tmp_path, monkeypatch, capsys):
    assert analyze_main(["run"]) == 1
    assert "LLM_API_KEY" in capsys.readouterr().out
    assert load_persona(root / "analysis") is None

    prebuilt = tmp_path / "prebuilt"
    prebuilt.mkdir()
    monkeypatch.setenv("DITTO_PRECOMPUTED", str(prebuilt))
    assert analyze_main(["restore"]) == 0  # nothing prebuilt yet: not an error
    assert load_persona(root / "analysis") is None

    analyzer.run(root, FakeLLM())
    for name in ("mind_snapshot.json", "behavior_architecture.md"):
        shutil.move(root / "analysis" / name, prebuilt / name)
    assert analyze_main(["restore"]) == 0
    assert load_persona(root / "analysis").generated_by == "fake:test"

    (prebuilt / "mind_snapshot.json").write_text("{}", encoding="utf-8")
    assert analyze_main(["restore"]) == 0  # an existing analysis is never overwritten
    assert load_persona(root / "analysis").generated_by == "fake:test"

    # A profile made after the Persona Model is restored on its own.
    shutil.move(root / "analysis" / "psychometrics.json", prebuilt / "psychometrics.json")
    assert analyze_main(["restore"]) == 0
    assert (root / "analysis" / "psychometrics.json").is_file()
    assert load_persona(root / "analysis").generated_by == "fake:test"


def test_twin_serves_the_persona_with_its_evidence(root):
    from ditto_twin.app import app

    client = TestClient(app)
    assert client.get("/persona").json() == {"available": False}

    analyzer.run(root, FakeLLM())
    body = client.get("/persona").json()

    assert body["available"] and body["subject"] == "aris"
    item = body["sections"]["decision_patterns"][0]
    assert item["pattern"] == "Φτηνό πείραμα."
    assert len(item["evidence"]) == 3
    assert all(excerpt["text"] and excerpt["source"] for excerpt in item["evidence"])


def test_the_psychometric_profile_keeps_only_what_the_messages_show(root):
    from ditto_schema.psychometrics import SITUATIONS, TRAITS, load_profile

    analyzer.run(root, FakeLLM())
    profile = load_profile(root / "analysis")

    # One item per trait and per situation, always in the same order.
    assert [item.trait for item in profile.traits] == list(TRAITS)
    assert [item.situation for item in profile.situations] == list(SITUATIONS)
    traits = {item.trait: item for item in profile.traits}
    messages = {m.id for m in read_messages(root / "normalized")}
    assert traits["conscientiousness"].level == "high"
    assert set(traits["conscientiousness"].evidence) <= messages  # real ids, not references
    # Evidence that is not in the footprint, or none at all: unknown.
    assert traits["neuroticism"].level == "unknown" and not traits["neuroticism"].evidence
    assert traits["openness"].level == "unknown"
    assert [item.situation for item in profile.situations if item.answer] == ["someone_is_late"]


def test_the_twin_shows_the_profile_but_never_uses_it(root):
    from ditto_twin import engine
    from ditto_twin.app import app

    client = TestClient(app)
    assert client.get("/psychometrics").json() == {"available": False}

    analyzer.run(root, FakeLLM())
    body = client.get("/psychometrics").json()

    assert body["available"] and body["generated_by"] == "fake:test"
    late = body["situations"][0]
    assert late["answer"] == "Ξεκινά χωρίς αυτόν." and late["evidence"][0]["text"]
    system = engine.load_state(root, None).system_prompt()
    assert "Ξεκινά χωρίς αυτόν" not in system and "Κλείνει τα πάντα" not in system


# --- LLM interface ------------------------------------------------------------


def test_no_key_means_no_llm(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert ditto_llm.from_env() is None

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.setenv("LLM_MODEL", "")
    assert ditto_llm.from_env().name == "anthropic:claude-opus-5-5"

    monkeypatch.setenv("LLM_PROVIDER", "nobody")
    with pytest.raises(ditto_llm.LLMError):
        ditto_llm.from_env()


class StubStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get_final_message(self):
        return self.message


def stub_client(llm: AnthropicLLM, text: str, stop_reason: str = "end_turn") -> dict:
    """Replace the network call; returns the dict the request arguments land in."""
    sent: dict = {}
    message = SimpleNamespace(
        stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
    )

    def stream(**kwargs):
        sent.update(kwargs)
        return StubStream(message)

    llm._client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    return sent


def test_anthropic_asks_for_the_schema_and_validates_the_answer():
    llm = AnthropicLLM(model="claude-opus-5-5", api_key="test-key")
    answer = PersonaSections(knowledge=[], style=[], preferences=[], decision_patterns=[])
    sent = stub_client(llm, answer.model_dump_json())

    assert llm.structured("system", "prompt", PersonaSections) == answer
    assert sent["model"] == "claude-opus-5-5"
    assert sent["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert sent["messages"] == [{"role": "user", "content": "prompt"}]

    stub_client(llm, '{"wrong": true}')
    with pytest.raises(ditto_llm.LLMError):
        llm.structured("system", "prompt", PersonaSections)

    stub_client(llm, "", stop_reason="refusal")
    with pytest.raises(ditto_llm.LLMError):
        llm.text("system", "prompt")


# --- Protocol and dialog dataset ----------------------------------------------


def test_turn_protocol_round_trips():
    burst = ["ela", "nai re", "kata tis 7"]

    assert join_turn(burst) == f"ela{MESSAGE_BREAK}nai re{MESSAGE_BREAK}kata tis 7"
    assert split_turn(join_turn(burst)) == burst
    assert split_turn("ένα μήνυμα") == ["ένα μήνυμα"]


def test_dialog_dataset_is_built_from_train_dialogs_only(root, capsys):
    assert dataset_main(["build"]) == 0
    assert "Μυρτώ" not in capsys.readouterr().out  # counts only

    split = load_split(root / "split")
    messages = {m.id: m for m in read_messages(root / "normalized")}
    kinds = {c.conversation_id: c.kind for c in read_conversations(root / "normalized")}
    examples = list(read_jsonl(root / "datasets" / "dialogs_v0.jsonl", dialogs.DialogExample))

    assert len(examples) > 80
    for example in examples:
        first = messages[example.id]
        assert first.is_subject and split.in_train(first.conversation_id, first.sequence)
        assert kinds[example.conversation_id] != "monologue"
        assert example.context and not example.context[-1].is_subject
        assert 1 <= len(example.context) <= dialogs.CONTEXT_TURNS
        assert "aris" not in example.others
    # The subject's bursts survive as one turn of several messages.
    assert any(len(split_turn(example.reply)) >= 3 for example in examples)
    # Nothing held out leaks into a reply or a context.
    held = [
        m.content
        for m in messages.values()
        if kinds[m.conversation_id] != "monologue"
        and not split.in_train(m.conversation_id, m.sequence)
        and len(m.content) > 25
    ]
    text = (root / "datasets" / "dialogs_v0.jsonl").read_text(encoding="utf-8")
    assert held and not any(content in text for content in held)


class SlowLLM(FakeLLM):
    """The fake model, taking a moment per call and counting how many run at once."""

    def __init__(self, busy_first: int = 0):
        super().__init__()
        self.running = 0
        self.most = 0
        self.busy_left = busy_first
        self.lock = threading.Lock()

    def structured(self, system, prompt, schema):
        with self.lock:
            if self.busy_left:
                self.busy_left -= 1
                raise ditto_llm.Retryable("busy")
            self.running += 1
            self.most = max(self.most, self.running)
        try:
            time.sleep(0.05)
            return super().structured(system, prompt, schema)
        finally:
            with self.lock:
                self.running -= 1


def test_parts_are_read_side_by_side_and_merged_in_their_order(root, monkeypatch):
    monkeypatch.setattr(analyzer, "WORKERS", 3)
    corpus = load_corpus(root)
    monkeypatch.setattr(
        analyzer.Corpus, "batches", lambda self, max_chars=5_000: _batches(self, max_chars)
    )
    parts = list(corpus.batches())
    llm = SlowLLM()

    persona = analyzer.analyze(corpus, llm)

    assert llm.most > 1  # several parts at once
    merge = llm.prompts[-1]
    firsts = [re.findall(r"\[(m\d+)\]", part)[0] for part in parts]
    positions = [merge.index(f'"{ref}"') for ref in firsts if f'"{ref}"' in merge]
    assert positions == sorted(positions) and len(positions) > 1  # the parts in their order
    assert persona.knowledge


def test_a_busy_provider_is_tried_again_and_both_are_kept(root, monkeypatch):
    monkeypatch.setattr(ditto_llm, "RETRY_PAUSES", (0, 0))
    llm = SlowLLM(busy_first=2)

    analyzer.run(root, llm)

    assert load_persona(root / "analysis") is not None
    assert load_profile(root / "analysis") is not None


def test_a_failed_persona_still_keeps_the_profile(root):
    class Broken(FakeLLM):
        def structured(self, system, prompt, schema):
            if schema is PersonaSections:
                raise ditto_llm.LLMError("no answer")
            return super().structured(system, prompt, schema)

    with pytest.raises(ditto_llm.LLMError):
        analyzer.run(root, Broken())
    assert load_persona(root / "analysis") is None
    assert load_profile(root / "analysis") is not None
