"""
Response models: the exact JSON shape of every endpoint (docs/contracts.md §5).

FastAPI returns only the fields declared here, so nothing undeclared (card
data, training labels) can reach a response by accident. `None` is sent as
JSON null and means "undefined or unknown", never 0.
"""

from pydantic import BaseModel, Field


# --- shared blocks -----------------------------------------------------------

class Activity(BaseModel):
    transaction_count: int
    accepted_count: int
    declined_count: int
    cancelled_count: int
    refunded_count: int
    rejection_rate: float | None = Field(description="Declined / all transactions; null without transactions")
    cancellation_rate: float | None
    refund_rate: float | None
    total_amount: float | None = Field(description="Sum of known amounts, all statuses")
    accepted_amount: float = Field(description="Sum of known amounts of Accepted transactions")
    missing_amount_count: int


class AppliedFilters(BaseModel):
    merchant_id: str | None
    start_date: str | None
    end_date: str | None
    category: str | None
    channel: str | None


class Period(BaseModel):
    start_date: str
    end_date: str


# --- /api/health and /api/filters ---------------------------------------------

class Health(BaseModel):
    status: str
    files: dict[str, int] = Field(description="Processed file name -> rows loaded")
    date_range: Period


class MerchantOption(BaseModel):
    merchant_id: str
    merchant_category: str


class Holiday(BaseModel):
    date: str
    name: str


class FilterOptions(BaseModel):
    merchants: list[MerchantOption]
    categories: list[str]
    channels: list[str]
    statuses: list[str]
    date_range: Period
    periods: dict[str, Period] = Field(description="'train' (labelled history) and 'test' (evaluation period)")
    holidays: list[Holiday] = Field(description="Public holidays inside date_range, from the cited calendar "
                                                "in backend/forecast/holidays.py (fixed-date holidays only)")


# --- /api/dashboard ---------------------------------------------------------

class Kpis(Activity):
    monitored_merchants: int
    active_merchants: int
    days: int
    merchant_days: int
    zero_activity_merchant_days: int


class DailyPoint(Activity):
    date: str
    active_merchants: int
    monitored_merchants: int


class Breakdown(Activity):
    share: float = Field(description="Share of the scope's transactions")


class ChannelBreakdown(Breakdown):
    payment_channel: str


class CategoryBreakdown(Breakdown):
    merchant_category: str


class StatusBreakdown(BaseModel):
    transaction_status: str
    transaction_count: int
    share: float
    total_amount: float | None


class Comparison(BaseModel):
    period: Period
    changes: dict[str, dict | None] = Field(
        description="Per indicator: previous value and change_pct (counts, amounts) "
                    "or difference_points (rates, in percentage points)")


class Dashboard(BaseModel):
    filters: AppliedFilters
    period: Period
    kpis: Kpis
    previous_period: Comparison | None = Field(
        description="Same indicators over the preceding period of equal length; null if it is outside the data")
    daily: list[DailyPoint]
    by_channel: list[ChannelBreakdown]
    by_category: list[CategoryBreakdown]
    by_status: list[StatusBreakdown]


# --- /api/merchants ----------------------------------------------------------

class MerchantSummary(Activity):
    merchant_id: str
    merchant_category: str
    first_seen_date: str
    has_training_history: int
    monitored_days: int
    active_days: int
    zero_activity_days: int
    last_activity_date: str | None
    avg_daily_transactions: float


class MerchantList(BaseModel):
    items: list[MerchantSummary]
    total: int


class MerchantDay(Activity):
    date: str
    day_of_week: str
    is_weekend: int
    split: str
    unique_cards: int | None = Field(description="Distinct cards (count only); null when a channel filter is set")
    hist_mean_count_28d: float | None = Field(description="Normal daily count over the previous 28 days (all channels)")
    hist_median_count_28d: float | None
    same_weekday_mean_count: float | None
    hist_rejection_rate_28d: float | None
    hist_mean_total_amount_28d: float | None


class MerchantDetail(BaseModel):
    merchant: MerchantSummary
    filters: AppliedFilters
    references_note: str
    daily: list[MerchantDay]
    by_channel: list[ChannelBreakdown]
    by_status: list[StatusBreakdown]


# --- /api/transactions -------------------------------------------------------

class Transaction(BaseModel):
    transaction_id: str
    merchant_id: str
    transaction_date: str
    date: str
    amount: float | None = Field(description="null when the original amount was missing")
    amount_is_missing: int
    amount_is_zero: int
    amount_is_negative: int
    payment_channel: str
    transaction_status: str
    merchant_category: str


class TransactionPage(BaseModel):
    items: list[Transaction]
    total: int
    limit: int
    offset: int
