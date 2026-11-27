"""
GET /api/forecast, /api/forecast/merchants, /api/forecast/merchants/{merchant_id}
and /api/forecast/backtest: the 7-day activity forecast of extension E1.

Serves outputs/forecasts.csv, forecast_network.csv, forecast_backtest.csv and
forecast_summary.json, written by backend/forecast/forecast.py. The files are
loaded on first use and reloaded only when they change on disk (e.g. after
rerunning the forecast).
"""

from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..config import OUTPUTS_DIR
from ..filters import get_store, validate
from ..outputs.forecast import FILES, MERCHANT_ALERTS, ForecastTables, load_forecast
from ..schemas_forecast import (BacktestPage, BacktestRow, ForecastModelInfo, ForecastOverview, MerchantForecast,
                                MerchantForecastDay, MerchantForecastList, NetworkForecastDay)
from ..serialize import clean_value, records
from ..store import DataError, DataStore

router = APIRouter(prefix="/api", tags=["forecast"])

NETWORK_FIELDS = list(NetworkForecastDay.model_fields)
DAY_FIELDS = list(MerchantForecastDay.model_fields)
BACKTEST_FIELDS = list(BacktestRow.model_fields)
MODEL_FIELDS = list(ForecastModelInfo.model_fields)
NOTE = ("Expected normal activity for the days after the last data day (extension E1): what to expect if no "
        "operational anomaly happens. It is not a prediction of anomalies and not a guarantee. Ranges are 80% and "
        "95% prediction intervals. Measured accuracy: GET /api/forecast/backtest.")
BACKTEST_NOTE = ("Rolling-origin backtest: each forecast used only the days before its origin and was compared with "
                 "what happened. WAPE = sum of absolute errors / sum of actual transactions (lower is better). "
                 "Baselines have no interval, so their coverage is null.")


def get_forecast(request: Request, store: DataStore = Depends(get_store)) -> ForecastTables | None:
    """The forecast tables, or None while no forecast file exists.
    An incomplete or invalid set is a server error (500), never an empty result."""
    state = request.app.state
    folder = getattr(state, "outputs_dir", OUTPUTS_DIR)
    paths = [folder / name for name in FILES]
    if not any(p.exists() for p in paths):
        return None
    key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else (str(p), None, None)
                for p in paths)
    cached = getattr(state, "forecast_cache", None)
    if cached and cached[0] == key:
        return cached[1]
    try:
        tables = load_forecast(folder)
        unknown = set(tables.merchants["merchant_id"]) - set(store.merchants.index)
        if unknown:
            raise DataError(f"forecasts.csv is invalid: merchant(s) not in the processed data {sorted(unknown)[:5]}")
    except DataError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    state.forecast_cache = (key, tables)
    return tables


def _codes(text):
    return [c.strip() for c in str(text).split(";") if c.strip()] if isinstance(text, str) else []


def _merchant_entries(rows: pd.DataFrame) -> list[dict]:
    entries = []
    for merchant_id, days in rows.groupby("merchant_id", sort=False):
        codes = list(dict.fromkeys(c for text in days["alerts"] for c in _codes(text)))
        messages = days["alert_message"].dropna()
        amounts = days["forecast_amount"]
        first = days.iloc[0]
        entries.append({
            "merchant_id": merchant_id,
            "merchant_category": first["merchant_category"],
            "history_days": int(first["history_days"]),
            "normal_days": int(first["normal_days"]),
            "expected_transactions_7d": round(float(days["forecast_count"].sum()), 4),
            "expected_amount_7d": None if amounts.isna().any() else round(float(amounts.sum()), 2),
            "alerts": codes,
            "alert_message": messages.iloc[0] if len(messages) else None,
            "days": records(days, DAY_FIELDS),
        })
    return entries


@router.get("/forecast", response_model=ForecastOverview, summary="Network forecast for the next days, model info")
def forecast_overview(tables: ForecastTables | None = Depends(get_forecast)):
    if tables is None:
        return {"available": False, "origin": None, "horizon_days": None, "method": None, "network": [],
                "expected_transactions_total": None, "expected_amount_total": None,
                "model": None, "merchants_with_alerts": 0, "alert_counts": {}, "note": NOTE}
    summary = tables.summary
    per_merchant = tables.merchants.groupby("merchant_id")["alerts"].apply(
        lambda s: set(c for text in s for c in _codes(text)))
    counts = {code: int(sum(code in codes for codes in per_merchant)) for code in sorted(MERCHANT_ALERTS)}
    return {
        "available": True,
        "origin": summary["origin"],
        "horizon_days": int(summary["horizon_days"]),
        "method": summary["chosen_method"],
        "network": records(tables.network, NETWORK_FIELDS),
        "expected_transactions_total": round(float(tables.network["forecast_count"].sum()), 2),
        "expected_amount_total": None if tables.network["forecast_amount"].isna().any()
        else round(float(tables.network["forecast_amount"].sum()), 2),
        "model": {k: clean_value(summary.get(k)) if not isinstance(summary.get(k), (dict, list)) else summary[k]
                  for k in MODEL_FIELDS if k in summary},
        "merchants_with_alerts": int(sum(bool(codes) for codes in per_merchant)),
        "alert_counts": {code: n for code, n in counts.items() if n},
        "note": NOTE,
    }


@router.get("/forecast/merchants", response_model=MerchantForecastList,
            summary="7-day forecast per merchant, with alerts")
def forecast_merchants(
    store: DataStore = Depends(get_store),
    tables: ForecastTables | None = Depends(get_forecast),
    merchant_id: str | None = Query(None, description="Merchant, e.g. MER-1000"),
    category: str | None = Query(None, description="Merchant category, exact name"),
    alert: str | None = Query(None, description=f"Only merchants with this alert: {', '.join(sorted(MERCHANT_ALERTS))}"),
    sort_by: Literal["merchant_id", "expected_transactions_7d", "expected_amount_7d"] = Query("merchant_id"),
    order: Literal["asc", "desc"] = Query("asc"),
):
    validate(store, merchant_id=merchant_id, category=category)
    if alert is not None and alert not in MERCHANT_ALERTS:
        raise HTTPException(status_code=400, detail=f"unknown alert '{alert}'; one of {sorted(MERCHANT_ALERTS)}")
    if tables is None:
        return {"items": [], "total": 0, "note": NOTE}
    rows = tables.merchants
    if merchant_id:
        rows = rows[rows["merchant_id"] == merchant_id]
    if category:
        rows = rows[rows["merchant_category"] == category]
    items = _merchant_entries(rows)
    if alert:
        items = [i for i in items if alert in i["alerts"]]
    known = sorted((i for i in items if i[sort_by] is not None), key=lambda i: (i[sort_by], i["merchant_id"]),
                   reverse=order == "desc")
    items = known + [i for i in items if i[sort_by] is None]   # unknown values last
    return {"items": items, "total": len(items), "note": NOTE}


@router.get("/forecast/merchants/{merchant_id}", response_model=MerchantForecast,
            summary="One merchant's 7-day forecast")
def forecast_merchant(
    merchant_id: str,
    store: DataStore = Depends(get_store),
    tables: ForecastTables | None = Depends(get_forecast),
):
    if merchant_id not in store.merchants.index:
        raise HTTPException(status_code=404, detail=f"unknown merchant_id '{merchant_id}'")
    if tables is None:
        raise HTTPException(status_code=404, detail="the forecast does not exist yet. "
                                                    "Run: python backend/forecast/forecast.py")
    rows = tables.merchants[tables.merchants["merchant_id"] == merchant_id]
    if rows.empty:
        raise HTTPException(status_code=404, detail=f"no forecast for {merchant_id}")
    return _merchant_entries(rows)[0]


@router.get("/forecast/backtest", response_model=BacktestPage, summary="Measured accuracy of every forecast method")
def forecast_backtest(
    tables: ForecastTables | None = Depends(get_forecast),
    scope: Literal["merchant", "network"] | None = Query(None),
    subset: Literal["normal", "all", "holiday", "after_anomaly", "low_history"] | None = Query(None),
    horizon: Literal["all", "1", "2", "3", "4", "5", "6", "7"] | None = Query("all"),
    method: str | None = Query(None, description="One method, e.g. gamma_poisson_all"),
):
    if tables is None:
        return {"items": [], "total": 0, "chosen_method": None, "selection_rule": None,
                "backtest_origins": [], "note": BACKTEST_NOTE}
    rows = tables.backtest
    if method is not None and method not in set(rows["method"]):
        raise HTTPException(status_code=400, detail=f"unknown method '{method}'; one of {sorted(set(rows['method']))}")
    for column, value in [("scope", scope), ("subset", subset), ("horizon", horizon), ("method", method)]:
        if value is not None:
            rows = rows[rows[column] == value]
    summary = tables.summary
    return {"items": records(rows, BACKTEST_FIELDS), "total": len(rows),
            "chosen_method": summary["chosen_method"], "selection_rule": summary["selection_rule"],
            "backtest_origins": summary["backtest_origins"], "note": BACKTEST_NOTE}
