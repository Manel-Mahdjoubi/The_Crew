# Generalization risks and deployment plan

**Audited commit:** `a8b95b3`. Nothing in this document has been implemented.
Every item is a proposal for review, with the evidence behind it and the
trade-off it carries.

Companion documents: `official_requirements_compliance_audit.md` (compliance and
leakage), `final_model_audit.md` (statistics and software),
`test_alert_investigation.md` (the 69 alerts).

---

## 1. The one risk that dominates all others

**No labelled period exists that did not influence development.** All 31
positives sit in 2026-10-17 … 2026-10-24; that window set the original's
threshold by F1 maximisation, and the rebuild's Phase 1 inspected those same
episodes to diagnose why S1 failed. The 711 test merchant-days have no labels at
all.

Therefore: **the detector's generalization cannot be established, and no number
in any document in this repository is an out-of-sample estimate.** Everything
below is risk management under that constraint, not a path around it.

A second constraint compounds it: the 31 positives are not 31 independent
observations. They are **7 episodes at 7 merchants over 8 days**. At episode
level the sample size is 7, and a 95% interval on 7-of-7 detected runs down to
0.65. Per-type claims rest on one or two episodes each — DROP_VOLUME's 8/11 comes
from two merchants, SPIKE_AMOUNT's 4/4 from one merchant on four consecutive days.

---

## 2. Generalization risks, ranked by expected impact

| # | Risk | Severity | Evidence | Addressed by |
|---|---|---|---|---|
| G1 | **No calendar awareness.** Holidays and weekday patterns are invisible to the detector | **High — realised** | 9 of 69 test alerts fall on 2026-11-01, where network volume is 60% of median; Fri/Sat run 18% above midweek | §4.1 |
| G2 | **No network-level awareness.** Simultaneous multi-merchant events are emitted as independent incidents | **High — realised** | 15 of 69 alerts on 2026-11-05, all 7 categories, six-fold network decline rate | §4.2 |
| G3 | **Detector families are tied to the known anomaly taxonomy.** Four rules ↔ four labelled families; the only label-free component cannot alert | **High — structural** | §5 | §4.6 |
| G4 | **S4 is uncalibrated.** No zero-activity day exists in region A, so its false-alert rate is unknown | **Medium–High** | threshold source is literally `declared_statistic_degenerate_on_calibration` | §4.3 |
| G5 | **S2_amount has no low-volume protection** | **Medium** | 7 of 24 exceedances on days with ≤ 4 transactions, two of them on a 2-transaction day | §4.4 |
| G6 | **Baseline contamination.** A sustained episode erodes the reference it is judged against | **Medium** | MER-6434 reference 17 → 14 across the test period; MER-7175 20 → 18 | §4.5 |
| G7 | **New merchants cannot alert at all** for their first 7 days | **Medium** | by design; 0 alerts on MER-6060's 11 rows, 0 from any thin-history row | §4.7 |
| G8 | **Row-order dependency** in the sustained window (defect D1) | **Medium — latent** | `compute_detector_statistics` rolls without sorting by date; holds today, nothing guards it | §4.8 |
| G9 | **Reference window sits on a plateau edge.** 28 d never swept before this audit; 21 d costs 2 drop days | **Low–Medium** | §2 of the model audit | §4.9 |
| G10 | **Irregular merchant schedules unmodelled.** A merchant closed one weekday a week would alert weekly, forever | **Low here, high elsewhere** | all 35 training merchants trade daily, so latent in this dataset | §4.1 |
| G11 | SPIKE_AMOUNT's quantity was chosen with label knowledge | **Low–Medium** | documented in `rebuild_analysis.md` §3.6 | §6 |

Risks explicitly assessed as **low**, with evidence:

- *Fitting to the seven known episodes.* No merchant id, category or date literal
  in any scoring module; thresholds come from a region with zero positives; the
  pipeline produces identical output with the label columns deleted.
- *Threshold tuned on development labels.* Per-type recall identical for α from
  0.02 to 0.003; only precision moves.
- *Score instability under ordinary noise.* Shifting every day's count by ±1
  flips 3–4 of 1,890 training flags and **0 of 711** test flags.
- *Sensitivity to missing history.* Zero alerts anywhere arise from a
  `low_confidence` or thin-history row.

---

## 3. Unseen operational scenarios the detector has not met

| Scenario | Expected behaviour on current evidence |
|---|---|
| Public holiday | **Mass false alerts.** Demonstrated on 2026-11-01 |
| Network/gateway incident | **One incident reported as N merchant incidents.** Demonstrated on 2026-11-05 |
| Ramadan or another sustained multi-week shift in trading | **Alerts at onset, then silence.** The 28-day median absorbs the new level within roughly two weeks, so the detector would flag the transition and then go blind to it — and would flag the return to normal as a surge |
| A merchant that closes one weekday each week | **A weekly alert indefinitely.** No weekday term exists |
| Merchant onboarding ramp-up | **Safe.** `low_confidence` cannot alert; verified on MER-6060 |
| Permanent merchant closure | **Alerts for roughly 28 days, then stops** as the reference decays toward zero |
| A new anomaly type (e.g. refund abuse, channel shift, card-testing patterns) | **Likely missed.** No rule covers it; the Isolation Forest is barred from alerting and in testing would have added 0 true positives |
| Network-wide volume growth or a seasonal peak | **Possible mass surge alerts**, same mechanism as the holiday but inverted |

---

## 4. Proposed corrections, with trade-offs

Each item states the problem, the proposal, the expected benefit, the expected
cost, and how it must be evaluated. **None is implemented.** None should be
adopted on the basis of its effect on the October development window.

### 4.1 Calendar context — highest priority (addresses G1, G10)

*Problem.* No holiday or weekday term. 9 of 69 test alerts are holiday artefacts.

*Proposal.* Two separate mechanisms, deliberately not one:

1. **A weekday term in the reference.** Replace the flat 28-day median with a
   same-weekday median (4 observations) blended toward the all-day median, or add
   a multiplicative day-of-week factor estimated per merchant on region A. This
   corrects the measured 18% Friday/Saturday elevation.
2. **Holidays as context, never as suppression.** Carry an `is_public_holiday`
   flag and a `calendar_context` field through to the output and the explanation.
   Do **not** damp the score as the original did with `HOLIDAY_DAMPING = 0.5`: a
   genuine outage on a holiday is still an outage. Instead, group same-day
   holiday alerts into a single network-level item for triage (§4.2) and let the
   operator see the context.

*Benefit.* Removes a demonstrated mass-false-alert mode; makes the alert a
statement an operator can act on.

*Cost and risk.* A same-weekday reference uses ~4 observations instead of ~28, so
its variance roughly doubles — this will cost sensitivity and must be measured,
not assumed. Holiday suppression of any kind risks masking a real incident; that
is why the proposal is context plus grouping, not damping.

*Calendar source.* The repository currently hard-codes `{"2026-11-01"}` in
`features.py` with the reasoning documented in lines 36–44: it is the only
fixed-Gregorian Algerian national holiday inside 2026-09-01 … 2026-11-13, and
movable Islamic (lunar) holidays are excluded because no verified lunar calendar
for the dataset's year was available. **That reasoning is sound but a hard-coded
set is not a deployment solution.** A production system needs the official
Algerian public-holiday calendar, including the movable Islamic dates, from an
authoritative published source, loaded as data rather than code, with its
publication date and coverage recorded. No external source was consulted for
this audit and none is cited; the 2026-11-01 finding rests on the fixed Gregorian
date and is corroborated by the measured 40% volume reduction.

*Evaluation.* Independently, on a future period containing at least one holiday
with operator-confirmed outcomes. Specifically **not** by checking whether it
improves October metrics — October contains no holiday.

### 4.2 Network-level monitoring as a separate layer (addresses G2)

*Problem.* No cross-merchant awareness. 15 simultaneous alerts, one likely cause.

*Proposal.* A layer that runs **after** merchant-level scoring and does not
modify merchant scores:

- compute network-level daily aggregates (decline rate, total volume, share of
  merchants deviating) with the same past-only discipline and the same
  alert-budget calibration on region A;
- when the network aggregate itself breaches its budget, emit **one**
  network-level incident and attach the contributing merchant alerts to it
  instead of listing them separately;
- flag the contributing merchant-days so they can be excluded from, or
  down-weighted in, future reference windows — which also mitigates G6;
- keep merchant-specific and network-wide signals distinct in the output so an
  operator can tell which they are looking at.

*Benefit.* Collapses the queue from 69 alerts to roughly 21 incidents on this
test period. Prevents a network incident contaminating 15 merchants' baselines.

*Cost and risk.* A merchant with a genuine, independent problem on the same day
as a network event could be absorbed into the group and overlooked. The grouping
must therefore be presentational — attach, never discard — and the merchant-level
alert must remain individually visible. Simultaneity is evidence of a shared
cause, not proof: two of the fifteen 2026-11-05 alerts are volume drops that are
plausibly unrelated.

*Evaluation.* Count incidents against operator-confirmed incident records, not
merchant-days. Requires the labelled data in §5.

### 4.3 Calibrate S4, or state its limit (addresses G4)

*Problem.* Region A has no zero-activity day, so S4's threshold is a declared
p = 10⁻³ and its false-alert rate is unknown. It governs all 11 zero-activity
test days.

*Proposal.* Three options, in order of preference:

1. Collect operator outcomes for zero-activity alerts over a monitoring period
   and calibrate from them (the only route to a real false-alert rate).
2. Until then, treat zero-activity alerts as a **separate queue** with its own
   reported confidence, rather than mixing them with calibrated detectors at
   comparable scores. An operator currently cannot tell that a 99.5 from S4 is
   less trustworthy than a 96.0 from S1.
3. Distinguish "expected closure" from "unexpected silence" using the weekday
   and holiday context of §4.1 before alerting.

*Benefit.* Honest confidence reporting; a path to a measured rate.

*Cost.* Option 2 is presentational only and changes no detection. Option 3 risks
suppressing a real outage that happens to fall on a closure day.

*Evaluation.* Operator confirmation rate on zero-activity alerts, tracked
separately from the rest.

### 4.4 A minimum-volume guard for S2_amount (addresses G5)

*Problem.* S2_amount is the only detector with no low-volume protection. On a
2-transaction day the "median" amount is the mean of two heavy-tailed values; 7
of 24 exceedances sit on days with ≤ 4 transactions.

*Proposal.* Options, to be compared rather than assumed:

- a minimum transaction count before S2_amount may alert (mirrors the natural
  protection the other four rules get from λ or *n*);
- an explicit sample-size penalty in the scale, so the statistic shrinks toward
  zero as *n* falls;
- a per-transaction formulation — is any single amount beyond the merchant's own
  historical upper quantile — which degrades gracefully at *n* = 1 instead of
  becoming unstable.

*Benefit.* Removes a known instability on exactly the days (holidays, quiet
periods) when it fires most.

*Cost.* A genuine amount anomaly at a low-volume merchant becomes undetectable.
Given that per-transaction amounts are heavy-tailed, that may be the right
trade — but it must be measured.

*Evaluation.* On independent labelled data. **Not** against the single
SPIKE_AMOUNT episode, which involves one merchant at 14–25 transactions a day and
so cannot discriminate between these options.

### 4.5 Reference contamination (addresses G6)

*Problem.* MER-6434's reference falls 17 → 14 across 20 days of repeated drops,
progressively masking further deterioration.

*Proposal.* Exclude days already alerted (or confirmed as incidents) from
subsequent reference windows, with an explicit cap on how many days may be
excluded before the merchant is moved to `low_confidence`. The §4.2 network flag
feeds the same mechanism.

*Benefit.* An ongoing incident stops hiding itself.

*Cost and risk.* This makes the reference depend on the detector's own past
output — a feedback loop that can entrench an error, and which makes the system
harder to reason about and to reproduce. A lagged reference window was already
tried in development and **rejected** because it performed worse (3 of 11 drop
days above the normal maximum instead of 4, at the cost of 105 scorable rows).
That result should temper expectations here.

*Evaluation.* Specifically on long episodes, measuring days-caught within an
episode rather than episode recall.

### 4.6 A label-free novelty channel (addresses G3)

*Problem.* The four rules cover exactly the four known anomaly families. An
anomaly of a new kind has no rule, and the Isolation Forest — the only general
component — is barred from alerting because it would add 0 true positives and 3
false ones on the development window.

*Proposal.* Keep it barred from the primary queue, and instead expose it as a
**low-priority review stream**: the top *k* rows per week by `if_tail_ratio` that
no statistical rule flagged, presented explicitly as "unusual, no rule matched,
unverified". Collect operator outcomes on that stream. If it earns its place over
a monitoring period, promote it with evidence; if it does not, drop it.

*Benefit.* The only honest route to detecting unseen anomaly families, and it
generates the very labels needed to judge whether it works.

*Cost.* Operator time spent on a stream with no demonstrated precision.
Correlation with the statistical score is 0.402, so it is partly redundant.

*Evaluation.* Confirmation rate on the review stream, measured separately and
never folded into the primary metrics.

### 4.7 New-merchant coverage (addresses G7)

*Problem.* `low_confidence` rows never alert, so a genuine interruption in a
merchant's first week raises nothing.

*Review of the existing fallback hierarchy.* The implemented chain is
merchant-own (≥ 7 days) → category (≥ 7 prior same-category merchant-days) →
nothing. Audit findings:

- The hierarchy is correctly leak-free: per-date expanding, never period-wide.
- The **network-level** tier named in the brief is **not implemented**. Only
  merchant and category tiers exist.
- The restriction was added during Phase 7 for a sound reason that the audit
  confirms: with alerting enabled, 7 of 210 `low_confidence` rows fired —
  including a merchant with 24 transactions against a category median of 12 on
  its second day. That is a merchant larger than its peers, not an anomaly. The
  sample dispersion from 4–5 prior rows *understated* the between-merchant
  spread, making the test anti-conservative exactly where caution was needed.
- New merchants are **not** incorrectly classified as normal: `not_monitored`
  rows carry `anomaly_score = 0.0` with the state recorded, and the output
  distinguishes "not assessed" from "assessed and normal".

*Proposal.* Do **not** simply re-enable alerting. Instead, narrow the gap where
it can be done without the size-confounding problem:

- **S4 only, on a relative basis.** A merchant that transacted on each of its
  first 5 days and then records zero is anomalous *relative to its own short
  history*, independent of how it compares with peers. This avoids the
  category-size confound entirely because it never compares across merchants.
- Keep S1/S2 barred until the merchant has its own reference, since those are
  level comparisons and are exactly what failed.
- Report `low_confidence` alerts in a separate stream with their state visible.

*Benefit.* Closes the most operationally serious part of the gap — a new merchant
going dark — without reintroducing the failure mode.

*Cost.* A new merchant with 2–3 days of history has almost no basis even for a
relative test; a minimum (perhaps 5 own days) is needed, which leaves a residual
gap. The trade-off is explicit: the current setting accepts **missed anomalies at
new merchants** to avoid **false alerts driven by merchant size**. Given that 0
of 711 test rows and 0 of 1,890 training rows produced a thin-history alert,
and that the one unseen merchant behaved unremarkably, the current conservative
setting is defensible as a starting position.

*Evaluation.* Requires labelled new-merchant onboarding periods — none exist. See
§5.

### 4.8 Remove the row-order dependency (addresses G8, defect D1)

*Problem.* `compute_detector_statistics` computes the 3-day rolling sum with
`groupby(...).transform(rolling)` without sorting by date. Correctness depends on
the caller's row order. It holds today — both merchant-day files are
merchant-major with ascending dates — but a date-major export would silently
produce wrong sustained statistics with no error, and no test guards it.

*Proposal.* Sort by `["merchant_id", "date"]` at the top of the function (or
assert the ordering), and add a regression test that shuffles the input frame and
asserts identical statistics.

*Benefit.* Removes a silent-wrong-answer failure mode. **This is the cheapest and
least risky item in this document.**

*Cost.* Negligible. Output is unchanged on the current input, which can be
verified byte-for-byte.

### 4.9 Document and re-sweep the reference window (addresses G9)

*Problem.* 28 days was inherited from the shared pipeline and never swept. This
audit finds it sits at the **edge** of a plateau: 14 d → 5/11 drop days, 21 d →
6/11, 28/35/42 d → 8/11.

*Proposal.* Record the sweep and the rationale. Consider 35 days, which is inside
the plateau rather than at its edge, after checking the cost in detection delay
and in `not_monitored` rows.

*Cost.* A longer window increases contamination exposure (G6) and slows
adaptation to genuine level changes.

*Evaluation.* Independent data. Do not re-pick it on the October window.

### 4.10 Software simplification (defects D2–D4)

Proposed, not implemented, and explicitly **not** to be done by deleting
safeguards:

- Split `evaluate.py` (864 lines, one `main()`) into `metrics.py` (pure,
  testable), `sensitivity.py` and `report.py`. The sensitivity sweeps must call
  the **shipped code path** — the current ones recompute statistics on truncated
  region subsets, which is how defect D2 arose (70 of 280 `s1_window_sum` values
  differ from the shipped values).
- Drop the all-`NaN` `is_anomaly` / `anomaly_type` columns from `test_ref` (D3).
- Rename v2's `predict.py` to remove the remaining module-name collision with the
  original package's `predict.py`, currently worked around by path-based loading
  in the test file.

Note the reported "1,012 → 2,042 lines" misattributes the growth: the production
detector grew 764 → 1,178 lines (+54%), while the report generator grew 248 → 864
(+248%). About a quarter of all lines are documentation. The production code is
not the complexity problem; `evaluate.py` is.

---

## 5. Additional labelled data required

Ordered by value per unit of effort.

| Priority | What is needed | Why | Minimum useful quantity |
|---|---|---|---|
| 1 | **Operator outcomes for the 69 existing test alerts** | Cheapest ground truth available; immediately resolves whether the 9.7% alert rate is signal or over-alerting | All 69, or at minimum the 35 in the two network-wide dates and four zero-activity runs |
| 2 | **Labels for a future period containing at least one public holiday** | The only way to evaluate §4.1; October contains no holiday | ≥ 4 weeks spanning one holiday |
| 3 | **Confirmed network-incident records with dates** | Required to evaluate §4.2 at incident level rather than merchant-day level | Any; even 2–3 confirmed events |
| 4 | **More DROP_VOLUME and SPIKE_AMOUNT episodes at other merchants** | Both currently rest on 1–2 merchants; SPIKE_AMOUNT on one | ≥ 5 further episodes per type |
| 5 | **Zero-activity days with known cause** (outage / closure / holiday) | The only route to calibrating S4 | ≥ 10 with causes |
| 6 | **Labelled onboarding periods for new merchants** | Required to evaluate §4.7; currently one unseen merchant, no labels | ≥ 3 merchants' first 30 days |
| 7 | **Anomalies outside the four known families**, if any exist | The only way to test G3 and §4.6 | any |

**Rough sufficiency target.** To estimate episode-level recall to within roughly
±0.15 at 95% confidence needs on the order of 40 independent episodes. The
project currently has 7. That is the gap, and no amount of re-analysis of the
existing window closes it.

---

## 6. Independent chronological evaluation protocol

Designed to be runnable once future labelled data exists. The existing
`docs/evaluation_protocol.md` governs development; this governs *evaluation*.

**Step 1 — freeze.** Tag the exact commit, record the five thresholds, φ, and
all window parameters in the tag message. Compute a checksum of
`outputs/v2/anomalies.csv`. **No parameter may change after this point**, and the
frozen artefact is what is evaluated.

**Step 2 — hold labels back.** The future period's labels go to a holder who is
not developing the model, and are not opened until Step 5. Nobody who touches the
detector sees them.

**Step 3 — score forward only.** For each day *d* in the evaluation period, score
using only merchant-days < *d* for references (exactly as production would). The
existing leakage tests T1–T3 should be re-run against the new period as a
precondition, so forward-only scoring is demonstrated rather than assumed.

**Step 4 — no refit.** References update with new data as production does;
**thresholds, φ and the Isolation Forest stay frozen at their region-A values**.
Re-deriving any of them on the evaluation period voids the evaluation.

**Step 5 — open labels once and report.** Compute, in one pass, with no
opportunity to adjust and retry:

- confusion matrix, precision, recall, F1, average precision;
- **episode-level** recall and precision, with episodes defined *before* seeing
  the labels (the definition is itself a modelling choice and must be frozen);
- detection delay per episode;
- false alerts per merchant-week;
- all of the above split by **known vs unseen merchants** and by **merchant
  category**;
- monitoring-state distribution;
- Wilson intervals on every proportion, plus an explicit statement of the episode
  count, since with few episodes the interval on episode recall will be wide.

**Step 6 — one shot.** If the result is unsatisfactory, the detector may be
changed — but the next evaluation needs a *different* future period. The period
just used becomes development data permanently. This is the rule that makes the
whole protocol work, and it is the one most likely to be violated under time
pressure.

**Collecting operational alert reviews without contaminating the evaluation.**
Operator feedback is the project's main source of future labels, and it is easy
to contaminate:

- Reviews feed a **separate** outcome log keyed by merchant-day, with the
  reviewer's verdict, their confidence, and the cause where known.
- Reviewers see the alert and the merchant's own history. They must **not** see
  the model's score, its reported type, or whether other merchants alerted the
  same day — all three bias the verdict toward the model's own view.
- Because operators only review what the detector flagged, the log supports
  **precision** but **not recall**. Recall needs separately sampled
  merchant-days, including unflagged ones. Sample a fixed number of random
  unflagged merchant-days per week for blind review, or recall will be
  permanently unmeasurable.
- The outcome log is development data by default. Only a period explicitly ring-
  fenced in advance under Steps 1–6 counts as an independent evaluation.

---

## 7. Prioritized plan

| Rank | Item | Effort | Risk of doing it | Risk of not doing it | Needed before next evaluation? |
|---|---|---|---|---|---|
| 1 | §4.8 Remove row-order dependency | Trivial | ~none; output verifiably unchanged | Silent wrong answers on any re-ordered input | **Yes** |
| 2 | §5.1 Collect operator outcomes for the 69 alerts | Low (operator time) | none | The 9.7% rate stays uninterpretable | **Yes** |
| 3 | §4.1 Calendar context | Medium | Weekday reference doubles variance; must be measured | A demonstrated mass-false-alert mode stays open | **Yes** |
| 4 | §4.2 Network-level layer | Medium–High | Could mask a merchant-specific issue inside a group | Incident count inflated ~2×; baselines contaminated | Strongly advised |
| 5 | §4.3 Separate S4 queue + confidence | Low | Presentational only | Uncalibrated alerts indistinguishable from calibrated ones | Advised |
| 6 | §4.4 S2_amount volume guard | Low–Medium | Loses amount anomalies at small merchants | Unstable alerts on exactly the quiet days | Advised |
| 7 | §4.10 Split `evaluate.py`; fix D2 | Medium | none to the detector | Sensitivity analyses keep diverging from the shipped path | No, but before the next report |
| 8 | §4.9 Document/re-sweep reference window | Low | none | An unjustified parameter at a plateau edge | No |
| 9 | §4.7 Narrow the new-merchant gap (S4-only, relative) | Medium | Could reintroduce the size-confound if done carelessly | New merchants going dark raise nothing | No — needs data first |
| 10 | §4.6 Novelty review stream | Medium | Operator time on an unproven stream | No route to unseen anomaly families | No — needs data first |
| 11 | §4.5 Contamination handling | High | Feedback loop; a similar idea already failed in development | Long episodes progressively hide themselves | No |

Items 9–11 are deliberately ranked last: each needs labelled data that does not
yet exist, and implementing them now would mean tuning against the October window
— the thing this project has repeatedly and correctly refused to do.

---

## 8. Deployment readiness

**Not ready for autonomous production use. Suitable for a supervised,
instrumented pilot.**

| Dimension | Assessment |
|---|---|
| Correctness of implementation | **Good.** All four tail statistics verified exactly; outputs reproducible byte-for-byte; contract fully satisfied |
| Data compliance and leakage | **Good.** 6 of 6 perturbation tests pass, including deleting the label columns |
| Privacy | **Good** in everything implemented; API and dashboard not implemented, so unaudited |
| Statistical justification | **Good** for S1, S2-count, S3; **gaps** in S2_amount (low volume) and S4 (uncalibrated) |
| Known-scenario performance | **Promising but in-sample only** |
| Unseen-scenario performance | **Unknown.** Two scenarios already observed to fail (holiday, network event) |
| Operational output quality | **Needs work.** ~2× incident inflation, no grouping, uncalibrated and calibrated alerts shown at comparable scores |
| Independent validation | **None exists** |

**Recommended posture.** Freeze the current detector and run it in shadow mode
alongside existing processes: produce alerts, route them to operators for review,
collect outcomes per §6 — and do not let it drive action unsupervised. That
simultaneously generates the labels the project needs and bounds the cost of the
two known failure modes.

Before that pilot, the only change this audit considers **necessary** is §4.8
(the row-order dependency), because it is a silent-wrong-answer risk that costs
almost nothing to remove. §4.1 and §4.2 are necessary before the output is used
to drive operator workload at scale, since together they account for 24 of 69
alerts and roughly half the incident inflation — but they are substantial changes
and must be evaluated independently, not tuned on October.
