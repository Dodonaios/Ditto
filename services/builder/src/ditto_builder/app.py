"""Builder API: build a twin from the page, step by step (behind /api/build on the web).

    GET  /info       which workspace, what is in it, whether the analysis can run
    POST /upload     exports into raw/ (own data only)
    GET  /people     everyone found in the exports, with the consent list filled in
    POST /people     save the consent list
    POST /run        the free steps: ingest, split, dataset, face
    GET  /estimate   what the analysis would cost, before it runs
    POST /analyze    the analysis (calls the LLM, costs money)
    GET  /status     the current or last job
    GET  /workspace  which twin the page shows, and whether it has any data
    POST /workspace  switch to another twin: the synthetic persona or one of your own
    POST /profiles   make a new, empty twin of your own, and show it
    POST /profiles/{id}/forget  delete one of your twins (the Docker volume only)
    POST /own/forget delete the twin of your own that is shown (as before profiles)
    GET  /face/choices          the portraits of the person to choose from (numbers only)
    GET  /face/choices/{n}.jpg  one of them, to show
    POST /face/choose           make one of them the portrait: profile photo and 3D face
    POST /face/run              the face step alone, to find them for an older twin

It listens only inside the compose network; the web server forwards to it.
"""

import hashlib
import tempfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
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
        "profile": active_workspace.active(),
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
            except Exception as error:  # noqa: BLE001
                # One file that cannot be read is a ✗ on that file, never an error for the whole
                # upload. Only our own reasons are shown: a library's message could quote the file.
                reason = str(error) if isinstance(error, uploads.UploadError) else "δεν διαβάστηκε"
                results.append({"name": name, "ok": False, "reason": reason})
    return {"results": results, "raw": uploads.inventory(space.raw)}


def _own_twins() -> list[str]:
    """Every twin of the person's own: the first one, and those made on the page."""
    return sorted({active_workspace.subject(), *active_workspace.profiles()})


def _twin_name(profile: str) -> str:
    from ditto_schema.io import read_participants

    root = active_workspace.own_root(profile)
    participants = read_participants(root / "normalized")
    if participants is not None:
        return participants.subject.name
    return active_workspace.label(profile) or "Το δικό μου twin"


@app.get("/files")
def files() -> dict:
    """What was uploaded to each twin of the person's own, newest first. The synthetic
    persona's exports come from the repo and are not listed."""
    twins, rows = [], []
    for profile in _own_twins():
        raw = active_workspace.own_root(profile) / "raw"
        found = uploads.listing(raw) if raw.is_dir() else []
        if found or active_workspace.made_by_page(profile):
            twins.append({"id": profile, "name": _twin_name(profile)})
        rows += [{"twin": profile, **row} for row in found]
    rows.sort(key=lambda row: row["modified"], reverse=True)
    return {"twins": twins, "files": rows}


class DeleteFileRequest(BaseModel):
    twin: str
    kind: str
    name: str
    confirm: bool = False


@app.post("/files/delete")
def delete_file(request: DeleteFileRequest) -> dict:
    """Delete one upload of a twin, then build that twin's free steps again, so what came from
    it leaves the twin's data and memory. The Persona Model keeps it until it is analysed again."""
    if not request.confirm:
        raise HTTPException(400, "Χρειάζεται επιβεβαίωση.")
    if not active_workspace.is_profile_id(request.twin) or request.twin not in _own_twins():
        raise HTTPException(400, "Αυτό το twin δεν έχει αρχεία εδώ.")
    if jobs.status()["running"]:
        raise HTTPException(409, "Περίμενε να τελειώσει το χτίσιμο.")
    root = active_workspace.own_root(request.twin)
    try:
        uploads.remove(root / "raw", request.kind, request.name)
    except uploads.UploadError as error:
        raise HTTPException(404, str(error)) from error
    rebuilding = False
    if (root / "consent" / PEOPLE_FILE).is_file():
        space = workspace.Workspace(active_workspace.OWN, root, None)
        rebuilding = jobs.start(list(FREE_STEPS), space.root)
    return {"deleted": True, "rebuilding": rebuilding}


class NoteRequest(BaseModel):
    title: str = ""
    text: str


@app.post("/notes")
def add_note(request: NoteRequest) -> dict:
    """Pasted notes, kept as a note of the twin shown, like an uploaded .txt."""
    space = workspace.current()
    if not space.can_upload:
        raise HTTPException(403, "Σημειώσεις μόνο σε δικό σου twin.")
    try:
        done = uploads.save_note(space.raw, request.title, request.text)
    except uploads.UploadError as error:
        raise HTTPException(400, str(error)) from error
    return {"result": {"ok": True, **done}, "raw": uploads.inventory(space.raw)}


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


def _example_guard() -> None:
    """An example twin comes ready with the repo: it is shown, never built or changed here."""
    if workspace.current().mode == workspace.EXAMPLE:
        raise HTTPException(409, "Το παράδειγμα έρχεται έτοιμο: δεν ξαναχτίζεται από εδώ.")


def _start(names: list[str]) -> dict:
    _example_guard()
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

    def usd(found: dict) -> float | None:
        cost = (
            ditto_llm.cost_usd(name, found["input_tokens"], found["output_tokens"])
            if name
            else None
        )
        return None if cost is None else round(cost, 4)

    profile = counts.pop("psychometrics")
    return {
        **counts,
        "llm": name,
        "usd": usd(counts),
        "psychometrics": {**profile, "usd": usd(profile)},
    }


@app.post("/analyze")
def analyze() -> dict:
    if _llm_name() is None:
        raise HTTPException(409, "Δεν υπάρχει κλειδί LLM στο .env.")
    return _start(["analyze"])


@app.post("/psychometrics")
def psychometrics() -> dict:
    """Only the psychometric profile, for a twin whose Persona Model was built before it."""
    if _llm_name() is None:
        raise HTTPException(409, "Δεν υπάρχει κλειδί LLM στο .env.")
    return _start(["psychometrics"])


@app.get("/status")
def status() -> dict:
    return jobs.status()


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


@app.get("/face/choices")
def face_choices() -> dict:
    """The portraits of the person kept by the face step, the best first, and which one is
    the portrait now. Numbers only: the pictures come one by one, from the next address."""
    from ditto_face import pipeline

    out = workspace.current().work / "face"
    found = pipeline.choices(out)
    current = _digest(out / pipeline.PORTRAIT_FILE)
    raw = workspace.current().work / "raw"
    shown = []
    for choice in found:
        picture = choice / pipeline.PORTRAIT_FILE
        chosen = current is not None and _digest(picture) == current
        shown.append(
            {"number": int(choice.name), "chosen": chosen, "version": picture.stat().st_mtime_ns}
        )
    return {
        "choices": shown,
        # An older twin has a portrait but none kept to choose from: the face step finds them.
        "can_search": raw.is_dir() and any(raw.iterdir()),
        "running": jobs.status()["running"],
    }


@app.get("/face/choices/{number}.jpg", response_model=None)
def face_choice(number: int) -> FileResponse | Response:
    """One kept portrait, to show among the choices. It is the person's own, on their own
    computer, and never cached elsewhere."""
    from ditto_face import pipeline

    out = workspace.current().work / "face"
    found = {choice.name: choice for choice in pipeline.choices(out)}
    choice = found.get(str(number))
    if choice is None:
        return Response(status_code=404)
    picture = choice / pipeline.PORTRAIT_FILE
    return FileResponse(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


class ChoiceRequest(BaseModel):
    number: int


@app.post("/face/choose")
def face_choose(request: ChoiceRequest) -> dict:
    """Make one kept portrait the portrait: the profile photo and the 3D face are the same
    picture. Kept when the twin is built again, as long as that photo is still there."""
    from ditto_face import pipeline

    _example_guard()
    if jobs.status()["running"]:
        raise HTTPException(409, "Περίμενε να τελειώσει το χτίσιμο.")
    if not pipeline.choose_portrait(workspace.current().work / "face", request.number):
        raise HTTPException(404, "Δεν υπάρχει αυτή η φωτογραφία.")
    return face_choices()


@app.post("/face/run")
def face_run() -> dict:
    """The face step alone: finds the portraits to choose from for a twin built before."""
    space = workspace.current()
    raw = space.work / "raw"
    if space.mode != active_workspace.DEMO and not (raw.is_dir() and any(raw.iterdir())):
        raise HTTPException(409, "Δεν υπάρχουν φωτογραφίες σε αυτό το twin.")
    return _start(["face"])


def _has_data(profile: str) -> bool:
    if profile == active_workspace.DEMO:
        return True
    own = active_workspace.own_root(profile)
    raw = own / "raw"
    uploaded = raw.is_dir() and any(raw.iterdir())
    return uploaded or (own / "normalized" / CONVERSATIONS_FILE).is_file()


@app.get("/workspace")
def get_workspace() -> dict:
    shown = active_workspace.active()
    return {
        "active": shown,
        "kind": active_workspace.kind(shown),
        "has_data": _has_data(shown),
        # As before profiles: whether your first twin has any data.
        "own_has_data": _has_data(active_workspace.subject()),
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


class ProfileRequest(BaseModel):
    label: str = ""


@app.post("/profiles")
def make_profile(request: ProfileRequest) -> dict:
    """A new, empty twin of your own; the page shows it at once, at step 0."""
    if jobs.status()["running"]:
        raise HTTPException(409, "Περίμενε να τελειώσει το χτίσιμο.")
    profile = workspace.create_profile(request.label)
    active_workspace.set_active(profile)
    return get_workspace()


class ForgetRequest(BaseModel):
    confirm: bool = False


def _forget(profile: str, request: ForgetRequest) -> dict:
    if not request.confirm:
        raise HTTPException(400, "Χρειάζεται επιβεβαίωση.")
    if not active_workspace.is_profile_id(profile):
        raise HTTPException(400, "Αυτό το twin δεν σβήνεται από εδώ.")
    if not active_workspace.deletable(profile):
        raise HTTPException(403, "Το πρώτο σου twin είναι ο φάκελός σου: σβήσ' το από εκεί.")
    if jobs.status()["running"]:
        raise HTTPException(409, "Περίμενε να τελειώσει το χτίσιμο.")
    shown = active_workspace.active()
    workspace.forget_profile(profile)
    if shown == profile and not active_workspace.exists(profile):
        active_workspace.set_active(active_workspace.DEMO)
    return get_workspace()


@app.post("/profiles/{profile}/forget")
def forget_profile(profile: str, request: ForgetRequest) -> dict:
    """Delete one of your twins. In a DATA_DIR folder only one the page made."""
    return _forget(profile, request)


@app.post("/own/forget")
def forget(request: ForgetRequest) -> dict:
    """Delete the twin of your own that is shown, or your first one while the demo is shown."""
    shown = active_workspace.active()
    return _forget(shown if shown != active_workspace.DEMO else active_workspace.subject(), request)
