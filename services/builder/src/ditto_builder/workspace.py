"""Where the builder reads and writes: the twin the page shows (ditto_schema.workspace).

- **demo**: the synthetic persona. Its raw exports and consent list come from the repo,
  read-only, and are copied into its workspace (`.demo-out`) before each build. Nothing can
  be uploaded there.
- **own**: one of your own twins, outside the repo: a folder of its own in a Docker volume,
  or in the DATA_DIR folder when it is set. Exports are uploaded into its `raw/`, the consent
  list goes to its `consent/`.

Either way the pipeline steps get one data root with the usual folder names.
"""

import json
import os
import secrets
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ditto_schema import workspace

# Folders the steps read or write under a data root.
FOLDERS = ("raw", "consent", "normalized", "split", "analysis", "datasets", "face")


@dataclass(frozen=True)
class Workspace:
    mode: str  # "demo", "own", or "example" (read-only)
    work: Path  # the data root: everything built is written here
    demo: Path | None  # the synthetic persona in the repo (raw/, consent/), read-only

    @property
    def can_upload(self) -> bool:
        return self.mode == workspace.OWN

    @property
    def raw(self) -> Path:
        """Where the exports are read from: the repo for the demo, the own folder otherwise."""
        return self.demo / "raw" if self.demo is not None else self.work / "raw"

    @property
    def demo_consent(self) -> Path | None:
        return self.demo / "consent" if self.demo is not None else None

    def prepare(self) -> None:
        """The folders, made once."""
        for name in FOLDERS:
            (self.work / name).mkdir(parents=True, exist_ok=True)

    def root(self) -> Path:
        """The data root, ready for a build. Called only by a job, never while one runs."""
        self.prepare()
        if self.demo is not None:
            shutil.rmtree(self.work / "raw")
            shutil.copytree(self.demo / "raw", self.work / "raw")
        return self.work


def own_is_folder() -> bool:
    """True when your data lives in your own DATA_DIR folder rather than in the Docker volume."""
    return workspace.own_is_folder()


EXAMPLE = "example"  # a ready-made example twin from the repo: shown, never built here


def current() -> Workspace:
    shown = workspace.active()
    if workspace.is_example(shown):
        return Workspace(EXAMPLE, workspace.root(shown), None)
    if shown != workspace.DEMO:
        return Workspace(workspace.OWN, workspace.own_root(shown), None)
    demo = Path(os.environ.get("DITTO_BUILD_DEMO", "/demo"))
    return Workspace(workspace.DEMO, workspace.demo_root(), demo)


MAX_LABEL = 60


def create_profile(label: str) -> str:
    """A new, empty twin of your own, with the name you gave it. Returns its id."""
    name = " ".join(label.split())[:MAX_LABEL] or "Νέο twin"
    while True:
        profile = f"twin-{secrets.token_hex(3)}"
        folder = workspace.own_root(profile)
        if not folder.exists():
            break
    for sub in FOLDERS:
        (folder / sub).mkdir(parents=True, exist_ok=True)
    made = {"label": name, "created": datetime.now(UTC).isoformat(timespec="seconds")}
    (folder / workspace.PROFILE_FILE).write_text(json.dumps(made, ensure_ascii=False), "utf-8")
    return profile


def forget_profile(profile: str) -> None:
    """Delete one of your twins: exports, consent list, everything built from them. In a
    DATA_DIR folder only a twin the page made; the first one there is the person's own."""
    if not workspace.deletable(profile):
        raise ValueError(f"not a twin of your own: {profile!r}")
    folder = workspace.own_root(profile)
    if folder.is_dir():
        shutil.rmtree(folder)
    if profile == workspace.subject():
        folder.mkdir(parents=True, exist_ok=True)  # the first twin is always there, empty
