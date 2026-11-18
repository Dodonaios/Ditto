"""Footprint -> psychometric profile (PLAN.md 3.3, the internal questionnaire).

The LLM answers, for the person, a short Big Five and what they do in a few common
situations, from the same train messages as the Persona Model. Each answer cites the
messages that show it; without them it is "unknown". The profile is for people to
read: it is never given to the twin and never used in training.
"""

from collections.abc import Callable

from ditto_llm import LLM
from ditto_schema.psychometrics import (
    SITUATIONS,
    TRAITS,
    PsychometricProfile,
    PsychometricSections,
    SituationAnswer,
    TraitEstimate,
)

from .analyzer import Corpus

_SITUATION_LINES = "\n".join(f"- {key}: when {text}" for key, text in SITUATIONS.items())

SYSTEM = f"""\
You estimate a short psychometric profile of one person, the subject, from their own \
digital footprint: chats, emails, documents and notes. People will read it beside the \
person's Persona Model. It is not used to make anyone behave in any way.

The footprint is given as conversations. Each line is one message:
  [reference] date time author: text
The subject's lines are marked with * after the author.

Produce two lists.

traits: one item for each of the Big Five traits: {", ".join(TRAITS)}. Give the level \
the messages show ("low", "medium" or "high"), how certain you are ("low", "medium" or \
"high"), and in statement what in the messages shows it. If the messages do not show a \
trait, its level is "unknown", its certainty "low", and its evidence empty.

situations: one item for each of these situations, saying what the subject actually \
does in it:
{_SITUATION_LINES}
If the messages never show the subject in a situation, leave answer empty, certainty \
"low" and evidence empty.

Rules:
- Every estimate cites as evidence the references of the messages that show it, between \
one and six of them. Use only references that appear in the footprint.
- Base it on what the subject wrote or did, not on what others say about them.
- Describe only what the messages show. Do not guess from age, gender, job or any group \
the subject belongs to. No diagnoses of any kind.
- Write statements and answers in the language the subject mostly writes in, short \
and specific.
"""

MERGE_SYSTEM = """\
You are given several partial psychometric profiles of the same person, each built from \
a different part of their footprint, as JSON. Merge them into one, with one item per \
trait and one per situation.

- Where the parts agree, keep the level and the union of their evidence, at most six \
references.
- Where they disagree, keep the level with the stronger evidence and lower the certainty.
- Do not add anything that is not in the parts. Keep the evidence references exactly as \
written, and the language of the statements.
"""

Progress = Callable[[int, int], None]


def calls(corpus: Corpus) -> int:
    """LLM calls a profile takes: one per batch, and one to merge them when there are several."""
    batches = len(list(corpus.batches()))
    return batches + (1 if batches > 1 else 0)


def profile(corpus: Corpus, llm: LLM, progress: Progress | None = None) -> PsychometricProfile:
    batches = list(corpus.batches())
    total = calls(corpus)
    if progress:
        progress(0, total)
    parts = []
    for batch in batches:
        parts.append(
            llm.structured(
                SYSTEM,
                f"The subject's id is {corpus.subject}.\n\nThe footprint:\n\n{batch}",
                PsychometricSections,
            )
        )
        if progress:
            progress(len(parts), total)
    if len(parts) == 1:
        sections = parts[0]
    else:
        merged = "\n\n".join(part.model_dump_json() for part in parts)
        sections = llm.structured(MERGE_SYSTEM, merged, PsychometricSections)
        if progress:
            progress(total, total)
    return _checked(sections, corpus, llm.name)


def _checked(sections: PsychometricSections, corpus: Corpus, by: str) -> PsychometricProfile:
    """One item per trait and per situation, in a fixed order. Evidence is kept only when it
    points at real messages; an estimate left with none becomes unknown."""
    traits = {item.trait: item for item in sections.traits}
    situations = {item.situation: item for item in sections.situations}
    kept_traits = []
    for name in TRAITS:
        item = traits.get(name)
        evidence = corpus.message_ids(item.evidence) if item else []
        if item is None or not evidence or item.level == "unknown":
            kept_traits.append(
                TraitEstimate(
                    trait=name, level="unknown", certainty="low", statement="", evidence=[]
                )
            )
        else:
            kept_traits.append(item.model_copy(update={"evidence": evidence}))
    kept_situations = []
    for name in SITUATIONS:
        item = situations.get(name)
        evidence = corpus.message_ids(item.evidence) if item else []
        if item is None or not evidence or not item.answer.strip():
            kept_situations.append(
                SituationAnswer(situation=name, answer="", certainty="low", evidence=[])
            )
        else:
            kept_situations.append(item.model_copy(update={"evidence": evidence}))
    return PsychometricProfile(
        subject=corpus.subject, generated_by=by, traits=kept_traits, situations=kept_situations
    )
