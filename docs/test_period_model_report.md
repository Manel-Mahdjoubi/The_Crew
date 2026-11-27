# Model Run Against `test_merchant_day.csv` — Detailed Report

**Commit:** `5e57ade` on `feature/model-improvements`
**Input:** `data/processed/test_merchant_day.csv` (711 rows, 36 merchants, 2026-10-25 … 2026-11-13)
**Outputs:** `outputs/v2/anomalies.csv`, `outputs/v2/y_pred_anomalies.csv`
**Command:** `python backend/detection/v2/predict.py`
**Test suite at this commit:** 104 passed, 1 skipped

---

## 0. What this report is, and what it is not

`test_merchant_day.csv` **has no label column.** It carries 47 columns against
the training file's 49; `is_anomaly` and `anomaly_type` are absent by design.

Therefore **no accuracy metric can be computed on this period.** There is no
precision, no recall, no F1, no confusion matrix, no ROC. Any such figure would
require inventing ground truth.

What follows is therefore of two kinds, kept strictly apart:

| Section | Kind of claim |
|---|---|
| §2–§8 | **Descriptive statistics** of the model's output on unlabelled data. Alert counts, rates and distributions. No correctness claim. |
| §9 | **Development metrics** on 2026-10-17 … 10-24, which *is* labelled. These are development evidence, already used for threshold selection and inspection, and are **not** independent validation. |

**The 412 flagged merchant-days in this period are predictions, not findings.**
None has been confirmed as a true or false anomaly by anyone. This report does
not claim the model is accurate, and it cannot.

---

## 1. Integrity of the run

| Check | Result |
|---|---|
| Rows scored | 711 of 711 |
| Submission row count matches template | 711 = 711 |
| Key order identical to template | **yes** |
| Duplicate `(merchant_id, date)` keys | 0 |
| Null values in required columns | 0 |
| `is_anomaly` ∈ {0,1} | yes |
| `anomaly_score` within [0,100] | yes (min 10.69, max 100.00) |
| Submission columns | `merchant_id, date, is_anomaly, anomaly_score` |
| `masked_pan` or card-like digit sequence in either output | **0 occurrences** |
| The word "fraud" in any explanation | **0 occurrences** |
| Flagged rows with an empty explanation, empty signal, or type `NORMAL` | **0** |
| Official input files modified | none |

---

## 2. Input characterisation

| | |
|---|---:|
| Merchant-days | 711 |
| Merchants | 36 (35 seen in training + 1 new) |
| Date span | 2026-10-25 … 2026-11-13 (20 days) |
| Total transactions | 8,732 |
| Zero-activity merchant-days | 11 |
| Merchant-days with ≥1 contactless transaction | 406 |

---

## 3. Headline output

| Measure | Count | Rate |
|---|---:|---:|
| **Statistical alerts** (`is_anomaly_statistical`) | **67** | 9.42% |
| **Business-rule violations** (contactless > 2,500) | **371** | 52.18% |
| **Operational alerts** (`is_anomaly`, the union) | **412** | 57.95% |

Breakdown by `detection_source`:

| source | rows |
|---|---:|
| `business_rule` only | 345 |
| `statistical` only | 41 |
| `statistical+business_rule` | 26 |
| not flagged | 299 |

**These two numbers must not be conflated.** The 67 are probabilistic
statements about merchant behaviour. The 371 are factual statements that a
transaction exceeded a mandated amount. The operational total of 412 is what an
operator would see; the 67 is what any discussion of *detection* refers to.

### Statistical alerts by type

| type | count |
|---|---:|
| SPIKE_DECLINED | 24 |
| DROP_VOLUME | 15 |
| INTERRUPTION | 11 |
| SPIKE_AMOUNT | 10 |
| ATYPICAL_SURGE | 7 |

### Criticality of all 412 flagged rows

| band | count |
|---|---:|
| critical | 25 |
| high | 42 |
| medium | 310 |
| low | 35 |

The `medium` band is dominated by business-rule violations, which are floored
at `medium` by design so a compliance breach is never published as
un-triageable.

### Monitoring state

| state | rows | statistical alerts |
|---|---:|---:|
| monitored | 704 | 67 |
| low_confidence | 7 | **0** |
| not_monitored | 0 | 0 |

No low-confidence row raised a statistical alert, as intended.

---

## 4. Distribution over dates — two clusters dominate

| date | day | network volume | vs median | network decline rate | statistical alerts |
|---|---|---:|---:|---:|---:|
| 2026-10-25 | Sun | 424 | 0.97 | 0.024 | 3 |
| 2026-10-26 | Mon | 441 | 1.00 | 0.043 | 6 |
| 2026-10-27 | Tue | 434 | 0.99 | 0.051 | 7 |
| 2026-10-28 | Wed | 416 | 0.95 | 0.031 | 5 |
| 2026-10-29 | Thu | 422 | 0.96 | 0.024 | 3 |
| 2026-10-30 | Fri | 492 | 1.12 | 0.028 | 1 |
| 2026-10-31 | Sat | 531 | 1.21 | 0.024 | 0 |
| **2026-11-01** | **Sun** | **266** | **0.61** | 0.026 | **9** |
| 2026-11-02 | Mon | 444 | 1.01 | 0.014 | 1 |
| 2026-11-03 | Tue | 406 | 0.92 | 0.025 | 3 |
| 2026-11-04 | Wed | 438 | 1.00 | 0.034 | 2 |
| **2026-11-05** | **Thu** | 441 | 1.00 | **0.161** | **14** |
| 2026-11-06 | Fri | 495 | 1.13 | 0.026 | 3 |
| 2026-11-07 | Sat | 523 | 1.19 | 0.031 | 0 |
| 2026-11-08 | Sun | 444 | 1.01 | 0.036 | 0 |
| 2026-11-09 | Mon | 467 | 1.06 | 0.030 | 3 |
| 2026-11-10 | Tue | 423 | 0.96 | 0.021 | 2 |
| 2026-11-11 | Wed | 385 | 0.88 | 0.029 | 2 |
| 2026-11-12 | Thu | 383 | 0.87 | 0.037 | 2 |
| 2026-11-13 | Fri | 457 | 1.04 | 0.020 | 1 |

**23 of the 67 statistical alerts (34%) fall on just two dates**, and both look
network-wide rather than merchant-specific:

- **2026-11-01** — network volume at **0.61× median**, far below every other
  day (next lowest 0.87×). Decline rate is normal (0.026). This is Algeria's
  Revolution Anniversary. The model has **no holiday awareness**, so it reports
  9 independent merchant drops.
- **2026-11-05** — network decline rate **0.161** against a calibration mean of
  0.027 and maximum of 0.050, roughly 14 standard deviations out, while volume
  is exactly normal. The model has **no network-level layer**, so it reports 14
  independent merchant decline spikes.

Neither cluster is evidence the model is wrong — a genuine outage would look
like this too. But **the model cannot currently tell an operator that these are
probably one event each**, and that is a real operational cost: 23 alerts where
2 incidents would be more useful.

### By weekday

| day | statistical alerts |
|---|---:|
| Thursday | 19 |
| Sunday | 12 |
| Tuesday | 12 |
| Monday | 10 |
| Wednesday | 9 |
| Friday | 5 |
| Saturday | **0** |

Friday and Saturday — Algeria's weekend — produce 5 and 0 alerts across 20
days. This is consistent with the weekday correction now in force raising
weekend expectations, but with 2 weekend days per week in a 20-day window it is
too small a sample to call it validated.

---

## 5. Distribution over merchants and categories

**28 of 36 merchants** received at least one statistical alert; 8 received none.
The most-alerted merchants:

| merchant | alerts |
|---|---:|
| MER-1247, MER-2729, MER-3470, MER-7175, MER-7916 | 5 each |
| MER-6434, MER-8410 | 4 each |
| MER-5693, MER-8904 | 3 each |

No merchant dominates: the top five account for 25 of 67.

### By category

| category | rows | statistical | rate | rule violations | rule rate |
|---|---:|---:|---:|---:|---:|
| Retail & Apparel | 140 | 16 | 11.4% | 64 | 45.7% |
| Digital Services & Telecom | 80 | 9 | 11.3% | 42 | 52.5% |
| Food & Dining | 160 | 18 | 11.3% | 71 | 44.4% |
| Travel & Hospitality | 40 | 4 | 10.0% | 27 | 67.5% |
| Electronics & Tech | 120 | 10 | 8.3% | 73 | 60.8% |
| Groceries & Supermarkets | 100 | 8 | 8.0% | 58 | 58.0% |
| Healthcare & Pharmacy | 71 | 2 | **2.8%** | 36 | 50.7% |

Statistical rates sit in a narrow 8–11% band for six of seven categories.
Healthcare & Pharmacy at 2.8% is the outlier; with 71 rows and 2 alerts that
could easily be chance.

### By merchant history

| history | rows | statistical | rate |
|---|---:|---:|---:|
| 0–6 days | 7 | **0** | 0.0% |
| 7–13 days | 4 | **0** | 0.0% |
| 28+ days | 700 | 67 | 9.6% |

**No merchant with under two weeks of history raised a statistical alert.** The
insufficient-history safeguard held on this data.

---

## 6. Distribution over transaction volume — the U-shape, explained honestly

| daily volume | rows | statistical alerts | rate |
|---|---:|---:|---:|
| 0 | 11 | 11 | **100%** |
| 1–4 | 35 | 15 | **42.9%** |
| 5–11 | 297 | 16 | 5.4% |
| 12–24 | 355 | 18 | 5.1% |
| 25+ | 13 | 7 | **53.8%** |

This looks alarming and is mostly **tautological**, which is the honest reading:
a volume drop *is* a low-count day, and a surge *is* a high-count day, so the
extreme buckets are partly defined by the anomalies themselves. The detector
composition confirms it:

| volume | SURGE | DROP | INTERRUPTION | SPIKE_AMOUNT | SPIKE_DECLINED |
|---|---:|---:|---:|---:|---:|
| 0 | 0 | 0 | 11 | 0 | 0 |
| 1–4 | 0 | 12 | 0 | 3 | 0 |
| 5–11 | 0 | 0 | 0 | 3 | 13 |
| 12–24 | 1 | 3 | 0 | 3 | 11 |
| 25+ | 6 | 0 | 0 | 1 | 0 |

The 1–4 band is 12 drops against references of 9.5–17, several of them severe
(count 1 against a reference of 10). The 25+ band is 6 surges, including 49, 51
and 54 transactions against a reference of 14.

**But two real concerns survive that explanation:**

1. **7 of the 15 low-volume alerts fall on 2026-11-01**, the holiday — so this
   band is substantially the holiday cluster, not a volume phenomenon.
2. **3 SPIKE_AMOUNT alerts rest on 2, 3 and 4 transactions.** MER-1247 on
   2026-10-26 is flagged on a daily median amount computed from **two
   transactions**. A median of two heavy-tailed values is not a stable
   statistic, and this is a genuine fragility, not a tautology.

---

## 7. Episode structure

| | |
|---|---:|
| Raw statistical alerts | 67 |
| Merchant episodes (consecutive-day runs) | **42** |
| Merchants involved | 28 |
| Longest episode | 5 days |

Episode lengths: 32 single days, 3 of 2 days, 1 of 3, 4 of 4, 2 of 5.

Episodes of 3+ days:

| merchant | span | days | types |
|---|---|---:|---|
| MER-2729 | 11-02 … 11-06 | 5 | DROP_VOLUME / INTERRUPTION / SPIKE_DECLINED |
| MER-7175 | 10-25 … 10-29 | 5 | INTERRUPTION |
| MER-1247 | 10-25 … 10-28 | 4 | DROP_VOLUME / SPIKE_AMOUNT |
| MER-3470 | 10-25 … 10-28 | 4 | SPIKE_DECLINED |
| MER-7916 | 10-26 … 10-29 | 4 | ATYPICAL_SURGE |
| MER-8410 | 10-26 … 10-29 | 4 | DROP_VOLUME |
| MER-6434 | 11-11 … 11-13 | 3 | DROP_VOLUME / INTERRUPTION |

So **67 alerts correspond to at most 42 distinct merchant events**, and with the
two network clusters collapsed the operational picture is closer to ~21
incidents. The model publishes merchant-days, not incidents; grouping is E4's
responsibility.

---

## 8. The business rule, reported separately

| | train | test |
|---|---:|---:|
| Merchant-days | 1,890 | 711 |
| With contactless activity | 1,126 | 406 |
| **Violations** | **1,031 (54.6%)** | **371 (52.2%)** |
| Unverifiable (amount unknown) | 2 | 0 |
| Merchants affected | 35/35 | 35/36 |

Verified independently: recounting straight from
`clean_test_transactions.csv` gives 753 contactless transactions above 2,500
across **371 merchant-days** — an exact key-for-key match with the model's
output, 0 missed and 0 extra.

**The rule disagrees with the official labels.** On the labelled training split,
**1,018 of the 1,031 flagged merchant-days carry `is_anomaly = 0`**:

| rule flag | label 0 | label 1 |
|---|---:|---:|
| violation | **1,018** | 13 |
| no violation | 93 | 2 |

The cause is structural: 80% of individual contactless transactions already
exceed 2,500 and the median contactless amount is 5,407 — more than twice the
limit. Either this dataset was not generated to respect the rule, or the limit
differs from 2,500 for this data. This is reported, not resolved. It is
**evidence about the limit's fit to this dataset, not evidence about the
detector.**

---

## 9. Development-period metrics — labelled, but NOT validation

2026-10-17 … 10-24. 280 rows, 31 positive days in **7 episodes**.

| metric | value | 95% CI |
|---|---:|---|
| True positives | 29 | |
| False positives | 5 | |
| False negatives | 2 | |
| Precision | 0.853 | [0.699, 0.936] |
| Recall | 0.935 | [0.793, 0.982] |
| F1 | 0.892 | |
| Average precision | 0.955 | |

Per-type recall: ATYPICAL_SURGE 4/4, SPIKE_AMOUNT 4/4, SPIKE_DECLINED 6/6,
INTERRUPTION 6/6, **DROP_VOLUME 9/11**.

**Why these are not validation.** This window was used to select the alert
budget, to diagnose the original detector's failures, and to inspect individual
episodes during development. Its metrics are development evidence by
construction. The confidence intervals are wide — precision could plausibly be
0.70 — and 7 episodes is a very small number of independent events. The brief's
own rule applies: these must not be presented as unbiased evidence of future
performance.

### Calibration region (2026-09-01 … 10-16, label-free)

| | |
|---|---:|
| Rows | 1,610 |
| Positive labels | 0 |
| Statistical alert rate | **1.74%** |
| Alerts per merchant-week | 0.122 |

Because this region contains no positives, its alert rate is an **upper bound
on the false-alert rate**, not a measurement of one.

### Thresholds in force

| detector | threshold | source |
|---|---:|---|
| S1_drop | 2.386 | calibration quantile 0.9950 |
| S2_surge | 2.186 | calibration quantile 0.9950 |
| S2_amount | 3.864 | calibration quantile 0.9950 |
| S3_declined | 1.804 | calibration quantile 0.9950 |
| S4_interruption | 3.000 | **declared — could not be calibrated** |

Dispersion φ = 1.167905.

---

## 10. Robustness

Perturbing every test row by ±1 transaction:

| perturbation | flag changes |
|---|---:|
| −1 transaction | **22 of 711** |
| +1 transaction | 6 of 711 |

22 changes against 67 alerts means roughly **a third of statistical alerts sit
within one transaction of their decision boundary**. That is a meaningful
instability and is not visible from the headline alert count. The asymmetry
(22 vs 6) is expected: removing a transaction deepens drops, and drops are the
most threshold-sensitive family here.

---

## 11. Comparison with the original detector

| | flagged | rate |
|---|---:|---:|
| Original detector | 39 | 5.49% |
| Rebuild, statistical only | 67 | 9.42% |
| Rebuild, operational (incl. business rule) | 412 | 57.95% |

Agreement between the original and the rebuild's statistical decision:

| | rebuild 0 | rebuild 1 |
|---|---:|---:|
| original 0 | 635 | 37 |
| original 1 | **9** | 30 |

So the two agree on 665 of 711 rows. The rebuild adds 37 alerts the original
missed and drops 9 the original raised.

**Caveat that limits this comparison:** `outputs/anomalies.csv` was generated
before the negative-amount data refresh and is preserved unregenerated, per the
instruction not to overwrite the original outputs. The comparison is therefore
approximate.

Neither column is known to be right. Without labels, "the rebuild flags more"
is not the same as "the rebuild is better."

---

## 12. Strengths, with the evidence for each

1. **Output integrity is clean.** 711/711 rows, template order preserved, no
   nulls, no duplicates, scores in range, every flagged row carrying a
   non-empty signal, type and explanation. No card data and no use of the word
   "fraud" anywhere.
2. **Statistical and business-rule detection are genuinely separated.** All
   metrics read `is_anomaly_statistical`; the rule is reported separately. Before
   this separation, development precision read 0.162 instead of 0.853 — the
   contamination was real and is now removed and test-locked.
3. **Leakage is tested, not asserted.** T1–T6 are committed and runnable, and
   each was verified to fail against a deliberately injected leak.
4. **The insufficient-history safeguard held.** 0 statistical alerts across the
   11 merchant-days with under two weeks of history, and 0 for the new merchant
   MER-6060 — whose 6 flags are all factual limit breaches, not statistical
   judgements.
5. **Alert rates are consistent across categories**, 8–11% for six of seven.
6. **The business rule is exactly correct against an independent recount** —
   371 merchant-days, 0 missed, 0 extra.
7. **Every zero-activity day is detected** (11/11).

## 13. Weaknesses, with the evidence for each

1. **No holiday awareness.** 2026-11-01 runs at 0.61× median network volume and
   draws 9 statistical alerts, 7 of them in the low-volume band. The model
   cannot say "this was a public holiday."
2. **No network-level layer.** 2026-11-05 shows a ~14σ network decline rate and
   produces 14 separate merchant alerts for what is plausibly one event.
   Together with 11-01, **34% of all statistical alerts are concentrated on two
   probably-network dates.**
3. **S4 is uncalibrated.** The calibration region contains no zero-activity day,
   so its threshold is a declared p = 10⁻³ rather than a measured quantile — and
   it governs all 11 interruption alerts here. **No false-alert rate can be
   claimed for S4.**
4. **S2_amount has no low-volume guard.** 3 of 10 amount alerts rest on 2–4
   transactions; one is a median of two values.
5. **The alert budget does not compose.** α = 0.005 is applied **per detector**.
   Four active detectors each hit 0.513% on the calibration region, summing to
   **2.051% with zero overlap** — no normal row trips two detectors. So the
   system-level rate is ~4× the nominal budget, and the 0.5% figure describes no
   quantity the operator experiences.
6. **A third of alerts are within ±1 transaction of their boundary** (22 flag
   changes from a one-transaction perturbation).
7. **The 57.95% operational alert rate is not workable for review.** It is driven
   entirely by the contactless rule, which disagrees with the official labels on
   1,018 of 1,031 training days.
8. **A known internal inconsistency:** S1 and S2_surge now use the
   weekday-adjusted expectation; S4 deliberately does not. On a Friday the same
   merchant-day is assessed against two different expected volumes.
9. **The pooled weekday factor misfits 16 of 35 merchants** (outside ±0.10) and
   actively mis-corrects the 2 with no weekend lift.
10. **No episode or incident grouping in this output.** 67 alerts are 42
    merchant episodes and perhaps ~21 incidents; the model publishes the 67.
11. **Baseline contamination is unmeasured.** MER-7175's 5-day interruption and
    MER-8410's 4-day drop enter their own later 28-day references. The effect
    has not been quantified.

---

## 14. What cannot be measured, and why

| Quantity | Status |
|---|---|
| Test-period precision, recall, F1, AP, confusion matrix | **Impossible** — no labels exist for 2026-10-25 … 11-13 |
| Whether any of the 412 alerts is a true anomaly | **Unknown** — none has been operationally confirmed |
| Whether the 9 alerts on 2026-11-01 are false | **Unknown** — a holiday does not prove a merchant was open |
| Whether 2026-11-05 was one incident | **Unknown** — statistically ~14σ, but needs SATIM operational confirmation |
| S4's false-alert rate | **Unmeasurable** — no zero-activity day in the calibration region |
| Real-world generalization | **Unknown** — requires new chronological data with verified outcomes |
| New-merchant detection quality | **Unknown** — one merchant, no labels |
| Whether the 2,500 limit is correct for this data | **Unresolved** — contradicts the labels on 1,018 days |

---

## 15. Assessment

The run is **technically sound and operationally not yet ready**.

Technically: the contract holds exactly, the leakage protections are real and
tested, the separation between statistical and mandated detection is enforced,
the insufficient-history safeguard works, and the business rule is provably
correct against an independent recount.

Operationally: a 57.95% alert rate cannot be reviewed, 34% of statistical
alerts cluster on two dates the model cannot explain, a third of them sit within
one transaction of their boundary, and the one detector responsible for all 11
interruption alerts has never been calibrated.

**The honest summary is that this report measures what the model did, not how
well it did it.** The development figures (precision 0.853, recall 0.935) are
the only accuracy numbers available anywhere, they come from 7 episodes in a
window used during development, and their confidence intervals are wide enough
that precision could plausibly be 0.70. Nothing here establishes that the model
generalizes.

The next useful step is not a code change. It is **operator review of a sample
of these 412 alerts** — the cheapest ground truth available, and the only thing
that would convert any of this into evidence.
