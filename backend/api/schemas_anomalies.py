"""
Response models for the anomaly endpoints (docs/contracts.md §2 and §5).

Kept separate from schemas.py so the anomaly module never edits shared files.
Only the fields declared here can appear in a response. They are the columns
of outputs/anomalies.csv (model predictions) plus the merchant's category.
`None` is sent as JSON null and means "undefined or unknown", never 0.
"""

from pydantic import BaseModel, Field


class Anomaly(BaseModel):
    merchant_id: str
    merchant_category: str = Field(description="From the processed merchant data, for the category filter")
    date: str
    split: str = Field(description="'train' (labelled history, not a clean holdout) or 'test' (evaluation period)")
    anomaly_score: float = Field(description="Model score 0-100, higher = more unusual. Not a probability")
    is_anomaly: int = Field(description="Model decision (1 = flagged), from outputs/anomalies.csv, not a training label")
    criticality: str = Field(description="critical, high, medium, low or none (provisional bands on the score, D-017)")
    signal: str | None = Field(description="S1 drop, S2 surge, S3 rejection increase, S4 interruption, "
                                           "S5 atypical; null when not flagged")
    anomaly_type: str = Field(description="Model's type for the day; NORMAL when not flagged")
    indicator: str | None = Field(description="Main affected merchant-day indicator; null when not flagged")
    observed_value: float | None
    reference_value: float | None = Field(description="Normal reference; null when no reference exists")
    reference_method: str | None
    deviation_pct: float | None = Field(description="100 x (observed - reference) / reference; null if undefined")
    contributing_factors: str | None
    explanation: str | None = Field(description="Plain-language explanation; null when not flagged")


class AnomalyPage(BaseModel):
    items: list[Anomaly]
    total: int
    limit: int
    offset: int
    note: str
