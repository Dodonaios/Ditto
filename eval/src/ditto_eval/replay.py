"""Replay test: does the twin answer the way the person really did? (PLAN.md 5)

The held-out part of each conversation was never seen by the analysis, the
memory or the training. For every reply of the person in it, each engine is
given the conversation up to that point and asked to answer. Its answer is
compared with the real one. A baseline that knows only the person's name runs
the same test: the gap between the two is what the footprint taught.

This is the only step that reads the held-out part.
"""

import json
import os
import random
import threading
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import ditto_llm
from ditto_llm import LLM
from ditto_schema import DIALOG_KINDS, Message, Participants, load_split
from ditto_schema.io import read_conversations, read_messages, read_participants
from ditto_schema.protocol import join_turn, message_text, split_turn, words_of
from ditto_twin import engine, lora_engine, pick
from ditto_twin.engine import BASELINE_SYSTEM, PlainAnswer

from . import judge, metrics
from .judge import ORDERS as JUDGE_ORDERS

REPORT_FILE = "replay_report.json"
CONTEXT_TURNS = 12
SHOWN_CONTEXT_TURNS = 3
# LLM calls at once. Each waits mostly on the provider, so a few in parallel make the test
# that many times faster, at the same cost. EVAL_WORKERS=1 runs them one by one.
WORKERS = max(1, int(os.environ.get("EVAL_WORKERS", "8")))
# A call the provider was too busy for is tried again, after a growing pause.
RETRY_PAUSES = (4, 10, 25, 60)
SECONDS_PER_CALL = 3.5  # measured: about this long for one answer or one verdict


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


# The cases found so far, per data root, while its data stays the same: the estimate is asked
# for again each time an option changes on the page, and reading tens of thousands of
# messages takes seconds.
_cases: dict[str, tuple[tuple, list[Case]]] = {}


def build_cases(root: Path) -> list[Case]:
    """Every held-out turn of the subject that answers someone, with what came before it."""
    files = [
        root / "normalized" / "messages.jsonl",
        root / "normalized" / "conversations.jsonl",
        root / "split" / "split.json",
    ]
    stamp = tuple(f.stat().st_mtime_ns if f.is_file() else None for f in files)
    cached = _cases.get(str(root))
    if cached is None or cached[0] != stamp:
        cached = (stamp, _build_cases(root))
        _cases[str(root)] = cached
    return list(cached[1])


def _build_cases(root: Path) -> list[Case]:
    split = load_split(root / "split")
    if split is None:
        return []  # no replies were kept aside: nothing to test against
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
            # What the reply says in words: a photo or a sticker in it has nothing to compare,
            # and a reply that is only that is left out.
            said = [words for words in (words_of(text) for text in turn.messages) if words]
            if not any(char.isalnum() for text in said for char in text):
                continue
            cases.append(
                Case(
                    id=first.id,
                    conversation_id=conversation.conversation_id,
                    kind=conversation.kind,
                    others=[p for p in conversation.participants if p != conversation.subject],
                    context=[
                        earlier for earlier, _ in turns[max(0, index - CONTEXT_TURNS) : index]
                    ],
                    reference=said,
                )
            )
    return cases


def sample(cases: list[Case], limit: int | None, seed: int = 0) -> list[Case]:
    """At most `limit` cases, spread over the people the person answers in proportion to
    how many replies each has, so a few long chats do not fill the test. The same ones every
    time, in their order."""
    if not limit or len(cases) <= limit:
        return cases
    groups: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for index, case in enumerate(cases):
        groups[tuple(sorted(case.others))].append(index)
    shares = {key: limit * len(found) / len(cases) for key, found in groups.items()}
    quota = {key: int(share) for key, share in shares.items()}
    by_remainder = sorted(groups, key=lambda key: (quota[key] - shares[key], key))
    for key in by_remainder[: limit - sum(quota.values())]:
        quota[key] += 1
    rng = random.Random(seed)
    chosen = [i for key, found in groups.items() for i in rng.sample(found, quota[key])]
    return [cases[i] for i in sorted(chosen)]


def patiently(call: Callable[[], list[str]]) -> list[str]:
    """One engine's answer, tried again when the provider is busy."""
    return ditto_llm.patiently(call, RETRY_PAUSES)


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


def engines_for(state: engine.TwinState, llm: LLM) -> dict[str, Engine]:
    """The engines the test compares: the twin and the baseline, and with a model server
    the LoRA and the LoRA + LLM too."""
    engines: dict[str, Engine] = {
        "twin": twin_engine(state, llm),
        "baseline": baseline_engine(state.participants, llm),
    }
    if lora_engine.endpoint():
        engines["lora"] = lambda case: lora_engine.answer(state, _request(case))["messages"]
        engines["both"] = lambda case: pick.answer(state, llm, _request(case))["messages"]
    return engines


# What a run sends, roughly: Greek is about 2.5 characters a token, and each call's answer,
# with the model's thinking, a few hundred tokens. An upper estimate, shown before it runs.
CHARS_PER_TOKEN = 2.5
MEMORY_CHARS = 2500
EXAMPLE_CHARS = 1500  # the person's own past replies, shown to the twin


def estimate(
    root: Path, state: engine.TwinState, llm_name: str | None, judge: bool, limit: int | None
) -> dict:
    """How many cases, LLM calls and tokens a run would take, and about what it would cost."""
    every = build_cases(root)
    cases = sample(every, limit)
    names = ["twin", "baseline"] + (["lora", "both"] if lora_engine.endpoint() else [])
    system = len(state.system_prompt())
    calls = tokens_in = tokens_out = 0
    for case in cases:
        recent = case.context[-engine.HISTORY_TURNS :]
        context = sum(len(text) for turn in recent for text in turn.messages)
        per_call = {
            "twin": (system + MEMORY_CHARS + EXAMPLE_CHARS + context, 700),
            "baseline": (300 + context, 250),
            "both": (system + MEMORY_CHARS + EXAMPLE_CHARS + context + 600, 300),
        }
        for name in names:
            if name in per_call:  # the LoRA runs on the GPU: no LLM call
                chars, out = per_call[name]
                calls += 1
                tokens_in += chars / CHARS_PER_TOKEN
                tokens_out += out
        if judge:
            pairs = len(list(combinations(names, 2))) * JUDGE_ORDERS
            calls += pairs
            tokens_in += pairs * (1500 + min(context, 2000)) / CHARS_PER_TOKEN
            tokens_out += pairs * 300
    cost = ditto_llm.cost_usd(llm_name, int(tokens_in), int(tokens_out)) if llm_name else None
    return {
        "cases": len(cases),
        "all_cases": len(every),
        "split": load_split(root / "split") is not None,
        "engines": names,
        "calls": calls,
        "input_tokens": int(tokens_in),
        "output_tokens": int(tokens_out),
        "usd": None if cost is None else round(cost, 3),
        "minutes": max(1, round(calls * SECONDS_PER_CALL / WORKERS / 60)) if calls else 0,
    }


def run(
    root: Path,
    engines: dict[str, Engine],
    judge_llm: LLM | None = None,
    limit: int | None = None,
    seed: int = 0,
    out_dir: Path | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict:
    """Run the replay test and write the report to out_dir (root/eval by default).
    Returns the report. on_progress(done, total) follows the answers, then the verdicts."""
    names = read_participants(root / "normalized")
    cases = sample(build_cases(root), limit, seed)
    judging = judge_llm is not None and len(engines) >= 2
    total = len(cases) + (len(list(combinations(engines, 2))) * len(cases) if judging else 0)
    done = 0
    counting = threading.Lock()

    def step() -> None:
        nonlocal done
        with counting:
            done += 1
            if on_progress is not None:
                on_progress(done, total)

    if on_progress is not None:
        on_progress(0, total)

    def answer_case(case: Case) -> dict:
        answers: dict[str, list[str]] = {}
        failed: dict[str, str] = {}
        for name, answer in engines.items():
            try:
                # An engine may answer with one text that holds several messages.
                said = patiently(lambda answer=answer: answer(case))
                answers[name] = [part for text in said for part in split_turn(text)]
            except Exception as error:  # noqa: BLE001  (one failed answer must not stop the run)
                answers[name] = []
                failed[name] = type(error).__name__
        return {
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
                name: metrics.compare(answer, case.reference) for name, answer in answers.items()
            },
        }

    # Several cases at once; the rows keep the cases' order.
    rows: list[dict] = [{} for _ in cases]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        running = {pool.submit(answer_case, case): index for index, case in enumerate(cases)}
        for finished in as_completed(running):
            rows[running[finished]] = finished.result()
            step()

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
    if judging and rows:
        report["judge"] = judge.run(
            rows, list(engines), judge_llm, on_step=step, workers=WORKERS, retry=RETRY_PAUSES
        )

    out = out_dir or root / "eval"
    out.mkdir(parents=True, exist_ok=True)
    (out / REPORT_FILE).write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return report
