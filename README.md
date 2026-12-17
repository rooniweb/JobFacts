# JobFacts — pay & eligibility extraction for remote job listings

[![CI](https://github.com/rooniweb/jobfacts/actions/workflows/ci.yml/badge.svg)](https://github.com/rooniweb/jobfacts/actions/workflows/ci.yml)
[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/rooniweb/jobfacts/blob/main/notebooks/finetune_qlora.ipynb)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
[![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2Frooniweb%2Fjobfacts&project-name=jobfacts)

**Live demo: [jobfacts.vercel.app](https://jobfacts.vercel.app)** (rules engine; API docs at [/docs](https://jobfacts.vercel.app/docs))

Remote job boards promise candidates two things up front: **how much a role pays** and **who is allowed to apply**. In listings, that information is free text written a hundred different ways — `$6,000–$9,500 per month`, `120 k€ brut annuel`, `Remote – Worldwide, US preferred`, `anywhere except Russia and Iran`, `CET ± 2 h`.

JobFacts turns a raw listing into a **validated, normalised fact sheet** — pay (as written and in annual USD), contract type, remote policy, eligible / excluded / preferred countries, timezone window, seniority, required languages, visa sponsorship — and answers the candidate's question: **"can someone in Senegal apply?"**

The project is built to answer an engineering question with numbers rather than opinions:

> Should a job platform run this extraction with a rule set, a large LLM behind an API, or a **small open-source model fine-tuned with QLoRA** that it hosts itself — or a hybrid of the last two?

![Extraction view](docs/img/extract.png)

## Results

Held-out synthetic test set (`synth-v1/test`, 400 listings, English and French). Phrasings marked *held-out* never appear in the training split, so the test measures generalisation to unseen wording, not memorisation.

| Engine | Model | Valid JSON | Pay | Eligibility verdict¹ | Eligibility F1 | All fields correct | p50 latency | $ / 1k listings |
|---|---|---|---|---|---|---|---|---|
| Rules | `rules-v1` | 100.0 % | 58.2 % | 68.8 % | 71.4 % | **14.0 %** | 0.5 ms | 0 |
| Small model, zero-shot | Qwen2.5-1.5B-Instruct | *not measured yet* | | | | | | |
| Small model, QLoRA | Qwen2.5-1.5B + LoRA | *not measured yet* | | | | | | |
| Large model, API | provider model | *not measured yet* | | | | | | |
| Hybrid | QLoRA → API fallback | *not measured yet* | | | | | | |

¹ Agreement on "can someone in X apply?" over 10 probe countries (SN, NG, FR, DE, GB, US, CA, BR, IN, JP).

The model rows are filled by running [the notebook](notebooks/finetune_qlora.ipynb) on a free Colab T4 and committing the reports it writes to `results/`. No number in this README is estimated.

**What the baseline already shows.** The rule set was written from the training phrasings only. It scores 100 % on listings whose wording it has seen, and collapses on unseen wording:

| Field | Seen phrasing | Held-out phrasing |
|---|---|---|
| Pay | 100 % | 18.1 % |
| Eligibility | 100 % | 34.4 % |
| Contract type | 100 % | 45.6 % |
| Languages | 100 % | 0.0 % |
| Remote policy | 100 % | 82.5 % |
| Visa sponsorship | 100 % | 78.5 % |
| Timezone | 100 % | 91.5 % |

That gap — every new phrasing needs a new rule — is the problem a learned extractor has to solve, and the bar the fine-tuned model has to clear.

## How it works

![JobFacts architecture](docs/architecture-diagram.svg)

<sub>Editable source: open <code>docs/architecture-diagram.excalidraw</code> on <a href="https://excalidraw.com">excalidraw.com</a>.</sub>

- **The model extracts, code normalises.** Engines copy facts as written (`6000`, `9500`, `USD`, `month`, `["WORLDWIDE"]`). Currency conversion, annualisation and region expansion are deterministic Python ([`normalize.py`](jobfacts/normalize.py)), so the learning task stays small, errors are attributable, and FX rates or region tables change without retraining.
- **One prompt everywhere.** The API engine, the training data and local inference share the same instructions ([`prompts.py`](jobfacts/prompts.py)), so engines are swappable and the comparison is fair.
- **Strict output contract.** Every engine's output is validated against the same schema ([`schema.py`](jobfacts/schema.py)); a malformed output (wrong type, unknown code, scalar where a list is expected) is reported as a schema error, never a crash. The API engine requests JSON-schema output and falls back to JSON mode on servers that lack it.
- **Hybrid router.** The fine-tuned model answers by default; the API is called only when the small model fails, returns invalid JSON or a schema violation, or its mean token probability is below a threshold ([`hybrid.py`](jobfacts/extractors/hybrid.py)).
- **Same evaluation for all engines.** [`evaluation.py`](jobfacts/evaluation.py): valid-JSON rate, per-field accuracy, annual-USD pay accuracy, eligibility F1, eligibility-verdict accuracy, all-fields-correct rate, p50/p95 latency, cost per 1,000 listings, and a seen-vs-held-out breakdown.

### Search filter (first increment)

Once listings are fact sheets, a candidate's search is plain code ([`search.py`](jobfacts/search.py)): minimum annual pay in USD, *can I apply from this country?*, and a UTC offset with a tolerance in hours. Each criterion answers `match`, `no_match` or `unknown`; a listing that does not state a fact is dropped unless the filter asks to keep it, so *not stated* is never read as a yes. Library only for now: no endpoint or UI yet.

```python
from jobfacts.extractors import RulesExtractor
from jobfacts.normalize import normalise
from jobfacts.search import SearchFilter, check, search

sheet = normalise(RulesExtractor().extract(
    "Senior Data Engineer — Acme. Location: Remote (worldwide). Full-time. "
    "Salary: $120k - $150k per year. Fluent English required.").raw)

f = SearchFilter(min_annual_usd=100_000, country="SN", utc_offset=0)
check(sheet, f)        # {'pay': 'match', 'country': 'match', 'timezone': 'unknown'}
search([sheet], f)     # [] — the listing states no timezone
search([sheet], f.model_copy(update={"include_unknown": True}))  # [sheet]
```

### Fine-tuning

QLoRA on `Qwen/Qwen2.5-1.5B-Instruct`: 4-bit NF4 with double quantisation, LoRA r = 16 / α = 32 on all attention and MLP projections, micro-batch 1 × 16 accumulation steps, cosine schedule, **loss on the JSON answer only** (prompt tokens masked). The notebook trains 1 epoch on the first 1,200 training listings to fit a free T4; `scripts/train.py` defaults to 2 epochs on the full split for a larger GPU. [`scripts/train.py`](scripts/train.py) · [`scripts/predict_local.py`](scripts/predict_local.py) · [notebook](notebooks/finetune_qlora.ipynb).

## Data and privacy

- **Synthetic by design.** Job boards forbid scraping or redistribution and listings often carry recruiters' names, e-mails and phone numbers. The dataset is generated by code ([`synth.py`](jobfacts/synth.py)): invented companies, contacts on the reserved `example.com` domain, phones in the fictional `+1 555 01xx` range, exact labels by construction, two languages, distractor numbers (leave days, learning budgets, team size) and held-out phrasings.
- **Privacy by default.** E-mails, phone numbers and personal profile links are redacted before any model call; submitted text is not stored unless the caller asks (`store: true`, 30-day retention); feedback keeps a hash, never the text; an admin endpoint erases a listing on request.
- Design choices are mapped to the GDPR principles (and Senegal's law 2008-12) in [`docs/BACKEND_SCHEMA.md`](docs/BACKEND_SCHEMA.md).

**Limitation, stated plainly:** scores measure performance on synthetic listings. A small, human-annotated set of real public listings — kept off the repository — is the next milestone.

## Run it

```bash
git clone https://github.com/rooniweb/jobfacts && cd jobfacts
docker compose up --build          # http://localhost:8000
```

or without Docker:

```bash
pip install -r requirements-dev.txt
python scripts/make_dataset.py      # deterministic, < 1 s
pytest                              # 122 tests
uvicorn jobfacts.api.app:app --reload
```

### Deploy on Vercel

The service runs on Vercel's Python runtime with no configuration file: `pyproject.toml` points Vercel to the FastAPI app (`[tool.vercel] entrypoint = "jobfacts.api.app:app"`), the static UI is served from the same app, and `.vercelignore` keeps the notebook, tests and docs out of the function bundle.

1. Click **Deploy with Vercel** above (or *Add New → Project → Import* `rooniweb/jobfacts`). No build command or output directory to set.
2. Optional environment variables: `LLM_API_MODEL`, `LLM_API_KEY`, `LLM_API_PRICE_IN`, `LLM_API_PRICE_OUT` to enable the API engine; `ADMIN_TOKEN` for the admin endpoints.

On Vercel, SQLite lives in `/tmp` (per instance, reset on each deployment). That suits the demo, which stores nothing by default; a real deployment would set `JOBFACTS_DB` to persistent storage. The local QLoRA engine needs a GPU host and is not enabled there; serve the merged model through an OpenAI-compatible server and the `api` engine can call it.

The rules engine works out of the box. To enable the others, copy `.env.example` to `.env`:

| Engine | Needs |
|---|---|
| `api` | `LLM_API_MODEL`, `LLM_API_KEY` (or a local OpenAI-compatible server such as Ollama or vLLM via `LLM_API_BASE_URL`) |
| `local` | `pip install -r requirements-train.txt`, `LOCAL_ADAPTER_PATH` pointing to the trained adapter (GPU recommended) |
| `hybrid` | both of the above |

### API

```bash
curl -s localhost:8000/api/extract -H 'Content-Type: application/json' \
  -d '{"engine": "rules", "text": "Senior Data Engineer — Acme. Location: Remote (worldwide). Full-time. Salary: $120k - $150k per year. Fluent English required."}'
```

`POST /api/extract` · `POST /api/compare` · `POST /api/eligibility` · `GET /api/engines` · `GET /api/evaluations` · `GET /api/samples` · `POST /api/feedback` · `GET /api/meta` · `GET /api/health` · admin: `GET /api/admin/feedback`, `DELETE /api/admin/listings/{hash}`. OpenAPI docs at `/docs`.

Input that does not match the schema (text length, unknown engine, malformed facts or country code) is rejected with `422`; `503` means the engine is not configured, `502` that it failed.

### Evaluate

```bash
python scripts/evaluate.py --gold            # harness self-check: must be 100 %
python scripts/evaluate.py --engine rules
python scripts/evaluate.py --engine api      # with your key and LLM_API_PRICE_IN / _OUT for the cost column
python scripts/compare.py                    # Markdown table of every report in results/
```

![Evaluation view](docs/img/evaluation.png)

## Project documents

| Document | Content |
|---|---|
| [PRD](docs/PRD.md) | problem, users, every feature action by action, success metrics, acceptance criteria |
| [TRD](docs/TRD.md) | architecture, stack, schema, engines, fine-tuning config, evaluation protocol, API contract |
| [App flow](docs/APP_FLOW.md) | every screen, click and state |
| [Design system](docs/DESIGN_SYSTEM.md) | colour, type and component tokens |
| [Back-end schema & data governance](docs/BACKEND_SCHEMA.md) | tables, access rights, retention, GDPR mapping, data-source decision |
| [Implementation plan](docs/IMPLEMENTATION_PLAN.md) | build order and definition of done |

## Repository layout

```
jobfacts/            schema, normalisation, search filter, PII redaction, synthetic generator, evaluation, storage
  extractors/        rules, OpenAI-compatible API, local QLoRA model, hybrid router
  api/app.py         FastAPI service
  web/               static UI (HTML, CSS, vanilla JS)
scripts/             make_dataset, evaluate, compare, train, predict_local, colab_finish.sh, dump_reports
notebooks/           Colab: zero-shot → QLoRA → evaluation → comparison
tests/               122 tests (schema, normalisation, search filter, data, evaluation, engines with mocked HTTP, API)
docs/                PRD, TRD, app flow, design system, back-end schema, implementation plan
```

## Roadmap

- [x] Schema, normalisation, synthetic data with held-out phrasings, evaluation harness
- [x] Rules baseline measured
- [x] API, local and hybrid engines; FastAPI service; web demo; Docker; CI
- [ ] Run the notebook on Colab and publish the measured model rows
- [ ] Human-annotated benchmark of real public listings (stored locally, never committed)
- [x] Search, first increment: deterministic filter by pay, country and timezone over fact sheets ([`search.py`](jobfacts/search.py), library only)
- [ ] Search endpoint and UI over stored fact sheets; recommendations

## Author

Arona Ben Cherif Diatta — AI engineer · [Portfolio](https://arona-diatta-ia.vercel.app/) · [LinkedIn](https://linkedin.com/in/arona-diatta-b76541140) · [GitHub](https://github.com/rooniweb)

MIT licence.
