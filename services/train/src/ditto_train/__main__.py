"""Command line entry point: `python -m ditto_train`."""

import argparse
import os
import sys
from pathlib import Path

from ditto_schema import SCHEMA_VERSION

from . import __version__

SERVICE = "train"

# Folders this service expects under the data root, and whether it writes to them.
MOUNTS: dict[str, bool] = {"datasets": False, "models": True}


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


def run_lora() -> int:
    """Train the LoRA adapter on the dialog dataset. Needs a GPU; a person starts it."""
    from . import lora

    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    if not (root / "datasets" / lora.DIALOGS_FILE).is_file():
        print("No dialog dataset: run the dataset build step first.")
        return 1
    try:
        report = lora.train(root)
    except ImportError:
        print("The training libraries are not in this image: use the train-lora service.")
        return 1
    print(f"ditto-{SERVICE} {__version__} (schema {SCHEMA_VERSION})")
    print("  lora: " + ", ".join(f"{name}={value}" for name, value in report.items()))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"ditto-{SERVICE}", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="verify that the expected data folders are mounted")
    sub.add_parser("lora", help="train the LoRA adapter (needs a GPU)")
    sub.add_parser("serve", help="serve Krikri with the LoRA on the OpenAI chat API (needs a GPU)")
    args = parser.parse_args(argv)
    if args.command == "serve":
        from . import serve

        serve.serve()
        return 0
    return run_lora() if args.command == "lora" else check()


if __name__ == "__main__":
    sys.exit(main())
