"""Analytics: each twin's personality in numbers, and how the twins differ.

Everything here is counted from what was already built: the psychometric profile, the
style fingerprint, the Persona Model, the memory, the corrections and the replay test.
Nothing is estimated for the page, and nothing is made up: a twin without a profile or a
test shows that it has none.
"""

import json
from collections import Counter
from itertools import combinations
from pathlib import Path

from ditto_schema.persona import load_persona
from ditto_schema.psychometrics import TRAITS, load_profile

from .style import EMOJI, GREEK, LATIN

LEVEL_VALUE = {"low": 0, "medium": 1, "high": 2}
MIN_SHARED_TRAITS = 3  # fewer known traits in common say nothing about two people
TOPICS = 5


def personality(root: Path) -> dict | None:
    """The psychometric profile as the page shows it: traits, and the situations answered."""
    profile = load_profile(root / "analysis")
    if profile is None:
        return None
    return {
        "traits": [
            {
                "trait": item.trait,
                "level": item.level,
                "certainty": item.certainty,
                "statement": item.statement,
            }
            for item in profile.traits
        ],
        "situations": [
            {"situation": item.situation, "answer": item.answer}
            for item in profile.situations
            if item.answer
        ],
    }


def persona_counts(root: Path) -> dict | None:
    """How much the Persona Model holds in each section, and what its knowledge is about."""
    model = load_persona(root / "analysis")
    if model is None:
        return None
    topics = Counter(item.topic.strip().lower() for item in model.knowledge if item.topic.strip())
    moves = sum(
        1 for item in model.style for marker in item.markers if marker.lower().startswith("move:")
    )
    return {
        "knowledge": len(model.knowledge),
        "style": len(model.style),
        "preferences": len(model.preferences),
        "decision_patterns": len(model.decision_patterns),
        # None, not 0: a Persona Model made before moves were recorded has none written down.
        "moves": moves or None,
        "topics": [topic for topic, _ in topics.most_common(TOPICS)],
    }


def _message_stats(answers: list[list[str]]) -> dict | None:
    """How a set of answers is written: words per message, messages per answer, and the shares
    of messages with emoji, in Latin letters only, and starting with a capital."""
    given = [answer for answer in answers if any(text.strip() for text in answer)]
    messages = [text for answer in given for text in answer if text.strip()]
    if not messages:
        return None
    lettered = [text for text in messages if GREEK.search(text) or LATIN.search(text)]
    latin = [text for text in lettered if LATIN.search(text) and not GREEK.search(text)]
    capitals = [text for text in lettered if text.lstrip()[:1].isupper()]

    def share(part: list[str], whole: list[str]) -> float:
        return round(len(part) / len(whole), 2) if whole else 0.0

    return {
        "words": round(sum(len(text.split()) for text in messages) / len(messages), 1),
        "burst": round(len(messages) / len(given), 2),
        "emoji": share([text for text in messages if EMOJI.search(text)], messages),
        "greeklish": share(latin, lettered),
        "capitals": share(capitals, lettered),
    }


def test_summary(report: Path | None) -> dict | None:
    """The last replay test of a twin, per engine and for the real replies: how each one
    writes, and what the blind judge said. None before any test."""
    if report is None:
        return None
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rows = data.get("rows") or []
    judge = data.get("judge") or {}
    engines = {}
    for name in data.get("engines") or {}:
        judged = (judge.get("engines") or {}).get(name) or {}
        tally = (judge.get("pairs") or {}).get(f"{name} vs baseline") or {}
        engines[name] = {
            "writes": _message_stats([row.get("answers", {}).get(name, []) for row in rows]),
            "meaning": judged.get("meaning"),
            "style": judged.get("style"),
            "wins": tally.get(name) if tally else None,
            "losses": tally.get("baseline") if tally else None,
        }
    return {
        "cases": data.get("cases", len(rows)),
        "engines": engines,
        "real": _message_stats([row.get("reference", []) for row in rows]),
    }


def _levels(twin: dict) -> dict[str, int]:
    found = twin.get("personality") or {}
    return {
        item["trait"]: LEVEL_VALUE[item["level"]]
        for item in found.get("traits", [])
        if item["level"] in LEVEL_VALUE
    }


def distance(a: dict, b: dict) -> float | None:
    """How far apart two twins' Big Five are: the mean gap over the traits both have known,
    from 0 (the same) to 2 (opposite ends). None with too few traits in common."""
    left, right = _levels(a), _levels(b)
    shared = [trait for trait in TRAITS if trait in left and trait in right]
    if len(shared) < MIN_SHARED_TRAITS:
        return None
    return sum(abs(left[t] - right[t]) for t in shared) / len(shared)


def highlights(twins: list[dict]) -> dict:
    """What stands out across the twins, each with the numbers it rests on."""
    out: dict = {}
    pairs = [
        (gap, a["id"], b["id"])
        for a, b in combinations(twins, 2)
        if (gap := distance(a, b)) is not None
    ]
    if pairs:
        far = max(pairs)
        near = min(pairs)
        out["most_different"] = {"twins": [far[1], far[2]], "distance": round(far[0], 2)}
        if near != far:
            out["most_alike"] = {"twins": [near[1], near[2]], "distance": round(near[0], 2)}
    styled = [t for t in twins if t.get("style")]
    if styled:
        terse = min(styled, key=lambda t: t["style"]["words"])
        out["tersest"] = {"twin": terse["id"], "words": terse["style"]["words"]}
    tested = [
        t
        for t in twins
        if t.get("fidelity") and (t["fidelity"]["wins"] + t["fidelity"]["losses"]) > 0
    ]
    if tested:

        def share(twin: dict) -> float:
            fidelity = twin["fidelity"]
            return fidelity["wins"] / (fidelity["wins"] + fidelity["losses"])

        best = max(tested, key=share)
        out["most_faithful"] = {
            "twin": best["id"],
            "wins": best["fidelity"]["wins"],
            "losses": best["fidelity"]["losses"],
        }
    return out
