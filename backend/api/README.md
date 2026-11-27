# backend/api — Backend team

A read-only FastAPI application that serves the dashboard. It **reads** the
cleaned datasets and returns JSON. It never trains models, modifies data,
or reads the raw CSVs.

## Run

```bash
pip install -r backend/requirements.txt
uvicorn backend.api.main:app --reload --reload-dir backend   # from the repository root
```

- API: http://127.0.0.1:8000 (uvicorn listens on IPv4; on some machines `localhost` resolves to IPv6 first)
- Interactive documentation (try every endpoint): http://127.0.0.1:8000/docs
- `--reload-dir backend` keeps the auto-reload from scanning `frontend/node_modules`.

## What is available now

| Endpoint | Returns |
|---|---|
| `GET /api/health` | Status, the processed files loaded (row counts) and the date range |
| `GET /api/filters` | Merchants, categories, channels, statuses, date range, train/test periods and the public holidays inside the date range (from `backend/forecast/holidays.py`), to fill the UI filters |
| `GET /api/dashboard` | Network KPIs, a comparison with the previous period of the same length, the daily trend (every day, including zero days), and breakdowns by channel, category and status |
| `GET /api/merchants` | One row per merchant: activity, amounts, rejection rate, active and zero-activity days. Supports `sort_by` and `order` |
| `GET /api/merchants/{merchant_id}` | Merchant summary, daily series with historical references, and channel and status breakdowns |
| `GET /api/transactions` | Paged transactions (`limit` ≤ 1000, `offset`, `status`, `order`). **No card data** |
| `GET /api/anomalies` | Paged **model predictions** from `outputs/anomalies.csv`. By default only flagged days of the test period (`split=test`, `is_anomaly=1`), sorted by score. Filters: the common ones except `channel`, plus `split` (`test`/`train`/`all`), `is_anomaly` (`1`/`0`/`all`), `signal`, `anomaly_type`, `criticality`, `min_score`; `sort_by`, `order`, `limit`, `offset` |
| `GET /api/anomalies/{merchant_id}/{date}` | One scored merchant-day (flagged or not) with its evidence and explanation; **404** if the merchant or the day is unknown |
| `GET /api/incidents` | Paged **incident queue**: E4's `incidents.csv` joined with E3's `incident_priority.csv` on `incident_id` (exact column names). By default the test split in `priority_rank` order. Filters: `split` (`test`/`train`/`all`), `status`, `scope`, `incident_type`, `min_priority`, `merchant_id` (incidents that include it), `start_date`/`end_date` (incidents overlapping the period); `sort_by` (`priority_rank`, `priority_score`, `start_date`), `order`, `limit`, `offset` |
| `GET /api/incidents/{incident_id}` | One incident (same fields) plus its `members` from `incident_members.csv`, each with the model's row from `anomalies.csv` (criticality, type, indicator, evidence, explanation); **404** if unknown |
| `GET /api/forecast` | **7-day forecast (E1)**: the network's expected transactions per day with 80%/95% ranges, value and alerts (`forecast_network.csv`), the model info and the number of merchants per alert |
| `GET /api/forecast/merchants` | One entry per merchant: its 7 forecast days (`forecasts.csv`), 7-day expected totals and alert codes. Filters: `merchant_id`, `category`, `alert`; `sort_by`, `order` |
| `GET /api/forecast/merchants/{merchant_id}` | One merchant's forecast; **404** if unknown |
| `GET /api/forecast/backtest` | Measured accuracy of every forecast method (`forecast_backtest.csv`); filters `scope`, `subset`, `horizon`, `method` |
| `GET /api/alerts/email/status` | Email-alert configuration: configured or not, missing variable names, masked recipients; never the key ([backend/alerts](../alerts/README.md)) |
| `GET /api/incidents/{incident_id}/email-alert/preview` | The incident's alert email as HTML; sends nothing |
| `POST /api/incidents/{incident_id}/email-alert` | The only write action: emails the incident to the configured administrator(s). No body; recipients come from the server; requires the header `X-SATIM-Action: send-email-alert`. **403** header missing, **404** unknown, **409** not eligible, **429** cooldown (10 min per incident) or hourly cap (20), **503** not configured, **502** provider failure. It sends an email; it does not change any data |

Common filters, validated the same way everywhere: `merchant_id`,
`start_date`, `end_date` (inclusive, `YYYY-MM-DD`), `category`, `channel`.
Invalid values return **400** `{"detail": "..."}`. An unknown merchant in a
path returns **404**.

**Anomalies** are the detector's predictions, never the training labels:
the anomaly module reads only `outputs/anomalies.csv`. While that file does
not exist, the list is empty and the detail returns 404. If it exists but is
invalid, both return **500** with the reason, never an empty result. The
file is reloaded automatically when it changes (e.g. after a pipeline rerun).
`channel` is rejected there, because anomalies are scored per merchant-day
across all channels.

**Incidents** come from E4 (grouping and evidence) and E3 (status, priority,
owner, action). Keep three things apart in the UI:
- `priority_score` / `priority_rank` are E3's **operational priority** within
  a split; a member's `criticality` is the **model's** severity band for one
  merchant-day. They are different scales.
- A `shared` incident is a **possible** correlation in daily data, never a
  confirmed cause (every response carries this in `note`).
- `estimated_affected_transactions` is an **estimate** (approximate
  transactions, not a financial loss); `grouping_reason`, `status_reason`,
  `priority_reason` and `suggested_action` are explanations.

Statuses describe the last date of each split (`status_as_of`), not today.
While none of the three incident files exists, the list is empty and the
detail returns 404. If only some exist, or any is invalid, both return
**500** with the reason. A member's anomaly fields are `null` when
`anomalies.csv` does not exist yet.

All model outputs are connected: anomalies, incidents and the forecast. Each
has its own loader in `outputs/`, schemas file and route module (see "Adding
a model output" below).

## Structure

```text
backend/api/
├── main.py           create_app(): CORS, error format, list of routers
├── config.py         paths, CORS origins, page sizes
├── store.py          loads data/processed/ once at startup and validates it
├── filters.py        the common filters (query parameters + validation)
├── metrics.py        indicator calculations: pure pandas functions, no HTTP
├── serialize.py      DataFrame -> JSON (NaN -> null)
├── schemas.py        response models: the exact JSON shape of every endpoint
├── schemas_anomalies.py  response models of the anomaly endpoints
├── schemas_incidents.py  response models of the incident endpoints
├── outputs/          loaders for model outputs (anomalies.py, incidents.py); None while files are missing
└── routes/           one module per area: meta, dashboard, merchants, transactions, anomalies, incidents
```

Each layer has one job: routes validate input and assemble responses,
`metrics.py` computes, `store.py` loads. A new feature should not have to
change existing files beyond one line in `main.py`.

## Data rules built into the code

| Rule | Where |
|---|---|
| Only `data/processed/` is read, never the raw CSVs | `store.py` |
| Any file with a `masked_pan` column is refused at startup | `store.py` (`FORBIDDEN_COLUMNS`) |
| Training labels (`is_anomaly`, `anomaly_type`) are never loaded or served: they are answers, not detections | `store.py` |
| Responses contain only fields declared in `schemas.py`, so nothing undeclared can leak | `schemas.py` + `response_model` |
| Empty values are `null`, never 0 (e.g. the rejection rate on a day without payments) | `serialize.py`, `metrics.py` |
| Days without transactions appear in every daily series | `metrics.py` (built on the merchant-day calendar) |
| `rejection_rate` = Declined / all transactions (D-008); amounts = sum of known amounts | `metrics.py` |

All indicators are computed from the clean transactions. Every filter,
including channel, therefore works the same way everywhere. The tests check
that the totals equal the processed merchant-day files.

## Adding a model output (anomalies, incidents, forecast)

Each model gets **its own new files**, so teams never edit the same code:

1. **Agree on the CSV columns** in [docs/contracts.md](../../docs/contracts.md): §2 anomalies, §4 incidents, §6 forecast.
2. **Create `backend/api/outputs/<name>.py`**, a loader that reads `outputs/<name>.csv` and returns `None` if the file does not exist yet, so endpoints return empty lists, never invented data.
3. **Add the response models** to a new `backend/api/schemas_<name>.py`, keeping `schemas.py` unchanged.
4. **Create `backend/api/routes/<name>.py`** with a `router`, reusing `common_filters` from `filters.py`.
5. **Register it** by appending `<name>.router` to `ROUTERS` in `main.py`. This is the only line changed in an existing file.
6. **Add tests** in `backend/tests/test_api_<name>.py`.

## Tests

```bash
pytest backend/tests
```

They cover:
- every endpoint;
- reconciliation with the processed files;
- zero-activity days and nulls;
- filters and error codes;
- privacy: no card pattern, no labels and no forbidden wording in any response.
