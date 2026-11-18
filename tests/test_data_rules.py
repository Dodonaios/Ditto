"""The data rules of PLAN.md section 8, checked mechanically."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def load_guard():
    spec = importlib.util.spec_from_file_location(
        "check_forbidden_files", REPO / "scripts" / "check_forbidden_files.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


guard = load_guard()


def is_ignored(path: str) -> bool:
    result = subprocess.run(["git", "check-ignore", "--quiet", path], cwd=REPO)
    return result.returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        "data/subject_01/raw/chat.txt",
        "models/lora/adapter_model.safetensors",
        "services/train/out/model.gguf",
        "weights.pth",
        "dataset.parquet",
        "mind_snapshot.json",
        "behavior_architecture.md",
        ".env",
        ".env.local",
        ".env.production",
        ".claude/settings.local.json",
        "anywhere/analysis/psychometrics.json",
        "anywhere/eval/replay_report.json",
        "anywhere/memory/corrections.jsonl",
        "anywhere/face/portrait.jpg",
        "anywhere/normalized/messages.jsonl",
        "anywhere/consent/people.json",
    ],
)
def test_gitignore_covers_data_models_and_keys(path):
    assert is_ignored(path)


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        "tests/fixtures/whatsapp/chat.txt",
        "services/ingest/Dockerfile",
        "demo/persona/analysis/mind_snapshot.json",
        "demo/persona/analysis/behavior_architecture.md",
        "demo/persona/analysis/psychometrics.json",
        "demo/persona/eval/replay_report.json",
        "demo/persona/consent/people.json",
    ],
)
def test_gitignore_keeps_normal_files(path):
    assert not is_ignored(path)


@pytest.mark.parametrize(
    "path",
    [
        "data/anything.txt",
        "services/x/models/a.txt",
        ".env",
        ".env.production",
        "sub/.env.local",
        "mind_snapshot.json",
        "demo/mind_snapshot.json",
        "demo/persona/raw/mind_snapshot.json",
        ".claude/settings.local.json",
        "out/adapter.safetensors",
        "x.GGUF",
        "twin-abc123/analysis/psychometrics.json",
        "somewhere/eval/replay_report.json",
        "memory/corrections.jsonl",
        "face/portrait.jpg",
        "normalized/conversations.jsonl",
        "consent/people.json",
    ],
)
def test_guard_rejects_forbidden_paths(path):
    assert guard.forbidden_reason(path) is not None


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        "tests/fixtures/whatsapp/chat.txt",
        "shared/schema/pyproject.toml",
        "demo/persona/analysis/mind_snapshot.json",
    ],
)
def test_guard_accepts_normal_paths(path):
    assert guard.forbidden_reason(path) is None


def test_guard_finds_secrets_without_echoing_them():
    # Built at runtime so this file does not itself look like it holds a key.
    fake_token = "hf_" + "a1B2" * 10
    text = f"first line\nHF_TOKEN={fake_token}\n"

    assert guard.find_secrets(text) == [(2, "Hugging Face token")]


def test_guard_ignores_empty_keys():
    text = (REPO / ".env.example").read_text(encoding="utf-8")

    assert guard.find_secrets(text) == []


def test_nothing_forbidden_is_tracked():
    assert guard.main() == 0
