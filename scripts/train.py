"""QLoRA fine-tuning of a small instruct model on the synthetic training split.

Runs on a single free Colab T4 (16 GB). The loss is computed on the assistant JSON only:
prompt tokens are masked with -100. Micro-batches of 1 with 16 accumulation steps: with a
150k-token vocabulary, the logits of a batch of 4 sequences need more than 2 GB and push a T4
into out-of-memory retries that make training about 20 times slower.

    python scripts/train.py --base-model Qwen/Qwen2.5-1.5B-Instruct --out adapters/jobfacts-lora-v1
"""

from __future__ import annotations

import argparse
import inspect
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jobfacts import dataset, prompts, synth  # noqa: E402

LORA_TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def build_examples(tokenizer, records: list[dict], max_len: int) -> list[dict]:
    examples, skipped = [], 0
    for rec in records:
        chat = dataset.to_chat(rec)["messages"]
        prefix = tokenizer.apply_chat_template(chat[:-1], tokenize=False, add_generation_prompt=True)
        full = prefix + chat[-1]["content"] + tokenizer.eos_token
        prefix_ids = tokenizer(prefix, add_special_tokens=False)["input_ids"]
        ids = tokenizer(full, add_special_tokens=False)["input_ids"]
        if len(ids) > max_len:
            skipped += 1
            continue
        labels = [-100] * len(prefix_ids) + ids[len(prefix_ids):]
        examples.append({"input_ids": ids, "labels": labels})
    print(f"{len(examples)} examples, {skipped} skipped (longer than {max_len} tokens)")
    return examples


class Collator:
    def __init__(self, pad_id: int):
        self.pad_id = pad_id

    def __call__(self, batch: list[dict]) -> dict:
        import torch

        n = max(len(b["input_ids"]) for b in batch)
        ids = [b["input_ids"] + [self.pad_id] * (n - len(b["input_ids"])) for b in batch]
        labels = [b["labels"] + [-100] * (n - len(b["labels"])) for b in batch]
        mask = [[1] * len(b["input_ids"]) + [0] * (n - len(b["input_ids"])) for b in batch]
        return {"input_ids": torch.tensor(ids), "labels": torch.tensor(labels), "attention_mask": torch.tensor(mask)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-model", default="Qwen/Qwen2.5-1.5B-Instruct")
    ap.add_argument("--out", default="adapters/jobfacts-lora-v1")
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--grad-accum", type=int, default=16)
    ap.add_argument("--max-len", type=int, default=1024)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0, help="use only the first N training examples")
    ap.add_argument("--no-quant", action="store_true", help="CPU smoke test: full precision, no 4-bit")
    args = ap.parse_args()

    import torch
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, Trainer, TrainingArguments

    cuda = torch.cuda.is_available()
    bf16 = cuda and torch.cuda.is_bf16_supported()
    compute_dtype = torch.bfloat16 if bf16 else torch.float16
    quant = not args.no_quant

    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    if quant:
        model = AutoModelForCausalLM.from_pretrained(
            args.base_model,
            quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                   bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=compute_dtype),
            device_map="auto",
        )
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    else:
        model = AutoModelForCausalLM.from_pretrained(args.base_model)
    lora = LoraConfig(r=args.rank, lora_alpha=2 * args.rank, lora_dropout=0.05, bias="none",
                      task_type="CAUSAL_LM", target_modules=LORA_TARGETS)
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    records = dataset.load("train")
    if args.limit:
        records = records[: args.limit]
    train = build_examples(tokenizer, records, args.max_len)

    steps_per_epoch = math.ceil(len(train) / (args.batch * args.grad_accum))
    wanted = dict(
        output_dir="outputs/train", num_train_epochs=args.epochs, learning_rate=args.lr,
        per_device_train_batch_size=args.batch, gradient_accumulation_steps=args.grad_accum,
        lr_scheduler_type="cosine", warmup_steps=max(1, int(0.03 * steps_per_epoch * args.epochs)),
        logging_steps=10, save_strategy="no", bf16=bf16, fp16=cuda and not bf16, gradient_checkpointing=quant,
        optim="paged_adamw_8bit" if quant else "adamw_torch", report_to="none", group_by_length=True,
        remove_unused_columns=False,
    )
    # Keep only the arguments this transformers version knows (the API changed between 4.x and 5.x).
    accepted = inspect.signature(TrainingArguments.__init__).parameters
    targs = TrainingArguments(**{k: v for k, v in wanted.items() if k in accepted})
    start = time.time()
    trainer = Trainer(model=model, args=targs, train_dataset=train, data_collator=Collator(tokenizer.pad_token_id))
    result = trainer.train()
    minutes = round((time.time() - start) / 60, 1)

    out = Path(args.out)
    model.save_pretrained(out)
    tokenizer.save_pretrained(out)
    config = {
        "base_model": args.base_model, "dataset": synth.DATASET_VERSION, "prompt_version": prompts.PROMPT_VERSION,
        "examples": len(train), "epochs": args.epochs, "lr": args.lr, "batch": args.batch,
        "grad_accum": args.grad_accum, "lora_rank": args.rank, "lora_alpha": 2 * args.rank,
        "quantisation": "4-bit NF4, double quant" if quant else "none", "train_loss": round(result.training_loss, 4),
        "train_minutes": minutes, "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
    }
    (out / "training_config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(json.dumps(config, indent=2))


if __name__ == "__main__":
    main()
