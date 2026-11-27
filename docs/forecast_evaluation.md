# Activity Forecast (E1, "Look Ahead"): method and evaluation

All numbers come from `python backend/forecast/forecast.py` on the
processed official data (history 2026-09-01 → 2026-11-13). They are saved in
`outputs/forecast_backtest.csv` and `outputs/forecast_summary.json`. These
numbers were produced **without** the anomaly detector's output, which did
not exist yet. Rerun after `outputs/anomalies.csv` exists.

## 1. What is forecast

For each merchant and for the network: the **expected normal** number of
transactions per day, and its value, for the 7 days after the last data day
(currently 14–20 Nov 2026). Intervals: 80% and 95%.

"Normal" means: if no operational anomaly occurs. This makes the forecast
usable as tomorrow's reference: an operator can see at a glance whether
activity is where it should be.

## 2. Model

```
count(merchant m, day d) ~ Poisson( level_m × weekday_factor[dow(d)] × holiday_factor )
```

| Part | How it is estimated | Why |
|---|---|---|
| `weekday_factor` | One shared weekly shape: mean of count ÷ merchant mean on normal days. Currently Fri 1.10, Sat 1.13, Thu 0.93, other days 0.95–0.97. | Network activity is ~13% higher on the Algerian weekend. At ~13 transactions/day, a separate weekly shape per merchant would mostly fit noise. |
| `level_m` | Gamma prior centred on the merchant's category level, worth 2 days of data, updated with the merchant's normal days. | Long histories are driven by their own data. The new merchant MER-6060 (11 days) starts near its category and its interval is wider. |
| `holiday_factor` | actual ÷ expected network activity on past public holidays: **0.61** (1 Nov). | Holiday dips are expected, not outages. |
| Intervals | Negative-Binomial predictive (Gamma-Poisson). Network: sum of merchants, widened by a dispersion factor (1.18) measured on all non-holiday days. | Daily counts have variance/mean ≈ 1.02 on normal days, so a Poisson model fits. |
| Value | forecast count × the merchant's average value per transaction (known amounts). Its 80% interval comes from the 10th–90th percentiles of actual/forecast in the backtest. | Amounts are heavy-tailed (max 600,000), so empirical intervals are more honest than a parametric model. |

### Days kept out of "normal"

The forecast must not learn from outages or surges. Excluded (49 of 2,601
merchant-days):

| Reason | Count | Source |
|---|---|---|
| Labelled anomaly (training only) | 31 | `train_merchant_day.csv` labels. Used to choose the training days, never as an input. |
| Detected anomaly | 0 for now | `outputs/anomalies.csv`, once the detector produces it |
| Unusual count | 18 | Built-in filter: Poisson tail probability < 0.001 under the merchant's median weekday-adjusted level. It catches MER-7175 (25–29 Oct), MER-2729 (2–4 Nov) and MER-6434 (11–13 Nov) at or near 0, and the MER-7916 surge (26–29 Oct). |
| Public holiday | 35 (1 Nov, not counted in the 49) | Modelled by `holiday_factor` instead |

## 3. Backtest

**Design.** Rolling origin: for each origin from 28 Sep to 6 Nov (40 origins),
each method sees only days ≤ origin and forecasts the next 7 days. That gives
9,828 scored merchant-days. Leakage is ruled out by a test: changing all
data after the origin does not change the forecast.

**Scored subsets.** *Normal* = not a holiday and not anomalous. *After
anomaly* = normal days of merchants that had an anomalous day in the 14
days up to the origin.

### Merchant level, normal days (9,258 merchant-days)

| Method | MAE | WAPE | 80% coverage | 95% coverage |
|---|---|---|---|---|
| **Gamma-Poisson, full history (chosen)** | **2.92** | **22.6%** | **82.4%** | **96.4%** |
| Gamma-Poisson, 56-day window | 2.92 | 22.6% | 82.4% | 96.4% |
| Gamma-Poisson, 28-day window | 2.93 | 22.7% | 83.2% | 96.2% |
| Gamma-Poisson, 14-day window | 2.99 | 23.2% | 83.4% | 96.1% |
| Gamma-Poisson, no exclusion of anomalies | 2.95 | 22.8% | 82.4% | 96.3% |
| Mean of last 4 same weekdays (baseline) | 3.34 | 25.9% | — | — |
| Same weekday last week (baseline) | 4.44 | 34.4% | — | — |

Accuracy hardly degrades with horizon: WAPE goes from 22.4% on day 1 to
22.8% on day 7, because the level is stable and the weekly shape does most
of the work.

### Where excluding anomalies matters: after an anomaly (901 merchant-days)

| Method | WAPE |
|---|---|
| **Gamma-Poisson with exclusion** | **22.0%** |
| Gamma-Poisson without exclusion | 23.9% |
| Mean of last 4 same weekdays | 31.1% |
| Same weekday last week | 56.4% |

Baselines that copy recent days carry an outage straight into the forecast.

### Network level (280 network-days)

| Subset | WAPE | 80% coverage | 95% coverage |
|---|---|---|---|
| Normal days | **4.3%** | 78.0% | 90.1% |
| All days | 5.2% | 76.1% | 87.9% |

### New merchant (MER-6060, 28 merchant-days with < 14 days of history)

WAPE 21.6%, 80% coverage 89%: comparable to established merchants, with
appropriately wider intervals. The sample is small.

## 4. Alerts

| Code | Scope | Rule | Example in the current forecast |
|---|---|---|---|
| `expected_peak` | network | Forecast ≥ 90th percentile of observed normal days | Sat 14 Nov: 516 expected (threshold 511) |
| `possible_record` | network | Upper 95% bound > busiest observed day (531) | Sat 14 Nov, Fri 20 Nov |
| `expected_drop` | both | Public holiday, or forecast ≤ 80% of the usual level | none in 14–20 Nov |
| `inactive_at_origin` | merchant | 0 transactions on the last data day(s), usual level ≥ 3/day | MER-6434: 2 days silent, ~16–19/day missing if it continues |
| `low_history` | merchant | < 14 days of history | MER-6060 |
| `holiday_unmodelled`, `calendar_incomplete` | both | Holiday with no past evidence; date outside the verified calendar | — |

## 5. Limitations (honest blind spots)

1. **Holiday effect from one observation.** 0.61 comes from 1 Nov only. It is applied network-wide, although merchants may react differently (e.g. MER-3470 had 0 transactions on 1 Nov). Before 1 Nov the model had no holiday information: in the backtest, 1 Nov was over-forecast by 64%.
2. **Network intervals are slightly narrow** (78% / 90% vs 80% / 95%). Merchant outages hit the network total in ways the "normal" model does not anticipate. Treat the network 95% interval as roughly a 90% interval.
3. **Short history.** 74 days: no trend, monthly or payday effects can be estimated. The weekly shape is shared by all merchants.
4. **Value intervals are empirical** and pooled across merchants. They are rougher than the count intervals.
5. **Forecast = normal activity.** It does not predict that an ongoing interruption will continue; that is signalled by `inactive_at_origin` instead.
6. **Lunar holidays** are not in the calendar. This is safe until 31 Dec 2026, and later dates are flagged.
7. **The detector is not plugged in yet.** When `outputs/anomalies.csv` exists, rerun and update this report. The built-in filter may then be partly redundant.
