"""The twin's memory: short stretches of what was said, found again by a question (PLAN.md 3.6).

Built from the train part of the split only, frozen at the snapshot. A memory is
a few consecutive messages, or a passage of a document, and it knows who said
each line. Search is hybrid: a multilingual embedding model finds passages that
mean something similar, and a phonetic word match finds the same words whether
they were written in Greek or in greeklish. Either half alone misses too much.
"""

import hashlib
import math
import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

import numpy as np

from ditto_schema import Conversation, Message, Split
from ditto_schema.protocol import message_text

from .greeklish import is_latin_script, phonetic_key, to_greek

EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
CACHE_FILE = "embeddings.npz"

SESSION_GAP = timedelta(hours=3)
WINDOW_LINES = 6
WINDOW_CHARS = 800
OVERLAP_LINES = 2
SHORT_LINE = 120
# Sources where Latin letters mean greeklish. Elsewhere they are taken as another language.
GREEKLISH_SOURCES = {"whatsapp", "instagram", "messenger"}


@dataclass
class Line:
    author: str | None
    is_subject: bool
    text: str
    message_id: str
    timestamp: datetime


@dataclass
class Memory:
    id: str
    conversation_id: str
    source: str
    kind: str
    title: str | None
    lines: list[Line]
    search_text: str = field(default="", repr=False)

    @property
    def timestamp(self) -> datetime:
        return self.lines[0].timestamp

    @property
    def message_ids(self) -> list[str]:
        return list(dict.fromkeys(line.message_id for line in self.lines))


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray:
        """One unit-length vector per text."""
        ...


class FastEmbedder:
    """The embedding model, on the CPU through ONNX Runtime. No GPU, no key."""

    def __init__(self, model: str = EMBEDDING_MODEL) -> None:
        from fastembed import TextEmbedding

        self.name = model
        self._model = TextEmbedding(model, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"))

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = np.array(list(self._model.embed(texts)), dtype=np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def load_embedder() -> Embedder | None:
    """The embedding model if it can be loaded, else None: search then uses words only."""
    if os.environ.get("DITTO_EMBEDDINGS", "").lower() == "off":
        return None
    try:
        return FastEmbedder()
    except Exception:  # noqa: BLE001  (not installed, or the model is not in the image)
        return None


def _passages(text: str, limit: int = WINDOW_CHARS) -> list[str]:
    """A long text cut at paragraph ends into pieces of at most `limit` characters."""
    pieces: list[str] = []
    current = ""
    for paragraph in (p.strip() for p in text.split("\n") if p.strip()):
        while len(paragraph) > limit:
            pieces.append(paragraph[:limit])
            paragraph = paragraph[limit:]
        if current and len(current) + len(paragraph) + 1 > limit:
            pieces.append(current)
            current = ""
        current = f"{current}\n{paragraph}" if current else paragraph
    if current:
        pieces.append(current)
    return pieces


def build_memories(
    conversations: list[Conversation], messages: list[Message], split: Split
) -> list[Memory]:
    grouped: dict[str, list[Message]] = defaultdict(list)
    for message in messages:
        if split.in_train(message.conversation_id, message.sequence) and message.type != "system":
            grouped[message.conversation_id].append(message)

    memories: list[Memory] = []
    for conversation in conversations:
        lines = [
            Line(message.author, message.is_subject, passage, message.id, message.timestamp)
            for message in sorted(grouped[conversation.conversation_id], key=lambda m: m.sequence)
            for passage in _passages(message_text(message))
        ]
        window: list[Line] = []

        def close(window: list[Line], conversation: Conversation = conversation) -> None:
            if window:
                memories.append(
                    Memory(
                        id=f"r{len(memories) + 1}",
                        conversation_id=conversation.conversation_id,
                        source=conversation.source,
                        kind=conversation.kind,
                        title=conversation.title,
                        lines=list(window),
                    )
                )

        for line in lines:
            size = sum(len(earlier.text) for earlier in window)
            new_session = window and line.timestamp - window[-1].timestamp > SESSION_GAP
            if window and (
                new_session or len(window) >= WINDOW_LINES or size + len(line.text) > WINDOW_CHARS
            ):
                close(window)
                # A chat keeps its last short lines, so an answer stays with its question.
                tail = [] if new_session else window[-OVERLAP_LINES:]
                window = tail if all(len(t.text) <= SHORT_LINE for t in tail) else []
            window.append(line)
        close(window)

    for memory in memories:
        texts = [line.text for line in memory.lines]
        if memory.source in GREEKLISH_SOURCES:
            texts = [to_greek(text) if is_latin_script(text) else text for text in texts]
        memory.search_text = "\n".join(texts)
    return memories


def _trigrams(text: str) -> Counter:
    grams: Counter = Counter()
    for word in phonetic_key(text).split():
        padded = f" {word} "
        for start in range(len(padded) - 2):
            grams[padded[start : start + 3]] += 1
    return grams


def _zscores(scores: np.ndarray) -> np.ndarray:
    spread = scores.std()
    return (scores - scores.mean()) / spread if spread > 1e-9 else np.zeros_like(scores)


def _all_lines(memory: Memory) -> str:
    return "\n".join(line.text for line in memory.lines)


class MemoryIndex:
    def __init__(
        self,
        memories: list[Memory],
        embedder: Embedder | None = None,
        cache_dir: Path | None = None,
        match_search_text: bool = False,
    ) -> None:
        self.memories = memories
        self.embedder = embedder
        # Words are matched on every line, or only on the search text when it is chosen apart.
        self._grams = [
            _trigrams(m.search_text if match_search_text else _all_lines(m)) for m in memories
        ]
        self._document_frequency: Counter = Counter(g for grams in self._grams for g in grams)
        self._vectors = self._embed_all(cache_dir) if embedder and memories else None

    def _embed_all(self, cache_dir: Path | None) -> np.ndarray:
        texts = [memory.search_text for memory in self.memories]
        digest = hashlib.sha256("|".join([self.embedder.name, *texts]).encode()).hexdigest()
        cache = cache_dir / CACHE_FILE if cache_dir else None
        if cache and cache.is_file():
            try:
                stored = np.load(cache)
                if str(stored["digest"]) == digest:
                    return stored["vectors"]
            except (OSError, ValueError, KeyError):
                pass  # an unreadable cache is rebuilt
        vectors = self.embedder.embed(texts)
        if cache and os.access(cache_dir, os.W_OK):
            np.savez(cache, digest=digest, vectors=vectors)
        return vectors

    def _word_scores(self, query: str) -> np.ndarray:
        wanted = _trigrams(query)
        total = len(self.memories)
        scores = np.zeros(total, dtype=np.float32)
        for index, grams in enumerate(self._grams):
            hit = sum(
                math.log(1 + total / self._document_frequency[g]) for g in wanted if g in grams
            )
            scores[index] = hit / (1 + 0.02 * sum(grams.values()))
        return scores

    def _meaning_scores(self, query: str) -> np.ndarray:
        # A question in Latin letters may be greeklish or another language: try both readings.
        readings = [query, to_greek(query)] if is_latin_script(query) else [query]
        return (self._vectors @ self.embedder.embed(readings).T).max(axis=1)

    def search(self, query: str, limit: int = 6, sources: set[str] | None = None) -> list[Memory]:
        """The memories that best match the query; only from `sources`, when given."""
        if not self.memories or not query.strip():
            return []
        scores = _zscores(self._word_scores(query))
        if self._vectors is not None:
            scores = scores + _zscores(self._meaning_scores(query))
        if sources is not None:
            scores = np.where([m.source in sources for m in self.memories], scores, -np.inf)
        best = np.argsort(-scores)[:limit]
        return [self.memories[index] for index in best if scores[index] > 0]
