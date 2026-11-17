"""Twin API: health, the footprint, the Persona Model, the twin itself, and its face."""

import json
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.responses import FileResponse

import ditto_llm
from ditto_schema import SCHEMA_VERSION, load_split, workspace
from ditto_schema.io import CONVERSATIONS_FILE, REPORT_FILE, read_conversations, read_messages
from ditto_schema.persona import load_persona
from ditto_schema.protocol import message_text

from . import __version__, lora_engine, pick
from .engine import ChatRequest, StateCache, WriteRequest, answer, write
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


def warm_up() -> None:
    """Load the twin of the data shown now, then of the other side, so that switching between
    the synthetic persona and your own data on the page waits for nothing."""
    if os.environ.get("DITTO_DATA_ROOT"):
        twin_state()
        return
    shown = workspace.active()
    for which in (shown, workspace.OWN if shown == workspace.DEMO else workspace.DEMO):
        try:
            _states.get(workspace.root(which), memory_dir(which))
        except (OSError, ValueError):
            continue  # a side that cannot load yet is tried again on its first use


def data_source() -> str:
    """Whose data this is: "own" (your own) or "demo" (the synthetic persona)."""
    if os.environ.get("DITTO_DATA_ROOT"):
        return workspace.OWN if os.environ.get("DITTO_DATA_SOURCE") else workspace.DEMO
    return workspace.active()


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
    if not report.is_file() or not conversations.is_file():
        return {"available": False, "data_source": source}

    with conversations.open(encoding="utf-8") as lines:
        first = lines.readline()
    split = load_split(data_root() / "split")
    train, held_out = split.counts() if split else (0, 0)
    return {
        "available": True,
        "data_source": source,
        "subject": json.loads(first)["subject"] if first.strip() else None,
        "sources": json.loads(report.read_text(encoding="utf-8")),
        "split": {"defined": split is not None, "train": train, "held_out": held_out},
    }


EXCERPT_CHARS = 400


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
    normalized = data_root() / "normalized"
    conversations = {c.conversation_id: c for c in read_conversations(normalized)}
    excerpts: dict[str, dict] = {}
    for message in read_messages(normalized):
        # Evidence comes from the train part only; anything else is not shown.
        if message.id in wanted and split.in_train(message.conversation_id, message.sequence):
            conversation = conversations[message.conversation_id]
            text = message_text(message)
            excerpts[message.id] = {
                "id": message.id,
                "source": conversation.source,
                "title": conversation.title,
                "author": message.author,
                "is_subject": message.is_subject,
                "timestamp": message.timestamp.isoformat(),
                "text": text[:EXCERPT_CHARS] + ("…" if len(text) > EXCERPT_CHARS else ""),
            }

    def with_excerpts(items: list) -> list[dict]:
        out = []
        for item in items:
            row = item.model_dump()
            row["evidence"] = [excerpts[i] for i in item.evidence if i in excerpts]
            out.append(row)
        return out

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


_states = StateCache(load_embedder)


def _llm() -> ditto_llm.LLM | None:
    try:
        return ditto_llm.from_env()
    except ditto_llm.LLMError:
        return None


@app.get("/twin")
def twin() -> dict:
    """Who the twin is, who can talk to it, and whether it can answer right now."""
    state = twin_state()
    if state is None:
        return {"available": False}
    llm = _llm()
    return {
        "available": True,
        "subject": state.participants.subject.model_dump(),
        "snapshot": state.snapshot.date().isoformat() if state.snapshot else None,
        "interlocutors": [person.model_dump() for person in state.participants.people],
        "memories": len(state.index.memories),
        "search": "hybrid" if state.index.embedder else "words",
        "can_answer": llm is not None,
        "engine": llm.name if llm else None,
        "lora": lora_engine.NAME if lora_engine.endpoint() else None,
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


@app.get("/face")
def face() -> dict:
    """The points of the person's face, for the 3D face beside the chat."""
    mesh = data_root() / "face" / "face_mesh.json"
    if not mesh.is_file() or not (data_root() / "face" / "portrait.jpg").is_file():
        return {"available": False}
    points = json.loads(mesh.read_text(encoding="utf-8"))
    found = {"available": True, "portrait": "/api/face/portrait.jpg", **points}
    if (data_root() / "face" / "portrait_mask.png").is_file():
        found["mask"] = "/api/face/portrait_mask.png"
    return found


@app.get("/face/portrait.jpg", response_model=None)
def face_portrait() -> FileResponse | Response:
    portrait = data_root() / "face" / "portrait.jpg"
    if not portrait.is_file():
        return Response(status_code=404)
    # The portrait is the person's own; it is served only to the page, never cached elsewhere.
    return FileResponse(portrait, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/face/portrait_mask.png", response_model=None)
def face_mask() -> FileResponse | Response:
    """Which pixels of the portrait are the person, so the page can leave out the wall behind."""
    mask = data_root() / "face" / "portrait_mask.png"
    if not mask.is_file():
        return Response(status_code=404)
    return FileResponse(mask, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/eval")
def evaluation() -> dict:
    """The last replay test: numbers per engine, and the cases side by side.

    The report of the synthetic persona ships with the repo, so a clean clone can show it.
    """
    report = data_root() / "eval" / "replay_report.json"
    if not report.is_file() and data_source() == workspace.DEMO:
        report = Path(os.environ.get("DITTO_PRECOMPUTED_EVAL", "/precomputed-eval"))
        report = report / "replay_report.json"
    if not report.is_file():
        return {"available": False}
    return {"available": True, **json.loads(report.read_text(encoding="utf-8"))}
