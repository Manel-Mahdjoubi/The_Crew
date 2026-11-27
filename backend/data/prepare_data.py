"""
SATIM data preparation pipeline.

Reads the four official CSV files from data/ (never modifies them) and writes
cleaned, shareable files to data/processed/:

    clean_train_transactions.csv   cleaned transaction rows (no masked_pan)
    clean_test_transactions.csv
    clean_train_labels.csv         validated copy of the training labels
    clean_test_template.csv        byte-identical copy of the prediction template
    train_merchant_day.csv         one row per merchant per day, with labels
    test_merchant_day.csv          one row per merchant per day (template keys)
    cleaning_stats.json            counts used in docs/data_cleaning_report.md

Run from the repository root:

    python backend/data/prepare_data.py

Design rules (see docs/data_cleaning_report.md and docs/decision_log.md):
- Exact duplicate rows are removed; every other unusual row is kept and flagged.
- Missing amounts are never imputed.
- Negative amounts are converted to their absolute value (D-030);
  amount_is_negative = 1 marks the rows whose original amount was negative.
- masked_pan is only used here to count distinct cards, then dropped.
- Historical features only use days strictly before the current day.
"""

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------
# Paths and constants
# --------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data"
OUT_DIR = RAW_DIR / "processed"

RAW_FILES = {
    "train_transactions": RAW_DIR / "X_train_transactions.csv",
    "train_labels": RAW_DIR / "y_train_labels.csv",
    "test_transactions": RAW_DIR / "X_test_transactions.csv",
    "test_template": RAW_DIR / "y_pred_template.csv",
}

TRANSACTION_COLUMNS = [
    "merchant_id", "masked_pan", "transaction_date", "amount",
    "payment_channel", "transaction_status", "merchant_category",
]
LABEL_COLUMNS = ["merchant_id", "date", "is_anomaly", "anomaly_type"]
TEMPLATE_COLUMNS = ["merchant_id", "date", "is_anomaly", "anomaly_score"]

DATE_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
UNKNOWN = "Unknown"

# Statuses are kept separate. rejection_rate uses Declined only (decision D-008).
STATUSES = ["Accepted", "Declined", "Cancelled", "Refunded"]

# Fixed mapping from channel value to merchant-day column name, so train and
# test always get the same columns even if a channel is absent in one file.
CHANNEL_COLUMNS = {
    "E-commerce (CIB / Edahabia)": "channel_ecommerce_count",
    "TPE / POS Terminal": "channel_pos_terminal_count",
    "Mobile App": "channel_mobile_app_count",
    "Contactless / NFC": "channel_contactless_count",
    "Bank Transfer / Virement": "channel_bank_transfer_count",
    UNKNOWN: "channel_unknown_count",
}

# Algerian weekend.
WEEKEND_DAYS = {"Friday", "Saturday"}

# Window sizes for the starter historical features (in calendar days).
SHORT_WINDOW = 7
LONG_WINDOW = 28
MIN_HISTORY_DAYS = 7      # fewer past days than this -> feature left empty
SAME_WEEKDAY_WEEKS = 4
MIN_SAME_WEEKDAYS = 2


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def sha256_of(path):
    """Fingerprint of a file, used to prove the originals are unchanged."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def safe_divide(numerator, denominator):
    """numerator / denominator, or NaN where the denominator is 0 or missing."""
    numerator = pd.Series(numerator, dtype="float64")
    denominator = pd.Series(denominator, dtype="float64")
    return numerator.div(denominator.where(denominator > 0))


# --------------------------------------------------------------------------
# Phase 1 - Load and clean transactions
# --------------------------------------------------------------------------

def load_transactions(path):
    """Read a transaction file. Text columns stay text; amount is numeric."""
    df = pd.read_csv(
        path,
        dtype={c: "string" for c in TRANSACTION_COLUMNS if c != "amount"},
    )
    if list(df.columns) != TRANSACTION_COLUMNS:
        raise ValueError(f"{path.name}: unexpected columns {list(df.columns)}")
    df["amount"] = pd.to_numeric(df["amount"], errors="raise")
    # Line number in the original file (the header is line 1), for traceability.
    df.insert(0, "source_line", df.index + 2)
    return df


def validate_values(df, name):
    """Stop loudly on anything the cleaning rules do not cover."""
    if df["merchant_id"].isna().any():
        raise ValueError(f"{name}: missing merchant_id found")
    if df["transaction_status"].isna().any():
        raise ValueError(f"{name}: missing transaction_status found")
    unknown_status = set(df["transaction_status"]) - set(STATUSES)
    if unknown_status:
        raise ValueError(f"{name}: unknown statuses {unknown_status}")
    unknown_channels = set(df["payment_channel"].dropna()) - set(CHANNEL_COLUMNS)
    if unknown_channels:
        raise ValueError(f"{name}: unknown channels {unknown_channels}")
    parsed = pd.to_datetime(df["transaction_date"], format=DATE_TIME_FORMAT, errors="coerce")
    if parsed.isna().any():
        raise ValueError(f"{name}: {parsed.isna().sum()} invalid transaction_date values")


def remove_exact_duplicates(df):
    """Rule 1: drop rows identical on all 7 original columns, keep the first."""
    is_duplicate = df.duplicated(subset=TRANSACTION_COLUMNS, keep="first")
    return df[~is_duplicate].copy(), df[is_duplicate].copy()


def build_category_lookup(*frames):
    """
    Rule 5: find each merchant's category from its non-missing rows.
    A merchant is recoverable only if all its non-missing rows agree.
    """
    combined = pd.concat([f[["merchant_id", "merchant_category"]] for f in frames])
    known = combined.dropna(subset=["merchant_category"])
    categories_per_merchant = known.groupby("merchant_id")["merchant_category"].unique()
    consistent = {m: cats[0] for m, cats in categories_per_merchant.items() if len(cats) == 1}
    inconsistent = {m: sorted(cats) for m, cats in categories_per_merchant.items() if len(cats) > 1}
    return consistent, inconsistent


def clean_transactions(df, category_lookup, split_name):
    """Apply rules 2-6 and 8 to one transaction file. masked_pan is kept for now."""
    out = df.copy()

    # Identifiers and calendar date.
    out.insert(0, "transaction_id", [f"{split_name}-{n:06d}" for n in out["source_line"]])
    timestamps = pd.to_datetime(out["transaction_date"], format=DATE_TIME_FORMAT)
    out.insert(out.columns.get_loc("transaction_date") + 1, "date", timestamps.dt.strftime(DATE_FORMAT))

    # Rules 2-3: no amount is dropped or imputed; indicators are added.
    # The flags describe the ORIGINAL amount, so they are set before rule 3b.
    out["amount_is_missing"] = out["amount"].isna().astype(int)
    out["amount_is_zero"] = (out["amount"] == 0).astype(int)
    out["amount_is_negative"] = (out["amount"] < 0).astype(int)   # original amount was negative

    # Rule 3b (D-030): a negative amount becomes its absolute value. Only the
    # monetary `amount` column is changed; missing stays missing, 0 stays 0.
    out["amount"] = out["amount"].abs()

    # Rule 4: missing channel -> "Unknown", with a flag.
    out["payment_channel_was_missing"] = out["payment_channel"].isna().astype(int)
    out["payment_channel"] = out["payment_channel"].fillna(UNKNOWN)

    # Rule 5: recover the category from the merchant's consistent category.
    out["merchant_category_was_missing"] = out["merchant_category"].isna().astype(int)
    recovered = out["merchant_id"].map(category_lookup)
    out["merchant_category"] = out["merchant_category"].fillna(recovered).fillna(UNKNOWN)

    # Rule 6: statuses are left exactly as they are.
    return out


# --------------------------------------------------------------------------
# Phase 2 - Merchant-day aggregation
# --------------------------------------------------------------------------

def build_calendar(merchant_first_seen, start, end):
    """
    One row per merchant per day from max(start, first day the merchant was
    seen) to end, so days with zero transactions are kept.
    """
    rows = []
    for merchant, first_seen in sorted(merchant_first_seen.items()):
        merchant_start = max(start, first_seen)
        for day in pd.date_range(merchant_start, end, freq="D"):
            rows.append((merchant, day.strftime(DATE_FORMAT)))
    return pd.DataFrame(rows, columns=["merchant_id", "date"])


def aggregate_merchant_day(tx, calendar, category_lookup, merchants_with_training_history,
                           merchant_first_seen, duplicates_removed):
    """Daily indicators for every calendar row. tx still contains masked_pan here."""
    keys = ["merchant_id", "date"]
    groups = tx.groupby(keys)

    daily = pd.DataFrame({
        "transaction_count": groups.size(),
        "unique_cards": groups["masked_pan"].nunique(),       # aggregate only
        "total_amount": groups["amount"].sum(min_count=1),    # NaN if no known amount
        "average_amount": groups["amount"].mean(),
        "median_amount": groups["amount"].median(),
        "min_amount": groups["amount"].min(),
        "max_amount": groups["amount"].max(),
        "amount_known_count": groups["amount"].count(),
        "missing_amount_count": groups["amount_is_missing"].sum(),
        "zero_amount_count": groups["amount_is_zero"].sum(),
        "negative_amount_count": groups["amount_is_negative"].sum(),
        "missing_channel_count": groups["payment_channel_was_missing"].sum(),
    })

    accepted = tx[tx["transaction_status"] == "Accepted"]
    daily["accepted_amount"] = accepted.groupby(keys)["amount"].sum(min_count=1)

    status_counts = (
        tx.groupby(keys + ["transaction_status"]).size().unstack(fill_value=0)
        .reindex(columns=STATUSES, fill_value=0)
    )
    status_counts.columns = [f"{s.lower()}_count" for s in STATUSES]

    channel_counts = (
        tx.groupby(keys + ["payment_channel"]).size().unstack(fill_value=0)
        .reindex(columns=list(CHANNEL_COLUMNS), fill_value=0)
        .rename(columns=CHANNEL_COLUMNS)
    )

    dup_counts = duplicates_removed.groupby(keys).size().rename("duplicates_removed_count")

    daily = daily.join(status_counts).join(channel_counts).join(dup_counts).reset_index()

    md = calendar.merge(daily, on=keys, how="left", validate="one_to_one")

    # Days with no transactions: counts are 0, amount totals are 0,
    # but average/median/min/max and rates stay empty (undefined).
    count_columns = (
        ["transaction_count", "unique_cards", "amount_known_count", "missing_amount_count",
         "zero_amount_count", "negative_amount_count", "missing_channel_count",
         "duplicates_removed_count"]
        + list(status_counts.columns) + list(CHANNEL_COLUMNS.values())
    )
    md[count_columns] = md[count_columns].fillna(0).astype(int)
    md.loc[md["transaction_count"] == 0, "total_amount"] = 0.0
    md.loc[md["accepted_count"] == 0, "accepted_amount"] = 0.0

    md["has_activity"] = (md["transaction_count"] > 0).astype(int)
    md["rejection_rate"] = safe_divide(md["declined_count"], md["transaction_count"])
    md["cancellation_rate"] = safe_divide(md["cancelled_count"], md["transaction_count"])
    md["refund_rate"] = safe_divide(md["refunded_count"], md["transaction_count"])

    # Calendar and merchant attributes.
    dates = pd.to_datetime(md["date"], format=DATE_FORMAT)
    md["day_of_week"] = dates.dt.day_name()
    md["is_weekend"] = md["day_of_week"].isin(WEEKEND_DAYS).astype(int)
    md["merchant_category"] = md["merchant_id"].map(category_lookup).fillna(UNKNOWN)
    md["merchant_first_seen_date"] = md["merchant_id"].map(
        {m: d.strftime(DATE_FORMAT) for m, d in merchant_first_seen.items()})
    md["has_training_history"] = md["merchant_id"].isin(merchants_with_training_history).astype(int)
    return md


def add_history_features(md):
    """
    Starter historical features. For each merchant, every feature on day d is
    computed from days d-1, d-2, ... only (shift(1) before any rolling window).
    Because the calendar has one row per day, N rows = N calendar days.
    """
    md = md.sort_values(["merchant_id", "date"]).reset_index(drop=True)
    by_merchant = md.groupby("merchant_id")

    def past_rolling(column, window, stat):
        return by_merchant[column].transform(
            lambda s: s.shift(1).rolling(window, min_periods=MIN_HISTORY_DAYS).agg(stat))

    def past_sum(column, window):
        return by_merchant[column].transform(
            lambda s: s.shift(1).rolling(window, min_periods=MIN_HISTORY_DAYS).sum())

    md["history_days"] = by_merchant.cumcount()
    md["prev_day_count"] = by_merchant["transaction_count"].shift(1)
    md["count_change_pct"] = 100 * safe_divide(
        md["transaction_count"] - md["prev_day_count"], md["prev_day_count"])

    md["hist_mean_count_7d"] = past_rolling("transaction_count", SHORT_WINDOW, "mean")
    md["hist_mean_count_28d"] = past_rolling("transaction_count", LONG_WINDOW, "mean")
    md["hist_std_count_28d"] = past_rolling("transaction_count", LONG_WINDOW, "std")
    md["hist_median_count_28d"] = past_rolling("transaction_count", LONG_WINDOW, "median")
    md["count_zscore_28d"] = safe_divide(
        md["transaction_count"] - md["hist_mean_count_28d"], md["hist_std_count_28d"])

    md["same_weekday_mean_count"] = md.groupby(["merchant_id", "day_of_week"])["transaction_count"].transform(
        lambda s: s.shift(1).rolling(SAME_WEEKDAY_WEEKS, min_periods=MIN_SAME_WEEKDAYS).mean())

    md["hist_rejection_rate_28d"] = safe_divide(
        past_sum("declined_count", LONG_WINDOW), past_sum("transaction_count", LONG_WINDOW))
    md["hist_mean_total_amount_28d"] = past_rolling("total_amount", LONG_WINDOW, "mean")
    md["hist_mean_unique_cards_28d"] = past_rolling("unique_cards", LONG_WINDOW, "mean")
    return md


MERCHANT_DAY_COLUMNS = [
    # identifiers and calendar
    "merchant_id", "date", "day_of_week", "is_weekend",
    # merchant attributes
    "merchant_category", "merchant_first_seen_date", "has_training_history",
    # activity
    "has_activity", "transaction_count", "unique_cards",
    "accepted_count", "declined_count", "cancelled_count", "refunded_count",
    "rejection_rate", "cancellation_rate", "refund_rate",
    # amounts
    "total_amount", "accepted_amount", "average_amount", "median_amount",
    "min_amount", "max_amount",
    # data-quality indicators
    "amount_known_count", "missing_amount_count", "zero_amount_count",
    "negative_amount_count", "missing_channel_count", "duplicates_removed_count",
    # channels
    *CHANNEL_COLUMNS.values(),
    # historical (past-only) features
    "history_days", "prev_day_count", "count_change_pct",
    "hist_mean_count_7d", "hist_mean_count_28d", "hist_std_count_28d",
    "hist_median_count_28d", "count_zscore_28d", "same_weekday_mean_count",
    "hist_rejection_rate_28d", "hist_mean_total_amount_28d", "hist_mean_unique_cards_28d",
]

CLEAN_TRANSACTION_COLUMNS = [
    "transaction_id", "source_line", "merchant_id", "transaction_date", "date",
    "amount", "amount_is_missing", "amount_is_zero", "amount_is_negative",
    "payment_channel", "payment_channel_was_missing",
    "transaction_status", "merchant_category", "merchant_category_was_missing",
]


# --------------------------------------------------------------------------
# Labels and template
# --------------------------------------------------------------------------

def clean_labels(path):
    """Validate the labels; the content itself needs no change."""
    labels = pd.read_csv(path, dtype={"merchant_id": "string", "date": "string",
                                      "anomaly_type": "string"})
    if list(labels.columns) != LABEL_COLUMNS:
        raise ValueError(f"labels: unexpected columns {list(labels.columns)}")
    if labels.isna().any().any():
        raise ValueError("labels: missing values found")
    pd.to_datetime(labels["date"], format=DATE_FORMAT, errors="raise")
    if labels.duplicated(["merchant_id", "date"]).any():
        raise ValueError("labels: duplicate merchant-date keys")
    if not labels["is_anomaly"].isin([0, 1]).all():
        raise ValueError("labels: is_anomaly must be 0 or 1")
    inconsistent = (labels["is_anomaly"] == 1) == (labels["anomaly_type"] == "NORMAL")
    if inconsistent.any():
        raise ValueError("labels: is_anomaly and anomaly_type disagree")
    return labels


def load_template(path):
    template = pd.read_csv(path, dtype={"merchant_id": "string", "date": "string"})
    if list(template.columns) != TEMPLATE_COLUMNS:
        raise ValueError(f"template: unexpected columns {list(template.columns)}")
    if template.duplicated(["merchant_id", "date"]).any():
        raise ValueError("template: duplicate merchant-date keys")
    return template


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = {"raw_file_sha256_before": {k: sha256_of(p) for k, p in RAW_FILES.items()}}

    # ---- Phase 1: load, validate, deduplicate, clean ----
    raw_train = load_transactions(RAW_FILES["train_transactions"])
    raw_test = load_transactions(RAW_FILES["test_transactions"])
    validate_values(raw_train, "train")
    validate_values(raw_test, "test")

    train_dedup, train_dups = remove_exact_duplicates(raw_train)
    test_dedup, test_dups = remove_exact_duplicates(raw_test)

    category_lookup, inconsistent = build_category_lookup(train_dedup, test_dedup)

    train_tx = clean_transactions(train_dedup, category_lookup, "TR")
    test_tx = clean_transactions(test_dedup, category_lookup, "TE")
    train_dups["date"] = train_dups["transaction_date"].str[:10]
    test_dups["date"] = test_dups["transaction_date"].str[:10]

    # ---- Phase 2: merchant-day tables ----
    train_start, train_end = (pd.Timestamp(d) for d in (train_tx["date"].min(), train_tx["date"].max()))
    test_start, test_end = (pd.Timestamp(d) for d in (test_tx["date"].min(), test_tx["date"].max()))
    if test_start != train_end + pd.Timedelta(days=1):
        raise ValueError("train and test periods are not contiguous; history features would be wrong")

    all_tx = pd.concat([train_tx, test_tx], ignore_index=True)
    first_seen = all_tx.groupby("merchant_id")["date"].min().map(pd.Timestamp).to_dict()
    train_merchants = set(train_tx["merchant_id"])

    # One continuous calendar over train + test so history can flow from the
    # training period into the test period (no labels are used for features).
    calendar = build_calendar(first_seen, train_start, test_end)
    all_dups = pd.concat([train_dups, test_dups], ignore_index=True)
    md = aggregate_merchant_day(all_tx, calendar, category_lookup, train_merchants, first_seen, all_dups)
    md = add_history_features(md)[MERCHANT_DAY_COLUMNS]

    md_dates = pd.to_datetime(md["date"], format=DATE_FORMAT)
    train_md = md[md_dates <= train_end].reset_index(drop=True)
    test_md = md[md_dates >= test_start].reset_index(drop=True)

    labels = clean_labels(RAW_FILES["train_labels"])
    train_md = train_md.merge(labels, on=["merchant_id", "date"], how="left", validate="one_to_one")
    if train_md["is_anomaly"].isna().any() or len(train_md) != len(labels):
        raise ValueError("labels do not cover the training calendar exactly")
    train_md["is_anomaly"] = train_md["is_anomaly"].astype(int)

    template = load_template(RAW_FILES["test_template"])
    template_keys = set(zip(template["merchant_id"], template["date"]))
    test_keys = set(zip(test_md["merchant_id"], test_md["date"]))
    if template_keys != test_keys:
        raise ValueError(
            f"test calendar != template keys: {len(test_keys - template_keys)} extra, "
            f"{len(template_keys - test_keys)} missing")

    # ---- Write outputs (masked_pan is dropped here and never written) ----
    train_tx[CLEAN_TRANSACTION_COLUMNS].to_csv(OUT_DIR / "clean_train_transactions.csv", index=False)
    test_tx[CLEAN_TRANSACTION_COLUMNS].to_csv(OUT_DIR / "clean_test_transactions.csv", index=False)
    labels.to_csv(OUT_DIR / "clean_train_labels.csv", index=False)
    shutil.copyfile(RAW_FILES["test_template"], OUT_DIR / "clean_test_template.csv")
    # Round only to remove floating-point noise (amounts have 2 decimals).
    train_md.round(4).to_csv(OUT_DIR / "train_merchant_day.csv", index=False)
    test_md.round(4).to_csv(OUT_DIR / "test_merchant_day.csv", index=False)

    # ---- Statistics for the cleaning report ----
    def tx_stats(raw, dedup, dups, clean):
        return {
            "raw_rows": len(raw),
            "exact_duplicates_removed": len(dups),
            "duplicate_merchants_affected": int(dups["merchant_id"].nunique()),
            "duplicate_status_breakdown": dups["transaction_status"].value_counts().to_dict(),
            "clean_rows": len(clean),
            "missing_amount_kept": int(clean["amount_is_missing"].sum()),
            "zero_amount_kept": int(clean["amount_is_zero"].sum()),
            "negative_amount_converted_to_positive": int(clean["amount_is_negative"].sum()),
            "negative_amount_by_status": clean.loc[clean["amount_is_negative"] == 1,
                                                   "transaction_status"].value_counts().to_dict(),
            "negative_amount_original_sum": round(float(-clean.loc[clean["amount_is_negative"] == 1,
                                                                   "amount"].sum()), 2),
            "missing_channel_set_unknown": int(clean["payment_channel_was_missing"].sum()),
            "missing_category": int(clean["merchant_category_was_missing"].sum()),
            "category_recovered": int(((clean["merchant_category_was_missing"] == 1)
                                       & (clean["merchant_category"] != UNKNOWN)).sum()),
            "category_left_unknown": int((clean["merchant_category"] == UNKNOWN).sum()),
            "status_counts": clean["transaction_status"].value_counts().to_dict(),
            "channel_counts": clean["payment_channel"].value_counts().to_dict(),
            "merchants": int(clean["merchant_id"].nunique()),
            "date_min": clean["date"].min(),
            "date_max": clean["date"].max(),
        }

    stats["train_transactions"] = tx_stats(raw_train, train_dedup, train_dups, train_tx)
    stats["test_transactions"] = tx_stats(raw_test, test_dedup, test_dups, test_tx)
    stats["category_consistency"] = {
        "merchants_with_consistent_category": len(category_lookup),
        "merchants_with_conflicting_categories": inconsistent,
    }
    stats["merchant_day"] = {
        "train_rows": len(train_md),
        "train_zero_activity_days": int((train_md["has_activity"] == 0).sum()),
        "train_anomaly_days": int(train_md["is_anomaly"].sum()),
        "test_rows": len(test_md),
        "test_zero_activity_days": int((test_md["has_activity"] == 0).sum()),
        "test_merchants_without_training_history":
            sorted(test_md.loc[test_md["has_training_history"] == 0, "merchant_id"].unique()),
        "template_rows": len(template),
    }
    stats["raw_file_sha256_after"] = {k: sha256_of(p) for k, p in RAW_FILES.items()}
    (OUT_DIR / "cleaning_stats.json").write_text(json.dumps(stats, indent=2, default=int))

    print(json.dumps(stats, indent=2, default=int))
    print(f"\nOutputs written to {OUT_DIR}")


if __name__ == "__main__":
    main()
