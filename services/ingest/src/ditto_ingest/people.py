"""The consent list and the identity mapping of one subject (PLAN.md 3.1).

One file, `consent/people.json`, kept next to the raw exports and never in git:

    {
      "subject": {"id": "...", "name": "...", "aliases": {"whatsapp": ["..."], "email": ["..."]}},
      "people": [{"id": "...", "name": "...", "consent": true, "aliases": {...}}]
    }

`aliases` are the names or addresses a person appears under in each source. The
same person gets the same id everywhere. Someone who is not in the file, or has
`consent: false`, has not consented.

A group chat export shows only the members who wrote something. The filter
checks those; members who never wrote are assumed to consent (PLAN.md 3.1).
"""

import unicodedata
from pathlib import Path

from pydantic import BaseModel, ConfigDict

PEOPLE_FILE = "people.json"

# Invisible direction marks that exports put around names.
_INVISIBLE = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u2068\u2069\ufeff"))


def normalize(alias: str) -> str:
    """Compare names and addresses without case, spacing or invisible marks."""
    text = unicodedata.normalize("NFC", alias).translate(_INVISIBLE)
    text = text.replace("\u00a0", " ").replace("\u202f", " ").strip().lstrip("~").strip()
    return " ".join(text.split()).casefold()


class Person(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    consent: bool = False
    aliases: dict[str, list[str]] = {}


class People(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1"
    subject: Person
    people: list[Person] = []

    def model_post_init(self, _context) -> None:
        self._by_alias: dict[tuple[str, str], Person] = {}
        for person in [self.subject, *self.people]:
            for source, aliases in person.aliases.items():
                for alias in aliases:
                    self._by_alias[(source, normalize(alias))] = person

    def resolve(self, source: str, alias: str) -> Person | None:
        return self._by_alias.get((source, normalize(alias)))

    def has_consented(self, person: Person | None) -> bool:
        if person is None:
            return False
        return person.id == self.subject.id or person.consent


def load_people(consent_dir: Path) -> People:
    return People.model_validate_json((consent_dir / PEOPLE_FILE).read_text(encoding="utf-8"))
