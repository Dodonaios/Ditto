"""A small model server for the machine with the GPU: Krikri plus the LoRA (PLAN.md 3.6).

It loads the base model in 4 bits with the adapter from `models/lora_v0` and
answers on the OpenAI chat API, so the twin API can use it as its second engine:

    docker compose --profile lora up lora-server

Then, on the machine that runs the twin, set in .env:
    TWIN_MODEL_ENDPOINT=http://<address of the GPU machine>:8001/v1

One request at a time; this is for a demo, not for load.
"""

import os
import threading
import time
from pathlib import Path

from .lora import DEFAULT_BASE_MODEL, OUTPUT_DIR, setting


def create_app(root: Path):
    import torch
    from fastapi import FastAPI
    from peft import PeftModel
    from pydantic import BaseModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    adapter = root / "models" / OUTPUT_DIR
    base_model = setting("BASE_MODEL", DEFAULT_BASE_MODEL)
    tokenizer = AutoTokenizer.from_pretrained(str(adapter) if adapter.is_dir() else base_model)
    model = AutoModelForCausalLM.from_pretrained(
        base_model,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        ),
        device_map="auto",
    )
    with_adapter = adapter.is_dir()
    if with_adapter:
        model = PeftModel.from_pretrained(model, str(adapter))
    model.eval()
    lock = threading.Lock()

    class ChatMessage(BaseModel):
        role: str
        content: str

    class ChatCompletionRequest(BaseModel):
        model: str = "ditto-lora"
        messages: list[ChatMessage]
        max_tokens: int = 256
        temperature: float = 0.7

    app = FastAPI(title="Ditto LoRA model server")

    @app.get("/health")
    def health() -> dict:
        # Without the adapter this serves the plain base model: the baseline for the eval.
        return {"status": "ok", "base_model": base_model, "lora": with_adapter}

    @app.post("/v1/chat/completions")
    def chat_completions(request: ChatCompletionRequest) -> dict:
        messages = [message.model_dump() for message in request.messages]
        inputs = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt"
        ).to(model.device)
        sample = request.temperature > 0
        with lock, torch.inference_mode():
            output = model.generate(
                inputs,
                max_new_tokens=min(request.max_tokens, 512),
                do_sample=sample,
                temperature=request.temperature if sample else None,
                top_p=0.9 if sample else None,
                pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
            )
        text = tokenizer.decode(output[0][inputs.shape[-1] :], skip_special_tokens=True)
        return {
            "id": f"chatcmpl-{int(time.time() * 1000)}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": request.model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text.strip()},
                    "finish_reason": "stop",
                }
            ],
        }

    return app


def serve() -> None:
    import uvicorn

    root = Path(os.environ.get("DITTO_DATA_ROOT", "/data"))
    uvicorn.run(create_app(root), host="0.0.0.0", port=8001)  # noqa: S104  (inside a container)
