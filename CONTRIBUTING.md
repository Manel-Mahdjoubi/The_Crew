# Contributing — working guide for this repository

SATIM Payment Anomaly Intelligence (TechnoCraft 2026, ENSIA × SATIM), team "The Crew".
A locally runnable platform that monitors merchants' daily electronic-payment
activity, detects **operational** anomalies, explains them with computed
evidence, groups them into incidents (E4) and prioritizes them (E3).
It is **not fraud detection**.

Read first: `README.md` (run guide) · `PROJECT_STATUS.md` (where we are) ·
`docs/contracts.md` (every CSV/API schema) · `docs/decision_log.md`
(authoritative decisions, summarized in `docs/DECISIONS.md`) ·
`docs/reference/SATIM_Hackathon_Specification_Claude_Optimized.md` (official rules).

## Stack (from `backend/requirements.txt` and the code)

- Python 3.13 (tested 3.13.9), pandas, numpy, scikit-learn, FastAPI, uvicorn, pytest, httpx.
- No database: stages exchange CSV files; the API loads them into memory (D-013, D-018).
- Frontend: **not started** (`frontend/` holds only a README; React + Vite on port 5173 is the plan, see CORS in `backend/api/config.py`).
- Local dev machine: Windows, Anaconda base Python, no project virtualenv.

## Architecture

```text
data/*.csv (raw, git-ignored, contains masked_pan)
  → backend/data/prepare_data.py + quality_checks.py   → data/processed/*.csv
  → backend/detection/predict.py                       → outputs/anomalies.csv, outputs/y_pred_anomalies.csv
  → backend/incidents/build_incidents.py   (E4)        → outputs/incidents.csv, outputs/incident_members.csv
  → backend/incidents/build_priorities.py  (E3)        → outputs/incident_priority.csv
  → backend/api (FastAPI, read-only)                   → JSON
  → frontend (planned; talks to the API only)
```

`backend/pipeline.py` runs stages 1–5 in order (stages 3–5 are optional: skipped if the script is missing).

## Folders

`data/` raw + `processed/` · `outputs/` generated results (committed) · `backend/{data,detection,incidents,api,tests}` ·
`frontend/` · `docs/` (architecture, contracts, data docs, decision log, `reference/`) · `business/` (B1–B4, not written yet).
Each team owns one folder; shared files are `README.md`, `backend/requirements.txt`, `backend/pipeline.py`,
`docs/contracts.md`, `docs/decision_log.md` (append-only).

## Commands (from the repository root)

```bash
pip install -r backend/requirements.txt
python backend/pipeline.py                     # full pipeline (needs the 4 raw CSVs in data/)
python backend/incidents/build_incidents.py    # E4 only
python backend/incidents/build_priorities.py   # E3 only
pytest backend/tests                           # all tests
uvicorn backend.api.main:app --reload --reload-dir backend   # API at http://127.0.0.1:8000 (docs: /docs)
cd frontend && npm run dev                     # frontend at http://localhost:5173 (API must be running)
git diff --check                               # before every commit
```

## Non-negotiable rules

1. **Never expose `masked_pan` or card numbers** in any output, response, log or doc. Only `prepare_data.py` sees it.
2. **Never commit raw CSVs** (`data/*.csv`).
3. **Never use the word "fraud"**, and never claim a root cause or same-moment timing (the data is daily).
4. **Never hard-code test dates, merchants or results**, never hand-edit `outputs/` (disqualifying per spec §8).
5. **Never read training labels at runtime** outside detection's validation; E3/E4 and the API must not use them.
6. **No future leakage**: references use past days only; E3 judges each split only up to its own last date.
7. **Do not invent** business facts, SATIM job titles, costs or thresholds; mark provisional values as provisional.
8. **E4 is closed**: do not change its rules, thresholds, IDs or memberships without an explicit request.

## Coding conventions

- Small pure functions over pandas; entry scripts only load, validate and write (see `backend/incidents/`).
- Entry scripts validate every input and output and **write nothing on failure** (exit code 1, `ERROR: ...`).
- Deterministic output: same inputs → byte-identical files. Thresholds live in one config dataclass.
- Text fields: plain-language, computed values only, "possible", no forbidden words (see `correlation.FORBIDDEN_WORDS`).
- API additions follow the plug-in pattern in `backend/api/README.md` (own loader, schema, route; one line in `main.py`).
- Tests in `backend/tests/test_<module>.py`: synthetic unit tests + property tests on real data (no hard-coded counts).

## Keeping the project consistent

- Change a CSV column or API field → update `docs/contracts.md` in the same change.
- Make a real design decision → append the next free `D-xxx` to `docs/decision_log.md` (look at the last entry
  first; the log is append-only, so a change to an old entry is a dated note under it), then add a line to
  `docs/DECISIONS.md`.
- Finish, start or break something → update `PROJECT_STATUS.md`.
- Before reporting work as done: `pytest backend/tests`, `python backend/pipeline.py`, `git diff --check`,
  and confirm committed outputs you did not intend to change are byte-identical.
- Git: show the Git steps and get approval before staging, committing, merging, pushing or switching
  branches. Never force-push; never push `main` without an explicit request.
