"""The consent list, from what the person ticks on the page, and back.

On the page every name or address found in the exports is a row. The person
writes who it is, ticks whether they consented, and marks the rows that are
themselves. Rows with the same name are the same person across sources.
"""

import re
import unicodedata

from pydantic import BaseModel

from ditto_ingest.people import People, Person, normalize

# Greek to Latin letters, only to make readable ids. Names themselves stay as written.
_GREEK = dict(
    zip(
        "αβγδεζηθικλμνξοπρσςτυφχψω",
        "a b g d e z i th i k l m n x o p r s s t y f ch ps o".split(),
        strict=True,
    )
)


class Row(BaseModel):
    source: str
    alias: str
    name: str = ""
    consent: bool = False
    me: bool = False


class ConsentError(ValueError):
    pass


def slug(name: str) -> str:
    text = unicodedata.normalize("NFD", name.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = "".join(_GREEK.get(char, char) for char in text)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _unique(base: str, taken: set[str]) -> str:
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}-{number}", number + 1
    taken.add(candidate)
    return candidate


def build_people(rows: list[Row], previous: People | None = None) -> People:
    """The consent list for these rows. Ids of people already known are kept."""
    mine = [row for row in rows if row.me]
    if not mine:
        raise ConsentError("Σημείωσε ποιο όνομα ή ποια διεύθυνση είσαι εσύ.")
    known = {}
    if previous is not None:
        known = {normalize(p.name): p.id for p in [previous.subject, *previous.people]}

    def aliases(group: list[Row]) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for row in group:
            found.setdefault(row.source, []).append(row.alias)
        return found

    taken: set[str] = set()
    subject_name = next((row.name.strip() for row in mine if row.name.strip()), mine[0].alias)
    subject_id = _unique(known.get(normalize(subject_name)) or slug(subject_name) or "me", taken)
    subject = Person(id=subject_id, name=subject_name, consent=True, aliases=aliases(mine))

    groups: dict[str, list[Row]] = {}
    for row in rows:
        if not row.me:
            groups.setdefault(normalize(row.name.strip() or row.alias), []).append(row)
    people = []
    for number, group in enumerate(groups.values(), start=1):
        name = group[0].name.strip() or group[0].alias
        base = known.get(normalize(name)) or slug(name) or f"person-{number}"
        people.append(
            Person(
                id=_unique(base, taken),
                name=name,
                # One person, one answer: if any of their rows is not ticked, no consent.
                consent=all(row.consent for row in group),
                aliases=aliases(group),
            )
        )
    return People(subject=subject, people=people)


def rows_for(scan: dict, current: People | None) -> list[Row]:
    """The rows of the page, filled in from the current consent list where it knows a name."""
    rows = []
    for source, found in scan["sources"].items():
        for item in found:
            alias = item["alias"]
            person = current.resolve(source, alias) if current is not None else None
            if person is not None:
                me = person.id == current.subject.id
                rows.append(
                    Row(
                        source=source,
                        alias=alias,
                        name=person.name,
                        consent=me or person.consent,
                        me=me,
                    )
                )
            else:
                me = current is None and alias == scan["suggested"].get(source)
                rows.append(
                    Row(source=source, alias=alias, name="" if "@" in alias else alias, me=me)
                )
    return rows
