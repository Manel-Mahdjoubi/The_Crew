"""
Indicator calculations. Pure functions over pandas DataFrames: no HTTP here,
so they can be tested directly.

All indicators are computed from the clean transactions, so every filter
(including channel) applies the same way everywhere. The merchant-day
calendar supplies the days with zero activity, which a group-by on
transactions would lose.

Definitions (same as data_dictionary.md):
- rejection_rate    = Declined / all transactions (D-008). null when there are none.
- total_amount      = sum of known amounts, all statuses. null if there are
                      transactions but none has a known amount; 0 on a day without transactions.
- accepted_amount   = sum of known amounts of Accepted transactions.
"""

import numpy as np
import pandas as pd

from .store import STATUSES

COUNT_COLUMNS = ["transaction_count"] + [f"{s.lower()}_count" for s in STATUSES]
RATE_DECIMALS, AMOUNT_DECIMALS = 4, 2


def aggregate(tx: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Counts, rates and amounts per group (one row per group present in tx)."""
    if not by:
        tx = tx.assign(_all=0)
        by = ["_all"]
    grouped = tx.groupby(by)
    out = pd.DataFrame({"transaction_count": grouped.size()})
    status = tx.groupby(by + ["transaction_status"]).size().unstack(fill_value=0)
    for s in STATUSES:
        out[f"{s.lower()}_count"] = status[s] if s in status else 0
    out["total_amount"] = grouped["amount"].sum(min_count=1)
    accepted = tx[tx["transaction_status"] == "Accepted"].groupby(by)["amount"].sum()
    out["accepted_amount"] = accepted.reindex(out.index).fillna(0.0)
    out["missing_amount_count"] = grouped["amount_is_missing"].sum()
    out["active_merchants"] = grouped["merchant_id"].nunique()
    return _finish(out)


def _finish(out: pd.DataFrame) -> pd.DataFrame:
    count = out["transaction_count"].where(out["transaction_count"] > 0)
    out["rejection_rate"] = (out["declined_count"] / count).round(RATE_DECIMALS)
    out["cancellation_rate"] = (out["cancelled_count"] / count).round(RATE_DECIMALS)
    out["refund_rate"] = (out["refunded_count"] / count).round(RATE_DECIMALS)
    out[["total_amount", "accepted_amount"]] = out[["total_amount", "accepted_amount"]].round(AMOUNT_DECIMALS)
    return out


def _on_calendar(tx: pd.DataFrame, keys: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """aggregate(), reindexed on `keys` so days without transactions appear with 0."""
    agg = aggregate(tx, by)
    full = keys[by].drop_duplicates().set_index(by)
    out = full.join(agg, how="left")
    zero = COUNT_COLUMNS + ["accepted_amount", "missing_amount_count", "active_merchants"]
    out[zero] = out[zero].fillna(0)
    no_tx = out["transaction_count"] == 0
    out.loc[no_tx, "total_amount"] = 0.0
    out[COUNT_COLUMNS + ["missing_amount_count", "active_merchants"]] = (
        out[COUNT_COLUMNS + ["missing_amount_count", "active_merchants"]].astype(int))
    return _finish(out)


def totals(tx: pd.DataFrame, calendar: pd.DataFrame) -> dict:
    """Headline indicators for a filtered scope."""
    row = _on_calendar(tx.assign(_scope=0), pd.DataFrame({"_scope": [0]}), ["_scope"]).iloc[0].to_dict()
    active_days = tx[["merchant_id", "date"]].drop_duplicates()
    row.update(
        monitored_merchants=int(calendar["merchant_id"].nunique()),
        days=int(calendar["date"].nunique()),
        merchant_days=int(len(calendar)),
        zero_activity_merchant_days=int(len(calendar) - len(active_days)),
    )
    return row


def daily(tx: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """One row per calendar day in scope, including days without transactions."""
    out = _on_calendar(tx, calendar, ["date"])
    out["monitored_merchants"] = calendar.groupby("date")["merchant_id"].nunique()
    return out.reset_index()


def merchant_daily(tx: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """One row per merchant-day in scope, including days without transactions."""
    return _on_calendar(tx, calendar, ["merchant_id", "date"]).reset_index()


def breakdown(tx: pd.DataFrame, column: str) -> pd.DataFrame:
    """Indicators per value of `column` (channel, category or status), with share of transactions."""
    if tx.empty:
        return pd.DataFrame(columns=[column, "transaction_count", "share"])
    out = aggregate(tx, [column]).reset_index()
    out["share"] = (out["transaction_count"] / out["transaction_count"].sum()).round(RATE_DECIMALS)
    return out.sort_values("transaction_count", ascending=False, ignore_index=True)


def merchant_summaries(tx: pd.DataFrame, calendar: pd.DataFrame, merchants: pd.DataFrame) -> pd.DataFrame:
    """One row per merchant in scope: activity over the filtered period."""
    if calendar.empty:
        return pd.DataFrame()
    per_day = merchant_daily(tx, calendar)
    grouped = per_day.groupby("merchant_id")
    out = grouped[COUNT_COLUMNS + ["accepted_amount", "missing_amount_count"]].sum()
    out["total_amount"] = grouped["total_amount"].sum(min_count=1)
    out["monitored_days"] = grouped.size()
    out["active_days"] = grouped["transaction_count"].apply(lambda s: int((s > 0).sum()))
    out["zero_activity_days"] = out["monitored_days"] - out["active_days"]
    out["last_activity_date"] = per_day[per_day["transaction_count"] > 0].groupby("merchant_id")["date"].max()
    out["avg_daily_transactions"] = (out["transaction_count"] / out["monitored_days"]).round(2)
    out = _finish(out)
    return merchants.join(out, how="inner").reset_index()


def compare(current: dict, previous: dict | None, keys=("transaction_count", "total_amount",
                                                         "accepted_amount", "rejection_rate")) -> dict | None:
    """Change of headline indicators vs the previous period of the same length."""
    if previous is None:
        return None
    change = {}
    for k in keys:
        a, b = current.get(k), previous.get(k)
        if a is None or b is None or (isinstance(b, float) and np.isnan(b)) or (isinstance(a, float) and np.isnan(a)):
            change[k] = None
        elif k.endswith("_rate"):
            change[k] = {"previous": b, "difference_points": round(100 * (a - b), 2)}
        else:
            change[k] = {"previous": b, "change_pct": round(100 * (a - b) / b, 2) if b else None}
    return change
