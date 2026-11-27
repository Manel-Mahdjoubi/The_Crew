"""
GET /api/anomalies and GET /api/anomalies/{merchant_id}/{date}.

Serves the anomaly detector's predictions from outputs/anomalies.csv: model
output, never the training labels. The file is loaded on first use and
reloaded only when it changes on disk (e.g. after rerunning the pipeline).
"""

from datetime import date as Date
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, OUTPUTS_DIR
from ..filters import get_store, validate
from ..outputs.anomalies import FILE_NAME, load_anomalies
from ..schemas_anomalies import Anomaly, AnomalyPage
from ..serialize import page, record, records
from ..store import DataError, DataStore

router = APIRouter(prefix="/api", tags=["anomalies"])

FIELDS = list(Anomaly.model_fields)
NOTE = ("Model predictions from outputs/anomalies.csv, not the training labels. "
        "Train-period scores are not a clean holdout: the detector was fit on training days.")


def get_anomalies(request: Request, store: DataStore = Depends(get_store)) -> pd.DataFrame | None:
    """The anomaly table with each merchant's category, or None while the file does not exist.
    An invalid file is a server error (500), never an empty result."""
    state = request.app.state
    path = getattr(state, "outputs_dir", OUTPUTS_DIR) / FILE_NAME
    if not path.exists():
        return None
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = getattr(state, "anomalies_cache", None)
    if cached and cached[0] == key:
        return cached[1]
    try:
        frame = load_anomalies(path.parent)
        unknown = set(frame["merchant_id"]) - set(store.merchants.index)
        if unknown:
            raise DataError(f"{FILE_NAME} is invalid: merchant(s) not in the processed data {sorted(unknown)[:5]}")
    except DataError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    frame = frame.assign(merchant_category=frame["merchant_id"].map(store.merchants["merchant_category"]))
    state.anomalies_cache = (key, frame)
    return frame


def _bad(message):
    raise HTTPException(status_code=400, detail=message)


#: The anomaly taxonomy the detectors can emit (one type per signal S1-S5, plus NORMAL). A known
#: type is a valid filter even when the current file has no row of it -- e.g. ATYPICAL_PATTERN,
#: the S5 type, when the detector raised no S5 alert -- so it returns an empty page (HTTP 200),
#: exactly like `signal=S5`. Only a value outside this list and absent from the file is a 400.
KNOWN_ANOMALY_TYPES = frozenset({"NORMAL", "DROP_VOLUME", "ATYPICAL_SURGE", "SPIKE_AMOUNT",
                                 "SPIKE_DECLINED", "INTERRUPTION", "ATYPICAL_PATTERN"})


def _check_known(value, frame, column, always_known=frozenset()):
    if value is not None and frame is not None and value not in always_known \
            and value not in set(frame[column]):
        _bad(f"unknown {column} '{value}'; values in the file: {sorted(frame[column].unique())}")


@router.get("/anomalies", response_model=AnomalyPage, summary="Model-detected anomalies (paged)")
def list_anomalies(
    store: DataStore = Depends(get_store),
    frame: pd.DataFrame | None = Depends(get_anomalies),
    merchant_id: str | None = Query(None, description="Merchant, e.g. MER-1000"),
    start_date: str | None = Query(None, description="First day, inclusive (YYYY-MM-DD)"),
    end_date: str | None = Query(None, description="Last day, inclusive (YYYY-MM-DD)"),
    category: str | None = Query(None, description="Merchant category, exact name"),
    channel: str | None = Query(None, include_in_schema=False),
    split: Literal["test", "train", "all"] = Query("test", description="Period; train predictions are not a clean holdout"),
    is_anomaly: Literal["1", "0", "all"] = Query("1", description="1 = flagged days only, 0 = unflagged, all = every scored day"),
    signal: Literal["S1", "S2", "S3", "S4", "S5"] | None = Query(None),
    anomaly_type: str | None = Query(None, description="e.g. INTERRUPTION, SPIKE_DECLINED"),
    criticality: str | None = Query(None, description="critical, high, medium, low or none"),
    min_score: float | None = Query(None, ge=0, le=100, description="Minimum anomaly_score"),
    sort_by: Literal["anomaly_score", "date"] = Query("anomaly_score"),
    order: Literal["asc", "desc"] = Query("desc"),
    limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
):
    if channel is not None:
        _bad("channel is not supported here: anomalies are scored per merchant-day across all channels")
    filters = validate(store, merchant_id, start_date, end_date, category)
    _check_known(anomaly_type, frame, "anomaly_type", KNOWN_ANOMALY_TYPES)
    _check_known(criticality, frame, "criticality")
    if frame is None:
        return page([], 0, limit, offset) | {"note": NOTE}

    rows = filters.calendar(frame)  # merchant, period and category, as on every other endpoint
    if split != "all":
        rows = rows[rows["split"] == split]
    if is_anomaly != "all":
        rows = rows[rows["is_anomaly"] == int(is_anomaly)]
    if signal:
        rows = rows[rows["signal"] == signal]
    if anomaly_type:
        rows = rows[rows["anomaly_type"] == anomaly_type]
    if criticality:
        rows = rows[rows["criticality"] == criticality]
    if min_score is not None:
        rows = rows[rows["anomaly_score"] >= min_score]

    ascending = order == "asc"
    keys = [sort_by, "date", "merchant_id"] if sort_by == "anomaly_score" else ["date", "merchant_id"]
    rows = rows.sort_values(keys, ascending=[ascending] + [True] * (len(keys) - 1), ignore_index=True)
    return page(records(rows.iloc[offset: offset + limit], FIELDS), len(rows), limit, offset) | {"note": NOTE}


@router.get("/anomalies/{merchant_id}/{date}", response_model=Anomaly,
            summary="One scored merchant-day with its evidence and explanation")
def anomaly_detail(
    merchant_id: str,
    date: str,
    store: DataStore = Depends(get_store),
    frame: pd.DataFrame | None = Depends(get_anomalies),
):
    try:
        day = Date.fromisoformat(date).isoformat()
    except ValueError:
        _bad(f"date must be a date in YYYY-MM-DD format, got '{date}'")
    if merchant_id not in store.merchants.index:
        raise HTTPException(status_code=404, detail=f"unknown merchant_id '{merchant_id}'")
    if frame is None:
        raise HTTPException(status_code=404, detail=f"{FILE_NAME} does not exist yet. Run: python backend/pipeline.py")
    match = frame[(frame["merchant_id"] == merchant_id) & (frame["date"] == day)]
    if match.empty:
        raise HTTPException(status_code=404, detail=f"no scored day for {merchant_id} on {day}")
    return record(match.iloc[0][FIELDS].to_dict())
