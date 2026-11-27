"""
Loads the incident outputs (docs/contracts.md §4, §4b, §4c):

    outputs/incidents.csv          E4: one row per incident (shared or single-merchant)
    outputs/incident_members.csv   E4: the model-flagged merchant-days of each incident
    outputs/incident_priority.csv  E3: status, priority, rank, owner and action per incident

The files are read, never written. They are joined on incident_id.

- None of the three files exists yet  -> returns None (endpoints show empty results).
- Some exist but not all, or any is invalid -> raises DataError (endpoints return 500).
  An incomplete or invalid set is never treated as "no incidents".
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ..store import FORBIDDEN_COLUMNS, DataError

INCIDENTS_FILE, MEMBERS_FILE, PRIORITY_FILE = "incidents.csv", "incident_members.csv", "incident_priority.csv"
FILES = (INCIDENTS_FILE, MEMBERS_FILE, PRIORITY_FILE)

# Exact column lists of the contract. Only these are loaded.
INCIDENT_COLUMNS = [
    "incident_id", "scope", "incident_type", "split", "start_date", "end_date", "days",
    "merchant_count", "merchant_ids", "channels", "categories", "signals", "anomaly_count", "max_anomaly_score",
    "evidence_scope", "evidence_indicator", "evidence_observed", "evidence_reference", "reference_method",
    "evidence_zscore", "affected_merchants_on_channel", "low_history", "grouping_reason",
]
MEMBER_COLUMNS = ["incident_id", "merchant_id", "date", "signal", "anomaly_score", "role"]
PRIORITY_COLUMNS = [
    "incident_id", "split", "status", "status_as_of", "status_reason", "recovery_indicator", "frozen_reference",
    "estimated_affected_transactions", "estimate_basis", "impact", "urgency", "confidence", "actionability",
    "priority_score", "priority_rank", "suggested_owner", "suggested_action", "priority_reason",
]
INCIDENT_NUMERIC = ["days", "merchant_count", "anomaly_count", "max_anomaly_score", "evidence_observed",
                    "evidence_reference", "evidence_zscore", "affected_merchants_on_channel", "low_history"]
PRIORITY_NUMERIC = ["frozen_reference", "estimated_affected_transactions", "impact", "urgency", "confidence",
                    "actionability", "priority_score", "priority_rank"]
SPLITS = {"train", "test"}
SCOPES = {"shared", "merchant"}
STATUSES = ["detected", "active", "recovering", "resolved"]
ROLES = {"seed", "supporting"}
DATE_PATTERN = r"\d{4}-\d{2}-\d{2}"


@dataclass(frozen=True)
class IncidentTables:
    incidents: pd.DataFrame   # incidents.csv joined with incident_priority.csv, one row per incident_id
    members: pd.DataFrame     # incident_members.csv


def _invalid(name, message):
    raise DataError(f"{name} is invalid: {message}. Rerun: python backend/pipeline.py")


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
        _invalid(name, f"missing column(s) {missing}; see docs/contracts.md")
    text = [c for c in columns if c not in numeric]
    try:
        frame = pd.read_csv(path, usecols=columns, dtype={c: str for c in text})[columns]
    except (pd.errors.ParserError, ValueError) as exc:
        _invalid(name, f"cannot be parsed ({exc})")
    bad = [c for c in numeric if not pd.api.types.is_numeric_dtype(frame[c])]
    if bad:
        _invalid(name, f"column(s) {bad} are not numeric")
    return frame


def _check_dates(frame, columns, name):
    for column in columns:
        text = frame[column].astype(str)
        valid = text.str.fullmatch(DATE_PATTERN) & pd.to_datetime(text, format="%Y-%m-%d", errors="coerce").notna()
        if not valid.all():
            _invalid(name, f"{column} must be valid dates written YYYY-MM-DD")


def load_incidents(outputs_dir: Path) -> IncidentTables | None:
    outputs_dir = Path(outputs_dir)
    present = [f for f in FILES if (outputs_dir / f).exists()]
    if not present:
        return None
    if len(present) < len(FILES):
        missing = [f for f in FILES if f not in present]
        raise DataError(f"incident outputs are incomplete: {missing} not found. Rerun: python backend/pipeline.py")

    incidents = _read(outputs_dir / INCIDENTS_FILE, INCIDENT_COLUMNS, INCIDENT_NUMERIC)
    members = _read(outputs_dir / MEMBERS_FILE, MEMBER_COLUMNS, ["anomaly_score"])
    priority = _read(outputs_dir / PRIORITY_FILE, PRIORITY_COLUMNS, PRIORITY_NUMERIC)

    for frame, name, required in [(incidents, INCIDENTS_FILE, ["incident_id", "scope", "incident_type", "split",
                                                               "start_date", "end_date", "merchant_ids"]),
                                  (members, MEMBERS_FILE, MEMBER_COLUMNS),
                                  (priority, PRIORITY_FILE, ["incident_id", "split", "status", "status_as_of",
                                                             "priority_score", "priority_rank"])]:
        empty = [c for c in required if frame[c].isna().any()]
        if empty:
            _invalid(name, f"empty values in required column(s) {empty}")
    _check_dates(incidents, ["start_date", "end_date"], INCIDENTS_FILE)
    _check_dates(members, ["date"], MEMBERS_FILE)
    _check_dates(priority, ["status_as_of"], PRIORITY_FILE)
    if incidents["incident_id"].duplicated().any():
        _invalid(INCIDENTS_FILE, "duplicate incident_id")
    if priority["incident_id"].duplicated().any():
        _invalid(PRIORITY_FILE, "duplicate incident_id")
    if set(priority["incident_id"]) != set(incidents["incident_id"]):
        _invalid(PRIORITY_FILE, "its incident_ids differ from incidents.csv (exactly one priority row per incident)")
    if not set(members["incident_id"]) <= set(incidents["incident_id"]):
        _invalid(MEMBERS_FILE, "it references incident_ids that are not in incidents.csv")
    if members.duplicated(["merchant_id", "date"]).any():
        _invalid(MEMBERS_FILE, "a merchant-day belongs to more than one incident")
    if not set(incidents["split"]) <= SPLITS or not set(incidents["scope"]) <= SCOPES:
        _invalid(INCIDENTS_FILE, "split must be train/test and scope shared/merchant")
    if not set(priority["status"]) <= set(STATUSES):
        _invalid(PRIORITY_FILE, f"status must be one of {STATUSES}")
    if not set(members["role"]) <= ROLES:
        _invalid(MEMBERS_FILE, "role must be seed or supporting")

    joined = incidents.merge(priority, on="incident_id", how="inner", suffixes=("", "_priority"),
                             validate="one_to_one")
    if (joined["split"] != joined["split_priority"]).any():
        _invalid(PRIORITY_FILE, "an incident's split differs between incidents.csv and incident_priority.csv")
    joined = joined.drop(columns="split_priority")
    for column in ["days", "merchant_count", "anomaly_count", "affected_merchants_on_channel", "low_history",
                   "priority_rank"]:
        joined[column] = joined[column].astype("int64")
    return IncidentTables(incidents=joined, members=members)
