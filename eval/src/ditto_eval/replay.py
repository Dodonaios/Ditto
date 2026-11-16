"""Replay test: does the twin answer the way the person really did? (PLAN.md 5)

The held-out part of each conversation was never seen by the analysis, the
memory or the training. For every reply of the person in it, each engine is
given the conversation up to that point and asked to answer. Its answer is
compared with the real one. A baseline that knows only the person's name runs
the same test: the gap between the two is what the footprint taught.

This is the only step that reads the held-out part.
"""

import json
import random
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from ditto_llm import LLM
from ditto_schema import DIALOG_KINDS, Message, Participants, load_split
from ditto_schema.io import read_conversations, read_messages, read_participants
from ditto_schema.protocol import join_turn, message_text, split_turn
from ditto_twin import engine

from . import judge, metrics

REPORT_FILE = "replay_report.json"
CONTEXT_TURNS = 12
SHOWN_CONTEXT_TURNS = 3

BASELINE_SYSTEM = """\
You are {name}, chatting on a messaging app. Answer the last message as {name} would. \
People often send several short messages in a row: put each one separately in `messages`.
"""


class PlainAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[str]


@dataclass
class Turn:
    author: str | None
    is_subject: bool
    messages: list[str]

    @property
    def text(self) -> str:
        return join_turn(self.messages)


@dataclass
class Case:
    """One held-out reply of the person, and the conversation that led to it."""

    id: str
    conversation_id: str
    kind: str
    others: list[str]
    context: list[Turn]
    reference: list[str]


Engine = Callable[[Case], list[str]]


def _turns(messages: list[Message]) -> list[tuple[Turn, Message]]:
    grouped: list[tuple[Turn, Message]] = []
    for message in messages:
        text = message_text(message)
        if message.type == "system" or message.author is None or not text:
            continue
        if grouped and grouped[-1][0].author == message.author:
            grouped[-1][0].messages.append(text)
        else:
            grouped.append((Turn(message.author, message.is_subject, [text]), message))
    return grouped


def build_cases(root: Path) -> list[Case]:
    """Every held-out turn of the subject that answers someone, with what came before it."""
    split = load_split(root / "split")
    by_conversation: dict[str, list[Message]] = defaultdict(list)
    for message in read_messages(root / "normalized"):
        by_conversation[message.conversation_id].append(message)

    cases = []
    for conversation in read_conversations(root / "normalized"):
        if conversation.kind not in DIALOG_KINDS:
            continue
        ordered = sorted(by_conversation[conversation.conversation_id], key=lambda m: m.sequence)
        turns = _turns(ordered)
        for index, (turn, first) in enumerate(turns):
            held_out = not split.in_train(first.conversation_id, first.sequence)
            if not (turn.is_subject and held_out and index > 0):
                continue
            if not any(char.isalnum() for char in turn.text):
                continue  # a reply that is only a photo or a sticker has nothing to compare
            cases.append(
                Case(
                    id=first.id,
                    conversation_id=conversation.conversation_id,
                    kind=conversation.kind,
                    others=[p for p in conversation.participants if p != conversation.subject],
                    context=[
                        earlier for earlier, _ in turns[max(0, index - CONTEXT_TURNS) : index]
                    ],
                    reference=list(turn.messages),
                )
            )
    return cases


def _request(case: Case) -> engine.ChatRequest:
    """The case as a chat request: the last turn of the others is the message to answer."""
    *earlier, last = case.context
    return engine.ChatRequest(
        interlocutor=last.author if not last.is_subject else (case.others or [None])[0],
        history=[
            engine.Turn(role="twin" if turn.is_subject else "them", text=turn.text)
            for turn in earlier
        ],
        message=last.text,
    )


def twin_engine(state: engine.TwinState, llm: LLM) -> Engine:
    """The basic engine of the twin: Persona Model and memory."""
    return lambda case: engine.answer(state, llm, _request(case))["messages"]


def baseline_engine(names: Participants, llm: LLM) -> Engine:
    """The same LLM, told only the person's name: no Persona Model, no memory."""

    def answer(case: Case) -> list[str]:
        lines = [
            f"{'you' if turn.is_subject else names.name(turn.author)}: {turn.text}"
            for turn in case.context
        ]
        prompt = "The conversation so far:\n" + "\n".join(lines) + "\n\nAnswer now."
        result = llm.structured(
            BASELINE_SYSTEM.format(name=names.subject.name), prompt, PlainAnswer, effort="medium"
        )
        return [m.strip() for m in result.messages if m.strip()]

    return answer


def run(
    root: Path,
    engines: dict[str, Engine],
    judge_llm: LLM | None = None,
    limit: int | None = None,
    seed: int = 0,
) -> dict:
    """Run the replay test and write root/eval/replay_report.json. Returns the report."""
    names = read_participants(root / "normalized")
    cases = build_cases(root)
    if limit and len(cases) > limit:
        cases = random.Random(seed).sample(cases, limit)

    rows = []
    for case in cases:
        answers: dict[str, list[str]] = {}
        failed: dict[str, str] = {}
        for name, answer in engines.items():
            try:
                # An engine may answer with one text that holds several messages.
                answers[name] = [part for text in answer(case) for part in split_turn(text)]
            except Exception as error:  # noqa: BLE001  (one failed answer must not stop the run)
                answers[name] = []
                failed[name] = type(error).__name__
        rows.append(
            {
                "id": case.id,
                "kind": case.kind,
                "with": [names.name(other) for other in case.others],
                "context": [
                    {
                        "author": names.name(turn.author),
                        "is_subject": turn.is_subject,
                        "messages": turn.messages,
                    }
                    for turn in case.context[-SHOWN_CONTEXT_TURNS:]
                ],
                "reference": case.reference,
                "answers": answers,
                "failed": failed,
                "measures": {
                    name: metrics.compare(answer, case.reference)
                    for name, answer in answers.items()
                },
            }
        )

    report = {
        "subject": names.subject.name,
        "cases": len(rows),
        "engines": {
            name: {
                "measures": metrics.average([row["measures"][name] for row in rows]),
                "failed": sum(name in row["failed"] for row in rows),
            }
            for name in engines
        },
        "judge": None,
        "rows": rows,
    }
    if judge_llm is not None and len(engines) >= 2 and rows:
        report["judge"] = judge.run(rows, list(engines), judge_llm, seed)

    out = root / "eval"
    out.mkdir(exist_ok=True)
    (out / REPORT_FILE).write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return report
