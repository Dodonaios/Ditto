"""The Persona Model: what the analysis learned about a person, with its evidence.

It is the content of `mind_snapshot.json`. Four parts, the ones a reader wants to
inspect: what the person knows, how they write, what they prefer and how they
decide. Every item points at the messages that support it. An item with no
evidence is not kept: what the data does not show stays unknown (PLAN.md 3.3).
"""

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .models import SCHEMA_VERSION

SNAPSHOT_FILE = "mind_snapshot.json"
REPORT_FILE = "behavior_architecture.md"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KnowledgeItem(_Strict):
    topic: str  # a short label: work, family, music...
    statement: str  # one fact about the person's life or what they know
    evidence: list[str]  # message ids


class StyleProfile(_Strict):
    audience: str  # a person id from the data, or "everyone"
    summary: str  # how the person writes to this audience
    markers: list[str]  # concrete habits: words, punctuation, length, bursts
    evidence: list[str]


class Preference(_Strict):
    statement: str  # something the person likes, dislikes, values or avoids
    evidence: list[str]


class DecisionPattern(_Strict):
    pattern: str  # how the person tends to decide
    when: str  # the kind of situation in which the pattern shows
    evidence: list[str]


class PersonaSections(_Strict):
    """The part an analysis produces. Every field is required, so it can be asked of an LLM."""

    knowledge: list[KnowledgeItem]
    style: list[StyleProfile]
    preferences: list[Preference]
    decision_patterns: list[DecisionPattern]

    def items(self) -> list[KnowledgeItem | StyleProfile | Preference | DecisionPattern]:
        return [*self.knowledge, *self.style, *self.preferences, *self.decision_patterns]


class PersonaModel(PersonaSections):
    subject: str
    schema_version: str = SCHEMA_VERSION
    generated_by: str  # the model that wrote it, e.g. "anthropic:claude-opus-5-5"
    messages_analyzed: int  # train messages only


def load_persona(analysis_dir: Path) -> PersonaModel | None:
    path = analysis_dir / SNAPSHOT_FILE
    if not path.is_file():
        return None
    return PersonaModel.model_validate_json(path.read_text(encoding="utf-8"))


def save_persona(analysis_dir: Path, persona: PersonaModel) -> None:
    text = persona.model_dump_json(indent=1)
    (analysis_dir / SNAPSHOT_FILE).write_text(text + "\n", encoding="utf-8", newline="\n")
