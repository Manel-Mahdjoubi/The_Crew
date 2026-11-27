# Data Dictionary: processed datasets

All shared files live in `data/processed/` and are produced by
`backend/data/prepare_data.py`. See
[data_cleaning_report.md](data_cleaning_report.md) for how each value was
produced.

**Conventions**
- Common identifiers: `merchant_id` (text, e.g. `MER-1000`) and `date` (text, `YYYY-MM-DD`). Join any two files on these.
- Flags are integers: `1` = yes, `0` = no.
- An **empty** cell means *undefined or unknown*, never zero. Examples: the average amount on a day with no transactions, or a historical feature without enough history.
- Amounts are as given in the dataset. The currency is not stated in the files.
- No file contains `masked_pan`.

| File | One row per | Rows |
|---|---|---|
| `clean_train_transactions.csv` | transaction | 24,429 |
| `clean_test_transactions.csv` | transaction | 8,732 |
| `clean_train_labels.csv` | merchant-day | 1,890 |
| `clean_test_template.csv` | merchant-day to predict | 711 |
| `train_merchant_day.csv` | merchant-day (with labels) | 1,890 |
| `test_merchant_day.csv` | merchant-day | 711 |
| `cleaning_stats.json` | pipeline statistics | — |
| `quality_checks.txt` | quality check output | — |

---

## 1. `clean_train_transactions.csv` / `clean_test_transactions.csv`

Same 14 columns in both files.

| Column | Type | Meaning |
|---|---|---|
| `transaction_id` | text | Unique row ID: `TR-` (train) or `TE-` (test) + 6-digit source line. |
| `source_line` | integer | Line number in the original CSV (the header is line 1). |
| `merchant_id` | text | Merchant identifier (original). |
| `transaction_date` | text | Original timestamp, `YYYY-MM-DD HH:MM:SS`. |
| `date` | text | Calendar day of the transaction, `YYYY-MM-DD`. |
| `amount` | decimal | Transaction amount, **never negative**: a negative original amount is converted to its absolute value (D-030). **Empty if missing in the original.** May be 0. |
| `amount_is_missing` | flag | 1 if the original amount was empty. |
| `amount_is_zero` | flag | 1 if amount = 0. |
| `amount_is_negative` | flag | 1 if the **original** amount was < 0 (the `amount` value has been converted to positive). |
| `payment_channel` | text | One of: `E-commerce (CIB / Edahabia)`, `TPE / POS Terminal`, `Mobile App`, `Contactless / NFC`, `Bank Transfer / Virement`, or `Unknown` (missing in the original). |
| `payment_channel_was_missing` | flag | 1 if the channel was set to `Unknown`. |
| `transaction_status` | text | Original status: `Accepted`, `Declined`, `Cancelled`, `Refunded`. |
| `merchant_category` | text | Merchant's category. Recovered from the merchant's other rows if missing. One of: Food & Dining, Retail & Apparel, Electronics & Tech, Groceries & Supermarkets, Digital Services & Telecom, Healthcare & Pharmacy, Travel & Hospitality. |
| `merchant_category_was_missing` | flag | 1 if the category was recovered. |

## 2. `clean_train_labels.csv`

Identical to the original `y_train_labels.csv` (validated, not changed).

| Column | Type | Meaning |
|---|---|---|
| `merchant_id` | text | Merchant identifier. |
| `date` | text | Day, `YYYY-MM-DD`. |
| `is_anomaly` | flag | 1 if the merchant-day is labelled as an operational anomaly. |
| `anomaly_type` | text | `NORMAL`, `DROP_VOLUME`, `INTERRUPTION`, `SPIKE_DECLINED`, `ATYPICAL_SURGE`, `SPIKE_AMOUNT`. `NORMAL` exactly when `is_anomaly = 0`. |

## 3. `clean_test_template.csv`

Byte-identical copy of `y_pred_template.csv`. **Do not edit.**

| Column | Type | Meaning |
|---|---|---|
| `merchant_id` | text | Merchant to predict. |
| `date` | text | Day to predict, `YYYY-MM-DD`. |
| `is_anomaly` | empty | To be filled by the prediction pipeline (0/1). |
| `anomaly_score` | empty | To be filled by the prediction pipeline (continuous). |

## 4. `train_merchant_day.csv` / `test_merchant_day.csv`

One row per merchant per calendar day, **including days with zero
transactions**. The test file has the same columns except the last two
(label) columns. Its keys are exactly the template's keys.

### Identifiers and calendar

| Column | Type | Meaning |
|---|---|---|
| `merchant_id` | text | Merchant identifier. |
| `date` | text | Day, `YYYY-MM-DD`. |
| `day_of_week` | text | `Monday` … `Sunday`. |
| `is_weekend` | flag | 1 on Friday or Saturday (Algerian weekend). |

### Merchant attributes

| Column | Type | Meaning |
|---|---|---|
| `merchant_category` | text | The merchant's (single, consistent) category. |
| `merchant_first_seen_date` | text | First day the merchant has any transaction in train or test. |
| `has_training_history` | flag | 1 if the merchant appears in the training transactions. 0 for MER-6060. |

### Activity

| Column | Type | Meaning |
|---|---|---|
| `has_activity` | flag | 1 if the merchant had at least one transaction that day. |
| `transaction_count` | integer | Number of transactions (all statuses, after duplicate removal). |
| `unique_cards` | integer | Number of distinct cards used (aggregate only). |
| `accepted_count` | integer | Transactions with status Accepted. |
| `declined_count` | integer | Transactions with status Declined. |
| `cancelled_count` | integer | Transactions with status Cancelled. |
| `refunded_count` | integer | Transactions with status Refunded. |
| `rejection_rate` | decimal 0–1 | `declined_count / transaction_count`. Empty when there are no transactions. |
| `cancellation_rate` | decimal 0–1 | `cancelled_count / transaction_count`. Empty when there are no transactions. |
| `refund_rate` | decimal 0–1 | `refunded_count / transaction_count`. Empty when there are no transactions. |

### Amounts

Computed on known amounts only (missing amounts are excluded). Zero amounts
are included. Originally negative amounts are included **as positive values**
(D-030), so no amount figure is negative.

| Column | Type | Meaning |
|---|---|---|
| `total_amount` | decimal | Sum of all known amounts, all statuses. 0 when there are no transactions. Empty if there are transactions but none has a known amount. |
| `accepted_amount` | decimal | Sum of known amounts of Accepted transactions. 0 when there are no accepted transactions. |
| `average_amount` | decimal | Mean of known amounts. Empty when there are none. |
| `median_amount` | decimal | Median of known amounts. Empty when there are none. |
| `min_amount` | decimal | Smallest known amount. Empty when there are none. |
| `max_amount` | decimal | Largest known amount. Empty when there are none. |

### Data-quality indicators

| Column | Type | Meaning |
|---|---|---|
| `amount_known_count` | integer | Transactions with a known amount (the base of the amount figures). |
| `missing_amount_count` | integer | Transactions with a missing amount. |
| `zero_amount_count` | integer | Transactions with amount = 0. |
| `negative_amount_count` | integer | Transactions whose **original** amount was < 0 (converted to positive in the amount figures). |
| `missing_channel_count` | integer | Transactions whose channel was missing (`Unknown`). |
| `duplicates_removed_count` | integer | Exact duplicate rows removed for this merchant-day. |

### Channel counts

The six channel columns always add up to `transaction_count`.

| Column | Type | Meaning |
|---|---|---|
| `channel_ecommerce_count` | integer | Transactions via E-commerce (CIB / Edahabia). |
| `channel_pos_terminal_count` | integer | Transactions via TPE / POS Terminal. |
| `channel_mobile_app_count` | integer | Transactions via Mobile App. |
| `channel_contactless_count` | integer | Transactions via Contactless / NFC. |
| `channel_bank_transfer_count` | integer | Transactions via Bank Transfer / Virement. |
| `channel_unknown_count` | integer | Transactions with a missing channel. |

### Historical features (past days only)

"Past *N* days" means the *N* calendar days before `date`; the day itself is
never included. Test rows use the training period as history. A feature is
empty when there are fewer than 7 past days (2 past same weekdays for
`same_weekday_mean_count`).

| Column | Type | Meaning |
|---|---|---|
| `history_days` | integer | Number of past calendar days available for this merchant. |
| `prev_day_count` | decimal | `transaction_count` on the previous day. Empty on the merchant's first day. |
| `count_change_pct` | decimal | `100 × (transaction_count − prev_day_count) / prev_day_count`. Empty if the previous day had 0 transactions or does not exist. |
| `hist_mean_count_7d` | decimal | Mean daily `transaction_count` over the past 7 days. |
| `hist_mean_count_28d` | decimal | Mean daily `transaction_count` over the past 28 days. |
| `hist_std_count_28d` | decimal | Standard deviation of daily `transaction_count` over the past 28 days. |
| `hist_median_count_28d` | decimal | Median daily `transaction_count` over the past 28 days. |
| `count_zscore_28d` | decimal | `(transaction_count − hist_mean_count_28d) / hist_std_count_28d`. Negative = below normal. Empty if the std is 0 or unavailable. |
| `same_weekday_mean_count` | decimal | Mean `transaction_count` on the last 4 same weekdays (e.g. the previous 4 Mondays). |
| `hist_rejection_rate_28d` | decimal 0–1 | Total declined ÷ total transactions over the past 28 days. |
| `hist_mean_total_amount_28d` | decimal | Mean daily `total_amount` over the past 28 days. |
| `hist_mean_unique_cards_28d` | decimal | Mean daily `unique_cards` over the past 28 days. |

### Labels (`train_merchant_day.csv` only)

| Column | Type | Meaning |
|---|---|---|
| `is_anomaly` | flag | Joined from `clean_train_labels.csv` on `(merchant_id, date)`. |
| `anomaly_type` | text | Joined from `clean_train_labels.csv`. |

**Label columns are targets, not features:** never feed them into a model as inputs.

## 5. Which file for which team

| Team | Start with |
|---|---|
| AI | `train_merchant_day.csv` (features + labels), `test_merchant_day.csv`, `clean_test_template.csv` |
| Backend | merchant-day files for dashboard indicators; clean transaction files for the transaction view |
| Frontend | via the backend API: channels, categories, statuses and the indicators above |
| Innovation | merchant-day files, grouped by `date`, `merchant_category` and the channel columns, to find shared incidents |
