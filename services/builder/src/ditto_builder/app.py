"""Builder API: build a twin from the page, step by step (behind /api/build on the web).

    GET  /info       which workspace, what is in it, whether the analysis can run
    POST /upload     exports into raw/ (own data only)
    GET  /people     everyone found in the exports, with the consent list filled in
    POST /people     save the consent list
    POST /run        the free steps: ingest, split, dataset, face
    GET  /estimate   what the analysis would cost, before it runs
    POST /analyze    the analysis (calls the LLM, costs money)
    GET  /status     the current or last job
    GET  /workspace  which data the page shows, and whether you have any of your own
    POST /workspace  switch between the synthetic persona and your own data
    POST /own/forget delete all your own data (the Docker volume only)

It listens only inside the compose network; the web server forwards to it.
"""

import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

import ditto_llm
from ditto_ingest.people import PEOPLE_FILE, People
from ditto_ingest.scan import scan
from ditto_schema import workspace as active_workspace
from ditto_schema.io import CONVERSATIONS_FILE

from . import __version__, consent, uploads, workspace
from .jobs import FREE_STEPS, Jobs

app = FastAPI(title="Ditto builder API", version=__version__)
jobs = Jobs()

MAX_UPLOAD_BYTES = 2 * 1024**3


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "builder", "version": __version__}


def _llm_name() -> str | None:
    try:
        llm = ditto_llm.from_env()
    except ditto_llm.LLMError:
        return None
    return llm.name if llm else None


def _current_people(space: workspace.Workspace) -> People | None:
    for folder in (space.work / "consent", space.demo_consent):
        if folder is not None and (folder / PEOPLE_FILE).is_file():
            return People.model_validate_json((folder / PEOPLE_FILE).read_text(encoding="utf-8"))
    return None


@app.get("/info")
def info() -> dict:
    space = workspace.current()
    return {
        "mode": space.mode,
        "storage": "folder" if workspace.own_is_folder() else "volume",
        "can_upload": space.can_upload,
        "raw": uploads.inventory(space.raw) if space.raw.is_dir() else {},
        "consent_saved": (space.work / "consent" / PEOPLE_FILE).is_file(),
        "built": (space.work / "normalized" / CONVERSATIONS_FILE).is_file(),
        "llm": _llm_name(),
        "kinds": list(uploads.KINDS),
    }


@app.post("/upload")
def upload(files: list[UploadFile] = File(...), kind: str = Form("auto")) -> dict:  # noqa: B008
    space = workspace.current()
    if not space.can_upload:
        raise HTTPException(403, "Ανέβασμα μόνο με δικό σου φάκελο δεδομένων (DATA_DIR στο .env).")
    if jobs.status()["running"]:
        raise HTTPException(409, "Περίμενε να τελειώσει το χτίσιμο.")
    results = []
    for item in files:
        name = uploads.safe_name(item.filename or "upload")
        with tempfile.TemporaryDirectory() as folder:
            temporary = Path(folder) / name
            size = 0
            with temporary.open("wb") as out:
                while chunk := item.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        break
                    out.write(chunk)
            if size > MAX_UPLOAD_BYTES:
                results.append({"name": name, "ok": False, "reason": "πολύ μεγάλο αρχείο"})
                continue
            try:
                done = uploads.place(temporary, name, kind, space.raw)
                results.append({"name": name, "ok": True, **done})
            except (uploads.UploadError, OSError, ValueError) as error:
                reason = str(error) if isinstance(error, uploads.UploadError) else "δεν διαβάστηκε"
                results.append({"name": name, "ok": False, "reason": reason})
    return {"results": results, "raw": uploads.inventory(space.raw)}


@app.get("/people")
def people() -> dict:
    space = workspace.current()
    found = (
        scan(space.raw) if space.raw.is_dir() else {"sources": {}, "suggested": {}, "errors": {}}
    )
    rows = consent.rows_for(found, _current_people(space))
    return {
        "rows": [row.model_dump() | _counts(found, row) for row in rows],
        "errors": found["errors"],
    }


def _counts(found: dict, row: consent.Row) -> dict:
    for item in found["sources"].get(row.source, []):
        if item["alias"] == row.alias:
            return {"messages": item["messages"], "conversations": item["conversations"]}
    return {"messages": 0, "conversations": 0}


class PeopleRequest(BaseModel):
    rows: list[consent.Row]


@app.post("/people")
def save_people(request: PeopleRequest) -> dict:
    space = workspace.current()
    try:
        people_list = consent.build_people(request.rows, _current_people(space))
    except consent.ConsentError as error:
        raise HTTPException(400, str(error)) from error
    folder = space.work / "consent"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / PEOPLE_FILE).write_text(
        people_list.model_dump_json(indent=1) + "\n", encoding="utf-8"
    )
    return {
        "saved": True,
        "people": len(people_list.people),
        "consented": sum(person.consent for person in people_list.people),
    }


def _start(names: list[str]) -> dict:
    space = workspace.current()
    if not jobs.start(names, space.root):
        raise HTTPException(409, "Ήδη τρέχει ένα χτίσιμο.")
    return jobs.status()


@app.post("/run")
def run() -> dict:
    space = workspace.current()
    if not (space.work / "consent" / PEOPLE_FILE).is_file():
        raise HTTPException(409, "Αποθήκευσε πρώτα τη λίστα συναίνεσης.")
    return _start(list(FREE_STEPS))


@app.get("/estimate")
def estimate() -> dict:
    from ditto_analyze import analyzer

    space = workspace.current()
    try:
        counts = analyzer.estimate(space.work)
    except FileNotFoundError as error:
        raise HTTPException(409, "Χτίσε πρώτα τα δωρεάν βήματα.") from error
    name = _llm_name()
    cost = (
        ditto_llm.cost_usd(name, counts["input_tokens"], counts["output_tokens"]) if name else None
    )
    return {**counts, "llm": name, "usd": None if cost is None else round(cost, 4)}


@app.post("/analyze")
def analyze() -> dict:
    if _llm_name() is None:
        raise HTTPException(409, "Δεν υπάρχει κλειδί LLM στο .env.")
    return _start(["analyze"])


@app.get("/status")
def status() -> dict:
    return jobs.status()


def _own_has_data() -> bool:
    own = active_workspace.own_root()
    raw = own / "raw"
    uploaded = raw.is_dir() and any(raw.iterdir())
    return uploaded or (own / "normalized" / CONVERSATIONS_FILE).is_file()


@app.get("/workspace")
def get_workspace() -> dict:
    return {
        "active": active_workspace.active(),
        "own_has_data": _own_has_data(),
        "storage": "folder" if workspace.own_is_folder() else "volume",
    }


class WorkspaceRequest(BaseModel):
    active: str


@app.post("/workspace")
def set_workspace(request: WorkspaceRequest) -> dict:
    if jobs.status()["running"]:
        raise HTTPException(409, "Περίμενε να τελειώσει το χτίσιμο.")
    try:
        active_workspace.set_active(request.active)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    workspace.current().prepare()
    return get_workspace()


class ForgetRequest(BaseModel):
    confirm: bool = False


@app.post("/own/forget")
def forget(request: ForgetRequest) -> dict:
    """Delete all your own data. Only the Docker volume: a DATA_DIR folder is yours to manage."""
    if not request.confirm:
        raise HTTPException(400, "Χρειάζεται επιβεβαίωση.")
    if workspace.own_is_folder():
        raise HTTPException(403, "Τα δεδομένα σου είναι στον φάκελο DATA_DIR: σβήσ' τα από εκεί.")
    if jobs.status()["running"]:
        raise HTTPException(409, "Περίμενε να τελειώσει το χτίσιμο.")
    workspace.forget_own()
    return get_workspace()
