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


def words_of(text: str) -> str:
    """What a message says in words, from its text as message_text gives it: a photo or a
    sticker says nothing, a voice message says what was transcribed of it."""
    for placeholder in PLACEHOLDERS.values():
        if text == placeholder:
            return ""
        if text.startswith(placeholder + " "):
            return text[len(placeholder) + 1 :].strip()
    return text


def join_turn(messages: list[str]) -> str:
    return MESSAGE_BREAK.join(messages)


def split_turn(text: str) -> list[str]:
    return [part.strip() for part in text.split(MESSAGE_BREAK) if part.strip()]


def identity_prompt(subject_name: str, other_names: list[str]) -> str:
    """The only thing the model is told about who it is: a name, and who it is talking to.

    The same text is used when the model is trained and when it is asked, so the
    two always match. Nothing about personality goes here (PLAN.md 3.6).
    """
    others = ", ".join(other_names) if other_names else "άγνωστος"
    return (
        f"Είσαι: {subject_name}. Μιλάς με: {others}. "
        f"Όταν στέλνεις πολλά μηνύματα στη σειρά, τα χωρίζεις με {MESSAGE_BREAK}."
    )


def chat_messages(
    subject_name: str, other_names: list[str], turns: list[dict], group: bool
) -> list[dict[str, str]]:
    """Turns as chat messages: the subject is the assistant, everyone else the user.

    Each turn is {"name", "is_subject", "text"}. Chat templates want the roles to
    alternate and to start with the user, so turns of several people in a row
    become one user message, and anything the subject said before the first
    message of someone else is dropped. In a group, each line says who wrote it.
    """
    messages = [{"role": "system", "content": identity_prompt(subject_name, other_names)}]
    for turn in turns:
        role = "assistant" if turn["is_subject"] else "user"
        text = (
            turn["text"] if role == "assistant" or not group else f"{turn['name']}: {turn['text']}"
        )
        if role == "assistant" and len(messages) == 1:
            continue
        if messages[-1]["role"] == role:
            messages[-1]["content"] += "\n" + text
        else:
            messages.append({"role": role, "content": text})
    return messages
