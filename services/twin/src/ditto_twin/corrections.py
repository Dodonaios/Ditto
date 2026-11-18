"""Corrections: how the person would really have answered, written on the page.

Under an answer of the twin, the person (or someone who knows them well) writes "this is
how I would have said it". The correction is kept with the message it answers, and from
then on the twin is shown it first when a message like that one comes, from the same
person first: the twin comes closer to the person the more it is used.

Corrections are kept beside the memory of each twin (`corrections.jsonl`), in the twin
API's own volume: never in the data, never in the repo, and they can be deleted one by
one from the page. They are not used for training.
"""

import json
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from ditto_schema.protocol import MESSAGE_BREAK

from .greeklish import is_latin_script, to_greek
from .memory import Line, Memory, MemoryIndex

CORRECTIONS_FILE = "corrections.jsonl"
SHOWN = 3  # corrections in a prompt, at most
LATEST = 2  # when none is close, this many of the latest ones to the same person
MAX_CHARS = 2000
STRANGER = "someone you did not know"


class CorrectionStore:
    """The corrections of one twin, in one file. Read again whenever the file changes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._stamp: int | None = None
        self._items: list[dict] = []
        self._index: MemoryIndex | None = None

    def _load(self) -> None:
        stamp = self.path.stat().st_mtime_ns if self.path.is_file() else None
        if stamp == self._stamp:
            return
        items = []
        if stamp is not None:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        items.append(json.loads(line))
                    except ValueError:
                        continue  # a broken line is skipped, never fatal
        self._items, self._stamp, self._index = items, stamp, None

    def all(self) -> list[dict]:
        with self._lock:
            self._load()
            return list(self._items)

    def add(
        self,
        interlocutor: str | None,
        mode: str,
        message: str,
        answer: list[str],
        corrected: list[str],
    ) -> dict:
        """Keep one correction. Raises OSError when the folder cannot be written."""
        item = {
            "id": uuid.uuid4().hex[:12],
            "created": datetime.now(UTC).isoformat(timespec="seconds"),
            "interlocutor": interlocutor,
            "mode": mode,
            "message": message[:MAX_CHARS],
            "answer": [text[:MAX_CHARS] for text in answer],
            "corrected": [text[:MAX_CHARS] for text in corrected],
        }
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8", newline="\n") as out:
                out.write(json.dumps(item, ensure_ascii=False) + "\n")
            self._stamp = None
        return item

    def delete(self, item_id: str) -> bool:
        with self._lock:
            self._load()
            kept = [item for item in self._items if item["id"] != item_id]
            if len(kept) == len(self._items):
                return False
            text = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in kept)
            self.path.write_text(text, encoding="utf-8", newline="\n")
            self._stamp = None
            return True

    def _memories(self) -> MemoryIndex:
        """The corrections as memories: their message, then the corrected reply. Found by what
        they answer, with the same word search as the memory (Greek and greeklish alike)."""
        if self._index is None:
            memories = []
            for item in self._items:
                when = datetime.fromisoformat(item["created"])
                who = item.get("interlocutor") or STRANGER
                asked = [
                    Line(who, False, text, f"{item['id']}:q{n}", when)
                    for n, text in enumerate(item["message"].split(MESSAGE_BREAK))
                    if text.strip()
                ]
                said = [
                    Line(None, True, text, f"{item['id']}:a{n}", when)
                    for n, text in enumerate(item["corrected"])
                ]
                memory = Memory(
                    id=f"c-{item['id']}",
                    conversation_id=f"correction:{item['id']}",
                    source="correction",
                    kind="dm",
                    title=None,
                    lines=asked + said,
                )
                texts = [line.text for line in asked]
                memory.search_text = "\n".join(
                    to_greek(text) if is_latin_script(text) else text for text in texts
                )
                memories.append(memory)
            self._index = MemoryIndex(memories, None, match_search_text=True)
        return self._index

    def select(self, query: str, interlocutor: str | None) -> list[Memory]:
        """The corrections for one turn: the closest ones, those of this person first, and the
        latest ones of this person when none is close."""
        with self._lock:
            self._load()
            if not self._items:
                return []
            index = self._memories()
        found = index.search(query, limit=4 * SHOWN)
        who = interlocutor or STRANGER

        def by(memory: Memory) -> bool:
            return any(line.author == who for line in memory.lines if not line.is_subject)

        same = [memory for memory in found if by(memory)]
        if not same:
            same = [memory for memory in reversed(index.memories) if by(memory)][:LATEST]
        others = [memory for memory in found if memory not in same]
        return (same + others)[:SHOWN]
