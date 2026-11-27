# Decision Log

Each entry records a real decision: the problem, options considered, the
choice, the evidence behind it, and what new evidence would change it.
Timestamps are when the decision was written down; the Git commit that
introduced each entry is the authoritative timestamp.

All numbers come from the official files in `data/`
(`X_train_transactions.csv`, `y_train_labels.csv`,
`X_test_transactions.csv`, `y_pred_template.csv`).

---

## Data findings (exploration, 2026-11-26)

These are observations, not decisions. Decisions below refer to them.

| ID | Finding |
|----|---------|
| F-01 | Train: 24,582 transactions, 35 merchants, 2026-09-01 → 2026-10-24 (54 days). Test: 8,790 transactions, 36 merchants, 2026-10-25 → 2026-11-13 (20 days). Train and test periods are contiguous. |
| F-02 | Every transaction has the 7 specified columns. `transaction_date` always uses `YYYY-MM-DD HH:MM:SS`; all values parse. |
| F-03 | Exact duplicate rows (all 7 columns identical): 153 in train, 58 in test, always in pairs. |
| F-04 | `amount`: missing 44 (train) / 22 (test); zero 32 / 11; negative 35 / 8. Negative amounts are almost all `Accepted` (33 of 35 in train); every `Refunded` row has a positive amount, so negatives are **not** refunds. Max train amount is exactly 600,000.00. |
| F-05 | `payment_channel` missing: 195 (train) / 71 (test). Five channels otherwise. |
| F-06 | `merchant_category` missing: 475 (train) / 192 (test). Each merchant has exactly one category in all non-missing rows. |
| F-07 | Statuses: Accepted, Declined, Cancelled, Refunded (no others). |
| F-08 | Labels: 1,890 rows = 35 merchants × 54 days, no gaps or duplicates. 31 anomalies (1.64%) in 7 episodes on 7 merchants, **all between 2026-10-17 and 2026-10-24**. Types: DROP_VOLUME 11, INTERRUPTION 6, SPIKE_DECLINED 6, ATYPICAL_SURGE 4, SPIKE_AMOUNT 4. |
| F-09 | 7 labelled merchant-days have zero transactions (6 INTERRUPTION, 1 DROP_VOLUME). A plain group-by on transactions would drop them. |
| F-10 | Merchants average ~13 transactions/day (range 7.7–19.4), so daily rates are noisy: 13 normal-labelled days have a declined rate above 20% from only 1–4 declined payments. |
| F-11 | Weekly pattern: Friday and Saturday average ~502 network transactions/day vs ~427–442 on other days. Hours of the day are uniformly distributed (~4% each). |
| F-12 | Test contains MER-6060, absent from training, first seen 2026-11-03; the template has 11 rows for it. Template = 35 × 20 + 11 = 711 rows. |
| F-13 | Test period: network activity on 2026-11-01 (a public holiday in Algeria) is 266 transactions vs ~450 typical; on 2026-11-05 the E-commerce declined rate is 42.6% while other channels stay at 1–5%. 11 template merchant-days of existing merchants have zero transactions. |

---

## D-001 — Analysis unit: merchant-day

- **Recorded:** 2026-11-26 22:00 +01:00
- **Problem:** At which granularity do we clean, aggregate and detect?
- **Options:** transaction-level; merchant-hour; merchant-day.
- **Decision:** merchant-day as the shared unit. Transaction-level data is kept for the transaction view.
- **Evidence:** Labels and the prediction template are keyed by `(merchant_id, date)` (F-08, F-12). Volumes of ~13 transactions/day per merchant (F-10) are too low for hourly rates, and hours carry no usable pattern (F-11).
- **Would change if:** the organizers require intraday alerts, or evaluation moves to a finer key.

## D-002 — `masked_pan` is internal only

- **Recorded:** 2026-11-26 22:00 +01:00
- **Problem:** The card field is sensitive, but distinct-card counts are a useful indicator.
- **Options:** drop it immediately; keep it in processed files; use it internally for aggregates only.
- **Decision:** Use it only inside the data-preparation step to compute `unique_cards` per merchant-day, then drop it. No processed file, API or UI contains it.
- **Evidence:** Specification §3 and §4 forbid exposing it; README privacy rules allow aggregate-only use.
- **Would change if:** never; this is a hard constraint.

## D-003 — Raw data is not committed to Git

- **Recorded:** 2026-11-26 22:00 +01:00
- **Problem:** The repo has a GitHub remote; raw CSVs contain `masked_pan`.
- **Options:** commit everything; ignore all data; ignore raw, commit processed.
- **Decision:** `data/*.csv` is git-ignored. `data/processed/` (no card data) is committed so teammates can pull cleaned files. Everything is reproducible by rerunning the pipeline.
- **Evidence:** D-002; teammates need shared cleaned files quickly.
- **Would change if:** processed files grow too large for Git, or organizers forbid redistributing derived data.

## D-004 — Validation must be chronological and cover 17–24 Oct

- **Recorded:** 2026-11-26 22:00 +01:00
- **Problem:** How to validate detectors with so few labels.
- **Options:** random split; chronological split; leave-one-episode-out.
- **Decision (recommendation to the AI team):** chronological validation only, with a validation window that contains 2026-10-17 → 2026-10-24. Report metrics knowing they rest on 7 episodes. Favour precision when choosing thresholds.
- **Evidence:** All anomalies are in the last 8 training days (F-08). Random splits would leak neighbouring days of the same episode. Test precision < 0.40 triggers a score cap (specification §8).
- **Would change if:** organizers release additional labelled data.

## D-005 — Duplicate rule: exact match on all 7 columns

- **Recorded:** 2026-11-26 22:20 +01:00
- **Problem:** 153 (train) / 58 (test) repeated rows (F-03).
- **Options:** keep all rows; remove rows matching on all 7 columns; remove looser matches (e.g. same merchant + amount + minute).
- **Decision:** remove only rows identical on all 7 original columns, keeping the first. Record the count per merchant-day in `duplicates_removed_count`.
- **Evidence:** Same card, same amount, same second, same status is not a plausible pair of real payments. Every duplicate occurs exactly twice, and no rows match on everything except the card. Looser rules would risk deleting real activity.
- **Would change if:** SATIM says repeated submissions are real retries that should count as activity.

## D-006 — Unusual amounts are kept, flagged, never imputed

- **Recorded:** 2026-11-26 22:20 +01:00
- **Problem:** Missing (44/22), zero (32/11) and negative (35/8) amounts (F-04).
- **Options:** delete; impute (mean/median); keep with flags.
- **Decision:** keep all of them with `amount_is_missing/zero/negative` flags. Missing amounts are excluded from sums and averages but still count as transactions. Negative and zero amounts are included in totals.
- **Evidence:** Specification §2.1 asks to document negative amounts and not discard information. Negatives are not refunds (all Refunded rows are positive), so their meaning is unknown and deleting or reinterpreting them would invent information. Imputing amounts would invent financial values.
- **Would change if:** SATIM explains what negative amounts represent (e.g. reversals that should be netted).
- **Superseded in part by D-030 (2026-11-27):** negative amounts are now converted to their absolute value; they are still kept and flagged.

## D-007 — Missing channel → `Unknown`; missing category → recovered

- **Recorded:** 2026-11-26 22:20 +01:00
- **Problem:** Missing channels (195/71) and categories (475/192) (F-05, F-06).
- **Options:** drop rows; guess the channel; fill the category from the merchant.
- **Decision:** channel set to `Unknown` (flagged, with its own count column). Category filled from the merchant's consistent category (flagged). It falls back to `Unknown` if a merchant ever had conflicting categories.
- **Evidence:** A channel varies per transaction, so it cannot be inferred. A category is a fixed merchant attribute: 36 of 36 merchants have exactly one category across train and test, so recovery is exact (667 of 667 recovered).
- **Would change if:** a merchant shows conflicting categories in new data.

## D-008 — `rejection_rate` = Declined / all transactions

- **Recorded:** 2026-11-26 22:20 +01:00
- **Problem:** What counts as a rejection for S3?
- **Options:** Declined only; Declined + Cancelled.
- **Decision:** Declined only. Cancelled and Refunded keep separate counts and rates.
- **Evidence:** A decline is the payment system refusing a payment, which is the operational signal behind S3 and the `SPIKE_DECLINED` labels (e.g. MER-5940 at 55–80% declined vs a 4% baseline). Cancellations may be customer or merchant actions. Agreed with the data-prep owner.
- **Would change if:** SATIM defines rejection differently, or SPIKE_DECLINED-type labels turn out to track cancellations.

## D-009 — Complete merchant-day calendar; new merchants start at first transaction

- **Recorded:** 2026-11-26 22:20 +01:00
- **Problem:** A group-by loses zero-activity days, which are exactly the S4 cases (F-09, F-13).
- **Options:** group-by only; calendar for all merchants over the whole period; calendar from each merchant's first transaction.
- **Decision:** one row per merchant per day from max(period start, first transaction) to period end. Counts and totals are 0 on empty days; averages and rates are empty, not 0.
- **Evidence:** Gives 1,890 train rows (= labels) and 711 test rows (= template keys exactly, including MER-6060 from 2026-11-03). It keeps the 7 train and 11 test zero-activity days. A 0% rejection rate on a day with no payments would be misleading.
- **Would change if:** the template ever includes days before a merchant's first transaction.

## D-010 — Starter historical features, past-only, history spans train → test

- **Recorded:** 2026-11-26 22:20 +01:00
- **Problem:** Teams need normal-behaviour references without future leakage.
- **Options:** leave all to the AI team; compute a small shared set.
- **Decision:** compute a starter set (previous day, 7/28-day mean/std/median, same-weekday mean, 28-day rejection rate, z-score) using `shift(1)` before each window. One calendar spans train and test so test days can use training history. Labels are never used.
- **Evidence:** Shared definitions keep the backend, dashboard and model consistent. Leakage is ruled out by two automated checks (cut-off recomputation; the current day's values do not move its baseline).
- **Would change if:** the AI team needs baselines that exclude past anomalies (see the limitations in the cleaning report).

## D-011 — Shared files committed; quality checks are code, not a manual step

- **Recorded:** 2026-11-26 22:20 +01:00
- **Problem:** Teammates need trustworthy files, and evaluators must reproduce them.
- **Options:** share files informally; regenerate locally; commit processed files plus an automated check script.
- **Decision:** `prepare_data.py` regenerates everything from the originals. `quality_checks.py` runs 54 checks and fails loudly. Processed files are committed (D-003).
- **Evidence:** Specification §8 requires the pipeline to be re-runnable by the evaluation team.
- **Would change if:** the processed files become large or are regenerated inside the backend at startup.

## D-012 — Shared folder structure with one owner per folder

- **Recorded:** 2026-11-26 23:09 +01:00
- **Problem:** Five work streams (data prep, AI, backend, frontend, innovation) must work in parallel for three days and still integrate.
- **Options:** separate repositories; one folder per team inside one repo; layered folders shared by everyone.
- **Decision:** one repo, with `backend/{data,detection,incidents,api,tests}`, `frontend/`, `outputs/`, `docs/` and `business/`. Each team owns one folder. There is one shared `backend/requirements.txt`. The reference documents move to `docs/reference/`, and the root `README.md` becomes the setup guide. The existing data-prep paths are unchanged.
- **Evidence:** Separate folders minimise merge conflicts between parallel branches. The specification requires one integrated platform that evaluators can start from the README (§8, §11). `prepare_data.py` depends on its location to find the repo root.
- **Would change if:** a team needs a conflicting dependency (then split requirements), or the backend needs the pipeline as an importable package.

## D-013 — Stages communicate through CSV files; the frontend only through the API

- **Recorded:** 2026-11-26 23:09 +01:00
- **Problem:** How do data prep, detection, incidents, the API and the UI exchange information?
- **Options:** direct Python imports between modules; a database; CSV files with agreed columns plus an HTTP API.
- **Decision:** each pipeline stage reads and writes CSV files whose columns are defined in `docs/contracts.md`, and `backend/pipeline.py` runs the stages in order. The API is read-only over those files, and the frontend uses the API only. Contracts beyond the fixed data-prep and submission files are **proposed** until the teams agree.
- **Evidence:** Teams can work independently against committed files. Evaluators reproduce everything with one command. The privacy boundary is simple: only `prepare_data.py` sees raw data.
- **Would change if:** incident lifecycle state needs updates while the platform is running (then add SQLite), or reading the CSVs becomes too slow (it won't at roughly 33k rows).

## D-014 — Hybrid detector: statistical baseline (S1-S4) + Isolation Forest (S5 catch-all)

- **Recorded:** 2026-11-27 00:30 +01:00
- **Problem:** Which anomaly-detection approach to submit, and how to combine the four required interpretable signals with a model that can catch combinations no single rule covers.
- **Options:** statistical baseline only; Isolation Forest only; supervised Random Forest; a hybrid of baseline + Isolation Forest.
- **Decision:** `anomaly_score = max(baseline_rule_score, isolation_forest_score_normalized)`, both on a 0-100 scale. The baseline computes one z-like score per required signal (S1 drop, S2 surge, S3 rejection increase, S4 interruption) directly from each merchant's own history. The Isolation Forest, fit on the 1,859 non-anomalous training merchant-days, supplies the S5 catch-all ("atypical compared with its own history") for rows where no single rule crosses its threshold but the overall multivariate pattern is still unusual.
- **Evidence:** chronological validation on 2026-10-17 → 2026-10-24 (31 labelled anomalies, `backend/detection/evaluate.py`, full numbers in `docs/model_evaluation.md`): baseline alone reaches precision=1.000 at recall=0.548 (threshold 80); the hybrid at the chosen threshold (95) reaches precision=0.857, recall=0.581, F1=0.692 — a strict improvement over the baseline alone at a comparable recall level, and the Isolation Forest alone is markedly weaker (best precision 0.571 at recall 0.129, Average Precision 0.356 vs the baseline's 0.747). `max()` (rather than a weighted sum) was chosen because it needs no extra calibration data: either pathway can independently raise an alert, which matches having two complementary approaches rather than one blended score.
- **Re-run after D-030 (2026-11-27):** with negative amounts converted to positive, the same model and threshold give hybrid precision 0.947, recall 0.581, F1 0.720; baseline alone unchanged (precision 1.000 at recall 0.548, threshold 80); Isolation Forest alone best precision 0.800 at recall 0.129. The choice of the hybrid at threshold 95 is unchanged.
- **Would change if:** more labelled anomalies become available (a weighted or stacked combination could then be fit and validated instead of `max`).

## D-015 — Random Forest (Approach C) tried and rejected

- **Recorded:** 2026-11-27 00:30 +01:00
- **Problem:** The specification and project brief ask for a supervised alternative to be tried and the decision documented either way.
- **Options:** use a Random Forest as the primary model; use it as a blended component; reject it with evidence.
- **Decision:** rejected. Not used anywhere in `predict.py`.
- **Evidence:** all 31 training labels fall inside the 2026-10-17 → 2026-10-24 window (finding F-08). A chronologically valid fit (training strictly before the validation window) therefore has **zero** positive examples — `RandomForestClassifier` cannot even be fit for this split, let alone be expected to generalize to the test period's unseen anomaly types (specification section 4). An in-sample fit (fit and scored on the same rows, reported in `docs/model_evaluation.md` purely for illustration) trivially reaches Average Precision 1.000, which only confirms the model memorises the 7 known episodes rather than learning a generalizable pattern.
- **Would change if:** organizers release additional labelled episodes outside the current 8-day window, enough to support a chronologically-honest train/validation split.

## D-016 — Statistical fixes found by writing the leakage test first

- **Recorded:** 2026-11-27 00:30 +01:00
- **Problem:** three concrete statistical issues surfaced while building and testing `backend/detection/features.py` and `baseline.py`: (1) a reference built from only 2-3 days of a merchant's own history can have a near-zero sample standard deviation, turning an ordinary day-to-day change into an absurd z-score; (2) the rejection-rate test could fire from a single declined payment when the historical rate itself was estimated from very few days; (3) a test written to mirror `quality_checks.py`'s leakage check (tampering with the last training day's values and confirming earlier rows don't change) caught a real leak: the category/network fallback reference for brand-new merchants was fit on the *entire* training set, so it inadvertently let later training days influence the very first day of every merchant's own history.
- **Options (per issue):** (1) leave as-is vs. floor the reference std at a Poisson-motivated minimum (`sqrt(mean)`, since variance ≈ mean for a daily counting process); (2) leave as-is vs. require at least 14 past days before trusting a rejection-rate deviation; (3) leave as-is vs. restrict the category/network fallback to rows strictly after the training period ends, leaving the reference undefined (not invented) for the ~70 early-training rows it would otherwise have covered.
- **Decision:** applied the floor, the 14-day gate, and the fallback restriction (see `backend/detection/features.py`, `baseline.py`). `backend/tests/test_detection.py::test_no_leakage_in_detection_features` now guards against a regression of issue 3.
- **Evidence:** before the fixes, several NORMAL-labelled early-history days scored a rule score of 100 purely from this noise (e.g. `MER-6434` 2026-09-03 scored an absurd z of -6.36 from a 2-day sample). After the fixes, the chronological validation hybrid precision improved from 0.750 to 0.857 at the same recall (0.581) and threshold (95) — removing the noise source removed real false positives, it did not just hide them.
- **Would change if:** a cross-sectional (not merchant-level) leak-free category baseline is built using a proper per-date expanding calculation across merchants; not done here because it only affects each merchant's first 1-2 calendar days and the added complexity was judged not worth it for that small a slice of rows.

## D-017 — Provisional criticality bands, pending B1

- **Recorded:** 2026-11-27 00:30 +01:00
- **Problem:** `outputs/anomalies.csv` needs a `criticality` value (contracts.md section 2), but the business taxonomy (B1) that is supposed to define its levels has not been written yet.
- **Options:** leave `criticality` empty until B1 exists; invent fixed criticality labels per anomaly type; derive criticality directly and only from `anomaly_score`.
- **Decision:** four bands directly on the 0-100 `anomaly_score`, applied to every scored row (not only flagged ones, so a dashboard can show a severity trend): `critical` >= 98, `high` >= 95 (the `FINAL_THRESHOLD`, so every flagged row is `high` or `critical`), `medium` >= 80, `low` >= 55, else `none`. Defined in `backend/detection/predict.py` (`CRITICALITY_BANDS`).
- **Evidence:** anchoring `high` at exactly `FINAL_THRESHOLD` keeps criticality consistent with the binary decision: nothing below the alert threshold is ever labelled `high`/`critical`, and nothing at or above it is labelled `low`/`medium`/`none`.
- **Would change if:** the business team's B1 anomaly taxonomy defines different bands, cost-of-miss/false-alarm weightings, or per-signal criticality instead of a single score-based scale — this should be reconciled with B1 once written, per contracts.md's note that criticality's "exact levels come from B1".

## D-018 — Backend: in-memory pandas over the cleaned files, no database

- **Recorded:** 2026-11-27 01:15 +01:00
- **Problem:** How should the API store and compute what the dashboard shows, while the detector and the forecast are still changing?
- **Options:** a database (SQLite/PostgreSQL) loaded from the CSVs; precomputed JSON files; load the cleaned CSVs into pandas at startup and compute on request.
- **Decision:** the API loads `data/processed/` into memory once and computes every indicator on request from the clean transactions, using the merchant-day calendar to keep zero-activity days. There is no database. Model outputs are **not** connected in v1: each will be added as its own loader, schema and router module, so teams never edit the same files.
- **Evidence:** about 33k transactions load in under a second and filter in milliseconds. The API is read-only, so a database would add setup steps for evaluators without any benefit. Computing from transactions makes every filter, channel included, behave the same everywhere. Tests confirm the totals equal the merchant-day files exactly.
- **Would change if:** operators need to save state while the app runs (e.g. acknowledging an incident). Then add SQLite for that state only, never for pipeline data.

## D-019 — Explanations: deterministic templates over computed evidence, intended to be called by the detector

- **Recorded:** 2026-11-27 02:10 +01:00
- **Problem:** Every anomaly needs a plain-language explanation grounded in computed data (spec §2.4). The detector is still changing.
- **Options:** generic text per anomaly type; an LLM writing free text; deterministic templates filled with evidence computed from the cleaned data.
- **Decision:** `backend/explanations/` computes the evidence and fills templates per signal (S1–S5). Evidence: observed vs a past-only reference that leaves out holidays and flagged days, channel breakdown, consecutive days, other merchants in the category or on the same channel, last payment time. The detector calls `explain_many()`; the explanation module never calls the detector. Forbidden terms and causal claims are blocked by code. Count reference = 28-day median × network weekday factor. The last-4-same-weekdays median was tried first and rejected: it was too noisy at ~13 payments/day (MER-9151's "usual" swung from 8.5 to 14 on consecutive days).
- **Evidence:** All 31 labelled training anomalies get correct explanations, with observed values equal to the processed data and the right direction. Without labels, it recognises the 5 Nov E-commerce decline spike as channel-level (42% declined across other merchants vs ~3% usually, high at 19 merchants). It also recognises MER-5940's declines as merchant-specific. An LLM would be harder to audit and would risk sending transaction data outside.
- **Would change if:** B4 changes the wording rules (edit `wording.py`/templates), or the detector provides its own per-signal evidence that should replace the computed one.
- **Status (2026-11-27, merged into `feature/frontend`):** **not connected to the detection pipeline yet.** `backend/detection/predict.py` still writes its explanations with its own `backend/detection/explanations.py`; nothing calls `explain_many()`. The sentence "The detector calls `explain_many()`" above describes the intended integration, not current behaviour. When it is connected, `build_context()` must be called with `use_training_labels=False` (and the detector's flags in `exclude`) so that labels are not used at runtime.

> Numbering note: D-019 was reserved for the `feature/explanations` work, which is now merged; the E4 entries below start at D-020. The forecast decisions from `feature/forecast-integration` were renumbered D-031 to D-037 on merge, because D-030 was already used for the negative-amount rule.

## D-020 — E4 incident correlation: a separate stage over model detections only

- **Recorded:** 2026-11-27 05:23 +01:00
- **Problem:** How should cross-merchant correlation (extension E4) get its inputs and fit into the pipeline without depending on the training labels or changing the detector?
- **Options:** group the training labels' episodes; group inside the detector; a separate stage reading the detector's output plus processed data.
- **Decision:** a separate stage, `backend/incidents/build_incidents.py` (pipeline stage 4). Only rows of `outputs/anomalies.csv` with `is_anomaly = 1` can become incident members. Supporting evidence comes from `data/processed/` only: merchant-day category, history and 28-day baselines, and, for channel evidence, the clean transactions (`payment_channel`, `transaction_status`). The training labels are never read at runtime: only the needed columns of `train_merchant_day.csv` are loaded and `clean_train_labels.csv` is never opened. Card data is refused. Every input and output is validated first; on any failure nothing is written.
- **Evidence:** channel-level rejection is not in the merchant-day files, while the clean transactions give it exactly (e.g. 2026-11-05: E-commerce 63 of 148 declined, other channels 1–5%). A test runs E4 on a processed folder without any label file or label column and gets byte-identical output.
- **Would change if:** the detector exports channel-level evidence itself, or E4 is asked to find incidents the detector does not flag.

## D-021 — E4 grouping rules R1–R4, applied in a fixed order

- **Recorded:** 2026-11-27 05:23 +01:00
- **Problem:** When are model-flagged merchant-days one incident, and when must they stay separate? Daily data cannot show same-moment timing, and several merchants deviating on the same day happens on ordinary days.
- **Options:** group every anomaly sharing a date; cluster on scores; require a shared dimension whose aggregate is itself unusual.
- **Decision:** S1–S4 rows are seeds; S5 never starts a shared incident. Signal families: volume loss {S1, S4}, surge {S2}, rejection {S3}; only one family is ever linked. Rules in order, each flagged row joining at most one incident:
  - **R1 shared channel rejection** (per day): ≥ 3 S3 seeds with declines on one channel, ≥ 50% of their declines on it, and that channel's rejection rate across all merchants at z ≥ 4 against its previous 28 days; never the `Unknown` channel.
  - **R2 shared category activity loss** (per day): ≥ 3 S1/S4 seeds in one category, category volume ≥ 30% below the sum of its merchants' 28-day baselines, and ≥ 15 points worse than the network (a network-wide dip is not grouped).
  - R1 and R2 merge consecutive days of the same channel or category.
  - **R3 single-merchant episodes:** remaining seeds of one merchant, same family, consecutive days only; a normal day is never bridged.
  - **R4 S5 rows:** see D-023.
  - Never grouped: rows sharing only a date, different families, surges (no shared surge rule), S5-only clusters, rows across the train/test boundary.
- **Evidence:** on ordinary days 3–6 merchants drop ≥ 50% together (e.g. 2026-09-22, 2026-10-07), so date alone is not evidence. Over 300 channel-days, only two reach z ≥ 4: 2026-11-05 (z = 26.0, 9 S3 seeds, 27 of their 31 declines on E-commerce) and 2026-10-21 (z = 4.0, one S3 seed). Result: 1 shared incident in test, 0 in train, and the 7 labelled training episodes stay in separate incidents (checked in tests only, never at runtime).
- **Would change if:** confirmed incident records or product-owner criteria for "one incident" become available, or the detector starts flagging category-wide drops.

## D-022 — E4 thresholds are provisional and configurable

- **Recorded:** 2026-11-27 05:23 +01:00
- **Problem:** R1–R4 need numeric thresholds, but there is no confirmed list of shared incidents to calibrate them on.
- **Options:** fixed constants in the code; thresholds tuned on the test period; named, configurable values chosen from the training period only.
- **Decision:** all thresholds are fields of `CorrelationConfig` in `backend/incidents/correlation.py`, documented as **provisional**: `channel_z_min = 4.0`, `min_shared_merchants = 3`, `min_channel_decline_share = 0.50`, `category_loss_min = 0.30`, `category_vs_network_margin = 0.15`, `min_history_days = 7`, `excluded_channels = ("Unknown",)`. Channel references use the previous 28 calendar days and need ≥ 14 days with transactions (`evidence.py`). No merchant ID or date appears in any rule.
- **Evidence:** chosen by inspecting the training period only: the highest training channel-day z-score was 4.0, coming from a single merchant's labelled episode, which the 3-merchant minimum keeps separate. Tests show each threshold can be changed through the configuration.
- **Would change if:** the team or the product owner sets operational criteria, or more labelled multi-merchant episodes allow a real calibration.

## D-023 — Seed and supporting members; S5 handling; seed-based score

- **Recorded:** 2026-11-27 05:23 +01:00
- **Problem:** S5 (Isolation Forest) rows have no single indicator, and 81 of the 83 S5 flags in training fall in the first week, when merchants have almost no history. How should they enter incidents without creating false groups?
- **Options:** treat S5 like other signals; drop S5 entirely; let S5 support, but never start, groupings.
- **Decision:** S5 rows with fewer than 7 days of history are excluded. Otherwise an S5 row joins the same merchant's R3 episode as `role = supporting` when it falls on the day before or after that episode's seed days (no chaining through attached days, never into a shared incident); otherwise it forms a `MERCHANT_ATYPICAL` incident, consecutive S5 days of one merchant together, with `role = seed`. `max_anomaly_score` is the highest **seed** score, so a supporting row never sets it; it is not an incident confidence. For S5 seeds, `reference_method` reports how the displayed reference was obtained (`merchant_28d_history` when it equals the merchant-day's `hist_mean_count_28d`, else `s5_display_metric_reference`), because the detector's own value names the detection method.
- **Evidence:** 82 short-history S5 rows are excluded (81 train, 1 test); 2 S5 rows support MER-8657's surge (INC-023); all 6 S5-only incidents' displayed references equal the merchants' 28-day means exactly.
- **Would change if:** the detector exports the source of S5 references or a per-feature attribution for S5.

## D-024 — E4 output contract: two files, deterministic IDs, explicit evidence semantics

- **Recorded:** 2026-11-27 05:23 +01:00
- **Problem:** E3, the API and the frontend need incident data whose fields cannot be misread (score vs confidence, members vs merchants showing the pattern, which reference was used).
- **Options:** one wide file with member lists only; one file plus a members link table, with explicit scope and method columns.
- **Decision:** `outputs/incidents.csv` (23 columns, docs/contracts.md §4) and `outputs/incident_members.csv` (6 columns, §4b). IDs `INC-001…` form one gap-free sequence over train and test, sorted by start date, shared first, type, merchants; the same inputs give the same IDs. Members are model-flagged rows only; `affected_merchants_on_channel` counts merchants with at least one decline on the channel and is context, not membership. `evidence_scope` (`channel_network`, `category`, `merchant`) and `reference_method` state what the evidence describes and how its reference was obtained. Shared incidents are worded as "possible shared incidents" with a daily-data, no-root-cause caveat. Priority, status, action and owner are left to E3 (§4.5).
- **Evidence:** the builder's output checks enforce the schema, integer columns, gap-free IDs, unique membership, no train/test mixing, seed-based scores and scope/method consistency; rebuilding gives byte-identical files.
- **Would change if:** the API or E3 needs additional fields, or the team agrees a different incident granularity.

## D-025 — E3 triage: a separate stage and a separate output file

- **Recorded:** 2026-11-27 05:44 +01:00
- **Problem:** Where should E3's priority, status, action and owner live without changing E4's committed output?
- **Options:** add the E3 columns to `incidents.csv` (as contracts §4.5 first proposed); a separate file joined on `incident_id`.
- **Decision:** a separate stage, `backend/incidents/build_priorities.py` (pipeline stage 5), writing only `outputs/incident_priority.csv`, one row per incident (contracts §4c). `incidents.csv` and `incident_members.csv` are read, never written. Other inputs: the model's daily flags in `anomalies.csv`, the processed merchant-day files and the clean transactions (for channel recovery). The training labels and card data are never read. Every input and the result are validated first; on any failure nothing is written. This supersedes the location proposed in contracts §4.5; D-024 is unchanged.
- **Evidence:** E4's outputs and IDs were reviewed and committed; keeping them untouched means E3 can be re-run or replaced without reopening E4.
- **Would change if:** the API needs a single combined file.

## D-026 — E3 status: per-split as-of dates and frozen recovery references

- **Recorded:** 2026-11-27 05:44 +01:00
- **Problem:** How to say whether an incident is still going on or has recovered, using daily data and without letting the incident distort its own baseline?
- **Options:** use the model's flags only; compare later days with the rolling 28-day reference; compare with a reference frozen at the incident's start.
- **Decision:** `status_as_of` is the last date of the incident's own split (train 2026-10-24, test 2026-11-13); later data is never used, so train incidents never see the test period. An incident whose last member day is that date is `detected` (started that day) or `active`. Otherwise each later day of the split is compared with the reference **frozen at the incident's start** (past days only): volume ≥ 80% of the frozen mean; rejection ≤ frozen rate + 5 points; channel z-score below 2 against the frozen channel rate; surge ≤ 150% of the frozen mean; S5-only: the model no longer flags the merchant. Two consecutive normal days give `resolved`; at least one normal day gives `recovering`; none gives `active`. For volume incidents a missing model flag alone never counts as recovery. A missing frozen reference gives `recovering` with an explicit "recovery cannot be verified" reason. These thresholds are **provisional**.
- **Evidence:** rolling references are contaminated by the incident itself: the day after the 2026-11-05 E-commerce spike, the channel's 28-day reference rose from 3.5% to 5.0%. The detector rarely flags drops (S1), so "not flagged" does not mean "back to normal". MER-6060 has no 28-day reference.
- **Would change if:** the product owner defines recovery criteria, or the data becomes intraday.

## D-027 — E3 impact: approximate transaction estimates and a provisional type order

- **Recorded:** 2026-11-27 05:44 +01:00
- **Problem:** How to compare the size of very different incidents without monetary data or a business impact matrix (B1 is not written)?
- **Options:** use the model's `anomaly_score`; use money amounts; use transaction-count differences against frozen references plus a type order.
- **Decision:** `estimated_affected_transactions` counts transactions against the frozen reference over the seed days: volume shortfall (interruption, drop, category), excess declines (merchant rejection), the channel's excess declines across all its merchants counted once (channel rejection), excess transactions (surge), absolute deviation (S5). These are approximations, never financial losses or customer counts. `impact = type base + 30 × min(1, estimate / 100) + 20 × min(1, (merchants − 1) / 9)`, capped at 100, with type bases rejection and interruption 50, drop 40, surge 25, atypical 10. The type order is a **temporary stand-in until B1**, not an official impact matrix.
- **Evidence:** the model score saturates (15 of 38 incidents at 100) and cannot separate incidents; transaction counts are in the data for every incident type.
- **Would change if:** B1 defines an impact matrix or business costs become available.

## D-028 — E3 priority: components, provisional weights, strict per-split ranking

- **Recorded:** 2026-11-27 05:44 +01:00
- **Problem:** How to combine impact, urgency, confidence and actionability into a strict, explainable "what first" order?
- **Options:** rank by model score; a learned ranking (no labelled priorities exist); a transparent weighted sum.
- **Decision:** `priority_score = 0.40 × impact + 0.25 × urgency + 0.20 × confidence + 0.15 × actionability` (weights from the project brief, **provisional**, not official SATIM weights). Urgency comes from the status: `detected`/`active` 100, `recovering` 60, `resolved` 20. Confidence comes from the incident's evidence only: `40 + 40 × strength` (channel `min(1, z / 20)`, otherwise the relative deviation from the reference, capped at 1), +5 per extra seed day up to 15, S5-only capped at 40, −20 for low history; **the model's `anomaly_score` is not used**. Actionability by type: channel rejection 90, interruption 85, merchant rejection 85 with a named channel (70 without), drop 70, category 60, surge 50, atypical 30, −15 for low history. Ranks are strict within each split; ties go to higher urgency, then higher impact, then `incident_id`. Resolved incidents are ranked too, normally after open ones. Every row has a `priority_reason` with the computed values and weights.
- **Evidence:** a weighted sum is deterministic, testable and explainable to a non-technical operator; the components can be recomputed from the file.
- **Would change if:** operators or the product owner provide feedback on the order, or B1/B2 are written.

## D-029 — E3 owners and actions: descriptive, unconfirmed roles

- **Recorded:** 2026-11-27 05:44 +01:00
- **Problem:** The specification asks who should act and what to do first, but SATIM's real roles and procedures are unknown.
- **Options:** invent job titles; leave the fields empty; use descriptive roles from the project brief, marked as unconfirmed.
- **Decision:** `suggested_owner` is one of `Technical operations (channel / gateway)`, `Merchant support` or `Network monitoring analyst`, chosen by incident type, and documented as an **unconfirmed operational suggestion**, not a SATIM title. `suggested_action` is a fixed template per type filled with the incident's channel, merchants and dates; it proposes a first check, never a root cause. There is no automatic escalation.
- **Evidence:** the project brief lists these roles as "potential roles to validate with the product owner"; B2 does not exist yet.
- **Would change if:** the product owner confirms the real roles (B2) or existing procedures.

## D-030 — Negative amounts converted to positive (absolute value)

- **Recorded:** 2026-11-27 11:32 +01:00
- **Problem:** 35 (train) and 8 (test) transactions have a negative `amount` (F-04). Under D-006 they were kept as negative and therefore *subtracted* from `total_amount` and `accepted_amount`.
- **Options:** keep the sign (D-006); drop the rows; convert to the absolute value.
- **Decision:** new team requirement: in `prepare_data.py`, a negative `amount` is replaced by its absolute value. Only the monetary `amount` column changes; missing amounts stay missing, zero stays zero, and no row is dropped. `amount_is_negative` keeps its name and now means "the **original** amount was negative", so the converted rows stay identifiable (`negative_amount_count` per merchant-day). Every merchant-day amount figure (`total_amount`, `accepted_amount`, average/median/min/max, `hist_mean_total_amount_28d`) uses the converted amounts. The raw files are unchanged. This supersedes the sign-handling part of D-006; the rest of D-006 (keep, flag, never impute) still applies.
- **Evidence:** the requirement comes from the team. The data does not say what a negative amount represents: negatives are almost all `Accepted` and every `Refunded` row is already positive, so they are not refunds. Converting them is a data rule, not a finding about their meaning.
- **Effect:** train `total_amount` +748,353.88 and test +271,323.12 (twice the absolute value of the negatives); 35 + 8 merchant-days change on the day itself and 550 + 279 change in `hist_mean_total_amount_28d`. Outputs regenerated with `python backend/pipeline.py` (same detector, thresholds and E3/E4 rules): 6 flags changed (train: MER-3470 2026-09-01 and MER-5446 2026-09-02 newly flagged S5; MER-5693 2026-09-05 S2, MER-6434 2026-09-12 S2 and MER-8657 2026-09-26 S5 no longer flagged; test: MER-8904 2026-11-03 S2 no longer flagged), so the submission has 38 flagged test days instead of 39. E4 has 34 incidents instead of 38 (the 4 single-day incidents built on the unflagged days are gone, none added); because incident IDs are a gap-free sequence, later IDs shifted. Validation of the hybrid at threshold 95: precision 0.857 → 0.947, recall 0.581 (unchanged), F1 0.692 → 0.720 (`docs/model_evaluation.md`).
- **Would change if:** SATIM explains what negative amounts represent (e.g. reversals that should be netted rather than added).

## D-031 — Extension E1 (Look Ahead) built independently of the detector

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** The forecast should learn "normal" activity, but the anomaly detector is still being built, and anomalous days in the history drag a forecast down (TEAM_DATA_HANDOFF §5, limitation 1).
- **Options:** wait for the detector; ignore anomalies; exclude anomalies with whatever evidence is available.
- **Decision:** the forecast stage (`backend/forecast/`) excludes from its history (a) training days labelled `is_anomaly = 1`, (b) days with `is_anomaly = 1` in `outputs/anomalies.csv` when that file exists, and (c) always, days whose count has a Poisson tail probability < 0.001 under the merchant's median weekday-adjusted level. It runs after detection in `pipeline.py` and is optional, so it never blocks the pipeline.
- **Evidence:** Rolling backtest (40 origins × 7 days). On normal days of merchants that had an anomaly in the previous 14 days, WAPE is 22.0% with exclusion vs 23.9% without. Without labels or detector, the filter catches all 10 non-holiday zero-activity test days (MER-7175, MER-2729, MER-6434) and the MER-7916 surge of 26–29 Oct.
- **Would change if:** the detector's output proves more precise than the filter. Then (b) alone may be enough and the filter threshold can be relaxed.

## D-032 — Forecast model: Gamma-Poisson with a shared weekly shape

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** Which forecasting method for ~13 transactions/merchant/day, 74 days of history, a weekly pattern and one new merchant?
- **Options:** same weekday last week (seasonal naive); mean of the last 4 same weekdays; per-merchant level × shared weekday factors with a Gamma-Poisson (Negative-Binomial) predictive, at 14/28/56-day or full windows; heavier models (ARIMA, gradient boosting).
- **Decision:** level × shared weekday factor × holiday factor, with a Gamma prior on each merchant's level centred on its category (worth 2 days of data). The window is chosen automatically by the backtest; the full window currently wins. Heavier models were not tried, because 74 days per merchant is too little for them to beat a well-specified count model and they would be harder to explain.
- **Evidence:** variance/mean of daily counts on normal days ≈ 1.02 (Poisson fits); no trend in weekly network means. Backtest WAPE on normal days: **22.6%** vs 25.9% (mean of 4 same weekdays) and 34.4% (seasonal naive). The 80%/95% intervals cover 82.4%/96.4% of actual merchant-days. The prior makes intervals for MER-6060 (11 days of history) wider automatically.
- **Would change if:** a longer history shows a trend or merchant-specific weekly shapes. Then add a trend term or per-category weekday factors and compare them in the same backtest.

## D-033 — Public holidays from a cited calendar; effect estimated network-wide

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** 1 Nov (Revolution Day) has ~61% of normal activity. The forecast must not treat it as normal, and must anticipate future holidays.
- **Options:** ignore holidays; hard-code the observed drop; a cited calendar plus an effect estimated from past holidays.
- **Decision:** `backend/forecast/holidays.py` lists Algeria's fixed-date legal holidays (Law 63-278 as amended). Holidays are kept out of "normal" history. Their effect is one network-wide factor = actual / expected on past holidays (currently 0.61, from 1 holiday). A forecast day that is a holiday is multiplied by that factor and flagged `expected_drop`. If no holiday has been seen yet, the day is flagged `holiday_unmodelled`.
- **Evidence:** In the backtest, origins before 1 Nov had no past holiday, so 1 Nov was over-forecast by 64% network-wide. That is the error the factor now removes for future holidays, but it rests on a single observation. Lunar (Islamic) holidays are not listed: none falls between 1 Sep and 31 Dec 2026, and later dates get a `calendar_incomplete` flag.
- **Would change if:** more holidays appear in the data (then estimate per category), or SATIM provides its own calendar.

## D-034 — Forecast = expected *normal* activity; alerts explain deviations

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** MER-6434 had 0 transactions on 12–13 Nov (the last data days). Should its forecast be 0 or its usual level?
- **Options:** extrapolate the current state; forecast normal activity and flag the current state.
- **Decision:** forecast the usual level, and add an `inactive_at_origin` alert stating how many transactions per day are missing if inactivity continues. Network intervals are widened by a dispersion factor measured on all non-holiday days (anomalies included), so they cover what the network really does, while the expected value stays "normal".
- **Evidence:** An operator needs the reference to judge whether a merchant has recovered; a forecast of 0 would hide the shortfall. Network 80%/95% coverage in the backtest is 78%/90%: slightly narrow, documented in `docs/forecast_evaluation.md`.
- **Would change if:** operators prefer a "most likely outcome" view; then add a second series that persists the current inactivity.

## D-035 — The forecast tests the detector's flags but does not use them (evidence-based)

- **Recorded:** 2026-11-27 12:33 +01:00
- **Problem:** `outputs/anomalies.csv` now exists (152 flagged days: 113 train, 39 test). Should the forecast keep those days out of "normal" (D-031)?
- **Options:** always use the flags; never use them; compare both in the backtest and let the existing selection rule decide.
- **Decision:** both variants are backtest candidates on the same scored days. The rule (lowest merchant WAPE on normal days, D-032) currently keeps **Gamma-Poisson without detector flags**: training labels plus the robust filter. `forecast_summary.json` records `detector_output_available` and `detector_flags_used` separately, and the Look ahead page states the result.
- **Evidence:**
  - Merchant WAPE on normal days: 22.4% without the flags vs 22.5% with them; better without in 28 of 40 origins (by 0.07 points on average).
  - After an anomaly: 21.1% vs 21.6%.
  - New merchant: 23.9% vs 36.0%. The flags remove 2 of MER-6060's 11 days.
  - Network: 4.3% vs 4.2% (the flags help slightly there).
  - Why: the labels and the robust filter already remove the large outages, and the 94 extra training flags are mostly moderate days.
- **Would change if:** a retrained detector flags fewer moderate days. Rerunning the forecast re-tests this automatically.

## D-036 — Gradient boosting tried as the ML alternative and rejected

- **Recorded:** 2026-11-27 12:33 +01:00
- **Problem:** Is a machine-learning forecaster more accurate than the Gamma-Poisson count model?
- **Options:** Gamma-Poisson only; add an ML model to the same backtest.
- **Decision:** `backend/forecast/ml_model.py` is a backtest candidate:
  - **Model:** `HistGradientBoostingRegressor`, Poisson loss.
  - **Features:** 28- and 7-day levels, the mean of the target weekday, weekday, horizon, history length, category.
  - **Training data:** clean targets only, with no target after the origin.
  - **Hyperparameters:** fixed in advance, not tuned on the backtest.

  It is rejected by the selection rule and kept as the documented alternative.
- **Evidence:**
  - Merchant WAPE on normal days: 24.1% vs 22.4% for Gamma-Poisson; after an anomaly: 23.4% vs 21.1%.
  - Network: 4.8% vs 4.3%.
  - 80% interval coverage: 80.6% vs 83.0%.
  - It still beats both baselines (25.8%, 34.6%).
  - At ~13 transactions/day most variation is Poisson noise, so the extra flexibility does not pay off.
- **Would change if:** a longer history gives the trees more signal (trend, paydays, holidays). Rerunning the forecast re-tests it automatically.

## D-037 — Forecast in the product: read-only API plus a "Look ahead" page and a merchant panel

- **Recorded:** 2026-11-27 12:33 +01:00
- **Problem:** How do operators see the forecast without breaking the existing screens or the "computed by the backend" rule (spec §2.6)?
- **Options:** a card on the Overview; a dedicated page; a panel on each merchant page.
- **Decision:**
  - **Backend:** four read-only endpoints (`/api/forecast`, `/api/forecast/merchants`, `/api/forecast/merchants/{id}`, `/api/forecast/backtest`), in their own loader, schemas and route files (the teammate pattern).
  - **Validation:** files with unordered intervals, unknown merchants or card columns are refused (HTTP 500); missing files give empty results.
  - **Totals:** 7-day totals are computed by the backend (sums of the daily expected values; intervals are not summed, since that would be invalid).
  - **Frontend:** a "Look ahead" page (chart, day table, alerts, merchants to watch, every merchant, measured accuracy) and a "Next 7 days" panel on each merchant page. The Overview is unchanged (the user's choice, to keep its 10-second design).
- **Evidence:**
  - 26 new backend tests, 347 backend tests passing in all.
  - 6 new end-to-end journeys plus `/forecast` added to the layout and screenshot checks: 58 Playwright tests pass on desktop, tablet and mobile.
- **Would change if:** operators want the forecast on the Overview. Then add a compact card that links to `/forecast`.

## D-038 — SATIM look and plain language for controllers

- **Recorded:** 2026-11-27 17:18 +01:00
- **Problem:** The desk must look like a SATIM tool and be readable by controllers who do not know the project's internal codes. The overview did not say what kind of problems happened. The volume-only network pulse hid the 5 Nov rejection spike, and showed the 1 Nov holiday dip like any other drop.
- **Options:**
  - Colours: keep the teal design; make everything SATIM red, charts included; SATIM red for identity and actions, with neutral charts.
  - Problem types: a donut of anomaly types; ranked bars of flagged days; ranked bars of incidents.
- **Decision:**
  - **Brand:** the team-supplied SATIM logo (its outer white made transparent) in a white menu and as the browser icon. SATIM red `#e0201c`, sampled from the logo, marks identity and actions. Links use the darker `#c41c18`: 6.0:1 on white and 5.5:1 on the page grey, where the logo red reaches only 4.4:1.
  - **Charts:** red stays out of charts because it already means "active incident". Teal keeps one job, the normal level (reference and expected lines, forecast bands). Bars and meters are neutral grey, and the priority bar uses a neutral four-step ramp.
  - **Plain language:** no internal codes on screen. The five checks have names: activity-drop, surge, rejection, no-activity and overall-pattern. Texts written by the pipeline go through a display filter, `plainText()`, that drops check codes in brackets and names the others. The output files are unchanged.
  - **Types of problems:** the evaluation period's incidents counted by type, as ranked bars with their flagged days beside them. Counting days would overstate one event: 9 of the 11 rejection-increase days are the single 5 Nov channel incident.
  - **Network pulse:** a switch between transactions and rejection rate. The rate's reference is the previous 28 days' declined payments divided by all their payments.
  - **Holidays:** public holidays are marked on the pulse. They come from a new `holidays` field of `/api/filters`, built from the forecast's cited calendar (no date typed in the frontend).
  - **Guide:** "How it works" rewritten for controllers: what each page gives (Look ahead included), the steps, the five checks, priority and status, forecast alerts, the words used, and the limits.
- **Evidence:**
  - Colours were checked with a palette validator. Steel-blue reference lines failed against the shared-incident indigo (normal-vision ΔE 9–10, below the floor of 15), so teal was kept for the normal level. The neutral priority ramp passes the ordinal checks (light end 2.3:1 on white).
  - A new end-to-end test fails if any page shows an internal code. Others check the problem types against the API, the pulse switch, the holiday markers, the logo and the guide.
  - Backend: 360 tests pass (4 skipped: the raw CSVs are not on this machine). End-to-end: 64 Playwright tests pass on desktop, tablet and mobile.
- **Would change if:** SATIM provides an official palette or a vector logo (the supplied PNG is 153×113 px), or controllers prefer counts by flagged day.

> **Numbering note:** D-038 is the SATIM-look decision (`feature/forecast-integration`). The email-alerts decision, recorded as D-038 on `feature/email-notification`, is D-041 (renumbered during integration). D-039 and D-040 come from `feature/model-version`; no other entry was renumbered.

## D-039 — Statistical detector replaces the hybrid (supersedes D-014; amends D-016 and D-017)

- **Recorded:** 2026-11-27 19:06 +01:00
- **Problem:** The hybrid detector of D-014 missed most drops and raised alerts that were not anomalies. Measured on the labelled window (2026-10-17 to 2026-10-24) by `backend/detection/evaluate.py`:
  - its drop score is a z-score capped by `Z_SCALE`, so a typical drop (1-6 transactions against a usual 9-11) scores 40-88 and cannot reach its threshold of 95: **1 of 11** labelled drop days found; two drop episodes (MER-9151, MER-8410) missed;
  - its Isolation Forest score is a percentile rank against the rows it was fitted on, so about 5% of ordinary days reach 95 by construction: 84 training alerts, none on a labelled anomaly, twice as frequent for the largest merchants; on the test period it flagged one large merchant on 6 ordinary days and the new merchant MER-6060 twice;
  - its threshold (95) and its weights were chosen on the same window its metrics are reported on.
- **Options:** keep V1 and tune it; the rebuilt detector of `origin/feature/model` (V2); its successor on `origin/feature/model-improvements` (V3) as it stands; V3's statistical engine with corrections.
- **Decision:** V3's statistical engine, integrated into `backend/detection/` (`predict.py`, `reference_levels.py`, `detectors.py`, `calibration.py`, `narrative.py`, `supplementary.py`), with these rules:
  - **Reference:** each test compares the day with the merchant's own last 28 days, strictly before the day (median count, robust amount level, past decline share). A merchant needs **7 days of its own history** before it can be flagged (`monitored`); before that it is scored against its category for context but never flagged, and its criticality is `none`.
  - **Tests (an alert when any one crosses its threshold):** S1 drop = negative-binomial lower tail of the count, single day and 3-day window; S2 surge = upper tail; S2 amount = robust z of log(median amount), **only with at least 5 transactions**; S3 = Beta-Binomial upper tail of declined / transactions; S4 = probability of a zero-transaction day.
  - **Expected volume** = own median x a pooled weekday factor (fitted on region A) x a **public-holiday factor** from the cited calendar of D-033 (same-day network ratio, never above 1; 0.590 on 2026-11-01). This replaces V1's hard-coded holiday and its fixed halving.
  - **Thresholds:** each is the 99.5% quantile (alert budget 0.005 per test) of that test's statistic on **region A** (2026-09-01 to 2026-10-16: no positive label, and no label is read). S4 has no zero-activity day in region A, so its threshold is a declared p = 0.001. Leakage tests T1-T6 (`backend/tests/test_detection_leakage.py`) pin this.
  - **Isolation Forest:** computed, informational only (a note in `contributing_factors`); it never raises an alert and is not part of `anomaly_score`. No S5 alert is produced; S5 stays in the output vocabulary.
  - **Score and criticality:** each statistic is rescaled so its threshold lands on 95; `anomaly_score` is the largest. Every flagged row therefore scores at least 95, so D-017's bands still put every flag in `high` or `critical`. **Amends D-017:** a row that is not `monitored` gets `none`, whatever its score.
  - **Not ported from V3:** its contactless business rule (see the open question below).
  - The output contract (15 columns, `docs/contracts.md` section 2) and the submission format are unchanged. V1 is kept as the baseline in `backend/detection/v1_predict.py` (it writes nothing). **Amends D-016:** its fixes now apply to that baseline only.
  - API consequence: `GET /api/anomalies?anomaly_type=ATYPICAL_PATTERN` (a known type with no rows) now returns 200 and an empty page instead of 400.
- **Evidence** (`docs/model_evaluation.md`, generated by `backend/detection/evaluate.py`; the same functions and rows for both models):

  | Labelled window | V1 as shipped | Production detector |
  |---|---|---|
  | TP / FP / FN | 19 / 2 / 12 | 29 / 5 / 2 |
  | Precision [95% CI] | 0.905 [0.71, 0.97] | 0.853 [0.70, 0.94] |
  | Recall [95% CI] | 0.613 [0.44, 0.76] | 0.935 [0.79, 0.98] |
  | F1 / average precision | 0.731 / 0.720 | 0.892 / 0.955 |
  | Episode precision | 7/8 = 0.875 | 8/12 = 0.667 |
  | Episode recall | 6/7 | 7/7 |
  | Drop days found | 1/11 | 9/11 |
  | Region A alert rate | 5.65% | 1.74% |

  Test period (no labels, description only): 38 -> 57 flagged merchant-days; flags on the 1 Nov holiday 0 -> 1 (a decline spike; 9 without the holiday factor); flags on merchants with under 7 days of history 2 -> 0. The 14 decline alerts of 2026-11-05 form one shared E4 incident (`CHANNEL_REJECTION`, 14 merchants; V1: 9). Rejected alternatives, same functions: Isolation Forest allowed to alert 29 / 8 / 2 (adds false alerts, no detection); contactless rule in the decision 30 / 150 / 1, precision 0.167, 54.60% of region-A days flagged.
- **Precision/recall trade-off (D-004 favours precision):** day precision falls 0.905 -> 0.853 and episode precision 0.875 -> 0.667, while recall rises 0.613 -> 0.935. Accepted because a missed outage is the costlier error for operations (V1 found 1 of 11 drop days), because the alert level is now set on unlabelled data instead of on the window it is measured on, and because episode precision stays above the specification's 0.40 cap. With 7 episodes the precision intervals overlap, so the precision difference is not statistically clear.
- **Limitations:** there is **no labelled hold-out**. The labelled window is the only labelled data; V1's threshold was chosen on it and V3's development inspected it, so these figures are development evidence, not a generalization estimate. The per-test budgets add up (1.74%, not 0.5%); S4 is not calibrated; only one holiday has been observed, and an outage on a holiday would be partly absorbed by the holiday factor. Correction to D-015's wording: with the installed scikit-learn the Random Forest *does* fit on region A, but with 0 positive labels it learns a single class and can never score a day as anomalous, so D-015's conclusion stands.
- **Open question for SATIM (client desk):** V3 treated any contactless transaction above 2,500 as a mandatory anomaly. The specification does not mention such a limit, the data does not state its currency, 80% of contactless transactions exceed 2,500, and the rule disagrees with the labels on 1,018 of the 1,031 training days it flags. It is **not** part of detection. Question to ask: is there a per-transaction contactless limit SATIM expects the platform to enforce, and what is its value and unit?
- **Would change if:** new labelled episodes outside 2026-10-17 to 2026-10-24 allow a true hold-out (then re-run `evaluate.py` and revisit the budget); SATIM confirms a contactless limit (then add it as a separate, clearly labelled business-rule flag, never mixed into the statistical metrics); zero-activity days appear in region A (then S4 can be calibrated); more holidays are observed (then estimate the holiday effect from past holidays instead of the same day).

## D-040 — The forecast now uses the detector's flags (follows D-035; forecast code unchanged)

- **Recorded:** 2026-11-27 19:06 +01:00
- **Problem:** D-035 let the forecast backtest decide whether excluding the detector's flagged days from "normal" history helps, and said the choice "would change if a retrained detector flags fewer moderate days". With the D-039 detector (119 flagged days instead of 150), the backtest's selection rule (lowest merchant WAPE on normal days, D-032) now picks `gamma_poisson_all` **with** detector flags.
- **Options:** keep the automatic selection; force the method without flags; change the selection rule.
- **Decision:** keep the automatic selection and the forecast code exactly as they are, and record the trade-off. Every `backend/pipeline.py` run re-tests it.
- **Evidence** (`outputs/forecast_backtest.csv` and `outputs/forecast_summary.json`; method in use before -> after):
  - Merchant WAPE on normal days 22.44% -> 22.09%. The two candidates are now tied: 22.09% with flags vs 22.10% without.
  - New / low-history merchants 23.88% -> 21.66%; after an anomaly 21.11% -> 21.17% (slightly worse).
  - Merchant 80% interval coverage on normal days 83.0% -> 83.1%.
  - **Network: slightly worse.** WAPE on normal days 4.28% -> 4.38%; 80% coverage 78.0% -> 76.9% (95% coverage 90.1% -> 91.2%).
  - Caveat: "normal days" are defined using the detector's flags, so the before and after merchant figures are not measured on exactly the same days (9,087 vs 8,916).
- **Would change if:** the network forecast matters more than the merchant forecast for the product, or the two candidates stop being tied; the forecast team then chooses the selection rule (for example network WAPE) in their own decision.

## D-041 — Email alerts: manual send through Resend, optional automatic stage that never emails history

- **Renumbered during integration (2026-11-27):** recorded as D-038 on `feature/email-notification`; D-038 was already used by the SATIM-look decision on `feature/forecast-integration`, so this entry is D-041. Its content and timestamp are unchanged.
- **Recorded:** 2026-11-27 16:35 +01:00
- **Problem:** An administrator should be informed of important incidents by email, without exposing secrets, sending to arbitrary addresses, emailing the whole historical dataset, or breaking the read-only design and the pipeline.
- **Options:** SMTP; the Resend SDK; Resend's HTTPS API with the standard library; automatic alerts inside E3/E4.
- **Decision:**
  - **Provider:** Resend's HTTPS API called with Python's standard library (no new dependency). Credentials and recipients only in environment variables (`RESEND_API_KEY`, `ALERT_EMAIL_FROM`, `ALERT_EMAIL_TO`, `FRONTEND_URL`); missing or invalid values give a clear **503**, never a crash.
  - **Manual send:** `POST /api/incidents/{id}/email-alert`, the API's only write action (it sends an email and changes no data). It has no body: recipients cannot be chosen by the browser. CORS now allows POST. A preview endpoint renders the email without sending.
  - **Eligibility:** Critical or High severity, i.e. the detector's criticality of the incident's strongest seed day (same rule as the notification centre). Atypical-pattern incidents are informational and not emailed.
  - **Wording:** every email carries "Historical evaluation alert — this incident was identified in the evaluation dataset and is not a real-time alert." (history-period incidents: an equivalent sentence).
  - **Automatic stage:** a separate, optional last pipeline stage (`backend/alerts/auto.py`), off unless `ALERT_AUTO_SEND=true`. First run records every incident as seen and sends nothing; later runs email unseen qualifying incidents once, keyed by the content-based identity (not the INC number), with the identity also sent as Resend's Idempotency-Key. Failures are retried next run and never fail the pipeline. E3/E4 are unchanged.
  - **Hardening after review:** the POST requires the header `X-SATIM-Action: send-email-alert` (forces a CORS preflight, so other websites cannot trigger it); one send per incident every 10 minutes and 20 per hour (429); provider error text stays in the server log. The automatic stage records each send immediately (no resend after a crash), only treats incidents starting after the last data date already seen as new (regenerated outputs never email history), and uses a lock file.
- **Evidence:** 33 backend tests with a faked provider (template, privacy, configuration, provider failure, header, cooldown and cap, endpoint, duplicate prevention, crash safety, regenerated incidents, lock); 4 browser tests that never send a real email.
- **Would change if:** the platform gets user accounts (restrict the action to administrators), or live data arrives (then the automatic stage becomes the main path and the historical wording changes).
