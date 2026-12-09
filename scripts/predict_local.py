"""Batched predictions with the local model (base or base + LoRA adapter), then scoring.

    # zero-shot small model, before fine-tuning
    python scripts/predict_local.py --name local-base
    # fine-tuned
    python scripts/predict_local.py --adapter adapters/jobfacts-lora-v1 --name local

Writes results/predictions_<name>.jsonl and results/report_<name>.json in the same format as
scripts/evaluate.py, so every engine is compared with the same code.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jobfacts import dataset, evaluation, prompts  # noqa: E402
from jobfacts.extractors.base import ExtractionError, parse_output  # noqa: E402
from jobfacts.pii import redact  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-model", default="Qwen/Qwen2.5-1.5B-Instruct")
    ap.add_argument("--adapter", default="")
    ap.add_argument("--name", default="local")
    ap.add_argument("--split", default="test")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--max-new-tokens", type=int, default=384)
    ap.add_argument("--gpu-price-per-hour", type=float, default=None,
                    help="hourly price of the GPU, to estimate cost per 1,000 listings")
    ap.add_argument("--no-quant", action="store_true", help="CPU smoke test: full precision, no 4-bit")
    args = ap.parse_args()

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    tok = AutoTokenizer.from_pretrained(args.adapter or args.base_model)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    if args.no_quant:
        model = AutoModelForCausalLM.from_pretrained(args.base_model)
    else:
        model = AutoModelForCausalLM.from_pretrained(
            args.base_model, device_map="auto",
            quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                   bnb_4bit_compute_dtype=torch.float16),
        )
    model_id = args.base_model.split("/")[-1]
    if args.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter)
        model_id += f"+{Path(args.adapter).name}"
    model.eval()

    records = dataset.load(args.split)
    if args.limit:
        records = records[: args.limit]

    preds: dict[str, dict] = {}
    for i in range(0, len(records), args.batch):
        batch = records[i : i + args.batch]
        texts = [tok.apply_chat_template(prompts.messages(redact(r["text"]).text), tokenize=False,
                                         add_generation_prompt=True) for r in batch]
        enc = tok(texts, return_tensors="pt", padding=True).to(model.device)
        start = time.perf_counter()
        with torch.no_grad():
            out = model.generate(**enc, max_new_tokens=args.max_new_tokens, do_sample=False,
                                 output_scores=True, return_dict_in_generate=True, pad_token_id=tok.pad_token_id)
        per_item_ms = (time.perf_counter() - start) * 1000 / len(batch)
        gen = out.sequences[:, enc["input_ids"].shape[1]:]
        # log-probability of each generated token, gathered step by step (never B x T x vocab in memory)
        token_lp = torch.stack([
            torch.log_softmax(step.float(), dim=-1).gather(1, gen[:, k : k + 1]).squeeze(1)
            for k, step in enumerate(out.scores)
        ], dim=1).cpu()  # B x T
        for j, rec in enumerate(batch):
            ids = gen[j].tolist()
            n = next((k for k, t in enumerate(ids) if t in (tok.eos_token_id, tok.pad_token_id)), len(ids))
            lp = token_lp[j, :n].tolist()
            text = tok.decode(ids[:n], skip_special_tokens=True)
            entry = {"latency_ms": round(per_item_ms, 1), "prompt_tokens": int(enc["attention_mask"][j].sum()),
                     "completion_tokens": n, "confidence": round(math.exp(sum(lp) / len(lp)), 4) if lp else 0.0,
                     "output_text": text}
            try:
                entry["raw"] = parse_output(text).canonical()
                entry["error_kind"] = None
            except ExtractionError as e:
                entry["raw"], entry["error_kind"] = None, e.kind
            preds[rec["id"]] = entry
        print(f"{min(i + args.batch, len(records))}/{len(records)}", flush=True)

    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    evaluation.save_predictions(str(results / f"predictions_{args.name}.jsonl"), preds)
    name = f"{dataset.DATA_DIR.name}/{args.split}" + (f"[:{args.limit}]" if args.limit else "")
    report = evaluation.score(records, preds, engine=args.name, model_id=model_id, dataset=name,
                              gpu_price_per_hour=args.gpu_price_per_hour)
    report["hardware"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu"
    report["batch_size"] = args.batch
    (results / f"report_{args.name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(evaluation.markdown_table([report]))


if __name__ == "__main__":
    main()
