"""Which data the page shows: the synthetic persona, or the person's own.

The choice is one small file in a folder that the twin API and the builder share, so the
page can switch between them without restarting anything. Without the file, the default is
the person's own data when DATA_DIR is set, and the synthetic persona otherwise.
"""

import os
from pathlib import Path

DEMO = "demo"
OWN = "own"
ACTIVE_FILE = "active"


def state_dir() -> Path:
    return Path(os.environ.get("DITTO_STATE", "/state"))


def default() -> str:
    return OWN if os.environ.get("DITTO_OWN_IS_FOLDER") else DEMO


def active() -> str:
    try:
        value = (state_dir() / ACTIVE_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return default()
    return value if value in (DEMO, OWN) else default()


def set_active(value: str) -> None:
    if value not in (DEMO, OWN):
        raise ValueError(f"unknown workspace: {value!r}")
    folder = state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ACTIVE_FILE).write_text(value + "\n", encoding="utf-8")


def subject() -> str:
    return os.environ.get("SUBJECT_ID", "").strip() or "subject_01"


def demo_root() -> Path:
    """Where the synthetic persona's data is built: the repo's .demo-out."""
    return Path(os.environ.get("DITTO_DEMO_ROOT", "/demo-root"))


def own_root() -> Path:
    """The person's own data: DATA_DIR when it is set, otherwise a Docker volume. Never the repo."""
    return Path(os.environ.get("DITTO_OWN_ROOT", "/own-root")) / subject()


def root(which: str | None = None) -> Path:
    return own_root() if (which or active()) == OWN else demo_root()
