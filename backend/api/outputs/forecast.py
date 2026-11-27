"""
Loads the activity-forecast outputs of extension E1 (docs/contracts.md §6):

    outputs/forecasts.csv          one row per merchant x forecast day
    outputs/forecast_network.csv   one row per forecast day, network-wide
    outputs/forecast_backtest.csv  measured accuracy of every method
    outputs/forecast_summary.json  chosen method and fitted parameters

The files are read, never written.

- None of the four files exists yet  -> returns None (endpoints show empty results).
- Some exist but not all, or any is invalid -> raises DataError (endpoints return 500).
  An incomplete or invalid set is never treated as "no forecast".
"""

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..store import FORBIDDEN_COLUMNS, DataError

MERCHANT_FILE, NETWORK_FILE = "forecasts.csv", "forecast_network.csv"
BACKTEST_FILE, SUMMARY_FILE = "forecast_backtest.csv", "forecast_summary.json"
FILES = (MERCHANT_FILE, NETWORK_FILE, BACKTEST_FILE, SUMMARY_FILE)

# Exact column lists written by backend/forecast/forecast.py. Only these are loaded.
MERCHANT_COLUMNS = [
    "merchant_id", "merchant_category", "date", "day_of_week", "horizon", "is_holiday", "holiday",
    "forecast_count", "lower_80", "upper_80", "lower_95", "upper_95", "normal_level",
    "forecast_amount", "amount_lower_80", "amount_upper_80",
    "history_days", "normal_days", "method", "origin", "alerts", "alert_message",
]
NETWORK_COLUMNS = [
    "date", "day_of_week", "horizon", "is_holiday", "holiday", "merchants",
    "forecast_count", "lower_80", "upper_80", "lower_95", "upper_95",
    "forecast_amount", "amount_lower_80", "amount_upper_80", "method", "origin", "alerts", "alert_message",
]
BACKTEST_COLUMNS = ["method", "scope", "subset", "horizon", "n", "mae", "wape", "bias",
                    "coverage_80", "coverage_95", "width_80"]
BAND = ["forecast_count", "lower_80", "upper_80", "lower_95", "upper_95"]
AMOUNTS = ["forecast_amount", "amount_lower_80", "amount_upper_80"]
MERCHANT_NUMERIC = ["horizon", "is_holiday", *BAND, "normal_level", *AMOUNTS, "history_days", "normal_days"]
NETWORK_NUMERIC = ["horizon", "is_holiday", "merchants", *BAND, *AMOUNTS]
BACKTEST_NUMERIC = ["n", "mae", "wape", "bias", "coverage_80", "coverage_95", "width_80"]
SUMMARY_KEYS = ["origin", "horizon_days", "chosen_method", "selection_rule", "backtest_origins",
                "detector_output_available", "detector_flags_used", "weekday_factors", "holiday_factor",
                "holiday_days_seen", "candidate_wape_normal_days"]

MERCHANT_ALERTS = {"expected_drop", "inactive_at_origin", "low_history", "holiday_unmodelled", "calendar_incomplete"}
NETWORK_ALERTS = {"expected_drop", "expected_peak", "possible_record", "holiday_unmodelled"}
SCOPES = {"merchant", "network"}
DATE_PATTERN = r"\d{4}-\d{2}-\d{2}"


@dataclass(frozen=True)
class ForecastTables:
    merchants: pd.DataFrame   # forecasts.csv
    network: pd.DataFrame     # forecast_network.csv
    backtest: pd.DataFrame    # forecast_backtest.csv
    summary: dict             # forecast_summary.json


def _invalid(name, message):
    raise DataError(f"{name} is invalid: {message}. Rerun: python backend/forecast/forecast.py")


def _read(path: Path, columns, numeric):
    name = path.name
    try:
        header = set(pd.read_csv(path, nrows=0).columns)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        _invalid(name, f"cannot be read as CSV ({exc})")
    leaked = header & FORBIDDEN_COLUMNS
    if leaked:
        _invalid(name, f"it contains forbidden column(s) {sorted(leaked)}; refusing to load it")
    missing = [c for c in columns if c not in header]
    if missing:
        _invalid(name, f"missing column(s) {missing}; see docs/contracts.md §6")
    text = [c for c in columns if c not in numeric]
    try:
        frame = pd.read_csv(path, usecols=columns, dtype={c: str for c in text})[columns]
    except (pd.errors.ParserError, ValueError) as exc:
        _invalid(name, f"cannot be parsed ({exc})")
    bad = [c for c in numeric if not pd.api.types.is_numeric_dtype(frame[c])]
    if bad:
        _invalid(name, f"column(s) {bad} are not numeric")
    return frame


def _check_days(frame, name):
    for column in ["date", "origin"]:
        text = frame[column].astype(str)
        valid = text.str.fullmatch(DATE_PATTERN) & pd.to_datetime(text, format="%Y-%m-%d", errors="coerce").notna()
        if not valid.all():
            _invalid(name, f"{column} must be valid dates written YYYY-MM-DD")
    required = ["date", "day_of_week", "horizon", "is_holiday", *BAND, "method", "origin"]
    empty = [c for c in required if frame[c].isna().any()]
    if empty:
        _invalid(name, f"empty values in required column(s) {empty}")
    if not frame["horizon"].between(1, 7).all() or not frame["is_holiday"].isin([0, 1]).all():
        _invalid(name, "horizon must be 1-7 and is_holiday 0 or 1")
    expected = pd.to_datetime(frame["origin"]) + pd.to_timedelta(frame["horizon"], unit="D")
    if (pd.to_datetime(frame["date"]) != expected).any():
        _invalid(name, "date must equal origin + horizon days")
    ordered = ((frame["lower_95"] <= frame["lower_80"]) & (frame["lower_80"] <= frame["upper_80"])
               & (frame["upper_80"] <= frame["upper_95"]) & (frame["lower_95"] >= 0)
               & frame["forecast_count"].between(frame["lower_80"] - 0.5, frame["upper_80"] + 0.5))
    if not ordered.all():
        _invalid(name, "intervals must be ordered lower_95 <= lower_80 <= forecast <= upper_80 <= upper_95")
    if frame["origin"].nunique() != 1 or frame["method"].nunique() != 1:
        _invalid(name, "all rows must share one origin and one method")


def _codes(series):
    return {c.strip() for text in series.dropna() for c in str(text).split(";") if c.strip()}


def load_forecast(outputs_dir: Path) -> ForecastTables | None:
    outputs_dir = Path(outputs_dir)
    present = [f for f in FILES if (outputs_dir / f).exists()]
    if not present:
        return None
    if len(present) < len(FILES):
        missing = [f for f in FILES if f not in present]
        raise DataError(f"forecast outputs are incomplete: {missing} not found. "
                        "Rerun: python backend/forecast/forecast.py")

    merchants = _read(outputs_dir / MERCHANT_FILE, MERCHANT_COLUMNS, MERCHANT_NUMERIC)
    network = _read(outputs_dir / NETWORK_FILE, NETWORK_COLUMNS, NETWORK_NUMERIC)
    backtest = _read(outputs_dir / BACKTEST_FILE, BACKTEST_COLUMNS, BACKTEST_NUMERIC)
    try:
        summary = json.loads((outputs_dir / SUMMARY_FILE).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        _invalid(SUMMARY_FILE, f"cannot be read as JSON ({exc})")
    if not isinstance(summary, dict) or [k for k in SUMMARY_KEYS if k not in summary]:
        _invalid(SUMMARY_FILE, f"it must contain the keys {SUMMARY_KEYS}")

    _check_days(merchants, MERCHANT_FILE)
    _check_days(network, NETWORK_FILE)
    if merchants[["merchant_id", "merchant_category", "history_days", "normal_days"]].isna().any().any():
        _invalid(MERCHANT_FILE, "empty merchant_id, merchant_category, history_days or normal_days")
    if merchants.duplicated(["merchant_id", "date"]).any():
        _invalid(MERCHANT_FILE, "duplicate merchant_id/date keys")
    if network.duplicated(["date"]).any():
        _invalid(NETWORK_FILE, "duplicate dates")
    origin = summary["origin"]
    if set(merchants["origin"]) != {origin} or set(network["origin"]) != {origin}:
        _invalid(SUMMARY_FILE, "its origin differs from the forecast files")
    if set(network["date"]) != set(merchants["date"]):
        _invalid(NETWORK_FILE, "its dates differ from forecasts.csv")
    totals = merchants.groupby("date")["forecast_count"].sum()
    if (network.set_index("date")["forecast_count"] - totals).abs().max() > 0.05:
        _invalid(NETWORK_FILE, "forecast_count must equal the sum of the merchants' forecasts")
    if not _codes(merchants["alerts"]) <= MERCHANT_ALERTS or not _codes(network["alerts"]) <= NETWORK_ALERTS:
        _invalid(MERCHANT_FILE, "unknown alert codes; see docs/contracts.md §6")
    if not set(backtest["scope"]) <= SCOPES or backtest[["method", "scope", "subset", "horizon", "n"]].isna().any().any():
        _invalid(BACKTEST_FILE, "scope must be merchant/network; method, subset, horizon and n are required")

    for frame, columns in [(merchants, ["horizon", "is_holiday", "history_days", "normal_days"]),
                           (network, ["horizon", "is_holiday", "merchants"]), (backtest, ["n"])]:
        for column in columns:
            frame[column] = frame[column].astype("int64")
    return ForecastTables(merchants=merchants.sort_values(["merchant_id", "date"], ignore_index=True),
                          network=network.sort_values("date", ignore_index=True),
                          backtest=backtest, summary=summary)
