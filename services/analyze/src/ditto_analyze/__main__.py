"""Command line entry point: `python -m ditto_analyze`."""

import argparse
import os
import shutil
import sys
from pathlib import Path

import ditto_llm
from ditto_schema import SCHEMA_VERSION
from ditto_schema.persona import REPORT_FILE, SNAPSHOT_FILE
from ditto_schema.psychometrics import PROFILE_FILE

from . import __version__, analyzer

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


def run() -> int:
    """Build the Persona Model with the configured LLM. Costs money: a person starts it.

    Prints counts only.
    """
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    try:
        llm = ditto_llm.from_env()
        if llm is None:
            print("No LLM key: set LLM_API_KEY (and LLM_PROVIDER, LLM_MODEL) in .env.")
            return 1
        persona = analyzer.run(root, llm)
    except (ditto_llm.LLMError, FileNotFoundError) as error:
        print(f"Analysis failed: {error}")
        return 1
    print(f"ditto-{SERVICE} {__version__} (schema {SCHEMA_VERSION}), {persona.generated_by}")
    print(
        f"  persona: messages={persona.messages_analyzed}, knowledge={len(persona.knowledge)}, "
        f"style={len(persona.style)}, preferences={len(persona.preferences)}, "
        f"decision_patterns={len(persona.decision_patterns)}"
    )
    return 0


def restore() -> int:
    """Copy a Persona Model that was built earlier into the analysis folder.

    This is how a clean clone, which has no LLM key, shows the synthetic persona's
    model. It never overwrites an analysis that is already there.
    """
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    source = Path(os.environ.get("DITTO_PRECOMPUTED", "/precomputed"))
    if not (source / SNAPSHOT_FILE).is_file():
        print("No prebuilt Persona Model: run the analyze step with an LLM key.")
        return 0
    # Each file on its own: one built here is kept, one that is missing is copied.
    restored = []
    for name in (SNAPSHOT_FILE, REPORT_FILE, PROFILE_FILE):
        target = root / "analysis" / name
        if (source / name).is_file() and not target.is_file():
            shutil.copyfile(source / name, target)
            restored.append(name)
    print(f"Restored from the prebuilt copy: {', '.join(restored) or 'nothing, all present'}.")
    return 0


def psychometrics() -> int:
    """Build only the psychometric profile, for a Persona Model built before it existed.
    Costs money: a person starts it. Prints counts only."""
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    try:
        llm = ditto_llm.from_env()
        if llm is None:
            print("No LLM key: set LLM_API_KEY (and LLM_PROVIDER, LLM_MODEL) in .env.")
            return 1
        profile = analyzer.run_psychometrics(root, llm)
    except (ditto_llm.LLMError, FileNotFoundError) as error:
        print(f"Psychometric profile failed: {error}")
        return 1
    known = sum(trait.level != "unknown" for trait in profile.traits)
    answered = sum(bool(item.answer) for item in profile.situations)
    print(f"  psychometrics: traits={known}/5, situations={answered}/{len(profile.situations)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=f"ditto-{SERVICE}", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("check", help="verify that the expected data folders are mounted")
    sub.add_parser("run", help="build the Persona Model with the configured LLM")
    sub.add_parser("restore", help="copy a prebuilt Persona Model if none is present")
    sub.add_parser("psychometrics", help="build only the psychometric profile")
    args = parser.parse_args(argv)
    commands = {"run": run, "restore": restore, "psychometrics": psychometrics}
    return commands.get(args.command, check)()


if __name__ == "__main__":
    sys.exit(main())
