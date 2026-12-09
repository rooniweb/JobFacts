"""Run an engine on a split, or score a predictions file, and write a report.

Examples
    python scripts/evaluate.py --engine rules
    python scripts/evaluate.py --engine api --limit 100
    python scripts/evaluate.py --predictions results/predictions_local.jsonl --engine local \
        --model-id qwen2.5-1.5b+jobfacts-lora-v1 --gpu-price-per-hour 0.35
    python scripts/evaluate.py --gold        # self-check of the harness, must print 100 %
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jobfacts import dataset, evaluation  # noqa: E402
from jobfacts.extractors import get_engines  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="rules", choices=["rules", "api", "local", "hybrid"])
    ap.add_argument("--split", default="test")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--predictions", help="score an existing predictions .jsonl instead of running the engine")
    ap.add_argument("--model-id")
    ap.add_argument("--gold", action="store_true", help="score gold labels against themselves")
    ap.add_argument("--gpu-price-per-hour", type=float, default=None)
    ap.add_argument("--out", help="report path (default results/report_<engine>.json)")
    args = ap.parse_args()

    records = dataset.load(args.split)
    if args.limit:
        records = records[: args.limit]
    name = f"{dataset.DATA_DIR.name}/{args.split}" + (f"[:{args.limit}]" if args.limit else "")

    if args.gold:
        preds = {r["id"]: {"raw": r["labels"], "latency_ms": 0.0} for r in records}
        report = evaluation.score(records, preds, engine="gold", model_id="gold", dataset=name)
        print(json.dumps(report["metrics"], indent=2))
        return 0 if report["metrics"]["all_correct"] == 1.0 else 1

    engine = get_engines()[args.engine]
    model_id = args.model_id or engine.model_id
    if args.predictions:
        preds = evaluation.load_predictions(args.predictions)
    else:
        ok, reason = engine.available()
        if not ok:
            print(f"Engine '{args.engine}' not available: {reason}", file=sys.stderr)
            return 2
        preds = evaluation.run_engine(engine, records)
        pred_path = ROOT / "results" / f"predictions_{args.engine}.jsonl"
        pred_path.parent.mkdir(exist_ok=True)
        evaluation.save_predictions(str(pred_path), preds)

    report = evaluation.score(
        records, preds, engine=args.engine, model_id=model_id, dataset=name,
        price_in=_float_env("LLM_API_PRICE_IN") if args.engine in ("api", "hybrid") else None,
        price_out=_float_env("LLM_API_PRICE_OUT") if args.engine in ("api", "hybrid") else None,
        gpu_price_per_hour=args.gpu_price_per_hour,
    )
    out = Path(args.out) if args.out else ROOT / "results" / f"report_{args.engine}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(evaluation.markdown_table([report]))
    print(f"\nReport written to {out}")
    return 0


def _float_env(key: str) -> float | None:
    v = os.getenv(key)
    return float(v) if v else None


if __name__ == "__main__":
    raise SystemExit(main())
