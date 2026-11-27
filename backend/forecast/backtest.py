"""
Rolling-origin backtest for the activity forecast (extension E1).

For every origin date t, each method sees only the days <= t and forecasts
t+1 ... t+7. The forecasts are compared with what actually happened.

Methods compared
----------------
- seasonal_naive     : same weekday last week (simple baseline)
- weekday_mean_4     : mean of the last 4 same weekdays (the shared feature
                       `same_weekday_mean_count`, used as a baseline)
- gamma_poisson_*    : the model in model.py, with different history windows
- gamma_poisson_all_no_exclusion : same model learning from every day,
                       including anomalies (shows why exclusion matters)
- gamma_poisson_all_no_detector : same model ignoring the detector's flags
                       (labels and the robust filter only), to measure what
                       outputs/anomalies.csv changes
- gradient_boosting  : the machine-learning alternative in ml_model.py

Every model method is scored on the same merchant-days, so the comparison is fair.

Scored subsets
--------------
- normal   : days that are not holidays and not anomalous. "Anomalous" here
             uses the labels, the detector output if present, and the robust
             filter computed on the full data. Using the full data only
             decides *which* days are scored; no method is fitted on it.
- all      : every day.
- holiday  : public holidays only.
- after_anomaly : normal days of merchants that had an anomalous day in
             the 14 days up to the origin (where a polluted history hurts).
- low_history : merchants with fewer than LOW_HISTORY_DAYS days of history
             at the origin (the new merchant).
"""

import numpy as np
import pandas as pd

import ml_model as ml
import model as fm

MIN_HISTORY_DAYS = 28
HORIZON = 7

MODEL_CONFIGS = {
    "gamma_poisson_all": dict(window_days=None, exclude_unusual=True),
    "gamma_poisson_56d": dict(window_days=56, exclude_unusual=True),
    "gamma_poisson_28d": dict(window_days=28, exclude_unusual=True),
    "gamma_poisson_14d": dict(window_days=14, exclude_unusual=True),
    "gamma_poisson_all_no_exclusion": dict(window_days=None, exclude_unusual=False),
    "gamma_poisson_all_no_detector": dict(window_days=None, exclude_unusual=True, use_detector=False),
}
BASE_METHOD = "gamma_poisson_all"          # its fit supplies the normal days and attributes of the ML model
MODEL_METHODS = list(MODEL_CONFIGS) + [ml.NAME]
BASELINES = ["seasonal_naive", "weekday_mean_4"]


def run_method(name, history, horizon=HORIZON, amount_ratio=None):
    """Forecast with any model method: (merchant_forecast, network_forecast, gamma-poisson fit)."""
    if name in MODEL_CONFIGS:
        model = fm.fit(history, **MODEL_CONFIGS[name])
        merchants, network = fm.predict(model, horizon, amount_ratio)
        return merchants, network, model
    if name == ml.NAME:
        model = fm.fit(history, **MODEL_CONFIGS[BASE_METHOD])
        merchants, network = ml.predict(history, model, horizon, amount_ratio)
        return merchants, network, model
    raise ValueError(f"unknown forecast method '{name}'")


def origins_for(hist, horizon=HORIZON):
    first, last = hist["date"].min(), hist["date"].max()
    return pd.date_range(first + pd.Timedelta(days=MIN_HISTORY_DAYS - 1), last - pd.Timedelta(days=horizon))


def _baseline(history, name, horizon):
    origin = history["date"].max()
    rows = []
    for h in range(1, horizon + 1):
        day = origin + pd.Timedelta(days=h)
        same = history[history["date"].dt.dayofweek == day.dayofweek]
        if name == "seasonal_naive":
            past = same[same["date"] == day - pd.Timedelta(days=7)]
            value = past.set_index("merchant_id")["count"]
        else:
            last4 = same[same["date"] >= day - pd.Timedelta(days=28)]
            value = last4.groupby("merchant_id")["count"].mean()
        rows.append(pd.DataFrame({"merchant_id": value.index, "date": day, "horizon": h,
                                  "forecast_count": value.to_numpy()}))
    return pd.concat(rows, ignore_index=True)


def run_all(hist, origins=None, horizon=HORIZON):
    """Backtest predictions joined with actuals: (merchant level, network level).

    Network predictions exist for the model methods only (the baselines have no interval).
    """
    origins = origins_for(hist, horizon) if origins is None else origins
    keep = ["merchant_id", "date", "horizon", "forecast_count", "lower_80", "upper_80",
            "lower_95", "upper_95", "forecast_amount"]
    merchant_parts, network_parts = [], []
    for origin in origins:
        past = hist[hist["date"] <= origin]
        fits = {}
        for name, config in MODEL_CONFIGS.items():
            fits[name] = fm.fit(past, **config)
            merchants, network = fm.predict(fits[name], horizon)
            merchant_parts.append(merchants[keep].assign(method=name, origin=origin))
            network_parts.append(network.assign(method=name, origin=origin))
        merchants, network = ml.predict(past, fits[BASE_METHOD], horizon)
        merchant_parts.append(merchants[keep].assign(method=ml.NAME, origin=origin))
        network_parts.append(network.assign(method=ml.NAME, origin=origin))
        for name in BASELINES:
            merchant_parts.append(_baseline(past, name, horizon).assign(method=name, origin=origin))
    preds = pd.concat(merchant_parts, ignore_index=True)

    actual = hist[["merchant_id", "date", "count", "total_amount", "is_holiday"]]
    preds = preds.merge(actual, on=["merchant_id", "date"], how="inner")  # merchant exists that day
    first_seen = preds["merchant_id"].map(hist.groupby("merchant_id")["date"].min())
    preds["history_days"] = (preds["origin"] - first_seen).dt.days + 1

    network_actual = hist.groupby("date").agg(count=("count", "sum"), total_amount=("total_amount", "sum"))
    network = pd.concat(network_parts, ignore_index=True).join(network_actual, on="date")
    return preds, network


def run(hist, origins=None, horizon=HORIZON):
    """Merchant-level backtest predictions joined with actuals."""
    return run_all(hist, origins, horizon)[0]


def scoring_flags(hist):
    """Per merchant-day: is it anomalous (for scoring)? Uses the full data."""
    model = fm.fit(hist, exclude_unusual=True)
    bad = model.excluded[["merchant_id", "date"]].assign(anomalous=True)
    flags = hist[["merchant_id", "date"]].merge(bad, how="left")
    flags["anomalous"] = flags["anomalous"].eq(True)
    return flags


def _metrics(frame):
    err = frame["forecast_count"] - frame["count"]
    out = {"n": len(frame), "mae": err.abs().mean(),
           "wape": err.abs().sum() / frame["count"].sum() if frame["count"].sum() else np.nan,
           "bias": err.sum() / frame["count"].sum() if frame["count"].sum() else np.nan}
    if frame["lower_80"].notna().all() and len(frame):
        out["coverage_80"] = frame["count"].between(frame["lower_80"], frame["upper_80"]).mean()
        out["coverage_95"] = frame["count"].between(frame["lower_95"], frame["upper_95"]).mean()
        out["width_80"] = (frame["upper_80"] - frame["lower_80"]).mean()
    return out


def evaluate(preds, flags):
    """Metrics per method, scope, subset and horizon."""
    preds = preds.merge(flags, on=["merchant_id", "date"], how="left")
    preds["anomalous"] = preds["anomalous"].eq(True)
    for col in ["lower_80", "upper_80", "lower_95", "upper_95", "history_days"]:
        if col not in preds:
            preds[col] = np.nan

    # Merchants that had an anomalous day in the 14 days up to the origin.
    bad = flags.loc[flags["anomalous"], ["merchant_id", "date"]].rename(columns={"date": "bad_date"})
    recent = preds[["merchant_id", "origin"]].drop_duplicates().merge(bad, on="merchant_id")
    recent = recent[(recent["bad_date"] <= recent["origin"]) & (recent["bad_date"] > recent["origin"] - pd.Timedelta(days=14))]
    recent = recent[["merchant_id", "origin"]].drop_duplicates().assign(recent_anomaly=True)
    preds = preds.merge(recent, on=["merchant_id", "origin"], how="left")
    preds["recent_anomaly"] = preds["recent_anomaly"].eq(True)
    normal = ~preds["is_holiday"] & ~preds["anomalous"]

    subsets = {
        "normal": normal,
        "all": pd.Series(True, index=preds.index),
        "holiday": preds["is_holiday"],
        "after_anomaly": normal & preds["recent_anomaly"],
        "low_history": normal & (preds["history_days"] < fm.LOW_HISTORY_DAYS),
    }
    rows = []
    for method, group in preds.groupby("method"):
        for subset, mask in subsets.items():
            part = group[mask.loc[group.index]]
            if part.empty:
                continue
            rows.append({"method": method, "scope": "merchant", "subset": subset, "horizon": "all", **_metrics(part)})
            if subset == "normal":
                for h, ph in part.groupby("horizon"):
                    rows.append({"method": method, "scope": "merchant", "subset": subset, "horizon": str(h), **_metrics(ph)})
    return pd.DataFrame(rows), preds


def network_metrics(network):
    """Network-level metrics per model method (network predictions from run_all)."""
    rows = []
    for method, net in network.groupby("method"):
        for subset, mask in {"normal": ~net["is_holiday"], "all": pd.Series(True, index=net.index),
                             "holiday": net["is_holiday"]}.items():
            if mask.any():
                rows.append({"method": method, "scope": "network", "subset": subset, "horizon": "all",
                             **_metrics(net[mask])})
    return pd.DataFrame(rows)
