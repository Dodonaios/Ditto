"""The build, as background work the page can follow: one job at a time, step by step.

Each step is the same code the command line runs (ingest, split, dataset, face,
analyze) and reports the same counts. Nothing about the content of the data is
kept in the job: names, titles and text never reach the page through here.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import ditto_llm

STEP_LABELS = {
    "ingest": "Ανάγνωση και φίλτρο συναίνεσης",
    "split": "Διαχωρισμός train / held-out",
    "dataset": "Διάλογοι για το LoRA",
    "face": "Πρόσωπο από τις φωτογραφίες",
    "analyze": "Persona Model",
    "psychometrics": "Ψυχομετρικό προφίλ",
}
FREE_STEPS = ("ingest", "split", "dataset", "face")


def _ingest(root: Path) -> dict:
    from ditto_ingest import pipeline

    report = pipeline.run(root)
    if any("error" in counts for counts in report.values()):
        raise RuntimeError(
            "Μια πηγή δεν διαβάστηκε: "
            + ", ".join(
                f"{source} ({counts['error']})"
                for source, counts in report.items()
                if "error" in counts
            )
        )
    return {source: dict(counts) for source, counts in report.items()}


def _split(root: Path) -> dict:
    from ditto_dataset import split

    result = split.run(root)
    train, held_out = result.counts()
    return {"conversations": len(result.conversations), "train": train, "held_out": held_out}


def _dataset(root: Path) -> dict:
    from ditto_dataset import dialogs

    examples, conversations = dialogs.run(root)
    return {"examples": examples, "conversations": conversations}


def _face(root: Path) -> dict:
    from ditto_face import pipeline

    return pipeline.run(root)


def _analyze(root: Path, progress: Callable[[int, int], None] | None = None) -> dict:
    from ditto_analyze import analyzer

    llm = ditto_llm.from_env()
    if llm is None:
        raise RuntimeError("Δεν υπάρχει κλειδί LLM στο .env.")
    persona = analyzer.run(root, llm, progress)
    return {
        "model": persona.generated_by,
        "messages": persona.messages_analyzed,
        "knowledge": len(persona.knowledge),
        "style": len(persona.style),
        "preferences": len(persona.preferences),
        "decision_patterns": len(persona.decision_patterns),
    }


def _psychometrics(root: Path, progress: Callable[[int, int], None] | None = None) -> dict:
    from ditto_analyze import analyzer

    llm = ditto_llm.from_env()
    if llm is None:
        raise RuntimeError("Δεν υπάρχει κλειδί LLM στο .env.")
    profile = analyzer.run_psychometrics(root, llm, progress)
    return {
        "model": profile.generated_by,
        "traits": sum(trait.level != "unknown" for trait in profile.traits),
        "situations": sum(bool(item.answer) for item in profile.situations),
    }


RUNNERS: dict[str, Callable[[Path], dict]] = {
    "ingest": _ingest,
    "split": _split,
    "dataset": _dataset,
    "face": _face,
    "analyze": _analyze,
    "psychometrics": _psychometrics,
}
# Steps whose runner also takes a progress callback: (calls done, calls in all).
WITH_PROGRESS = ("analyze", "psychometrics")


@dataclass
class Step:
    name: str
    state: str = "pending"  # pending, running, done, failed, skipped
    report: dict = field(default_factory=dict)
    error: str | None = None
    seconds: float | None = None
    progress: dict | None = None  # {"done": n, "total": m} while a step reports it

    def view(self) -> dict:
        return {
            "name": self.name,
            "label": STEP_LABELS[self.name],
            "state": self.state,
            "report": self.report,
            "error": self.error,
            "seconds": self.seconds,
            "progress": self.progress,
        }


class Jobs:
    """At most one job runs; the last one stays visible until the next starts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._steps: list[Step] = []
        self._running = False

    def status(self) -> dict:
        with self._lock:
            return {"running": self._running, "steps": [step.view() for step in self._steps]}

    def start(self, names: list[str], root: Callable[[], Path], wait: bool = False) -> bool:
        """Start the steps in order; False if a job is already running."""
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._steps = [Step(name) for name in names]
        thread = threading.Thread(target=self._run, args=(root,), daemon=True)
        thread.start()
        if wait:
            thread.join()
        return True

    def _run(self, root: Callable[[], Path]) -> None:
        try:
            folder = root()
            for step in self._steps:
                with self._lock:
                    step.state = "running"
                began = time.monotonic()
                try:
                    runner = RUNNERS[step.name]
                    if step.name in WITH_PROGRESS:
                        report = runner(folder, self._progress(step))
                    else:
                        report = runner(folder)
                    state, error = "done", None
                except ImportError:
                    # The face step needs its models; without them the twin simply has no face.
                    report, state, error = {}, "skipped", "Δεν υπάρχουν τα μοντέλα προσώπου εδώ."
                except Exception as error_:  # noqa: BLE001
                    report, state, error = {}, "failed", _message(error_)
                with self._lock:
                    step.state, step.report, step.error = state, report, error
                    step.seconds = round(time.monotonic() - began, 1)
                if state == "failed":
                    for later in self._steps:
                        if later.state == "pending":
                            later.state = "skipped"
                    break
        finally:
            with self._lock:
                self._running = False

    def _progress(self, step: Step) -> Callable[[int, int], None]:
        """What a step calls to say how far it got; the page reads it from status()."""

        def report(done: int, total: int) -> None:
            with self._lock:
                step.progress = {"done": done, "total": total}

        return report


def _message(error: Exception) -> str:
    """What went wrong, for the person running the build. Our own messages are kept;
    others are reduced to their kind, since they could quote the data."""
    if isinstance(error, (RuntimeError, FileNotFoundError, ditto_llm.LLMError)):
        return str(error)
    return type(error).__name__
