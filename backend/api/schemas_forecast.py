"""
Response models for the forecast endpoints (extension E1, docs/contracts.md §6).

Kept separate from schemas.py so the forecast module never edits shared files.
Only the fields declared here can appear in a response. `None` is sent as JSON
null and means "undefined or unknown", never 0.
"""

from pydantic import BaseModel, Field


class ForecastBand(BaseModel):
    date: str
    day_of_week: str
    horizon: int = Field(description="1 = the day after the last data day ... 7")
    is_holiday: int
    holiday: str | None = Field(description="Algerian public holiday name; null otherwise")
    forecast_count: float = Field(description="Expected number of transactions if no operational anomaly happens")
    lower_80: float = Field(description="80% prediction interval, lower bound")
    upper_80: float
    lower_95: float = Field(description="95% prediction interval, lower bound")
    upper_95: float
    forecast_amount: float | None = Field(description="Expected transaction value (known amounts, all statuses)")
    amount_lower_80: float | None = Field(description="80% interval for the value, from backtest errors")
    amount_upper_80: float | None
    alerts: str | None = Field(description="Alert codes separated by '; '; null when there is no alert")
    alert_message: str | None = Field(description="Plain-language explanation of the alerts")


class NetworkForecastDay(ForecastBand):
    merchants: int = Field(description="Number of merchants included")


class MerchantForecastDay(ForecastBand):
    normal_level: float = Field(description="Usual level for that weekday, before any holiday effect")


class MerchantForecast(BaseModel):
    merchant_id: str
    merchant_category: str
    history_days: int = Field(description="Days of history used")
    normal_days: int = Field(description="Of which treated as normal (not anomalous, not a holiday)")
    expected_transactions_7d: float = Field(description="Sum of the 7 daily expected counts. "
                                                        "Daily intervals are not summed: that would be invalid")
    expected_amount_7d: float | None
    alerts: list[str] = Field(description="Distinct alert codes over the 7 days")
    alert_message: str | None = Field(description="Message of the first day with an alert")
    days: list[MerchantForecastDay]


class MerchantForecastList(BaseModel):
    items: list[MerchantForecast]
    total: int
    note: str


class ForecastModelInfo(BaseModel):
    chosen_method: str
    selection_rule: str
    backtest_origins: list[str]
    detector_output_available: bool = Field(description="outputs/anomalies.csv was found and compared")
    detector_flags_used: bool = Field(description="The chosen method keeps the detector's flagged days out of 'normal'")
    weekday_factors: dict[str, float]
    holiday_factor: float = Field(description="Network activity on past public holidays / expected")
    holiday_days_seen: int
    network_dispersion: float | None = None
    candidate_wape_normal_days: dict[str, float] = Field(description="Backtest WAPE of every candidate (lower is better)")
    excluded_merchant_days: dict[str, int] = Field(default_factory=dict)


class ForecastOverview(BaseModel):
    available: bool = Field(description="False while the forecast files do not exist yet")
    origin: str | None = Field(description="Last data day the forecast starts from")
    horizon_days: int | None
    method: str | None
    network: list[NetworkForecastDay]
    expected_transactions_total: float | None = Field(description="Sum of the network's daily expected counts "
                                                                   "over the horizon (intervals are not summed)")
    expected_amount_total: float | None
    model: ForecastModelInfo | None
    merchants_with_alerts: int
    alert_counts: dict[str, int] = Field(description="Alert code -> number of merchants")
    note: str


class BacktestRow(BaseModel):
    method: str
    scope: str = Field(description="merchant or network")
    subset: str = Field(description="normal, all, holiday, after_anomaly or low_history")
    horizon: str = Field(description="'all' or a horizon 1..7")
    n: int
    mae: float | None
    wape: float | None = Field(description="Sum |error| / sum actual (lower is better)")
    bias: float | None
    coverage_80: float | None = Field(description="Share of actual days inside the 80% interval; null for baselines")
    coverage_95: float | None
    width_80: float | None


class BacktestPage(BaseModel):
    items: list[BacktestRow]
    total: int
    chosen_method: str | None
    selection_rule: str | None
    backtest_origins: list[str]
    note: str
