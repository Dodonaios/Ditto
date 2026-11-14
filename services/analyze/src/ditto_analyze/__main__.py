"""Command line entry point: `python -m ditto_analyze`."""

import argparse
import os
import sys
from pathlib import Path

from ditto_schema import SCHEMA_VERSION

from . import __version__

SERVICE = "analyze"

# Folders this service expects under the data root, and whether it writes to them.
MOUNTS: dict[str, bool] = {"normalized": False, "split": False, "analysis": True}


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"ditto-{SERVICE}", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="verify that the expected data folders are mounted")
    parser.parse_args(argv)
    return check()


if __name__ == "__main__":
    sys.exit(main())
