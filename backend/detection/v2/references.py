"""
Leakage-safe reference levels and monitoring state for the rebuilt detector.

Every reference for a merchant-day dated `d` is built only from merchant-days
dated strictly before `d`:

- the merchant's own reference uses `shift(1)` before a 28-day rolling window
  (rule R2 of docs/evaluation_protocol.md);
- the cross-merchant category reference is a *per-date expanding* statistic --
  for day `d`, over every merchant-day of the same category dated before `d`
  (rule R3). It is deliberately NOT computed over a whole split: a statistic
  built from an entire period lets that period's later days influence its
  earlier days, which is the leak the original implementation found and
  recorded as decision D-016.

No label column is read anywhere in this module.

Why a median and not a mean for the own reference: a merchant's trailing window
can contain its own earlier anomalous days (measured in
docs/rebuild_analysis.md section 4.2 -- over one 6-day interruption the mean
reference falls 15.3 -> 12.7). The median of 28 values tolerates up to 13
contaminated days before it moves materially, so each additional anomalous day
erodes the baseline far more slowly.
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
PROCESSED = ROOT / "data" / "processed"

WINDOW = 28          # length of the trailing reference window, in days
MIN_OWN_DAYS = 7     # own history required before a merchant is `monitored`
MIN_CATEGORY_ROWS = 7   # prior same-category merchant-days required before a
                         # category reference is considered usable at all. Without
                         # this, a merchant's second day is judged against a
                         # "category" built from 4-5 merchant-days, whose sample
                         # dispersion badly understates the real spread between
                         # merchants -- which made the test anti-conservative
                         # exactly where it needed to be cautious.
MAD_TO_SIGMA = 1.4826       # consistency constant: MAD -> sigma for a normal
LOG_AMOUNT_SIGMA_FLOOR = 0.10   # a merchant whose daily median amount never moves
                                 # would otherwise divide by ~0

MONITORED = "monitored"
LOW_CONFIDENCE = "low_confidence"
NOT_MONITORED = "not_monitored"


def load_merchant_day():
    """Load the shared merchant-day files. Dates stay text so joins stay exact."""
    train = pd.read_csv(PROCESSED / "train_merchant_day.csv",
                        dtype={"merchant_id": str, "date": str})
    test = pd.read_csv(PROCESSED / "test_merchant_day.csv",
                       dtype={"merchant_id": str, "date": str})
    template = pd.read_csv(PROCESSED / "clean_test_template.csv",
                           dtype={"merchant_id": str, "date": str})
    return train, test, template


def _past_roll(grouped, column, stat):
    """Trailing `WINDOW` days, strictly before the current day."""
    return grouped[column].transform(
        lambda s: s.shift(1).rolling(WINDOW, min_periods=MIN_OWN_DAYS).agg(stat))


def _past_roll_mad(grouped, column):
    def mad(window):
        return np.nanmedian(np.abs(window - np.nanmedian(window)))
    return grouped[column].transform(
        lambda s: s.shift(1).rolling(WINDOW, min_periods=MIN_OWN_DAYS)
                   .apply(mad, raw=True))


def _expanding_category_reference(frame):
    """
    Per-date expanding category statistics, strictly past-only.

    For every (category, date) pair, summarise `transaction_count` over all
    merchant-days of that category dated *before* that date. Returns a frame
    keyed on (merchant_category, date).

    The dispersion returned here is a *cross-merchant* variance-to-mean ratio.
    It is much larger than a single merchant's day-to-day Poisson-like
    variation, because merchants within a category differ in size. That is the
    intended behaviour: a merchant with no history of its own is tested against
    a reference that honestly reflects how little is known about it, so the
    resulting tail test is conservative and a new merchant is not flagged for
    being new (docs/evaluation_protocol.md section 5).
    """
    rows = []
    for category, group in frame.groupby("merchant_category", dropna=False):
        dates = sorted(group["date"].unique())
        by_date = {d: g["transaction_count"].to_numpy(dtype="float64")
                   for d, g in group.groupby("date")}
        seen = []
        for d in dates:
            if seen:
                prior = np.concatenate(seen)
                mean = float(np.nanmean(prior))
                var = float(np.nanvar(prior, ddof=1)) if len(prior) > 1 else np.nan
                rows.append({
                    "merchant_category": category,
                    "date": d,
                    "cat_ref_count": float(np.nanmedian(prior)),
                    "cat_dispersion": (var / mean) if (mean and mean > 0 and np.isfinite(var)) else np.nan,
                    "cat_prior_rows": len(prior),
                })
            else:
                rows.append({
                    "merchant_category": category, "date": d,
                    "cat_ref_count": np.nan, "cat_dispersion": np.nan,
                    "cat_prior_rows": 0,
                })
            seen.append(by_date[d])
    return pd.DataFrame(rows)


def build_references(train_md, test_md):
    """
    Return (train_ref, test_ref): the two merchant-day frames, in their original
    row order, with the reference and monitoring-state columns added.

    Train and test are processed on one continuous per-merchant calendar so a
    test day can inherit history from the training period, then split back
    apart -- the same arrangement the shared pipeline uses. Nothing flows
    backwards: every statistic is `shift(1)`-ed or per-date expanding.
    """
    combined = pd.concat([train_md, test_md], ignore_index=True, sort=False)
    combined = combined.sort_values(["merchant_id", "date"]).reset_index(drop=True)
    by_merchant = combined.groupby("merchant_id")

    # ---- the merchant's own trailing reference -------------------------------
    combined["own_ref_count"] = _past_roll(by_merchant, "transaction_count", "median")
    combined["own_past_mean_count"] = _past_roll(by_merchant, "transaction_count", "mean")
    combined["own_past_var_count"] = _past_roll(by_merchant, "transaction_count", "var")
    combined["own_past_tx_total"] = _past_roll(by_merchant, "transaction_count", "sum")
    combined["own_past_declined_total"] = _past_roll(by_merchant, "declined_count", "sum")

    # Robust location/scale of the day's *per-transaction* amount, on the log
    # scale. median_amount (not total_amount) is the quantity the SPIKE_AMOUNT
    # signal is named after: total_amount = count x average amount, so it mixes
    # in the volume signal that S1/S2-count already cover. The median (not the
    # mean) is used because individual transaction amounts are strongly
    # heavy-tailed -- measured skew 4.84, excess kurtosis 52.2
    # (docs/rebuild_analysis.md section 3.6).
    combined["log_median_amount"] = np.log(
        combined["median_amount"].where(combined["median_amount"] > 0))
    by_merchant = combined.groupby("merchant_id")   # regroup: new column added
    combined["own_ref_log_amount"] = _past_roll(by_merchant, "log_median_amount", "median")
    combined["own_ref_log_amount_mad"] = _past_roll_mad(by_merchant, "log_median_amount")
    combined["own_ref_log_amount_sigma"] = np.maximum(
        combined["own_ref_log_amount_mad"] * MAD_TO_SIGMA, LOG_AMOUNT_SIGMA_FLOOR)

    # ---- per-date expanding category reference (past-only) ------------------
    category_ref = _expanding_category_reference(combined)
    combined = combined.merge(category_ref, on=["merchant_category", "date"], how="left")

    # ---- monitoring state ---------------------------------------------------
    has_own = combined["own_ref_count"].notna()
    has_category = (combined["cat_ref_count"].notna()
                    & (combined["cat_prior_rows"] >= MIN_CATEGORY_ROWS))
    combined["monitoring_state"] = np.select(
        [has_own, has_category],
        [MONITORED, LOW_CONFIDENCE],
        default=NOT_MONITORED,
    )
    combined["reference_source"] = np.select(
        [has_own, has_category],
        ["merchant_own_28d_median", "category_expanding_median"],
        default="no_reference_available",
    )
    # The reference actually used, and the dispersion that goes with it.
    combined["ref_count"] = np.where(has_own, combined["own_ref_count"],
                                     np.where(has_category, combined["cat_ref_count"], np.nan))

    # Restrict back to exactly the original rows, in their original order.
    train_ref = train_md[["merchant_id", "date"]].merge(
        combined, on=["merchant_id", "date"], how="left", validate="one_to_one")
    test_ref = test_md[["merchant_id", "date"]].merge(
        combined, on=["merchant_id", "date"], how="left", validate="one_to_one")
    for out, src in ((train_ref, train_md), (test_ref, test_md)):
        assert len(out) == len(src), "reference join changed the row count"
        assert (out["merchant_id"].to_numpy() == src["merchant_id"].to_numpy()).all(), \
            "reference join reordered merchant_id"
        assert (out["date"].to_numpy() == src["date"].to_numpy()).all(), \
            "reference join reordered date"
    return train_ref, test_ref


def pooled_dispersion(frame):
    """
    Pearson variance-to-mean ratio of `transaction_count` around the own
    reference, pooled over the rows given. Call this on the calibration region
    only (docs/evaluation_protocol.md rule R5); it reads no labels.

    Measured on region A this returns ~1.168, i.e. counts are close to Poisson
    with mild overdispersion. A per-merchant dispersion estimated from a 28-day
    rolling variance was tried and rejected: it is far too noisy (it reaches a
    cap of 3.0 on ordinary days) and reduced drop recall from 8/11 to 5/11.
    """
    usable = frame[frame["own_ref_count"].notna()]
    if not len(usable):
        return 1.0
    mu = usable["own_ref_count"].clip(lower=0.5)
    pearson = ((usable["transaction_count"] - mu) ** 2 / mu).mean()
    return float(max(1.0, pearson))
