# PRD — JobFacts

**Pay & eligibility extraction for remote job listings**

| | |
|---|---|
| Owner | Arona Ben Cherif Diatta |
| Status | MVP in progress |
| Last update | December 2026 |

---

## 1. Problem

Remote job boards promise candidates two things up front: **how much a role pays** and **who is allowed to apply**. In practice, this information is buried in free text and written in dozens of ways:

- `$6,000–$9,500 per month`, `USD 120k–150k/yr`, `€45/hour`, `50 000 à 65 000 € brut annuel`, `up to $140,000`, `Competitive salary`;
- `Remote (worldwide)`, `Remote – Worldwide, US preferred`, `EMEA only`, `Must be based in the US or Canada`, `Anywhere except…`, `Télétravail depuis la France uniquement`;
- `Must overlap 4 hours with CET`, `EST working hours`, `between UTC-3 and UTC+3`.

A platform that wants to show clean pay ranges, filter by country and answer *"can someone in Senegal apply?"* needs a reliable extraction layer. Calling a large general-purpose LLM API for every listing works, but cost grows linearly with volume, output formats drift between model versions and the platform depends on an external provider.

## 2. Goal

Build an extraction service that turns a raw job listing into a **validated, normalised fact sheet** and prove, with numbers, which engine should run in production:

1. a rule-based baseline (free, fast, brittle);
2. a large LLM behind an API (strong, paid per call);
3. a **small open-source LLM fine-tuned with QLoRA** (fixed cost, self-hosted);
4. a **hybrid router**: the small model by default, the API only when the small model is unsure.

## 3. Users

| Persona | Need |
|---|---|
| **Job-board engineer / data team** | A drop-in API that returns structured facts with a stable schema, plus evaluation numbers to choose an engine. |
| **Product manager** | To know what share of listings can show pay and eligibility automatically, and at what cost. |
| **Candidate (indirect)** | Trustworthy pay ranges and a clear answer to "can I apply from my country?". |
| **Recruiter reviewing this project** | A short, honest demonstration of fine-tuning, retrieval-free structured generation, evaluation and production thinking. |

## 4. Scope

### In scope (MVP)

- Extraction schema: pay (min, max, currency, period), employment type, remote policy, eligibility (regions, countries, excluded, preferred), timezone window, seniority, required languages, visa sponsorship.
- Deterministic normalisation: annual pay in USD, region-to-country expansion, eligibility verdict for any ISO country.
- Fully synthetic, labelled dataset (English and French listings) with held-out phrasings.
- Four extraction engines behind one interface.
- Evaluation harness and comparison report.
- QLoRA fine-tuning notebook (Colab T4).
- FastAPI service, web demo, Docker image, CI.
- Privacy by default: personal data redacted, submitted text not stored unless asked.

### Out of scope (MVP)

- Crawling real job boards.
- Candidate profiles, CVs or any candidate personal data.
- Job recommendation or ranking (possible follow-up, see §9).
- User accounts.

## 5. Functional requirements

Each feature is listed action by action. **MoSCoW** priority.

### F1 — Extract facts from a listing (Must)

| # | Actor action | System response |
|---|---|---|
| F1.1 | Pastes a listing (50 – 20,000 characters) into the text box. | Character counter updates; *Extract* button becomes active above 50 characters. |
| F1.2 | Picks an engine (*Rules*, *API LLM*, *Fine-tuned*, *Hybrid*). | Engines that are not configured on the server are shown disabled with a tooltip explaining why. |
| F1.3 | Clicks *Extract*. | Personal data (e-mails, phone numbers, URLs with personal handles) is redacted, the engine runs, the output is validated against the schema and normalised. |
| F1.4 | — | A fact card shows pay (as written and annual USD), contract, remote policy, eligibility badges, timezone window, seniority, languages, visa. Missing facts show *Not stated*, never a guess. |
| F1.5 | Opens *Raw JSON*. | The validated JSON, engine, model version, latency and whether a fallback occurred are shown. |
| F1.6 | Submits invalid input (too short, too long). | Inline error, no call made. |
| F1.7 | Engine fails or returns invalid JSON. | Error card naming the engine and the failure type; Hybrid falls back automatically. |

### F2 — Check eligibility for a country (Must)

| # | Actor action | System response |
|---|---|---|
| F2.1 | Selects a country in *Can someone in … apply?* (default: none). | Verdict badge: **Eligible**, **Not eligible**, **Preferred**, or **Unknown** (listing does not say). |
| F2.2 | Changes the country after an extraction. | Verdict recomputed client-side, no new extraction call. |

### F3 — Compare engines (Should)

| # | Actor action | System response |
|---|---|---|
| F3.1 | Opens the *Compare* tab and runs a listing. | All configured engines run on the same text; results are shown side by side with differing fields highlighted. |
| F3.2 | — | Latency and estimated cost per 1,000 listings shown per engine. |

### F4 — See evaluation results (Must)

| # | Actor action | System response |
|---|---|---|
| F4.1 | Opens the *Evaluation* tab. | Table of measured runs: engine, dataset version, valid JSON rate, field accuracy, eligibility-verdict accuracy, all-fields-correct rate, p50/p95 latency, cost per 1,000 listings. |
| F4.2 | — | Engines never measured are listed as *Not measured yet*. No placeholder numbers. |

### F5 — Report a mistake (Should)

| # | Actor action | System response |
|---|---|---|
| F5.1 | Clicks *Report a mistake* on a field. | A small form shows the field, the extracted value and an input for the correct value. |
| F5.2 | Submits. | The correction is stored with the listing hash (not the text) for review and future training data. Confirmation toast. |

### F6 — Try sample listings (Must)

| # | Actor action | System response |
|---|---|---|
| F6.1 | Clicks a sample chip. | A fictional listing from the test set fills the text box; its gold labels are available for comparison. |

### F7 — API access (Must)

`POST /api/extract`, `POST /api/compare`, `POST /api/eligibility`, `GET /api/engines`, `GET /api/evaluations`, `GET /api/samples`, `POST /api/feedback`, `GET /api/meta`, `GET /api/health`. Invalid input is answered with an explicit `422`, never a server error. Contract in [TRD](TRD.md).

## 6. Non-functional requirements

| Area | Requirement |
|---|---|
| Correctness | Output always validates against the schema or the call returns an explicit error. The model never invents a value: absent facts are `null`. |
| Determinism | Normalisation (currency conversion, annualisation, region expansion) is code, not model output. |
| Latency | Rules < 20 ms. Fine-tuned model on GPU: target < 1 s per listing. API: provider-dependent, measured. |
| Privacy | Redaction before any model call. Submitted text not persisted by default. See [BACKEND_SCHEMA](BACKEND_SCHEMA.md) §5. |
| Reproducibility | Dataset generated from a fixed seed; training config versioned; every report records dataset and model versions. |
| Portability | Runs with `docker compose up` on a laptop without GPU (rules and API engines). |

## 7. Success metrics

Measured on the held-out synthetic test set, reported as is:

- **Valid JSON rate** (target ≥ 99 % for fine-tuned model).
- **Eligibility-verdict accuracy** over a fixed panel of probe countries — the metric that matters to candidates.
- **Pay accuracy** (all pay sub-fields correct; annual USD within 1 %).
- **All-fields-correct rate** per listing.
- **Cost per 1,000 listings** and **p95 latency**.

Decision rule for the production engine: the cheapest engine whose eligibility accuracy and pay accuracy are within 2 points of the best engine.

## 8. Acceptance criteria (MVP)

- [x] `pytest` green in CI.
- [x] Rules baseline measured and its report committed (`results/report_rules.json`).
- [ ] Notebook runs end to end on a free Colab T4 and writes a report in the same format.
- [ ] `docker compose up` serves the demo; all F1, F2, F4, F6 flows work with the rules engine.
- [ ] No real personal data in the repository.

## 9. Milestones

| Milestone | Content |
|---|---|
| M0 | Docs, schema, normalisation, synthetic data, rules baseline, evaluation harness. |
| M1 | API and fine-tuned engines, hybrid router, FastAPI service, web demo, Docker, CI. |
| M2 | Fine-tuning run on Colab, measured comparison published in README. |
| M3 (next) | Small human-annotated set of real public listings (stored locally only); search and recommendation on top of extracted facts. First increment done: a deterministic filter by minimum annual pay, country and timezone over fact sheets (library only, [TRD §3](TRD.md)); endpoint, UI and recommendations planned. |
