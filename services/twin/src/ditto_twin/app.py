"""Twin API: health, the footprint, the Persona Model, the twin itself, and its face."""

import json
import os
import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

import ditto_llm
from ditto_schema import SCHEMA_VERSION, load_split, workspace
from ditto_schema.io import (
    CONVERSATIONS_FILE,
    MESSAGES_FILE,
    REPORT_FILE,
    read_conversations,
    read_messages,
    read_participants,
)
from ditto_schema.persona import load_persona
from ditto_schema.protocol import message_text
from ditto_schema.psychometrics import load_profile

from . import __version__, analytics, eval_jobs, lora_engine, pick, style
from .engine import ChatRequest, StateCache, WriteRequest, answer, baseline, write
from .memory import load_embedder


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Build the memory in the background, so the first question does not wait for it.
    threading.Thread(target=warm_up, daemon=True).start()
    yield


app = FastAPI(title="Ditto twin API", version=__version__, lifespan=lifespan)


def data_root() -> Path:
    """The data the page shows right now. One fixed root when DITTO_DATA_ROOT is set (tests,
    the command line); otherwise the workspace chosen on the page, read on every request, so
    switching between the synthetic persona and your own data needs no restart."""
    explicit = os.environ.get("DITTO_DATA_ROOT")
    return Path(explicit) if explicit else workspace.root()


def reports_dir(which: str | None = None) -> Path:
    """Where the replay tests run from the page are written: next to the data for one fixed
    root, otherwise in the twin API's own volume, one folder per twin."""
    if os.environ.get("DITTO_DATA_ROOT"):
        return data_root() / "eval"
    return Path(os.environ.get("DITTO_REPORTS", "/reports")) / (which or workspace.active())


def memory_dir(which: str | None = None) -> Path | None:
    """Where the memory index is kept: next to the data for one fixed root, otherwise in the
    twin's own volume, one folder per workspace, so the data itself stays read-only."""
    if os.environ.get("DITTO_DATA_ROOT"):
        return None
    folder = Path(os.environ.get("DITTO_MEMORY", "/memory")) / (which or workspace.active())
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    return folder


def twin_state():
    return _states.get(data_root(), memory_dir())


def all_profiles() -> list[str]:
    """Every twin: the synthetic persona, then your own, your first one always among them."""
    return [
        workspace.DEMO,
        *workspace.examples(),
        *sorted({*workspace.profiles(), workspace.subject()}),
    ]


def warm_up() -> None:
    """Load the twin shown now, then the others, so that switching between twins on the page
    waits for little. The others give way to the page: the twin it shows is always loaded next,
    and none loads while the page waits for one, since they would share the processor and
    both take far longer."""
    # The embedding model and the LLM provider's library take seconds to load the first time:
    # both start at once, while the first twin's messages are read.
    _states.start_embedder()
    threading.Thread(target=_llm, daemon=True).start()
    if os.environ.get("DITTO_DATA_ROOT"):
        twin_state()
        return
    waiting = list(dict.fromkeys([workspace.active(), *all_profiles()]))
    while waiting:
        while _states.busy():
            time.sleep(0.5)
        shown = workspace.active()
        which = shown if shown in waiting else waiting[0]
        waiting.remove(which)
        try:
            _states.get(workspace.root(which), memory_dir(which))
        except (OSError, ValueError):
            continue  # a twin that cannot load yet is tried again on its first use


def data_source() -> str:
    """Whose data this is: "own" (your own) or "demo" (the synthetic persona)."""
    if os.environ.get("DITTO_DATA_ROOT"):
        return workspace.OWN if os.environ.get("DITTO_DATA_SOURCE") else workspace.DEMO
    return workspace.kind()


def profile_root(profile: str | None) -> Path | None:
    """The data of the twin a request names, or of the one shown; None if it names none."""
    if os.environ.get("DITTO_DATA_ROOT") or profile is None:
        return data_root()
    found = workspace.resolve(profile)
    if found is None or not workspace.exists(found):
        return None
    return workspace.root(found)


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "twin",
        "version": __version__,
        "schema_version": SCHEMA_VERSION,
    }


@app.get("/footprint")
def footprint() -> dict:
    """What the twin has to learn from: counts per source and the split. Numbers only."""
    normalized = data_root() / "normalized"
    report = normalized / REPORT_FILE
    conversations = normalized / CONVERSATIONS_FILE
    source = data_source()
    profile = None if os.environ.get("DITTO_DATA_ROOT") else workspace.active()
    if not report.is_file() or not conversations.is_file():
        return {"available": False, "data_source": source, "profile": profile}

    with conversations.open(encoding="utf-8") as lines:
        first = lines.readline()
    split = load_split(data_root() / "split")
    train, held_out = split.counts() if split else (0, 0)
    return {
        "available": True,
        "data_source": source,
        "profile": profile,
        "subject": json.loads(first)["subject"] if first.strip() else None,
        "sources": json.loads(report.read_text(encoding="utf-8")),
        "split": {"defined": split is not None, "train": train, "held_out": held_out},
    }


EXCERPT_CHARS = 400


# The excerpts found so far, per data root, while its messages stay the same. The Persona
# Model and the profile ask for the same evidence on every visit, and reading tens of
# thousands of messages again each time takes seconds.
_excerpt_cache: dict[str, tuple[tuple, set[str], dict[str, dict]]] = {}
_excerpt_lock = threading.Lock()


def _excerpts(wanted: set[str], split) -> dict[str, dict]:
    """The messages behind some findings, as the page shows them. Evidence comes from the
    train part only; anything else is not shown."""
    root = data_root()
    normalized = root / "normalized"
    split_file = root / "split" / "split.json"
    files = [normalized / MESSAGES_FILE, normalized / CONVERSATIONS_FILE, split_file]
    stamp = tuple(f.stat().st_mtime_ns if f.is_file() else None for f in files)
    with _excerpt_lock:
        cached = _excerpt_cache.get(str(root))
        if cached is None or cached[0] != stamp:
            cached = (stamp, set(), {})
            _excerpt_cache[str(root)] = cached
        _, searched, found = cached
        missing = wanted - searched
        if missing:
            conversations = {c.conversation_id: c for c in read_conversations(normalized)}
            for message in read_messages(normalized):
                if message.id not in missing:
                    continue
                if split.in_train(message.conversation_id, message.sequence):
                    conversation = conversations[message.conversation_id]
                    text = message_text(message)
                    found[message.id] = {
                        "id": message.id,
                        "source": conversation.source,
                        "title": conversation.title,
                        "author": message.author,
                        "is_subject": message.is_subject,
                        "timestamp": message.timestamp.isoformat(),
                        "text": text[:EXCERPT_CHARS] + ("…" if len(text) > EXCERPT_CHARS else ""),
                    }
            searched |= missing
        return {i: found[i] for i in wanted if i in found}


def _with_excerpts(items: list, excerpts: dict[str, dict]) -> list[dict]:
    out = []
    for item in items:
        row = item.model_dump()
        row["evidence"] = [excerpts[i] for i in item.evidence if i in excerpts]
        out.append(row)
    return out


@app.get("/persona")
def persona() -> dict:
    """The Persona Model, with the messages that support each item written out.

    This is the one place where message text leaves the data folder: the person
    looking at their own Persona Model has to see what each claim rests on.
    """
    model = load_persona(data_root() / "analysis")
    split = load_split(data_root() / "split")
    if model is None or split is None:
        return {"available": False}

    wanted = {message_id for item in model.items() for message_id in item.evidence}
    excerpts = _excerpts(wanted, split)

    def with_excerpts(items: list) -> list[dict]:
        return _with_excerpts(items, excerpts)

    return {
        "available": True,
        "subject": model.subject,
        "generated_by": model.generated_by,
        "messages_analyzed": model.messages_analyzed,
        "sections": {
            "knowledge": with_excerpts(model.knowledge),
            "style": with_excerpts(model.style),
            "preferences": with_excerpts(model.preferences),
            "decision_patterns": with_excerpts(model.decision_patterns),
        },
    }


@app.get("/psychometrics")
def psychometrics() -> dict:
    """The psychometric profile, with the messages behind each estimate. For people to read:
    the twin never sees it (PLAN.md 3.3)."""
    profile = load_profile(data_root() / "analysis")
    split = load_split(data_root() / "split")
    if profile is None or split is None:
        return {"available": False}
    wanted = {i for item in [*profile.traits, *profile.situations] for i in item.evidence}
    excerpts = _excerpts(wanted, split)
    return {
        "available": True,
        "generated_by": profile.generated_by,
        "traits": _with_excerpts(profile.traits, excerpts),
        "situations": _with_excerpts(profile.situations, excerpts),
    }


REPLAY_REPORT = "replay_report.json"


def _eval_report(root: Path, kind: str, profile: str | None = None) -> Path | None:
    """The newest replay report of a twin: one run from the page, else one run from the
    command line, else (for the synthetic persona) the one that ships with the repo."""
    candidates = [reports_dir(profile) / REPLAY_REPORT, root / "eval" / REPLAY_REPORT]
    if kind == workspace.DEMO and (profile or workspace.active()) == workspace.DEMO:
        precomputed = Path(os.environ.get("DITTO_PRECOMPUTED_EVAL", "/precomputed-eval"))
        candidates.append(precomputed / REPLAY_REPORT)
    return next((report for report in candidates if report.is_file()), None)


CERTAINTY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _strongest_traits(root: Path, count: int = 2) -> list[dict]:
    """The traits of the psychometric profile that stand out most: high or low, the surest
    first. For the card on the first screen; the whole profile is on the twin's page."""
    profile = load_profile(root / "analysis")
    if profile is None:
        return []
    marked = [t for t in profile.traits if t.level in ("high", "low")]
    marked.sort(key=lambda t: CERTAINTY_ORDER.get(t.certainty, 3))
    return [{"trait": t.trait, "level": t.level} for t in marked[:count]]


# The reports read so far, cleaned (ditto_eval.report), while their file stays the same.
_reports: dict[str, tuple[int, dict]] = {}
_reports_lock = threading.Lock()


def _report_data(report: Path | None) -> dict | None:
    """A replay report as the page shows it: replies that were only a photo or a sticker
    left out of older reports. None if there is none, or it cannot be read."""
    if report is None:
        return None
    from ditto_eval.report import clean  # the eval package needs the twin's, not the other way

    try:
        stamp = report.stat().st_mtime_ns
        with _reports_lock:
            cached = _reports.get(str(report))
            if cached is None or cached[0] != stamp:
                cached = (stamp, clean(json.loads(report.read_text(encoding="utf-8"))))
                _reports[str(report)] = cached
            return cached[1]
    except (OSError, ValueError):
        return None


def _fidelity(report: dict | None) -> dict | None:
    """The last replay test in one line: how often the blind judge preferred the twin to the
    baseline. None before any test."""
    if report is None:
        return None
    judged = report.get("judge") or {}
    pairs = judged.get("pairs") or {}
    for name in ("both", "twin", "lora"):
        tally = pairs.get(f"{name} vs baseline")
        if tally:
            return {
                "engine": name,
                "wins": tally.get(name, 0),
                "losses": tally.get("baseline", 0),
                "ties": tally.get("tie", 0),
            }
    return None


def _card(profile: str, root: Path, kind: str) -> dict:
    """What a twin's card on the first screen shows. Counts and numbers only."""
    normalized = root / "normalized"
    participants = read_participants(normalized)
    report = normalized / REPORT_FILE
    sources = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else {}
    kept = [counts for counts in sources.values() if int(counts.get("kept", 0) or 0) > 0]
    model = load_persona(root / "analysis")
    face_dir = root / "face"
    has_face = (face_dir / "portrait.jpg").is_file() and (face_dir / "face_mesh.json").is_file()
    raw = root / "raw"
    bursts = None
    evaluated = _report_data(_eval_report(root, kind, profile))
    if evaluated is not None:
        bursts = evaluated.get("engines", {}).get("twin", {}).get("measures", {}).get("bursts")
    fingerprint = style.fingerprint(root)
    query = f"?profile={profile}&v={_face_version(face_dir)}"
    built = (root / "normalized" / CONVERSATIONS_FILE).is_file()
    return {
        "id": profile,
        "kind": kind,
        "label": workspace.label(profile) if kind == workspace.OWN else None,
        "name": participants.subject.name if participants else None,
        "messages": sum(int(counts.get("messages", 0) or 0) for counts in kept),
        "sources": len(kept),
        "findings": len(list(model.items())) if model else None,
        "portrait": f"/api/face/portrait.jpg{query}" if has_face else None,
        "mask": f"/api/face/portrait_mask.png{query}"
        if has_face and (face_dir / "portrait_mask.png").is_file()
        else None,
        "bursts": bursts,
        "style": fingerprint["overall"] if fingerprint else None,
        "traits": _strongest_traits(root),
        "fidelity": _fidelity(evaluated),
        "deletable": kind == workspace.OWN
        and workspace.deletable(profile)
        and (workspace.made_by_page(profile) or built or (raw.is_dir() and any(raw.iterdir()))),
        "progress": {
            "data": kind == workspace.DEMO or (raw.is_dir() and any(raw.iterdir())),
            "consent": kind == workspace.DEMO or (root / "consent" / "people.json").is_file(),
            "built": (normalized / CONVERSATIONS_FILE).is_file(),
            "persona": model is not None,
        },
    }


@app.get("/analytics")
def analytics_view() -> dict:
    """Every twin that has been built, its personality in numbers side by side, and what
    stands out across them. Counted from what was built; nothing is estimated here."""
    if os.environ.get("DITTO_DATA_ROOT"):
        entries = [(data_source(), data_root(), data_source())]
    else:
        entries = [(p, workspace.root(p), workspace.kind(p)) for p in all_profiles()]
    twins = []
    for profile, root, kind in entries:
        card = _card(profile, root, kind)
        if not card["progress"]["built"]:
            continue
        # A twin still being prepared is not waited for: its counts show once it is ready.
        try:
            if os.environ.get("DITTO_DATA_ROOT"):
                state = twin_state()
            elif _states.prepare(root, memory_dir(profile)):
                state = _states.get(root, memory_dir(profile))
            else:
                state = None
        except (OSError, ValueError):
            state = None
        fingerprint = style.fingerprint(root)
        twins.append(
            {
                "id": profile,
                "kind": kind,
                "name": card["name"] or card["label"],
                "portrait": card["portrait"],
                "mask": card["mask"],
                "messages": card["messages"],
                "sources": card["sources"],
                "memories": len(state.index.memories) if state else None,
                "corrections": len(state.corrections.all()) if state and state.corrections else 0,
                "personality": analytics.personality(root),
                "persona": analytics.persona_counts(root),
                "style": fingerprint["overall"] if fingerprint else None,
                "fidelity": card["fidelity"],
                "test": analytics.test_summary(_report_data(_eval_report(root, kind, profile))),
            }
        )
    return {"twins": twins, "highlights": analytics.highlights(twins)}


@app.get("/spend")
def spend() -> dict:
    """What the LLM really cost so far, from the tokens each provider reported. Recorded
    since this count was added; what was spent before it is not in it."""
    return ditto_llm.ledger.summary()


@app.get("/profiles")
def profiles() -> dict:
    """Every twin, as the first screen shows them: the synthetic persona and your own."""
    if os.environ.get("DITTO_DATA_ROOT"):
        kind = data_source()
        return {"active": kind, "profiles": [_card(kind, data_root(), kind)]}
    return {
        "active": workspace.active(),
        "profiles": [
            _card(profile, workspace.root(profile), workspace.kind(profile))
            for profile in all_profiles()
        ],
    }


@app.get("/style")
def style_fingerprint() -> dict:
    """How the person writes to each person, measured from their messages. Numbers only."""
    found = style.fingerprint(data_root())
    return {"available": False} if found is None else {"available": True, **found}


_states = StateCache(load_embedder)


def _llm() -> ditto_llm.LLM | None:
    try:
        return ditto_llm.from_env()
    except ditto_llm.LLMError:
        return None


def _state_of(profile: str):
    """The state of the twin named, whichever is shown on the page."""
    root = profile_root(profile)
    if root is None:
        return None
    if os.environ.get("DITTO_DATA_ROOT"):
        return twin_state()
    return _states.get(root, memory_dir(workspace.resolve(profile)))


@app.get("/twin/ready")
def twin_ready() -> dict:
    """Whether the twin shown can answer at once. If not, its memory starts being prepared in
    the background, and the page waits for it here instead of on a request that hangs."""
    return {"ready": _states.prepare(data_root(), memory_dir())}


@app.get("/twin")
def twin(profile: str | None = None) -> dict:
    """Who the twin is, who can talk to it, and whether it can answer right now. The twin
    shown, or the one named (the comparison asks about either side)."""
    state = twin_state() if profile is None else _state_of(profile)
    if state is None:
        return {"available": False}
    llm = _llm()
    return {
        "available": True,
        "subject": state.participants.subject.model_dump(),
        "snapshot": state.snapshot.date().isoformat() if state.snapshot else None,
        "interlocutors": [
            person.model_dump() | {"sources": state.sources.get(person.id, [])}
            for person in state.participants.people
        ],
        "memories": len(state.index.memories),
        "search": "hybrid" if state.index.embedder else "words",
        "can_answer": llm is not None,
        "engine": llm.name if llm else None,
        "lora": lora_engine.NAME if lora_engine.endpoint(profile) else None,
    }


@app.post("/chat")
def chat(request: ChatRequest) -> dict:
    """One turn: the twin's messages, and what explains them."""
    state = twin_state()
    if state is None:
        return {"available": False, "reason": "no_persona"}
    if not request.message.strip():
        return {"available": False, "reason": "empty_message"}
    if request.engine in ("lora", "both") and lora_engine.endpoint() is None:
        return {"available": False, "reason": "no_model_server"}
    llm = _llm() if request.engine != "lora" else None
    if request.engine != "lora" and llm is None:
        return {"available": False, "reason": "no_llm_key"}
    try:
        if request.engine == "lora":
            return lora_engine.answer(state, request)
        if request.engine == "both":
            return pick.answer(state, llm, request)
        return answer(state, llm, request)
    except lora_engine.LoraError as error:
        return {"available": False, "reason": "model_server_error", "detail": str(error)}
    except ditto_llm.LLMError as error:
        return {"available": False, "reason": "llm_error", "detail": str(error)}


MAX_TASK_CHARS = 2000


@app.post("/write")
def write_piece(request: WriteRequest) -> dict:
    """A whole piece (email, message, note) written as the person would. Basic engine only:
    the LoRA learned from dialogs, not from emails or notes."""
    state = twin_state()
    if state is None:
        return {"available": False, "reason": "no_persona"}
    task = request.task.strip()
    if not task:
        return {"available": False, "reason": "empty_message"}
    llm = _llm()
    if llm is None:
        return {"available": False, "reason": "no_llm_key"}
    try:
        return write(state, llm, request.model_copy(update={"task": task[:MAX_TASK_CHARS]}))
    except ditto_llm.LLMError as error:
        return {"available": False, "reason": "llm_error", "detail": str(error)}


class CompareRequest(BaseModel):
    message: str
    mode: Literal["chat", "decision"] = "decision"
    interlocutor: str | None = None  # only against the baseline: one twin's person
    left: str  # a twin
    right: str  # another twin, or "baseline"


@app.post("/profiles/{profile}/forget")
def forget_profile(profile: str) -> dict:
    """What the twin API keeps of a twin the builder has just deleted: its memory index, its
    corrections and its replay tests. The page asks for this right after the builder."""
    if not workspace.is_profile_id(profile):
        return {"forgotten": False}
    # Only once the builder has deleted the twin; the first one is emptied, not deleted, so
    # for it the folder must be there and empty.
    folder = workspace.own_root(profile)
    if profile == workspace.subject():
        if folder.is_dir() and any(folder.iterdir()):
            return {"forgotten": False}
    elif folder.is_dir():
        return {"forgotten": False}
    for folder in (
        Path(os.environ.get("DITTO_MEMORY", "/memory")) / profile,
        Path(os.environ.get("DITTO_REPORTS", "/reports")) / profile,
    ):
        shutil.rmtree(folder, ignore_errors=True)
    _states.forget(workspace.own_root(profile))
    return {"forgotten": True}


class CorrectionRequest(BaseModel):
    interlocutor: str | None = None
    mode: Literal["chat", "decision"] = "chat"
    message: str  # what the twin was answering
    answer: list[str] = []  # what the twin said
    corrected: str  # what the person would have said, one message per line


@app.post("/corrections")
def add_correction(request: CorrectionRequest) -> dict:
    """Keep how the person would really have answered. From then on the twin is shown it
    first, when a message like that one comes."""
    state = twin_state()
    if state is None or state.corrections is None:
        return {"available": False, "reason": "no_persona"}
    lines = [line.strip() for line in request.corrected.splitlines() if line.strip()]
    if not lines or not request.message.strip():
        return {"available": False, "reason": "empty_message"}
    known = request.interlocutor in state.interlocutors
    try:
        item = state.corrections.add(
            request.interlocutor if known else None,
            request.mode,
            request.message,
            request.answer,
            lines,
        )
    except OSError:
        return {"available": False, "reason": "cannot_save"}
    return {"available": True, "id": item["id"], "count": len(state.corrections.all())}


@app.get("/corrections")
def list_corrections() -> dict:
    """The corrections of the twin shown, newest first. They are the person's own words."""
    state = twin_state()
    if state is None or state.corrections is None:
        return {"available": False}
    items = state.corrections.all()
    return {
        "available": True,
        "items": [
            {
                "id": item["id"],
                "created": item["created"],
                "name": state.participants.name(item["interlocutor"])
                if item.get("interlocutor")
                else None,
                "message": item["message"],
                "corrected": item["corrected"],
            }
            for item in reversed(items)
        ],
    }


@app.delete("/corrections/{item_id}")
def delete_correction(item_id: str) -> dict:
    state = twin_state()
    if state is None or state.corrections is None:
        return {"deleted": False}
    try:
        return {"deleted": state.corrections.delete(item_id)}
    except OSError:
        return {"deleted": False}


@app.post("/compare")
def compare(request: CompareRequest) -> dict:
    """The same message to two twins, or to a twin and the baseline, side by side.
    Two calls to the LLM."""
    if not request.message.strip():
        return {"available": False, "reason": "empty_message"}
    llm = _llm()
    if llm is None:
        return {"available": False, "reason": "no_llm_key"}

    left = _state_of(request.left)
    if left is None:
        return {"available": False, "reason": "no_persona"}
    if request.right == request.left:
        return {"available": False, "reason": "same_twin"}
    against_baseline = request.right == "baseline"
    # Someone the twin knows, against the baseline only: two twins share no one.
    known = against_baseline and request.interlocutor in left.interlocutors
    chat = ChatRequest(
        interlocutor=request.interlocutor if known else None,
        mode=request.mode,
        message=request.message[:MAX_TASK_CHARS],
    )
    try:
        answers = [
            {
                "who": request.left,
                "name": left.name,
                "messages": answer(left, llm, chat)["messages"],
            }
        ]
        if against_baseline:
            answers.append(
                {"who": "baseline", "name": left.name, "messages": baseline(left.name, llm, chat)}
            )
        else:
            right = _state_of(request.right)
            if right is None:
                return {"available": False, "reason": "no_persona"}
            answers.append(
                {
                    "who": request.right,
                    "name": right.name,
                    "messages": answer(right, llm, chat)["messages"],
                }
            )
    except ditto_llm.LLMError as error:
        return {"available": False, "reason": "llm_error", "detail": str(error)}
    return {"available": True, "engine": llm.name, "answers": answers}


def _face_version(face_dir: Path) -> int:
    """Changes whenever the portrait does (another photo was chosen), so its address does too
    and the page shows the new one at once."""
    try:
        return (face_dir / "portrait.jpg").stat().st_mtime_ns
    except OSError:
        return 0


@app.get("/face")
def face() -> dict:
    """The points of the person's face, for the 3D face beside the chat."""
    mesh = data_root() / "face" / "face_mesh.json"
    if not mesh.is_file() or not (data_root() / "face" / "portrait.jpg").is_file():
        return {"available": False}
    points = json.loads(mesh.read_text(encoding="utf-8"))
    # Each twin's picture has its own address: the same one for all would let the browser
    # show the last twin's face after a switch. A new choice of photo changes it too.
    shown = _profile()
    version = _face_version(data_root() / "face")
    query = f"?profile={shown}&v={version}" if shown else f"?v={version}"
    found = {"available": True, "portrait": f"/api/face/portrait.jpg{query}", **points}
    if (data_root() / "face" / "portrait_mask.png").is_file():
        found["mask"] = f"/api/face/portrait_mask.png{query}"
    return found


@app.get("/face/portrait.jpg", response_model=None)
def face_portrait(profile: str | None = None) -> FileResponse | Response:
    """The portrait of the twin shown, or of the one named (for the cards of the first screen)."""
    root = profile_root(profile)
    portrait = root / "face" / "portrait.jpg" if root else None
    if portrait is None or not portrait.is_file():
        return Response(status_code=404)
    # The portrait is the person's own; it is served only to the page, never cached elsewhere.
    return FileResponse(portrait, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/face/portrait_mask.png", response_model=None)
def face_mask(profile: str | None = None) -> FileResponse | Response:
    """Which pixels of the portrait are the person, so the page can leave out the wall behind."""
    root = profile_root(profile)
    mask = root / "face" / "portrait_mask.png" if root else None
    if mask is None or not mask.is_file():
        return Response(status_code=404)
    return FileResponse(mask, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/eval")
def evaluation() -> dict:
    """The last replay test: numbers per engine, and the cases side by side.

    The report of the synthetic persona ships with the repo, so a clean clone can show it.
    """
    report = _report_data(_eval_report(data_root(), data_source(), _profile()))
    if report is None:
        return {"available": False}
    return {"available": True, **report}


def _profile() -> str | None:
    return None if os.environ.get("DITTO_DATA_ROOT") else workspace.active()


MAX_EVAL_CASES = 200


@app.get("/eval/estimate")
def eval_estimate(judge: bool = True, limit: int | None = None) -> dict:
    """What a replay test of the twin shown would take and cost, before anyone starts it."""
    from ditto_eval import replay

    state = twin_state()
    if state is None:
        return {"available": False, "reason": "no_persona"}
    llm = _llm()
    found = replay.estimate(data_root(), state, llm.name if llm else None, judge, limit)
    return {
        "available": True,
        "profile": _profile() or data_source(),
        "llm": llm is not None,
        "can_run": llm is not None and found["cases"] > 0,
        **found,
    }


class EvalRunRequest(BaseModel):
    judge: bool = True
    limit: int | None = None


@app.post("/eval/run", response_model=None)
def eval_run(request: EvalRunRequest) -> dict | Response:
    """Start the replay test of the twin shown, in the background. It costs money: a person
    starts it from the page, after the estimate. One run at a time."""
    state = twin_state()
    if state is None:
        return {"available": False, "reason": "no_persona"}
    llm = _llm()
    if llm is None:
        return {"available": False, "reason": "no_llm_key"}
    from ditto_eval import replay

    if not replay.build_cases(data_root()):
        return {"available": False, "reason": "no_cases"}
    limit = None if request.limit is None else max(1, min(request.limit, MAX_EVAL_CASES))
    profile = _profile() or data_source()
    started = eval_jobs.start(
        profile, data_root(), reports_dir(_profile()), state, llm, request.judge, limit
    )
    if not started:
        return Response(status_code=409, content="A replay test is already running.")
    return {"available": True, **eval_jobs.status()}


@app.get("/eval/status")
def eval_status() -> dict:
    """Whether a replay test is running, for which twin, and how far it has come."""
    return eval_jobs.status()
