"""GET /api/merchants and GET /api/merchants/{merchant_id}."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import metrics
from ..filters import Filters, common_filters, get_store, validate
from ..schemas import MerchantDetail, MerchantList
from ..serialize import page, records
from ..store import DataStore

router = APIRouter(prefix="/api", tags=["merchants"])

SortField = Literal["merchant_id", "transaction_count", "total_amount", "accepted_amount",
                    "rejection_rate", "zero_activity_days", "avg_daily_transactions"]
REFERENCE_COLUMNS = ["unique_cards", "hist_mean_count_28d", "hist_median_count_28d", "same_weekday_mean_count",
                     "hist_rejection_rate_28d", "hist_mean_total_amount_28d"]


@router.get("/merchants", response_model=MerchantList, summary="One summary row per merchant")
def list_merchants(
    filters: Filters = Depends(common_filters),
    store: DataStore = Depends(get_store),
    sort_by: SortField = Query("merchant_id"),
    order: Literal["asc", "desc"] = Query("asc"),
):
    table = metrics.merchant_summaries(filters.transactions(store.transactions),
                                       filters.calendar(store.calendar), store.merchants)
    if not table.empty:
        table = table.sort_values([sort_by, "merchant_id"], ascending=[order == "asc", True],
                                  na_position="last", ignore_index=True)
    return page(records(table), len(table))


@router.get("/merchants/{merchant_id}", response_model=MerchantDetail,
            summary="Merchant summary, daily series with historical references, breakdowns")
def merchant_detail(
    merchant_id: str,
    store: DataStore = Depends(get_store),
    start_date: str | None = Query(None, description="First day, inclusive (YYYY-MM-DD)"),
    end_date: str | None = Query(None, description="Last day, inclusive (YYYY-MM-DD)"),
    channel: str | None = Query(None, description="Payment channel, exact name"),
):
    if merchant_id not in store.merchants.index:
        raise HTTPException(status_code=404, detail=f"unknown merchant_id '{merchant_id}'")
    filters = validate(store, merchant_id=merchant_id, start_date=start_date, end_date=end_date, channel=channel)

    tx = filters.transactions(store.transactions)
    cal = filters.calendar(store.calendar)
    summary = metrics.merchant_summaries(tx, cal, store.merchants)
    if summary.empty:
        raise HTTPException(status_code=404, detail=f"{merchant_id} has no days in the selected period")

    day = metrics.merchant_daily(tx, cal).merge(
        cal[["merchant_id", "date", "day_of_week", "is_weekend", "split"] + REFERENCE_COLUMNS],
        on=["merchant_id", "date"], how="left")
    if filters.channel:
        day[REFERENCE_COLUMNS] = None  # the references describe all channels together
        note = "Historical references are hidden with a channel filter: they cover all channels."
    else:
        note = ("Historical references use only the days before each date (no future data). "
                "They include past anomalous days, so they can be pulled down after an outage.")

    return {
        "merchant": records(summary)[0],
        "filters": vars(filters),
        "references_note": note,
        "daily": records(day),
        "by_channel": records(metrics.breakdown(tx, "payment_channel")),
        "by_status": records(metrics.breakdown(tx, "transaction_status")),
    }
