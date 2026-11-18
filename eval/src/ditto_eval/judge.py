"""A blind judge: which of two answers is closer to what the person really wrote?

The judge sees the conversation, the real reply and two candidate answers
labelled A and B. It is not told which engine wrote which, and the order is
shuffled for every case, so it cannot favour one by position or by name.
"""

import random
from collections.abc import Callable
from itertools import combinations
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ditto_llm import LLM
from ditto_schema.protocol import join_turn

SYSTEM = """\
You compare two candidate replies with the reply a real person actually sent in a chat.

You are given the end of the conversation, the real reply, and candidates A and B. \
A reply may be several messages in a row, separated by <|next|>.

Score each candidate from 1 to 5 on two things:
- meaning: does it say what the real reply says: the same answer, stance or decision?
- style: does it sound like the same person: language and script, length, splitting \
into messages, capitals, punctuation, tone, humour?

Then say which candidate is closer to the real reply overall: "A", "B" or "tie". \
Judge only closeness to the real reply, not which reply is nicer or more helpful.
"""


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    meaning_a: int
    style_a: int
    meaning_b: int
    style_b: int
    closer: Literal["A", "B", "tie"]


def _prompt(row: dict, first: list[str], second: list[str]) -> str:
    context = "\n".join(
        f"{'person' if turn['is_subject'] else turn['author']}: {join_turn(turn['messages'])}"
        for turn in row["context"]
    )
    return (
        f"The conversation:\n{context}\n\n"
        f"The real reply:\n{join_turn(row['reference'])}\n\n"
        f"Candidate A:\n{join_turn(first) or '(no reply)'}\n\n"
        f"Candidate B:\n{join_turn(second) or '(no reply)'}"
    )


def run(
    rows: list[dict],
    engines: list[str],
    llm: LLM,
    seed: int = 0,
    on_step: Callable[[], None] | None = None,
) -> dict:
    """Judge every pair of engines on every case. Adds the verdicts to the rows.
    on_step is called after each verdict, for a progress bar."""
    shuffle = random.Random(seed)
    totals = {name: {"meaning": 0, "style": 0, "judged": 0, "wins": 0} for name in engines}
    pairs: dict[str, dict[str, int]] = {}

    for left, right in combinations(engines, 2):
        tally = pairs.setdefault(f"{left} vs {right}", {left: 0, right: 0, "tie": 0, "failed": 0})
        for row in rows:
            if on_step is not None and row is not rows[0]:
                on_step()
            flipped = shuffle.random() < 0.5
            first, second = (right, left) if flipped else (left, right)
            try:
                verdict = llm.structured(
                    SYSTEM,
                    _prompt(row, row["answers"][first], row["answers"][second]),
                    Verdict,
                    effort="low",
                )
            except Exception:  # noqa: BLE001  (one failed verdict must not stop the run)
                tally["failed"] += 1
                continue
            winner = {"A": first, "B": second, "tie": "tie"}[verdict.closer]
            tally[winner] += 1
            if winner != "tie":
                totals[winner]["wins"] += 1
            for name, meaning, style in (
                (first, verdict.meaning_a, verdict.style_a),
                (second, verdict.meaning_b, verdict.style_b),
            ):
                totals[name]["meaning"] += min(5, max(1, meaning))
                totals[name]["style"] += min(5, max(1, style))
                totals[name]["judged"] += 1
            row.setdefault("verdicts", {})[f"{left} vs {right}"] = winner
        if on_step is not None and rows:
            on_step()

    return {
        "by": llm.name,
        "pairs": pairs,
        "engines": {
            name: {
                "meaning": round(t["meaning"] / t["judged"], 2) if t["judged"] else None,
                "style": round(t["style"] / t["judged"], 2) if t["judged"] else None,
                "wins": t["wins"],
            }
            for name, t in totals.items()
        },
    }
