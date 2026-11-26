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
