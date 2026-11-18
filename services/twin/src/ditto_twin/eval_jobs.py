"""The replay test, started from the page: one at a time, in the background, with progress.

The test costs money (LLM calls), so it never starts on its own: only when a person
presses the button, after seeing the estimate. The report is written to a folder of the
twin API's own, so the data itself stays read-only.
"""

import threading
from datetime import UTC, datetime
from pathlib import Path

_lock = threading.Lock()
_status: dict = {
    "running": False,
    "profile": None,
    "done": 0,
    "total": 0,
    "error": None,
    "finished": None,
}


def status() -> dict:
    with _lock:
        return dict(_status)


def start(
    profile: str, root: Path, out_dir: Path, state, llm, judge: bool, limit: int | None
) -> bool:
    """Start a run in the background. False if one is already running."""
    with _lock:
        if _status["running"]:
            return False
        _status.update(running=True, profile=profile, done=0, total=0, error=None, finished=None)
    worker = threading.Thread(
        target=_run, args=(root, out_dir, state, llm, judge, limit), daemon=True
    )
    worker.start()
    return True


def _progress(done: int, total: int) -> None:
    with _lock:
        _status.update(done=done, total=total)


def _run(root: Path, out_dir: Path, state, llm, judge: bool, limit: int | None) -> None:
    from ditto_eval import replay  # the eval package needs the twin's, not the other way round

    try:
        replay.run(
            root,
            replay.engines_for(state, llm),
            judge_llm=llm if judge else None,
            limit=limit,
            out_dir=out_dir,
            on_progress=_progress,
        )
    except Exception as error:  # noqa: BLE001  (shown on the page; only its kind, never its text)
        with _lock:
            _status["error"] = type(error).__name__
    finally:
        with _lock:
            _status.update(running=False, finished=datetime.now(UTC).isoformat(timespec="seconds"))
