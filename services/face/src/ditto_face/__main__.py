"""Command line entry point: `python -m ditto_face`."""

import argparse
import os
import sys
from pathlib import Path

from ditto_schema import SCHEMA_VERSION

from . import __version__

SERVICE = "face"

# Folders this service expects under the data root, and whether it writes to them.
MOUNTS: dict[str, bool] = {"raw": False, "face": True}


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


def run() -> int:
    """Find the person in the photos of their exports and write their portrait.

    Prints counts only. Finding no photos or no face is not an error: the twin
    then simply has no face, and the rest of the project works the same.
    """
    from . import pipeline

    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    report = pipeline.run(root)
    print(f"ditto-{SERVICE} {__version__} (schema {SCHEMA_VERSION})")
    print("  face: " + ", ".join(f"{name}={value}" for name, value in report.items()))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"ditto-{SERVICE}", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="verify that the expected data folders are mounted")
    sub.add_parser("run", help="find the person in their photos and write the portrait")
    args = parser.parse_args(argv)
    return run() if args.command == "run" else check()


if __name__ == "__main__":
    sys.exit(main())
