"""
The evidence base: every merchant-day with its observed indicators and its
"normal" references.

How a normal reference is calculated (specification §2.4)
---------------------------------------------------------
For merchant m on day d, a reference uses only days *before* d (no future
data) and leaves out:
- public holidays;
- days already known to be anomalous: training days labelled
  `is_anomaly = 1`, and any day passed in `exclude` (for example the
  detector's own earlier detections).

This fixes the limitation of the shared 28-day features (TEAM_DATA_HANDOFF
§5.1): an outage no longer pulls its own reference down.

| Indicator          | Reference (first available)                                       |
|--------------------|-------------------------------------------------------------------|
| transaction count  | median of the previous 28 days (>= 7 needed) x the network weekday |
|                    | factor -> median of the category's other merchants that day (new   |
|                    | merchant)                                                          |
| rejection rate     | declined / all over the previous 28 days -> category median        |
| total amount       | median daily total over the previous 28 days -> category median    |
| average payment    | known amounts / known-amount payments over the previous 28 days    |
| distinct cards     | median over the previous 28 days                                   |
| per channel        | mean daily count and declined rate per channel, previous 28 days   |

Medians are used for counts and amounts because they are robust: a single
extreme day does not move them. The network weekday factor corrects for the
weekly pattern (Friday and Saturday are busier). It equals the average
activity per merchant on the previous 4 same weekdays divided by the
previous 28 days, over all merchants' usable days. It is computed for the
whole network because one merchant has too few payments for a stable
weekday pattern of its own.
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .public_holidays import holiday_name

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"

WINDOW = 28
MIN_DAYS = 7
SAME_WEEKDAYS = 4       # weeks used for the network weekday factor
MIN_SAME_WEEKDAYS = 2

# channel name -> short key used in column names
CHANNELS = {
    "E-commerce (CIB / Edahabia)": "ecommerce",
    "TPE / POS Terminal": "pos_terminal",
    "Mobile App": "mobile_app",
    "Contactless / NFC": "contactless",
    "Bank Transfer / Virement": "bank_transfer",
    "Unknown": "unknown",
}

REFERENCE_METHODS = {
    "median_28d_weekday": ("its median day over the previous 28 days ({median}), adjusted for the usual {weekday} "
                           "level across the network (x{factor})"),
    "median_28d": "its median day over the previous 28 days",
    "category_median": "the median of other {category} merchants that day (it does not have enough history of its own yet)",
    "rate_28d": "its rate over the previous 28 days",
    "category_rate": "the median rate of other {category} merchants (it does not have enough history of its own yet)",
    "ticket_28d": "its average payment over the previous 28 days",
}
REFERENCE_SUFFIX = ", leaving out public holidays and days already identified as anomalous"


@dataclass
class EvidenceContext:
    days: pd.DataFrame                      # indexed by (merchant_id, date)
    transactions: pd.DataFrame
    excluded: set = field(default_factory=set)

    def row(self, merchant_id, date):
        try:
            return self.days.loc[(merchant_id, date)]
        except KeyError:
            raise KeyError(f"no merchant-day {merchant_id} {date} in the processed data") from None

    def same_day(self, date):
        return self.days.xs(date, level="date")


def _read(name, **kw):
    return pd.read_csv(PROCESSED / name if not isinstance(name, Path) else name,
                       dtype={"merchant_id": str, "date": str}, **kw)


def _past(frame, values, keys, window, min_periods, how):
    """Rolling statistic over previous rows only (shift(1)), per group."""
    shifted = values.groupby([frame[k] for k in keys]).shift(1)
    rolled = shifted.groupby([frame[k] for k in keys]).rolling(window, min_periods=min_periods)
    out = getattr(rolled, how)()
    return out.reset_index(level=list(range(len(keys))), drop=True).reindex(frame.index)


def build_context(processed_dir=PROCESSED, exclude=None, use_training_labels=True) -> EvidenceContext:
    """Load the processed data once and compute every reference.

    exclude: merchant-days to keep out of the references, as an iterable of
    (merchant_id, date) pairs or a DataFrame with merchant_id, date and
    optionally is_anomaly (rows with is_anomaly = 1 are used).
    """
    processed_dir = Path(processed_dir)
    train = _read(processed_dir / "train_merchant_day.csv")
    test = _read(processed_dir / "test_merchant_day.csv")
    days = pd.concat([train.assign(split="train"), test.assign(split="test")], ignore_index=True)
    tx_cols = ["merchant_id", "date", "transaction_date", "amount", "payment_channel", "transaction_status"]
    tx = pd.concat([_read(processed_dir / f"clean_{s}_transactions.csv", usecols=tx_cols) for s in ("train", "test")],
                   ignore_index=True)

    # Declined payments per channel per merchant-day.
    declined = (tx[tx["transaction_status"] == "Declined"]
                .assign(key=lambda t: t["payment_channel"].map(CHANNELS))
                .groupby(["merchant_id", "date", "key"]).size().unstack(fill_value=0))
    declined.columns = [f"declined_{c}" for c in declined.columns]
    days = days.merge(declined, left_on=["merchant_id", "date"], right_index=True, how="left")
    for key in CHANNELS.values():
        col = f"declined_{key}"
        days[col] = days[col].fillna(0).astype(int) if col in days else 0

    # Days kept out of every reference.
    excluded = set()
    if use_training_labels and "is_anomaly" in days:
        excluded |= set(zip(days.loc[days["is_anomaly"] == 1, "merchant_id"], days.loc[days["is_anomaly"] == 1, "date"]))
    if exclude is not None:
        if isinstance(exclude, pd.DataFrame):
            flagged = exclude[exclude["is_anomaly"] == 1] if "is_anomaly" in exclude else exclude
            excluded |= set(zip(flagged["merchant_id"].astype(str), flagged["date"].astype(str)))
        else:
            excluded |= {(str(m), str(d)) for m, d in exclude}
    days = days.drop(columns=["is_anomaly", "anomaly_type"], errors="ignore")  # labels are never evidence

    days = days.sort_values(["merchant_id", "date"], ignore_index=True)
    days["holiday"] = days["date"].map(holiday_name)
    days["excluded"] = [(m, d) in excluded for m, d in zip(days["merchant_id"], days["date"])]
    usable = days["holiday"].isna() & ~days["excluded"]
    m = ["merchant_id"]
    clean = lambda col: days[col].where(usable)

    days["ref_count_28d"] = _past(days, clean("transaction_count"), m, WINDOW, MIN_DAYS, "median")
    days["ref_count_mean_28d"] = _past(days, clean("transaction_count"), m, WINDOW, MIN_DAYS, "mean")
    days["ref_count_std_28d"] = _past(days, clean("transaction_count"), m, WINDOW, MIN_DAYS, "std")
    days["ref_days_used"] = _past(days, clean("transaction_count"), m, WINDOW, 1, "count").fillna(0).astype(int)
    days["ref_total_amount_28d"] = _past(days, clean("total_amount"), m, WINDOW, MIN_DAYS, "median")
    days["ref_cards_28d"] = _past(days, clean("unique_cards"), m, WINDOW, MIN_DAYS, "median")

    def pooled(num, den):
        top = _past(days, clean(num), m, WINDOW, MIN_DAYS, "sum")
        bottom = _past(days, clean(den), m, WINDOW, MIN_DAYS, "sum")
        return top / bottom.where(bottom > 0)

    days["ref_rejection_28d"] = pooled("declined_count", "transaction_count")
    days["ref_ticket_28d"] = pooled("total_amount", "amount_known_count")
    for key in CHANNELS.values():
        days[f"ref_ch_{key}_28d"] = _past(days, clean(f"channel_{key}_count"), m, WINDOW, MIN_DAYS, "mean")
        days[f"ref_decl_{key}_28d"] = pooled(f"declined_{key}", f"channel_{key}_count")

    # Network weekday factor, past days only: activity per usable merchant-day
    # on the previous 4 same weekdays / on the previous 28 days.
    network = (days[usable].groupby("date")["transaction_count"].mean()
               .reindex(sorted(days["date"].unique())).to_frame("per_merchant"))
    network["dow"] = pd.to_datetime(network.index).dayofweek
    window = network["per_merchant"].shift(1).rolling(WINDOW, min_periods=MIN_DAYS).mean()
    same = network.groupby("dow")["per_merchant"].transform(
        lambda s: s.shift(1).rolling(SAME_WEEKDAYS, min_periods=MIN_SAME_WEEKDAYS).mean())
    network["factor"] = (same / window).fillna(1.0)
    days["weekday_factor"] = days["date"].map(network["factor"])

    # The reference actually used for the count, with its method.
    days["ref_count"] = days["ref_count_28d"] * days["weekday_factor"]
    days["ref_count_method"] = np.where(days["ref_count_28d"].notna(), "median_28d_weekday", None)
    days["ref_rejection_method"] = np.where(days["ref_rejection_28d"].notna(), "rate_28d", None)

    # New merchants: fall back on the median of the category's other merchants that day.
    for ref, method, fallback in [("ref_count", "ref_count_method", "category_median"),
                                  ("ref_rejection_28d", "ref_rejection_method", "category_rate"),
                                  ("ref_total_amount_28d", None, None)]:
        category = days.groupby(["date", "merchant_category"])[ref].transform("median")
        missing = days[ref].isna() & category.notna()
        days.loc[missing, ref] = category[missing]
        if method:
            days.loc[missing, method] = fallback

    days = days.set_index(["merchant_id", "date"]).sort_index()
    return EvidenceContext(days=days, transactions=tx, excluded=excluded)
