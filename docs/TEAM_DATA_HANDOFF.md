# Team Data Handoff

This is a practical guide to using the shared SATIM datasets. Read it before
you start building. You don't need to read the pipeline code.

For the full list of every column, see [data_dictionary.md](data_dictionary.md).
For every cleaning step and its counts, see
[data_cleaning_report.md](data_cleaning_report.md).

> **Where the files are:** branch `main`, folder `data/processed/`
> (merged in PR #1). Run `git pull` on `main` to get them.

---

## 1. Which files to use

| File | One row = | Rows |
|---|---|---|
| `train_merchant_day.csv` | one merchant on one day, **with labels** | 1,890 |
| `test_merchant_day.csv` | one merchant on one day, no labels | 711 |
| `clean_train_transactions.csv` | one payment (training period) | 24,429 |
| `clean_test_transactions.csv` | one payment (test period) | 8,732 |
| `clean_train_labels.csv` | one labelled merchant-day | 1,890 |
| `clean_test_template.csv` | one merchant-day we must predict | 711 |

### Per team

| Team | Main files | Typical use |
|---|---|---|
| **AI** (detection, features) | `train_merchant_day.csv`, `test_merchant_day.csv`, `clean_test_template.csv` | Train and validate on the train file. Score the test file. Fill a **copy** of the template. |
| **Backend** (APIs, dashboard maths) | merchant-day files for indicators; transaction files for the transaction view | Network and merchant KPIs, trends, the transaction list. |
| **Frontend** (charts, merchant info) | Nothing directly: read everything through the backend API | Use the exact category, channel and status names listed in section 3. |
| **Innovation** (incidents, priority) | merchant-day files | Group anomalies by `date`, `merchant_category` and channel columns to find possible shared incidents. |

### Loading the files in pandas

```python
import pandas as pd

KEYS = ["merchant_id", "date"]
train = pd.read_csv("data/processed/train_merchant_day.csv", dtype={"merchant_id": str, "date": str})
test  = pd.read_csv("data/processed/test_merchant_day.csv",  dtype={"merchant_id": str, "date": str})
```

- **Join any two files on `merchant_id` + `date`.** Both are text; `date` is `YYYY-MM-DD`.
- The test file has exactly the same keys as the template, so you can join them directly.
- **Never edit `clean_test_template.csv`.** Write predictions to a new file (`y_pred_anomalies.csv`).

---

## 2. The important merchant-day columns

### Who and when

| Column | Meaning |
|---|---|
| `merchant_id`, `date` | The row key. Unique in each file. |
| `day_of_week`, `is_weekend` | `is_weekend = 1` on Friday and Saturday (the Algerian weekend). Network activity is about 15% higher on those days. |
| `merchant_category` | The merchant's single category (never missing). |
| `has_training_history` | `0` means the merchant never appears in training (only **MER-6060**, first seen 2026-11-03). |

### What happened that day

| Column | Meaning |
|---|---|
| `has_activity` | `0` means **no transactions at all that day**. |
| `transaction_count` | Number of payments (all statuses). |
| `accepted_count`, `declined_count`, `cancelled_count`, `refunded_count` | Payments per status. They add up to `transaction_count`. |
| `rejection_rate` | `declined_count / transaction_count`, between 0 and 1. **Declined only.** |
| `cancellation_rate`, `refund_rate` | The same idea for Cancelled and Refunded. |
| `total_amount` | Sum of all known amounts, all statuses. |
| `accepted_amount` | Sum of known amounts of Accepted payments only: the value actually processed. |
| `average_amount`, `median_amount`, `min_amount`, `max_amount` | Statistics of that day's known amounts. |
| `unique_cards` | Number of distinct cards used. This is a count only; no card numbers are included. |
| `channel_..._count` | Payments per channel (6 columns, including `channel_unknown_count`). They add up to `transaction_count`. |

### Compared with the merchant's past

| Column | Meaning |
|---|---|
| `hist_mean_count_28d` | The merchant's normal daily count over the past 28 days. |
| `count_zscore_28d` | How unusual today's count is: about −3 means far below normal, +3 far above. |
| `same_weekday_mean_count` | Normal count for this weekday (the last 4 same weekdays). |
| `hist_rejection_rate_28d` | The merchant's normal rejection rate over the past 28 days. |

All historical columns are explained in section 4.

### Labels (train file only)

| Column | Meaning |
|---|---|
| `is_anomaly` | `1` = labelled operational anomaly. |
| `anomaly_type` | `NORMAL`, `DROP_VOLUME`, `INTERRUPTION`, `SPIKE_DECLINED`, `ATYPICAL_SURGE` or `SPIKE_AMOUNT`. |

> ⚠️ **Never use `is_anomaly` or `anomaly_type` as model inputs.** They are
> the answers, not features.

---

## 3. How missing values, zero-activity days and statuses are handled

### The golden rule: empty ≠ zero

An **empty cell** means *"undefined or unknown"*. It never means 0. Don't
fill empty cells with 0 without thinking about what that means.

### Missing values

| Situation | What we did | What you see |
|---|---|---|
| Exact duplicate rows (153 train, 58 test) | Removed. These are the only rows deleted. | `duplicates_removed_count` per merchant-day |
| Missing amount (44 train, 22 test) | **Kept.** Not filled in. | Transaction files: `amount` is empty and `amount_is_missing = 1`. Merchant-day: the payment counts in `transaction_count` but is left out of the amount figures. |
| Zero amount (32 train, 11 test) | **Kept as 0.** Included in `total_amount`. | `amount_is_zero`, `zero_amount_count` |
| Negative amount (35 train, 8 test) | **Kept, converted to its absolute value** (D-030). Included in `total_amount` as a positive value. | `amount` is positive; `amount_is_negative = 1` marks the original sign; `negative_amount_count` per merchant-day |
| Missing payment channel | Set to `Unknown`. | `payment_channel_was_missing = 1`, `channel_unknown_count` |
| Missing merchant category | Recovered from the merchant's other rows (all 667 recovered). | `merchant_category_was_missing = 1` |

Negative amounts are **not refunds**: every Refunded payment has a positive
amount. Their meaning is unknown; converting them to positive is a team data
rule. If your indicator should exclude them, filter on `amount_is_negative`
or use `negative_amount_count`.

### Zero-activity days

Days without any payment are **kept as rows**: 7 in train and 11 in test. They
are the most important rows for detecting interruptions (S4).

On those rows:
- `has_activity = 0`.
- Counts and totals are `0`.
- `rejection_rate`, the other rates, `average_amount`, `median_amount`, `min_amount` and `max_amount` are **empty**. A rejection rate of 0% on a day with no payments would be misleading.

| Period | Zero-activity merchant-days |
|---|---|
| Train | MER-3964, 18–23 Oct (labelled INTERRUPTION); MER-9151, 19 Oct (labelled DROP_VOLUME) |
| Test | MER-7175, 25–29 Oct; MER-3470, 1 Nov; MER-2729, 2–4 Nov; MER-6434, 12–13 Nov |

### Transaction statuses

The four statuses are kept separate and spelled exactly like this:
`Accepted`, `Declined`, `Cancelled`, `Refunded`.

- **Rejection = Declined only.** This drives the S3 signal ("rejections increase").
- Cancelled and Refunded have their own counts and rates. Don't mix them into the rejection rate.

Channel names (use them exactly):
- `E-commerce (CIB / Edahabia)`
- `TPE / POS Terminal`
- `Mobile App`
- `Contactless / NFC`
- `Bank Transfer / Virement`
- `Unknown`

---

## 4. How the historical features are calculated

**The rule:** a feature on day *d* uses only days *before* *d*. It never uses
day *d* itself, and never anything later. This prevents "future data leakage",
which would make validation results look better than reality.

| Feature | Calculation (per merchant) |
|---|---|
| `history_days` | How many past days exist for this merchant. |
| `prev_day_count` | Yesterday's `transaction_count`. |
| `count_change_pct` | % change from yesterday. Empty if yesterday had 0 payments. |
| `hist_mean_count_7d` | Average daily count over the previous 7 days. |
| `hist_mean_count_28d`, `hist_std_count_28d`, `hist_median_count_28d` | Average, spread and median of the daily count over the previous 28 days. |
| `count_zscore_28d` | `(today's count − 28-day average) / 28-day spread`. |
| `same_weekday_mean_count` | Average count on the previous 4 same weekdays (e.g. the last 4 Mondays). |
| `hist_rejection_rate_28d` | Declined ÷ all payments over the previous 28 days. |
| `hist_mean_total_amount_28d`, `hist_mean_unique_cards_28d` | 28-day averages of `total_amount` and `unique_cards`. |

**Not enough history:** a feature stays **empty** until there are at least 7
past days (2 past same weekdays for `same_weekday_mean_count`). In the training
file this means:
- The first 7 days (1–7 Sep) have empty 7/28-day features.
- The first 14 days have empty same-weekday means.

**Train → test continuity:** train and test share one continuous calendar.
The first test day (25 Oct) therefore uses the last training days as its
history. Labels are never used to build features.

### Worked example: MER-3964

| Date | `transaction_count` | `hist_mean_count_28d` | `count_zscore_28d` | Label |
|---|---|---|---|---|
| 17 Oct | 26 | 15.1 | +2.65 | NORMAL |
| 18 Oct | 0 | 15.3 | −3.40 | INTERRUPTION |
| 19 Oct | 0 | 14.8 | −2.76 | INTERRUPTION |
| 20 Oct | 0 | 14.4 | −2.43 | INTERRUPTION |

On 18 Oct, the merchant's normal level is about 15 payments a day, and it had
0. The z-score of −3.40 shows that clearly.

---

## 5. Important limitations

### ⚠️ 1. Historical baselines include past anomaly days

The 28-day baselines include **every** past day, including days that were
anomalies. Look again at MER-3964 above. Each day of the interruption pulls
its own "normal" level down (15.3 → 14.8 → 14.4), so the z-score shrinks
(−3.40 → −2.76 → −2.43) even though the merchant is still at 0. A long
incident starts to look "less unusual" over time, and the merchant's
baseline stays lowered for the next 28 days.

This affects every team:
- **AI:** long episodes (up to 8 days in training) get weaker signals toward their end.
- **Backend / Frontend:** an "expected level" shown during or after an incident is too low.
- **Innovation:** recovery checks against a dragged-down baseline can declare recovery too early.

Possible fixes, which are the AI team's choice and are not done in the shared files:
- Recompute baselines that skip days already flagged as anomalous. In training you can use the labels; in test only your own past detections, never test labels.
- Use more robust references, such as `hist_median_count_28d` or the same-weekday mean.
- Freeze the baseline at the start of a detected episode.

> **Status (D-039):** the detector uses the 28-day **median** of the merchant's
> own past (robust to a few anomalous days) plus a 3-day sustained-drop test.
> Long episodes still lower their own reference; skipping flagged days or
> freezing the baseline is not implemented.

### 2. Small daily volumes make rates noisy

Merchants average about 13 payments a day. One declined payment out of 4 is
already a 25% rejection rate. Always look at `transaction_count` next to any
rate, and consider a minimum-volume rule before alerting.

> **Status (D-039):** the decline test uses the day's own transaction count as
> its denominator (Beta-Binomial), and the amount test needs at least 5
> transactions.

### 3. Few labels, all in one week

All 31 labelled anomalies are between **17 and 24 Oct**, in 7 episodes. Any
validation window must include those dates, and metrics computed on 7
episodes are uncertain.

### 4. No public-holiday flag yet

On 1 Nov (a public holiday in Algeria) network activity drops to about 60% of
normal. This is not an outage. A holiday column, built from a cited public
calendar, still needs to be added during feature engineering.

> **Status (D-039):** handled in the detector, not in the shared files. On a day
> named by the cited calendar (`backend/forecast/holidays.py`, D-033) the
> expected volume is multiplied by that day's network-wide ratio (0.590 on
> 1 Nov). The forecast has its own holiday factor (D-033).

### 5. New merchant MER-6060

MER-6060 has no training history (`has_training_history = 0`) and only 0–10
days of test history. Its 28-day features appear after 7 days, and its
same-weekday mean is always empty. It needs a documented fallback, such as a
category-level or network-level reference.

> **Status (D-039):** a merchant with fewer than 7 days of its own history is
> scored against its category for context but never flagged (criticality
> `none`). MER-6060 has 0 flags in the test period.

### 6. Amounts

- Negative amounts are converted to positive (D-030); they and zero amounts are included in `total_amount` and `accepted_amount`. No amount figure is negative.
- The currency is not stated in the data.
- The largest training amount is exactly 600,000.00. It was kept, but it is suspicious.

---

## 6. How to regenerate the processed datasets

You only need this if the raw files change or you want to verify
reproducibility. The committed files are already up to date.

1. **Install dependencies** (tested with Python 3.13.9 and pandas 2.3.3):
   ```bash
   pip install -r backend/requirements.txt
   ```
2. **Place the four official files** (from the organizers) in `data/`:
   ```text
   data/X_train_transactions.csv
   data/y_train_labels.csv
   data/X_test_transactions.csv
   data/y_pred_template.csv
   ```
3. **Run the pipeline** from the repository root:
   ```bash
   python backend/data/prepare_data.py
   ```
   It reads the originals (never modifies them) and rewrites everything in
   `data/processed/`. Running it twice gives identical files.

If the pipeline **stops with an error** (for example an unknown status, an
unknown channel or an invalid date), that is deliberate. The data contains
something the cleaning rules don't cover. Tell the data-prep owner instead
of working around it.

## 7. How to run the quality checks

After the pipeline, from the repository root:

```bash
python backend/data/quality_checks.py
```

It runs 66 checks:
- originals unchanged
- duplicates removed and none remaining
- amounts equal the absolute original amounts, flags match, no negative amount left
- no card numbers in any processed file
- valid dates and unique keys
- zero-activity days preserved
- totals reconcile with the transactions
- train and test schemas match
- labels correctly joined
- template unchanged
- no future leakage

Expected last line:

```text
66/66 checks passed
```

Each check prints `PASS` or `FAIL`, and the result is saved to
`data/processed/quality_checks.txt`. If anything fails, the script exits
with code 1. **Don't use the processed files until the checks pass again.**

---

## 8. What is safe to share, and what must never be shared

| ✅ Safe to commit and share in the team repo | ❌ Never commit, share or upload |
|---|---|
| Everything in `data/processed/` (contains no card data) | The raw files `data/*.csv`: they contain `masked_pan` |
| `docs/`, `backend/` code | Any file, export, screenshot or log containing a `masked_pan` value or card number |
| Aggregates such as `unique_cards` | Card numbers in API responses, the UI, or the demo |

Rules for everyone:

1. **`masked_pan` stays out of everything we produce.** The processed files don't have it, and nothing you build should bring it back. If you ever need distinct-card numbers, use `unique_cards`.
2. **The raw CSVs are git-ignored on purpose** (`.gitignore`: `data/*.csv`). Don't force-add them (`git add -f`), and don't put them in another folder to get around the rule.
3. **Get the raw files from the organizers,** not from a teammate's chat or a cloud drive link.
4. **Don't paste transaction data into external AI services or websites.** This includes the processed transaction rows. The challenge rules forbid sending sensitive transaction data outside.
5. **Never use the word "fraud"** in column names, labels, UI text or explanations. These are operational anomalies.
6. **Don't edit the processed files by hand.** If something is wrong, change the pipeline, rerun it, and rerun the checks.

---

Questions about the data: ask the data-prep owner before changing the
shared files. Each team can derive its own extra features in its own code.
