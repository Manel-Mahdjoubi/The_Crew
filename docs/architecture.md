# Architecture

A simple architecture for a three-day hackathon:
- **One repository and one Python environment.**
- **Pipeline stages that communicate through CSV files.**
- **A FastAPI backend that reads those files.**
- **A React frontend that talks only to the API.**

## Folder tree

```text
The_Crew/
├── README.md                      setup and run guide
├── .gitignore  .gitattributes
├── data/
│   ├── *.csv                      4 raw official files: git-ignored, never committed
│   └── processed/                 cleaned shared datasets (committed)
├── outputs/                       generated detection + incident results (committed)
├── backend/
│   ├── requirements.txt           the single shared Python requirements file
│   ├── pipeline.py                runs all stages in order
│   ├── data/                      data preparation + quality checks
│   ├── detection/                 anomaly detection, scores, explanations, predictions
│   ├── incidents/                 cross-merchant incidents, priority, recovery
│   ├── api/                       FastAPI application
│   └── tests/                     pytest tests
├── frontend/                      React dashboard
├── docs/
│   ├── architecture.md            this file
│   ├── contracts.md               shared CSV schemas + API contract
│   ├── data_dictionary.md  data_cleaning_report.md  TEAM_DATA_HANDOFF.md
│   ├── decision_log.md
│   └── reference/                 project brief + official specification
└── business/                      B1–B4 deliverables
```

## Ownership

Each team works in its own folder. Shared files are changed through a PR
that the affected teams review.

| Team | Working directory | Writes | Reads |
|---|---|---|---|
| Data prep | `backend/data/` | `data/processed/` | `data/*.csv` (raw) |
| AI | `backend/detection/` | `outputs/anomalies.csv`, `outputs/y_pred_anomalies.csv` | `data/processed/` |
| Innovation | `backend/incidents/`, `business/` | `outputs/incidents.csv` | `outputs/anomalies.csv`, `data/processed/` |
| Backend | `backend/api/` | nothing (read-only) | `data/processed/`, `outputs/` |
| Frontend | `frontend/` | nothing | the API only |
| Everyone | `backend/tests/test_<module>.py` | — | — |

**Shared files** (coordinate before changing):
- `backend/requirements.txt`
- `backend/pipeline.py`
- `README.md`
- `docs/contracts.md`
- `docs/decision_log.md` (append your own entries only)

## Data flow

```text
data/*.csv (raw, contains masked_pan)
     │
     ▼  backend/data/prepare_data.py   ← the only code that ever sees masked_pan
data/processed/*.csv
     │
     ▼  backend/detection/predict.py
outputs/anomalies.csv, outputs/y_pred_anomalies.csv
     │
     ▼  backend/incidents/build_incidents.py
outputs/incidents.csv
     │
     ▼  backend/api (FastAPI, read-only)
JSON over HTTP
     │
     ▼
frontend (React)
```

- **Between pipeline stages:** CSV files with the columns defined in [contracts.md](contracts.md). A team can change its internal code freely, as long as its output files keep the agreed columns.
- **Between the backend and the frontend:** HTTP/JSON with the endpoints defined in [contracts.md](contracts.md).
- **Reproducibility:** `python backend/pipeline.py` regenerates everything from the raw files. Every number the UI shows is computed by this pipeline, as required by specification §2.6 and §8.

## Fixed paths: don't move these

| Path | Reason |
|---|---|
| `backend/data/prepare_data.py` | It locates the repository root from its own location (two folders up). |
| `backend/data/quality_checks.py` | It imports `prepare_data` from the same folder. |
| `data/*.csv` | Where the raw files are read from; `.gitignore` relies on this path. |
| `data/processed/` and its file names | Every team and the data docs reference them. |

## Branch workflow

1. Update your local `main`: `git switch main`, then `git pull --ff-only`.
2. Create a branch for your work: `git switch -c feature/<module>`, e.g. `feature/detection`, `feature/api`, `feature/frontend`, `feature/incidents`.
3. Commit often, inside your own folder.
4. Push your branch and open a pull request into `main`. Never push to `main` directly.
5. Before merging, run `python backend/pipeline.py` and `pytest backend/tests`.
