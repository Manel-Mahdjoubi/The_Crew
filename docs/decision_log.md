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

## D-018 — Backend: in-memory pandas over the cleaned files, no database

- **Recorded:** 2026-11-27 01:15 +01:00
- **Problem:** How should the API store and compute what the dashboard shows, while the detector and the forecast are still changing?
- **Options:** a database (SQLite/PostgreSQL) loaded from the CSVs; precomputed JSON files; load the cleaned CSVs into pandas at startup and compute on request.
- **Decision:** the API loads `data/processed/` into memory once and computes every indicator on request from the clean transactions, using the merchant-day calendar to keep zero-activity days. There is no database. Model outputs are **not** connected in v1: each will be added as its own loader, schema and router module, so teams never edit the same files.
- **Evidence:** about 33k transactions load in under a second and filter in milliseconds. The API is read-only, so a database would add setup steps for evaluators without any benefit. Computing from transactions makes every filter, channel included, behave the same everywhere. Tests confirm the totals equal the merchant-day files exactly.
- **Would change if:** operators need to save state while the app runs (e.g. acknowledging an incident). Then add SQLite for that state only, never for pipeline data.

## D-019 — Explanations: deterministic templates over computed evidence, called by the detector

- **Recorded:** 2026-11-27 02:10 +01:00
- **Problem:** Every anomaly needs a plain-language explanation grounded in computed data (spec §2.4). The detector is still changing.
- **Options:** generic text per anomaly type; an LLM writing free text; deterministic templates filled with evidence computed from the cleaned data.
- **Decision:** `backend/explanations/` computes the evidence and fills templates per signal (S1–S5). Evidence: observed vs a past-only reference that leaves out holidays and flagged days, channel breakdown, consecutive days, other merchants in the category or on the same channel, last payment time. The detector calls `explain_many()`; the explanation module never calls the detector. Forbidden terms and causal claims are blocked by code. Count reference = 28-day median × network weekday factor. The last-4-same-weekdays median was tried first and rejected: it was too noisy at ~13 payments/day (MER-9151's "usual" swung from 8.5 to 14 on consecutive days).
- **Evidence:** All 31 labelled training anomalies get correct explanations, with observed values equal to the processed data and the right direction. Without labels, it recognises the 5 Nov E-commerce decline spike as channel-level (42% declined across other merchants vs ~3% usually, high at 19 merchants). It also recognises MER-5940's declines as merchant-specific. An LLM would be harder to audit and would risk sending transaction data outside.
- **Would change if:** B4 changes the wording rules (edit `wording.py`/templates), or the detector provides its own per-signal evidence that should replace the computed one.

## D-030 — Extension E1 (Look Ahead) built independently of the detector

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** The forecast should learn "normal" activity, but the anomaly detector is still being built, and anomalous days in the history drag a forecast down (TEAM_DATA_HANDOFF §5, limitation 1).
- **Options:** wait for the detector; ignore anomalies; exclude anomalies with whatever evidence is available.
- **Decision:** the forecast stage (`backend/forecast/`) excludes from its history (a) training days labelled `is_anomaly = 1`, (b) days with `is_anomaly = 1` in `outputs/anomalies.csv` when that file exists, and (c) always, days whose count has a Poisson tail probability < 0.001 under the merchant's median weekday-adjusted level. It runs after detection in `pipeline.py` and is optional, so it never blocks the pipeline.
- **Evidence:** Rolling backtest (40 origins × 7 days). On normal days of merchants that had an anomaly in the previous 14 days, WAPE is 22.0% with exclusion vs 23.9% without. Without labels or detector, the filter catches all 10 non-holiday zero-activity test days (MER-7175, MER-2729, MER-6434) and the MER-7916 surge of 26–29 Oct.
- **Would change if:** the detector's output proves more precise than the filter. Then (b) alone may be enough and the filter threshold can be relaxed.

## D-031 — Forecast model: Gamma-Poisson with a shared weekly shape

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** Which forecasting method for ~13 transactions/merchant/day, 74 days of history, a weekly pattern and one new merchant?
- **Options:** same weekday last week (seasonal naive); mean of the last 4 same weekdays; per-merchant level × shared weekday factors with a Gamma-Poisson (Negative-Binomial) predictive, at 14/28/56-day or full windows; heavier models (ARIMA, gradient boosting).
- **Decision:** level × shared weekday factor × holiday factor, with a Gamma prior on each merchant's level centred on its category (worth 2 days of data). The window is chosen automatically by the backtest; the full window currently wins. Heavier models were not tried, because 74 days per merchant is too little for them to beat a well-specified count model and they would be harder to explain.
- **Evidence:** variance/mean of daily counts on normal days ≈ 1.02 (Poisson fits); no trend in weekly network means. Backtest WAPE on normal days: **22.6%** vs 25.9% (mean of 4 same weekdays) and 34.4% (seasonal naive). The 80%/95% intervals cover 82.4%/96.4% of actual merchant-days. The prior makes intervals for MER-6060 (11 days of history) wider automatically.
- **Would change if:** a longer history shows a trend or merchant-specific weekly shapes. Then add a trend term or per-category weekday factors and compare them in the same backtest.

## D-032 — Public holidays from a cited calendar; effect estimated network-wide

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** 1 Nov (Revolution Day) has ~61% of normal activity. The forecast must not treat it as normal, and must anticipate future holidays.
- **Options:** ignore holidays; hard-code the observed drop; a cited calendar plus an effect estimated from past holidays.
- **Decision:** `backend/forecast/holidays.py` lists Algeria's fixed-date legal holidays (Law 63-278 as amended). Holidays are kept out of "normal" history. Their effect is one network-wide factor = actual / expected on past holidays (currently 0.61, from 1 holiday). A forecast day that is a holiday is multiplied by that factor and flagged `expected_drop`. If no holiday has been seen yet, the day is flagged `holiday_unmodelled`.
- **Evidence:** In the backtest, origins before 1 Nov had no past holiday, so 1 Nov was over-forecast by 64% network-wide. That is the error the factor now removes for future holidays, but it rests on a single observation. Lunar (Islamic) holidays are not listed: none falls between 1 Sep and 31 Dec 2026, and later dates get a `calendar_incomplete` flag.
- **Would change if:** more holidays appear in the data (then estimate per category), or SATIM provides its own calendar.

## D-033 — Forecast = expected *normal* activity; alerts explain deviations

- **Recorded:** 2026-11-27 00:32 +01:00
- **Problem:** MER-6434 had 0 transactions on 12–13 Nov (the last data days). Should its forecast be 0 or its usual level?
- **Options:** extrapolate the current state; forecast normal activity and flag the current state.
- **Decision:** forecast the usual level, and add an `inactive_at_origin` alert stating how many transactions per day are missing if inactivity continues. Network intervals are widened by a dispersion factor measured on all non-holiday days (anomalies included), so they cover what the network really does, while the expected value stays "normal".
- **Evidence:** An operator needs the reference to judge whether a merchant has recovered; a forecast of 0 would hide the shortfall. Network 80%/95% coverage in the backtest is 78%/90%: slightly narrow, documented in `docs/forecast_evaluation.md`.
- **Would change if:** operators prefer a "most likely outcome" view; then add a second series that persists the current inactivity.
