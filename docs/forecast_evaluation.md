# Activity Forecast (E1, "Look Ahead"): method and evaluation

All numbers come from `python backend/forecast/forecast.py` on the
processed official data (history 2026-09-01 → 2026-11-13), with the anomaly
detector's output `outputs/anomalies.csv` available. They are saved in
`outputs/forecast_backtest.csv` and `outputs/forecast_summary.json`, and
shown in the product on the **Look ahead** page (`/forecast`).

**Current version:** rerun after the detector was replaced (D-039). The
forecast code is unchanged; only its input changed (119 detector-flagged
days instead of 150). As a result the backtest now selects the method that
uses the detector's flags (D-040, section 3.2). Earlier figures are in
D-035 and in this file's Git history.

## 1. What is forecast

For each merchant and for the network: the **expected normal** number of
transactions per day, and its value, for the 7 days after the last data day
(currently 14–20 Nov 2026), with 80% and 95% prediction intervals.

"Normal" means: if no operational anomaly occurs. This makes the forecast
usable as tomorrow's reference: an operator can see at a glance whether
activity is where it should be.

## 2. Model in use: Gamma-Poisson, all history

```
count(merchant m, day d) ~ Poisson( level_m × weekday_factor[dow(d)] × holiday_factor )
```

| Part | How it is estimated | Why |
|---|---|---|
| `weekday_factor` | One shared weekly shape: mean of count ÷ merchant mean on normal days. Currently Fri 1.10, Sat 1.13, Thu 0.93, other days 0.95–0.97. | Network activity is ~13% higher on the Algerian weekend. At ~13 transactions/day, a separate weekly shape per merchant would mostly fit noise. |
| `level_m` | Gamma prior centred on the merchant's category level, worth 2 days of data, updated with the merchant's normal days. | Long histories are driven by their own data. The new merchant MER-6060 (11 days) starts near its category and gets a wider interval. |
| `holiday_factor` | Actual ÷ expected network activity on past public holidays: **0.61** (1 Nov, the only holiday in the data). | Holiday dips are expected, not outages. |
| Intervals | Negative-Binomial predictive (Gamma-Poisson). Network: sum of merchants, widened by a dispersion factor (1.19) measured on all non-holiday days. | Daily counts have variance/mean ≈ 1.02 on normal days, so a Poisson model fits. |
| Value | Forecast count × the merchant's average value per transaction (known amounts). The 80% interval comes from the 10th–90th percentiles of actual/forecast in the backtest. | Amounts are heavy-tailed (max 600,000), so empirical intervals are more honest than a parametric model. |

### Days kept out of "normal"

The forecast must not learn from outages or surges. In use: **120 of 2,601
merchant-days** (`forecast_summary.json`, `excluded_merchant_days`), plus the
35 holiday merchant-days modelled separately. A day is excluded if any of
these applies (they overlap):

| Reason | Source |
|---|---|
| Labelled anomaly (training only, 31 days) | `train_merchant_day.csv` labels. Used to choose which days are normal, never as model inputs. |
| Detector-flagged day (119 days: 62 train, 57 test) | `outputs/anomalies.csv`. Used in the method in use because the backtest selected it (section 3.2, D-040). |
| Unusual count | Built-in filter: Poisson tail probability < 0.001 under the merchant's median weekday-adjusted level (for example MER-7175 on 25–29 Oct, MER-2729 on 2–4 Nov and MER-6434 on 11–13 Nov at or near 0). With the current detector, every day it catches is also labelled or flagged, so the summary counts all 120 under `anomaly`. |

## 3. Backtest

**Design.** Rolling origin: for each origin from 28 Sep to 6 Nov (40
origins), each method sees only days ≤ origin and forecasts the next 7 days.
That gives 9,828 merchant-days and 280 network-days. Tests check that
changing every day after the origin leaves the forecast unchanged, for
both models.

**Fair comparison.** Every method is scored on the **same** days.
*Normal* days are neither holidays nor anomalous. Anomalous means labelled,
flagged by the detector, or caught by the robust filter (8,916
merchant-days; 9,080 with the previous detector, so the sets before and
after D-039 are not identical). *After anomaly* = normal days of merchants
that had an anomalous day in the 14 days up to the origin.

**Selection rule (unchanged, fixed before the comparison):** the lowest
merchant-level WAPE on normal days.

### 3.1 Merchant level, normal days (8,916 merchant-days)

| Method | MAE | WAPE | 80% coverage | 95% coverage |
|---|---|---|---|---|
| **Gamma-Poisson, all history, detector flags used (in use)** | **2.84** | **22.09%** | **83.1%** | **97.0%** |
| Gamma-Poisson, all history, detector flags not used | 2.84 | 22.10% | 83.2% | 97.0% |
| Gamma-Poisson, last 56 days | 2.85 | 22.11% | 83.3% | 97.0% |
| Gamma-Poisson, last 28 days | 2.85 | 22.14% | 84.3% | 96.8% |
| Gamma-Poisson, anomalous days not removed | 2.87 | 22.27% | 83.2% | 97.1% |
| Gamma-Poisson, last 14 days | 2.91 | 22.58% | 84.3% | 96.7% |
| **Gradient boosting (machine learning)** | 3.05 | 23.67% | 80.9% | 95.4% |
| Baseline: mean of the last 4 same weekdays | 3.27 | 25.37% | — | — |
| Baseline: same weekday last week | 4.40 | 34.13% | — | — |

Accuracy hardly degrades with horizon: WAPE goes from 21.8% on day 1 to
22.3% on day 7, because the level is stable and the weekly shape does most
of the work.

### 3.2 Does using the detector's flags help? A tie for merchants, slightly worse for the network (D-040)

With the current detector (D-039):

| Subset | WAPE without flags | WAPE with flags (in use) |
|---|---|---|
| Normal days (8,916) | 22.10% | **22.09%** |
| After an anomaly (2,746) | 21.24% | **21.17%** |
| New merchant, < 14 days of history (28) | **21.59%** | 21.66% |
| Network, normal days (273) | **4.28%** | 4.38% |
| Network, 80% / 95% coverage | **78.0%** / 90.1% | 76.9% / **91.2%** |

- **Merchant level:** the selection rule (lowest merchant WAPE on normal days) now picks the method with flags, by 0.01 WAPE points. That is a tie, not an improvement.
- **Network level:** slightly worse with the flags (4.38% vs 4.28% WAPE, 80% coverage 76.9% vs 78.0%). This is accepted and recorded in D-040; the forecast code is unchanged.
- **Compared with the previous version** (method then in use, without flags): merchant normal days 22.44% → 22.09%, new merchant 23.88% → 21.66%, after an anomaly 21.11% → 21.17%, network normal days 4.28% → 4.38%.
- **History:** with the previous detector (150 flagged days, many of them moderate days flagged by its Isolation Forest) the flags did not help and the method without them was in use (D-035). The current detector flags fewer moderate days.
- **Decision:** keep the automatic selection (D-040). Every pipeline run re-tests it.

### 3.3 Machine-learning alternative: gradient boosting (decision D-036)

`backend/forecast/ml_model.py`:
- **Estimator:** `HistGradientBoostingRegressor` with Poisson loss.
- **Features at each origin:** 28- and 7-day merchant levels, the mean of the target weekday over the last 4 weeks, target weekday, horizon, history length and category.
- **Training data:** clean targets only, and only targets on or before the origin.
- **Holidays:** same treatment as the Gamma-Poisson model.
- **Hyperparameters:** fixed and not tuned on the backtest.

It beats both baselines (23.7% vs 25.4% and 34.1%) but **loses to the
Gamma-Poisson model** on every subset:

| Subset | Gamma-Poisson (in use) | Gradient boosting |
|---|---|---|
| Normal days | 22.1% | 23.7% |
| After an anomaly | 21.2% | 23.0% |
| New merchant | 21.7% | 34.7% |
| Network, normal days | 4.4% | 4.7% |

Its 80% intervals are also less calibrated (80.9% vs 83.1%). With about 13
transactions per merchant per day, most day-to-day variation is Poisson
noise that no feature can predict. The count model captures the parts that
*are* predictable (level, weekly shape) with 1 parameter per merchant, so it
is both more accurate and easier to explain. The gradient boosting is
documented as the **rejected alternative**.

### 3.4 Network level, method in use (280 network-days)

| Subset | WAPE | 80% coverage | 95% coverage |
|---|---|---|---|
| Normal days | **4.4%** | 76.9% | 91.2% |
| All days | 5.3% | 75.0% | 88.9% |

## 4. Alerts

| Code | Scope | Rule | Current forecast |
|---|---|---|---|
| `expected_peak` | network | Forecast ≥ 90th percentile of observed normal days | Sat 14 Nov: 517 expected (threshold 511) |
| `possible_record` | network | Upper 95% bound > busiest observed day (531) | Sat 14 Nov, Fri 20 Nov |
| `expected_drop` | both | Public holiday, or forecast ≤ 80% of the usual level | none in 14–20 Nov |
| `inactive_at_origin` | merchant | 0 transactions on the last data day(s), usual level ≥ 3/day | MER-6434: 2 days silent, ~16–19/day missing if it continues |
| `low_history` | merchant | < 14 days of history | MER-6060 |
| `holiday_unmodelled`, `calendar_incomplete` | both | Holiday with no past evidence; date outside the verified calendar | — |

## 5. Where it appears in the product

- **API:**
  - `GET /api/forecast` (network, model information, alert counts);
  - `GET /api/forecast/merchants` and `GET /api/forecast/merchants/{merchant_id}`;
  - `GET /api/forecast/backtest`.
  - Contract: [contracts.md](contracts.md) §5 and §6.
- **Look ahead page (`/forecast`):**
  - network chart (last 28 days and the next 7, with both ranges);
  - day-by-day table with alerts;
  - merchants to watch;
  - every merchant's 7-day expectation;
  - "How accurate is this?" with this backtest, the rejected alternative and the detector result.
- **Merchant page:** a "Next 7 days" panel with the merchant's chart, ranges and alerts.

## 6. Limitations (honest blind spots)

1. **Holiday effect from one observation.** 0.61 comes from 1 Nov only. It is applied network-wide, although merchants may react differently (e.g. MER-3470 had 0 transactions on 1 Nov). Before 1 Nov the model had no holiday information: in the backtest, holidays were over-forecast by about 63% network-wide.
2. **Network intervals are slightly narrow** (77% / 91% vs 80% / 95%; using the detector's flags made the 80% interval slightly narrower, D-040). Merchant outages hit the network total in ways the "normal" model does not anticipate. Treat the network 95% interval as roughly a 90% interval.
3. **Short history.** 74 days: no trend, monthly or payday effects can be estimated. The weekly shape is shared by all merchants.
4. **Value intervals are empirical** and pooled across merchants. They are rougher than the count intervals.
5. **Forecast = normal activity.** It does not predict that an ongoing interruption will continue; that is signalled by `inactive_at_origin` instead.
6. **Lunar holidays** are not in the calendar. This is safe until 31 Dec 2026, and later dates are flagged.
7. **Small differences between the close candidates** (22.09%, 22.10%, 22.11%) are within noise. The selection rule picks one, but any of them would give nearly the same forecast.
8. **Gradient boosting can differ slightly between machines.** Its scores move in the third decimal with the scikit-learn version (e.g. 24.19% vs 24.20% in an earlier run, before D-039); the Gamma-Poisson results reproduce byte for byte.
