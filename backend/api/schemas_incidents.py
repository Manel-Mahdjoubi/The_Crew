"""
Response models for the incident endpoints (docs/contracts.md §4, §4b, §4c and §5).

Kept separate from schemas.py so the incident module never edits shared files.
Field names are the exact CSV column names. `None` is sent as JSON null and
means "undefined or unknown", never 0.

Three kinds of values are mixed here and must stay distinguishable:
- facts computed from the data (dates, counts, evidence_observed, evidence_reference);
- estimates (estimated_affected_transactions: approximate transactions, not a financial loss);
- explanations (grouping_reason, status_reason, priority_reason, suggested_action).
"""

from pydantic import BaseModel, Field


class Incident(BaseModel):
    # --- E4: incidents.csv -------------------------------------------------------------
    incident_id: str
    scope: str = Field(description="'shared' (possible shared incident, several merchants) or 'merchant'")
    incident_type: str
    split: str = Field(description="'train' or 'test'; status and rank are computed within the split")
    start_date: str
    end_date: str
    days: int = Field(description="Inclusive calendar span (daily data)")
    merchant_count: int = Field(description="Model-flagged member merchants")
    merchant_ids: str = Field(description="Member merchants, separated by '; '")
    channels: str | None
    categories: str | None
    signals: str | None
    anomaly_count: int
    max_anomaly_score: float = Field(description="Highest model anomaly_score among seed members; "
                                                 "not an incident confidence")
    evidence_scope: str | None = Field(description="channel_network, category or merchant")
    evidence_indicator: str | None
    evidence_observed: float | None
    evidence_reference: float | None
    reference_method: str | None
    evidence_zscore: float | None = Field(description="Channel incidents only")
    affected_merchants_on_channel: int = Field(description="Merchants with at least one declined transaction on "
                                                           "the channel on the incident date(s); not members, "
                                                           "not proven affected. 0 for other incidents")
    low_history: int
    grouping_reason: str | None
    # --- E3: incident_priority.csv ----------------------------------------------------------
    status: str = Field(description="detected, active, recovering or resolved, as of status_as_of")
    status_as_of: str = Field(description="Last date of the incident's split (not the present day)")
    status_reason: str | None
    recovery_indicator: str | None
    frozen_reference: float | None
    estimated_affected_transactions: float | None = Field(description="Estimate: approximate transactions, "
                                                                      "not a financial loss")
    estimate_basis: str | None
    impact: float
    urgency: float
    confidence: float = Field(description="Strength of the incident's evidence; not the model's anomaly_score")
    actionability: float
    priority_score: float = Field(description="E3 operational priority 0-100; not the anomaly criticality")
    priority_rank: int = Field(description="Strict rank within the split (1 = handle first)")
    suggested_owner: str | None = Field(description="Unconfirmed descriptive role, not a SATIM job title")
    suggested_action: str | None
    priority_reason: str | None


class IncidentPage(BaseModel):
    items: list[Incident]
    total: int
    limit: int
    offset: int
    note: str


class IncidentMember(BaseModel):
    # --- incident_members.csv -----------------------------------------------------------
    merchant_id: str
    date: str
    signal: str
    role: str = Field(description="'seed' defines the incident; 'supporting' is an adjacent S5 day")
    anomaly_score: float = Field(description="The model's score for this merchant-day")
    # --- anomalies.csv for the same merchant-day (null if the anomaly output is missing) ---
    merchant_category: str | None
    is_anomaly: int | None
    criticality: str | None = Field(description="Model criticality of this merchant-day; not the E3 priority")
    anomaly_type: str | None
    indicator: str | None
    observed_value: float | None
    reference_value: float | None
    reference_method: str | None
    deviation_pct: float | None
    contributing_factors: str | None
    explanation: str | None


class IncidentDetail(Incident):
    members: list[IncidentMember]
    note: str
