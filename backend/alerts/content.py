"""
What an incident email says, built only from the pipeline outputs the dashboard already serves
(outputs/incidents.csv + incident_priority.csv, incident_members.csv, anomalies.csv).

Rules shared with the frontend notification centre (frontend/src/lib/notifications.ts):
- identity: split, type, scope, sorted merchants and start date, NOT the INC number, because
  E4 renumbers incident IDs whenever the detector output changes;
- severity: the detector's criticality of the incident's strongest seed day;
- MERCHANT_ATYPICAL incidents are informational (lower confidence): never emailed.
No card data exists in these files, and none is added here.
"""

import math
import re
from dataclasses import dataclass

import pandas as pd

INFORMATIONAL_TYPES = {"MERCHANT_ATYPICAL"}
EMAIL_SEVERITIES = ("critical", "high")
TYPE_LABELS = {
    "CHANNEL_REJECTION": "Channel rejection", "CATEGORY_ACTIVITY_LOSS": "Category activity loss",
    "MERCHANT_INTERRUPTION": "Merchant interruption", "MERCHANT_ACTIVITY_DROP": "Activity drop",
    "MERCHANT_REJECTION": "Rejection increase", "MERCHANT_SURGE": "Activity surge",
    "MERCHANT_ATYPICAL": "Atypical pattern",
}
INDICATOR_LABELS = {
    "transaction_count": "Transactions", "total_amount": "Total amount", "rejection_rate": "Rejection rate",
    "channel_rejection_rate": "Channel rejection rate", "category_transaction_count": "Category transactions",
    "member_transaction_count": "Members' transactions",
}
STATUS_LABELS = {"detected": "Detected", "active": "Active", "recovering": "Recovering", "resolved": "Resolved"}
PERIOD_LABELS = {"test": "Evaluation period", "train": "History period"}


@dataclass(frozen=True)
class IncidentAlert:
    identity: str
    incident_id: str
    incident_type: str
    type_label: str
    scope: str
    split: str
    period_label: str
    start_date: str
    end_date: str
    merchants: tuple[str, ...]
    channels: str | None
    severity: str | None
    status: str
    status_reason: str | None
    evidence: str | None
    reference_note: str | None
    explanation: str | None
    suggested_action: str | None
    estimated_affected_transactions: float | None
    eligible: bool
    ineligible_reason: str | None


# The detector's check codes, by the names the dashboard uses (frontend/src/lib/format.ts, plainText).
CHECK_NAMES = {"S1": "activity-drop", "S2": "surge", "S3": "rejection", "S4": "no-activity", "S5": "overall-pattern"}
_CODE_IN_BRACKETS = re.compile(r"\s*\(S[1-5](?:\s*[-–]\s*S[1-5])?(?:\s*[,;]\s*S[1-5](?:\s*[-–]\s*S[1-5])?)*\)")
_CODE = re.compile(r"\bS([1-5])\b")


def plain_text(s: str) -> str:
    """Texts written by the pipeline name the checks by code ("... rejected transactions (S3)"). As on the
    dashboard, a code in brackets is dropped (the words before it already say what it is) and any other code
    becomes the check's name. Nothing else in the text changes."""
    return _CODE.sub(lambda m: CHECK_NAMES[f"S{m.group(1)}"], _CODE_IN_BRACKETS.sub("", s))


def _text(v) -> str | None:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = plain_text(str(v).strip())
    return s or None


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def merchants_of(merchant_ids: str) -> tuple[str, ...]:
    return tuple(sorted(m.strip() for m in str(merchant_ids).split(";") if m.strip()))


def incident_identity(row) -> str:
    return ":".join(["inc", str(row["split"]), str(row["incident_type"]), str(row["scope"]),
                     "+".join(merchants_of(row["merchant_ids"])), str(row["start_date"])])


def format_value(indicator: str | None, value: float | None) -> str:
    if value is None:
        return "n/a"
    if indicator and "rate" in indicator:
        return f"{value * 100:.1f}%"
    if indicator == "total_amount":
        return f"{value:,.0f}"
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"


def strongest_seed(incident_id: str, members: pd.DataFrame, anomalies: pd.DataFrame | None):
    """The incident's highest-scoring seed member joined with its anomaly row (or None)."""
    seeds = members[(members["incident_id"] == incident_id) & (members["role"] == "seed")]
    if seeds.empty:
        return None
    top = seeds.sort_values(["anomaly_score", "date", "merchant_id"], ascending=[False, True, True]).iloc[0]
    if anomalies is None:
        return {"merchant_id": top["merchant_id"], "date": top["date"], "criticality": None, "explanation": None}
    match = anomalies[(anomalies["merchant_id"] == top["merchant_id"]) & (anomalies["date"] == top["date"])]
    row = match.iloc[0] if not match.empty else {}
    return {"merchant_id": top["merchant_id"], "date": top["date"],
            "criticality": _text(row.get("criticality")) if len(match) else None,
            "explanation": _text(row.get("explanation")) if len(match) else None}


def build_alert(incident, members: pd.DataFrame, anomalies: pd.DataFrame | None) -> IncidentAlert:
    """incident: one row of the API's joined incident table (incidents.csv + incident_priority.csv)."""
    incident_type = str(incident["incident_type"])
    seed = strongest_seed(str(incident["incident_id"]), members, anomalies)
    informational = incident_type in INFORMATIONAL_TYPES
    criticality = seed["criticality"] if seed else None
    severity = None if informational else (criticality if criticality in EMAIL_SEVERITIES else None)
    if informational:
        reason = "Atypical-pattern incidents are informational (lower confidence) and are not emailed."
    elif severity is None:
        reason = "This incident has no Critical or High severity, so no email alert is sent."
    else:
        reason = None

    indicator = _text(incident.get("evidence_indicator"))
    observed, reference = _num(incident.get("evidence_observed")), _num(incident.get("evidence_reference"))
    if informational or indicator is None or observed is None:
        evidence = None   # for S5, E4's display metric is not necessarily what the model used
    else:
        evidence = f"{INDICATOR_LABELS.get(indicator, indicator)}: {format_value(indicator, observed)}"
        if reference is not None:
            evidence += f" against a usual level of {format_value(indicator, reference)}"
    method = _text(incident.get("reference_method"))
    split = str(incident["split"])
    return IncidentAlert(
        identity=incident_identity(incident), incident_id=str(incident["incident_id"]),
        incident_type=incident_type, type_label=TYPE_LABELS.get(incident_type, incident_type),
        scope=str(incident["scope"]), split=split, period_label=PERIOD_LABELS.get(split, split),
        start_date=str(incident["start_date"]), end_date=str(incident["end_date"]),
        merchants=merchants_of(incident["merchant_ids"]), channels=_text(incident.get("channels")),
        severity=severity, status=str(incident.get("status") or ""), status_reason=_text(incident.get("status_reason")),
        evidence=evidence, reference_note=f"Reference: {method}" if evidence and method else None,
        explanation=seed["explanation"] if seed else None,
        suggested_action=_text(incident.get("suggested_action")),
        estimated_affected_transactions=_num(incident.get("estimated_affected_transactions")),
        eligible=reason is None, ineligible_reason=reason,
    )
