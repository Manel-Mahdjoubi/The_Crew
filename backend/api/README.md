# backend/api — Backend team

FastAPI application that serves the dashboard. It **reads** the pipeline's
files and returns JSON. It does not train models or modify data.

## Inputs (read-only)

- `data/processed/*.csv`: merchant-day indicators and transactions
- `outputs/anomalies.csv`, `outputs/incidents.csv`: when they exist (return empty lists until then)

## Entry point

`backend/api/main.py` exposing `app`. Run it from the repository root:

```bash
uvicorn backend.api.main:app --reload
```

## Suggested files

`main.py` (app + CORS), `store.py` (load the CSVs once), `schemas.py`,
`routes/` (dashboard, merchants, transactions, anomalies, incidents).

Endpoints and response fields: [docs/contracts.md](../../docs/contracts.md).

## Rules

- Never return `masked_pan`. It isn't in the processed files; keep it that way.
- Return empty values as `null`, never as 0. An empty rate means "undefined" (no transactions that day).
- No hard-coded metrics: every number comes from the files.
