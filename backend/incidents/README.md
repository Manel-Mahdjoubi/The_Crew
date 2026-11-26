# backend/incidents — Innovation team

Groups individual anomalies into possible shared incidents, ranks them
(impact, urgency, confidence, actionability) and tracks recovery status.
Corresponds to extensions E3 + E4.

## Inputs (read-only)

- `outputs/anomalies.csv` (from `backend/detection/`)
- `data/processed/train_merchant_day.csv`, `data/processed/test_merchant_day.csv` (indicators, channels, categories)

## Output (written by code only)

- `outputs/incidents.csv`. Columns: [docs/contracts.md](../../docs/contracts.md).

## Entry point

`backend/incidents/build_incidents.py`. `backend/pipeline.py` runs it after
detection, once it exists.

## Suggested files

`correlation.py`, `prioritization.py`, `build_incidents.py`.

## Rules

- Describe groups as **possible shared incidents**, never as proven root causes.
- The data is daily: don't claim minute-level simultaneity.
- Recovery status is computed from indicators; never change raw or processed data to represent it.
- Document the priority formula and its weights in `docs/decision_log.md`.
