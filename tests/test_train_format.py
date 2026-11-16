"""How dialogs are turned into what the LoRA trains on. No GPU and no model needed here."""

from ditto_schema.protocol import MESSAGE_BREAK, chat_messages, identity_prompt
from ditto_train import lora
from ditto_train.__main__ import main as train_main


def turn(name: str, text: str, is_subject: bool = False) -> dict:
    return {"author": name.lower(), "name": name, "is_subject": is_subject, "text": text}


def test_identity_prompt_says_only_who_and_to_whom():
    prompt = identity_prompt("Άρης Δελής", ["Μυρτώ Σαρρή"])

    assert prompt.startswith("Είσαι: Άρης Δελής. Μιλάς με: Μυρτώ Σαρρή.")
    assert MESSAGE_BREAK in prompt
    assert "άγνωστος" in identity_prompt("Άρης Δελής", [])


def test_chat_messages_alternate_and_start_with_the_other_person():
    turns = [
        turn("Άρης", "ela", is_subject=True),  # nothing to answer yet: dropped
        turn("Μυρτώ", "pou eisai"),
        turn("Άρης", f"ela{MESSAGE_BREAK}nai re", is_subject=True),
        turn("Μυρτώ", "ok"),
    ]

    messages = chat_messages("Άρης", ["Μυρτώ"], turns, group=False)

    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert messages[1]["content"] == "pou eisai"
    assert messages[2]["content"] == f"ela{MESSAGE_BREAK}nai re"  # the burst is kept


def test_group_turns_say_who_wrote_and_merge_into_one_user_message():
    turns = [turn("Φώτης", "savvato olympo?"), turn("Μυρτώ", "mesa")]

    messages = chat_messages("Άρης", ["Φώτης", "Μυρτώ"], turns, group=True)

    assert [m["role"] for m in messages] == ["system", "user"]
    assert messages[1]["content"] == "Φώτης: savvato olympo?\nΜυρτώ: mesa"


def example(context: list[dict], reply: str = "nai", kind: str = "dm") -> dict:
    return {
        "subject_name": "Άρης",
        "other_names": ["Μυρτώ"],
        "kind": kind,
        "context": context,
        "reply": reply,
    }


def test_example_becomes_a_prompt_and_the_reply_to_learn():
    messages, reply = lora.to_chat(example([turn("Μυρτώ", "tha ertheis?")], reply="nai re"))

    assert messages[-1] == {"role": "user", "content": "tha ertheis?"}
    assert reply == "nai re"
    # A context that ends with the subject leaves nothing to answer.
    assert lora.to_chat(example([turn("Άρης", "ela", is_subject=True)])) is None


class FakeTokenizer:
    """One token per character: enough to check lengths, masks and truncation.

    The chat template is rendered as text (token 1 per character), the reply is token 2.
    """

    eos_token = "#"

    def apply_chat_template(self, messages, tokenize=True, add_generation_prompt=True):
        # Asking for ids here breaks on transformers 5, which returns a dict instead.
        assert tokenize is False
        return "<" * sum(len(m["content"]) for m in messages)

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": [1 if char == "<" else 2 for char in text]}


def test_loss_is_taken_only_on_the_reply():
    messages = [{"role": "user", "content": "x" * 30}]
    row = lora.encode(FakeTokenizer(), messages, "nai", max_length=100)

    assert row["input_ids"] == [1] * 30 + [2] * 4  # the reply and its end marker
    assert row["labels"] == [-100] * 30 + [2] * 4
    assert row["attention_mask"] == [1] * 34


def test_long_examples_are_cut_to_fit():
    messages = [{"role": "user", "content": "x" * 500}]
    row = lora.encode(FakeTokenizer(), messages, "y" * 200, max_length=100)

    assert len(row["input_ids"]) == 100
    assert row["labels"].count(2) == 50  # the reply gets at most half of the room
    assert len(row["labels"]) == len(row["attention_mask"]) == 100


def test_lora_command_needs_a_dataset(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DITTO_DATA_ROOT", str(tmp_path))

    assert train_main(["lora"]) == 1
    assert "dataset build" in capsys.readouterr().out
