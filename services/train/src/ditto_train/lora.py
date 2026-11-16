"""LoRA v0 on Llama-Krikri-8B-Instruct, from the dialog dataset (PLAN.md 3.5).

Sized for one 8 GB GPU: the base model is loaded in 4 bits, one example at a
time, with gradient checkpointing. The loss is taken only on the subject's
reply: the model learns to answer like the person, not to imitate the others.

A person starts this, on a machine with a GPU:

    docker compose --profile lora run --rm train-lora

The heavy libraries are imported inside the functions, so the rest of the
package (and its tests) work on a machine that has none of them.
"""

import json
import os
from pathlib import Path

from ditto_schema.protocol import chat_messages

DIALOGS_FILE = "dialogs_v0.jsonl"
OUTPUT_DIR = "lora_v0"
DEFAULT_BASE_MODEL = "ilsp/Llama-Krikri-8B-Instruct"


def setting(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


def load_examples(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def to_chat(example: dict) -> tuple[list[dict[str, str]], str] | None:
    """(the messages the model sees, the reply it must give), or None if nothing to answer."""
    messages = chat_messages(
        example["subject_name"],
        example["other_names"],
        example["context"],
        group=example["kind"] == "group",
    )
    if messages[-1]["role"] != "user":
        return None
    return messages, example["reply"]


def prompt_text(tokenizer, messages: list[dict[str, str]]) -> str:
    """The chat as the model sees it, up to where its answer starts.

    Rendered as text and tokenized separately: with tokenize=True, transformers 4
    returns a list of ids and transformers 5 a dict, and this way works with both.
    """
    return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)


def encode(tokenizer, messages: list[dict[str, str]], reply: str, max_length: int) -> dict:
    """Token ids, with labels only on the reply. Too long: the oldest context is cut."""
    # The template already holds the start-of-text token: none is added here.
    prompt = tokenizer(prompt_text(tokenizer, messages), add_special_tokens=False)["input_ids"]
    answer = tokenizer(reply + tokenizer.eos_token, add_special_tokens=False)["input_ids"]
    answer = answer[: max_length // 2]
    room = max_length - len(answer)
    if len(prompt) > room:
        # Keep the start (who you are, who you talk to) and the most recent turns.
        head = prompt[: room // 4]
        prompt = head + prompt[len(prompt) - (room - len(head)) :]
    return {
        "input_ids": prompt + answer,
        "attention_mask": [1] * (len(prompt) + len(answer)),
        "labels": [-100] * len(prompt) + answer,
    }


def load_base_model(base_model: str):
    """The base model in 4 bits, with the layers that stay unquantized in bf16."""
    import torch
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig

    return AutoModelForCausalLM.from_pretrained(
        base_model,
        dtype=torch.bfloat16,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        ),
        device_map="auto",
    )


def train(root: Path) -> dict:
    """Train the adapter and save it under root/models/lora_v0. Returns a small report."""
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoTokenizer, Trainer, TrainingArguments

    base_model = setting("BASE_MODEL", DEFAULT_BASE_MODEL)
    max_length = int(setting("TRAIN_MAX_LENGTH", "768"))
    epochs = float(setting("TRAIN_EPOCHS", "3"))
    rank = int(setting("LORA_RANK", "16"))

    tokenizer = AutoTokenizer.from_pretrained(base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    chats = [chat for chat in map(to_chat, load_examples(root / "datasets" / DIALOGS_FILE)) if chat]
    if not chats:
        raise ValueError("The dialog dataset is empty: run the dataset build step first.")
    rows = [encode(tokenizer, messages, reply, max_length) for messages, reply in chats]

    model = load_base_model(base_model)
    model.config.use_cache = False
    # Not peft's prepare_model_for_kbit_training: it turns the embeddings and the output
    # layer into 32 bits. With Krikri's large vocabulary that alone is about 4.9 GB, and
    # the model no longer fits in 8 GB. They stay in bf16 and frozen; only the adapter learns.
    for param in model.parameters():
        param.requires_grad = False
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    model = get_peft_model(
        model,
        LoraConfig(
            r=rank,
            lora_alpha=2 * rank,
            lora_dropout=0.05,
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=[
                "q_proj",
                "k_proj",
                "v_proj",
                "o_proj",
                "gate_proj",
                "up_proj",
                "down_proj",
            ],  # fmt: skip
        ),
    )

    def collate(batch: list[dict]) -> dict:
        width = max(len(row["input_ids"]) for row in batch)
        pad = {"input_ids": tokenizer.pad_token_id, "attention_mask": 0, "labels": -100}
        return {
            key: torch.tensor([row[key] + [fill] * (width - len(row[key])) for row in batch])
            for key, fill in pad.items()
        }

    out = root / "models" / OUTPUT_DIR
    trainer = Trainer(
        model=model,
        train_dataset=rows,
        data_collator=collate,
        args=TrainingArguments(
            output_dir=str(out / "checkpoints"),
            num_train_epochs=epochs,
            per_device_train_batch_size=1,
            gradient_accumulation_steps=8,
            learning_rate=2e-4,
            lr_scheduler_type="cosine",
            warmup_ratio=0.05,
            bf16=True,
            optim="paged_adamw_8bit",
            logging_steps=10,
            save_strategy="no",
            report_to="none",
        ),
    )
    result = trainer.train()
    model.save_pretrained(str(out))
    tokenizer.save_pretrained(str(out))

    report = {
        "base_model": base_model,
        "examples": len(rows),
        "epochs": epochs,
        "lora_rank": rank,
        "max_length": max_length,
        "train_loss": round(float(result.training_loss), 4),
    }
    (out / "training_report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    return report
