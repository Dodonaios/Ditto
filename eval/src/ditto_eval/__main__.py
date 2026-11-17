"""Command line entry point: `python -m ditto_eval`."""

import argparse
import os
import sys
from pathlib import Path

import ditto_llm
from ditto_schema import SCHEMA_VERSION
from ditto_twin import engine, lora_engine, pick
from ditto_twin.memory import load_embedder

from . import __version__, replay


def run_replay(limit: int | None, with_judge: bool) -> int:
    """Run the replay test. Costs money (LLM calls): a person starts it. Prints numbers only."""
    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    try:
        llm = ditto_llm.from_env()
    except ditto_llm.LLMError as error:
        print(f"Eval failed: {error}")
        return 1
    if llm is None:
        print("No LLM key: set LLM_API_KEY (and LLM_PROVIDER, LLM_MODEL) in .env.")
        return 1
    state = engine.load_state(root, load_embedder())
    if state is None:
        print("No Persona Model: run the ingest, split and analyze steps first.")
        return 1

    engines: dict[str, replay.Engine] = {
        "twin": replay.twin_engine(state, llm),
        "baseline": replay.baseline_engine(state.participants, llm),
    }
    if lora_engine.endpoint():
        engines["lora"] = lambda case: lora_engine.answer(state, replay._request(case))["messages"]
        # The LoRA proposes, the LLM picks.
        engines["both"] = lambda case: pick.answer(state, llm, replay._request(case))["messages"]

    report = replay.run(root, engines, judge_llm=llm if with_judge else None, limit=limit)
    print(f"ditto-eval {__version__} (schema {SCHEMA_VERSION}), {llm.name}")
    print(f"  replay: cases={report['cases']}")
    for name, result in report["engines"].items():
        measures = ", ".join(f"{key}={value}" for key, value in result["measures"].items())
        print(f"  {name}: {measures}, failed={result['failed']}")
    if report["judge"]:
        for pair, tally in report["judge"]["pairs"].items():
            print(f"  judge, {pair}: " + ", ".join(f"{k}={v}" for k, v in tally.items()))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ditto-eval", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("replay", help="replay the held-out replies against each engine")
    run.add_argument("--limit", type=int, default=None, help="use at most this many cases")
    run.add_argument("--no-judge", action="store_true", help="skip the LLM judge")
    args = parser.parse_args(argv)
    return run_replay(args.limit, not args.no_judge)


if __name__ == "__main__":
    sys.exit(main())
