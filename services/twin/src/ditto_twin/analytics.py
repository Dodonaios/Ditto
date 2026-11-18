"""Analytics: each twin's personality in numbers, and how the twins differ.

Everything here is counted from what was already built: the psychometric profile, the
style fingerprint, the Persona Model, the memory, the corrections and the replay test.
Nothing is estimated for the page, and nothing is made up: a twin without a profile or a
test shows that it has none.
"""

from collections import Counter
from itertools import combinations
from pathlib import Path

from ditto_schema.persona import load_persona
from ditto_schema.psychometrics import TRAITS, load_profile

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
        "moves": moves,
        "topics": [topic for topic, _ in topics.most_common(TOPICS)],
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
