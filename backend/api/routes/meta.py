"""GET /api/health and GET /api/filters."""

from fastapi import APIRouter, Depends

from ..filters import get_store
from ..schemas import FilterOptions, Health
from ..serialize import records
from ..store import CHANNELS, STATUSES, DataStore

router = APIRouter(prefix="/api", tags=["meta"])


def _period(first_last):
    return {"start_date": first_last[0], "end_date": first_last[1]}


@router.get("/health", response_model=Health, summary="API status and loaded files")
def health(store: DataStore = Depends(get_store)):
    return {"status": "ok", "files": store.files, "date_range": _period(store.date_range)}


@router.get("/filters", response_model=FilterOptions, summary="Values available for the UI filters")
def filter_options(store: DataStore = Depends(get_store)):
    return {
        "merchants": records(store.merchants.reset_index(), ["merchant_id", "merchant_category"]),
        "categories": store.categories,
        "channels": CHANNELS,
        "statuses": STATUSES,
        "date_range": _period(store.date_range),
        "periods": {split: _period(p) for split, p in store.periods.items()},
    }
