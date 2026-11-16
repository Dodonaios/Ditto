"""How close an answer is to what the person really wrote, measured without an LLM.

Each measure is between 0 and 1, where 1 means "the same as the real reply".
They look at the surface that makes a person recognisable in a chat: which
script they write in, how many messages they send in a row, how long those are,
how they use capitals and punctuation, and how many of the same words they use.
None of them knows what the reply means; that is the judge's job.
"""

import math
from collections import Counter

from ditto_twin.greeklish import is_latin_script, phonetic_key

MEASURES = ["script", "bursts", "length", "surface", "words"]


def _ratio(a: float, b: float) -> float:
    """1 when equal, towards 0 as they differ."""
    if a == b:
        return 1.0
    return min(a, b) / max(a, b) if max(a, b) > 0 else 0.0


def _surface(messages: list[str]) -> tuple[float, float]:
    """(share of lowercase among letters, share of messages that end with punctuation)."""
    letters = [char for message in messages for char in message if char.isalpha()]
    lower = sum(char.islower() for char in letters) / len(letters) if letters else 1.0
    ended = sum(message.rstrip()[-1:] in ".!;?…" for message in messages) / len(messages)
    return lower, ended


def _trigrams(messages: list[str]) -> Counter:
    grams: Counter = Counter()
    for word in phonetic_key(" ".join(messages)).split():
        padded = f" {word} "
        for start in range(len(padded) - 2):
            grams[padded[start : start + 3]] += 1
    return grams


def _cosine(a: Counter, b: Counter) -> float:
    dot = sum(count * b[gram] for gram, count in a.items())
    norm = math.sqrt(sum(c * c for c in a.values())) * math.sqrt(sum(c * c for c in b.values()))
    return dot / norm if norm else 0.0


def compare(candidate: list[str], reference: list[str]) -> dict[str, float]:
    """The measures for one answer against the real reply. An empty answer scores 0."""
    if not candidate or not reference:
        return dict.fromkeys(MEASURES, 0.0)
    candidate_text, reference_text = " ".join(candidate), " ".join(reference)
    lower_c, ended_c = _surface(candidate)
    lower_r, ended_r = _surface(reference)
    measures = {
        "script": float(is_latin_script(candidate_text) == is_latin_script(reference_text)),
        "bursts": _ratio(len(candidate), len(reference)),
        "length": _ratio(len(candidate_text), len(reference_text)),
        "surface": 1 - (abs(lower_c - lower_r) + abs(ended_c - ended_r)) / 2,
        "words": _cosine(_trigrams(candidate), _trigrams(reference)),
    }
    return {name: round(value, 4) for name, value in measures.items()}


def average(rows: list[dict[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    return {name: round(sum(row[name] for row in rows) / len(rows), 3) for name in rows[0]}
