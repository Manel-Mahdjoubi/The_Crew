"""
Detection-layer feature engineering.

Reads the already-cleaned merchant-day files from data/processed/ (never the
raw CSVs) and adds a small set of extra, leakage-safe features that the
shared pipeline does not compute:

- a cited public-holiday flag,
- a historical amount z-score (the shared file has the mean but not the std),
- a one-sample proportion z-test for the rejection rate, which naturally
  dampens the signal on low-volume days instead of a single global threshold,
- a documented fallback reference (merchant -> category -> network) for
  merchants with insufficient own history, most importantly MER-6060.

Every added feature on day d uses only day d's own values or merchant/network
statistics built from days strictly before d (see decision log D-014).
Train-only statistics (category/network fallback levels, imputers) are fit on
train_merchant_day.csv only and applied unchanged to test_merchant_day.csv.
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"

LONG_WINDOW = 28
MIN_HISTORY_DAYS = 7          # must match backend/data/prepare_data.py
MIN_REFERENCE_LEVEL = 3       # a merchant needs this many typical daily transactions
                               # before a drop/interruption is reported with confidence
MIN_VOLUME_FOR_RATE = 5       # fewer transactions than this -> rejection rate too noisy to trust alone
PROPORTION_VARIANCE_FLOOR = 0.01  # avoids division by zero when the historical rate is exactly 0 or 1

# Algeria's Anniversary of the Revolution (1 November) is a fixed-date national
# holiday, so it recurs on 1 November regardless of year. It is the only
# holiday in the dataset's 2026-09-01..2026-11-13 window with a fixed Gregorian
# date (New Year, Labour Day and Independence Day fall outside this window).
# Movable Islamic (lunar) holidays are NOT included: there is no verified
# lunar calendar for this dataset's (fictional) year, so adding them would be
# a guess. This is a documented limitation, consistent with
# docs/TEAM_DATA_HANDOFF.md §5.4.
PUBLIC_HOLIDAYS = {"2026-11-01"}


def safe_divide(numerator, denominator):
    numerator = pd.Series(numerator, dtype="float64")
    denominator = pd.Series(denominator, dtype="float64")
    return numerator.div(denominator.where(denominator > 0))


def load_merchant_day():
    """Load the shared merchant-day files. Dates stay text so joins are exact."""
    train = pd.read_csv(PROCESSED / "train_merchant_day.csv",
                        dtype={"merchant_id": str, "date": str})
    test = pd.read_csv(PROCESSED / "test_merchant_day.csv",
                       dtype={"merchant_id": str, "date": str})
    template = pd.read_csv(PROCESSED / "clean_test_template.csv",
                           dtype={"merchant_id": str, "date": str})
    return train, test, template


def _past_rolling(by_merchant, column, window, stat, min_periods):
    return by_merchant[column].transform(
        lambda s: s.shift(1).rolling(window, min_periods=min_periods).agg(stat))


def _past_expanding(by_merchant, column, stat):
    return by_merchant[column].transform(
        lambda s: s.shift(1).expanding(min_periods=1).agg(stat))


def add_detection_features(train_md, test_md):
    """
    Return (train_f, test_f): the two merchant-day frames with extra det_*
    columns. Train and test are processed together on one continuous
    per-merchant calendar (matching backend/data/prepare_data.py) so test-day
    history can flow from the training period, then split back apart.
    """
    combined = pd.concat([train_md, test_md], ignore_index=True, sort=False)
    combined = combined.sort_values(["merchant_id", "date"]).reset_index(drop=True)
    by_merchant = combined.groupby("merchant_id")

    combined["det_is_public_holiday"] = combined["date"].isin(PUBLIC_HOLIDAYS).astype(int)

    # --- amount z-score: the shared file has hist_mean_total_amount_28d but
    # no std, so we add it here with the same shift(1)-before-rolling rule. ---
    combined["det_hist_std_amount_28d"] = _past_rolling(
        by_merchant, "total_amount", LONG_WINDOW, "std", MIN_HISTORY_DAYS)
    combined["det_amount_zscore_28d"] = safe_divide(
        combined["total_amount"] - combined["hist_mean_total_amount_28d"],
        combined["det_hist_std_amount_28d"])

    # --- rejection rate as a one-sample proportion z-test against the
    # merchant's own 28-day historical rate, using today's transaction_count
    # as the sample size n. This is deliberately NOT a single fixed
    # percentage-point threshold: as n shrinks the standard error grows, so
    # the same rate deviation is scored as less significant on a quiet day
    # with 2 transactions than on a busy day with 30 (TEAM_DATA_HANDOFF §5.2). ---
    n = combined["transaction_count"].astype("float64")
    p0 = combined["hist_rejection_rate_28d"]
    p_hat = combined["rejection_rate"]
    variance = np.maximum(p0 * (1 - p0), PROPORTION_VARIANCE_FLOOR) / n.where(n > 0)
    combined["det_rejection_prop_z"] = (p_hat - p0) / np.sqrt(variance)
    combined["det_min_volume_ok"] = (n >= MIN_VOLUME_FOR_RATE).astype(int)

    # --- own expanding (all available past days, however few) mean/std, a
    # weaker but earlier-available fallback than the 28-day window, used for
    # brand-new merchants such as MER-6060 before they reach 7 days of history. ---
    combined["det_own_expanding_mean_count"] = _past_expanding(by_merchant, "transaction_count", "mean")
    combined["det_own_expanding_std_count"] = _past_expanding(by_merchant, "transaction_count", "std")

    train_dates = set(train_md["date"])
    train_part = combined[combined["date"].isin(train_dates)].copy()
    # Train-only fallback statistics (category and network level), fit once
    # on the training merchant-days only. These are safe to use for test-period
    # rows (strictly after the training period, e.g. new merchant MER-6060),
    # but NOT for early-history rows inside the training period itself: every
    # merchant's own day 1 falls inside train_part, so a fallback built from
    # the *whole* training set would let later training days leak into an
    # earlier training day's reference. For those rows the reference is left
    # undefined instead (see is_after_training below) rather than invented.
    category_stats = (
        train_part.groupby("merchant_category")["transaction_count"]
        .agg(det_category_mean_count_train="mean", det_category_std_count_train="std")
    )
    network_mean = float(train_part["transaction_count"].mean())
    network_std = float(train_part["transaction_count"].std())

    combined = combined.merge(category_stats, on="merchant_category", how="left")
    combined["det_network_mean_count_train"] = network_mean
    combined["det_network_std_count_train"] = network_std

    train_end = pd.Timestamp(train_md["date"].max())
    is_after_training = pd.to_datetime(combined["date"]) > train_end

    has_28d = combined["hist_mean_count_28d"].notna()
    has_expanding = combined["history_days"] >= 2
    has_category = combined["det_category_mean_count_train"].notna() & is_after_training
    has_network_fallback = is_after_training

    combined["det_reference_count"] = np.select(
        [has_28d, has_expanding, has_category, has_network_fallback],
        [combined["hist_mean_count_28d"], combined["det_own_expanding_mean_count"],
         combined["det_category_mean_count_train"], combined["det_network_mean_count_train"]],
        default=np.nan,
    )
    combined["det_reference_std"] = np.select(
        [has_28d & (combined["hist_std_count_28d"] > 0),
         has_expanding & (combined["det_own_expanding_std_count"] > 0),
         has_category & (combined["det_category_std_count_train"] > 0),
         has_network_fallback],
        [combined["hist_std_count_28d"], combined["det_own_expanding_std_count"],
         combined["det_category_std_count_train"], combined["det_network_std_count_train"]],
        default=np.nan,
    )
    combined["det_reference_source"] = np.select(
        [has_28d, has_expanding, has_category, has_network_fallback],
        ["merchant_28d_history", "merchant_expanding_history", "category_fallback", "network_fallback"],
        default="insufficient_history_no_fallback",
    )
    # Floor the reference std at a Poisson-motivated minimum (variance ~ mean
    # for a daily counting process). Without this, a reference built from
    # only 2-3 days can have a near-zero sample std and turn an ordinary
    # day-to-day change into an absurd z-score (observed empirically on
    # several NORMAL-labelled early-history days before this floor was added).
    count_std_floor = np.sqrt(np.maximum(combined["det_reference_count"], 1.0))
    combined["det_reference_std"] = np.maximum(combined["det_reference_std"].fillna(0), count_std_floor)
    combined["det_count_zscore"] = safe_divide(
        combined["transaction_count"] - combined["det_reference_count"],
        combined["det_reference_std"])
    combined["det_insufficient_history"] = (~has_28d).astype(int)

    # Restrict back to the exact original rows (merchant/date pairs), order preserved.
    train_f = train_md[["merchant_id", "date"]].merge(combined, on=["merchant_id", "date"], how="left")
    test_f = test_md[["merchant_id", "date"]].merge(combined, on=["merchant_id", "date"], how="left")
    assert len(train_f) == len(train_md) and len(test_f) == len(test_md)
    return train_f, test_f


ML_FEATURE_COLUMNS = [
    "transaction_count", "unique_cards", "total_amount", "average_amount",
    "rejection_rate", "cancellation_rate", "refund_rate",
    "count_change_pct", "is_weekend", "det_is_public_holiday",
    "history_days", "det_insufficient_history",
    "det_count_zscore", "det_amount_zscore_28d", "det_rejection_prop_z",
    "hist_mean_count_28d", "hist_rejection_rate_28d",
    "channel_ecommerce_count", "channel_pos_terminal_count",
    "channel_mobile_app_count", "channel_contactless_count",
    "channel_bank_transfer_count", "channel_unknown_count",
]


def build_feature_matrix(df, medians=None):
    """
    Numeric matrix for the unsupervised/supervised models. Unlike the
    statistical baseline, these models cannot accept missing values, so each
    source column gets an explicit `<col>_was_missing` indicator (so "empty"
    is never silently treated as "zero") before median imputation.

    `medians` is a {column: value} mapping. Pass None when fitting on
    training data (a dict is returned alongside the matrix); pass the
    training dict back in to transform validation/test data, so the
    imputation itself never looks at non-training rows.
    """
    X = df[ML_FEATURE_COLUMNS].copy()
    missing_indicators = {}
    for col in ML_FEATURE_COLUMNS:
        missing_indicators[f"{col}_was_missing"] = X[col].isna().astype(int)

    fit_medians = medians is None
    if fit_medians:
        medians = {col: float(X[col].median()) if X[col].notna().any() else 0.0
                  for col in ML_FEATURE_COLUMNS}
    for col in ML_FEATURE_COLUMNS:
        X[col] = X[col].fillna(medians[col])
    for name, values in missing_indicators.items():
        X[name] = values

    if fit_medians:
        return X, medians
    return X
