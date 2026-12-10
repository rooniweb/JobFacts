#!/usr/bin/env bash
# Train and evaluate the fine-tuned model on a Colab T4, then print the reports.
# Run from the repository root:  bash scripts/colab_finish.sh
set -euo pipefail
GPU_PRICE_PER_HOUR="${GPU_PRICE_PER_HOUR:-0.35}"

PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
  python scripts/train.py --out adapters/jobfacts-lora-v1 --epochs 1 --limit 1200
python scripts/predict_local.py --adapter adapters/jobfacts-lora-v1 --name local \
  --gpu-price-per-hour "$GPU_PRICE_PER_HOUR"
python scripts/compare.py
python scripts/dump_reports.py
