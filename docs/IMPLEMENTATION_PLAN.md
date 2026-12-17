# Implementation plan — JobFacts

Build order chosen so that each step is testable before the next one depends on it: **schema → data → evaluation → engines → service → UI → training**. The evaluation harness exists before any model, so every engine is measured the same way from day one.

| # | Step | Depends on | Deliverable | Done when |
|---|---|---|---|---|
| 1 | Schema | — | `jobfacts/schema.py` (Pydantic `RawFacts`, `JobFacts`, enums, JSON schema export) | round-trip tests pass |
| 2 | Geography & FX tables | 1 | `jobfacts/geo.py`, `jobfacts/data/fx_rates.json` | region expansion and alias tests pass |
| 3 | Normalisation & eligibility verdict | 1, 2 | `jobfacts/normalize.py` | annual USD and verdict rules from TRD §3 tested |
| 4 | PII redaction | — | `jobfacts/pii.py` | e-mails, phones, personal URLs redacted; company URLs kept |
| 5 | Synthetic generator | 1, 2 | `jobfacts/synth.py`, `scripts/make_dataset.py` | deterministic for a seed; labels validate; held-out phrasings absent from train |
| 6 | Evaluation harness | 1, 3 | `jobfacts/evaluation.py`, `scripts/evaluate.py`, `scripts/compare.py` | gold-vs-gold scores 100 %; report JSON written |
| 7 | Rules baseline | 1 | `jobfacts/extractors/rules.py` | runs on test split; **first measured report committed** |
| 8 | Prompt & chat format | 1 | `jobfacts/prompts.py`, `jobfacts/dataset.py` | same prompt for API, training and local inference |
| 9 | API engine | 8 | `jobfacts/extractors/llm_api.py` | mocked-HTTP tests: JSON-schema mode, JSON-mode fallback, error mapping |
| 10 | Local fine-tuned engine | 8 | `jobfacts/extractors/local_hf.py` | lazy imports; parsing and confidence tested without GPU |
| 11 | Hybrid router | 9, 10 | `jobfacts/extractors/hybrid.py` | fallback on invalid JSON / low confidence tested with fakes |
| 12 | Storage | 1 | `jobfacts/store.py` | privacy defaults and purge tested |
| 13 | FastAPI service | 3, 4, 7, 11, 12 | `jobfacts/api/app.py` | endpoint tests with `TestClient` |
| 14 | Web UI | 13 | `jobfacts/web/` | flows of APP_FLOW §2–4 work against the rules engine; screenshot checked |
| 15 | Packaging & CI | 13 | `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` | CI green: ruff + pytest + dataset build + baseline eval |
| 16 | Fine-tuning | 5, 6, 8 | `notebooks/finetune_qlora.ipynb`, `scripts/train.py` | notebook runs on free Colab T4 and writes `results/report_local.json` |
| 17 | Measured comparison | 7, 9, 16 | README results table | only measured numbers published |
| 18 | M3 — real listings | 6 | `scripts/annotate_local.py` (local only) | ≥ 100 human-checked real listings, kept off the repository |
| 19 | M3 — search filter (first increment) | 3 | `jobfacts/search.py` | pay, country and timezone criteria tested (TRD §3); *not stated* never counted as a match |
| 20 | M3 — search endpoint and UI | 12, 13, 19 | `POST /api/search`, web filter panel | filters stored fact sheets; endpoint and UI tests |

## Status (December 2026)

- Steps 1–15: done; CI runs ruff, the dataset reproducibility check, `pytest` (122 tests), the gold self-check and the rules baseline on every push.
- Step 16: training script and notebook ready; the Colab run that writes `results/report_local.json` has not been committed yet.
- Step 17: only the rules row is measured and published; the model rows stay *not measured yet*.
- Step 18: not started.
- Step 19: done — `jobfacts/search.py` with 30 tests (`tests/test_search.py`); library only.
- Step 20: planned, not started.

## Definition of done for every step

- Code typed and linted (`ruff`).
- Unit tests for the new behaviour.
- No real personal data introduced.
- Docs updated if a contract changed.
