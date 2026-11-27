"""GET /api/dashboard: network overview for the filtered scope."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends

from .. import metrics
from ..filters import Filters, common_filters, get_store
from ..schemas import Dashboard
from ..serialize import record, records
from ..store import DataStore

router = APIRouter(prefix="/api", tags=["dashboard"])


def _previous_period(store: DataStore, start: str, end: str):
    """The period of the same length just before [start, end], if inside the data."""
    first = date.fromisoformat(start)
    length = (date.fromisoformat(end) - first).days + 1
    prev_end = first - timedelta(days=1)
    prev_start = prev_end - timedelta(days=length - 1)
    if prev_start.isoformat() < store.date_range[0]:
        return None
    return prev_start.isoformat(), prev_end.isoformat()


@router.get("/dashboard", response_model=Dashboard, summary="Network KPIs, daily trend and breakdowns")
def dashboard(filters: Filters = Depends(common_filters), store: DataStore = Depends(get_store)):
    tx = filters.transactions(store.transactions)
    cal = filters.calendar(store.calendar)
    start = filters.start_date or store.date_range[0]
    end = filters.end_date or store.date_range[1]

    kpis = record(metrics.totals(tx, cal))
    comparison = None
    previous = _previous_period(store, start, end)
    if previous:
        before = Filters(filters.merchant_id, previous[0], previous[1], filters.category, filters.channel)
        prev = record(metrics.totals(before.transactions(store.transactions), before.calendar(store.calendar)))
        comparison = {"period": {"start_date": previous[0], "end_date": previous[1]},
                      "changes": metrics.compare(kpis, prev)}

    return {
        "filters": vars(filters),
        "period": {"start_date": start, "end_date": end},
        "kpis": kpis,
        "previous_period": comparison,
        "daily": records(metrics.daily(tx, cal)),
        "by_channel": records(metrics.breakdown(tx, "payment_channel")),
        "by_category": records(metrics.breakdown(tx, "merchant_category")),
        "by_status": records(metrics.breakdown(tx, "transaction_status")),
    }
