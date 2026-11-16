"""Who appears in the exports, before there is a consent list: for the person to decide.

Runs the connectors and writes nothing. It returns every name or address that
takes part in a conversation, per source, with how many messages it wrote and
in how many conversations it appears. The consent filter needs all of them:
someone who only received an email still takes part in it.
"""

from collections import Counter, defaultdict
from pathlib import Path

from .connectors import CONNECTORS
from .people import normalize


def scan(raw: Path) -> dict:
    """{"sources": {source: [{"alias", "messages", "conversations"}]}, "suggested": {source: alias}}

    The suggested alias of each source is the one in the most conversations: in a
    person's own export, that is almost always the person. On a tie there is none.
    """
    sources: dict[str, list[dict]] = {}
    suggested: dict[str, str] = {}
    errors: dict[str, str] = {}
    for source, (folder, read) in CONNECTORS.items():
        if not (raw / folder).is_dir():
            continue
        shown: dict[str, str] = {}  # normalized alias -> the first spelling seen
        messages: Counter = Counter()
        conversations: dict[str, set[str]] = defaultdict(set)
        try:
            for conversation in read(raw / folder):
                authors = {m.author for m in conversation.messages if m.author}
                for alias in conversation.participants | authors:
                    key = normalize(alias)
                    if not key:
                        continue
                    shown.setdefault(key, alias.strip())
                    conversations[key].add(conversation.key)
                for message in conversation.messages:
                    if message.author and normalize(message.author):
                        messages[normalize(message.author)] += 1
        except Exception as error:  # noqa: BLE001
            # As in the pipeline: a file the connector cannot read stops this source only.
            errors[source] = type(error).__name__
        if not shown:
            continue
        rows = [
            {
                "alias": shown[key],
                "messages": messages[key],
                "conversations": len(conversations[key]),
            }
            for key in shown
        ]
        rows.sort(key=lambda row: (-row["conversations"], -row["messages"], row["alias"]))
        sources[source] = rows
        # Only when one alias is clearly in more conversations than any other: with a
        # single chat there is no telling who exported it, and a wrong guess is worse.
        if len(rows) == 1 or rows[0]["conversations"] > rows[1]["conversations"]:
            suggested[source] = rows[0]["alias"]
    return {"sources": sources, "suggested": suggested, "errors": errors}
