"""
The common filters of specification §2.1: merchant, period, category, channel.

`common_filters` is a FastAPI dependency: every endpoint that declares it
accepts the same query parameters, validated the same way. Invalid values
return HTTP 400 with {"detail": "..."}.
"""

from dataclasses import dataclass
from datetime import date

import pandas as pd
from fastapi import Depends, HTTPException, Query, Request

from .store import CHANNELS, DataStore


def get_store(request: Request) -> DataStore:
    return request.app.state.store


@dataclass(frozen=True)
class Filters:
    merchant_id: str | None = None
    start_date: str | None = None   # inclusive, YYYY-MM-DD
    end_date: str | None = None     # inclusive, YYYY-MM-DD
    category: str | None = None
    channel: str | None = None

    def transactions(self, tx: pd.DataFrame) -> pd.DataFrame:
        mask = pd.Series(True, index=tx.index)
        if self.channel:
            mask &= tx["payment_channel"] == self.channel
        return tx[mask & self._common(tx)]

    def calendar(self, cal: pd.DataFrame) -> pd.DataFrame:
        """Merchant-days in scope. The channel filter does not remove days:
        a day with no payment on that channel is a zero day for that channel."""
        return cal[self._common(cal)]

    def _common(self, frame):
        mask = pd.Series(True, index=frame.index)
        if self.merchant_id:
            mask &= frame["merchant_id"] == self.merchant_id
        if self.category:
            mask &= frame["merchant_category"] == self.category
        if self.start_date:
            mask &= frame["date"] >= self.start_date
        if self.end_date:
            mask &= frame["date"] <= self.end_date
        return mask


def _bad(message):
    raise HTTPException(status_code=400, detail=message)


def _iso(value, name):
    if value is None:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        _bad(f"{name} must be a date in YYYY-MM-DD format, got '{value}'")


def validate(store: DataStore, merchant_id=None, start_date=None, end_date=None,
             category=None, channel=None) -> Filters:
    start, end = _iso(start_date, "start_date"), _iso(end_date, "end_date")
    if start and end and start > end:
        _bad("start_date must be on or before end_date")
    if merchant_id and merchant_id not in store.merchants.index:
        _bad(f"unknown merchant_id '{merchant_id}'")
    if category and category not in store.categories:
        _bad(f"unknown category '{category}'; see GET /api/filters")
    if channel and channel not in CHANNELS:
        _bad(f"unknown channel '{channel}'; see GET /api/filters")
    return Filters(merchant_id or None, start, end, category or None, channel or None)


def common_filters(
    store: DataStore = Depends(get_store),
    merchant_id: str | None = Query(None, description="Merchant, e.g. MER-1000"),
    start_date: str | None = Query(None, description="First day, inclusive (YYYY-MM-DD)"),
    end_date: str | None = Query(None, description="Last day, inclusive (YYYY-MM-DD)"),
    category: str | None = Query(None, description="Merchant category, exact name"),
    channel: str | None = Query(None, description="Payment channel, exact name"),
) -> Filters:
    return validate(store, merchant_id, start_date, end_date, category, channel)
