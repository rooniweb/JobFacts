# App flow — JobFacts

Every screen, every click and what comes next. Single-page app with three tabs; the URL hash keeps the current tab (`#extract`, `#compare`, `#evaluation`).

## Map

```
                    ┌──────────────────────────────────────────┐
  open / ───────────►  Header: JobFacts · tabs · engine status │
                    └───────┬──────────────┬───────────────┬────┘
                            │              │               │
                     #extract (default)  #compare     #evaluation
```

## 1. Page load

1. Browser requests `/` → FastAPI serves `index.html`, `app.css`, `app.js`.
2. `app.js` calls in parallel:
   - `GET /api/engines` → fills the engine selector; unavailable engines are disabled, tooltip = `reason`.
   - `GET /api/samples` → renders sample chips.
3. If `/api/engines` fails → red banner *"Service unavailable"*, all action buttons disabled, *Retry* button re-runs step 2.
4. Tab chosen from the URL hash, default `#extract`.

## 2. Extract tab

| Step | User action | UI reaction | Server call | Next |
|---|---|---|---|---|
| 2.1 | Clicks a sample chip | Text box filled, counter updated, previous result cleared, sample's gold labels kept in memory | — | 2.3 |
| 2.2 | Types or pastes text | Counter `n / 20 000`; *Extract* enabled when 50 ≤ n ≤ 20 000; out of range → helper text in red | — | 2.3 |
| 2.3 | Picks engine (default: first available, order `hybrid`, `local`, `api`, `rules`) | Selector updated | — | 2.4 |
| 2.4 | Clicks *Extract* (or `Ctrl/⌘ + Enter`) | Button shows spinner, text box read-only | `POST /api/extract` | 2.5 or 2.6 |
| 2.5 | — (success) | Fact card rendered; meta line: engine served, latency, `fallback` badge if Hybrid fell back, `n redactions` badge; if a sample was used, each field shows ✓ / ✗ against gold | — | 2.7 / 2.8 / 2.9 |
| 2.6 | — (error) | Error card: `422` → message under the text box; `503` → "Engine not configured"; `502` → "Engine failed: …" with *Try another engine* link that focuses the selector | — | 2.3 |
| 2.7 | Selects a country in *Can someone in … apply?* | Verdict badge recomputed client-side (same rules as server, see TRD §3) | — | — |
| 2.8 | Clicks *Raw JSON* | Collapsible panel with formatted JSON and *Copy* button | — | — |
| 2.9 | Clicks *Report a mistake* next to a field | Inline form: field name, predicted value (read-only), correct value input, *Send* / *Cancel* | — | 2.10 |
| 2.10 | Clicks *Send* | Toast *"Thanks — correction saved"*; form closes | `POST /api/feedback` | — |

Fact card layout (top to bottom): **Pay** (as written + annual USD) · **Eligibility** (region and country badges, excluded in red, preferred in blue, verdict for selected country) · **Timezone window** · **Contract** · **Remote** · **Seniority** · **Languages** · **Visa**. Absent field → grey *Not stated*.

## 3. Compare tab

| Step | User action | UI reaction | Server call |
|---|---|---|---|
| 3.1 | Arrives on tab | Text box shared with Extract tab (same content) | — |
| 3.2 | Ticks engines to compare (all available ticked by default) | — | — |
| 3.3 | Clicks *Compare* | One column per engine with spinner | `POST /api/compare` |
| 3.4 | — | Columns filled; rows where engines disagree are highlighted; footer per column: latency, cost / 1 000 listings | — |
| 3.5 | An engine fails | Its column shows the error; others still render | — |

## 4. Evaluation tab

| Step | User action | UI reaction | Server call |
|---|---|---|---|
| 4.1 | Arrives on tab | Table of reports (one row per engine run), newest first | `GET /api/evaluations` |
| 4.2 | — | Engines without a report listed as *Not measured yet* | — |
| 4.3 | Clicks a row | Detail: per-field accuracy bars, error categories, dataset version, model id, commit | — |

## 5. Keyboard and accessibility

- Tabs are real `role="tab"` buttons, arrow keys move between them.
- `Ctrl/⌘ + Enter` runs Extract or Compare depending on the tab.
- Every badge has text, never colour alone; contrast ≥ 4.5:1.

## 6. States checklist

| State | Where | Handled by |
|---|---|---|
| Service down | load | banner + retry |
| No engine configured except rules | load | rules selected, others disabled with reason |
| Text too short / too long | 2.2 | helper text, button disabled |
| Engine 503 / 502 | 2.6, 3.5 | error card |
| Empty extraction (nothing stated) | 2.5 | all fields *Not stated*, verdict *Unknown* |
| No evaluation report | 4.2 | *Not measured yet* |
