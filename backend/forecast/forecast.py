"""
Extension E1 - Short-term activity forecast ("Look Ahead"). Pipeline entry point.

    python backend/forecast/forecast.py        (from the repository root)

1. Loads the merchant-day history (train + test) from data/processed/ and,
   if present, the detector output outputs/anomalies.csv.
2. Runs a rolling-origin backtest of every candidate method (Gamma-Poisson
   variants and a gradient-boosting model) and two baselines, and selects the
   method with the lowest WAPE on normal days.
3. Fits the selected method on all history and forecasts the next 7 days
   for each merchant and for the network, with 80% / 95% intervals and
   operator alerts.

Outputs (all generated, never edited by hand):
- outputs/forecasts.csv          one row per merchant x forecast day
- outputs/forecast_network.csv   one row per forecast day, network-wide
- outputs/forecast_backtest.csv  backtest metrics of every method
- outputs/forecast_summary.json  chosen method and fitted parameters

No card data is read or written. Alert wording follows the operational
vocabulary only (expected drop, expected peak, inactivity).
"""

import json
import sys
import warnings

import numpy as np
import pandas as pd

import backtest as bt
import ml_model as ml
import model as fm
from holidays import calendar_is_complete

HORIZON = 7
PEAK_QUANTILE = 0.90       # network day among the busiest 10% observed -> expected_peak
DROP_RATIO = 0.80          # expected <= 80% of the usual level -> expected_drop


def _fmt(x):
    return f"{x:,.0f}"


def merchant_alerts(rows, model):
    codes, messages = [], []
    for r in rows.itertuples():
        c, m = [], []
        if r.is_holiday:
            if model.holiday_days_seen:
                c.append("expected_drop")
                m.append(f"{r.holiday}: activity expected about {_fmt(100 * (1 - model.holiday_factor))}% "
                         f"below a normal {r.date:%A}, based on {model.holiday_days_seen} past public holiday(s).")
            else:
                c.append("holiday_unmodelled")
                m.append(f"{r.holiday}: no past holiday in the history, so the forecast may be too high.")
        elif r.forecast_count <= DROP_RATIO * r.level:
            c.append("expected_drop")
            m.append(f"Expected activity ({_fmt(r.forecast_count)}) is well below this merchant's usual level ({r.level:.1f}/day).")
        if r.zero_streak >= 1 and r.level >= fm.INACTIVE_MIN_LEVEL:
            c.append("inactive_at_origin")
            m.append(f"No transactions in the last {r.zero_streak} day(s). The forecast shows the usual level "
                     f"if activity resumes; until then about {_fmt(r.forecast_count)} transactions/day are missing.")
        if r.history_days < fm.LOW_HISTORY_DAYS:
            c.append("low_history")
            m.append(f"Only {r.history_days} days of history: the forecast leans partly on the "
                     f"{r.merchant_category} category average and its interval is wider.")
        if not calendar_is_complete(r.date):
            c.append("calendar_incomplete")
            m.append("Islamic public holidays are not in the calendar for this date.")
        codes.append("; ".join(c))
        messages.append(" ".join(m))
    rows["alerts"], rows["alert_message"] = codes, messages
    return rows


def network_alerts(net, hist, model):
    daily = hist.groupby("date").agg(count=("count", "sum"), is_holiday=("is_holiday", "first"))
    normal_days = daily.loc[~daily["is_holiday"], "count"]
    peak_level = normal_days.quantile(PEAK_QUANTILE)
    record = daily["count"].max()
    usual = normal_days.median()
    codes, messages = [], []
    for r in net.itertuples():
        c, m = [], []
        if r.is_holiday and model.holiday_days_seen:
            c.append("expected_drop")
            m.append(f"{r.holiday}: about {_fmt(r.forecast_count)} transactions expected network-wide, "
                     f"vs a usual {_fmt(usual)}.")
        elif r.is_holiday:
            c.append("holiday_unmodelled")
            m.append(f"{r.holiday}: no past holiday in the history, so the forecast may be too high.")
        if r.forecast_count >= peak_level:
            c.append("expected_peak")
            m.append(f"About {_fmt(r.forecast_count)} transactions expected: among the busiest 10% of days "
                     f"observed (threshold {_fmt(peak_level)}).")
        if r.upper_95 > record:
            c.append("possible_record")
            m.append(f"The upper bound ({_fmt(r.upper_95)}) is above the busiest day observed ({_fmt(record)}).")
        codes.append("; ".join(c))
        messages.append(" ".join(m))
    net["alerts"], net["alert_message"] = codes, messages
    return net


def amount_ratios(preds_normal):
    ok = preds_normal[(preds_normal["forecast_amount"] > 0) & preds_normal["total_amount"].notna()]
    ratio = ok["total_amount"] / ok["forecast_amount"]
    return float(ratio.quantile(0.10)), float(ratio.quantile(0.90))


def main():
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    hist = fm.load_history()
    detector_available = bool(hist["detected"].notna().any())
    origins = bt.origins_for(hist, HORIZON)
    print(f"History: {hist['date'].min():%Y-%m-%d} -> {hist['date'].max():%Y-%m-%d}, "
          f"{hist['merchant_id'].nunique()} merchants; detector output available: {detector_available}")
    print(f"Backtest: {len(origins)} origins x {HORIZON} days, "
          f"{len(bt.MODEL_METHODS)} model variants + {len(bt.BASELINES)} baselines")

    preds, net_all = bt.run_all(hist, origins, HORIZON)
    metrics, scored = bt.evaluate(preds, bt.scoring_flags(hist))
    metrics = pd.concat([metrics, bt.network_metrics(net_all)], ignore_index=True)

    main_rows = metrics[(metrics["scope"] == "merchant") & (metrics["subset"] == "normal") & (metrics["horizon"] == "all")]
    candidates = main_rows[main_rows["method"].isin(bt.MODEL_METHODS)].sort_values(["wape", "method"])
    chosen = candidates.iloc[0]["method"]

    normal = scored[(scored["method"] == chosen) & ~scored["is_holiday"] & ~scored["anomalous"]]
    net_bt = net_all[net_all["method"] == chosen]
    net_normal = net_bt[~net_bt["is_holiday"]]
    ratios = {"merchant": amount_ratios(normal), "network": amount_ratios(net_normal)}

    merchants, network, model = bt.run_method(chosen, hist, HORIZON, ratios)
    config = bt.MODEL_CONFIGS.get(chosen, bt.MODEL_CONFIGS[bt.BASE_METHOD])
    detector_flags_used = detector_available and config.get("use_detector", True) and config.get("exclude_unusual", True)
    merchants = merchant_alerts(merchants, model)
    network = network_alerts(network, hist, model)

    merchants["method"] = network["method"] = chosen
    merchants["origin"] = network["origin"] = model.origin
    for frame in (merchants, network):
        frame["date"] = frame["date"].dt.strftime("%Y-%m-%d")
        frame["origin"] = frame["origin"].dt.strftime("%Y-%m-%d")
        frame["day_of_week"] = pd.to_datetime(frame["date"]).dt.day_name()
        frame["is_holiday"] = frame["is_holiday"].astype(int)
        frame["holiday"] = frame["holiday"].fillna("")

    merchant_cols = ["merchant_id", "merchant_category", "date", "day_of_week", "horizon", "is_holiday", "holiday",
                     "forecast_count", "lower_80", "upper_80", "lower_95", "upper_95", "normal_level",
                     "forecast_amount", "amount_lower_80", "amount_upper_80",
                     "history_days", "normal_days", "method", "origin", "alerts", "alert_message"]
    network_cols = ["date", "day_of_week", "horizon", "is_holiday", "holiday", "merchants",
                    "forecast_count", "lower_80", "upper_80", "lower_95", "upper_95",
                    "forecast_amount", "amount_lower_80", "amount_upper_80",
                    "method", "origin", "alerts", "alert_message"]
    merchants = merchants[merchant_cols].astype({"normal_days": int})

    fm.OUTPUTS.mkdir(exist_ok=True)
    merchants.sort_values(["merchant_id", "date"]).round(4).to_csv(fm.OUTPUTS / "forecasts.csv", index=False)
    network[network_cols].round(4).to_csv(fm.OUTPUTS / "forecast_network.csv", index=False)
    metrics.round(4).to_csv(fm.OUTPUTS / "forecast_backtest.csv", index=False)

    summary = {
        "origin": f"{model.origin:%Y-%m-%d}",
        "horizon_days": HORIZON,
        "chosen_method": chosen,
        "selection_rule": "lowest merchant-level WAPE on normal days in the rolling-origin backtest",
        "backtest_origins": [f"{origins[0]:%Y-%m-%d}", f"{origins[-1]:%Y-%m-%d}"],
        "detector_output_available": detector_available,
        "detector_flags_used": bool(detector_flags_used),
        "detector_flagged_days": int((hist["detected"] == 1).sum()),
        "candidate_wape_normal_days": {r.method: round(float(r.wape), 4) for r in candidates.itertuples()},
        "ml_alternative": {"name": ml.NAME, "estimator": "HistGradientBoostingRegressor", "parameters": ml.PARAMS,
                           "features": ml.FEATURES},
        "weekday_factors": dict(zip(fm.WEEKDAYS, np.round(model.weekday_factors, 4).tolist())),
        "holiday_factor": round(model.holiday_factor, 4),
        "holiday_days_seen": model.holiday_days_seen,
        "network_dispersion": round(model.network_dispersion, 4),
        "prior_weight_days": fm.PRIOR_WEIGHT,
        "unusual_tail_probability": fm.UNUSUAL_TAIL,
        "excluded_merchant_days": model.excluded["reason"].value_counts().to_dict(),
        "amount_ratio_q10_q90": ratios,
    }
    (fm.OUTPUTS / "forecast_summary.json").write_text(json.dumps(summary, indent=2))

    view = metrics[(metrics["subset"] == "normal") & (metrics["horizon"] == "all")]
    print("\nBacktest on normal days (lower WAPE is better):")
    print(view[["method", "scope", "n", "mae", "wape", "coverage_80", "coverage_95"]].round(3).to_string(index=False))
    print(f"\nChosen method: {chosen} (detector flags used: {bool(detector_flags_used)})")
    print(f"Forecast {network['date'].iloc[0]} -> {network['date'].iloc[-1]}: "
          f"{len(merchants)} merchant rows, {(merchants['alerts'] != '').sum()} with alerts")
    print("Wrote outputs/forecasts.csv, forecast_network.csv, forecast_backtest.csv, forecast_summary.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
