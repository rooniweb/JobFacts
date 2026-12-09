"""Dataset files: generation, loading and chat formatting for supervised fine-tuning."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from jobfacts import prompts, synth
from jobfacts.pii import redact

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / synth.DATASET_VERSION


def target_json(labels: dict) -> str:
    """Compact, key-ordered JSON used as the training target."""
    return json.dumps(labels, ensure_ascii=False, separators=(",", ":"))


def to_chat(record: dict) -> dict:
    """One SFT example. The listing is redacted exactly as it will be at inference time."""
    text = redact(record["text"]).text
    return {
        "id": record["id"],
        "messages": prompts.messages(text) + [{"role": "assistant", "content": target_json(record["labels"])}],
    }


def write(out_dir: Path = DATA_DIR, sizes: dict[str, int] | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = synth.build(sizes)
    stats: dict = {"version": synth.DATASET_VERSION, "prompt_version": prompts.PROMPT_VERSION, "splits": {}}
    for split, listings in data.items():
        records = [x.to_dict() for x in listings]
        with open(out_dir / f"{split}.jsonl", "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        with open(out_dir / f"{split}_chat.jsonl", "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(to_chat(r), ensure_ascii=False) + "\n")
        langs = Counter(r["lang"] for r in records)
        stats["splits"][split] = {
            "n": len(records),
            "lang": dict(langs),
            "with_held_out_forms": sum(1 for r in records if r["held_out_forms"]),
            "pay_stated": sum(1 for r in records if r["labels"]["pay"]),
            "eligibility_stated": sum(1 for r in records if any(r["labels"]["eligibility"].values())),
            "timezone_stated": sum(1 for r in records if r["labels"]["timezone"]),
        }
    (out_dir / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return stats


def load(split: str, data_dir: Path = DATA_DIR) -> list[dict]:
    path = data_dir / f"{split}.jsonl"
    if not path.exists():
        write(data_dir)
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
