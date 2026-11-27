# Implementation Report — Stages 1–2 and the Contactless Business Rule

**Branch:** `feature/model-improvements`
**Base:** `b411bc7` (`feature/model-rebuild`, identical in code to the audited `a8b95b3`)
**Status:** Stages 1–3 of the approved order complete, plus the contactless rule
and the statistical/business-rule separation. 1 data refresh verified. Stages
4–10 not started.
**Test suite:** 86 collected, 85 passed, 1 skipped.

This report covers only what has been implemented. Nothing in it is a performance
claim: no labelled data exists for the test period, and no independent evaluation
has been run. Statements about generalization remain unproven.

---

## 1. Where the changes are

Four commits. Every source change is confined to `backend/detection/v2/` and
`backend/tests/`. The original detector (`backend/detection/*.py`), the official
data files, and the original outputs are untouched.

| Commit | Subject | Files |
|---|---|---|
| `db780fb` | D1 rolling-window row-order dependency | `detectors.py`, `test_detection_v2.py` |
| `dce37a1` | Data refresh: negative amounts → absolute values | 6 × `data/processed/`, 2 × `outputs/v2/` |
| `2fb57f5` | Contactless limit rule | `business_rules.py` (new), `calibration.py`, `narrative.py`, `predict.py`, `test_business_rules.py` (new), `test_detection_v2.py` |
| `b644381` | D3 label-shaped columns | `predict.py`, `test_detection_v2.py` |
| `66f9b14` | This report | `docs/implementation_report.md` |
| `57b87d1` | Statistical vs business-rule separation | `calibration.py`, `evaluate.py`, `predict.py`, `test_business_rules.py` |
| `6d9e2c9` | Leakage tests T1–T6 | `test_leakage_v2.py` (new) |

### Exact locations

**New files**

| File | Lines | Purpose |
|---|---:|---|
| `backend/detection/v2/business_rules.py` | 181 | The contactless limit rule: constant, evaluation, merchant-day attachment, violation reporting |
| `backend/tests/test_business_rules.py` | 417 | 34 tests for the rule and the separation |
| `backend/tests/test_leakage_v2.py` | 289 | 7 leakage perturbation tests, T1–T6 plus a harness self-check |

**Modified source**

| File | Location | Change |
|---|---|---|
| `detectors.py` | 178–200, in `compute_detector_statistics` | Sustained-window rolling sum made row-order independent |
| `calibration.py` | 37 | `from business_rules import RULE_DETECTOR` |
| `calibration.py` | 166–192, end of `apply_scores` | Rule injected after all three suppression gates |
| `narrative.py` | 37, 48, 57, 72 | `B1_contactless` added to the four detector-identity maps |
| `narrative.py` | 109, in `anomaly_type_for` | Rule typed by the rule, before the zero-activity branch |
| `narrative.py` | 235–252, in `build_explanation` | Dedicated explanation branch for the rule |
| `predict.py` | 34 | `import business_rules as B` |
| `predict.py` | 51 | `LABEL_COLUMNS = ("is_anomaly", "anomaly_type")` |
| `predict.py` | 62 | Three rule columns added to `ANOMALIES_COLUMNS` |
| `predict.py` | 70, 78, in `criticality_band` | `RULE_CRITICALITY_FLOOR = "medium"` |
| `predict.py` | 113–116, in `prepare` | Label columns held back before `build_references` |
| `predict.py` | 125–126, in `prepare` | Business rule attached to both reference frames |
| `predict.py` | 149–155, in `prepare` | Labels reattached to the training frame after scoring |
| `predict.py` | 171, 177–179, in `build_anomalies_table` | Rule columns and criticality carried to output |

**Modified tests**

| File | Change |
|---|---|
| `test_detection_v2.py` | 3 row-order tests, 2 label-independence tests added; 4 existing invariants rewritten (see §5) |
| `calibration.py` | 147–168 | `is_anomaly_statistical` written separately from `is_anomaly_pred` |
| `evaluate.py` | 11 references | All statistical metrics switched to `is_anomaly_statistical` |
| `evaluate.py` | new section 5b | Business-rule violations counted separately |
| `predict.py` | `detection_source()` | Why each row was flagged, made explicit |

---

## 2. Stage 1 — D1, rolling-window row-order dependency

### The defect

`compute_detector_statistics` computed the 3-day sustained window with
`groupby("merchant_id", sort=False).transform(rolling)`. `groupby` hands each
group's rows to `rolling` in the order they appear in the frame, so the result
depended on the caller's row order.

It was correct only because the merchant-day CSVs happen to be written
date-ascending (`backend/data/prepare_data.py:275`). Nothing in
`backend/detection/v2/` enforced or checked that. The assertions at
`references.py:185-189` assert identity with the *input* order, not that the
input is chronological.

### The change

A positional `np.lexsort` on `(merchant_id, date)`, the rolling sum computed on
that chronological view, then scattered back by position. Independent of both
the caller's row order and the frame's index; the frame is returned in exactly
the order it was given.

Positional rather than index-based realignment, because
`compute_detector_statistics` receives arbitrary slices whose index may be
non-contiguous. `date` is a zero-padded `YYYY-MM-DD` string, so a lexicographic
sort is chronological — now stated in the code.

### Verification

Three tests added, and **verified to fail against the unfixed code** rather than
assumed to be meaningful:

```
reversed: s1_window_sum changed with the input row order
 ACTUAL:  [26., 16.,  6., 17., nan, nan, ...]
 DESIRED: [nan, nan, 26., 16.,  6., 17., ...]
```

- `test_sustained_window_is_independent_of_input_row_order` — four permutations
- `test_sustained_window_sums_the_correct_three_days` — pins the arithmetic, since an order-independent but *wrong* window would pass an order-stability test alone
- `test_each_merchant_window_ignores_other_merchants` — per-merchant isolation

**Output: byte-identical.** Expected, since the shipped inputs were already
ordered. This is the correct outcome for D1 — a latent-correctness fix with no
behavioural change.

### Correction to the plan

The approved plan described a date-major frame as "the realistic hazard". That
was wrong. A date-major frame is safe even unfixed, because each merchant's rows
remain ascending within it. The real failure cases are descending and shuffled
frames. The misleading comment was corrected in both files rather than left in
place.

---

## 3. Data refresh — verified, not assumed

The processed files were regenerated externally with negative amounts converted
to absolute values. Verified before use:

| Check | Result |
|---|---|
| Rows changed | 35 train, 8 test — **every one previously negative** |
| Transformation | `new == abs(old)` on every changed row |
| All other rows | byte-identical |
| `transaction_id` sets | unchanged |
| Row counts | unchanged (24,429 / 8,732 transactions; 1,890 / 711 merchant-days) |
| Column names, key order | unchanged |
| `clean_train_labels.csv`, `clean_test_template.csv` | **byte-identical** |
| Labels | still 31 positives, same `anomaly_type` distribution |
| `amount_is_negative` flags | preserved (35 / 8) — original negativity still recoverable |
| Quality checks | **66/66 passed** (was 54/54) |

Only the seven amount-derived merchant-day columns changed: `total_amount`,
`accepted_amount`, `average_amount`, `median_amount`, `min_amount`,
`max_amount`, `hist_mean_total_amount_28d`. Count columns are untouched, so S1,
S2_surge, S3 and S4 are unaffected *by construction*; only S2_amount can move.

**Effect on predictions:** 88 of 711 test scores changed (max delta 16.01), and
**zero flags changed** — still 69 statistical alerts with an identical type mix
(SPIKE_DECLINED 23, DROP_VOLUME 16, INTERRUPTION 11, SPIKE_AMOUNT 10,
ATYPICAL_SURGE 9). The detector's decisions are robust to this correction.

**Remaining negative values, confirmed intentional.** No negative amounts remain
anywhere. The only signed values left in the processed data are
`count_change_pct` (min −100.0, meaning volume fell to zero) and
`count_zscore_28d` (min −3.93 train, −5.91 test). Both must stay signed: a
z-score that cannot go negative cannot express a drop.

**Consequence to note.** `outputs/anomalies.csv` and
`outputs/y_pred_anomalies.csv` (the original detector) were deliberately **not**
regenerated, per the instruction to preserve them. They therefore now correspond
to the pre-refresh data. Any before/after comparison against the original
detector must account for this.

---

## 4. Contactless business rule

### What was implemented

A contactless transaction with `amount > 2500` makes its merchant-day an
anomaly. Evaluated from `clean_{train,test}_transactions.csv` via
`payment_channel == "Contactless / NFC"` and the `amount` column.

### Why not from the merchant-day files

The requirement named `channel_contactless_count` as the merchant-day contactless
amount. It is not. It is a **count** of contactless transactions: `int64`,
min 0, **max 11**, mean 1.35, all integral, built by `.size()` at
`prepare_data.py:229-233`. The six channel columns provably sum to
`transaction_count` (`quality_checks.py:123-125`), and
`docs/data_dictionary.md:143` documents it as a count. **No contactless amount
column exists in either merchant-day file.**

One cannot be added through the data pipeline either: the raw official inputs
are absent from the working tree and from every commit (gitignored, they contain
`masked_pan`), so `prepare_data.py` cannot be re-run. The cleaned transaction
files are the only available source.

### Design decisions

**The limit is not learnable.** `CONTACTLESS_LIMIT = 2500.0` is a module
constant. `RULE_DETECTOR` is deliberately **not** a member of `DETECTOR_NAMES`,
because that list drives threshold calibration and the score tie-break, neither
of which may apply to a mandated limit. `test_limit_is_a_fixed_constant` asserts
both by parsing the module's syntax tree: the constant is assigned once from a
literal, and no `quantile`, `percentile`, `fit`, `std` or `var` call appears
anywhere in the module.

**It cannot be suppressed.** Injected at the end of `calibration.apply_scores`,
after all three gates that zero a statistical prediction — the score threshold
(`:149`), `not_monitored` (`:151`) and `low_confidence` (`:163`). Tests assert
survival through each.

**It does not touch `anomaly_score`.** Forcing a rule violation's score to 95
would corrupt a calibrated statistical quantity and every average-precision
figure derived from it, in order to express something that is not a probability.

> **Consequence for downstream consumers:** `is_anomaly` and `anomaly_score` are
> no longer equivalent. A row can be flagged with a score of 26. **Read the
> `is_anomaly` flag; do not threshold `anomaly_score`.** This affects anything
> consuming `outputs/v2/y_pred_anomalies.csv`, including cross-merchant
> correlation and operational prioritisation.

`criticality` is floored at `medium` for a violation so a compliance breach is
never published as un-triageable.

**It is separately identifiable**, as required. Signal `B1`, type
`CONTACTLESS_LIMIT_EXCEEDED`, `reference_method` `mandated_business_limit`, and
three new columns in `anomalies.csv`: `contactless_limit_exceeded`,
`contactless_max_amount`, `contactless_rule_state`. Its explanation quotes no
probability and states explicitly that it is a limit breach, not a deviation
from the merchant's own behaviour.

**Missing and invalid values are never silently compliant.** A NaN or
non-numeric amount yields state `unverifiable`. `no_contactless` (no contactless
activity) is distinct from `compliant` (contactless present, all amounts known
and within the limit). A negative amount cannot breach the limit but is still
counted.

### Violations per split

Descriptive counts, not performance figures.

| split | merchant-days | with contactless | violations | rate | unverifiable | compliant | no contactless | merchants affected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| train | 1,890 | 1,126 | **1,031** | 54.6% | 2 | 93 | 764 | 35 / 35 |
| test | 711 | 406 | **371** | 52.2% | 0 | 35 | 305 | 35 / 36 |

Test alerts: **69 → 412 (9.7% → 57.9%)**.

### What this means, stated plainly

The rule flags more than half of all merchant-days. The cause is structural:
**80% of individual contactless transactions already exceed 2,500** (2,040 of
2,546 train, 753 of 954 test), and the median contactless amount is **5,407** —
more than twice the limit.

It also disagrees with the official labels. Of the 1,031 flagged training
merchant-days, **1,018 are labelled `is_anomaly = 0`**:

| rule flag | label 0 | label 1 |
|---|---:|---:|
| violation | **1,018** | 13 |
| no violation | 93 | 2 |

Either this dataset was not generated to respect the rule, or the limit differs
from 2,500 for this data. The constant lives in exactly one place so it can be
changed in one edit. This is reported rather than worked around; it is not
evidence that the rule is wrong, and it is not evidence that the flagged days
are anomalous.

### Independent verification

Recounted directly from `clean_test_transactions.csv` and compared against the
detector output:

- 753 contactless transactions over 2,500 → **371 merchant-days**
- Detector flags **371** — **exact key-for-key match, 0 missed, 0 extra**
- All 371 reach `is_anomaly = 1`
- **343 have a score below 95 and are still flagged** — the proof that the
  suppression bypass works
- Worked example: `MER-1000 2026-10-25`, largest contactless 20,912.45, score
  26.07 → flagged, typed `CONTACTLESS_LIMIT_EXCEEDED`

371 rows carry the rule flag but 343 carry the rule's *type*; the other 28 are
days where a statistical detector also alerted and keeps its own attribution (a
real decline spike remains better described as `SPIKE_DECLINED`). The rule
stays visible in its own column on all 371.

**All 69 pre-existing statistical alerts are preserved unchanged.** The rule
only ever adds.

---

## 5. A conflict between two requirements, and how it was resolved

Two instructions collide:

- A violation must never be missed because the statistical score is below its
  alert threshold.
- Low-confidence observations must not automatically generate production alerts.

They meet on **MER-6060**, the new test-period merchant with insufficient
history.

**Resolution, by scope.** The low-confidence restriction exists because
statistical unusualness cannot be judged without history — a merchant with 24
transactions against a category median of 12 is a larger merchant, not an
anomaly. A mandated limit needs no history at all: 9,000 > 2,500 regardless of
what the merchant did last week. The restriction therefore applies to
*statistical* alerting, not to a factual limit check.

MER-6060 now receives 3 flags, **all limit breaches**, while its statistical
alerts remain suppressed — including a score of 92.6 on 2026-11-05 that is
still not flagged. Its "never flagged for being new" property is intact.

### Four existing invariants were rewritten, not weakened

| Test | Old invariant | New invariant |
|---|---|---|
| `test_submission_values_are_valid` | flagged ⟺ score ≥ 95 | flagged ⟺ score ≥ 95 **or** rule violation; and every statistical alert is still an alert |
| `test_not_monitored_rows_are_never_flagged…` | never flagged | never flagged **statistically**; score still exactly 0.0; all detectors still NaN |
| `test_new_merchant_is_not_flagged_for_being_new` | never flagged | never flagged absent a rule breach; **and** no statistical score ever alerts on its own, however high |
| `test_low_confidence_rows_carry_a_score_but_never_alert` | never alerts | never raises a **statistical** alert; **and the only alerts permitted there are mandated violations** |

Each rewrite makes a sharper statement than the original, not a looser one: the
last two now assert an upper bound on what may alert, which the originals did
not express.

---

## 6. Stage 2 — D3, label-shaped columns

### The defect, confirmed before changing anything

`build_references` concatenates both splits onto one continuous calendar, which
carried the training frame's `is_anomaly` and `anomaly_type` into the **test**
reference as columns of **0 non-null out of 711**.

This was never a leak — nothing read them. It was a hazard: an all-NaN column
shaped exactly like the ground truth, sitting in the prediction path, which
collided on a later merge and produced `_x`/`_y` suffixed columns instead of
raising. That is the failure that broke an analysis script during the audit.

### The change, and why it is in `predict.py`

The label columns are split off in `prepare()` before `build_references` is
called, and reattached to the training frame only after every score is final,
solely so `evaluate.py` can measure against them. The test frame never gets
them back.

Fixing it here rather than inside `references.py` has a property the obvious
location does not: `references.py` still never mentions a label column at all —
which is what `test_detector_modules_never_read_labels` asserts — and the
scoring path *provably* cannot read a label, because the columns do not exist
in it. Stripping them inside `references.py` would have required that module to
name them, weakening an existing static guarantee. The names are declared once,
as `predict.LABEL_COLUMNS`.

### Verification

| Check | Result |
|---|---|
| Label columns in the test path | **none** |
| `_x`/`_y` collision columns | **none**, either frame |
| Training labels intact | 31 positives |
| Output | **byte-identical** (sha256 verified on both files) |

Two tests added. The substantive one,
`test_predictions_are_identical_without_any_label_column`, deletes the ground
truth outright and asserts that thresholds, dispersion, `ref_count`, all five
detector statistics, `anomaly_score` and `is_anomaly_pred` are **bit-identical
across both splits**. This is the runnable form of what the audit documented as
T6 and never committed as code.

**Side effect:** `prepare()` now returns a training frame whose label columns
sit at the end rather than their original position. Column order in that frame
is not part of any contract and no consumer depends on it.

---

## 6b. Statistical detection separated from business-rule detection

### The problem, measured

The contactless rule initially set `is_anomaly_pred`, which every statistical
metric in `evaluate.py` read (`evaluate.py:200` feeds it directly into the
confusion matrix). 162 of the 280 development rows breach the limit, so the
published metrics were contaminated:

| Metric | Statistical only | Rule folded in |
|---|---:|---:|
| Development precision | 0.875 | **0.162** |
| Development recall | 0.9032 | 0.9355 |
| Development F1 | 0.889 | **0.276** |
| Region-A alert rate | 1.74% | **54.66%** |

The α budget is 0.5%, so the contaminated alert rate made the calibration
target unreadable. Detection had not changed at all: a mandated-limit breach is
a matter of fact about a transaction, not a probabilistic claim about a
merchant, and scoring it as one is meaningless.

### The separation

`calibration.apply_scores` now writes two columns:

| Column | Meaning |
|---|---|
| `is_anomaly_statistical` | The statistical decision alone — calibrated threshold on `anomaly_score`, then the `not_monitored` and `low_confidence` gates. **Every statistical metric reads this.** |
| `is_anomaly_pred` | The operational decision: statistical OR business-rule violation. Only ever widens the statistical flag, never narrows it. |

`anomaly_score` is untouched and keeps its original meaning: purely the
calibrated statistical quantity. `is_anomaly_statistical == 1` still implies
`anomaly_score >= 95`.

### Downstream consumers audited

| Consumer | Status |
|---|---|
| `evaluate.py` — precision, recall, F1, AP, episode metrics, detection delay, alert-rate budget, all sensitivity tables | All 11 references switched to `is_anomaly_statistical` |
| `outputs/v2/anomalies.csv` | Gained `is_anomaly_statistical` and `detection_source` |
| `outputs/v2/y_pred_anomalies.csv` | Contract unchanged at 4 columns; its `is_anomaly` remains the operational flag, since a mandated violation is a mandated anomaly |
| `backend/api/`, `backend/incidents/`, `frontend/` | README-only stubs on this branch — nothing to change |
| Cross-merchant correlation, prioritisation (other branches) | Not present in this checkout; the new columns are what they need. **See the consumer note below.** |

**Metrics verified restored** after the separation: precision 0.875, recall
0.903, F1 0.889, AP 0.948, region-A rate 1.74%, 69 test alerts — every figure
identical to its pre-rule value.

### `detection_source`

Every flagged row states why it was flagged, so no consumer has to infer it:

| `detection_source` | test-split rows |
|---|---:|
| `statistical` | 41 |
| `business_rule` | 343 |
| `statistical+business_rule` | 28 |
| *(empty — not flagged)* | 299 |

New report section 5b in `docs/rebuild_evaluation_report.md` counts rule
violations per region separately and states explicitly that no metric includes
them.

### Note for downstream consumers

- To measure **detection quality**, read `is_anomaly_statistical`.
- To decide **what an operator sees**, read `is_anomaly_pred` (or `is_anomaly`
  in the submission).
- **Never threshold `anomaly_score` to reconstruct the flag.** A row can be
  flagged with a score of 26.
- Business-rule violations must not be counted in any precision, recall or F1
  figure.

Five tests lock this, including a static check that `evaluate.py` cannot read
the operational flag on a line that does not declare itself operational.

---

## 6c. Leakage perturbation tests T1–T6

### What was missing, confirmed before writing anything

| ID | Status before | Evidence |
|---|---|---|
| T1–T5 | **Missing entirely** | No T-numbered code anywhere in the repository; `grep` for `invert` and `perturb` across all `*.py` returned nothing. The only tampering code, `test_detection_v2.py:165`, corrupts the last **training** day and is a different test. |
| T6 | **Present** | `test_detection_v2.test_predictions_are_identical_without_any_label_column`, added in the D3 stage. Preserved, and re-asserted through the shared harness. |

The six experiments were described in
`docs/official_requirements_compliance_audit.md:164-169` and reported as
passing, but the harness ran in a scratch directory and was never committed —
so five of the six could not be re-run by anyone.

### Implemented

`backend/tests/test_leakage_v2.py`, 7 tests:

| ID | Experiment | Required inert |
|---|---|---|
| T1 | Tamper the last test day | all train + all earlier test rows |
| T2 | Tamper the late test period | all train + all earlier test rows |
| T3 | Tamper the **entire** test period | all 1,890 train rows |
| T4 | Tamper region B | all region-A rows, φ and all five thresholds |
| T5 | Invert **every** training label | all 2,601 rows, φ and thresholds |
| T6 | Delete the label columns | pipeline runs, output identical |
| — | Harness self-check | the tampering really perturbs the tampered rows |

Inert set: `ref_count`, all five detector statistics, `anomaly_score`,
`is_anomaly_statistical` and `if_raw_score`, compared exactly with NaN matching
NaN. `is_anomaly_statistical` rather than `is_anomaly_pred`, because the
operational flag also carries business-rule violations, which are read per row
from the transaction files and are not part of the leakage question.

Region B and the T2 cut-off are derived from the data — training rows after
`CALIBRATION_END`, and the last third of the test dates — rather than written
as date literals, so the tests survive a boundary move.

### Verified to have teeth, not assumed

Two deliberate leaks were injected and reverted:

**Temporal leak** — `shift(1)` → `shift(-1)` in `references._past_roll`, pulling
tomorrow into today's reference:

```
T4 region A: future or label information reached rows that must not depend on it:
ref_count (10 rows), anomaly_score (1130 rows), if_raw_score (1610 rows),
S1_drop (1404 rows), S2_surge (1404 rows), S2_amount (12 rows), S3_declined (11 rows)
```

T1, T2, T3 and T4 all failed. T5 and T6 correctly did **not** fire — that leak
is temporal, not label-based.

**Label leak** — labels retained past the D3 isolation, and `anomaly_score`
boosted by the label:

```
T5 train: anomaly_score (1890 rows), is_anomaly_statistical (29 rows)
T6 train: anomaly_score (31 rows)
```

Both failed as required.

### What these tests do not establish

They show the pipeline cannot see forward in time and cannot read a label. They
say **nothing** about whether it detects anomalies well. No metric appears in
the file.

---

## 7. Test suite

| File | Tests | Lines |
|---|---:|---:|
| `test_data_pipeline.py` | 4 | 57 |
| `test_detection.py` (original detector) | 11 | 184 |
| `test_detection_v2.py` | 30 | 687 |
| `test_business_rules.py` (new) | 34 | 417 |
| `test_leakage_v2.py` (new) | 7 | 289 |
| **Total** | **86** | |

**85 passed, 1 skipped.** Baseline before this work: 40 collected, 39 passed, 1
skipped.

The skip is pre-existing: `test_all_quality_checks_pass` needs the raw official
CSVs, which are permanently absent from the repository.

Coverage added for the business rule: boundaries at 2,499.99 / 2,500.00 /
2,500.01, missing, non-numeric, negative and zero amounts, other channels
ignored, transaction row-order independence, join row-count and order
integrity, suppression survival across all three gates, the requirement's own
worked example (1,000 + 1,500 + 3,000), and reconciliation of the derived
contactless count against the independently computed
`channel_contactless_count` on all 1,890 training merchant-days.

---

## 8. Integrity checks

| Check | Result |
|---|---|
| `data/processed/` modified by detector code | No — only by the external refresh, verified in §3 |
| Original detector (`backend/detection/*.py`) | Untouched |
| `outputs/anomalies.csv`, `outputs/y_pred_anomalies.csv` | Untouched |
| `masked_pan` or PAN pattern in any output | None found |
| Submission contract | 711 rows, template key order preserved, verified each run |
| Labels used for fitting, calibration or tuning | **No** — T5 and T6, with labels inverted and deleted entirely |
| Future data reaching earlier predictions | **No** — T1, T2, T3 |
| Development window influencing calibration | **No** — T4 |
| Business-rule flags inflating statistical metrics | **No** — separate columns, asserted by test |

Current output hashes:

```
b9172a2071d4d867b11cd08f75c30543ba349214c43ad95ffd1ba6f7de57db36  outputs/v2/anomalies.csv
9756618c41432977b7ec0345c5524265c7777ffd1419f5dd1791d098640cf66f  outputs/v2/y_pred_anomalies.csv
```

---

## 9. What is implemented, and what is not

**Implemented and tested**

- D1 row-order independence, with regression tests proven to catch the defect
- D3 label-column isolation, with a bit-identical-without-labels test
- The contactless limit rule, with 34 tests
- Statistical detection separated from business-rule detection, with every
  downstream consumer audited and all metrics verified restored
- Leakage perturbation tests T1–T6 as committed runnable code, each verified to
  fail against a deliberately injected leak
- Verification of the external data refresh

**Not yet started** (stages 4–10 of the approved order)

D2 evaluation-window context; weekday awareness; the Algerian public-holiday
calendar (context only — fixed and movable holidays, confirmed vs estimated
status, no Ramadan, no score or alert-decision change, no hardcoded
2026-11-01, working for future dates); network-wide incident detection and
episode grouping; S2_amount low-volume instability; S4 calibration context;
baseline contamination measurement; new-merchant review queue; Isolation Forest
review; evaluation refactoring and reproducibility manifest.

**Unvalidated assumptions**

1. **The 2,500 figure.** Not validated against this data, and in tension with
   both the amount distribution and the official labels (§4). Isolated to one
   constant.
2. **The currency.** No file, column or document asserts Algerian Dinars;
   `docs/data_dictionary.md:12` and `docs/TEAM_DATA_HANDOFF.md:245` both state
   the currency is unknown. "DA" is an external assumption.
3. **Generalization.** Nothing here has been evaluated on data with verified
   outcomes. The October 17–24 window is development evidence, already used for
   threshold selection and inspection. October 25 – November 13 has no labels
   and has been inspected. **Real-world performance remains unknown.**
4. **The 412 test alerts are predictions, not findings.** None has been
   confirmed as a true or false anomaly.

---

## 10. Reproducing this

```bash
git checkout feature/model-improvements    # base b411bc7
pytest backend/tests -q                    # 85 passed, 1 skipped
pytest backend/tests/test_leakage_v2.py -v # the six leakage experiments
python backend/detection/v2/predict.py     # writes outputs/v2/
sha256sum outputs/v2/*.csv                 # compare against section 8
```

No seeds beyond the three existing `RANDOM_STATE = 42` constants; the pipeline
is otherwise deterministic. A machine-readable run manifest (git SHA, every
constant, input and output hashes, library versions) is stage 10 and does not
exist yet.
