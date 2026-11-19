"""Footprint -> Persona Model (PLAN.md 3.3).

Reads only the train part of the split. The model sees each message with a
short reference (m1, m2, ...) and must cite those references as evidence.
References it invents are dropped, and an item left with no evidence is dropped
with them: what the data does not show stays unknown.
"""

import os
import threading
from collections import defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ditto_llm
from ditto_llm import LLM
from ditto_schema import Conversation, Message, Split, load_split
from ditto_schema.io import read_conversations, read_messages
from ditto_schema.persona import (
    REPORT_FILE,
    PersonaModel,
    PersonaSections,
    save_persona,
)
from ditto_schema.protocol import message_text
from ditto_schema.psychometrics import PsychometricProfile, save_profile

# Roughly 150k tokens of Greek text per request: far inside a 1M context window.
BATCH_CHARS = 400_000
# Batches read at once. Each is a long call that mostly waits on the provider: a few together
# make a large analysis that many times faster, at the same cost. The Persona Model and the
# psychometric profile also run side by side. ANALYZE_WORKERS=1 reads one batch at a time.
WORKERS = max(1, int(os.environ.get("ANALYZE_WORKERS", "2")))

SYSTEM = """\
You build a Persona Model of one person, the subject, from their own digital \
footprint: chats, emails, documents and notes. A twin of this person will use the \
model to answer, write and decide as they would, and people will read it to check \
that it is right.

The footprint is given as conversations. Each line is one message:
  [reference] date time author: text
The subject's lines are marked with * after the author. Other authors are the \
people the subject talks to. A turn may hold placeholders such as [image].

Produce four lists.

knowledge: facts about the subject's life and what they know: work, people and \
how they relate to them, places, skills, interests, events. One fact per item, \
with a short topic label.

style: how the subject writes. One profile for each person or group they write to \
often, with the audience set to that author's id as it appears in the data, and \
one profile with audience "everyone" for what stays constant. Also add a profile \
for emails and one for documents or notes if their style differs, with audience \
"emails" or "notes". Markers are concrete, observable habits: script (for example \
Greek in Latin letters), case, punctuation, message length, bursts of short \
messages, recurring words, emoji, humour. Also list, each as its own marker that \
starts with "Move:", what the subject does again and again in a reply to this \
audience: for example "Move: closes with a short instruction", "Move: answers thanks \
by brushing it off", "Move: answers teasing with one dry line". Only moves seen in \
more than one reply.

preferences: what the subject likes, dislikes, values, avoids or insists on.

decision_patterns: how the subject decides. Describe the pattern itself, and the \
kind of situation in which it shows. Prefer patterns seen in more than one decision.

Rules:
- Every item cites as evidence the references of the messages that show it, between \
one and six of them. Use only references that appear in the footprint.
- Describe only what the messages show. Do not guess, do not add general knowledge \
about people, and leave out anything you cannot support. No diagnoses of any kind.
- Base items on what the subject wrote or did. What other people say counts only \
as context.
- Write every statement in the language the subject mostly writes in. Keep quoted \
words exactly as written.
- Be specific. "Buys the cheap option first to test whether he will use it" is \
useful. "Is careful with money" is not.
"""

MERGE_SYSTEM = """\
You are given several partial Persona Models of the same person, each built from a \
different part of their footprint, as JSON. Merge them into one.

- Combine items that say the same thing into one item, and keep the union of their \
evidence, at most six references per item.
- Keep items that appear in only one part.
- If two items disagree, keep both and make each one say when it applies.
- Do not add anything that is not in the parts. Keep the evidence references exactly \
as written. Keep the language of the statements.
"""


class Corpus:
    """The train messages, numbered, in the form the model reads."""

    def __init__(self, conversations: list[Conversation], messages: list[Message], split: Split):
        self.subject = conversations[0].subject if conversations else ""
        self._by_ref: dict[str, Message] = {}
        self._blocks: list[str] = []

        grouped: dict[str, list[Message]] = defaultdict(list)
        for message in messages:
            if split.in_train(message.conversation_id, message.sequence):
                grouped[message.conversation_id].append(message)

        for conversation in conversations:
            lines = []
            for message in sorted(grouped[conversation.conversation_id], key=lambda m: m.sequence):
                text = message_text(message)
                if message.type == "system" or not text:
                    continue
                ref = f"m{len(self._by_ref) + 1}"
                self._by_ref[ref] = message
                author = f"{message.author}*" if message.is_subject else message.author
                lines.append(f"[{ref}] {message.timestamp:%Y-%m-%d %H:%M} {author}: {text}")
            if lines:
                others = [p for p in conversation.participants if p != conversation.subject]
                header = (
                    f"## {conversation.source}, {conversation.kind}"
                    f"{', with ' + ', '.join(others) if others else ''}"
                    f"{', title: ' + conversation.title if conversation.title else ''}"
                )
                self._blocks.append(header + "\n" + "\n".join(lines))

    def __len__(self) -> int:
        return len(self._by_ref)

    def batches(self, max_chars: int = BATCH_CHARS) -> Iterator[str]:
        """Whole conversations, packed into as few requests as the size limit allows."""
        current: list[str] = []
        size = 0
        for block in self._blocks:
            if current and size + len(block) > max_chars:
                yield "\n\n".join(current)
                current, size = [], 0
            current.append(block)
            size += len(block)
        if current:
            yield "\n\n".join(current)

    def message_ids(self, refs: list[str]) -> list[str]:
        """Real message ids for the references that exist, in order, without repeats."""
        ids = [
            self._by_ref[ref.strip("[] ")].id for ref in refs if ref.strip("[] ") in self._by_ref
        ]
        return list(dict.fromkeys(ids))


# Told how many calls to the LLM are done, out of how many: (done, total).
Progress = Callable[[int, int], None]


def calls(corpus: Corpus) -> int:
    """LLM calls one reading takes: one per batch, and one to merge them when there are several."""
    batches = len(list(corpus.batches()))
    return batches + (1 if batches > 1 else 0)


def read_batches[T](
    corpus: Corpus,
    llm: LLM,
    system: str,
    schema: type[T],
    progress: Progress | None,
    total: int,
) -> list[T]:
    """Every batch read by the model, several at once, in their order. A call the provider is
    too busy for is tried again: a rate limit no longer loses an analysis already paid for."""
    batches = list(corpus.batches())
    done = 0
    counting = threading.Lock()

    def read(batch: str) -> T:
        nonlocal done
        prompt = f"The subject's id is {corpus.subject}.\n\nThe footprint:\n\n{batch}"
        part = ditto_llm.patiently(lambda: llm.structured(system, prompt, schema))
        with counting:
            done += 1
            if progress:
                progress(done, total)
        return part

    with ThreadPoolExecutor(max_workers=max(1, min(WORKERS, len(batches)))) as pool:
        return list(pool.map(read, batches))


def analyze(corpus: Corpus, llm: LLM, progress: Progress | None = None) -> PersonaModel:
    total = calls(corpus)
    if progress:
        progress(0, total)
    parts = read_batches(corpus, llm, SYSTEM, PersonaSections, progress, total)
    if len(parts) == 1:
        sections = parts[0]
    else:
        merged = "\n\n".join(part.model_dump_json() for part in parts)
        sections = ditto_llm.patiently(
            lambda: llm.structured(MERGE_SYSTEM, merged, PersonaSections)
        )
        if progress:
            progress(total, total)

    kept: dict[str, list] = {}
    for name in PersonaSections.model_fields:
        kept[name] = []
        for item in getattr(sections, name):
            item.evidence = corpus.message_ids(item.evidence)
            if item.evidence:
                kept[name].append(item)
    return PersonaModel(
        subject=corpus.subject, generated_by=llm.name, messages_analyzed=len(corpus), **kept
    )


def render_report(persona: PersonaModel) -> str:
    """The Persona Model as a page for people: behavior_architecture.md."""
    lines = [
        f"# Persona Model: {persona.subject}",
        "",
        f"Built by {persona.generated_by} from {persona.messages_analyzed} messages "
        "(train part of the split only). The number after each line is how many "
        "messages support it; the messages themselves are listed in mind_snapshot.json.",
        "",
        "## Knowledge",
        "",
    ]
    by_topic: dict[str, list] = defaultdict(list)
    for item in persona.knowledge:
        by_topic[item.topic].append(item)
    for topic, items in by_topic.items():
        lines.append(f"**{topic}**")
        lines += [f"- {item.statement} ({len(item.evidence)})" for item in items]
        lines.append("")
    lines += ["## Style", ""]
    for profile in persona.style:
        lines.append(f"**{profile.audience}**: {profile.summary} ({len(profile.evidence)})")
        lines += [f"- {marker}" for marker in profile.markers]
        lines.append("")
    lines += ["## Preferences", ""]
    lines += [f"- {item.statement} ({len(item.evidence)})" for item in persona.preferences]
    lines += ["", "## Decision patterns", ""]
    for item in persona.decision_patterns:
        lines.append(f"- **{item.pattern}** When: {item.when} ({len(item.evidence)})")
    return "\n".join(lines) + "\n"


# For the cost shown before an analysis starts. Both err on the high side: Greek text
# takes more tokens per character than English, and reasoning adds to every answer.
CHARS_PER_TOKEN = 2.5
OUTPUT_TOKENS_PER_CALL = 16_000
MERGE_CHARS_PER_PART = 8_000
PROFILE_OUTPUT_TOKENS_PER_CALL = 6_000  # the psychometric profile: a short answer


def _corpus(root: Path) -> Corpus:
    split = load_split(root / "split")
    if split is None:
        raise FileNotFoundError("No split: run the split step first.")
    conversations = read_conversations(root / "normalized")
    return Corpus(conversations, list(read_messages(root / "normalized")), split)


def _cost(corpus: Corpus, system: str, merge_system: str, output_per_call: int) -> dict:
    batches = list(corpus.batches())
    chars = sum(len(system) + len(batch) + 100 for batch in batches)
    calls = len(batches)
    if len(batches) > 1:
        chars += len(merge_system) + MERGE_CHARS_PER_PART * len(batches)
        calls += 1
    return {
        "calls": calls,
        "input_tokens": int(chars / CHARS_PER_TOKEN),
        "output_tokens": output_per_call * calls,
    }


def estimate(root: Path) -> dict:
    """What an analysis of root would send, without calling anything: calls and tokens.
    The analysis builds the Persona Model and the psychometric profile; the profile alone
    is under "psychometrics", for a twin analysed before it existed."""
    from . import psychometrics

    corpus = _corpus(root)
    persona = _cost(corpus, SYSTEM, MERGE_SYSTEM, OUTPUT_TOKENS_PER_CALL)
    profile = _cost(
        corpus, psychometrics.SYSTEM, psychometrics.MERGE_SYSTEM, PROFILE_OUTPUT_TOKENS_PER_CALL
    )
    return {
        "messages": len(corpus),
        **{key: persona[key] + profile[key] for key in persona},
        "psychometrics": profile,
    }


def run(root: Path, llm: LLM, progress: Progress | None = None) -> PersonaModel:
    """Analyze root/normalized (train part only) and write root/analysis: the Persona
    Model and the psychometric profile, side by side. Each is saved as soon as it is ready,
    so one that fails does not lose the other."""
    from . import psychometrics

    corpus = _corpus(root)
    total = calls(corpus) + psychometrics.calls(corpus)
    done = {"persona": 0, "profile": 0}
    counting = threading.Lock()

    def part(name: str) -> Progress:
        def report(count: int, _total: int) -> None:
            with counting:
                done[name] = count
                if progress:
                    progress(sum(done.values()), total)

        return report

    with ThreadPoolExecutor(max_workers=2) as pool:
        reading = pool.submit(analyze, corpus, llm, part("persona"))
        profiling = pool.submit(psychometrics.profile, corpus, llm, part("profile"))
        failed: Exception | None = None
        try:
            persona = reading.result()
            save_persona(root / "analysis", persona)
            (root / "analysis" / REPORT_FILE).write_text(
                render_report(persona), encoding="utf-8", newline="\n"
            )
        except Exception as error:  # noqa: BLE001  (raised below, after the profile is kept)
            failed = error
        save_profile(root / "analysis", profiling.result())
    if failed is not None:
        raise failed
    return persona


def run_psychometrics(
    root: Path, llm: LLM, progress: Progress | None = None
) -> PsychometricProfile:
    """Only the psychometric profile, for a twin whose Persona Model is already built."""
    from . import psychometrics

    profile = psychometrics.profile(_corpus(root), llm, progress)
    save_profile(root / "analysis", profile)
    return profile
