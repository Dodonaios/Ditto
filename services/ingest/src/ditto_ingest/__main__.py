"""Command line entry point: `python -m ditto_ingest`."""

import argparse
import os
import sys
from pathlib import Path

from ditto_schema import SCHEMA_VERSION

from . import __version__, pipeline
from .people import PEOPLE_FILE

SERVICE = "ingest"

# Folders this service expects under the data root, and whether it writes to them.
MOUNTS: dict[str, bool] = {"raw": False, "consent": False, "normalized": True}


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
    """Read the raw exports, apply the consent filter, write the normalized data.

    Prints counts only: no names, no titles, no message text.
    """
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    if not (root / "consent" / PEOPLE_FILE).is_file():
        print(f"No consent list: put {PEOPLE_FILE} in the consent folder. Nothing was ingested.")
        return 1
    report = pipeline.run(root)
    print(f"ditto-{SERVICE} {__version__} (schema {SCHEMA_VERSION})")
    for source, counts in report.items():
        line = ", ".join(f"{name}={value}" for name, value in counts.items()) or "nothing found"
        print(f"  {source}: {line}")
    return 1 if any("error" in counts for counts in report.values()) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"ditto-{SERVICE}", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="verify that the expected data folders are mounted")
    sub.add_parser("run", help="ingest the raw exports into the common schema")
    args = parser.parse_args(argv)
    return run() if args.command == "run" else check()


if __name__ == "__main__":
    sys.exit(main())
