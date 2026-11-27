# backend/incidents — Innovation team

Groups the detector's flagged merchant-days into incidents (E4) and ranks
them, with status and recovery, into a "what first" queue (E3). Both are
implemented.

## Run

```bash
python backend/incidents/build_incidents.py   # E4, from the repository root
python backend/incidents/build_priorities.py  # E3, after E4
python backend/pipeline.py                     # or the whole pipeline: E4 is stage 4, E3 is stage 5
pytest backend/tests                           # incident tests: test_incident_*.py, test_build_*.py
```

The builder prints a summary per split. On any problem it prints `ERROR: ...`,
exits with code 1 and writes **neither** output file (existing ones are left
exactly as they were). For tests, `--anomalies FILE`, `--processed DIR` and
`--outputs DIR` override the default paths.

## Inputs (read-only)

| File | Columns used |
|---|---|
| `outputs/anomalies.csv` | `merchant_id, date, split, anomaly_score, is_anomaly, signal, anomaly_type, indicator, observed_value, reference_value, reference_method` (model predictions) |
| `data/processed/{train,test}_merchant_day.csv` | `merchant_id, date, merchant_category, history_days, transaction_count, hist_mean_count_28d` |
| `data/processed/clean_{train,test}_transactions.csv` | `merchant_id, date, payment_channel, transaction_status` |

**The training labels are never read.** `clean_train_labels.csv` is not
opened, and only the columns above are loaded from `train_merchant_day.csv`,
so its label columns never enter E4. Files with a `masked_pan` column are
refused.

Before correlating, every input is checked: files exist and are readable,
required columns are present, numeric columns are numeric, dates are valid
`YYYY-MM-DD` days, merchant-day keys are unique, `split` is train/test,
`is_anomaly` is 0/1, scores are 0–100, every flagged row has a signal S1–S5,
and every anomaly row matches a processed merchant-day of the same split.

## Outputs (generated, never edited by hand)

**`outputs/incidents.csv`**, one row per incident:

| Column | Meaning |
|---|---|
| `incident_id` | `INC-001`, `INC-002`, … one sequence across train and test, ordered by start date (shared incidents first on the same day). Same input → same IDs |
| `scope` | `shared` (several merchants) or `merchant` (one merchant) |
| `incident_type` | `CHANNEL_REJECTION`, `CATEGORY_ACTIVITY_LOSS` (shared); `MERCHANT_INTERRUPTION`, `MERCHANT_ACTIVITY_DROP`, `MERCHANT_REJECTION`, `MERCHANT_SURGE`, `MERCHANT_ATYPICAL` (single-merchant) |
| `split` | `train` or `test`. An incident never mixes the two |
| `start_date`, `end_date`, `days` | Daily resolution |
| `merchant_count`, `merchant_ids` | Model-flagged members only, separated by `; ` |
| `channels`, `categories`, `signals` | Separated by `; `. `channels` is the shared channel, or a merchant's channel holding ≥ 50% of its declines; empty otherwise |
| `anomaly_count` | All member rows, supporting S5 rows included |
| `max_anomaly_score` | Highest model `anomaly_score` among the **seed** members only; a supporting S5 row never sets it. It is the strongest model score in the incident, **not** a confidence that the incident is real |
| `evidence_scope` | What the evidence columns describe: `channel_network`, `category` or `merchant` (see below) |
| `evidence_indicator`, `evidence_observed`, `evidence_reference` | The main evidence, with the meaning given by `evidence_scope` |
| `reference_method` | How `evidence_reference` was obtained (see below) |
| `evidence_zscore` | Only for `channel_network`: z-score of the day's channel rejection rate against its previous 28 days. Empty otherwise |
| `affected_merchants_on_channel` | Only for channel incidents: merchants with **at least one declined transaction on that channel** on the incident date(s). It does **not** mean they were all flagged by the model, nor that they are proven to be affected by the same incident (on a normal day a few merchants have a decline on any channel). `0` for other incidents |
| `low_history` | `1` if any member (seed or supporting) had fewer than 7 days of history |
| `grouping_reason` | Plain-language evidence. Shared incidents are "possible shared incidents"; the text never claims a root cause or same-moment timing |

**Evidence by scope:**

| `evidence_scope` | Incident types | `evidence_observed` | `evidence_reference` | `reference_method` |
|---|---|---|---|---|
| `channel_network` | `CHANNEL_REJECTION` | That channel's rejection rate across **all merchants** on the peak day (fraction) | The channel's pooled rejection rate over the previous 28 calendar days | `channel_previous_28_days` |
| `category` | `CATEGORY_ACTIVITY_LOSS` | The category's transactions on the peak day | Sum of its merchants' `hist_mean_count_28d` (past days only) | `sum_of_merchant_28d_baselines` |
| `merchant` | every `MERCHANT_*` type | The highest-scoring seed row's `observed_value` from `anomalies.csv` | That row's `reference_value` | S1–S4 seed: that row's `reference_method`, as written by the detector (e.g. `merchant_28d_history`, `merchant_expanding_history`, `category_fallback`, `hist_rejection_rate_28d`). S5 seed: see below |

Units follow `evidence_indicator` (counts, amounts or rates as fractions).

**S5-only (`MERCHANT_ATYPICAL`) incidents.** The S5 detection comes from a
multivariate Isolation Forest comparison, and `evidence_indicator` is only a
representative display metric chosen by the detector (`transaction_count`);
it is **not necessarily the feature responsible for the S5 detection**. On S5
rows the detector writes `reference_method = multivariate_isolation_forest`,
which names the detection method, not how the displayed reference was
obtained, and it does not export the reference's source. E4 therefore
reports:

- `merchant_28d_history` when the displayed `transaction_count` reference
  equals that merchant-day's own `hist_mean_count_28d` (to 4 decimals), i.e.
  the merchant's mean over the previous 28 days;
- `s5_display_metric_reference` otherwise: the value is the detector's
  display reference, and its exact source cannot be established from the
  exported data.

`multivariate_isolation_forest` never appears in `incidents.csv`; the
output check refuses it. The reference value itself is copied unchanged.

**Descriptions** of single-merchant incidents state the number of S1–S4 seed
days, the number of attached S5 supporting days, the total calendar span
(`days`), and the highest-scoring seed day with its value and reference. For
rejection incidents with a dominant channel, they give the actual counts, e.g.
"2 of 3 declined payments (67%) were on E-commerce".

**`outputs/incident_members.csv`**: `incident_id, merchant_id, date, signal,
anomaly_score, role`. Each model-flagged merchant-day appears at most once.
`role` is `seed` (the rows that define the incident) or `supporting` (an S5
day attached to the same merchant's S1–S4 episode).

The priority, status, suggested action and owner belong to E3 and are in a
separate file, `outputs/incident_priority.csv` (see "Prioritization (E3)" below).

## Rules (E4)

Code: `evidence.py` (aggregates), `correlation.py` (grouping),
`build_incidents.py` (loading, validation, writing).

- Only rows with `is_anomaly = 1` are used. S1–S4 rows can start incidents;
  **S5 can never start a shared incident**.
- Signal families: volume loss {S1, S4}, surge {S2}, rejection {S3}. Only the
  same family is linked.
- **R1 shared channel rejection** (per day): ≥ 3 S3 merchants with declines on
  one channel, ≥ 50% of their declines on it, and that channel's rejection
  rate across all merchants at z ≥ 4 against its own previous 28 days
  (computed from the clean transactions). Never the `Unknown` channel.
- **R2 shared category activity loss** (per day): ≥ 3 S1/S4 merchants in one
  category, the category's volume ≥ 30% below expected, and ≥ 15 points worse
  than the whole network. A network-wide dip is not grouped. Several
  merchants dropping on the same day is not enough on its own.
- R1/R2 merge consecutive days of the same channel or category.
- **R3 single-merchant episodes**: remaining S1–S4 rows of one merchant, same
  family, on consecutive days. A normal day is never bridged.
- **R4 S5 rows**: excluded with fewer than 7 days of history; otherwise
  attached as `supporting` to the same merchant's R3 episode if on the day
  before or after it; otherwise a `MERCHANT_ATYPICAL` incident (consecutive
  S5 days form one incident, its rows have `role = seed`).
- Members are model-flagged rows only; other merchants showing the pattern
  are evidence (`affected_merchants_on_channel`), never members.
- No merchant ID or date is written into any rule.

All thresholds are fields of `CorrelationConfig` in `correlation.py`. They are
**provisional**, chosen by inspecting the training period only, and recorded
as such in `docs/decision_log.md` (D-020 to D-024; thresholds in D-022). The
output contract is `docs/contracts.md` §4 and §4b.

## Limitations

- The data is daily: incidents show events on the same day, not at the same
  moment, and they never establish a root cause.
- Only events the detector flagged can start an incident. A shared problem
  the model misses entirely (e.g. drops it does not flag) is not found.
- Members are only the flagged merchants. On a channel incident,
  `affected_merchants_on_channel` counts merchants with a decline on that
  channel; it is context, not proof that each of them was affected.
- `max_anomaly_score` is often 100 (the detector's score saturates), so it
  separates incidents poorly at the top; it is not an incident confidence.
- `channels` is empty for single-merchant interruptions, drops and surges.
- Incidents are cut at the train/test boundary, even if a real event
  continued across it.
- If a run fails, older output files stay in place; rerun after fixing the input.

## Prioritization (E3)

Code: `prioritization.py` (status, components, ranking, owner, action,
reasons: small pure functions) and `build_priorities.py` (loading,
validation, writing). Contract: `docs/contracts.md` §4c. Decisions: D-025
to D-029. **All weights, bases and thresholds are provisional** (fields of
`PrioritizationConfig`), not official SATIM rules.

**Inputs (read-only):** `outputs/incidents.csv`, `outputs/incident_members.csv`
(E4, never modified), the model's daily flags in `outputs/anomalies.csv`,
the processed merchant-day files (indicator and `hist_*` reference columns
only) and the clean transactions (channel rejection). The training labels
and card data are never read. On any invalid input or result the builder
prints `ERROR: ...`, exits with code 1 and writes nothing. Options for tests:
`--inputs DIR`, `--processed DIR`, `--outputs DIR`.

**Output:** `outputs/incident_priority.csv`, one row per incident, joined on
`incident_id`.

**How it works**

1. **Status** as of the last date of the incident's own split (train and test
   are judged separately; later data is never used). Last member day on that
   date: `detected` (started that day) or `active`. Otherwise each later day
   is compared with the reference **frozen at the incident's start**: volume
   ≥ 80% of the frozen mean, rejection ≤ frozen rate + 5 points, channel
   z-score < 2 against the frozen channel rate, surge ≤ 150% of the frozen
   mean, S5-only: no longer flagged. Two consecutive normal days: `resolved`;
   one or more: `recovering`; none: `active`. No frozen reference (e.g. a new
   merchant): `recovering`, "Recovery cannot be verified". A missing model
   flag alone never counts as recovery for a volume incident.
2. **Estimated affected transactions** against the frozen reference over the
   seed days (shortfall, excess declines, the channel's excess declines
   counted once across all its merchants, excess transactions, absolute
   deviation for S5). Approximations, never financial losses.
3. **Components (0–100):** impact = type base (rejection and interruption 50,
   drop 40, surge 25, atypical 10; a stand-in until B1) + up to 30 for the
   estimate + up to 20 for breadth. Urgency from status (open 100,
   recovering 60, resolved 20). Confidence from the incident's evidence
   (z-score or relative deviation, extra seed days, S5 cap, low history),
   **never from the model's `anomaly_score`**. Actionability by type.
4. **Priority** = 0.40 × impact + 0.25 × urgency + 0.20 × confidence + 0.15 ×
   actionability. Strict rank 1..n within each split; ties: urgency, impact,
   `incident_id`.
5. **Owner and action:** `Technical operations (channel / gateway)`,
   `Merchant support` or `Network monitoring analyst`, by type. These are
   unconfirmed descriptive roles, not SATIM job titles. The action is a first
   check, never a root cause. No automatic escalation.

**Limitations:** daily data only; statuses describe the last day of each
split, not the present; thresholds and weights are not validated against
confirmed incidents; impact bases stand in for B1, roles for B2; an
incident on the last day of a split has no later data, so it can only be
`detected` or `active`.
