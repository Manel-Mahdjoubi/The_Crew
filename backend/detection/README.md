# backend/detection — AI team

Anomaly detection: scores, criticality, signal type, explanations and the
official predictions.

## Inputs (read-only)

- `data/processed/train_merchant_day.csv`: features + labels (`is_anomaly`, `anomaly_type`)
- `data/processed/test_merchant_day.csv`: features, no labels
- `data/processed/clean_test_template.csv`: the keys to predict

Column meanings: [docs/data_dictionary.md](../../docs/data_dictionary.md).
Limitations to handle: [docs/TEAM_DATA_HANDOFF.md](../../docs/TEAM_DATA_HANDOFF.md) §5.

## Outputs (written by code only)

- `outputs/anomalies.csv`
- `outputs/y_pred_anomalies.csv`

Columns: [docs/contracts.md](../../docs/contracts.md).

## Entry point

`backend/detection/predict.py`. `backend/pipeline.py` runs it automatically
once it exists, from the repository root.

## Suggested files

`features.py`, `baseline.py`, `alternative.py`, `evaluate.py`,
`explanations.py`, `predict.py`. Report the evaluation in
`docs/model_evaluation.md`.

## Rules

- Use chronological validation that covers 2026-10-17 → 2026-10-24 (all training anomalies are there).
- Never use `is_anomaly` / `anomaly_type` as model inputs, and never hard-code test dates or merchants.
- Never read the raw CSVs. Everything you need is in `data/processed/`.
- Don't describe the score as a probability unless it is calibrated.
