"""
GET /api/incidents and GET /api/incidents/{incident_id}.

Serves E4's incidents joined with E3's priorities (outputs/incidents.csv +
outputs/incident_priority.csv on incident_id), plus E4's members with the
model's anomaly row for each member merchant-day. Files are loaded on first
use and reloaded only when they change on disk.
"""

from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, OUTPUTS_DIR
from ..filters import get_store, validate
from ..outputs.incidents import FILES, STATUSES, IncidentTables, load_incidents
from ..schemas_incidents import Incident, IncidentDetail, IncidentMember, IncidentPage
from ..serialize import page, record, records
from ..store import DataError, DataStore
from .anomalies import get_anomalies

router = APIRouter(prefix="/api", tags=["incidents"])

FIELDS = list(Incident.model_fields)
MEMBER_FIELDS = list(IncidentMember.model_fields)
ANOMALY_FIELDS = [f for f in MEMBER_FIELDS if f not in ("merchant_id", "date", "signal", "role", "anomaly_score")]
NOTE = ("Incidents group model-flagged merchant-days (E4); priority, status and actions come from E3. "
        "A shared incident is a possible correlation in daily data, not a confirmed cause. "
        "priority_score ranks incidents within each split and is not the model's anomaly criticality. "
        "estimated_affected_transactions is an approximate transaction count, not a financial loss. "
        "Statuses describe the last date of each split (status_as_of), not the present day.")


def get_incidents(request: Request, store: DataStore = Depends(get_store)) -> IncidentTables | None:
    """The joined incident tables, or None while no incident file exists.
    An incomplete or invalid set is a server error (500), never an empty result."""
    state = request.app.state
    folder = getattr(state, "outputs_dir", OUTPUTS_DIR)
    paths = [folder / name for name in FILES]
    if not any(p.exists() for p in paths):
        return None
    key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else (str(p), None, None)
                for p in paths)
    cached = getattr(state, "incidents_cache", None)
    if cached and cached[0] == key:
        return cached[1]
    try:
        tables = load_incidents(folder)
        members = set(tables.members["merchant_id"])
        unknown = members - set(store.merchants.index)
        if unknown:
            raise DataError(f"incident_members.csv is invalid: merchant(s) not in the processed data "
                            f"{sorted(unknown)[:5]}")
    except DataError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    state.incidents_cache = (key, tables)
    return tables


def _bad(message):
    raise HTTPException(status_code=400, detail=message)


@router.get("/incidents", response_model=IncidentPage, summary="Incident queue: E4 incidents with E3 priority (paged)")
def list_incidents(
    store: DataStore = Depends(get_store),
    tables: IncidentTables | None = Depends(get_incidents),
    split: Literal["test", "train", "all"] = Query("test", description="Ranks are computed within each split"),
    status: Literal["detected", "active", "recovering", "resolved"] | None = Query(None),
    scope: Literal["shared", "merchant"] | None = Query(None),
    incident_type: str | None = Query(None, description="e.g. CHANNEL_REJECTION, MERCHANT_INTERRUPTION"),
    min_priority: float | None = Query(None, ge=0, le=100, description="Minimum priority_score"),
    merchant_id: str | None = Query(None, description="Incidents that include this merchant"),
    start_date: str | None = Query(None, description="Incidents active on or after this day (YYYY-MM-DD)"),
    end_date: str | None = Query(None, description="Incidents active on or before this day (YYYY-MM-DD)"),
    sort_by: Literal["priority_rank", "priority_score", "start_date"] = Query("priority_rank"),
    order: Literal["asc", "desc"] = Query("asc"),
    limit: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(0, ge=0),
):
    filters = validate(store, merchant_id=merchant_id, start_date=start_date, end_date=end_date)
    if tables is None:
        return page([], 0, limit, offset) | {"note": NOTE}
    rows = tables.incidents
    if incident_type is not None and incident_type not in set(rows["incident_type"]):
        _bad(f"unknown incident_type '{incident_type}'; values in the file: {sorted(rows['incident_type'].unique())}")
    if split != "all":
        rows = rows[rows["split"] == split]
    if status:
        rows = rows[rows["status"] == status]
    if scope:
        rows = rows[rows["scope"] == scope]
    if incident_type:
        rows = rows[rows["incident_type"] == incident_type]
    if min_priority is not None:
        rows = rows[rows["priority_score"] >= min_priority]
    if filters.merchant_id:
        rows = rows[rows["merchant_ids"].str.split("; ").apply(lambda ids: filters.merchant_id in ids)]
    if filters.start_date:
        rows = rows[rows["end_date"] >= filters.start_date]       # overlaps the requested period
    if filters.end_date:
        rows = rows[rows["start_date"] <= filters.end_date]

    ascending = order == "asc"
    # Deterministic: the chosen key, then test before train, then incident_id.
    rows = rows.sort_values([sort_by, "split", "incident_id"], ascending=[ascending, True, True],
                            kind="stable", ignore_index=True)
    return page(records(rows.iloc[offset: offset + limit], FIELDS), len(rows), limit, offset) | {"note": NOTE}


@router.get("/incidents/{incident_id}", response_model=IncidentDetail,
            summary="One incident with its priority, evidence, members and their anomaly rows")
def incident_detail(
    incident_id: str,
    tables: IncidentTables | None = Depends(get_incidents),
    anomalies: pd.DataFrame | None = Depends(get_anomalies),
):
    if tables is None:
        raise HTTPException(status_code=404, detail="incident outputs do not exist yet. Run: python backend/pipeline.py")
    match = tables.incidents[tables.incidents["incident_id"] == incident_id]
    if match.empty:
        raise HTTPException(status_code=404, detail=f"unknown incident_id '{incident_id}'")
    members = tables.members[tables.members["incident_id"] == incident_id]
    if anomalies is not None:
        members = members.merge(anomalies[["merchant_id", "date"] + ANOMALY_FIELDS],
                                on=["merchant_id", "date"], how="left")
    else:
        members = members.assign(**{f: None for f in ANOMALY_FIELDS})   # unknown, never invented
    members = members.sort_values(["date", "merchant_id"], ignore_index=True)
    return record(match.iloc[0][FIELDS].to_dict()) | {"members": records(members, MEMBER_FIELDS), "note": NOTE}
