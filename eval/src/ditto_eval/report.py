"""A replay report as the page shows it.

Reports written before photo-only replies left the test compared the twin with "[image]":
it could only lose. Shown now, such a report drops those rows, measures the rest again
against what the person said in words, and counts the judge's verdicts again from the rows.
The judge's 1–5 marks are kept per engine only, not per row, so they stay as they were and
the report says so. The file itself is never changed.
"""

from ditto_schema.protocol import words_of

from . import metrics


def _said(messages: list[str]) -> list[str]:
    return [words for words in (words_of(text) for text in messages) if words]


def clean(report: dict) -> dict:
    """The report with only replies that say something in words. The same report, untouched,
    when there is nothing to change."""
    rows = report.get("rows") or []
    kept: list[dict] = []
    changed = False
    for row in rows:
        reference = _said(row.get("reference") or [])
        if not any(char.isalnum() for text in reference for char in text):
            changed = True
            continue
        if reference != row.get("reference"):
            changed = True
            answers = row.get("answers") or {}
            measures = {name: metrics.compare(said, reference) for name, said in answers.items()}
            row = {**row, "reference": reference, "measures": measures}
        kept.append(row)
    if not changed:
        return report

    dropped = len(rows) - len(kept)
    out = {**report, "rows": kept, "cases": len(kept), "dropped": dropped}
    out["engines"] = {
        name: {
            **found,
            "measures": metrics.average(
                [row["measures"][name] for row in kept if name in row["measures"]]
            ),
            "failed": sum(name in (row.get("failed") or {}) for row in kept),
        }
        for name, found in (report.get("engines") or {}).items()
    }
    judged = report.get("judge")
    if judged:
        pairs: dict[str, dict[str, int]] = {}
        for pair in judged.get("pairs") or {}:
            left, right = pair.split(" vs ")
            tally = {left: 0, right: 0, "tie": 0, "failed": 0}
            for row in kept:
                winner = (row.get("verdicts") or {}).get(pair)
                tally[winner if winner in tally else "failed"] += 1
            pairs[pair] = tally
        out["judge"] = {
            **judged,
            "pairs": pairs,
            "engines": {
                name: {
                    **found,
                    "wins": sum(
                        tally.get(name, 0)
                        for pair, tally in pairs.items()
                        if name in pair.split(" vs ")
                    ),
                }
                for name, found in (judged.get("engines") or {}).items()
            },
            # The 1–5 marks are averages over every row the judge read, dropped ones too.
            "marks_include_dropped": dropped > 0,
        }
    return out
