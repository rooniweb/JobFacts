# TRD — JobFacts

Technical requirements for the product described in [PRD.md](PRD.md).

## 1. Architecture

```
                 ┌──────────────────────────────┐
  listing text ─►│  PII redaction (pii.py)      │  e-mails, phones, personal URLs → tokens
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │  Extractor (one interface)   │
                 │  ├─ RulesExtractor           │  regex + lexicons, no model
                 │  ├─ ApiLLMExtractor          │  OpenAI-compatible API, JSON schema output
                 │  ├─ LocalHFExtractor         │  Qwen2.5 + QLoRA adapter (transformers/peft)
                 │  └─ HybridExtractor          │  local first, API fallback on low confidence
                 └──────────────┬───────────────┘
                                ▼  RawFacts (as written in the listing)
                 ┌──────────────────────────────┐
                 │  Validation (Pydantic v2)    │  invalid → explicit error / fallback
                 └──────────────┬───────────────┘
                                ▼
                 ┌──────────────────────────────┐
                 │  Normalisation (normalize.py)│  FX + annualisation, region → countries,
                 │                              │  eligibility verdict per country
                 └──────────────┬───────────────┘
                                ▼  JobFacts
          FastAPI service ── SQLite (opt-in storage, feedback, eval runs) ── static web UI
```

**Key design decision — the model extracts, code normalises.** The model only copies facts as written (`6000`, `9500`, `USD`, `month`, `["WORLDWIDE"]`). Currency conversion, annualisation and region expansion are deterministic Python. This keeps the learning task small, makes errors attributable, and lets FX rates or region tables change without retraining.

## 2. Stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.11+ | ML ecosystem, same language end to end. |
| Schema & validation | Pydantic v2 | JSON schema export for the API engine, strict validation for all engines. |
| Service | FastAPI + Uvicorn | Typed endpoints, OpenAPI docs for free. |
| Storage | SQLite (stdlib `sqlite3`) | Zero-ops for a demo; schema portable to PostgreSQL. |
| Front end | Static HTML, CSS, vanilla JS | No build step, served by FastAPI, easy to audit. |
| API engine | Any OpenAI-compatible endpoint (`httpx`) | Works with OpenAI, Azure OpenAI, Ollama, vLLM, LiteLLM proxy. |
| Fine-tuning | PyTorch, `transformers` (Trainer), `peft`, `bitsandbytes`, `datasets` | Standard QLoRA stack, runs on a free T4. |
| Base model | `Qwen/Qwen2.5-1.5B-Instruct` (option: `0.5B`) | Small, permissive licence (Apache-2.0), good at JSON. |
| Tests & quality | `pytest`, `ruff`, GitHub Actions | CI on every push. |
| Packaging | Docker, Docker Compose | One command to run. |

## 3. Extraction schema

Model output (`RawFacts`) — every field nullable, `null` means *not stated*:

```json
{
  "pay": {"min": 6000, "max": 9500, "currency": "USD", "period": "month"},
  "employment_type": "full_time",
  "remote": "fully_remote",
  "eligibility": {
    "regions": ["WORLDWIDE"],
    "countries": [],
    "excluded_countries": [],
    "preferred_countries": ["US"]
  },
  "timezone": {"utc_min": -5, "utc_max": 3},
  "seniority": "senior",
  "languages": ["en"],
  "visa_sponsorship": null
}
```

Enumerations:

- `currency`: ISO 4217 (`USD`, `EUR`, `GBP`, `CAD`, `CHF`, `XOF`, …)
- `period`: `hour`, `day`, `week`, `month`, `year`
- `employment_type`: `full_time`, `part_time`, `contract`, `freelance`, `internship`
- `remote`: `fully_remote`, `hybrid`, `onsite`
- `regions`: `WORLDWIDE`, `EUROPE`, `EU`, `EMEA`, `AFRICA`, `NORTH_AMERICA`, `LATAM`, `AMERICAS`, `APAC`
- countries: ISO 3166-1 alpha-2
- `seniority`: `intern`, `junior`, `mid`, `senior`, `lead`
- languages: ISO 639-1

Normalised output (`JobFacts`) adds `pay_annual_usd {min, max}` and resolved country sets.

**Eligibility verdict** for a country `c`:

1. `c` in excluded → `not_eligible`;
2. `c` in preferred → `preferred`;
3. `WORLDWIDE` in regions, or `c` in countries, or `c` in an expanded region → `eligible`;
4. any region or country stated → `not_eligible`;
5. nothing stated → `unknown`.

**Pay normalisation:** annual = amount × {hour: 2080, day: 260, week: 52, month: 12, year: 1}; USD via a static rate table in `jobfacts/data/fx_rates.json` (dated, editable, never model-generated).

**Search filter** (`jobfacts/search.py`, first increment of M3 search; library only, not exposed by the API yet). A `SearchFilter` holds optional criteria, validated like any input (`country` two letters, `utc_offset` in [-12, 14], `min_annual_usd` ≥ 0, `tz_tolerance_h` in [0, 12], unknown keys rejected). Each criterion set gives `match`, `no_match` or `unknown`:

| Criterion | `match` | `no_match` | `unknown` |
|---|---|---|---|
| `min_annual_usd` | upper annual-USD bound ≥ minimum, or only a lower bound stated and it is ≥ minimum | upper bound < minimum | no pay, currency missing from the FX table, or only a lower bound below the minimum (open-ended range) |
| `country` | verdict `eligible` or `preferred` | verdict `not_eligible` | verdict `unknown` |
| `utc_offset` (+ `tz_tolerance_h`, default 0) | distance from the offset to the listing's `[utc_min, utc_max]` ≤ tolerance | distance > tolerance | no timezone stated |

A listing is kept when no criterion is `no_match` and, unless `include_unknown` is set, none is `unknown`. Results keep input order; no ranking yet.

## 4. Engines

| Engine | Inputs | Output control | Confidence |
|---|---|---|---|
| `rules` | text | code | n/a (always 1.0) |
| `api` | redacted text, system prompt | `response_format` = JSON schema (falls back to JSON mode) | n/a |
| `local` | redacted text, same prompt as training | greedy decoding, max 384 new tokens | mean token probability of the generated JSON |
| `hybrid` | text | local, then API if JSON invalid, schema invalid or confidence < threshold (default 0.90) | from local or API |

Configuration through environment variables (see `.env.example`): `LLM_API_BASE_URL`, `LLM_API_KEY`, `LLM_API_MODEL`, `LLM_API_PRICE_IN`, `LLM_API_PRICE_OUT` (USD per 1M tokens), `LOCAL_BASE_MODEL`, `LOCAL_ADAPTER_PATH`, `HYBRID_THRESHOLD`.

## 5. Dataset

- Generated by `jobfacts/synth.py` from a fixed seed: fictional companies, fictional contacts on `example.com`, gold labels produced by the generator itself, so labels are exact.
- English and French listings, with distractor numbers (leave days, learning budgets, team size, founding year) and boilerplate.
- **Held-out phrasings:** for each slot (pay, eligibility, timezone…), some surface forms only appear in the test split, to measure generalisation to unseen wording rather than memorisation.
- Default sizes: 2,400 train, 400 test (versioned as `synth-v1`).

## 6. Fine-tuning

| Parameter | Value |
|---|---|
| Quantisation | 4-bit NF4, double quantisation, bfloat16/float16 compute |
| LoRA | r = 16, alpha = 32, dropout = 0.05, all linear projections |
| Epochs | 1 on the first 1,200 training listings (free T4 time budget); 2 on the full split when a larger GPU is available |
| Learning rate | 2e-4, cosine, warm-up 3 % |
| Batch | 1 × grad. accumulation 16 (logits of a 150k-token vocabulary do not fit a T4 at batch 4) |
| Max length | 1,024 tokens |
| Loss | on the assistant JSON only (prompt tokens masked) |

Artefact: LoRA adapter (~ tens of MB). Training and evaluation happen in `notebooks/finetune_qlora.ipynb`.

## 7. Evaluation protocol

Run by `scripts/evaluate.py` on the test split; identical for all engines.

| Metric | Definition |
|---|---|
| `valid_json` | output parsed and validated by the schema |
| `field_accuracy[f]` | exact match per field (lists compared as sets; pay numbers with 1 % tolerance) |
| `pay_annual_usd_accuracy` | both bounds within 1 % (both null counts as correct) |
| `eligibility_f1` | micro F1 over (region ∪ country) items |
| `eligibility_verdict_accuracy` | verdict agreement over probe countries `SN, NG, FR, DE, GB, US, CA, BR, IN, JP` |
| `all_correct` | every field correct |
| `latency_ms` p50 / p95 | wall clock per listing |
| `cost_per_1k_usd` | tokens × configured price; `0` for rules; GPU cost documented separately for local |

Reports are JSON files in `results/` with dataset version, engine, model id and git commit. `scripts/compare.py` renders a Markdown table.

## 8. API contract

| Method & path | Body | Response |
|---|---|---|
| `GET /api/health` | — | `{status, version}` |
| `GET /api/engines` | — | `[{name, available, reason, model}]` |
| `POST /api/extract` | `{text, engine, store?: false}` | `{facts, engine, served_by, model, latency_ms, fallback, confidence, redactions, listing_hash}` |
| `POST /api/compare` | `{text, engines?: [...]}` | `{results: [extract-response or error]}` |
| `POST /api/eligibility` | `{facts, country}` — `facts` validated against `RawFacts`, `country` two letters | `{country, verdict}` |
| `GET /api/evaluations` | — | `{reports, not_measured}` — committed reports (failure examples removed) and engines never measured |
| `GET /api/samples` | — | up to 10 fictional sample listings with gold labels |
| `POST /api/feedback` | `{listing_hash, field, predicted, correct}` — `correct` must match the field's type | `{id}` |
| `GET /api/meta` | — | `{dataset, fields}` |
| `GET /api/admin/feedback` | bearer `ADMIN_TOKEN` | stored corrections |
| `DELETE /api/admin/listings/{sha256}` | bearer `ADMIN_TOKEN` | `{deleted}` — erasure request |

Errors: `422` invalid input (including facts that do not match the schema; the body names the offending fields), `503` engine not configured, `502` engine failure (body names the engine and the failure). Malformed input never produces a `500`.

## 9. Security

- Input size limit (20,000 characters).
- Every request body is validated by Pydantic before use; malformed facts or codes are rejected with `422` instead of raising an unhandled exception.
- Model output gets the same treatment: a wrong type, including a scalar or an object where the schema expects a list, is a `schema` error (hybrid falls back on it), never an unhandled `TypeError`.
- No HTML from the model is ever rendered (UI uses `textContent`).
- API keys only from environment, never logged.
- Redaction before every model call; redaction counts returned, redacted values never stored.
- Feedback and storage endpoints accept no free personal fields.

## 10. Hosting

- `docker compose up` locally (rules + API engines).
- Fine-tuned engine: GPU host or Colab for evaluation; for a public demo the adapter can be merged and served through any OpenAI-compatible server (vLLM, Ollama), which the `api` engine already supports.
- **Vercel** (Python runtime, zero-config): entrypoint declared in `pyproject.toml` (`[tool.vercel]`), SQLite in `/tmp` (ephemeral), `.vercelignore` trims the bundle. Rules and API engines only.
- Any container host (Hugging Face Spaces Docker, Render, Fly.io, Cloud Run) with the Dockerfile.

## 11. Risks

| Risk | Mitigation |
|---|---|
| Synthetic data too easy vs. real listings | Held-out phrasings, distractors, French listings; M3 adds a small locally stored, human-annotated real set. |
| Model invents values | Loss on JSON only, `null` examples in training, schema validation, hybrid fallback. |
| FX rates stale | Dated table, editable, used only for display normalisation. |
| Provider format changes | JSON schema output + validation, version recorded per extraction. |
