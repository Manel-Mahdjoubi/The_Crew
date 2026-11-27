# backend/api — Backend team

A read-only FastAPI application that serves the dashboard. It **reads** the
cleaned datasets and returns JSON. It never trains models, modifies data,
or reads the raw CSVs.

## Run

```bash
pip install -r backend/requirements.txt
uvicorn backend.api.main:app --reload      # from the repository root
```

- API: http://localhost:8000
- Interactive documentation (try every endpoint): http://localhost:8000/docs

## What is available now

| Endpoint | Returns |
|---|---|
| `GET /api/health` | Status, the processed files loaded (row counts) and the date range |
| `GET /api/filters` | Merchants, categories, channels, statuses, date range and train/test periods, to fill the UI filters |
| `GET /api/dashboard` | Network KPIs, a comparison with the previous period of the same length, the daily trend (every day, including zero days), and breakdowns by channel, category and status |
| `GET /api/merchants` | One row per merchant: activity, amounts, rejection rate, active and zero-activity days. Supports `sort_by` and `order` |
| `GET /api/merchants/{merchant_id}` | Merchant summary, daily series with historical references, and channel and status breakdowns |
| `GET /api/transactions` | Paged transactions (`limit` ≤ 1000, `offset`, `status`, `order`). **No card data** |

Common filters, validated the same way everywhere: `merchant_id`,
`start_date`, `end_date` (inclusive, `YYYY-MM-DD`), `category`, `channel`.
Invalid values return **400** `{"detail": "..."}`. An unknown merchant in a
path returns **404**.

**Not connected yet, on purpose:** anomaly detections, incidents and the
forecast. Those models will be rerun before they are plugged in; see
"Adding a model output" below.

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
└── routes/           one module per area: meta, dashboard, merchants, transactions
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
pytest backend/tests/test_api.py
```

They cover:
- every endpoint;
- reconciliation with the processed files;
- zero-activity days and nulls;
- filters and error codes;
- privacy: no card pattern, no labels and no forbidden wording in any response.
