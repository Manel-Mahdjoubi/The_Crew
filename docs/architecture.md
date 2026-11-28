# Architecture

One repository, one Python environment, and three layers that stay independent:

- **A pipeline of six stages** that read and write files (CSV, plus one JSON summary).
- **A read-only FastAPI backend** that loads those files into memory and serves JSON.
- **A React dashboard** that talks only to the API.

Every number on screen is computed by the pipeline and served by the API (specification §2.6 and §8).
Nothing is typed into the frontend or edited by hand.

## 1. Overview

```text
data/*.csv  (4 official files, git-ignored; the raw transactions contain masked_pan)
   │
   │  backend/pipeline.py runs the stages in order
   ▼
 1 backend/data/prepare_data.py ............ data/processed/*.csv   (masked_pan used for counts, then dropped)
 2 backend/data/quality_checks.py .......... 66 checks; a failure stops the pipeline
 3 backend/detection/predict.py ............ outputs/anomalies.csv, outputs/y_pred_anomalies.csv
 4 backend/forecast/forecast.py      (E1) .. outputs/forecasts.csv, forecast_network.csv,
                                             forecast_backtest.csv, forecast_summary.json
 5 backend/incidents/build_incidents.py (E4) outputs/incidents.csv, outputs/incident_members.csv
 6 backend/incidents/build_priorities.py (E3) outputs/incident_priority.csv
   │
   ▼  files
backend/api  (FastAPI, GET only)  →  JSON over HTTP, http://127.0.0.1:8000 (interactive docs at /docs)
   │
   ▼
frontend  (React)  →  http://localhost:5173
```

## 2. Pipeline stages

| # | Stage | Reads | Writes | Decisions |
|---|---|---|---|---|
| 1 | Data preparation | `data/*.csv` | `data/processed/`: clean transactions, merchant-day files, cleaned labels and template | D-001 – D-011, D-030 |
| 2 | Quality checks | raw and processed files | a report; any failed check stops the pipeline | D-011 |
| 3 | Anomaly detection | `data/processed/` | every scored merchant-day with its score, criticality, evidence and explanation; the submission file | D-014 – D-017 |
| 4 | Forecast (E1) | `data/processed/`; `outputs/anomalies.csv` when present (tested, not used) | 7-day forecasts per merchant and for the network, the backtest, a summary | D-031 – D-036 |
| 5 | Incidents (E4) | `outputs/anomalies.csv`, `data/processed/` | incidents and their member merchant-days | D-020 – D-024 |
| 6 | Prioritization (E3) | E4's files, `outputs/anomalies.csv`, `data/processed/` | status, estimate, priority, rank, owner and first action per incident | D-025 – D-029 |

- Stages 3–6 are optional for the pipeline runner: a missing script is skipped with a message.
- Each entry script validates its inputs and outputs and writes nothing on failure (exit code 1).
- The same inputs give byte-identical outputs (fixed random seeds, deterministic sorting).
- Training labels are used only to validate the detector and to keep labelled days out of "normal" when
  fitting the detector and the forecast. E3, E4 and the API never read them.
- File schemas: [contracts.md](contracts.md) §1–§4c and §6.

## 3. Backend API (module interactions)

| Module | Role |
|---|---|
| `store.py` | Loads `data/processed/` once into memory: clean transactions and the merchant-day calendar (zero-activity days kept). |
| `filters.py` | The four filters of specification §2.1 (merchant, period, category, payment channel), validated the same way for every endpoint; a bad value returns HTTP 400. |
| `metrics.py` | Computes indicators on request from the filtered transactions and calendar. |
| `outputs/{anomalies,incidents,forecast}.py` | Load and validate the pipeline outputs: a missing file gives an empty result or 404, an invalid file gives 500. |
| `routes/*.py`, `schemas*.py` | One route file and one schema file per area, registered in `main.py`; the schemas document the response shapes. |

| Area | Endpoints | Source |
|---|---|---|
| Meta | `/api/health`, `/api/filters` (merchants, categories, channels, periods, public holidays) | store; holidays from the cited calendar in `backend/forecast/holidays.py` |
| Activity | `/api/dashboard`, `/api/merchants`, `/api/merchants/{merchant_id}`, `/api/transactions` | `data/processed/` |
| Detection | `/api/anomalies`, `/api/anomalies/{merchant_id}/{date}` | `outputs/anomalies.csv` |
| Incidents | `/api/incidents`, `/api/incidents/{incident_id}` | E4 and E3 outputs, joined on `incident_id` |
| Forecast | `/api/forecast`, `/api/forecast/merchants`, `/api/forecast/merchants/{merchant_id}`, `/api/forecast/backtest` | forecast outputs |

The API only answers GET requests and allows the dashboard's origin (port 5173). No response contains a card
number; one endpoint returns a distinct-card count, which the dashboard never displays. Response shapes:
[contracts.md](contracts.md) §5 and §6.

## 4. Frontend

- `src/api/client.ts` is the only module that calls the backend (`VITE_API_BASE_URL`, default
  `http://127.0.0.1:8000`). `src/api/types.ts` mirrors the backend's response models, and `src/api/hooks.ts`
  wraps every call in a cached query that is retried automatically when the API comes back.
- Filters live in the page address, so every filtered view can be shared or reloaded. The payment-channel
  filter applies to activity figures and transactions; anomalies, incidents and the forecast always cover all
  channels, because the model scores each merchant-day as a whole (D-042).
- Operator workflow (specification §1): network overview → incident or merchant → transactions →
  flagged day → explanation and next step.

| Page | Route | Main endpoints |
|---|---|---|
| Overview | `/` | filters, dashboard, incidents, anomalies |
| Incidents | `/incidents`, `/incidents/:id` | incidents, merchants, dashboard |
| Anomalies | `/anomalies`, `/anomalies/:merchantId/:date` | anomalies, incidents |
| Merchants | `/merchants`, `/merchants/:id` | merchants, transactions, anomalies, incidents, forecast for the merchant |
| Look ahead (E1) | `/forecast` | forecast, forecast merchants, backtest, dashboard |
| Notifications | `/notifications` | incidents (read status kept in the browser) |
| How it works | `/method` | none |

## 5. Technology stack and why

| Layer | Choice | Why |
|---|---|---|
| Data and model | Python 3.13, pandas, NumPy | About 33,000 transactions and 2,601 merchant-days fit in memory; one language for cleaning, detection, forecast and API (D-012). |
| Machine learning | scikit-learn | Isolation Forest in the detector; Random Forest and gradient boosting compared and rejected (D-014, D-015, D-036). Fixed seeds keep outputs reproducible. |
| Statistics | SciPy | Poisson and Negative-Binomial distributions for the forecast and its ranges (D-032). |
| API | FastAPI + uvicorn | Typed response models that validate and document every endpoint; interactive docs at `/docs`; read-only (D-018, D-040). |
| Storage | Files between stages, no database | Teams work independently against agreed columns; evaluators rebuild everything with one command; a read-only API needs no writes (D-013, D-018). |
| Frontend | React 19, TypeScript, Vite, React Router | Pages built from shared components; types that mirror the API make a contract change fail the type check; a fast dev server and build. |
| Data fetching | TanStack Query 5 | Caching, retries, and recovery when the API restarts. |
| Charts | Recharts 3, plus one custom SVG chart | Standard trend charts; the network pulse needs incident lanes and holiday markers, so it is drawn directly. |
| Styling | Tailwind CSS 4 | Colour and spacing tokens defined once (D-039). |
| Tests | pytest + httpx; Playwright | 360 backend tests; 78 browser tests on desktop, tablet and mobile, comparing the screen with the real API. |

## 6. Rules built into the design

- **Privacy:** `masked_pan` exists only inside `prepare_data.py`; processed files, outputs, API and screens never
  contain it (D-002, D-003).
- **No future data:** every reference uses earlier days only; E3 judges each period only up to its own last
  date (D-010, D-026).
- **Daily data:** a shared incident is a *possible* correlation; no root cause or same-moment timing is claimed.
- **Wording:** operational vocabulary only; forbidden terms are blocked in code and tested.

## 7. Ownership

| Team | Folder | Writes | Reads |
|---|---|---|---|
| Data prep | `backend/data/` | `data/processed/` | `data/*.csv` |
| AI | `backend/detection/` | `outputs/anomalies.csv`, `outputs/y_pred_anomalies.csv` | `data/processed/` |
| Innovation (E1) | `backend/forecast/` | `outputs/forecast*` | `data/processed/`, `outputs/anomalies.csv` |
| Innovation (E3, E4) | `backend/incidents/` | `outputs/incidents.csv`, `outputs/incident_members.csv`, `outputs/incident_priority.csv` | `outputs/anomalies.csv`, `data/processed/` |
| Backend | `backend/api/` | nothing (read-only) | `data/processed/`, `outputs/` |
| Frontend | `frontend/` | nothing | the API only |
| Business | `business/` | B1–B4 | the product |
| Everyone | `backend/tests/`, `frontend/tests/` | tests | — |

**Shared files** (coordinate before changing): `backend/requirements.txt`, `backend/pipeline.py`, `README.md`,
`docs/contracts.md`, `docs/decision_log.md` (append only).

## 8. Fixed paths: don't move these

| Path | Reason |
|---|---|
| `backend/data/prepare_data.py` | It locates the repository root from its own location (two folders up). |
| `backend/data/quality_checks.py` | It imports `prepare_data` from the same folder. |
| `data/*.csv` | Where the raw files are read from; `.gitignore` relies on this path. |
| `data/processed/` and its file names | Every team and the data docs reference them. |

## 9. Branch workflow

1. Update your local `main`: `git switch main`, then `git pull --ff-only`.
2. Create a branch for your work: `git switch -c feature/<module>`.
3. Commit often, inside your own folder.
4. Push your branch and integrate it into `main` after review; never force-push.
5. Before integrating: `pytest backend/tests`, `npx playwright test` in `frontend/`, and `python backend/pipeline.py`
   (needs the four official files in `data/`).
