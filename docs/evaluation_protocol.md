# Evaluation and development protocol

Binding rules for the rebuilt detector (`backend/detection/v2/`). Written in
Phase 2, before the detector was implemented, so that the rules constrain the
design rather than describe it after the fact.

The purpose of this document is to make it impossible to report a number from
this repository as a generalization estimate, because **no such number can be
produced from the data available here**.

---

## 1. The three data regions

| Region | Dates | Rows | Labels | What it may be used for |
|---|---|---|---|---|
| **A — fit / calibration** | 2026-09-01 … 2026-10-16 | 1,610 train merchant-days | present, **all 1,610 negative** | estimating references, dispersion, imputation values, and detector thresholds via a label-free alert-rate budget |
| **B — development / diagnostic** | 2026-10-17 … 2026-10-24 | 280 train merchant-days | present, **31 positive in 7 episodes** | measuring recall, inspecting failures, sensitivity analysis — **reporting only, never fitting** |
| **C — unlabelled test** | 2026-10-25 … 2026-11-13 | 711 test merchant-days | **none** | producing the submission; reporting alert *rates* and distributions only |

Region B is classified **development/diagnostic, not test**, because it has
already influenced model development — in the original implementation
(`evaluate.py` selects its threshold by maximising F1 on exactly these rows), in
the Configuration 6 work, and in Phase 1 of this rebuild, where the labelled
episodes were inspected in order to diagnose why S1 failed. **That influence
cannot be undone.** Any metric computed on region B is reported as a
*development* metric throughout.

### Consequence, stated plainly

> **There is no independent labelled evaluation period in this repository.
> Final generalization performance of the rebuilt detector cannot yet be
> established.** Every precision, recall, F1 and AP figure in
> `docs/rebuild_evaluation_report.md` is a development figure measured on data
> that influenced the design. The only honest estimate of future performance is
> that it will be **worse** than these figures, by an amount this data cannot
> quantify.

What would be needed to lift this limitation: labels for any period outside
2026-10-17 … 2026-10-24 — ideally the test period — containing anomaly
episodes that no one involved in building the detector has seen. Until then the
detector should be treated as a candidate, monitored in production against
operator feedback, not as a validated system.

---

## 2. Rules

### R1 — Test labels are never used for anything

The test period (region C) has no labels at all, so this is automatic for the
test split. The rule is stated anyway because it also forbids the weaker forms:
no fitting, feature selection, calibration, threshold selection or model
comparison may read region C's *features* in aggregate either, since doing so
would let the test distribution shape the model. Region C is read exactly once,
at prediction time, row by row.

Permitted exception, and the one place region C data enters a reference: a
**test-period day's own merchant history** may include earlier test-period days
(e.g. 2026-11-05 uses 2026-10-25 … 2026-11-04). This is past information from
the perspective of the day being scored and is required for the detector to work
at all in production. It is not test-label usage and not future leakage.

### R2 — No future information in any historical feature

Every rolling or expanding statistic is computed as `shift(1)` **before** the
window, per merchant, on a date-sorted frame. For a day *d*, the reference may
read merchant-days with date < *d* and nothing else.

The sustained (multi-day) detector components are the one place where the
*current* day enters a window — deliberately: the 3-day sum covers
*d−2, d−1, d*. That is backward-looking and contains no future information.

### R3 — Cross-merchant references must also be past-only

The category fallback for a merchant with no history of its own is computed as a
**per-date expanding statistic**: for day *d*, over all merchant-days of the
same category with date < *d*. It is never computed over a whole split, because
a statistic built from an entire period lets later days of that period influence
earlier days — the leak the original found and recorded as D-016.

The network-level fallback follows the same rule.

### R4 — Three distinct activities, never conflated

| Activity | Data | Labels read |
|---|---|---|
| **Model fitting / calibration** | region A only | none (see R5) |
| **Development evaluation** | region B | yes — for reporting |
| **Final independent evaluation** | *does not exist* | — |

The detector shipped in `predict.py` is calibrated on **region A only** and is
**not refitted** after the development evaluation. The model that is measured is
the model that ships. (The original refitted its Isolation Forest on
regions A+B after validating on A-only; that is not repeated.)

### R5 — Thresholds come from a label-free alert budget, not from labels

Each detector's alert threshold is the `1 − α` quantile of that detector's own
statistic **over region A**, where α is a single shared false-alert budget.
Region A's labels are all negative, so this calibration would be identical if
the labels were deleted; it reads the *distribution* of the statistic, not the
labels.

Two consequences that are deliberately accepted:

- **One tuning parameter.** α is the only free knob in the whole detector. It is
  fixed from an operational statement (§3), not from region B's metrics.
- **Region A probably contains unlabelled real events.** MER-7422 2026-09-09
  shows 6 transactions against a reference of 19.5 (p ≈ 3.6 × 10⁻⁴) and is
  labelled NORMAL. The region-A alert rate is therefore an **upper bound** on
  the false-alert rate, and is reported as "alert rate", not "false-alert rate".

Where a detector's statistic is identically zero across region A, no empirical
quantile exists and the threshold falls back to a **declared significance
level** of p = 10⁻³. This applies to S4: there is no zero-activity day anywhere
in region A, so its false-alert rate cannot be estimated from this data at all.
That is disclosed rather than hidden behind a quantile of zero.

### R6 — A development window is never described as an independent test

Region B results are labelled "development" in every table, figure and summary
sentence. The phrase "test set performance" is not used for region B anywhere.

### R7 — No iterated tuning against region B

The design decisions were made as follows, and the record of what was tried is
in `docs/rebuild_analysis.md` §5 and the report's sensitivity section:

- Distributional choices (Poisson/negative-binomial for counts, beta-binomial
  for declines, robust log-median for amounts) follow from measured properties
  of the data — dispersion ratios, skew and kurtosis — **not** from region B
  recall.
- The window length and the dispersion factor were chosen from **stability**
  (a flat plateau across a range of values), not from the peak of a curve.
- α is set from the operational budget in §3.
- Where region B *was* consulted — identifying which quantity SPIKE_AMOUNT
  lives on (§3.6 of the analysis) — this is stated explicitly and the resulting
  recall is flagged as a development number that may not hold.

Specifically forbidden, and not done: re-running the detector with adjusted
parameters to raise the 2026-10-17 … 2026-10-24 TP count, or to remove a
specific false positive in that window.

### R8 — No merchant-specific rules

No parameter, threshold, gate or exclusion anywhere in the detector refers to a
merchant id, a category, or a date. The detector has no knowledge of the 7 known
episodes. This is checked by a test that greps the implementation for merchant
ids and literal dates.

### R9 — Synthetic and normal-only evidence are not generalization evidence

Unit tests may construct synthetic merchant-days to check that a score moves in
the expected direction. Passing them demonstrates that the code implements the
intended statistics — **nothing about predictive performance**. Likewise,
fitting on normal-only data and observing few alerts demonstrates a calibrated
alert rate, not an ability to detect unseen anomaly types.

### R10 — Nothing is overwritten

The original implementation and its outputs are left byte-for-byte unchanged.
The rebuild lives in `backend/detection/v2/` and writes to `outputs/v2/`. A
test asserts that `outputs/anomalies.csv` and `outputs/y_pred_anomalies.csv`
still match their committed blobs, and that no file under `data/processed/` has
been modified.

---

## 3. How α is fixed, without using region B's labels

Stated as an operational requirement **before** measuring its effect on
region B:

> An operator reviewing a merchant should not face a spurious alert more often
> than roughly once every seven weeks. With 35 merchants that is about five
> network-wide alerts per week — a volume a small team can triage.

That target is **≤ 0.15 alerts per merchant-week**, i.e. ≤ 0.15 / 7 ≈ 2.1% of
merchant-days. The measured region-A alert rate as a function of α (final
configuration; `low_confidence` rows cannot alert, which is why these are a
little lower than a per-detector budget alone would predict):

| α | region-A alert rate | alerts per merchant-week |
|---|---|---|
| 0.020 | 6.58 % | 0.46 |
| 0.010 | 3.35 % | 0.23 |
| 0.0075 | 2.67 % | 0.19 |
| **0.005** | **1.74 %** | **0.12** |
| 0.003 | 1.24 % | 0.09 |
| 0.002 | 0.75 % | 0.05 |

**α = 0.005** is the largest budget meeting the stated target, and is adopted
(α = 0.0075 misses it at 0.19). Choosing the largest budget that meets the
target is deliberate: a tighter budget would raise precision on region B, and
picking it on that basis would be exactly the tuning this protocol forbids.
α = 0.003 also meets the target and detects the same anomalies; α = 0.002 does
not (see below).

Why this is not threshold-tuning on region B: from α = 0.02 down to α = 0.003 —
a factor of almost seven — the per-type recall measured on region B is
**identical** (DROP_VOLUME 8/11, SPIKE_AMOUNT 4/4, SPIKE_DECLINED 6/6,
INTERRUPTION 6/6, ATYPICAL_SURGE 4/4, recall 0.903 throughout), and so is the
identity of the true positives. α moves precision only, from 0.667 to 0.933. No
value of α in that range finds a different set of anomalies, so the operating
point cannot have been reverse-engineered from region B's positives.

One cliff is disclosed rather than cropped out: the 8th DROP_VOLUME day sits at
a statistic of 2.98 against the α = 0.005 threshold of 2.46. At α = 0.002 the
threshold rises past 2.98 and DROP_VOLUME recall falls from 8/11 to 5/11, with
overall recall dropping to 0.806. The chosen operating point has margin, but
that margin is a property of one 8-day episode at one merchant and must not be
read as a safety guarantee.

---

## 4. Metrics to report, and which are meaningless here

Reported on region B, labelled development:
confusion matrix, precision, recall, F1, average precision (PR-AUC), per-type
recall, episode-level recall, detection delay, alerts per merchant-week,
breakdown by merchant category, known vs unseen merchant, monitoring-state
distribution.

Reported on region C: alert counts and rates, type and monitoring-state
distributions, by-category and known-vs-unseen breakdowns. **No precision,
recall, F1 or AP** — there are no labels.

**Accuracy is not reported as a primary metric.** With 31 positives in 2,601
merchant-days, predicting "never anomalous" scores 98.8% accuracy. Where
accuracy appears at all it is alongside that observation.

Uncertainty: every proportion is reported with a Wilson 95% interval, and every
episode-level figure with its exact binomial interval. These intervals describe
**sampling variability only**. With 7 episodes, an interval on episode recall
spans most of the unit interval, and no interval accounts for the facts that the
episodes come from one 8-day window, that the same window informed the design,
or that the test period may contain anomaly types absent from region B. The
intervals are a floor on the true uncertainty, not a measure of it.

---

## 5. Monitoring states

Every scored merchant-day carries exactly one state, reported in
`outputs/v2/anomalies.csv`:

| State | Condition | Behaviour |
|---|---|---|
| `monitored` | own reference from ≥ 7 prior days of the merchant's own history | full detector suite; may alert |
| `low_confidence` | no own reference, but a leak-free per-date category reference resting on ≥ 7 prior same-category merchant-days exists | count-based detectors only (drop, surge, interruption), against a category reference. **Scored for context, but never alerts** — see below |
| `not_monitored` | no own reference, and no usable category reference either | **not assessed.** `anomaly_score = 0.0`, `is_anomaly = 0`, and the state records that this is an absence of evaluation, not a finding of normality |

A merchant is **never** flagged for being new: newness moves it to
`low_confidence` or `not_monitored`, neither of which can alert.

**Why `low_confidence` cannot alert — a correction made in Phase 7.** The first
implementation did let these rows alert against the category reference, on the
reasoning that cross-merchant dispersion would make the test conservative. An
integrity test showed the opposite: 7 of 210 such rows alerted, including a
merchant recording 24 transactions against a category median of 12 on its
second day. A cross-merchant reference describes the *category*, not the
merchant, so with under a week of its own history the test cannot separate
"unusual for this merchant" from "this merchant is larger or smaller than its
peers" — and the sample dispersion, estimated from only 4–5 prior rows,
understated the real spread between merchants, making the test
*anti*-conservative precisely where caution was required. Two changes followed:
a category reference now needs ≥ 7 prior same-category merchant-days before it
counts as usable at all, and `low_confidence` rows are excluded from alerting.
They still carry a score, so an operator can see roughly where the day sits.

Known and unseen merchants are reported separately. In this dataset the only
unseen merchant is MER-6060 (first seen 2026-11-03, 11 test rows, no labels),
so unseen-merchant performance **cannot be measured** — only its behaviour
described.

---

## 6. Integrity checks (Phase 7)

1. Tampering with a future day's raw values does not change any earlier day's
   features or score (extends the original's leakage test to the new features
   and to the end-to-end score).
2. No module under `backend/detection/v2/` reads `is_anomaly` or `anomaly_type`
   outside the evaluation script.
3. No merchant id or literal date appears in the detector implementation.
4. Two consecutive runs produce byte-identical outputs.
5. `outputs/v2/y_pred_anomalies.csv` has exactly the template's 711 rows, in the
   template's original order, with no nulls, `is_anomaly ∈ {0,1}` and numeric
   scores.
6. `data/processed/` and the original `outputs/*.csv` are unchanged.
7. Merchants with no history and merchants with partial history are scored
   according to §5 and never silently scored 0 while being reported as normal.
