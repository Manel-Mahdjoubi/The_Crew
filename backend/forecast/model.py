"""
Short-term activity forecast (extension E1): the model.

What it predicts
----------------
The *expected normal* daily transaction count (and value) of each merchant
and of the whole network for the next days, with uncertainty intervals.
"Normal" means: if no operational anomaly happens. A forecast is therefore
also the reference an operator can compare tomorrow's activity with.

Model (per merchant m, day d)
-----------------------------
    count(m, d) ~ Poisson(level_m × weekday_factor[dow(d)] × holiday_factor)

- weekday_factor: one shared weekly shape (Friday/Saturday are busier),
  estimated from normal days of all merchants. Merchants have ~13 payments a
  day, too few to estimate a reliable weekly shape each.
- level_m: the merchant's normal daily level. It gets a Gamma prior centred
  on the merchant's category level, worth PRIOR_WEIGHT days of data. With a
  long history the merchant's own data dominates. A new merchant (MER-6060)
  starts near its category and moves to its own level as days accumulate.
- holiday_factor: network-wide ratio actual/expected on past public holidays.

The Gamma-Poisson posterior gives a Negative-Binomial predictive
distribution, so intervals widen automatically when history is short.

Which days are used to learn "normal"
-------------------------------------
Days that would drag the forecast toward an outage or a surge are excluded
from the fit (TEAM_DATA_HANDOFF.md §5 limitation 1):
1. public holidays (they are modelled separately);
2. days labelled `is_anomaly = 1` (training period only; labels are never
   used as inputs, only to keep anomalous days out of "normal");
3. days flagged `is_anomaly = 1` in outputs/anomalies.csv, if the AI team's
   detector has produced it;
4. a robust safety net that always runs: days whose count is extremely
   unlikely (tail probability < UNUSUAL_TAIL) under the merchant's median
   weekday-adjusted level. It catches interruptions and surges in the test
   period before or without the detector.

Everything is fitted only on the history passed in: the caller decides the
forecast origin, so backtests never see the future.
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from holidays import holiday_name

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"

UNUSUAL_TAIL = 0.001   # tail probability below which a day is not "normal"
PRIOR_WEIGHT = 2.0     # the category prior is worth 2 days of data
LOW_HISTORY_DAYS = 14  # fewer normal days than this -> "low_history" flag
INACTIVE_MIN_LEVEL = 3.0  # a merchant at 0 is "inactive" only if it normally has >= 3/day

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load_history(processed=PROCESSED, anomalies_path=OUTPUTS / "anomalies.csv"):
    """One row per merchant-day over train + test, with exclusion markers."""
    dtypes = {"merchant_id": str, "date": str}
    train = pd.read_csv(processed / "train_merchant_day.csv", dtype=dtypes)
    test = pd.read_csv(processed / "test_merchant_day.csv", dtype=dtypes)
    columns = ["merchant_id", "merchant_category", "date", "transaction_count",
               "total_amount", "amount_known_count"]
    hist = pd.concat([train[columns + ["is_anomaly"]].rename(columns={"is_anomaly": "label"}),
                      test[columns].assign(label=np.nan)], ignore_index=True)

    hist["detected"] = np.nan
    if anomalies_path is not None and Path(anomalies_path).exists():
        detected = pd.read_csv(anomalies_path, dtype=dtypes)
        if {"merchant_id", "date", "is_anomaly"} <= set(detected.columns):
            detected = detected[["merchant_id", "date", "is_anomaly"]].drop_duplicates(["merchant_id", "date"])
            hist = hist.drop(columns="detected").merge(
                detected.rename(columns={"is_anomaly": "detected"}),
                on=["merchant_id", "date"], how="left")

    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.rename(columns={"transaction_count": "count"})
    return add_calendar(hist).sort_values(["date", "merchant_id"]).reset_index(drop=True)


def add_calendar(frame):
    frame = frame.copy()
    frame["dow"] = frame["date"].dt.dayofweek
    frame["holiday"] = frame["date"].map(holiday_name)
    frame["is_holiday"] = frame["holiday"].notna()
    return frame


# ---------------------------------------------------------------------------
# Fitting
# ---------------------------------------------------------------------------

@dataclass
class Fit:
    origin: pd.Timestamp
    weekday_factors: np.ndarray          # 7 values, Monday first, mean 1
    merchants: pd.DataFrame              # one row per merchant
    holiday_factor: float
    holiday_days_seen: int
    network_dispersion: float
    window_days: int | None
    excluded: pd.DataFrame = field(repr=False)  # merchant-days kept out of "normal"


def _weekday_factors(rows):
    """Shared weekly shape: mean of count / merchant mean, per weekday."""
    if rows.empty:
        return np.ones(7)
    merchant_mean = rows.groupby("merchant_id")["count"].transform("mean")
    ratio = (rows["count"] / merchant_mean.where(merchant_mean > 0)).dropna()
    factors = ratio.groupby(rows.loc[ratio.index, "dow"]).mean().reindex(range(7))
    factors = factors.fillna(1.0).to_numpy()
    return factors / factors.mean()


def _unusual_days(hist, usable, factors):
    """Days whose count is implausible under the merchant's robust level."""
    adjusted = hist["count"] / factors[hist["dow"].to_numpy()]
    base = adjusted.where(usable).groupby(hist["merchant_id"]).transform("median")
    mu = base * factors[hist["dow"].to_numpy()]
    low = stats.poisson.cdf(hist["count"], mu)
    high = stats.poisson.sf(hist["count"] - 1, mu)
    return pd.Series((mu > 0) & ((low < UNUSUAL_TAIL) | (high < UNUSUAL_TAIL)), index=hist.index)


def fit(history, window_days=None, exclude_unusual=True, use_detector=True):
    """Fit the forecast model on `history` (all rows are treated as the past).

    use_detector: also keep days flagged in outputs/anomalies.csv out of
    "normal". False ignores the detector, to measure what it changes.
    """
    hist = history.reset_index(drop=True)
    origin = hist["date"].max()

    known_anomaly = hist["label"] == 1
    if use_detector:
        known_anomaly |= hist["detected"] == 1
    usable = ~hist["is_holiday"]
    if exclude_unusual:
        usable &= ~known_anomaly
    factors = _weekday_factors(hist[usable])
    unusual = pd.Series(False, index=hist.index)
    if exclude_unusual:
        unusual = _unusual_days(hist, usable, factors)
        usable &= ~unusual
        factors = _weekday_factors(hist[usable])

    weight = factors[hist["dow"].to_numpy()]
    in_window = usable.copy()
    if window_days is not None:
        in_window &= hist["date"] > origin - pd.Timedelta(days=window_days)

    w = hist[in_window].assign(weight=weight[in_window.to_numpy()])
    per = w.groupby("merchant_id").agg(
        events=("count", "sum"), exposure=("weight", "sum"), normal_days=("count", "size"),
        amount=("total_amount", "sum"), amount_known=("amount_known_count", "sum"))

    info = hist.groupby("merchant_id").agg(
        merchant_category=("merchant_category", "first"),
        first_date=("date", "min"), history_days=("date", "size"))
    merchants = info.join(per, how="left")
    merchants[["events", "exposure", "normal_days", "amount", "amount_known"]] = (
        merchants[["events", "exposure", "normal_days", "amount", "amount_known"]].fillna(0))

    # Category prior: median level of the category's merchants with enough data.
    own_level = (merchants["events"] / merchants["exposure"]).where(merchants["normal_days"] >= 7)
    network_level = own_level.median()
    category_level = own_level.groupby(merchants["merchant_category"]).transform("median").fillna(network_level)
    merchants["prior_level"] = category_level
    merchants["alpha"] = merchants["events"] + PRIOR_WEIGHT * category_level
    merchants["beta"] = merchants["exposure"] + PRIOR_WEIGHT
    merchants["level"] = merchants["alpha"] / merchants["beta"]

    # Average value per transaction (known amounts), with a category fallback.
    ticket = (merchants["amount"] / merchants["amount_known"]).where(merchants["amount_known"] >= 20)
    merchants["ticket"] = ticket.fillna(ticket.groupby(merchants["merchant_category"]).transform("median")).fillna(ticket.median())

    # Current state at the origin: consecutive days with no activity.
    def zero_streak(series):
        values = series.to_numpy()[::-1]
        return int(np.argmax(values != 0)) if (values != 0).any() else len(values)
    merchants["zero_streak"] = hist.sort_values("date").groupby("merchant_id")["count"].apply(zero_streak)

    # Holiday effect, estimated network-wide from past holidays only.
    holiday_rows = hist[hist["is_holiday"]]
    holiday_factor, holiday_days = 1.0, 0
    if not holiday_rows.empty:
        expected = holiday_rows["merchant_id"].map(merchants["level"]) * factors[holiday_rows["dow"].to_numpy()]
        if expected.sum() > 0:
            holiday_factor = float(holiday_rows["count"].sum() / expected.sum())
            holiday_days = int(holiday_rows["date"].nunique())

    # Network extra-Poisson variation, floor 1. Measured on every non-holiday
    # merchant-day (anomalies included): the network total really does contain
    # merchant outages and surges, so its interval must cover them too, while
    # the expected value stays "normal".
    spread = ~hist["is_holiday"]
    if window_days is not None:
        spread &= hist["date"] > origin - pd.Timedelta(days=window_days)
    nw = hist[spread].assign(mu=hist.loc[spread, "merchant_id"].map(merchants["level"]) * weight[spread.to_numpy()])
    daily = nw.groupby("date")[["count", "mu"]].sum()
    dispersion = float(max(1.0, ((daily["count"] - daily["mu"]) ** 2 / daily["mu"]).mean())) if len(daily) > 1 else 1.0

    excluded = hist.loc[~usable & ~hist["is_holiday"], ["merchant_id", "date", "count"]].assign(
        reason=np.where(known_anomaly[~usable & ~hist["is_holiday"]], "anomaly", "unusual_count"))

    return Fit(origin=origin, weekday_factors=factors, merchants=merchants,
               holiday_factor=holiday_factor, holiday_days_seen=holiday_days,
               network_dispersion=dispersion, window_days=window_days, excluded=excluded)


# ---------------------------------------------------------------------------
# Predicting
# ---------------------------------------------------------------------------

QUANTILES = [("lower_80", 0.10), ("upper_80", 0.90), ("lower_95", 0.025), ("upper_95", 0.975)]
NORMAL_Z = [("lower_80", -1.2816), ("upper_80", 1.2816), ("lower_95", -1.96), ("upper_95", 1.96)]


def forecast_days(model, horizon=7):
    """One row per merchant x forecast day, carrying the merchant's fitted attributes."""
    dates = pd.date_range(model.origin + pd.Timedelta(days=1), periods=horizon)
    rows = model.merchants.reset_index().merge(
        pd.DataFrame({"date": dates, "horizon": range(1, horizon + 1)}), how="cross")
    return add_calendar(rows)


def network_from(rows, dispersion):
    """Network forecast = sum of the merchants' expected counts. The interval
    uses the summed variances, widened by the network dispersion."""
    net = rows.groupby(["date", "horizon"], as_index=False).agg(
        forecast_count=("forecast_count", "sum"), variance=("variance", "sum"),
        forecast_amount=("forecast_amount", "sum"), merchants=("merchant_id", "size"))
    net = add_calendar(net)
    sd = np.sqrt(net["variance"] * dispersion)
    for name, z in NORMAL_Z:
        net[name] = np.clip(net["forecast_count"] + z * sd, 0, None).round()
    return net


def add_amount_bands(rows, net, amount_ratio=None):
    """80% interval for the value, from empirical actual/forecast ratios (backtest)."""
    for frame, scope in [(rows, "merchant"), (net, "network")]:
        q = (amount_ratio or {}).get(scope)
        frame["amount_lower_80"] = frame["forecast_amount"] * q[0] if q else np.nan
        frame["amount_upper_80"] = frame["forecast_amount"] * q[1] if q else np.nan


def predict(model, horizon=7, amount_ratio=None):
    """Forecast the `horizon` days after the origin.

    amount_ratio: optional {"merchant": (q10, q90), "network": (q10, q90)}
    empirical quantiles of actual/forecast value, from the backtest, used for
    the 80% interval of the transaction value.
    Returns (merchant_forecast, network_forecast) DataFrames.
    """
    rows = forecast_days(model, horizon)
    weight = model.weekday_factors[rows["dow"].to_numpy()] * np.where(rows["is_holiday"], model.holiday_factor, 1.0)
    p = rows["beta"] / (rows["beta"] + weight)
    dist = stats.nbinom(rows["alpha"], p)
    rows["forecast_count"] = rows["alpha"] * weight / rows["beta"]
    rows["variance"] = rows["forecast_count"] * (1 + weight / rows["beta"])
    for name, q in QUANTILES:
        rows[name] = dist.ppf(q)
    rows["forecast_amount"] = rows["forecast_count"] * rows["ticket"]
    rows["normal_level"] = rows["level"] * model.weekday_factors[rows["dow"].to_numpy()]

    net = network_from(rows, model.network_dispersion)
    add_amount_bands(rows, net, amount_ratio)
    return rows, net
