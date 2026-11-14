"""Phase 0 smoke tests: every service imports, starts and reports its mounts."""

import importlib

import pytest
from fastapi.testclient import TestClient

from ditto_schema import SCHEMA_VERSION

PIPELINE_SERVICES = ["ingest", "dataset", "analyze", "train"]


@pytest.mark.parametrize("service", PIPELINE_SERVICES)
def test_check_passes_when_folders_are_mounted(service, tmp_path, monkeypatch, capsys):
    cli = importlib.import_module(f"ditto_{service}.__main__")
    for folder in cli.MOUNTS:
        (tmp_path / folder).mkdir()
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))

    assert cli.main(["check"]) == 0
    assert f"ditto-{service}" in capsys.readouterr().out


@pytest.mark.parametrize("service", PIPELINE_SERVICES)
def test_check_fails_when_a_folder_is_missing(service, tmp_path, monkeypatch, capsys):
    cli = importlib.import_module(f"ditto_{service}.__main__")
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))

    assert cli.main(["check"]) == 1
    assert "MISSING" in capsys.readouterr().out


def test_check_never_lists_folder_contents(tmp_path, monkeypatch, capsys):
    cli = importlib.import_module("ditto_ingest.__main__")
    for folder in cli.MOUNTS:
        (tmp_path / folder).mkdir()
    (tmp_path / "raw" / "private-chat.txt").write_text("secret words", encoding="utf-8")
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))

    cli.main(["check"])
    out = capsys.readouterr().out
    assert "private-chat" not in out
    assert "secret words" not in out


def test_twin_health():
    from ditto_twin.app import app

    response = TestClient(app).get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "twin"
    assert body["schema_version"] == SCHEMA_VERSION
