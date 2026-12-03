# Official requirements compliance audit

**Audited commit:** `a8b95b3b99d482584091c03c5f62e33c4da04a3a` (`a8b95b3`,
*"test: Phase 7 integrity tests, and two defects they caught"*, branch
`feature/model-rebuild`).

**Working tree at audit time:** clean (`git status --porcelain` empty).
**Nothing was modified.** No detector code, configuration, prediction output or
dataset was changed. All analyses below are read-only re-runs or re-computations
performed in a scratch directory outside the repository.

Verdict key: **PASS** verified in the implementation · **FAIL** confirmed
violation · **PARTIAL** implemented incompletely · **NOT VERIFIED** insufficient
evidence available.

---

## 1. Blocking limitation: the official raw files are not present

| File | Status |
|---|---|
| `X_train_transactions.csv` | **absent** |
| `X_test_transactions.csv` | **absent** |
| `y_train_labels.csv` | **absent** |
| `y_pred_template.csv` | **absent** |

They are absent from the working tree *and* from every commit on every branch
(`git log --all --name-only` finds no such path). This is deliberate:
`.gitignore` line 1–3 excludes `data/*.csv` with the comment *"Raw official CSVs
contain masked_pan values: never commit them."*

**Consequence.** This audit cannot read the official inputs. Every figure about
them is verified *indirectly*, through two committed artefacts:

- `data/processed/cleaning_stats.json`, which records each raw file's SHA-256
  **before and after** the cleaning run — all four pairs are identical, which is
  evidence the pipeline did not modify its inputs;
- `data/processed/quality_checks.txt`, 54/54 checks passed, including four
  explicit *"original … unchanged"* checks and
  *"clean_test_template.csv byte-identical to y_pred_template.csv"*.

That is a provenance record, not an independent verification. Anyone needing
certainty must re-run `backend/data/prepare_data.py` with the raw files present
and confirm the hashes match those in `cleaning_stats.json`.

### Reported dataset figures, checked where possible

| Figure | Reported | Measured | Source |
|---|---|---|---|
| Train transactions (raw) | 24,582 | 24,582 | `cleaning_stats.json` (indirect) |
| Train transactions (clean) | — | 24,429 | counted directly |
| Test transactions (raw) | 8,790 | 8,790 | `cleaning_stats.json` (indirect) |
| Test transactions (clean) | — | 8,732 | counted directly |
| Train merchant-days | 1,890 | 1,890 | counted directly |
| Positive anomaly days | 31 | 31 | counted directly |
| Development window rows | 280 | 280 | counted directly |
| Development positives / negatives | 31 / 249 | 31 / 249 | counted directly |
| Positives outside 2026-10-17…24 | 0 | 0 | counted directly |
| Independent episodes | 7 | 7 | recomputed by contiguous-run grouping |
| Template rows | 711 | 711 | counted directly |
| Merchants train / test | 35 / 36 | 35 / 36 | counted directly |
| Test-only merchant | MER-6060 | MER-6060 | set difference |
| Zero-activity days train / test | 7 / 11 | 7 / 11 | counted directly |
| Train / test date ranges | Sep 1–Oct 24 / Oct 25–Nov 13 | identical | counted directly |

The 24,582 → 24,429 and 8,790 → 8,732 gaps are 153 and 58 exact duplicate rows
removed, itemised by status in `cleaning_stats.json` and confirmed by
`quality_checks.txt` lines 5 and 24. **Every figure that can be checked from the
repository matches.**

---

## 2. Data-flow diagram

```
 OFFICIAL INPUTS (absent from repo; .gitignore'd, contain masked_pan)
 ┌──────────────────────────┬──────────────────────┬──────────────────────┐
 │ X_train_transactions.csv │ X_test_transactions  │ y_train_labels.csv   │  y_pred_template.csv
 └────────────┬─────────────┴───────────┬──────────┴──────────┬───────────┘            │
              │                         │                     │                        │
              └───────────┬─────────────┴─────────────────────┴────────────────────────┘
                          ▼
        backend/data/prepare_data.py   ← THE ONLY CODE THAT EVER SEES masked_pan
        · dedupe (153 / 58 exact duplicates)
        · masked_pan → nunique() → `unique_cards`, then DROPPED (line 431)
        · per-merchant calendar; zero-activity days preserved
        · shared history features, each shift(1) BEFORE the window
                          ▼
 data/processed/  (committed; verified free of masked_pan — quality_checks line 43)
 ┌─────────────────────────┬────────────────────────┬───────────────────────────┐
 │ train_merchant_day.csv  │ test_merchant_day.csv  │ clean_test_template.csv   │
 │ 1,890 rows + LABELS     │ 711 rows, NO labels    │ 711 rows (byte-identical  │
 │ Sep 1 – Oct 24          │ Oct 25 – Nov 13        │  to y_pred_template)      │
 └───────────┬─────────────┴───────────┬────────────┴─────────────┬─────────────┘
             │                         │                          │
             └──────────┬──────────────┘                          │
                        ▼                                          │
   references.build_references(train_md, test_md)                  │
     concat → sort(merchant_id, date) → per-merchant               │
     · own_ref_count   = shift(1).rolling(28, min 7).median()      │
     · own_past_tx/declined totals, log-amount median + MAD        │
     · cat_ref_count   = PER-DATE EXPANDING over same category,    │
                         strictly dates < d  (no period-wide stat) │
     · monitoring_state ∈ {monitored, low_confidence, not_monitored}
     → split back, merged onto ORIGINAL row order (asserted)        │
                        │                                          │
        ┌───────────────┴────────────────┐                         │
        ▼                                ▼                         │
  train_ref (1,890)                 test_ref (711)                 │
        │                                │                         │
        ▼  CUTOFF: date <= 2026-10-16    │                         │
  ╔═════════════════════════════════════════════════════╗           │
  ║ REGION A ONLY — every fitted quantity lives here    ║           │
  ║  · pooled_dispersion(region A)        φ = 1.167905  ║           │
  ║  · fit_thresholds(region A, monitored) → 5 values   ║           │
  ║  · IsolationForest.fit(region A, monitored, n=1365) ║           │
  ║  · IF feature medians + absolute tail quantile      ║           │
  ╚═════════════════════════════════════════════════════╝           │
        │                                │                         │
        ▼                                ▼                         │
  detectors.compute_detector_statistics(·, φ)   S1 S2c S2a S3 S4    │
        │                                │                         │
        ▼                                ▼                         │
  calibration.apply_scores(·, thresholds)  → 0-100, alert at 95     │
        │                                │                         │
        ▼                                ▼                         │
  supplementary.add_supplementary_columns  (if_raw_score, if_tail_ratio)
        │                                │           ← NOT in anomaly_score
        └──────────┬─────────────────────┘                         │
                   ▼                                               ▼
        outputs/v2/anomalies.csv (2,601)        outputs/v2/y_pred_anomalies.csv
                                                 ← template[[keys]].merge(..., validate=
                                                   "one_to_one"), order asserted, 711 rows
```

**Where each official file enters, and its chronological cutoff**

| Fitted / calibrated quantity | Source rows | Cutoff | Reads labels? |
|---|---|---|---|
| Count dispersion φ | train merchant-days | ≤ 2026-10-16 | no |
| 5 detector thresholds | train, `monitored` only | ≤ 2026-10-16 | no |
| Isolation Forest + feature medians | train, `monitored` only | ≤ 2026-10-16 | no |
| IF absolute tail quantile | same 1,365 rows | ≤ 2026-10-16 | no |
| Own reference (per row, day *d*) | that merchant's own days | **< *d*** | no |
| Category reference (per row, day *d*) | all merchants, same category | **< *d*** | no |
| Sustained 3-day window (day *d*) | that merchant | *d−2 … d* | no |

Nothing is fitted on region B (the development window) or region C (test).
`predict.py` performs **no refit after evaluation**, so the configuration
measured in `docs/rebuild_evaluation_report.md` is the configuration that ships.

---

## 3. Leakage analysis — empirical, not argued

Six perturbation experiments were run by re-invoking `predict.prepare()` on
mutated **copies** of the input frames (six fields scaled ×50 where indicated).
Nothing on disk was touched. A test passes only if every row that *must* be
inert is bit-for-bit unchanged across `ref_count`, all five detector statistics,
`anomaly_score`, `is_anomaly_pred` and `if_raw_score`.

| # | Experiment | Rows required to be inert | Result |
|---|---|---|---|
| T1 | Tamper the last test day (2026-11-13) | all 1,890 train + 710 earlier test rows | **0 changed — PASS** |
| T2 | Tamper test period from 2026-11-04 onward | all train + all earlier test rows | **0 changed — PASS** |
| T3 | Tamper the **entire** test period | all 1,890 train rows | **0 changed — PASS** |
| T4 | Tamper region B (dev window) | all 1,610 region-A rows | **0 changed — PASS**; φ and all 5 thresholds bit-identical |
| T5 | Invert **every** training label | all 2,601 rows | **0 changed — PASS**; φ and thresholds bit-identical |
| T6 | **Delete** `is_anomaly` and `anomaly_type` columns | — | pipeline runs; thresholds and all test scores **identical** |

T6 is the decisive one: the scoring pipeline produces identical predictions with
the label columns physically absent from the input. The detector is
label-blind by construction, not by convention.

T1–T3 establish the inference-context distinction the brief asks about: a
2026-11-05 prediction may use 2026-10-25…11-04 (and does), while 2026-11-13
provably cannot influence any earlier prediction.

A static check confirms the same from the other direction: a test in
`backend/tests/test_detection_v2.py` greps `references.py`, `detectors.py`,
`calibration.py` and `supplementary.py` for the strings `is_anomaly` and
`anomaly_type` outside comments and docstrings, and for any `MER-\d{4}` or
`20\d\d-\d\d-\d\d` literal. All four modules are clean.

### Test-data usage classification

| Use of test data | Present? | Evidence |
|---|---|---|
| Fitting model parameters | **no** | T3; all fits take `calibration_rows` |
| Feature selection | **no** | feature list is a static constant |
| Threshold selection / calibration | **no** | T3, T4; `fit_thresholds(region A)` |
| Score normalization | **no** | IF quantile from region A only (T3) |
| Global statistics across datasets | **no** | φ from region A only (T3) |
| Historical context for a later day | **yes — permitted** | by design; T1/T2 bound it to the past |
| Test labels used in any way | **no — none exist** | test frame has no label column |

---

## 4. Requirement-by-requirement verdicts

### 4.1 Official file usage and data separation

| Requirement | Verdict | Evidence |
|---|---|---|
| `X_train_transactions` used for fitting / development only | **PASS** (indirect) | detector reads only `data/processed/*`; `prepare_data.py` is the sole consumer of raw files |
| `y_train_labels` used only in permitted procedures | **PASS** | T5, T6: predictions identical with labels inverted or deleted; labels read only by `evaluate.py` |
| `X_test_transactions` used for inference + valid past context only | **PASS** | T1, T2, T3 |
| Test data never fits parameters / features / calibration / normalization / thresholds | **PASS** | T3, T4; §2 table |
| No future test transaction influences an earlier prediction | **PASS** | T1, T2 |
| No future information in rolling / expanding references | **PASS** | every window `shift(1)`-ed; category reference per-date expanding; T1 |
| No test labels invented, assumed or reconstructed | **PASS** | no label column exists in the test path; nothing writes one |
| Official train/test split unchanged | **PASS** | 1,890 / 711 rows, date ranges exact |
| Isolation Forest fitting data | **PASS** | 1,365 region-A `monitored` rows; T3 |
| Scalers / imputation values | **PASS** | IF feature medians computed on region A, passed explicitly into transform |
| Merchant and category reference construction | **PASS** | §2; first dataset day has no category reference, as required |
| Threshold selection | **PASS** | region-A quantiles; T4 |

### 4.2 Data integrity and output contract

| Requirement | Verdict | Evidence |
|---|---|---|
| Official files remain the source | **PASS** (indirect) | SHA-256 before/after identical in `cleaning_stats.json` |
| Official files not replaced by synthetic data | **PASS** | only `data/processed/*` is read; no generator in the detector path |
| No synthetic anomaly labels generated | **PASS** | synthetic rows exist **only** inside `test_detection_v2.py` helper `_synthetic()`, used by 6 unit tests, never imported by the detector |
| Synthetic fixtures not used as training or evidence | **PASS** | `_synthetic` is local to the test module; the test file's own docstring states passing them "says nothing about predictive performance" |
| Template preserves all 711 rows **in original order** | **PASS** | exact key-sequence comparison; also asserted inside `verify_submission()` and by a test |
| Predictions match the correct merchant-date pairs | **PASS** | `merge(..., validate="one_to_one")`; 0 nulls; `is_anomaly ∈ {0,1}`; scores within 0–100 |
| Previous outputs not overwritten | **PASS** | rebuild writes `outputs/v2/`; `outputs/anomalies.csv` and `outputs/y_pred_anomalies.csv` are byte-identical to commit `4067e6b` |
| Reproducible | **PASS** | two consecutive runs produce byte-identical outputs (MD5 compared) |

### 4.3 Privacy and confidentiality

| Requirement | Verdict | Evidence |
|---|---|---|
| `masked_pan` never in public outputs | **PASS** | no column name matching `pan`/`card`/`masked` in any of the 6 processed CSVs or either output file |
| Card numbers not logged unnecessarily | **PASS** | `masked_pan` appears in exactly one module, `prepare_data.py`; dropped at line 431 before any write |
| Card identifiers absent from alert explanations | **PASS** | `narrative.py` reads only `merchant_id`, `date`, counts, amounts, rates and reference values; 2,601 generated explanations scanned |
| Aggregate card stats computable without exposing identifiers | **PASS** | `unique_cards` = `nunique(masked_pan)`, an aggregate (`prepare_data.py` line 207) |
| No confidential data sent to external services | **PASS** | no network call anywhere in `backend/detection/`; no HTTP client imported |
| Debug output does not leak transaction detail | **PASS** | `predict.py` prints only counts, rates, thresholds and state tallies |
| No "fraud" wording in outputs | **PASS** | asserted by test over all generated explanations |
| API / dashboard surface | **NOT VERIFIED** | `backend/api/` and `frontend/` contain **README only** — nothing is implemented, so there is no response or dashboard to audit |

One observation, not a violation: `test_ref` inherits all-`NaN` `is_anomaly` and
`anomaly_type` columns from the train/test concat in `build_references`. They are
never read and never written to the submission, but a label-shaped column on a
test frame is an avoidable trap for future maintainers.

### 4.4 Handling requirements

| Requirement | Verdict | Evidence / gap |
|---|---|---|
| Unseen anomaly patterns handled | **PARTIAL** | the four statistical rules are tied to the four known anomaly families; the only label-free component (Isolation Forest) is explicitly barred from alerting. See `final_model_audit.md` §5 |
| Public holiday handling | **FAIL** | the rebuild has **no holiday and no weekday term at all**. The original applied `HOLIDAY_DAMPING = 0.5` to S1/S4. 2026-11-01 (fixed-date Algerian national holiday) sits in the test period with network volume at 60% of the test median and attracts **9 of the 69 alerts**. See §5 |
| Multi-merchant / network-wide incidents | **FAIL** | no network-level component exists. `evaluate.py` computes a network decline rate for *reporting only*; nothing in the scoring path is aware of simultaneity, and 15 same-day alerts are emitted as 15 independent incidents |
| New-merchant handling | **PASS** | three explicit states; MER-6060 raises 0 alerts across its 11 rows; 0 alerts anywhere in train or test come from a `low_confidence` or thin-history row |
| Merchants never flagged for being new | **PASS** | `low_confidence` rows cannot alert (`calibration.py`); verified by test and by the 0-alert result above |

---

## 5. The two confirmed compliance failures, in detail

### 5.1 No calendar awareness — 2026-11-01

The rebuild dropped the original's holiday term and added nothing in its place.
Measured on the test period:

| Date | Day | Network transactions | Ratio to test median | Alerts |
|---|---|---|---|---|
| 2026-11-01 | Sunday | **266** | **0.60** | **9** |
| all other test days | — | 383 – 531 | 0.87 – 1.21 | 0 – 15 |

The 9 alerts on that single day are 6 × DROP_VOLUME, 1 × INTERRUPTION,
1 × SPIKE_AMOUNT, 1 × SPIKE_DECLINED, across 4 categories, every one scored
`high`:

```
MER-1247  1 tx   DROP_VOLUME    96.05     MER-4952  2 tx   DROP_VOLUME    96.97
MER-1494  2 tx   DROP_VOLUME    97.37     MER-5446  3 tx   DROP_VOLUME    97.34
MER-2235  2 tx   DROP_VOLUME    95.42     MER-6434  4 tx   DROP_VOLUME    96.60
MER-3470  0 tx   INTERRUPTION   97.35     MER-9398 12 tx   SPIKE_DECLINED 96.38
MER-4458  3 tx   SPIKE_AMOUNT   96.08
```

A network-wide 40% volume reduction on a known public holiday is the expected
behaviour of a payment network, not nine simultaneous merchant incidents. The
brief's own requirement — *"a public holiday must provide context, not
automatically suppress anomaly alerts"* — is met by neither extreme: the original
suppressed by a blanket factor of 0.5, the rebuild ignores the calendar entirely.

Weekday effects are also unmodelled. Mean transactions per merchant-day by
weekday in training: Monday 12.3, Tuesday 12.5, Wednesday 12.6, Thursday 12.1,
Friday 14.3, Saturday 14.3, Sunday 12.4 — an 18% Friday/Saturday elevation
(consistent with the Algerian weekend). A 28-day median reference averages across
weekdays and therefore sits slightly low on Fri/Sat and slightly high midweek.
The effect is modest relative to the ±1-transaction robustness measured in
§6, but it is real and uncorrected.

**Source for the holiday date.** 1 November is the Anniversary of the Revolution,
a fixed-Gregorian Algerian national holiday. The repository's own
`features.py` (lines 36–44) documents this and the reasoning that it is the only
fixed-date holiday inside 2026-09-01…2026-11-13 — New Year, Labour Day and
Independence Day fall outside the window, and movable Islamic (lunar) holidays
cannot be placed without a verified lunar calendar for the dataset's year. No
external source was consulted for this audit, and none is cited here; the claim
rests on the fixed Gregorian date and is corroborated by the measured 40% volume
reduction. A production deployment should take the calendar from an authoritative
published source rather than a hard-coded set.

### 5.2 No network-level awareness — 2026-11-05

| | Value |
|---|---|
| Alerts on 2026-11-05 | **15** |
| Distinct merchants | 15 |
| Categories affected | **7 of 7** |
| Types | 13 × SPIKE_DECLINED, 2 × DROP_VOLUME |
| Network decline rate that day | **0.1610** |
| Region-A average | 0.0267 (max 0.0496) |
| Median merchant rejection rate that day | 14.4% (0.0% on every other test day) |

Every category affected simultaneously, with a six-fold network decline rate, is
the signature of one shared cause. The detector emits it as 15 independent
merchant incidents. Two consequences:

1. **Incident inflation.** Naive consecutive-day grouping turns 69 alerts into 43
   merchant-level episodes; collapsing the two network-wide days to one incident
   each would give roughly 21. An operator queue built on the current output
   over-counts by about 2×.
2. **Baseline contamination risk.** A network incident enters every affected
   merchant's own 28-day reference. Because the reference is a median this is
   slow, but it is not prevented, and nothing marks those days as
   incident-affected.

Note the audit brief's caution applies: simultaneity is strong evidence of a
shared cause but is not proof, and the two DROP_VOLUME alerts that day
(MER-2729 mid-outage, MER-6434) are plausibly unrelated to the decline event.

---

## 6. Analyses that could not be performed

| Intended analysis | Why not |
|---|---|
| Direct verification of the four official raw files | absent from the working tree and from all Git history (§1) |
| Independent confirmation of the 24,582 / 8,790 raw row counts | same; verified only via the committed provenance record |
| Audit of API responses and dashboard output for card exposure | `backend/api/` and `frontend/` are README-only; nothing implemented |
| Any measurement of precision/recall on the test period | the test period has no labels, by design |
| Any statement about unseen-merchant *performance* | the single unseen merchant (MER-6060) has no labels |
| Verification that 2026-11-01's drop is a holiday effect rather than a coincident incident | would require operational ground truth; the 40% network-wide reduction is consistent with a holiday but not proof |

---

## 7. Compliance summary

| Area | Verdict |
|---|---|
| Train/test separation and leakage | **PASS** — 6 of 6 perturbation tests, including label deletion |
| Fitting vs inference-time context | **PASS** |
| Official data integrity | **PASS** (raw files verified indirectly only) |
| Output contract (711 rows, order, values) | **PASS** |
| Reproducibility | **PASS** |
| Privacy / `masked_pan` | **PASS** in everything implemented; API and dashboard **NOT VERIFIED** (not implemented) |
| New-merchant handling | **PASS** |
| Unseen anomaly patterns | **PARTIAL** |
| Public holiday handling | **FAIL** |
| Multi-merchant / network-wide incidents | **FAIL** |

No leakage of any kind was found, and the leakage evidence is unusually strong
because the pipeline runs unchanged with the labels deleted. The two failures are
both *missing capabilities* rather than incorrect ones, and together they account
for 24 of the 69 test-period alerts.
