"""A made-up psychometric profile, for the fake LLMs of the tests. Everything is invented."""

import re

from ditto_schema.psychometrics import PsychometricSections, SituationAnswer, TraitEstimate


def profile_for(prompt: str) -> PsychometricSections:
    refs = re.findall(r"\[(m\d+)\]", prompt)[:2] or re.findall(r'"(m\d+)"', prompt)[:2]
    return PsychometricSections(
        traits=[
            TraitEstimate(
                trait="conscientiousness",
                level="high",
                certainty="medium",
                statement="Κλείνει τα πάντα από πριν.",
                evidence=refs,
            ),
            # A reference that is not in the footprint: the estimate becomes unknown.
            TraitEstimate(
                trait="neuroticism",
                level="high",
                certainty="high",
                statement="Θυμώνει.",
                evidence=["m999999"],
            ),
        ],
        situations=[
            SituationAnswer(
                situation="someone_is_late",
                answer="Ξεκινά χωρίς αυτόν.",
                certainty="high",
                evidence=refs,
            )
        ],
    )
