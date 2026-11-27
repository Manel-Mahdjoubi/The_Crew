"""
Leakage-safe reference levels and monitoring state for the statistical detector.

Ported from `backend/detection/v2/references.py` on the `feature/model-improvements`
branch (renamed: `backend/explanations/references.py` already uses the bare
module name `references`). Added here: the public-holiday adjustment at the
end of this module.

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

ROOT = Path(__file__).resolve().parents[2]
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
MIN_WEEKDAY_ROWS = 30   # observations of one weekday required before its pooled
                         # factor is used at all. Below this the factor stays 1.0,
                         # i.e. the detector keeps its current behaviour rather
                         # than correcting with a noisy estimate.

MIN_HOLIDAY_MERCHANTS = 10  # monitored merchants needed on a holiday before its
                             # network ratio is trusted; below this no adjustment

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


def weekday_factors(frame):
    """
    Multiplicative weekday factors for expected transaction volume, pooled
    across all merchants. Call this on the calibration region only; it reads no
    labels.

    WHY THIS EXISTS. The own reference is a trailing median taken across all
    seven weekdays, so it is a single blended expectation. Measured on region A,
    a residual weekday structure survives that blending: the ratio of actual
    count to own reference averages 1.150 on Friday and 1.126 on Saturday
    against 0.968-1.008 on the other five days. Kruskal-Wallis across the seven
    weekdays gives p = 5.7e-14, and Friday/Saturday against the rest p =
    3.3e-17, a +16.0% lift. The pattern holds in both halves of region A. So
    lambda was systematically about 9% too high on Tuesday-Thursday and 12% too
    low on Friday/Saturday.

    WHY POOLED, NOT PER MERCHANT. A 28-day window contains at most four
    observations of any one weekday (5-6 across all of region A), far too few
    for a per-merchant estimate. Per-merchant factors do vary genuinely --
    0.938 to 1.514, with only 19 of 35 within +-0.10 of the pooled value -- but
    a noisy correction is worse than a biased one here. Category-level factors
    were measured and cluster at 1.096-1.200 around the pooled 1.160, so they
    refine the pooled figure by only a few percent and were not worth the extra
    machinery. Pooled has 175-210 observations per weekday.

    The median is used rather than the mean so a single extreme merchant-day
    cannot move a factor, and the factors are normalised to average exactly 1.0
    so this re-weights expectation across the week without inflating or
    deflating it overall.

    Returns {weekday_number: factor} for Monday=0 .. Sunday=6. A weekday with
    fewer than MIN_WEEKDAY_ROWS observations gets 1.0.
    """
    usable = frame[frame["own_ref_count"].notna()].copy()
    neutral = {day: 1.0 for day in range(7)}
    if not len(usable):
        return neutral

    weekday = pd.to_datetime(usable["date"]).dt.dayofweek
    ratio = (pd.to_numeric(usable["transaction_count"], errors="coerce")
             / usable["own_ref_count"].clip(lower=0.5))
    grouped = pd.DataFrame({"weekday": weekday, "ratio": ratio}).dropna()

    raw = {}
    for day in range(7):
        values = grouped.loc[grouped["weekday"] == day, "ratio"]
        raw[day] = float(values.median()) if len(values) >= MIN_WEEKDAY_ROWS else np.nan

    estimated = [v for v in raw.values() if np.isfinite(v) and v > 0]
    if len(estimated) < 7:
        # Partial coverage would re-weight only some days and so would shift the
        # overall expectation. Better to make no correction at all.
        return neutral

    mean_factor = float(np.mean(estimated))
    if not np.isfinite(mean_factor) or mean_factor <= 0:
        return neutral
    return {day: raw[day] / mean_factor for day in range(7)}


def apply_weekday_factors(frame, factors):
    """
    Add `weekday_factor` and `ref_count_weekday_adjusted` to a copy of `frame`.

    `ref_count` is left exactly as it was, so the unadjusted reference stays
    inspectable beside the adjusted one and an explanation can quote either.
    """
    out = frame.copy()
    weekday = pd.to_datetime(out["date"]).dt.dayofweek
    out["weekday_factor"] = weekday.map(factors).astype("float64").fillna(1.0)
    out["ref_count_weekday_adjusted"] = out["ref_count"] * out["weekday_factor"]
    return out


def apply_holiday_factors(frame, is_public_holiday):
    """
    Add `is_public_holiday`, `holiday_factor` and `expected_count` to a copy of
    `frame` (which must already carry `ref_count_weekday_adjusted`).

    WHY. A cited public holiday lowers activity across the whole network (the
    shared calendar is backend/forecast/holidays.py, decision D-033). Without
    this, every merchant's quiet holiday is tested as if it were a normal day
    and reported as an independent drop. The original detector halved its drop
    and interruption scores on a holiday for the same reason; this replaces that
    fixed halving with a measured factor.

    HOW. On a day the calendar names as a public holiday, the factor is the
    median, over the `monitored` merchants of that same day, of
    count / weekday-adjusted expectation, capped at 1.0 so a holiday can only
    lower an expectation, never raise it. It needs at least
    MIN_HOLIDAY_MERCHANTS monitored merchants that day; otherwise it stays 1.0.
    On every other day the factor is exactly 1.0.

    LEAKAGE. The factor for day d uses only day d's own values for other
    merchants (available once the day is complete, which is when a daily
    detector runs) and references that are already past-only. It reads no label
    and no later day. The calendar is a fixed, cited list of dates by month and
    day, not a list of dates found in this dataset.

    LIMITATION. A real network-wide outage that falls ON a holiday would be
    partly absorbed into the factor. The explanation text says so.
    """
    out = frame.copy()
    holiday = out["date"].map(lambda d: bool(is_public_holiday(d))).astype(bool)
    out["is_public_holiday"] = holiday.astype(int)
    out["holiday_factor"] = 1.0
    expected = pd.to_numeric(out["ref_count_weekday_adjusted"], errors="coerce")
    count = pd.to_numeric(out["transaction_count"], errors="coerce")
    monitored = out["monitoring_state"] == MONITORED
    for day in sorted(out.loc[holiday, "date"].unique()):
        rows = (out["date"] == day) & monitored & (expected > 0)
        if int(rows.sum()) < MIN_HOLIDAY_MERCHANTS:
            continue
        ratio = float(np.median(count[rows] / expected[rows]))
        if np.isfinite(ratio):
            out.loc[out["date"] == day, "holiday_factor"] = min(1.0, ratio)
    out["expected_count"] = expected * out["holiday_factor"]
    return out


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
