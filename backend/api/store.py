"""
Loads the cleaned datasets once, at startup, into memory.

The API reads only data/processed/ (cleaned, no card data). It never reads
the raw official CSVs. Model outputs (anomalies, incidents, forecast) are
not loaded yet; see backend/api/README.md, "Adding a model output".
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .config import PROCESSED_DIR

# Columns the API must never load, even if a future file contained them.
FORBIDDEN_COLUMNS = {"masked_pan"}
# Training labels are the organizers' answers, not detections: never served.
LABEL_COLUMNS = ["is_anomaly", "anomaly_type"]

TRANSACTION_COLUMNS = [
    "transaction_id", "merchant_id", "transaction_date", "date", "amount",
    "amount_is_missing", "amount_is_zero", "amount_is_negative",
    "payment_channel", "transaction_status", "merchant_category",
]
CALENDAR_COLUMNS = [
    "merchant_id", "date", "day_of_week", "is_weekend", "merchant_category",
    "merchant_first_seen_date", "has_training_history", "unique_cards",
    "hist_mean_count_28d", "hist_median_count_28d", "same_weekday_mean_count",
    "hist_rejection_rate_28d", "hist_mean_total_amount_28d",
]

STATUSES = ["Accepted", "Declined", "Cancelled", "Refunded"]
CHANNELS = [
    "E-commerce (CIB / Edahabia)", "TPE / POS Terminal", "Mobile App",
    "Contactless / NFC", "Bank Transfer / Virement", "Unknown",
]


class DataError(RuntimeError):
    """The processed files are missing or do not match the expected schema."""


@dataclass(frozen=True)
class DataStore:
    transactions: pd.DataFrame  # one row per clean transaction (train + test)
    calendar: pd.DataFrame      # one row per merchant-day, including zero-activity days
    merchants: pd.DataFrame     # one row per merchant, indexed by merchant_id
    periods: dict               # {"train": (first, last), "test": (first, last)}
    files: dict                 # file name -> rows loaded

    @property
    def date_range(self):
        return self.calendar["date"].min(), self.calendar["date"].max()

    @property
    def categories(self):
        return sorted(self.merchants["merchant_category"].unique())


def _read(path: Path, columns):
    if not path.exists():
        raise DataError(f"{path.name} not found in {path.parent}. Run: python backend/pipeline.py")
    header = set(pd.read_csv(path, nrows=0).columns)
    leaked = header & FORBIDDEN_COLUMNS
    if leaked:
        raise DataError(f"{path.name} contains forbidden column(s) {sorted(leaked)}; refusing to load it")
    missing = [c for c in columns if c not in header]
    if missing:
        raise DataError(f"{path.name} is missing column(s) {missing}; see docs/data_dictionary.md")
    return pd.read_csv(path, usecols=columns, dtype={"merchant_id": str, "date": str,
                                                     "transaction_date": str, "transaction_id": str})


def load_store(processed_dir: Path = PROCESSED_DIR) -> DataStore:
    processed_dir = Path(processed_dir)
    files, tx_parts, cal_parts, periods = {}, [], [], {}

    for split in ("train", "test"):
        tx_name, cal_name = f"clean_{split}_transactions.csv", f"{split}_merchant_day.csv"
        tx = _read(processed_dir / tx_name, TRANSACTION_COLUMNS).assign(split=split)
        cal = _read(processed_dir / cal_name, CALENDAR_COLUMNS).assign(split=split)
        files[tx_name], files[cal_name] = len(tx), len(cal)
        periods[split] = (cal["date"].min(), cal["date"].max())
        tx_parts.append(tx)
        cal_parts.append(cal)

    transactions = pd.concat(tx_parts, ignore_index=True).sort_values(["transaction_date", "transaction_id"], ignore_index=True)
    calendar = pd.concat(cal_parts, ignore_index=True).sort_values(["date", "merchant_id"], ignore_index=True)

    unknown_status = set(transactions["transaction_status"]) - set(STATUSES)
    unknown_channel = set(transactions["payment_channel"]) - set(CHANNELS)
    if unknown_status or unknown_channel:
        raise DataError(f"unexpected values: statuses {sorted(unknown_status)}, channels {sorted(unknown_channel)}")

    merchants = (calendar.groupby("merchant_id")
                 .agg(merchant_category=("merchant_category", "first"),
                      first_seen_date=("merchant_first_seen_date", "first"),
                      has_training_history=("has_training_history", "max"))
                 .sort_index())

    return DataStore(transactions=transactions, calendar=calendar, merchants=merchants,
                     periods=periods, files=files)
