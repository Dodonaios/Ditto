"""Day 18: the replay test, its measures and judge, and the LoRA engine. No key, no GPU."""

import io
import json
import re
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from psy_fake import profile_for

from ditto_analyze import analyzer
from ditto_dataset.__main__ import main as dataset_main
from ditto_eval import judge, metrics, replay
from ditto_eval.__main__ import main as eval_main
from ditto_ingest.__main__ import main as ingest_main
from ditto_schema import load_split
from ditto_schema.io import read_messages
from ditto_schema.persona import (
    DecisionPattern,
    KnowledgeItem,
    PersonaSections,
    Preference,
    StyleProfile,
)
from ditto_schema.protocol import MESSAGE_BREAK
from ditto_schema.psychometrics import PsychometricSections
from ditto_twin import engine, eval_jobs, lora_engine, pick

REPO = Path(__file__).resolve().parent.parent
PERSONA = REPO / "demo" / "persona"


class FakeLLM:
    """Persona Model, chat turns, baseline answers and verdicts, all canned."""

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
                knowledge=[KnowledgeItem(topic="x", statement="Γράφει backend.", evidence=refs)],
                style=[
                    StyleProfile(audience="everyone", summary="Σύντομα.", markers=[], evidence=refs)
                ],
                preferences=[Preference(statement="Το βαρετό κερδίζει.", evidence=refs)],
                decision_patterns=[
                    DecisionPattern(pattern="Πείραμα.", when="Αγορές.", evidence=refs)
                ],
            )
        if schema is engine.TwinAnswer:
            return engine.TwinAnswer(messages=["nai re", "ok"], persona_used=[], memories_used=[])
        if schema is replay.PlainAnswer:
            return replay.PlainAnswer(messages=["Ναι, φυσικά! Θα χαρώ πολύ."])
        if schema is pick.Pick:
            return pick.Pick(
                choice=2, reason="Έτσι απαντά στη Μυρτώ.", persona_used=["s1"], memories_used=[]
            )
        # The judge: prefer the candidate that repeats the real reply word for word.
        real = prompt.split("The real reply:\n")[1].split("\n\nCandidate A:")[0]
        first = prompt.split("Candidate A:\n")[1].split("\n\nCandidate B:")[0]
        closer = "A" if first == real else "B"
        scores = (5, 5, 2, 2) if closer == "A" else (2, 2, 5, 5)
        return judge.Verdict(
            meaning_a=scores[0],
            style_a=scores[1],
            meaning_b=scores[2],
            style_b=scores[3],
            closer=closer,
        )

    def text(self, system, prompt):
        return "ok"


@pytest.fixture
def root(tmp_path, monkeypatch):
    shutil.copytree(PERSONA / "raw", tmp_path / "raw")
    shutil.copytree(PERSONA / "consent", tmp_path / "consent")
    for folder in ("normalized", "split", "analysis", "datasets", "memory"):
        (tmp_path / folder).mkdir()
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("DITTO_EMBEDDINGS", "off")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("TWIN_MODEL_ENDPOINT", raising=False)
    assert ingest_main(["run"]) == 0
    assert dataset_main(["split"]) == 0
    analyzer.run(tmp_path, FakeLLM())
    return tmp_path


# --- Measures -----------------------------------------------------------------


def test_identical_answer_scores_one_everywhere():
    reply = ["ela", "nai re", "kata tis 7"]

    assert metrics.compare(reply, reply) == dict.fromkeys(metrics.MEASURES, 1.0)


def test_measures_tell_the_person_from_an_assistant():
    real = ["nai re", "kata tis 7"]
    close = metrics.compare(["nai", "stis 7"], real)
    far = metrics.compare(["Ναι, φυσικά! Θα είμαι εκεί στις επτά το απόγευμα."], real)

    assert close["script"] == 1.0 and far["script"] == 0.0  # greeklish against Greek letters
    assert close["bursts"] == 1.0 and far["bursts"] == 0.5
    assert close["length"] > far["length"]
    assert close["surface"] > far["surface"]  # capitals and a final full stop
    assert metrics.compare([], real) == dict.fromkeys(metrics.MEASURES, 0.0)
    assert metrics.average([close, far])["script"] == 0.5


# --- Replay -------------------------------------------------------------------


def test_cases_are_held_out_replies_of_the_subject(root):
    split = load_split(root / "split")
    messages = {m.id: m for m in read_messages(root / "normalized")}
    cases = replay.build_cases(root)

    assert len(cases) >= 10
    for case in cases:
        first = messages[case.id]
        assert first.is_subject
        assert not split.in_train(first.conversation_id, first.sequence)
        assert case.context and case.reference
        assert case.kind in ("dm", "group")


def test_replay_scores_each_engine_and_the_judge_is_blind(root):
    def perfect(case):
        return [MESSAGE_BREAK.join(case.reference)]  # one text holding the whole burst

    engines = {"perfect": perfect, "wordy": lambda case: ["Ναι, φυσικά! Θα χαρώ πολύ."]}
    llm = FakeLLM()

    report = replay.run(root, engines, judge_llm=llm, limit=8)

    assert report["cases"] == 8
    assert set(report["engines"]["perfect"]["measures"].values()) == {1.0}
    assert report["engines"]["wordy"]["measures"]["words"] < 0.3
    tally = report["judge"]["pairs"]["perfect vs wordy"]
    assert tally == {"perfect": 8, "wordy": 0, "tie": 0, "failed": 0}
    assert report["judge"]["engines"]["perfect"] == {"meaning": 5.0, "style": 5.0, "wins": 8}
    assert report["judge"]["engines"]["wordy"]["style"] == 2.0
    # Blind: the judge is never told which engine wrote which answer, and the order varies.
    judged = [prompt for _system, prompt in llm.calls if "Candidate A:" in prompt]
    assert len(judged) == 16 and not any("perfect" in p or "wordy" in p for p in judged)
    first_is_real = [
        p.split("Candidate A:\n")[1].split("\n\nCandidate B:")[0]
        == p.split("The real reply:\n")[1].split("\n\nCandidate A:")[0]
        for p in judged
    ]
    assert True in first_is_real and False in first_is_real

    saved = json.loads((root / "eval" / "replay_report.json").read_text(encoding="utf-8"))
    assert saved["rows"][0]["answers"]["perfect"] == saved["rows"][0]["reference"]
    assert saved["rows"][0]["verdicts"] == {"perfect vs wordy": "perfect"}


def test_a_judge_that_leans_to_one_position_calls_it_even(root):
    class LeansToA(FakeLLM):
        def structured(self, system, prompt, schema, effort="high"):
            if schema is judge.Verdict:
                return judge.Verdict(meaning_a=4, style_a=4, meaning_b=2, style_b=2, closer="A")
            return super().structured(system, prompt, schema, effort)

    engines = {"one": lambda case: ["a"], "two": lambda case: ["b"]}

    report = replay.run(root, engines, judge_llm=LeansToA(), limit=3)

    # Each case is read with A and B swapped: a judge that always says "A" picks no winner.
    assert report["judge"]["pairs"]["one vs two"] == {"one": 0, "two": 0, "tie": 3, "failed": 0}
    assert report["judge"]["engines"]["one"] == {"meaning": 3.0, "style": 3.0, "wins": 0}
    assert report["judge"]["orders"] == 2


def test_a_failing_engine_does_not_stop_the_run(root):
    def broken(case):
        raise RuntimeError("model server down")

    report = replay.run(root, {"broken": broken}, limit=3)

    assert report["engines"]["broken"]["failed"] == 3
    assert report["engines"]["broken"]["measures"]["script"] == 0.0
    assert report["judge"] is None


def test_twin_and_baseline_never_see_the_reply_they_are_tested_on(root):
    state = engine.load_state(root, None)
    llm = FakeLLM()
    engines = {
        "twin": replay.twin_engine(state, llm),
        "baseline": replay.baseline_engine(state.participants, llm),
    }

    report = replay.run(root, engines)

    assert (
        report["engines"]["twin"]["measures"]["script"]
        > report["engines"]["baseline"]["measures"]["script"]
    )
    # An earlier held-out reply may be part of a later case's conversation, but no engine
    # is ever shown the reply it is being tested on.
    checked = 0
    for case in replay.build_cases(root):
        before = len(llm.calls)
        for answer in engines.values():
            answer(case)
        shown = "".join(system + prompt for system, prompt in llm.calls[before:])
        for message in case.reference:
            if len(message) > 25:
                checked += 1
                assert message not in shown
    assert checked > 5


def test_replay_command_needs_a_key(root, capsys):
    assert eval_main(["replay"]) == 1
    assert "LLM_API_KEY" in capsys.readouterr().out


# --- LoRA engine --------------------------------------------------------------


def test_lora_engine_sends_the_training_format_and_splits_the_burst(root, monkeypatch):
    state = engine.load_state(root, None)
    request = engine.ChatRequest(
        interlocutor="myrto",
        engine="lora",
        history=[engine.Turn(role="them", text="ela"), engine.Turn(role="twin", text="pes")],
        message="pame vrahos?",
    )
    sent = {}

    def fake_urlopen(call, timeout):
        sent["url"] = call.full_url
        sent["body"] = json.loads(call.data)
        reply = {"choices": [{"message": {"content": f"nai{MESSAGE_BREAK}kata tis 7"}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setenv("TWIN_MODEL_ENDPOINT", "http://gpu-box:8001/v1/")
    monkeypatch.setattr(lora_engine.urllib.request, "urlopen", fake_urlopen)

    result = lora_engine.answer(state, request)

    assert result["messages"] == ["nai", "kata tis 7"]
    assert result["why"] is None and result["engine"] == lora_engine.NAME
    assert sent["url"] == "http://gpu-box:8001/v1/chat/completions"
    roles = [message["role"] for message in sent["body"]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert sent["body"]["messages"][0]["content"].startswith(
        "Είσαι: Άρης Δελής. Μιλάς με: Μυρτώ Σαρρή."
    )
    assert sent["body"]["messages"][-1]["content"] == "pame vrahos?"


def test_chat_api_switches_engines(root, monkeypatch):
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    assert client.get("/twin").json()["lora"] is None
    body = client.post("/chat", json={"engine": "lora", "message": "ela"}).json()
    assert body == {"available": False, "reason": "no_model_server"}

    monkeypatch.setenv("TWIN_MODEL_ENDPOINT", "http://127.0.0.1:9/v1")
    assert client.get("/twin").json()["lora"] == lora_engine.NAME
    body = client.post("/chat", json={"engine": "lora", "message": "ela"}).json()
    assert body["reason"] == "model_server_error"  # nothing listens there


# --- LoRA + LLM: the LoRA proposes, the LLM picks ----------------------------


def test_lora_proposals_are_several_and_different(root, monkeypatch):
    state = engine.load_state(root, None)
    request = engine.ChatRequest(interlocutor="myrto", engine="both", message="pame?")
    asked = []
    # An older server gives one answer per call, and repeats itself once.
    replies = iter(["nai", "nai", f"oxi{MESSAGE_BREAK}avrio", "isws"])

    def fake_urlopen(call, timeout):
        asked.append(json.loads(call.data)["n"])
        reply = {"choices": [{"message": {"content": next(replies)}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setenv("TWIN_MODEL_ENDPOINT", "http://gpu-box:8001/v1")
    monkeypatch.setattr(lora_engine.urllib.request, "urlopen", fake_urlopen)

    # It asks for what is still missing, at most three times, and keeps only different answers.
    assert lora_engine.proposals(state, request, 3) == [["nai"], ["oxi", "avrio"]]
    assert asked == [3, 2, 2]


def test_both_engine_keeps_the_lora_words_and_the_llm_choice(root, monkeypatch):
    state = engine.load_state(root, None)
    burst = [["nai"], ["oxi re", "avrio"], ["den kserw"]]
    monkeypatch.setattr(lora_engine, "proposals", lambda state, request, count: burst)
    llm = FakeLLM()
    request = engine.ChatRequest(interlocutor="myrto", engine="both", message="pame vrahos?")

    result = pick.answer(state, llm, request)

    assert result["messages"] == ["oxi re", "avrio"]  # the second, word for word
    assert result["engine"] == f"{lora_engine.NAME} + fake:test"
    assert result["why"]["pick"] == {
        "proposals": burst,
        "chosen": 1,
        "reason": "Έτσι απαντά στη Μυρτώ.",
    }
    assert [item["id"] for item in result["why"]["persona"]] == ["s1"]
    system, prompt = llm.calls[-1]
    assert "Choose the one you, Άρης Δελής, would really send." in system
    assert "Answer 2:\n  oxi re\n  avrio" in prompt
    assert prompt.endswith("Choose now, as Άρης Δελής.")


def test_both_engine_with_one_proposal_asks_no_llm(root, monkeypatch):
    state = engine.load_state(root, None)
    monkeypatch.setattr(lora_engine, "proposals", lambda state, request, count: [["nai"]])
    llm = FakeLLM()

    result = pick.answer(state, llm, engine.ChatRequest(engine="both", message="ela"))

    assert result["messages"] == ["nai"] and llm.calls == []
    assert result["why"]["pick"]["reason"] == ""


def test_chat_api_needs_both_engines_for_both(root, monkeypatch):
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    body = client.post("/chat", json={"engine": "both", "message": "ela"}).json()
    assert body == {"available": False, "reason": "no_model_server"}

    monkeypatch.setenv("TWIN_MODEL_ENDPOINT", "http://127.0.0.1:9/v1")
    body = client.post("/chat", json={"engine": "both", "message": "ela"}).json()
    assert body == {"available": False, "reason": "no_llm_key"}


# --- API ----------------------------------------------------------------------


def test_eval_api_serves_the_report_and_the_demo_copy(root, tmp_path, monkeypatch):
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    monkeypatch.setenv("DITTO_PRECOMPUTED_EVAL", str(tmp_path / "nothing"))
    assert client.get("/eval").json() == {"available": False}

    prebuilt = tmp_path / "prebuilt"
    prebuilt.mkdir()
    (prebuilt / "replay_report.json").write_text('{"cases": 7}', encoding="utf-8")
    monkeypatch.setenv("DITTO_PRECOMPUTED_EVAL", str(prebuilt))
    assert client.get("/eval").json() == {"available": True, "cases": 7}

    # Own data never falls back to the synthetic persona's report.
    monkeypatch.setenv("DITTO_DATA_SOURCE", "own")
    assert client.get("/eval").json() == {"available": False}

    replay.run(root, {"same": lambda case: case.reference}, limit=2)
    assert client.get("/eval").json()["cases"] == 2


# --- The replay test, run from the page -----------------------------------------


def _wait_for_the_run() -> dict:
    for _ in range(600):
        if not eval_jobs.status()["running"]:
            return eval_jobs.status()
        time.sleep(0.05)
    raise AssertionError("the replay test did not finish")


def test_estimate_counts_the_calls_before_anything_runs(root, monkeypatch):
    llm = FakeLLM()
    state = engine.load_state(root, None)

    found = replay.estimate(root, state, "openai:gpt-6-luna", judge=True, limit=4)
    assert found["cases"] == 4 and found["all_cases"] > 4 and found["split"]
    assert found["engines"] == ["twin", "baseline"]
    assert found["calls"] == 4 * 2 + 4 * 2  # two engines, then a verdict per case per order
    assert found["usd"] > 0
    assert replay.estimate(root, state, None, judge=False, limit=4)["calls"] == 8
    assert llm.calls == []  # an estimate asks no model anything

    monkeypatch.setenv("TWIN_MODEL_ENDPOINT", "http://127.0.0.1:9/v1")
    found = replay.estimate(root, state, None, judge=True, limit=4)
    assert found["engines"] == ["twin", "baseline", "lora", "both"]
    assert found["calls"] == 4 * 3 + 4 * 6 * 2  # the LoRA runs on the GPU; six pairs, two orders
    assert found["usd"] is None  # no price without a known model


def test_the_page_starts_the_test_and_follows_it(root, monkeypatch):
    import ditto_llm
    from ditto_twin import app as twin_app

    client = TestClient(twin_app.app)
    assert client.get("/eval/estimate").json()["can_run"] is False  # no key yet
    assert client.post("/eval/run", json={}).json()["reason"] == "no_llm_key"

    monkeypatch.setattr(ditto_llm, "from_env", lambda: FakeLLM())
    estimate = client.get("/eval/estimate?judge=true&limit=3").json()
    assert estimate["can_run"] and estimate["cases"] == 3 and estimate["llm"]

    started = client.post("/eval/run", json={"judge": True, "limit": 3}).json()
    assert started["available"] and started["running"]
    finished = _wait_for_the_run()
    assert finished["error"] is None and finished["finished"]
    assert finished["done"] == finished["total"] == 3 + 3  # three answers, three verdicts

    report = client.get("/eval").json()
    assert report["cases"] == 3 and report["judge"]["pairs"]["twin vs baseline"]
    assert (root / "eval" / "replay_report.json").is_file()


def test_one_test_at_a_time(root, monkeypatch):
    import ditto_llm
    from ditto_twin import app as twin_app

    monkeypatch.setattr(ditto_llm, "from_env", lambda: FakeLLM())
    monkeypatch.setitem(eval_jobs._status, "running", True)
    refused = TestClient(twin_app.app).post("/eval/run", json={"judge": False})
    assert refused.status_code == 409


def test_a_failed_test_shows_only_the_kind_of_error(root, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("a message that could quote the data")

    monkeypatch.setattr(replay, "run", broken)
    state = engine.load_state(root, None)
    assert eval_jobs.start("demo", root, root / "eval", state, FakeLLM(), True, 2)
    finished = _wait_for_the_run()
    assert finished["error"] == "RuntimeError" and not finished["running"]


def test_reports_from_the_page_are_kept_per_twin(tmp_path, monkeypatch):
    from ditto_twin import app as twin_app

    monkeypatch.delenv("DITTO_DATA_ROOT", raising=False)
    monkeypatch.setenv("DITTO_REPORTS", str(tmp_path / "reports"))
    assert twin_app.reports_dir("twin-abc123") == tmp_path / "reports" / "twin-abc123"
    assert twin_app.reports_dir("demo") != twin_app.reports_dir("twin-abc123")


def test_a_reply_that_is_only_a_photo_is_not_a_case(root):
    from ditto_schema import Message

    path = root / "normalized" / "messages.jsonl"
    messages = [Message.model_validate_json(line) for line in path.read_text("utf-8").splitlines()]
    before = replay.build_cases(root)
    first = next(case for case in before if len(case.reference) == 1)
    second = next(case for case in before if case is not first)
    # The first case's reply becomes a photo; the second's gains a photo and a voice message.
    changed = []
    for message in messages:
        if message.id == first.id:
            message = message.model_copy(update={"type": "image", "content": ""})
        changed.append(message)
    second_ids = [m for m in changed if m.id == second.id]
    index = changed.index(second_ids[0])
    voice = second_ids[0].model_copy(update={"type": "voice", "content": "ερχομαι σε λιγο"})
    changed[index] = voice
    path.write_text("".join(m.model_dump_json() + "\n" for m in changed), encoding="utf-8")

    after = replay.build_cases(root)
    ids = [case.id for case in after]
    assert first.id not in ids  # nothing in words: left out
    found = next(case for case in after if case.id == second.id)
    assert "ερχομαι σε λιγο" in found.reference  # a voice message counts by its transcript
    assert not any(text.startswith("[") for case in after for text in case.reference)


def test_an_old_report_is_cleaned_when_shown():
    from ditto_eval.report import clean

    report = {
        "subject": "Άρης",
        "cases": 3,
        "engines": {
            "twin": {"measures": {}, "failed": 0},
            "baseline": {"measures": {}, "failed": 0},
        },
        "judge": {
            "by": "fake",
            "pairs": {"twin vs baseline": {"twin": 2, "baseline": 1, "tie": 0, "failed": 0}},
            "engines": {"twin": {"meaning": 3.0, "style": 4.0, "wins": 2}, "baseline": {"wins": 1}},
        },
        "rows": [
            {
                "reference": ["[image]"],
                "answers": {"twin": ["ok"], "baseline": ["Ωραία φωτογραφία!"]},
                "measures": {"twin": {"script": 0.0}, "baseline": {"script": 0.0}},
                "verdicts": {"twin vs baseline": "baseline"},
            },
            {
                "reference": ["[sticker]", "nai"],
                "answers": {"twin": ["nai"], "baseline": ["Ναι"]},
                "measures": {"twin": {"script": 0.0}, "baseline": {"script": 0.0}},
                "verdicts": {"twin vs baseline": "twin"},
            },
            {
                "reference": ["ela"],
                "answers": {"twin": ["ela"], "baseline": ["Έλα"]},
                "measures": {"twin": metrics.compare(["ela"], ["ela"]), "baseline": {}},
                "verdicts": {"twin vs baseline": "twin"},
            },
        ],
    }
    report["rows"][2]["measures"]["baseline"] = metrics.compare(["Έλα"], ["ela"])

    shown = clean(report)

    assert shown["cases"] == 2 and shown["dropped"] == 1
    assert [row["reference"] for row in shown["rows"]] == [["nai"], ["ela"]]
    assert shown["rows"][0]["measures"]["twin"] == metrics.compare(["nai"], ["nai"])
    assert shown["engines"]["twin"]["measures"]["script"] == 1.0
    tally = shown["judge"]["pairs"]["twin vs baseline"]
    assert tally == {"twin": 2, "baseline": 0, "tie": 0, "failed": 0}
    assert shown["judge"]["engines"]["twin"]["wins"] == 2
    assert shown["judge"]["engines"]["baseline"]["wins"] == 0
    assert shown["judge"]["marks_include_dropped"] is True
    assert report["cases"] == 3  # the report itself is not changed
    # A report with nothing to clean comes back as it is.
    assert clean(shown) == shown


def test_a_sample_is_spread_over_the_people_and_always_the_same(root):
    every = replay.build_cases(root)
    limit = max(2, len(every) // 2)

    chosen = replay.sample(every, limit)

    assert len(chosen) == limit
    assert chosen == replay.sample(every, limit)  # the same every time
    positions = [every.index(case) for case in chosen]
    assert positions == sorted(positions)  # in their order
    people = {tuple(sorted(case.others)) for case in every}
    share = {p: sum(tuple(sorted(c.others)) == p for c in every) / len(every) for p in people}
    for person, part in share.items():
        got = sum(tuple(sorted(c.others)) == person for c in chosen)
        assert abs(got - part * limit) < 1.01  # in proportion, give or take one
    assert replay.sample(every, None) == every and replay.sample(every, len(every) + 5) == every


def test_parallel_cases_keep_their_order_and_a_busy_provider_is_tried_again(root, monkeypatch):
    import ditto_llm

    monkeypatch.setattr(replay, "RETRY_PAUSES", (0, 0))
    calls: dict[str, int] = {}

    def slow(case):
        number = sum(map(ord, case.id))
        time.sleep(0.01 * (number % 5))
        calls[case.id] = calls.get(case.id, 0) + 1
        if calls[case.id] == 1 and number % 3 == 0:
            raise ditto_llm.Retryable("busy")  # the first try only
        return [case.id]

    report = replay.run(root, {"echo": slow}, limit=12)

    ids = [row["id"] for row in report["rows"]]
    assert ids == [case.id for case in replay.sample(replay.build_cases(root), 12)]
    assert all(row["answers"]["echo"] == [row["id"]] for row in report["rows"])
    assert report["engines"]["echo"]["failed"] == 0
    assert any(count == 2 for count in calls.values())  # some were tried again


def test_the_judge_gives_the_same_verdicts_in_parallel(root):
    rows = [
        {"id": str(n), "context": [], "reference": ["nai"], "answers": {"a": ["nai"], "b": ["Ναι"]}}
        for n in range(6)
    ]
    one = judge.run([dict(row) for row in rows], ["a", "b"], FakeLLM(), workers=1)
    many = judge.run([dict(row) for row in rows], ["a", "b"], FakeLLM(), workers=4)
    assert one == many


def test_a_lora_answers_only_for_the_twin_it_was_trained_for(monkeypatch):
    monkeypatch.delenv("DITTO_DATA_ROOT", raising=False)
    monkeypatch.setenv("TWIN_MODEL_ENDPOINT", "http://gpu:8001/v1/")
    monkeypatch.delenv("DITTO_OWN_IS_FOLDER", raising=False)
    monkeypatch.delenv("TWIN_MODEL_PROFILE", raising=False)
    assert lora_engine.serves() == "demo"  # trained on the synthetic persona by default
    assert lora_engine.endpoint("demo") == "http://gpu:8001/v1"
    assert lora_engine.endpoint("twin-abc123") is None  # another person: never this LoRA

    monkeypatch.setenv("TWIN_MODEL_PROFILE", "twin-abc123")
    assert lora_engine.endpoint("twin-abc123") == "http://gpu:8001/v1"
    assert lora_engine.endpoint("demo") is None

    monkeypatch.delenv("TWIN_MODEL_PROFILE")
    monkeypatch.setenv("DITTO_OWN_IS_FOLDER", "yes")
    monkeypatch.setenv("SUBJECT_ID", "maria")
    assert lora_engine.serves() == "maria"
