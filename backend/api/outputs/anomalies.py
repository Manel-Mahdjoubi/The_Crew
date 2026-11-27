"""
Loads outputs/anomalies.csv, the anomaly detector's predictions (docs/contracts.md §2).

These are MODEL PREDICTIONS for every scored merchant-day (train and test).
This module reads only that one file. It never reads the training labels
(data/processed/clean_train_labels.csv, or the label columns of the
merchant-day files), even though the model output uses the same column names
`is_anomaly` and `anomaly_type`.

- The file does not exist yet  -> returns None (endpoints show empty results).
- The file exists but is invalid -> raises DataError (endpoints return HTTP 500).
  An invalid file is never treated as "no anomalies".
"""

from pathlib import Path

import pandas as pd

from ..store import FORBIDDEN_COLUMNS, DataError

FILE_NAME = "anomalies.csv"

# The 15 contract columns, in contract order. Only these are loaded, so a
# column added to the CSV later can never reach a response by accident.
COLUMNS = [
    "merchant_id", "date", "split", "anomaly_score", "is_anomaly", "criticality",
    "signal", "anomaly_type", "indicator", "observed_value", "reference_value",
    "reference_method", "deviation_pct", "contributing_factors", "explanation",
]
NUMERIC_COLUMNS = ["anomaly_score", "observed_value", "reference_value", "deviation_pct"]
TEXT_COLUMNS = [c for c in COLUMNS if c not in NUMERIC_COLUMNS + ["is_anomaly"]]
REQUIRED_VALUES = ["merchant_id", "date", "split", "anomaly_score", "is_anomaly", "criticality", "anomaly_type"]
SPLITS = {"train", "test"}
SIGNALS = ["S1", "S2", "S3", "S4", "S5"]


def _invalid(message):
    raise DataError(f"{FILE_NAME} is invalid: {message}. Rerun: python backend/pipeline.py")


def load_anomalies(outputs_dir: Path) -> pd.DataFrame | None:
    path = Path(outputs_dir) / FILE_NAME
    if not path.exists():
        return None

    try:
        header = set(pd.read_csv(path, nrows=0).columns)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        _invalid(f"cannot be read as CSV ({exc})")
    leaked = header & FORBIDDEN_COLUMNS
    if leaked:
        _invalid(f"it contains forbidden column(s) {sorted(leaked)}; refusing to load it")
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        _invalid(f"missing column(s) {missing}; see docs/contracts.md §2")

    try:
        frame = pd.read_csv(path, usecols=COLUMNS, dtype={c: str for c in TEXT_COLUMNS})[COLUMNS]
    except (pd.errors.ParserError, ValueError) as exc:
        _invalid(f"cannot be parsed ({exc})")

    for column in NUMERIC_COLUMNS + ["is_anomaly"]:
        if not pd.api.types.is_numeric_dtype(frame[column]):
            _invalid(f"column '{column}' is not numeric")
    empty = [c for c in REQUIRED_VALUES if frame[c].isna().any()]
    if empty:
        _invalid(f"empty values in required column(s) {empty}")
    if frame.duplicated(["merchant_id", "date"]).any():
        _invalid("duplicate merchant_id/date keys")
    # Exact text pattern first: the API filters and looks up dates as text, so
    # "2026-9-1" must be refused even though pandas would parse it. Then a
    # calendar check, so impossible days such as 2026-02-30 are refused too.
    if not frame["date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}").all() \
            or pd.to_datetime(frame["date"], format="%Y-%m-%d", errors="coerce").isna().any():
        _invalid("dates must be valid calendar days written YYYY-MM-DD")
    if not set(frame["split"]) <= SPLITS:
        _invalid(f"split must be one of {sorted(SPLITS)}")
    if not frame["is_anomaly"].isin([0, 1]).all():
        _invalid("is_anomaly must be 0 or 1")
    if not frame["anomaly_score"].between(0, 100).all():
        _invalid("anomaly_score must be between 0 and 100")
    if not frame["signal"].dropna().isin(SIGNALS).all():
        _invalid(f"signal must be one of {SIGNALS} or empty")

    frame["is_anomaly"] = frame["is_anomaly"].astype(int)
    return frame
