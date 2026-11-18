"""What the LLM really used: one line per call, with the tokens the provider reported.

The cost shown before a paid step is an estimate. This is the real count afterwards, so
the budget is checked against what was spent and not against a guess. Counts only: when,
which service, which model, how many tokens in and out. Never the prompt or the answer.

Each service writes its own file in the folder DITTO_LEDGER names (a Docker volume), so
that services running as different users never write into the same file. Without
DITTO_LEDGER nothing is written. A ledger that cannot be written never fails a call.
"""

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

LEDGER_ENV = "DITTO_LEDGER"
_lock = threading.Lock()


def record(model: str, input_tokens: int, output_tokens: int) -> None:
    folder = os.environ.get(LEDGER_ENV, "").strip()
    if not folder:
        return
    service = os.environ.get("DITTO_SERVICE", "").strip() or "cli"
    line = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "service": service,
        "model": model,
        "input": int(input_tokens or 0),
        "output": int(output_tokens or 0),
    }
    try:
        with _lock:
            path = Path(folder) / f"{service}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8", newline="\n") as out:
                out.write(json.dumps(line) + "\n")
    except OSError:
        pass  # the call itself succeeded; only its count is lost


def summary(folder: str | None = None) -> dict:
    """Everything spent so far, from every service's file: calls, tokens and dollars. A model
    without a known price is counted in calls and tokens, and said to be unpriced."""
    from . import cost_usd

    base = Path(folder or os.environ.get(LEDGER_ENV, "") or ".")
    calls = input_tokens = output_tokens = unpriced = 0
    usd = 0.0
    since: str | None = None
    by_service: dict[str, dict] = {}
    if folder or os.environ.get(LEDGER_ENV):
        for path in sorted(base.glob("*.jsonl")):
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for raw in lines:
                try:
                    line = json.loads(raw)
                except ValueError:
                    continue
                calls += 1
                input_tokens += line.get("input", 0)
                output_tokens += line.get("output", 0)
                cost = cost_usd(line.get("model", ""), line.get("input", 0), line.get("output", 0))
                if cost is None:
                    unpriced += 1
                else:
                    usd += cost
                since = min(since, line["at"]) if since else line.get("at")
                entry = by_service.setdefault(line.get("service", "?"), {"calls": 0, "usd": 0.0})
                entry["calls"] += 1
                entry["usd"] = round(entry["usd"] + (cost or 0.0), 6)
    return {
        "calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "usd": round(usd, 4),
        "unpriced_calls": unpriced,
        "since": since,
        "by_service": by_service,
    }
