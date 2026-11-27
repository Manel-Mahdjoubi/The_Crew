# backend/forecast — Extension E1, "Look Ahead"

Forecasts the expected normal daily activity (transaction count and value)
of every merchant and of the whole network for the 7 days after the last
data day. Each forecast comes with 80% / 95% intervals, a backtest and
operator alerts.

## Run

```bash
python backend/forecast/forecast.py     # from the repository root, ~20 s
```

`backend/pipeline.py` runs it automatically after anomaly detection.

## Inputs (read-only)

- `data/processed/train_merchant_day.csv`, `test_merchant_day.csv`: the history. Labels are used only to keep anomalous training days out of "normal", never as inputs.
- `outputs/anomalies.csv`: **optional.** If present, days with `is_anomaly = 1` are also kept out of "normal".

## Outputs

`outputs/forecasts.csv`, `outputs/forecast_network.csv`,
`outputs/forecast_backtest.csv`, `outputs/forecast_summary.json`.
Columns: [docs/contracts.md](../../docs/contracts.md) §6.

## Files

| File | Role |
|---|---|
| `holidays.py` | Algerian public-holiday calendar (cited source) |
| `model.py` | Loading, the "normal day" filter, model fit and prediction |
| `backtest.py` | Rolling-origin backtest, baselines and metrics |
| `forecast.py` | Entry point: backtest → choose method → forecast → alerts → write files |

Method and results: [docs/forecast_evaluation.md](../../docs/forecast_evaluation.md).
Decisions: D-030 to D-033 in [docs/decision_log.md](../../docs/decision_log.md).
Tests: `backend/tests/test_forecast.py`.
