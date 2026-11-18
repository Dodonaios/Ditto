"""The psychometric profile: a short Big Five, and what the person does in a few common
situations, estimated from their own messages (PLAN.md 3.3, the internal questionnaire).

It sits beside the Persona Model, in `psychometrics.json`, for people to read. Every
answer has a level of certainty and the messages behind it, or it stays "unknown".
It is never given to the twin and never used in training: a label must not become
the way the twin behaves. No diagnoses of any kind.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .models import SCHEMA_VERSION

PROFILE_FILE = "psychometrics.json"

Trait = Literal["openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"]
TRAITS: tuple[Trait, ...] = (
    "openness",
    "conscientiousness",
    "extraversion",
    "agreeableness",
    "neuroticism",
)

Situation = Literal[
    "someone_is_late",
    "criticised",
    "asked_a_favour",
    "under_pressure",
    "someone_upset",
    "disagrees",
]
# What each situation is, as the analysis is asked about it.
SITUATIONS: dict[Situation, str] = {
    "someone_is_late": "someone is late or does not keep to what was agreed",
    "criticised": "they are criticised or blamed",
    "asked_a_favour": "someone asks them for a favour or for money",
    "under_pressure": "they are under pressure or short of time",
    "someone_upset": "someone close to them is upset or worried",
    "disagrees": "they disagree with someone",
}

Level = Literal["low", "medium", "high", "unknown"]
Certainty = Literal["low", "medium", "high"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TraitEstimate(_Strict):
    trait: Trait
    level: Level
    certainty: Certainty
    statement: str  # what in the messages shows it, in the person's language
    evidence: list[str]  # message ids


class SituationAnswer(_Strict):
    situation: Situation
    answer: str  # what the person does, as the messages show it; empty when unknown
    certainty: Certainty
    evidence: list[str]


class PsychometricSections(_Strict):
    """The part an analysis produces. Every field is required, so it can be asked of an LLM."""

    traits: list[TraitEstimate]
    situations: list[SituationAnswer]


class PsychometricProfile(PsychometricSections):
    subject: str
    schema_version: str = SCHEMA_VERSION
    generated_by: str


def load_profile(analysis_dir: Path) -> PsychometricProfile | None:
    path = analysis_dir / PROFILE_FILE
    if not path.is_file():
        return None
    return PsychometricProfile.model_validate_json(path.read_text(encoding="utf-8"))


def save_profile(analysis_dir: Path, profile: PsychometricProfile) -> None:
    text = profile.model_dump_json(indent=1)
    (analysis_dir / PROFILE_FILE).write_text(text + "\n", encoding="utf-8", newline="\n")
