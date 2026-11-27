# Data Cleaning Report

This report explains every operation applied to the official SATIM files,
what it changed, and why. All numbers come from running the pipeline on the
official files; they are also saved in `data/processed/cleaning_stats.json`.

Column definitions are in [data_dictionary.md](data_dictionary.md).
Decisions are recorded in [decision_log.md](decision_log.md) (D-005 to D-011, and D-030 for negative amounts).

## How to reproduce

From the repository root (tested with Python 3.13.9 and pandas 2.3.3):

```bash
pip install -r backend/requirements.txt
python backend/data/prepare_data.py      # writes data/processed/
python backend/data/quality_checks.py    # 66 checks, exit code 1 if any fails
```

The four official CSV files must be in `data/`. They are read only; their
SHA-256 fingerprints are recorded before and after each run and the quality
checks confirm they did not change.

| Original file | SHA-256 (first 16 chars) |
|---|---|
| `X_train_transactions.csv` | `3ccc299f6a2a3044` |
| `y_train_labels.csv` | `ca137fef9639ce27` |
| `X_test_transactions.csv` | `4c010cedcde6be51` |
| `y_pred_template.csv` | `7940873aeee31754` |

## Summary

| | Train | Test |
|---|---|---|
| Raw transaction rows | 24,582 | 8,790 |
| Exact duplicates removed | 153 | 58 |
| **Clean transaction rows** | **24,429** | **8,732** |
| Missing amounts (kept, flagged) | 44 | 22 |
| Zero amounts (kept, flagged) | 32 | 11 |
| Negative amounts (kept, converted to positive, flagged) | 35 | 8 |
| Missing channel → `Unknown` | 195 | 71 |
| Missing category → recovered | 475 of 475 | 192 of 192 |
| Merchants | 35 | 36 |
| Date range | 2026-09-01 → 2026-10-24 | 2026-10-25 → 2026-11-13 |
| **Merchant-day rows** | **1,890** | **711** |
| Zero-activity merchant-days | 7 | 11 |

**Only exact duplicates were removed. No other row was dropped and no value was invented.**
The only value transformed is the sign of the 35 + 8 negative amounts (Step 3, D-030).

## Step 0: Validation before cleaning

The pipeline stops with an error, rather than guessing, if it finds any of
these. None were found.

| Check | Result |
|---|---|
| Columns are exactly the 7 specified fields, in order | OK (train and test) |
| `merchant_id` never missing | OK |
| `transaction_status` only Accepted / Declined / Cancelled / Refunded | OK |
| `payment_channel` only the 5 known channels (or missing) | OK |
| Every `transaction_date` parses as `YYYY-MM-DD HH:MM:SS` | OK, 0 invalid |
| `amount` is numeric where present | OK |
| Train and test periods are contiguous (needed for history features) | OK: 2026-10-24 → 2026-10-25 |

## Step 1: Exact duplicates removed

**Rule:** a row is a duplicate only if **all 7 original columns** are
identical: merchant, card, timestamp to the second, amount, channel, status
and category. The first occurrence is kept and the later copy is removed.

| | Train | Test |
|---|---|---|
| Rows removed | 153 | 58 |
| Merchants affected | 33 | 27 |
| Removed, by status | Accepted 139, Declined 6, Refunded 5, Cancelled 3 | Accepted 54, Refunded 2, Declined 2 |

Every duplicate occurred exactly twice. The same card paying the same amount
at the same second is almost certainly a double-recorded row, not two real
payments. No rows were "near duplicates" (identical except for the card).

Traceability: `duplicates_removed_count` in the merchant-day files shows how
many duplicates were removed on each merchant-day.

## Step 2: Missing amounts kept, not imputed

44 (train) and 22 (test) rows have no amount; all are `Accepted`. They are
**kept** with `amount` left empty and `amount_is_missing = 1`.

Effect on aggregates:
- They count in `transaction_count` and in the status and channel counts (the payment happened).
- They are excluded from sums, averages and medians (the value is unknown).
- `amount_known_count` and `missing_amount_count` show how many amounts each daily figure is based on.

## Step 3: Zero amounts kept; negative amounts converted to positive

| | Train | Test |
|---|---|---|
| Zero amounts (kept as 0) | 32 | 11 |
| Negative amounts converted to positive | 35 | 8 |
| Negative amounts by status | Accepted 33, Declined 2 | Accepted 8 |
| Sum of the original negative amounts | −374,176.94 | −135,661.56 |

**Rule (D-030):** a negative `amount` is replaced by its **absolute value**
(−1,529.54 → 1,529.54). Positive amounts are unchanged, 0 stays 0 and a
missing amount stays missing. Only the `amount` column is changed; no row is
dropped. The original files are not modified.

Flags: `amount_is_zero`, and `amount_is_negative = 1` when the **original**
amount was negative, so every converted row stays identifiable. Per
merchant-day, `negative_amount_count` counts them.

All amount figures use the converted values: `total_amount`,
`accepted_amount` (Accepted only), average, median, min, max and
`hist_mean_total_amount_28d`. Because a negative amount used to be
subtracted and is now added, each affected `total_amount` rose by twice the
absolute value: +748,353.88 in train (35 merchant-days) and +271,323.12 in
test (8 merchant-days).

**Negative amounts are not refunds.** Every `Refunded` row has a positive
amount, and almost all negatives are `Accepted`. Their meaning (reversal,
correction or data error) is unknown; converting them is a team data rule,
not a finding about what they represent.

The largest amount (exactly 600,000.00, train) was also kept. It is unusual
but not invalid.

## Step 4: Missing payment channels → `Unknown`

195 (train) and 71 (test) rows had no channel. The value is set to
`Unknown` and `payment_channel_was_missing = 1`. No channel was guessed.
`channel_unknown_count` keeps them visible in the merchant-day files.

## Step 5: Missing merchant categories recovered

**Consistency check first:** across all non-missing rows of train and test
combined, each of the 36 merchants has exactly **one** category (0 conflicts).
A merchant's category is therefore a fixed attribute.

**Rule:** a missing category is filled with that merchant's consistent
category. If a merchant had conflicting or no known categories, the value
would be `Unknown`; this did not happen.

| | Train | Test |
|---|---|---|
| Missing categories | 475 | 192 |
| Recovered | 475 | 192 |
| Left `Unknown` | 0 | 0 |

`merchant_category_was_missing = 1` marks every recovered row.

## Step 6: Statuses kept separate

Accepted, Declined, Cancelled and Refunded are never merged. After deduplication:

| | Accepted | Declined | Cancelled | Refunded |
|---|---|---|---|---|
| Train | 22,823 | 700 | 441 | 465 |
| Test | 8,059 | 312 | 199 | 162 |

**`rejection_rate` = Declined ÷ all transactions** (decision D-008).
Cancelled and Refunded have their own rates (`cancellation_rate`, `refund_rate`).

## Step 7: `masked_pan` used internally only

The card field is used for exactly one thing: counting distinct cards per
merchant-day (`unique_cards`). It is then dropped. **No processed file
contains the column or any card-number pattern**; the quality checks scan
every output file for both.

## Step 8: Original information preserved

- `transaction_date` is kept as the original text. `date` (`YYYY-MM-DD`) is added next to it.
- `source_line` is the line number in the original CSV (the header is line 1), so any clean row can be traced back.
- `transaction_id` = `TR-` or `TE-` + the 6-digit source line, e.g. `TR-000002` = line 2 of the training file. IDs are unique; gaps are where duplicates were removed.
- Each value that was filled has a `_was_missing` flag next to it.

## Step 9: Labels and template

- **`clean_train_labels.csv`**: validated (columns, no missing values, unique keys, valid dates, `is_anomaly` ∈ {0,1}, `anomaly_type = NORMAL` exactly when `is_anomaly = 0`). No change was needed; the content is identical to the original.
- **`clean_test_template.csv`**: a byte-for-byte copy of `y_pred_template.csv`. It must not be edited; predictions are written to a separate file later.

## Merchant-day datasets

### Complete calendar

A normal group-by only creates rows for days that have transactions, so
the 7 + 11 zero-activity days would disappear. Instead:

1. Each merchant gets one row per day, from the later of **the period start** and **its first transaction**, up to **the period end**.
2. Daily figures are joined onto this calendar. Days without transactions get counts = 0 and totals = 0. Averages, medians, min/max and rates are left **empty**, because they are undefined, not zero.

Result:
- **Train:** 35 merchants × 54 days = **1,890 rows**, matching the labels exactly.
- **Test:** 35 merchants × 20 days + MER-6060 from its first transaction (2026-11-03) × 11 days = **711 rows**, matching the template keys exactly.

Zero-activity merchant-days:

| Period | Merchant-days |
|---|---|
| Train (7) | MER-3964 18–23 Oct (labelled INTERRUPTION); MER-9151 19 Oct (labelled DROP_VOLUME) |
| Test (11) | MER-7175 25–29 Oct; MER-3470 1 Nov; MER-2729 2–4 Nov; MER-6434 12–13 Nov |

### Labels joined

`train_merchant_day.csv` includes `is_anomaly` and `anomaly_type`, joined on
`(merchant_id, date)` with a one-to-one check: 1,890 of 1,890 keys matched,
with 31 anomaly days. The test file has no label columns.

### Historical features: past data only

Each historical feature on day *d* is computed only from days before *d*,
using `shift(1)` before every rolling window. Train and test share one
continuous calendar, so test-day features can use the training period as
history. **No labels are used to build any feature.**

Windows: 7 and 28 calendar days, with at least 7 past days required.
Same-weekday mean: the last 4 same weekdays, with at least 2 required.
With less history, the feature is left empty and `history_days` shows how
much history exists.

The quality checks prove there is no leakage in two ways:
- Features recomputed on data cut off at 6 dates give the same values as the full file.
- Multiplying day *d*'s values by 10 does not change day *d*'s baselines.

## Quality checks: 66 of 66 passed

Full output: `data/processed/quality_checks.txt`. In short:

| Area | What is verified |
|---|---|
| Originals | All 4 files unchanged (SHA-256) |
| Duplicates | Removed rows are exactly the raw exact duplicates; none remain |
| Nothing lost or invented | Amounts equal the absolute original amounts (missing kept missing); `amount_is_negative`, `amount_is_zero` and `amount_is_missing` match the originals; statuses, channels and known categories match row by row |
| Negative amounts | None left in the cleaned transactions or in any merchant-day amount figure; `negative_amount_count` reconciles with the flag |
| Dates | All timestamps and merchant-day dates are valid; `date` matches `transaction_date` |
| Keys | Merchant-day keys are unique; the calendar is complete with no gaps |
| Zero days | Every calendar day without transactions is present with count 0 and empty rates |
| Reconciliation | Sum of daily counts = clean rows; statuses and channels add up; `total_amount` and `accepted_amount` sum to the same values as the transaction amounts |
| Privacy | No `masked_pan` column or card-number pattern in any processed file |
| Schemas | Train and test have the same columns and types (test only lacks the 2 label columns) |
| Labels | One-to-one join; values identical to the original labels |
| Template | Copy is byte-identical; test merchant-day keys = template keys (711) |
| Leakage | History features use past days only (2 tests) |

## Known limitations and notes for the team

1. **Anomalies sit inside the baselines.** Rolling baselines include past anomalous days. During MER-3964's 6-day interruption, its 28-day mean falls each day. The AI team may want to exclude flagged days from baselines. This is a modelling choice and is not done here.
2. **Small daily volumes.** About 13 transactions per merchant per day means one declined payment can move `rejection_rate` by 5–25 points. Use `transaction_count` or a minimum-volume rule alongside rates.
3. **No holiday flag.** 2026-11-01 (a public holiday in Algeria) shows a network-wide drop in the test data. A cited holiday calendar should be added at feature-engineering time.
4. **New merchant.** MER-6060 has `has_training_history = 0` and only 0–10 days of history. Its 28-day features become available after 7 days.
5. **Negative amounts are converted to positive** (D-030) and zero amounts are kept; both are included in amount totals. Use `amount_is_negative` / `negative_amount_count` to find or exclude the converted rows.
6. **`count_change_pct`** is empty when the previous day had 0 transactions (division by zero), and on a merchant's first day.
