# Final model audit — statistical and software findings

**Audited commit:** `a8b95b3`. Working tree clean; nothing modified. All
sensitivity sweeps were run by mutating module constants **in memory** inside a
scratch process and restoring them in a `finally` block; no file was changed and
`outputs/v2/` is byte-identical to the committed version.

A note on method: an earlier sweep in this audit produced implausibly flat
results because the harness mutated a different module instance from the one
`predict.py` had bound. Every sweep below was re-run against
`predict.R` / `predict.D` / `predict.C` — the module objects the pipeline
actually uses — and the sanity line confirming that is part of the script.

---

## 1. Verified correct

The four tail computations were re-derived from scratch against `scipy`
distributions on all 2,069 `monitored` merchant-days:

| Detector | Independent check | Max absolute difference |
|---|---|---|
| S1 single-day lower tail | `scipy.stats.nbinom.cdf(k, r, p)` | **0** |
| S2 count upper tail | `scipy.stats.nbinom.sf(k−1, r, p)` | **0** |
| S4 zero-day tail | `scipy.stats.nbinom.cdf(0, r, p)` | **0** |
| S3 decline upper tail | `scipy.stats.betabinom.sf(k−1, n, a, b)` | 3.5 × 10⁻¹¹ (float) |

The negative-binomial reparameterisation is also correct: with
`r = μ/(φ−1)`, `p = 1/φ`, the realised mean equals `μ` and the realised variance
equals `φ·μ` for every row (`np.allclose` on both).

The score map is verified strictly increasing and bounded, with the alert
boundary landing exactly on 95.

---

## 2. S1 — DROP_VOLUME

**What it does.** `max(` single-day NB lower tail, 3-day NB lower tail gated on
the current day still being below reference `)`, as −log₁₀ p.

**Distributional assumption — supported.** Variance-to-mean of
`transaction_count` over NORMAL training days, per merchant: min 0.56, median
1.02, max 1.43; no merchant exceeds 1.5. Pooled Pearson dispersion on region A
is 1.1679. A count model is appropriate and the mild overdispersion is real but
small.

**Dispersion choice is immaterial.** Re-deriving thresholds for each φ:

| φ | 1.00 | 1.10 | 1.1679 (shipped) | 1.30 | 1.50 |
|---|---|---|---|---|---|
| TP / FP / FN | 28/4/3 | 28/4/3 | 28/4/3 | 28/4/3 | 28/4/3 |

Because each threshold is a quantile of the same statistic on the same rows, φ
cancels almost entirely. The Poisson-vs-negative-binomial question is **not** a
sensitive modelling decision in this dataset. A per-merchant rolling dispersion
estimate was tried in development and correctly rejected (it reaches its cap of
3.0 on ordinary days and cut drop recall to 5/11).

**Sustained window — plateau confirmed, and the shipped report is slightly wrong
about it.** Computed correctly on the full frame:

| Sustained window | 1 | 2 | **3** | 4 | 5 | 7 |
|---|---|---|---|---|---|---|
| DROP recall | 4/11 | 7/11 | **8/11** | 8/11 | 8/11 | 7/11 |
| TP | 24 | 27 | **28** | 28 | 28 | 27 |
| Region-A alert rate | 1.68% | 1.68% | **1.74%** | 1.68% | 1.68% | 1.68% |

The plateau is 3–5, and 3 is its shortest member. `docs/rebuild_evaluation_report.md`
§7.2 reports window 5 as 7/11 and TP = 27. **That table is computed on a
truncated frame** — `evaluate.py` §7.2 and §7.3 call
`compute_detector_statistics` on the 280-row development subset, so the 3-day
rolling sum is undefined for each merchant's first two days in the window.
Measured impact of that truncation: 70 of 280 `s1_window_sum` values and 8 of
280 `S1_drop` values differ from the shipped full-frame values. The final
confusion matrix happens to be unchanged at the shipped settings (28/4/3 either
way), so no published headline number is wrong — but the §7.2 and §7.3 tables
are not computed on the shipped code path, and the conclusion they support is
understated rather than overstated. **Defect, reporting only, not in the
detector.**

**Reference window — never swept before, and consequential.** 28 days was
inherited from the shared pipeline:

| Reference window | 14 d | 21 d | **28 d** | 35 d | 42 d |
|---|---|---|---|---|---|
| TP / FP / FN | 25/4/6 | 26/4/5 | **28/4/3** | 28/4/3 | 28/4/3 |
| DROP recall | 5/11 | 6/11 | **8/11** | 8/11 | 8/11 |

28 is the *shortest* value reaching the plateau — defensible, but it sits on the
plateau's edge, and one step down costs 2–3 drop days. No document in the
repository records this sweep or justifies 28 over 21. **Gap in justification,
not an error.**

**Minimum own history (7 days):**

| Min own days | 5 | **7** | 10 | 14 |
|---|---|---|---|---|
| TP / FP | 28/4 | **28/4** | 28/5 | 28/5 |
| Region-A rate | 1.99% | **1.74%** | 1.68% | 1.43% |
| Test alerts | 68 | **69** | 75 | 75 |

Stable; 7 is a reasonable choice.

**Why three labelled drop days are still missed.** MER-8410 2026-10-22 (6 tx vs
reference 11), 2026-10-23 (5 vs 11), MER-9151 2026-10-18 (4 vs 9.5). Single-day
statistics 1.25, 1.80, 1.47 against a threshold of 2.46, and each falls too
early in its episode for the sustained term to have accumulated. These are not
detector failures: a one-day dip from 11 to 6 has a Poisson lower-tail
probability near 0.06, which is ordinary. Recovering them means alerting on
ordinary quiet days.

**Detection delay.** One of seven episodes is late (MER-8410, caught day 3). The
mean first-detection delay is 0.29 days and is **identical at every sustained
window length including 1**, so the sustained term is not the cause. What the
sustained term buys is days-caught within an episode (8/11 vs 4/11).

**Baseline contamination — real and measured.** The trailing median slows it but
does not stop it. Over the test period:

- MER-7175 (5-day total outage from 2026-10-25): reference 20.0 → 18.0
- MER-6434 (repeated drops, then two zero days): reference 17.0 → **14.0**

By 2026-11-13 MER-6434 is judged against 14 when its pre-episode normal was
17–18. Continued deterioration is progressively masked. The recovery gate works
correctly in the other direction: MER-7175's first normal day after the outage
(24 tx) scores S1 = 0.069, no alert.

---

## 3. S2 — SPIKE_AMOUNT and ATYPICAL_SURGE

**Separation of size from volume — correct, and this is the rebuild's cleanest
win.** `S2_amount` is a robust z of `log(median_amount)` against the merchant's
own trailing median and MAD; `S2_surge` is the count upper tail. The two are
genuinely orthogonal: on a synthetic pure volume surge (40 tx vs reference 10,
unchanged amounts) `S2_amount = 0.0` and `S2_surge > 3`; on a pure amount spike
(10 tx, 5× median amount) `S2_amount > 3` and `S2_surge < 1`. Using
`median_amount` rather than `total_amount` is right: `total = count × size`, so
the original's quantity double-counted the volume signal.

**Robustness to heavy tails — correct at the day level.** Individual transaction
amounts are strongly heavy-tailed (skew 4.84, excess kurtosis 52.2, median 5,926
against a maximum of 600,000). A per-day *median* is the right location
estimator, and a MAD-based scale the right dispersion estimator.

**Confirmed weakness: S2_amount is the only detector with no low-volume
protection.** S1, S2_surge and S4 are all naturally protected — their tails
depend on λ, so a small merchant cannot reach the threshold. S3 is protected by
its denominator *n*. `S2_amount` has no such mechanism, and on a low-volume day
the "median" of 1–4 heavy-tailed amounts is an extremely unstable statistic.
Measured: **7 of 24 S2_amount exceedances occur on days with ≤ 4 transactions**:

| Merchant | Date | Transactions | Median amount | Reference | z | Score |
|---|---|---|---|---|---|---|
| MER-1988 | 2026-09-16 | **2** | 19,320 | 5,800 | 5.42 | 96.77 |
| MER-9151 | 2026-10-21 | 3 | 7,495 | 3,000 | 5.55 | 98.07 |
| MER-1247 | 2026-10-25 | 4 | 136,200 | 28,800 | 6.39 | 97.50 |
| MER-1247 | 2026-10-26 | **2** | 222,900 | 28,800 | 8.42 | 98.54 |
| MER-4458 | 2026-11-01 | 3 | 13,520 | 5,460 | 4.69 | 96.08 |
| MER-6434 | 2026-11-01 | 4 | 17,990 | 8,550 | 4.20 | 96.60 |
| MER-6434 | 2026-11-11 | 4 | 22,010 | 9,070 | 4.68 | 97.23 |

On a 2-transaction day the median is the mean of two values; a single large
legitimate purchase produces an alert. Two of these seven fall on the public
holiday, where low volume is expected — the two weaknesses compound.

The `LOG_AMOUNT_SIGMA_FLOOR = 0.10` is also tight (a 10% move on the log scale),
though sweeping it 0.05 → 0.30 leaves the development confusion matrix unchanged
and moves test alerts only 71 → 68.

**Does it generalize beyond the four known examples?** Unknown, and the
development figure is optimistic. The choice of `median_amount` is derivable from
the signal's definition and the measured tail weight, but the labels **were**
consulted to confirm it (the comparison of `total_amount` / `average_amount` /
`median_amount` against the 4 labelled days is recorded in
`docs/rebuild_analysis.md` §3.6). SPIKE_AMOUNT's 4/4 therefore rests on one
merchant over four consecutive days, with label knowledge in the loop.

**Robust alternatives, not implemented.** A minimum-transaction gate before
`S2_amount` may alert; a Hodges–Lehmann or trimmed-mean location estimator with
an explicit sample-size penalty; or a per-transaction test (is *any* amount
beyond the merchant's own historical upper quantile) which degrades gracefully at
n = 1. Each needs independent evaluation before adoption.

---

## 4. S3 — SPIKE_DECLINED

**Implementation correct.** Beta-Binomial predictive upper tail with a Jeffreys
prior: `α = past_declined + 0.5`, `β = (past_total − past_declined) + 0.5`,
tail summed exactly over `k … n`. Matches `scipy.stats.betabinom.sf` to 3.5 ×
10⁻¹¹.

**Low-volume behaviour — correct by construction.** Today's own
`transaction_count` is the denominator, so no minimum-volume gate is needed. A
synthetic 1-of-2-declined day scores below threshold; the minimum
`transaction_count` among all 39 real exceedances is 6, and the decline share
among exceedances runs 0.125 – 0.833 (median 0.273).

**Zero-decline history handled, with a caveat.** The original's plug-in
proportion test ranked MER-9398 2026-09-11 (2 declines of 11, after 0 of 114) as
the single most extreme decline day in the entire training period — above all six
labelled SPIKE_DECLINED days. The Beta-Binomial fixes that: of 17 rows whose
trailing window contains zero declines, only 2 now exceed the threshold:

| Merchant | Date | Today | Prior history | Statistic |
|---|---|---|---|---|
| MER-9398 | 2026-09-11 | 2 of 11 | 0 of 114 | 2.56 |
| MER-6681 | 2026-11-05 | 2 of 10 | 0 of 244 | 3.28 |

**Caveat.** For these rows the rate estimate is prior-dominated: with 0 of 244,
the Jeffreys posterior mean is ≈ 0.002, so 2 of 10 is extreme *because the prior
says so*, not because data established a low rate. That is defensible — a
spotless merchant suddenly declining 20% is genuinely notable — but the
uncertainty is larger than the statistic implies, and `Beta(0.5, 0.5)` is a
choice, not a measurement. Note MER-6681's hit falls on the network-wide decline
day, where a shared cause is far more likely than a merchant-specific one.

---

## 5. S4 — INTERRUPTION

**Logic.** `P(X = 0 | reference)`, which for a Poisson is `exp(−λ)`, so the
statistic is `0.4343 · λ`. It rises with how busy the merchant normally is, and a
merchant that normally does 2 transactions a day cannot reach the threshold by
going quiet — verified synthetically (λ = 2 scores below the declared level,
λ = 20 well above). This is a genuine improvement on the original's ad-hoc
`50 + 5 × reference` and removes the need for a minimum-activity gate.

**Confirmed weakness: S4 is the only uncalibrated detector.** Region A contains
**zero** zero-activity days, so its statistic is identically 0 there and has no
meaningful quantile. `fit_thresholds` detects this and substitutes a **declared**
significance level of p = 10⁻³ (statistic 3.0), labelling the source
`declared_statistic_degenerate_on_calibration`. The code is honest about it, but
the consequence stands: **its false-alert rate is unknown**, and it governs all
11 zero-activity days in the test period, every one of which is alerted.

**False-positive risk by construction.** Any zero-activity day at a merchant with
λ ≳ 7 exceeds the declared threshold. Nothing distinguishes:

- a technical outage (the intended target);
- a planned closure, holiday or stocktake;
- a merchant with an irregular operating schedule (e.g. closed Sundays).

**Irregular schedules are not modelled at all.** There is no weekday term
anywhere in the rebuild. A merchant genuinely closed one weekday per week would
generate a weekly alert indefinitely. No merchant in this dataset shows that
pattern — all 35 training merchants trade every day — so the risk is latent
rather than realised here, but nothing guards against it.

**Holidays.** See `official_requirements_compliance_audit.md` §5.1. MER-3470's
zero day on 2026-11-01 is alerted at 97.35 with no calendar context.

**What cannot be established without future labels:** whether any of the 11
test-period zero-activity days is a real incident, and therefore what S4's
precision is. The 5-day MER-7175 outage (reference 20, five consecutive zero
days) is the most likely genuine incident on behavioural grounds alone, but that
is an inference, not a measurement.

---

## 6. Isolation Forest (supporting signal)

| Question | Finding |
|---|---|
| Where is it fitted? | `calibration_df[monitoring_state == "monitored"]`, region A only → 1,365 rows |
| Does it see labels? | **No.** Region A has no positives, so the original's label-based exclusion was dropped — removing a label read from the pipeline |
| Does it see test data? | **No** (leakage test T3) |
| Is normalization reliable? | **Improved.** Percentile normalization is gone. It now uses an *absolute* reference quantile (0.6167). Share of rows beyond it: 0.43% in region A (as calibrated), **0.81% across all rows** — i.e. not pinned to a fixed proportion. The original's percentile transform forced ~5% of fitting rows above the alert line by construction |
| Does it silently change alerts? | **No.** `anomaly_score` is the max over the five statistical detectors only; `calibration.py` contains no reference to `if_` |
| Is it duplicative? | Partly. Spearman correlation with the statistical score is **0.402** — moderate, so it carries some independent information |
| Does it add value? | **No alerting value.** At its own alert-budget threshold it would add **0** true positives and **3** false ones in the development window. Among 129 flagged rows across train and test it corroborates only 11 |
| Could it find unseen anomaly types? | **Not demonstrated.** This repository contains no evidence that it detects anything the statistical rules miss |

Keeping it as a published, non-alerting ranking column is the correct call on
this evidence. It should not be promoted without a labelled period in which it
catches something the statistical tests do not.

---

## 7. Confirmed defects

| # | Severity | Defect |
|---|---|---|
| D1 | **Medium** | `compute_detector_statistics` computes the 3-day rolling sum with `groupby(...).transform(rolling)` **without sorting by date**. Correctness depends entirely on the caller's row order. It happens to hold (both merchant-day files are merchant-major with ascending dates within each merchant — verified), and `build_references` sorts internally, but the returned frame is re-ordered to the input's order and `detectors.py` then rolls over it blind. A future re-ordering of the input file, or a date-major export, would silently produce wrong sustained statistics with no error. **No test guards this.** |
| D2 | **Low (reporting only)** | `evaluate.py` §7.2/§7.3 recompute statistics on region subsets, truncating the sustained window at the subset boundary (70 of 280 `s1_window_sum` values differ). The published window-length table understates windows 4–5. Headline metrics unaffected. |
| D3 | **Low** | `test_ref` carries all-`NaN` `is_anomaly` / `anomaly_type` columns inherited from the train/test concat. Never read, never written, but a label-shaped column on a test frame invites future misuse. |
| D4 | **Low** | `evaluate.py` is 864 lines, dominated by one `main()` that interleaves computation with report prose via `add(...)`. Hard to test, and the §7 tables are the only place where a statistic is computed twice by two different code paths — which is how D2 arose. |

No defect was found that affects the shipped predictions.

---

## 8. Overfitting and generalization risks

| Risk | Assessment | Evidence |
|---|---|---|
| Rules fitted to the 7 known episodes | **Low** | No merchant id, category or date literal in any scoring module (static test). Thresholds come from region A, which has zero positives. Labels can be deleted entirely with identical output (T6) |
| Threshold tuned on the development labels | **Low** | α fixed from a stated operational target. Per-type recall is identical for α from 0.02 to 0.003; only precision moves |
| Detector *families* tied to the known anomaly taxonomy | **High** | The four rules correspond one-to-one to the four labelled anomaly families. An anomaly that is not a volume drop, volume surge, amount shift, decline spike or stoppage has no rule to catch it, and the only label-free component is barred from alerting |
| S2_amount quantity chosen with label knowledge | **Medium** | Documented in `rebuild_analysis.md` §3.6; its 4/4 is partly in-sample |
| Dependence on particular merchants | **Medium (data, not model)** | DROP_VOLUME's 8/11 comes from exactly 2 merchants; SPIKE_AMOUNT's 4/4 from 1 merchant on 4 consecutive days |
| Dependence on categories | **Unknown** | 4 of 7 categories contain no labelled positive, so no recall exists for them |
| Sensitivity to reference period | **Medium** | 28 d sits on the edge of the plateau; 21 d costs 2 drop days (§2) |
| Score stability under ordinary noise | **Low risk — good** | Shifting *every* day's count by ±1 changes 3–4 of 1,890 training flags and **0 of 711** test flags |
| Sensitivity to missing history | **Low** | 0 alerts anywhere arise from a `low_confidence` or thin-history row |
| Behaviour on unseen merchants | **Safe but untested** | MER-6060: 0 alerts over 11 rows; no labels, so no performance claim possible |
| Behaviour during network-wide change | **Poor** | 15 simultaneous alerts on 2026-11-05 emitted as independent incidents; 9 on a public holiday |

---

## 9. Software complexity

The reported "1,012 → 2,042 lines" is accurate in total but misattributes where
the growth went:

| | Original | Rebuild | Change |
|---|---|---|---|
| Detector modules (run in production) | 764 | 1,178 | **+54%** |
| Evaluation / report generator | 248 | 864 | **+248%** |
| **Total** | 1,012 | 2,042 | +102% |
| Comment + docstring lines | 239 | 511 | +114% |
| Approximate executable lines | 613 | 1,305 | +113% |

So the production detector grew by about half, not double; the doubling is driven
by `evaluate.py`, which does not run in the prediction path. Roughly a quarter of
all lines are documentation, which is a deliberate and defensible choice given
the brief's requirement to justify every parameter.

**Architecture observations**

- Module boundaries are clean and single-purpose: references → statistics →
  calibration → narrative → output. Each is independently testable and five of
  the seven are.
- `evaluate.py::main()` is the one serious smell (D4): ~700 lines of interleaved
  computation and prose, untested, and the site of D2.
- Two near-duplications: `_nb_cdf`/`_nb_sf` share their dispatch logic, and
  `apply_scores` rebuilds the `pd.to_numeric(...)` coercion three times per
  detector.
- Error handling is thin by design — `build_references` asserts row counts and
  order, `verify_submission` raises rather than writing a bad file. There is no
  handling for a malformed input file; it would fail with a pandas error rather
  than a diagnostic.
- `predict.py` and v2 `predict.py` share a module name; `narrative.py` was
  renamed from `explanations.py` precisely because that collision silently
  resolved to the wrong module when both test files ran together. The `predict`
  collision remains and is worked around in the test file by path-based loading.
- Reproducibility is good: two consecutive runs are byte-identical.

**Proposed simpler structure (not implemented).** Split `evaluate.py` into
`metrics.py` (pure functions, testable), `sensitivity.py` (sweeps, using the
shipped code path only — this removes D2 by construction) and `report.py`
(formatting only); add a `sort_values(["merchant_id","date"])` at the top of
`compute_detector_statistics` plus a test with a shuffled frame (removes D1);
drop the `NaN` label columns from `test_ref` (removes D3).

---

## 10. Proven / promising / unknown

### PROVEN — directly verified from code or reproducible re-computation

- No leakage of test data or test labels into any fitted quantity; six
  perturbation tests pass, including deleting the label columns entirely.
- All fitted quantities derive from region A only; no refit after evaluation.
- The four tail statistics are mathematically correct to floating-point.
- The negative-binomial parameterisation has the intended mean and variance.
- Counts are near-equidispersed (0.56–1.43 per merchant; pooled 1.1679), so a
  count model is appropriate.
- The dispersion factor is immaterial once thresholds are re-derived.
- The sustained window sits on a 3–5 plateau; 3 is its shortest member.
- The reference window 28 d sits on the edge of a plateau; 21 d costs 2 drop days.
- S1 has no scoring ceiling (the original's maximum was 56.7 against a threshold
  of 95, and no row ever reached 95).
- The recovery gate prevents the day activity returns from scoring as a drop.
- S4's threshold is a declared level, not a measured one, because region A has no
  zero-activity day.
- S2_amount separates size from volume; it has no low-volume protection, and 7 of
  24 of its exceedances sit on days with ≤ 4 transactions.
- S3 is denominator-aware and fixes the original's zero-rate pathology (17 such
  rows, 2 still exceeding).
- The Isolation Forest is no longer percentile-normalised, is excluded from
  `anomaly_score`, and would add 0 true positives and 3 false ones if allowed to
  alert.
- Score stability: ±1 transaction on every day flips 0 of 711 test flags.
- Output contract: 711 rows, template order, no nulls, reproducible byte-for-byte.
- No `masked_pan` or card identifier in any output or explanation.
- Baseline contamination is real and quantified (MER-6434 reference 17 → 14).
- No holiday or weekday term exists; 9 of 69 test alerts fall on 2026-11-01.
- No network-level component exists; 15 of 69 fall on 2026-11-05 across all 7
  categories.

### PROMISING — supported by development results, not independently established

- Development precision 0.875, recall 0.903, F1 0.889, AP 0.947, 7/7 episodes.
- DROP_VOLUME 8/11 (from 1/11), SPIKE_AMOUNT 4/4, ATYPICAL_SURGE 4/4.
- Region-A alert rate 1.74% ≈ 0.122 alerts per merchant-week, inside the stated
  0.15 target.
- The claim that recall improved and precision did not: recall intervals do not
  overlap (0.408–0.736 vs 0.751–0.967), precision intervals overlap almost
  entirely.
- That the 2026-11-05 cluster is one shared-cause incident (strong behavioural
  evidence — all 7 categories, six-fold network decline rate — but no ground
  truth).
- That the 2026-11-01 alerts are holiday artefacts rather than real incidents.

### UNKNOWN — cannot be established with available data

- Any out-of-sample performance figure. There is no labelled period that did not
  influence development.
- Precision on the test period; the 69 alerts are unlabelled predictions.
- S4's false-alert rate (uncalibrated by construction).
- Whether the detector finds anomaly types outside the four known families.
- Unseen-merchant performance (one such merchant, no labels).
- Per-category performance for 4 of 7 categories (no labelled positives).
- Whether the Isolation Forest adds value on unseen patterns.
- The true raw-file row counts, independently of the committed provenance record.
- Whether SPIKE_AMOUNT's 4/4 survives on merchants other than MER-1741.
