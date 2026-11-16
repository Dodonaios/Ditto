"""Where the builder reads and writes.

There is one workspace, and it is the one the twin shows:

- **demo** (no DATA_DIR): the synthetic persona. Its raw exports and consent list
  come from the repo, read-only; everything built goes to `.demo-out`. Nothing
  can be uploaded, because real data must never land inside the repo folder.
- **own** (DATA_DIR set): the person's own folder, outside the repo. Exports are
  uploaded into its `raw/`, and the consent list is written to its `consent/`.

The pipeline steps expect one data root with fixed folder names. For the
synthetic persona its raw exports (small, invented) are copied into the
workspace before each build, so the data root is the workspace in both modes.
"""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

# Folders the steps read or write under a data root.
FOLDERS = ("raw", "consent", "normalized", "split", "analysis", "datasets", "face")


@dataclass(frozen=True)
class Workspace:
    mode: str  # "demo" or "own"
    work: Path  # the data root: everything built is written here
    demo: Path | None  # the synthetic persona in the repo (raw/, consent/), read-only

    @property
    def can_upload(self) -> bool:
        return self.mode == "own"

    @property
    def raw(self) -> Path:
        """Where the exports are read from: the repo for the demo, the own folder otherwise."""
        return self.demo / "raw" if self.demo is not None else self.work / "raw"

    @property
    def demo_consent(self) -> Path | None:
        return self.demo / "consent" if self.demo is not None else None

    def root(self) -> Path:
        """The data root, ready for a build. Called only by a job, never while one runs."""
        for name in FOLDERS:
            (self.work / name).mkdir(parents=True, exist_ok=True)
        if self.demo is not None:
            shutil.rmtree(self.work / "raw")
            shutil.copytree(self.demo / "raw", self.work / "raw")
        return self.work


def current() -> Workspace:
    work = Path(os.environ.get("DITTO_BUILD_WORK", "/work"))
    if os.environ.get("DITTO_DATA_SOURCE"):
        return Workspace("own", work, None)
    return Workspace("demo", work, Path(os.environ.get("DITTO_BUILD_DEMO", "/demo")))
