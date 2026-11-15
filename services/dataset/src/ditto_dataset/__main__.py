"""Command line entry point: `python -m ditto_dataset`."""

import argparse
import os
import sys
from pathlib import Path

from ditto_schema import SCHEMA_VERSION

from . import __version__, dialogs, split

SERVICE = "dataset"

# Folders this service expects under the data root, and whether it writes to them.
MOUNTS: dict[str, bool] = {"normalized": False, "split": True, "datasets": True}


def check() -> int:
    """Report whether the expected data folders are mounted.

    Only checks that each folder exists (and is writable where needed).
    It never lists or reads what is inside them.
    """
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    print(f"ditto-{SERVICE} {__version__} (schema {SCHEMA_VERSION})")
    ok = True
    for name, writable in MOUNTS.items():
        path = root / name
        if not path.is_dir():
            status = "MISSING"
        elif writable and not os.access(path, os.W_OK):
            status = "NOT WRITABLE"
        else:
            status = "ok"
        ok = ok and status == "ok"
        print(f"  {name}: {status}")
    return 0 if ok else 1


def run_split() -> int:
    """Define the train / held-out split, or extend it to cover new data. Prints counts only."""
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    if not (root / "normalized" / "conversations.jsonl").is_file():
        print("No normalized data: run the ingest step first.")
        return 1
    result = split.run(root)
    train, held_out = result.counts()
    print(f"ditto-{SERVICE} {__version__} (schema {SCHEMA_VERSION})")
    print(f"  split: conversations={len(result.conversations)}, train={train}, held_out={held_out}")
    return 0


def run_build() -> int:
    """Write the dialog dataset (v0) from the train part of the split. Prints counts only."""
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    if not (root / "split" / "split.json").is_file():
        print("No split: run the split step first.")
        return 1
    examples, conversations = dialogs.run(root)
    print(f"ditto-{SERVICE} {__version__} (schema {SCHEMA_VERSION})")
    print(f"  dialogs: conversations={conversations}, examples={examples}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"ditto-{SERVICE}", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="verify that the expected data folders are mounted")
    sub.add_parser("split", help="define or extend the train / held-out split")
    sub.add_parser("build", help="build the dialog dataset from the train part")
    args = parser.parse_args(argv)
    return {"split": run_split, "build": run_build}.get(args.command, check)()


if __name__ == "__main__":
    sys.exit(main())
