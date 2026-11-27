# SATIM Payment Anomaly Intelligence — The Crew

TechnoCraft 2026 · ENSIA × SATIM. An integrated platform that monitors
merchants' electronic-payment activity, detects **operational anomalies**
(drops, surges, rejection increases, interruptions, atypical behaviour),
explains them with computed evidence, and groups them into prioritised
incidents.

> This is an operational monitoring tool. It is **not** fraud detection, and
> the word "fraud" is never used in the product.

- Architecture: [docs/architecture.md](docs/architecture.md) · Shared contracts: [docs/contracts.md](docs/contracts.md)

---

## 1. Requirements

- Python 3.13 (tested with 3.13.9)
- Node.js 18+ for the frontend (once it exists)
- The four official CSV files from the organizers

## 2. Setup

```bash
# from the repository root
pip install -r backend/requirements.txt
```

Place the official files in `data/` (they are git-ignored and never committed):

```text
data/X_train_transactions.csv
data/y_train_labels.csv
data/X_test_transactions.csv
data/y_pred_template.csv
```

## 3. Run the pipeline

```bash
python backend/pipeline.py
```

This runs every stage in order:

| Stage | Script | Writes | Status |
|---|---|---|---|
| 1. Data preparation | `backend/data/prepare_data.py` | `data/processed/` | ✅ available |
| 2. Data quality checks | `backend/data/quality_checks.py` | `data/processed/quality_checks.txt` | ✅ available (66 checks) |
| 3. Anomaly detection | `backend/detection/predict.py` | `outputs/anomalies.csv`, `outputs/y_pred_anomalies.csv` | ✅ available ([model evaluation](docs/model_evaluation.md)) |
| 4. Activity forecast (E1) | `backend/forecast/forecast.py` | `outputs/forecasts.csv`, `outputs/forecast_network.csv`, `outputs/forecast_backtest.csv`, `outputs/forecast_summary.json` | ✅ available |
| 5. Incident detection | `backend/incidents/build_incidents.py` | `outputs/incidents.csv`, `outputs/incident_members.csv` | ✅ correlation (E4) available ([rules](backend/incidents/README.md)) |
| 6. Incident prioritization | `backend/incidents/build_priorities.py` | `outputs/incident_priority.csv` | ✅ triage (E3) available: status, priority, rank, owner, action ([rules](backend/incidents/README.md)) |

The pipeline stops at the first failing stage. Stages that don't exist yet
are skipped with a message; they never produce placeholder results.

Stage 1 needs the four official raw CSVs (section 2); until they are placed
in `data/`, run the detection stage directly against the already-committed
`data/processed/` files instead:

```bash
python backend/detection/predict.py    # writes outputs/anomalies.csv, outputs/y_pred_anomalies.csv
python backend/detection/evaluate.py   # chronological validation, writes docs/model_evaluation.md
python backend/incidents/build_incidents.py   # writes outputs/incidents.csv, outputs/incident_members.csv
python backend/incidents/build_priorities.py  # writes outputs/incident_priority.csv
```

## 4. Run the tests

```bash
pytest backend/tests
```

## 5. Start the backend API

Run it **from the repository root** (from another folder it fails with
`No module named 'backend'`), and keep this terminal open while you use the frontend:

```bash
uvicorn backend.api.main:app --reload --reload-dir backend
```

`--reload-dir backend` restarts the API when backend code changes without scanning
`frontend/node_modules`. The API listens on `http://127.0.0.1:8000`.

Then open http://127.0.0.1:8000/docs to try every endpoint. The API serves
the cleaned data (dashboard, merchants, transactions, filters), the
anomaly detector's predictions (`/api/anomalies`) and the incident queue
with E3 priorities (`/api/incidents`), and the 7-day activity forecast of
E1 (`/api/forecast`). See [backend/api/README.md](backend/api/README.md).

## 6. Start the frontend

In a **second** terminal, with the API from section 5 still running:

```bash
cd frontend
npm install        # first time only
npm run dev        # http://localhost:5173
```

The frontend reads the API address from `VITE_API_BASE_URL` (default
`http://127.0.0.1:8000`; see `frontend/.env.example`). If the API is not running, every page
shows a banner with the command above and reloads by itself once the API answers. Details and
end-to-end tests: [frontend/README.md](frontend/README.md).

---

## Repository map

| Folder | Owner | What goes there |
|---|---|---|
| `data/` | Data prep | Raw official CSVs (git-ignored) and `processed/` (shared, committed) |
| `outputs/` | Generated | Detection and incident results, including the submission file |
| `backend/data/` | Data prep | Cleaning pipeline and quality checks |
| `backend/detection/` | AI team | Anomaly detection, scoring, explanations, predictions |
| `backend/forecast/` | Innovation team (E1) | 7-day activity forecast with intervals, backtest and alerts |
| `backend/incidents/` | Innovation team | Cross-merchant grouping, prioritisation, recovery status |
| `backend/api/` | Backend team | FastAPI application (reads files, serves JSON) |
| `backend/tests/` | Everyone | pytest tests, one file per module |
| `frontend/` | Frontend team | React dashboard (talks to the API only) |
| `docs/` | Everyone | Architecture, contracts, data docs, model and forecast evaluation, decision log |
| `business/` | Innovation / product | B1–B4 business deliverables |

## Known limitations

- **Few labels, one week.** All 31 labelled anomalies (7 episodes) fall in 17–24 Oct, and the alert threshold
  was chosen on that week, so the validation figures are indicative, not a hold-out result
  ([docs/model_evaluation.md](docs/model_evaluation.md)).
- **Partial drops are often missed.** At about 13 payments a day the activity-drop check needs a very large
  fall: 1 of the 11 labelled drop days is flagged, and by the no-activity check.
- **Unverified early flags.** Before the labelled week, 91 training days are flagged, 84 of them by the
  overall-pattern check, mostly in the first week when merchants have little history. They cannot be checked
  against labels, and incidents leave the short-history ones out (D-023).
- **Holidays.** The detector halves its drop and no-activity scores on 1 Nov, a date written in
  `backend/detection/features.py`; the forecast and the dashboard read a cited calendar (D-033). The
  forecast's holiday effect (× 0.61) comes from that single holiday.
- **Network forecast ranges are a little narrow:** in the backtest they held 78% and 90% of days instead of
  80% and 95% ([docs/forecast_evaluation.md](docs/forecast_evaluation.md)).
- **Provisional business values.** Criticality bands, incident thresholds, priority weights, recovery
  thresholds and owner roles wait for the business pack (D-017, D-022, D-026–D-029).
- **Two explanation modules.** The detector writes its explanations with `backend/detection/explanations.py`;
  `backend/explanations/` (D-019) is tested but not connected.

## Team rules

1. **Never expose `masked_pan`.** It exists only inside `backend/data/prepare_data.py`. Use `unique_cards` for card counts.
2. **Never commit the raw CSVs** (`data/*.csv`).
3. **Never use the word "fraud".** Use operational wording: activity drop, rejection increase, interruption, unusual surge, possible shared incident.
4. **No hand-edited or hard-coded results.** Every metric, prediction and explanation is computed by the pipeline.
5. **Work on a feature branch** (`feature/<module>`) and merge to `main` through a pull request.
6. **Record real decisions** in [docs/decision_log.md](docs/decision_log.md).
7. **Contract changes** (CSV columns, API fields) go through a PR that updates [docs/contracts.md](docs/contracts.md).
