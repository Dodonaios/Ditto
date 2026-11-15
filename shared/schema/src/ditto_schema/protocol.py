"""The output protocol: how a turn of several messages is written as one text (PLAN.md 3.4).

People send bursts: three short messages instead of one long one. A turn keeps
its messages apart with a marker, so the dataset, the model, the twin API, the
web and the eval all cut a turn into messages the same way. Delays and "no
reply" are not part of the protocol yet.
"""

from .models import Message

MESSAGE_BREAK = "<|next|>"

# How a message without text appears inside a turn.
PLACEHOLDERS = {
    "voice": "[voice]",
    "image": "[image]",
    "video": "[video]",
    "sticker": "[sticker]",
    "file": "[file]",
    "media": "[media]",
}


def message_text(message: Message) -> str:
    """The text of one message as the model sees it, or "" if it has none to show."""
    if message.type == "text":
        return message.content.strip()
    placeholder = PLACEHOLDERS.get(message.type, "")
    if message.content.strip() and placeholder:  # e.g. a transcribed voice message
        return f"{placeholder} {message.content.strip()}"
    return placeholder


def join_turn(messages: list[str]) -> str:
    return MESSAGE_BREAK.join(messages)


def split_turn(text: str) -> list[str]:
    return [part.strip() for part in text.split(MESSAGE_BREAK) if part.strip()]
