# Rebuild analysis — Phase 1 (inspection before any change)

Produced before any file in `backend/detection/` was modified. Every statement
about the previous code refers to commit `4067e6b` as it exists in Git; every
number was measured by read-only scripts against `data/processed/`.

---

## 1. Which versions actually exist

The task brief asks for a comparison of three implementations: the *original*,
*improved Configuration 6* (said to be "currently associated with commit
4067e6b"), and the new rebuild. Inspection of Git shows this is **not** the
state of the repository:

| Version | Expected location | Actually found |
|---|---|---|
| Original implementation | — | **`4067e6b`** (`origin/feature/model`), message *"first version before testing data"* |
| Improved Configuration 6 | `4067e6b` | **Not present anywhere in this repository** |
| New rebuild | — | to be built (Phases 3–7) |

Evidence that `4067e6b` is the *original*, not Configuration 6:

- `git log --all --graph` contains exactly one commit touching
  `backend/detection/`: `4067e6b`. Its parent is `1ca2c70`
  (`chore: organize project structure`), which has no detector at all.
- `4067e6b:backend/detection/baseline.py` contains the **symmetric z-score with
  the `Z_SCALE = 6.0` linear map** that is listed as original problem #1, and
  `4067e6b:backend/detection/isolation_forest.py` contains the **percentile
  normalization** that is listed as original problem #3. A Configuration 6 that
  had fixed those problems could not contain them.
- `4067e6b:docs/model_evaluation.md` reports hybrid precision 0.857 / recall
  0.581 / AP 0.699 at threshold 95. Configuration 6 is described as precision
  1.000 / recall 0.839 / AP 0.939. The committed report is the original's.
- There is **no** `docs/model_evaluation_improved.md` and no
  `backend/detection/evaluate_improved.py` in any commit, on any branch.

Why it is unrecoverable in this working copy:

```
$ git reflog --date=iso
6bd5082 HEAD@{2026-11-27 04:07:51 +0100}: clone: from https://github.com/...
$ git stash list              # (empty)
$ git fsck --no-reflogs --unreachable   # (no dangling blobs or commits)
```

This checkout is a **fresh clone made after** the Configuration 6 work was
discarded. The improvement work existed only as uncommitted working-tree edits
in a different directory; it was never committed, never stashed, and is not
reachable here. Git cannot restore it.

**Consequence for this rebuild.** Configuration 6's code cannot be inspected,
re-run, or re-measured. Its reported metrics (TP=26, FP=0, FN=5, TN=249,
P=1.000, R=0.839, F1=0.912, AP=0.939) are therefore treated throughout as
**third-party reported numbers that this work could not reproduce**, and they
are labelled as such in every comparison table. They are not used to judge the
rebuild, and no attempt was made to match them.

---

## 2. What the original implementation does

`4067e6b` scores every merchant-day with
`anomaly_score = max(baseline_rule_score, if_score_normalized)` and alerts at
`FINAL_THRESHOLD = 95`.

| Module | Role |
|---|---|
| `features.py` | adds `det_*` features; builds the reference count/std and a merchant → category → network fallback chain |
| `baseline.py` | S1–S4 as z-scores linearly mapped by `score = 100·|z|/6`, clipped to 100 |
| `isolation_forest.py` | fits on non-anomalous training rows; converts the raw score to a **percentile rank against the fitting rows** |
| `predict.py` | combines with `max()`, bands criticality, writes both output files |
| `evaluate.py` | one chronological split: fit `< 2026-10-17`, validate `2026-10-17 … 2026-10-24`; sweeps thresholds 10…95 in steps of 5 |
| `supervised.py` | Random Forest, tried and correctly rejected (the fit window has zero positives) |

Things the original got **right**, which this rebuild keeps:

- Every history feature uses `shift(1)` before `rolling`/`expanding`, so no
  future information enters a day's reference.
- A leakage regression test (`test_no_leakage_in_detection_features`) that
  tampers with the last training day and asserts earlier rows do not move.
- Train-only imputation medians, passed explicitly into the transform step.
- `verify_submission()` checks row count, key set, duplicates, nulls and types
  before writing, and raises rather than writing an invalid file.
- The cross-merchant fallback is deliberately restricted to rows after the
  training period, because a fallback built from the whole training set would
  let later training days influence an earlier day (recorded as D-016).
- Honest reporting that the Random Forest's AP of 1.000 is in-sample memorisation.

---

## 3. Root causes of the seven stated weaknesses

### 3.1 S1 could not reach the alert threshold — a scale ceiling, not a floor

The brief attributes this to "a standard-deviation floor". Measurement shows the
floor is **not** the binding constraint; the **symmetric linear z-map is**.

`baseline.py` scores every signal as `100·|z|/6`, so a score of 95 requires
`|z| ≥ 5.7`. For a drop, the most extreme possible observation is
`transaction_count = 0`, which gives

```
|z|_max = (reference − 0) / reference_std = reference / reference_std
```

Counts are bounded below by zero, so a drop's z-score is bounded by the
reference-to-spread ratio. That ratio is small for every merchant here, so the
top of the scale is unreachable from below. Measured by running the original
`baseline.py` over all 1,890 training rows:

- **maximum `s1_drop_score` anywhere in the training period: 56.7**
- maximum on the 11 labelled DROP_VOLUME days: **45.4**
- number of training rows with `s1_drop_score ≥ 95`: **0**

So S1 cannot produce an alert at threshold 95 for *any* merchant on *any* day
in this dataset, regardless of how severe the drop is.

The std floor `sqrt(max(reference, 1))` is a contributing but secondary factor.
It binds only where the empirical std falls below `sqrt(mean)`, which differs
between the two labelled drop merchants: for MER-9151 the empirical std
(3.51–4.69) exceeds the floor (2.94–3.25), so the floor is **inactive**; for
MER-8410 the floor (3.29–3.34) exceeds the empirical std (2.75–3.13), so the
floor **is** active and reduces those scores by roughly 7%. Removing the floor
entirely would still leave S1 far below 95.

The real defect is that **a quantity bounded below at zero was scored on a
linear scale calibrated for unbounded upside deviations.** Drops and surges are
not symmetric and cannot share a linear z-map.

Measured consequence — the original baseline at threshold 95 on the development
window scores TP=16, FP=0, FN=15, decomposing as:

| Type | Detected / total | Which signal did it |
|---|---|---|
| DROP_VOLUME | **1 / 11** | S4, not S1 (see §3.2) |
| SPIKE_AMOUNT | 2 / 4 | S2 amount z |
| SPIKE_DECLINED | 6 / 6 | S3 |
| INTERRUPTION | 6 / 6 | S4 |
| ATYPICAL_SURGE | **1 / 4** | S2 count z |

### 3.2 DROP_VOLUME recall of 1/11 — and S1 itself contributed 0

No separate cause. Once S1's observed maximum is 56.7, no drop day can be
flagged by S1 at threshold 95. The brief states "S1 detected only 1/11"; the
measurement is stricter than that — **S1 detected 0/11**. The single
DROP_VOLUME day the original baseline flagged is MER-9151 2026-10-19, which had
*zero* transactions and so was picked up by **S4** (interruption, score 100).
Its S1 score on that day was 43.8. Every other drop day scored between 10.7
and 45.4 and was missed.

This also means the original's DROP_VOLUME detection was an accident of that
one episode containing a fully silent day, not a working drop detector.

### 3.3 Percentile normalization manufactures alerts by construction

`normalize_scores()` maps a raw Isolation Forest score to its percentile rank
within the rows the forest was fitted on. A percentile transform is uniform on
[0, 100] **by definition**, so ~5% of fitting-distribution rows score ≥ 95 and
~1% score ≥ 99 whatever the data looks like — even if every merchant-day were
perfectly ordinary. The threshold therefore stops meaning "unusual" and starts
meaning "in the top 5% of this particular sample". The committed report shows
the symptom: the Isolation Forest alone has AP 0.349 yet still produces 3
in-window false positives at threshold 95, and 38 at threshold 80.

### 3.4 Rows with no reference were silently scored 0

In `baseline.py`, `reference_ok = det_reference_count >= 3` and
`np.where(..., score, 0.0)`. When a merchant has no reference,
`det_reference_count` is `NaN`, the comparison is `False`, and the row receives
**0.0 — the same value as a perfectly normal day**. `det_reference_source`
records `insufficient_history_no_fallback`, but nothing downstream reads it, so
`outputs/anomalies.csv` reports those rows as `is_anomaly = 0` with no
indication that they were never actually assessed.

Measured scope, by running the original `features.py`:

- **70 training rows** (35 merchants × their first 2 days, `history_days` 0–1)
  have `det_reference_count = NaN` and every one of them receives
  `baseline_rule_score = 0.0`. All 70 are labelled NORMAL, so the flaw costs
  nothing measurable on the labels — which is precisely why it survived.
- A further **175 training rows** (`history_days` 2–6) are *not* unscored but
  are scored against `det_own_expanding_mean_count`, an expanding mean built
  from **as few as 2 days**. These rows are assessed against a reference that is
  barely estimated — the problem D-016 tried to contain with the std floor
  rather than by declining to assess.
- In the test period, **7 rows** (MER-6060, 2026-11-03 … 2026-11-09) have no own
  28-day reference; they fall back to the category/network reference because
  they are after the training period.

Counting rows with no *own 28-day* reference of their own at all: 245 training
and 7 test rows, 252 in total.

### 3.5 The new-merchant fallback is correct but needlessly narrow

The category/network fallback is gated on `is_after_training`, which makes it
leak-free but also unavailable to the 245 early-history training rows. A
*per-date expanding* cross-merchant reference — for day *d*, the category's
statistics over all merchant-days strictly before *d* — is equally leak-free and
available from day 2 onward. D-016 records this as consciously skipped.
Measured effect: of the 252 rows with no own 28-day reference, **217 have at
least one prior same-category merchant-day** and could therefore be given a
leak-free cross-merchant reference. Only **35** cannot — exactly the 35
merchants' rows on 2026-09-01, the dataset's first day, where nothing precedes
them.

### 3.6 SPIKE_AMOUNT: the wrong quantity, measured non-robustly

S2 uses `det_amount_zscore_28d` on **`total_amount`**, standardised by a rolling
standard deviation. Two problems:

- `total_amount = transaction_count × average_amount`, so it mixes the volume
  signal (already covered by S1/S2-count) with the amount signal. The labelled
  SPIKE_AMOUNT episode (MER-1741, 2026-10-19…22) has **near-normal counts**
  (19, 14, 16, 25 against a reference of 17.8) and a 2.4×–5.1× rise in
  `total_amount` driven purely by per-transaction size.
- Individual transaction amounts are strongly heavy-tailed (measured skew 4.84,
  excess kurtosis 52.2, median 5,926 against a maximum of 600,000). A mean and a
  standard deviation are poor summaries of such a distribution.

Measured behaviour of the original on the four labelled days: amount z-scores
8.08, 2.85, 3.55, 6.75, giving S2 scores of 100.0, 47.5, 59.2, 100.0 — so
**2 of the 4 days fire at threshold 95 and 2 do not**. Note that Configuration 6
is also reported at 2/4, so on the available evidence it did not change this
signal at all. The two missed days are the two where the amount rise was
smallest relative to a rolling standard deviation that the episode's own earlier
days had already inflated (`det_hist_std_amount_28d` climbs 37,880 → 92,990
across the four days — the contamination effect of §4.2).

Measured separability on the development window, using a robust past-only
median/MAD z-score of the log of each candidate quantity:

| Quantity | The 4 SPIKE_AMOUNT days | Max over 1,614 NORMAL days | Days above that max |
|---|---|---|---|
| `log total_amount` | 3.81, 2.81, 3.62, 5.15 | 3.40 | 3 / 4 |
| `log average_amount` | 6.89, 6.14, 6.13, 6.88 | 7.07 | 0 / 4 |
| `log median_amount` | 7.49, 6.44, 7.08, 7.10 | 5.42 | **4 / 4** |

`median_amount` is the robust location estimate of the day's amount
distribution and is unaffected by the day's transaction count — so it isolates
exactly the quantity the signal is named after. It also separates SPIKE_AMOUNT
from ATYPICAL_SURGE cleanly (the surge episode scores −0.86…−0.09 on
`median_amount`, i.e. its per-transaction sizes were normal and only its volume
rose). This is derived from the definition of the signal and the measured tail
weight, not from the labels; the label check above is reported as confirmation
and, because it was performed, the 4/4 figure is a **development** number.

### 3.7 Threshold selection had no protection against validation overfitting

`evaluate.py` sweeps thresholds 10…95 and `best_row()` returns the highest-F1
threshold subject to precision ≥ 0.40 — i.e. **the threshold is chosen to
maximise F1 on the same 280 merchant-days, containing the same 31 positives,
that every other design decision was also judged on.** With 7 episodes there is
no held-out data left to check that choice against, and the original report
says so, but the mechanism is still a direct selection-on-the-evaluation-set.

A second, subtler issue: `predict.py` refits the Isolation Forest on the **full**
training period including the validation window (still excluding labelled
anomalies), so the shipped model is not the model that was evaluated. The
report discloses this; it is nonetheless a difference between the measured and
the deployed configuration.

---

## 4. Additional defects found during inspection (not in the brief)

### 4.1 S3's historical rate can be exactly zero, producing absurd tails

`det_rejection_prop_z` uses the plug-in proportion z-test against
`hist_rejection_rate_28d`. `PROPORTION_VARIANCE_FLOOR = 0.01` prevents division
by zero but does not fix the underlying problem: a merchant with **no** declines
in 28 days has an estimated rate of exactly 0, and any decline at all then looks
infinitely surprising. Measured: a plug-in binomial tail ranks
MER-9398 2026-09-11 (2 declines out of 11, after 0 out of 114) as the **most
extreme decline day in the entire training period** — above all six labelled
SPIKE_DECLINED days. The historical rate is an *estimate* with its own
uncertainty, and the plug-in test ignores it.

### 4.2 Sustained episodes contaminate their own reference

The 28-day reference includes the episode's own earlier days. Over MER-3964's
6-day interruption the reference falls 15.32 → 12.71 and its std rises
4.51 → 7.38; over MER-5940's 5-day decline episode the historical rejection rate
climbs 0.034 → 0.109. Each additional anomalous day therefore makes the next one
look less anomalous. (Tested in Phase 3: a lagged reference that skips the most
recent days does **not** help here — see §5.)

### 4.3 A recovery day scores as a sustained drop

Any statistic over a trailing multi-day window fires on the day activity
*returns*. MER-3964 2026-10-24 (18 transactions after six zero days) is labelled
NORMAL but its 3-day sum is 18 against an expected 39 — the third-highest
sustained-drop statistic in the whole training period. Any sustained component
needs a gate requiring the current day itself to still be depressed.

### 4.4 Zero-activity days are type-ambiguous

MER-9151 2026-10-19 has zero transactions and is labelled **DROP_VOLUME**, while
MER-3964's zero days are labelled **INTERRUPTION**. The same observation maps to
two types depending on surrounding context, so S1 and S4 will tie on zero-activity
days and the reported `anomaly_type` depends on the tie-break order.

### 4.5 `ANOMALY_TYPE_BY_SIGNAL` has no `S2` entry

`predict.py` handles S2 in a preceding branch, so the dictionary lookup never
runs with `"S2"`. Correct today, but a latent `KeyError` if the branch is edited.

---

## 5. What the data will and will not support

Measured before designing anything, so that Phase 3 does not promise more than
the data allows.

**Counts are close to Poisson.** Variance-to-mean ratio of `transaction_count`
over NORMAL training days, per merchant: minimum 0.56, median 1.02, maximum
1.43; **no merchant exceeds 1.5**. Pooled Pearson dispersion over the fit period
only (label-free) is **1.168**. Mild overdispersion is real but small, so a
count model is defensible and a fixed, measured dispersion inflation is enough —
a per-merchant dispersion estimated from a 28-day rolling variance is far too
noisy (it hits a cap of 3.0 on ordinary days) and **reduced** drop recall from
8/11 to 5/11 in testing.

**DROP_VOLUME is intrinsically hard day-by-day.** Single-day Poisson lower-tail
−log₁₀ p for the 11 labelled drop days: 1.10, 1.43, 2.92, 3.11, 1.40, 4.13,
1.26, 1.67, 1.67, 0.68, 2.03 — median 1.67. The same statistic over 1,614
NORMAL days reaches 3.44. **The distributions overlap heavily**: most individual
drop days (3–6 transactions against a reference of 9–11) are not statistically
remarkable in isolation. No day-level detector can recover 11/11 at any
acceptable alert rate. A sustained 3-day window separates better (drop days
reach 7.10, normal days 3.85) at the cost of detection delay.

**The 3-day window is justified but not uniquely so.** Recall across window
length, with the threshold set by a fit-period alert budget each time:

| Window | 1 | 2 | 3 | 4 | 5 | 7 |
|---|---|---|---|---|---|---|
| DROP days recovered | 3/11 | 7/11 | **8/11** | 8/11 | 8/11 | 7/11 |

Windows 3–5 form a flat plateau, so the choice is **stable** rather than a
knife-edge, and 3 is the shortest member of the plateau — i.e. the least
detection delay. That is the reason to choose it; it is not chosen because it
maximises the development metrics.

**SPIKE_AMOUNT cannot be driven to 4/4 on `total_amount` at any threshold**
without accepting false alerts: two of the four days (ratios 2.44 and 2.88 to
their own 28-day mean) sit *below* the maximum normal ratio of 3.30. Only the
change of quantity in §3.6 separates them.

**There is no independent labelled period.** All 31 positives lie in
2026-10-17 … 2026-10-24, in 7 episodes over 7 merchants; the 1,610 merchant-days
before that contain zero positives; the 711 test rows have no labels at all.
Therefore **no generalization estimate can be produced from this repository**,
and Phase 2 defines the protocol that keeps that limitation visible.

**Unlabelled true events probably exist in the fit period.** MER-7422
2026-09-09 records 6 transactions against a reference of 19.5
(Poisson lower tail p ≈ 3.6 × 10⁻⁴) and is labelled NORMAL. Any alert rate
measured on the fit period is therefore an **upper bound** on the false-alert
rate, not the false-alert rate itself.

---

## 6. Original vs. Configuration 6 — comparison on the available evidence

| | Original (`4067e6b`, re-measured) | Configuration 6 (reported; **not reproducible here**) |
|---|---|---|
| Code available | yes | **no — absent from all commits, reflog and dangling objects** |
| S1 scoring | symmetric `|z|/6`; observed maximum 56.7, never reaches 95 | reported: Poisson tail + 3-day sustained term |
| Isolation Forest | percentile rank → ~5% of rows ≥ 95 by construction | reported: absolute calibration, corroboration-only |
| Rows with no reference at all | 70 train rows silently scored 0.0 | reported: explicit monitoring state |
| Threshold | 95, chosen as max-F1 on the development window | reported: 95, centre of a flat 94–99 optimum |
| TP / FP / FN (hybrid, threshold 95) | 18 / 3 / 13 | 26 / 0 / 5 |
| Precision / Recall / F1 | 0.857 / 0.581 / 0.692 | 1.000 / 0.839 / 0.912 |
| Average Precision | 0.699 | 0.939 |
| DROP_VOLUME recall (baseline alone) | 1/11, and that one via S4 — S1 contributed 0 | 8/11 |
| SPIKE_AMOUNT recall | 2/4 | 2/4 (unchanged) |
| ATYPICAL_SURGE recall (baseline alone) | 1/4 | not reported separately |
| SPIKE_DECLINED / INTERRUPTION | 6/6 and 6/6 | 6/6 and 6/6 |
| Evaluation window | 2026-10-17 … 2026-10-24 | same window |
| Independent test | none | none |

Both columns describe the **same 280 merchant-days and the same 31 positives**
that were used to make design decisions. Neither is a generalization estimate.
The Configuration 6 column is reported, uninspectable, and excluded from any
conclusion drawn in this rebuild.

---

## 7. Carried into the rebuild

Kept from the original: `shift(1)`-before-window discipline; the leakage
regression test; train-only imputation; the submission verifier; the
Random-Forest rejection and its reasoning; the refusal to invent a reference
where none exists.

Kept from Configuration 6's *reported findings*, as hypotheses to be
re-derived from first principles rather than copied: that S1 needs a
probability-based lower-tail scale, that a sustained component helps, that the
Isolation Forest must not be percentile-normalised, and that monitoring state
must be explicit. Each is re-tested in Phase 3 against this repository's data,
and §5 records where the result differed from the reported one (per-merchant
dispersion, and the lagged reference, both of which made things worse).

Rejected: adopting Configuration 6's thresholds or parameters directly, since
its code cannot be inspected and its numbers cannot be reproduced.
