"""Guard: fail if personal data, models or secrets are tracked by git.

Run from anywhere inside the repo:

    python scripts/check_forbidden_files.py

It looks only at files tracked by git. It reports paths and line numbers,
never file contents, so its output is safe to show in CI logs.
"""

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

MAX_FILE_BYTES = 5 * 1024 * 1024

FORBIDDEN_DIRS = {"data", "models"}
FORBIDDEN_NAMES = {"mind_snapshot.json", "behavior_architecture.md", "settings.local.json"}
# The other files the pipeline writes about a person: their messages, consent list, split,
# profile, replay tests, corrections, memory and face. Only the synthetic persona's may be tracked.
PERSONAL_NAMES = {
    "conversations.jsonl",
    "messages.jsonl",
    "participants.json",
    "people.json",
    "split.json",
    "psychometrics.json",
    "replay_report.json",
    "corrections.jsonl",
    "embeddings.npz",
    "portrait.jpg",
    "portrait_mask.png",
    "face_mesh.json",
}
DEMO_PERSONA = "demo/persona/"
# The ready-made example twins (Maria): invented people too, built and shipped with the repo.
DEMO_EXAMPLES = "demo/examples/"
FORBIDDEN_SUFFIXES = {
    ".safetensors",
    ".gguf",
    ".bin",
    ".pt",
    ".pth",
    ".ckpt",
    ".onnx",
    ".parquet",
    ".arrow",
}

SECRET_PATTERNS = {
    "Hugging Face token": re.compile(r"\bhf_[A-Za-z0-9]{30,}"),
    "API key (sk-...)": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    "API key (sk_...)": re.compile(r"\bsk_[a-f0-9]{40,}"),
    "RunPod API key": re.compile(r"\brpa_[A-Za-z0-9]{30,}"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}


def forbidden_reason(path: str) -> str | None:
    """Why a tracked path is not allowed in git, or None if it is fine."""
    p = PurePosixPath(path)
    if FORBIDDEN_DIRS.intersection(p.parts[:-1]):
        return "inside a data/ or models/ folder"
    if p.name == ".env" or (p.name.startswith(".env.") and p.name != ".env.example"):
        return "env file (only .env.example may be tracked)"
    invented = p.as_posix().startswith((DEMO_PERSONA, DEMO_EXAMPLES))
    if p.name in FORBIDDEN_NAMES and not (invented and p.parent.name == "analysis"):
        return "personal or machine-specific file"
    if p.name in PERSONAL_NAMES and not invented:
        return "personal data the pipeline writes (only the synthetic persona's may be tracked)"
    if p.suffix.lower() in FORBIDDEN_SUFFIXES:
        return f"model or dataset file ({p.suffix})"
    return None


def find_secrets(text: str) -> list[tuple[int, str]]:
    """Line numbers and kinds of things that look like secrets. Never the secret itself."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in SECRET_PATTERNS.items():
            if pattern.search(line):
                found.append((number, kind))
    return found


def tracked_files(repo: Path) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=repo, check=True, capture_output=True
    ).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def main() -> int:
    repo = Path(__file__).resolve().parent.parent
    problems: list[str] = []

    for name in tracked_files(repo):
        reason = forbidden_reason(name)
        if reason:
            problems.append(f"{name}: {reason}")
            continue

        file = repo / name
        if not file.is_file():
            continue  # deleted in the working tree
        size = file.stat().st_size
        if size > MAX_FILE_BYTES:
            problems.append(f"{name}: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
            continue

        try:
            text = file.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # binary file
        for line, kind in find_secrets(text):
            problems.append(f"{name}:{line}: looks like a {kind}")

    if problems:
        print("Forbidden files or secrets are tracked by git:\n")
        for problem in problems:
            print(f"  {problem}")
        print("\nRemove them from git (and rotate any key that was committed).")
        return 1

    print("OK: no personal data, models or secrets are tracked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
