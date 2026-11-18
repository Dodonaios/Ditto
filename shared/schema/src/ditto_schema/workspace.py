"""Which twin the page shows: the synthetic persona, or one of the person's own.

Each twin is a profile: a folder of its own, with its exports, its consent list and
everything built from them. The synthetic persona is the profile "demo"; the person's
own twins live side by side under their data (a Docker volume, or the DATA_DIR folder),
one folder each, named by a short id.

Which one is shown is one small file in a folder that the twin API and the builder
share, so the page switches between twins without restarting anything. Without the
file: the person's first twin when DATA_DIR is set, the synthetic persona otherwise.
"""

import json
import os
import re
from pathlib import Path

DEMO = "demo"
OWN = "own"  # what the page sent before there were profiles: your first twin
ACTIVE_FILE = "active"
PROFILE_FILE = "profile.json"

# A profile id is also a folder name: lower-case letters, digits, '-' and '_', nothing else.
_PROFILE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def state_dir() -> Path:
    return Path(os.environ.get("DITTO_STATE", "/state"))


def subject() -> str:
    """The id of the person's first twin (SUBJECT_ID), where their data was before profiles."""
    value = os.environ.get("SUBJECT_ID", "").strip()
    return value if is_profile_id(value) else "subject_01"


def is_profile_id(value: str) -> bool:
    """True for a valid id of a twin of the person's own (not the synthetic persona)."""
    return bool(_PROFILE_ID.match(value)) and value not in (DEMO, OWN)


def demo_root() -> Path:
    """Where the synthetic persona's data is built: the repo's .demo-out."""
    return Path(os.environ.get("DITTO_DEMO_ROOT", "/demo-root"))


def own_base() -> Path:
    """The folder of the person's own twins: DATA_DIR when it is set, otherwise a Docker volume."""
    return Path(os.environ.get("DITTO_OWN_ROOT", "/own-root"))


def own_root(profile: str | None = None) -> Path:
    """One twin of the person's own. Never the repo."""
    return own_base() / (profile or subject())


def own_is_folder() -> bool:
    """True when the person's data lives in their own DATA_DIR folder, not in the Docker volume."""
    return bool(os.environ.get("DITTO_OWN_IS_FOLDER"))


def made_by_page(profile: str) -> bool:
    """A twin made with "Νέο twin": a folder the page made, with a name the person gave it."""
    return profile != subject() and (own_root(profile) / PROFILE_FILE).is_file()


def deletable(profile: str) -> bool:
    """Whether the page may delete a twin: any of the person's own in the Docker volume; in a
    DATA_DIR folder only the twins the page made, never the first one, which is theirs."""
    return is_profile_id(profile) and (made_by_page(profile) or not own_is_folder())


def profiles() -> list[str]:
    """The person's own twins, by id: the folders under their data that are profiles."""
    base = own_base()
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and is_profile_id(p.name))


def label(profile: str) -> str | None:
    """The name the person gave a twin when they made it, before its data says whose it is."""
    try:
        found = json.loads((own_root(profile) / PROFILE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = found.get("label") if isinstance(found, dict) else None
    return value.strip() or None if isinstance(value, str) else None


def resolve(value: str) -> str | None:
    """A profile id from what the page or the state file says; None if it names none."""
    value = value.strip()
    if value == DEMO:
        return DEMO
    if value == OWN:
        return subject()
    return value if is_profile_id(value) else None


def exists(profile: str) -> bool:
    return profile == DEMO or profile == subject() or own_root(profile).is_dir()


def default() -> str:
    return subject() if os.environ.get("DITTO_OWN_IS_FOLDER") else DEMO


def active() -> str:
    """The id of the twin the page shows: "demo" or one of the person's own."""
    try:
        value = (state_dir() / ACTIVE_FILE).read_text(encoding="utf-8")
    except OSError:
        return default()
    found = resolve(value)
    return found if found is not None and exists(found) else default()


def set_active(value: str) -> str:
    found = resolve(value)
    if found is None or not exists(found):
        raise ValueError(f"unknown twin: {value!r}")
    folder = state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ACTIVE_FILE).write_text(found + "\n", encoding="utf-8")
    return found


def kind(which: str | None = None) -> str:
    """Whose data a twin is: "demo" (the synthetic persona) or "own" (the person's)."""
    return DEMO if (which or active()) == DEMO else OWN


def root(which: str | None = None) -> Path:
    which = which or active()
    return demo_root() if which == DEMO else own_root(which)
