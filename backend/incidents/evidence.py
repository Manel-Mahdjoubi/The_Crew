"""
Evidence for incident correlation (E4): daily aggregates computed from the
processed data, never from the training labels.

Pure functions over pandas DataFrames: they read nothing from disk, so they
can be tested on small synthetic frames. The entry point (build_incidents.py)
loads the processed files and passes them in.

Every reference uses only days strictly before the day it describes:
- channel-day rejection: pooled declines / transactions over the previous
  28 calendar days (rolling window closed on the left, so the day itself is
  excluded);
- category-day and network-day volume: the sum of each merchant's
  `hist_mean_count_28d`, which data preparation already computes from past
  days only (shift(1) before the rolling mean).
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

REFERENCE_WINDOW_DAYS = 28   # calendar days before the day being described
MIN_REFERENCE_DAYS = 14      # days with transactions needed in the window before a reference exists
RATE_FLOOR = 0.005           # floor on the reference rate in the z-score, so a 0% history cannot divide by zero
DECLINED = "Declined"        # rejection = Declined / all transactions (D-008)

TRANSACTION_COLUMNS = ["merchant_id", "date", "payment_channel", "transaction_status"]
MERCHANT_DAY_COLUMNS = ["merchant_id", "date", "merchant_category", "history_days",
                        "transaction_count", "hist_mean_count_28d"]


@dataclass(frozen=True)
class Evidence:
    """All the aggregates the correlation rules need, computed once."""
    merchant_channel_day: pd.DataFrame  # merchant_id, date, payment_channel, transactions, declined
    channel_day: pd.DataFrame           # payment_channel, date, transactions, declined, rejection_rate,
                                        # reference_rate, reference_days, zscore, merchants_with_declines
    category_day: pd.DataFrame          # merchant_category, date, transaction_count, reference_count, merchants, activity_loss
    network_day: pd.DataFrame           # date, transaction_count, reference_count, merchants, activity_loss
    merchant_context: pd.DataFrame      # merchant_id, date, merchant_category, history_days, hist_mean_count_28d


def _require(frame: pd.DataFrame, columns: list[str], name: str) -> pd.DataFrame:
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise ValueError(f"{name} is missing column(s) {missing}")
    return frame[columns]  # only the needed columns: nothing else (e.g. card data) is carried along


def merchant_channel_day(transactions: pd.DataFrame) -> pd.DataFrame:
    """Transactions and declines per merchant, day and payment channel."""
    tx = _require(transactions, TRANSACTION_COLUMNS, "transactions")
    tx = tx.assign(declined=(tx["transaction_status"] == DECLINED).astype(int))
    return (tx.groupby(["merchant_id", "date", "payment_channel"])
              .agg(transactions=("declined", "size"), declined=("declined", "sum"))
              .reset_index())


def channel_day_rejection(merchant_channel: pd.DataFrame) -> pd.DataFrame:
    """Rejection rate per channel and day against the same channel's previous 28 days."""
    day = (merchant_channel.groupby(["payment_channel", "date"])
           .agg(transactions=("transactions", "sum"), declined=("declined", "sum"),
                merchants_with_declines=("declined", lambda s: int((s > 0).sum())))
           .reset_index())
    day["rejection_rate"] = day["declined"] / day["transactions"]

    parts = []
    window = f"{REFERENCE_WINDOW_DAYS}D"
    for _, rows in day.groupby("payment_channel", sort=True):
        rows = rows.sort_values("date").copy()
        by_day = rows.set_index(pd.to_datetime(rows["date"]))
        past_tx = by_day["transactions"].rolling(window, closed="left").sum()
        past_declined = by_day["declined"].rolling(window, closed="left").sum()
        past_days = by_day["transactions"].rolling(window, closed="left").count().fillna(0)
        reference = (past_declined / past_tx).where(past_days >= MIN_REFERENCE_DAYS)
        rows["reference_rate"] = reference.to_numpy()
        rows["reference_days"] = past_days.astype(int).to_numpy()
        parts.append(rows)
    day = pd.concat(parts, ignore_index=True) if parts else day.assign(reference_rate=np.nan, reference_days=0)

    p = day["reference_rate"].clip(lower=RATE_FLOOR)
    day["zscore"] = (day["rejection_rate"] - p) / np.sqrt(p * (1 - p) / day["transactions"])
    columns = ["payment_channel", "date", "transactions", "declined", "rejection_rate",
               "reference_rate", "reference_days", "zscore", "merchants_with_declines"]
    return day[columns].sort_values(["date", "payment_channel"], ignore_index=True)


def _volume(merchant_day: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Observed vs expected transactions, over merchant-days that have a reference.
    Merchants without a reference (e.g. brand-new) are left out of both sides."""
    with_reference = merchant_day[merchant_day["hist_mean_count_28d"].notna()]
    out = (with_reference.groupby(by)
           .agg(transaction_count=("transaction_count", "sum"),
                reference_count=("hist_mean_count_28d", "sum"),
                merchants=("merchant_id", "nunique"))
           .reset_index())
    reference = out["reference_count"].where(out["reference_count"] > 0)
    out["activity_loss"] = (reference - out["transaction_count"]) / reference  # 0.30 = 30% below expected
    return out


def category_day_volume(merchant_day: pd.DataFrame) -> pd.DataFrame:
    frame = _require(merchant_day, MERCHANT_DAY_COLUMNS, "merchant_day")
    return _volume(frame, ["merchant_category", "date"])


def network_day_volume(merchant_day: pd.DataFrame) -> pd.DataFrame:
    frame = _require(merchant_day, MERCHANT_DAY_COLUMNS, "merchant_day")
    return _volume(frame, ["date"])


def build_evidence(transactions: pd.DataFrame, merchant_day: pd.DataFrame) -> Evidence:
    mcd = merchant_channel_day(transactions)
    context = _require(merchant_day, MERCHANT_DAY_COLUMNS, "merchant_day")
    return Evidence(
        merchant_channel_day=mcd,
        channel_day=channel_day_rejection(mcd),
        category_day=category_day_volume(context),
        network_day=network_day_volume(context),
        merchant_context=context[["merchant_id", "date", "merchant_category", "history_days",
                                  "hist_mean_count_28d"]].copy(),
    )
