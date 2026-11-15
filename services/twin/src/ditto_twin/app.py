"""Twin API. For now it reports its health and what the ingest step produced."""

import json
import os
from pathlib import Path

from fastapi import FastAPI

from ditto_schema import SCHEMA_VERSION, load_split
from ditto_schema.io import CONVERSATIONS_FILE, REPORT_FILE

from . import __version__

app = FastAPI(title="Ditto twin API", version=__version__)


def data_root() -> Path:
    return Path(os.environ.get("DITTO_DATA_ROOT", "/data"))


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
    if not report.is_file() or not conversations.is_file():
        return {"available": False}

    with conversations.open(encoding="utf-8") as lines:
        first = lines.readline()
    split = load_split(data_root() / "split")
    train, held_out = split.counts() if split else (0, 0)
    return {
        "available": True,
        "subject": json.loads(first)["subject"] if first.strip() else None,
        "sources": json.loads(report.read_text(encoding="utf-8")),
        "split": {"defined": split is not None, "train": train, "held_out": held_out},
    }
