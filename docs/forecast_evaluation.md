# Activity Forecast (E1, "Look Ahead"): method and evaluation

All numbers come from `python backend/forecast/forecast.py` on the
processed official data (history 2026-09-01 → 2026-11-13), with the anomaly
detector's output `outputs/anomalies.csv` available. They are saved in
`outputs/forecast_backtest.csv` and `outputs/forecast_summary.json`, and
shown in the product on the **Look ahead** page (`/forecast`).

Refreshed after the negative-amount correction (D-030) and the detector's rerun:
amounts changed, transaction counts did not, and the method in use is the same.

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
| Intervals | Negative-Binomial predictive (Gamma-Poisson). Network: sum of merchants, widened by a dispersion factor (1.18) measured on all non-holiday days. | Daily counts have variance/mean ≈ 1.02 on normal days, so a Poisson model fits. |
| Value | Forecast count × the merchant's average value per transaction (known amounts). The 80% interval comes from the 10th–90th percentiles of actual/forecast in the backtest. | Amounts are heavy-tailed (max 600,000), so empirical intervals are more honest than a parametric model. |

### Days kept out of "normal"

The forecast must not learn from outages or surges. In use (49 of 2,601
merchant-days, plus the 35 holiday merchant-days modelled separately):

| Reason | Count | Source |
|---|---|---|
| Labelled anomaly (training only) | 31 | `train_merchant_day.csv` labels. Used to choose which days are normal, never as model inputs. |
| Unusual count | 18 | Built-in filter: Poisson tail probability < 0.001 under the merchant's median weekday-adjusted level. It catches MER-7175 (25–29 Oct), MER-2729 (2–4 Nov) and MER-6434 (11–13 Nov) at or near 0, and the MER-7916 surge (26–29 Oct). |
| Detector-flagged day | 0 in the method in use | `outputs/anomalies.csv` has 150 flagged days (112 train, 38 test). They were **tested** as extra exclusions and did not help (section 3.2), so the method in use does not add them. |

## 3. Backtest

**Design.** Rolling origin: for each origin from 28 Sep to 6 Nov (40
origins), each method sees only days ≤ origin and forecasts the next 7 days.
That gives 9,828 merchant-days and 280 network-days. Tests check that
changing every day after the origin leaves the forecast unchanged, for
both models.

**Fair comparison.** Every method is scored on the **same** days.
*Normal* days are neither holidays nor anomalous. Anomalous means labelled,
flagged by the detector, or caught by the robust filter (9,087
merchant-days). *After anomaly* = normal days of merchants that had an
anomalous day in the 14 days up to the origin.

**Selection rule (unchanged, fixed before the comparison):** the lowest
merchant-level WAPE on normal days.

### 3.1 Merchant level, normal days (9,087 merchant-days)

| Method | MAE | WAPE | 80% coverage | 95% coverage |
|---|---|---|---|---|
| **Gamma-Poisson, all history, detector flags not used (in use)** | **2.88** | **22.4%** | **83.0%** | **96.6%** |
| Gamma-Poisson, all history, detector flags used | 2.88 | 22.5% | 83.2% | 96.5% |
| Gamma-Poisson, last 56 days | 2.88 | 22.5% | 83.3% | 96.4% |
| Gamma-Poisson, last 28 days | 2.90 | 22.6% | 83.9% | 96.4% |
| Gamma-Poisson, anomalous days not removed | 2.90 | 22.6% | 82.9% | 96.5% |
| Gamma-Poisson, last 14 days | 2.96 | 23.1% | 84.0% | 96.4% |
| **Gradient boosting (machine learning)** | 3.10 | 24.2% | 80.3% | 94.8% |
| Baseline: mean of the last 4 same weekdays | 3.31 | 25.8% | — | — |
| Baseline: same weekday last week | 4.43 | 34.6% | — | — |

Accuracy hardly degrades with horizon: WAPE goes from 22.2% on day 1 to
22.7% on day 7, because the level is stable and the weekly shape does most
of the work.

### 3.2 Does using the detector's flags help? No (decision D-035)

| Subset | WAPE without flags (in use) | WAPE with flags |
|---|---|---|
| Normal days (9,087) | **22.4%** | 22.5% |
| After an anomaly (1,535) | **21.1%** | 21.5% |
| New merchant, < 14 days of history (25) | **23.9%** | 36.1% |
| Network, normal days (273) | 4.3% | **4.2%** |
| Network, 80% / 95% coverage | 78.0% / 90.1% | **82.0% / 90.5%** |

- **Merchant level:** without the flags the forecast is better in 28 of 40 origins, by 0.05 WAPE points on average. That is consistent but small.
- **Why:** the labels and the robust filter already remove the large outages and surges. The detector's 93 extra training flags are mostly moderate days, so removing them mostly removes valid data.
- **New merchant:** the flags remove 2 of MER-6060's 11 days, which hurts the most.
- **Network:** the flags help slightly.
- **Decision:** the selection rule keeps the method without detector flags, and the flags stay tested and documented. If the detector is retrained, rerunning the forecast re-tests the choice automatically.

### 3.3 Machine-learning alternative: gradient boosting (decision D-036)

`backend/forecast/ml_model.py`:
- **Estimator:** `HistGradientBoostingRegressor` with Poisson loss.
- **Features at each origin:** 28- and 7-day merchant levels, the mean of the target weekday over the last 4 weeks, target weekday, horizon, history length and category.
- **Training data:** clean targets only, and only targets on or before the origin.
- **Holidays:** same treatment as the Gamma-Poisson model.
- **Hyperparameters:** fixed and not tuned on the backtest.

It beats both baselines (24.2% vs 25.8% and 34.6%) but **loses to the
Gamma-Poisson model** on every subset:

| Subset | Gamma-Poisson (in use) | Gradient boosting |
|---|---|---|
| Normal days | 22.4% | 24.2% |
| After an anomaly | 21.1% | 23.5% |
| Network, normal days | 4.3% | 4.8% |

Its 80% intervals are also less calibrated (80.3% vs 83.0%). With about 13
transactions per merchant per day, most day-to-day variation is Poisson
noise that no feature can predict. The count model captures the parts that
*are* predictable (level, weekly shape) with 1 parameter per merchant, so it
is both more accurate and easier to explain. The gradient boosting is
documented as the **rejected alternative**.

### 3.4 Network level, method in use (280 network-days)

| Subset | WAPE | 80% coverage | 95% coverage |
|---|---|---|---|
| Normal days | **4.3%** | 78.0% | 90.1% |
| All days | 5.2% | 76.1% | 87.9% |

## 4. Alerts

| Code | Scope | Rule | Current forecast |
|---|---|---|---|
| `expected_peak` | network | Forecast ≥ 90th percentile of observed normal days | Sat 14 Nov: 516 expected (threshold 511) |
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
2. **Network intervals are slightly narrow** (78% / 90% vs 80% / 95%). Merchant outages hit the network total in ways the "normal" model does not anticipate. Treat the network 95% interval as roughly a 90% interval.
3. **Short history.** 74 days: no trend, monthly or payday effects can be estimated. The weekly shape is shared by all merchants.
4. **Value intervals are empirical** and pooled across merchants. They are rougher than the count intervals.
5. **Forecast = normal activity.** It does not predict that an ongoing interruption will continue; that is signalled by `inactive_at_origin` instead.
6. **Lunar holidays** are not in the calendar. This is safe until 31 Dec 2026, and later dates are flagged.
7. **Small differences between the close candidates** (22.4%, 22.5%, 22.5%) are within noise. The selection rule picks one, but any of them would give nearly the same forecast.
8. **Gradient boosting can differ slightly between machines.** Its scores move in the third decimal with the scikit-learn version (e.g. 24.19% vs 24.20%); the Gamma-Poisson results reproduce byte for byte.
