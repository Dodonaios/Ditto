"""Emails from an .mbox file, the format Google Takeout exports Gmail in.

One thread is one conversation. Its participants are every address in From, To
and Cc of every message, so the consent filter sees all of them. Quoted replies
and signatures are cut: each message keeps only what its author wrote.
"""

import html
import mailbox
import re
from collections.abc import Iterator
from email import message_from_binary_file, policy
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

from .base import RawConversation, RawMessage

SOURCE = "email"

# Gmail labels for mail that is not part of the person's correspondence.
_SKIPPED_LABELS = {"spam", "trash", "drafts", "chat"}

_REPLY_PREFIX = re.compile(r"^\s*((re|fwd?|fw|απ|σχετ|πρθ|προωθ)\s*:\s*)+", re.IGNORECASE)
# The line a mail client writes above the text it quotes.
_ATTRIBUTION = re.compile(
    r"^(On .+ wrote:|Στις .+ έγραψε:|Την .+ έγραψε:|-{2,}\s*Original Message\s*-{2,}"
    r"|-{2,}\s*Forwarded message\s*-{2,}|-{2,}\s*Προωθημένο μήνυμα\s*-{2,})\s*$",
    re.IGNORECASE,
)
_TAG = re.compile(r"<(script|style)\b.*?</\1>|<[^>]+>", re.IGNORECASE | re.DOTALL)


def read(folder: Path) -> Iterator[RawConversation]:
    threads: dict[str, RawConversation] = {}
    roots: dict[str, str] = {}  # Message-ID -> thread key
    for path in sorted(folder.rglob("*.mbox")):
        box = mailbox.mbox(path, factory=_parse, create=False)
        try:
            for mail in box:
                _add(mail, threads, roots)
        finally:
            box.close()
    for thread in threads.values():
        thread.messages.sort(key=lambda message: message.timestamp)
        yield thread


def _parse(file) -> EmailMessage:
    return message_from_binary_file(file, policy=policy.default)


def _add(mail: EmailMessage, threads: dict[str, RawConversation], roots: dict[str, str]) -> None:
    labels = {label.strip().casefold() for label in str(mail.get("X-Gmail-Labels", "")).split(",")}
    if labels & _SKIPPED_LABELS:
        return
    try:
        sent = parsedate_to_datetime(str(mail["Date"]))
    except (TypeError, ValueError):
        return
    senders = _addresses(mail, "From")
    if not senders:
        return

    key = _thread_key(mail, roots)
    subject = _REPLY_PREFIX.sub("", str(mail.get("Subject", ""))).strip() or None
    thread = threads.setdefault(key, RawConversation(SOURCE, key, subject, []))
    thread.participants.update(senders, _addresses(mail, "To"), _addresses(mail, "Cc"))
    thread.messages.append(RawMessage(sent, senders[0], _own_text(mail)))


def _addresses(mail: EmailMessage, header: str) -> list[str]:
    values = [str(value) for value in mail.get_all(header, [])]
    return [address.lower() for _, address in getaddresses(values) if "@" in address]


def _thread_key(mail: EmailMessage, roots: dict[str, str]) -> str:
    """Gmail's thread id if present, otherwise follow References back to the first mail."""
    own = str(mail.get("Message-ID", "")).strip()
    gmail = str(mail.get("X-GM-THRID", "")).strip()
    if gmail:
        key = f"gmail:{gmail}"
    else:
        earlier = (
            str(mail.get("References", "")).split() or str(mail.get("In-Reply-To", "")).split()
        )
        first = earlier[0] if earlier else own
        key = roots.get(first, first) or f"{mail.get('Subject', '')}|{mail.get('Date', '')}"
    if own:
        roots[own] = key
    return key


def _own_text(mail: EmailMessage) -> str:
    body = mail.get_body(preferencelist=("plain", "html"))
    if body is None:
        return ""
    try:
        text = body.get_content()
    except (LookupError, UnicodeError):
        return ""
    if body.get_content_subtype() == "html":
        text = html.unescape(_TAG.sub(" ", text))

    kept: list[str] = []
    for line in text.splitlines():
        if _ATTRIBUTION.match(line.strip()) or line.rstrip() == "--":
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line.rstrip())
    return "\n".join(kept).strip()
