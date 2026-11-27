"""
Incident correlation (E4) entry point. Run from the repository root:

    python backend/incidents/build_incidents.py

backend/pipeline.py runs it as stage 4, after anomaly detection.

Reads (read-only):
    outputs/anomalies.csv                         model predictions (never the training labels)
    data/processed/{train,test}_merchant_day.csv  only category, history and volume columns
    data/processed/clean_{train,test}_transactions.csv  only merchant, date, channel and status

Writes, only if every input and output check passes:
    outputs/incidents.csv          one row per incident (shared or single-merchant)
    outputs/incident_members.csv   the model-flagged merchant-days of each incident

If an input is missing or invalid, or the result fails a check, it exits with
a non-zero code and writes neither file. Existing output files are then left
exactly as they were.

The rules themselves live in correlation.py (grouping) and evidence.py
(aggregates); this file only loads, validates and writes. Options exist for
tests: --anomalies FILE --processed DIR --outputs DIR.
"""

import argparse
import os
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from correlation import (  # noqa: E402
    ANOMALY_COLUMNS, EVIDENCE_SCOPES, FAMILIES, FORBIDDEN_WORDS, INCIDENT_COLUMNS, MEMBER_COLUMNS,
    S5_DETECTOR_METHOD, SUPPORT_SIGNAL, CorrelationConfig, CorrelationResult, check_result, correlate,
)
from evidence import MERCHANT_DAY_COLUMNS, TRANSACTION_COLUMNS, build_evidence  # noqa: E402

ROOT = HERE.parents[1]
DEFAULT_ANOMALIES = ROOT / "outputs" / "anomalies.csv"
DEFAULT_PROCESSED = ROOT / "data" / "processed"
DEFAULT_OUTPUTS = ROOT / "outputs"
INCIDENTS_FILE, MEMBERS_FILE = "incidents.csv", "incident_members.csv"

SPLITS = ("train", "test")
SIGNALS = sorted(FAMILIES) + [SUPPORT_SIGNAL]
FORBIDDEN_COLUMNS = {"masked_pan"}
CARD_PATTERN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")
KEYS = ["merchant_id", "date"]

INTEGER_COLUMNS = ["days", "merchant_count", "anomaly_count", "affected_merchants_on_channel", "low_history"]
DECIMAL_COLUMNS = ["max_anomaly_score", "evidence_observed", "evidence_reference", "evidence_zscore"]
TEXT_COLUMNS = ["incident_id", "scope", "incident_type", "split", "start_date", "end_date", "merchant_ids",
                "channels", "categories", "signals", "evidence_scope", "evidence_indicator", "reference_method",
                "grouping_reason"]


class BuildError(RuntimeError):
    """An input is missing or invalid, or the result failed a check. Nothing is written."""


def _fail(message):
    raise BuildError(message)


# --- input loading and validation --------------------------------------------------------

def _read_csv(path: Path, columns: list[str], text_columns: list[str]) -> pd.DataFrame:
    """Read only `columns` from a CSV, refusing card data. Label columns are never requested."""
    path = Path(path)
    if not path.exists():
        _fail(f"{path.name} not found in {path.parent}. Run: python backend/pipeline.py")
    try:
        header = set(pd.read_csv(path, nrows=0).columns)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        _fail(f"{path.name} cannot be read as CSV ({exc})")
    leaked = header & FORBIDDEN_COLUMNS
    if leaked:
        _fail(f"{path.name} contains forbidden column(s) {sorted(leaked)}; refusing to read it")
    missing = [c for c in columns if c not in header]
    if missing:
        _fail(f"{path.name} is missing column(s) {missing}")
    try:
        return pd.read_csv(path, usecols=columns, dtype={c: str for c in text_columns})[columns]
    except (pd.errors.ParserError, ValueError, UnicodeDecodeError) as exc:
        _fail(f"{path.name} cannot be parsed ({exc})")


def _check_not_empty(frame, columns, name):
    empty = [c for c in columns if frame[c].isna().any()]
    if empty:
        _fail(f"{name}: empty values in required column(s) {empty}")


def _check_numeric(frame, columns, name):
    bad = [c for c in columns if not pd.api.types.is_numeric_dtype(frame[c])]
    if bad:
        _fail(f"{name}: column(s) {bad} must be numeric")


def _check_dates(frame, name):
    text = frame["date"].astype(str)
    valid = text.str.fullmatch(r"\d{4}-\d{2}-\d{2}") & pd.to_datetime(text, format="%Y-%m-%d", errors="coerce").notna()
    if not valid.all():
        _fail(f"{name}: dates must be valid calendar days written YYYY-MM-DD, e.g. '{text[~valid].iloc[0]}' is not")


def _check_unique(frame, name):
    if frame.duplicated(KEYS).any():
        example = frame.loc[frame.duplicated(KEYS), KEYS].iloc[0].tolist()
        _fail(f"{name}: duplicate merchant_id/date keys, e.g. {example}")


def load_anomalies(path: Path) -> pd.DataFrame:
    name = Path(path).name
    text = ["merchant_id", "date", "split", "signal", "anomaly_type", "indicator", "reference_method"]
    frame = _read_csv(path, ANOMALY_COLUMNS, text)
    _check_not_empty(frame, ["merchant_id", "date", "split", "anomaly_score", "is_anomaly"], name)
    _check_numeric(frame, ["anomaly_score", "is_anomaly", "observed_value", "reference_value"], name)
    _check_dates(frame, name)
    _check_unique(frame, name)
    if not frame["split"].isin(SPLITS).all():
        _fail(f"{name}: split must be one of {list(SPLITS)}")
    if not frame["is_anomaly"].isin([0, 1]).all():
        _fail(f"{name}: is_anomaly must be 0 or 1")
    if not frame["anomaly_score"].between(0, 100).all():
        _fail(f"{name}: anomaly_score must be between 0 and 100")
    flagged = frame[frame["is_anomaly"] == 1]
    if not flagged["signal"].isin(SIGNALS).all():
        _fail(f"{name}: every flagged row needs a signal in {SIGNALS}")
    return frame.assign(is_anomaly=frame["is_anomaly"].astype(int))


def load_processed(processed_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Merchant-days (with their split) and transactions. Only the columns E4 needs are read:
    the training label columns of train_merchant_day.csv are never loaded."""
    processed_dir = Path(processed_dir)
    days, transactions = [], []
    for split in SPLITS:
        md_name, tx_name = f"{split}_merchant_day.csv", f"clean_{split}_transactions.csv"
        md = _read_csv(processed_dir / md_name, MERCHANT_DAY_COLUMNS, ["merchant_id", "date", "merchant_category"])
        _check_not_empty(md, ["merchant_id", "date", "merchant_category", "history_days", "transaction_count"], md_name)
        _check_numeric(md, ["history_days", "transaction_count", "hist_mean_count_28d"], md_name)
        _check_dates(md, md_name)
        _check_unique(md, md_name)
        tx = _read_csv(processed_dir / tx_name, TRANSACTION_COLUMNS, TRANSACTION_COLUMNS)
        _check_not_empty(tx, TRANSACTION_COLUMNS, tx_name)
        _check_dates(tx, tx_name)
        days.append(md.assign(split=split))
        transactions.append(tx)
    merchant_day = pd.concat(days, ignore_index=True)
    _check_unique(merchant_day, "train + test merchant-day files")
    return merchant_day, pd.concat(transactions, ignore_index=True)


def _check_anomalies_match_processed(anomalies: pd.DataFrame, merchant_day: pd.DataFrame):
    joined = anomalies[KEYS + ["split"]].merge(merchant_day[KEYS + ["split"]], on=KEYS, how="left",
                                               suffixes=("", "_processed"))
    unknown = joined[joined["split_processed"].isna()]
    if len(unknown):
        _fail(f"anomalies.csv has {len(unknown)} merchant-day(s) not in the processed data, "
              f"e.g. {unknown[KEYS].iloc[0].tolist()}")
    mismatch = joined[joined["split"] != joined["split_processed"]]
    if len(mismatch):
        _fail(f"anomalies.csv has {len(mismatch)} row(s) whose split differs from the processed data, "
              f"e.g. {mismatch[KEYS].iloc[0].tolist()}")


# --- output formatting and validation ---------------------------------------------------------

def format_outputs(result: CorrelationResult) -> tuple[pd.DataFrame, pd.DataFrame]:
    incidents = result.incidents.copy()
    incidents["affected_merchants_on_channel"] = incidents["affected_merchants_on_channel"].fillna(0)
    for column in INTEGER_COLUMNS:
        incidents[column] = pd.to_numeric(incidents[column]).astype("int64")
    for column in DECIMAL_COLUMNS:
        incidents[column] = pd.to_numeric(incidents[column]).astype("float64").round(6)
    for column in ["evidence_scope", "evidence_indicator", "reference_method"]:
        incidents[column] = incidents[column].fillna("")
    members = result.members.copy()
    members["anomaly_score"] = members["anomaly_score"].astype("float64")
    return incidents[INCIDENT_COLUMNS], members[MEMBER_COLUMNS]


def validate_outputs(incidents, members, anomalies, config: CorrelationConfig):
    problems = []
    if list(incidents.columns) != INCIDENT_COLUMNS:
        problems.append("incidents.csv columns differ from the expected schema")
    if list(members.columns) != MEMBER_COLUMNS:
        problems.append("incident_members.csv columns differ from the expected schema")
    for column in INTEGER_COLUMNS:
        if not pd.api.types.is_integer_dtype(incidents[column]):
            problems.append(f"incidents.{column} is not an integer column")

    expected_ids = [f"INC-{n:0{max(3, len(str(len(incidents))))}d}" for n in range(1, len(incidents) + 1)]
    if list(incidents["incident_id"]) != expected_ids:
        problems.append("incident_ids are not a gap-free INC-001... sequence in row order")
    if not incidents["start_date"].is_monotonic_increasing:
        problems.append("incidents are not ordered by start_date")
    if not (incidents["start_date"] <= incidents["end_date"]).all():
        problems.append("an incident ends before it starts")
    span = (pd.to_datetime(incidents["end_date"]) - pd.to_datetime(incidents["start_date"])).dt.days + 1
    if not (span == incidents["days"]).all():
        problems.append("days does not match start_date..end_date")

    if members.duplicated(KEYS).any():
        problems.append("a merchant-day belongs to more than one incident")
    if not set(members["incident_id"]) == set(incidents["incident_id"]):
        problems.append("members and incidents do not reference the same incident_ids")
    if not members["role"].isin(["seed", "supporting"]).all():
        problems.append("member role must be seed or supporting")
    if (members.loc[members["role"] == "supporting", "signal"] != SUPPORT_SIGNAL).any():
        problems.append("only S5 rows may be supporting members")

    split_of = anomalies.set_index(KEYS)["split"]
    member_split = split_of.reindex(pd.MultiIndex.from_arrays([members["merchant_id"], members["date"]])).to_numpy()
    by_incident = members.assign(split=member_split).merge(
        incidents[["incident_id", "scope", "split", "start_date", "end_date", "merchant_count",
                   "anomaly_count", "merchant_ids"]], on="incident_id", suffixes=("", "_incident"))
    if (by_incident["split"] != by_incident["split_incident"]).any():
        problems.append("an incident mixes train and test merchant-days")
    if ((by_incident["date"] < by_incident["start_date"]) | (by_incident["date"] > by_incident["end_date"])).any():
        problems.append("a member date lies outside its incident's dates")
    counts = by_incident.groupby("incident_id").agg(
        merchants=("merchant_id", "nunique"), rows=("merchant_id", "size"),
        ids=("merchant_id", lambda s: "; ".join(sorted(s.unique()))))
    summary = incidents.set_index("incident_id")
    counts = counts.reindex(summary.index)
    if not (counts["merchants"] == summary["merchant_count"]).all():
        problems.append("merchant_count does not match the members")
    if not (counts["rows"] == summary["anomaly_count"]).all():
        problems.append("anomaly_count does not match the members")
    if not (counts["ids"] == summary["merchant_ids"]).all():
        problems.append("merchant_ids does not match the members")
    seed_max = by_incident[by_incident["role"] == "seed"].groupby("incident_id")["anomaly_score"].max()
    if seed_max.reindex(summary.index).isna().any():
        problems.append("an incident has no seed member")
    elif ((seed_max.reindex(summary.index) - summary["max_anomaly_score"]).abs() > 1e-6).any():
        problems.append("max_anomaly_score is not the highest seed member score")
    expected_scope = incidents["incident_type"].map(EVIDENCE_SCOPES).fillna("merchant")
    if (incidents["evidence_scope"] != expected_scope).any():
        problems.append("evidence_scope does not match the incident type")
    if ((incidents["reference_method"] == "") & incidents["evidence_reference"].notna()).any():
        problems.append("an evidence_reference has no reference_method")
    if (incidents["reference_method"] == S5_DETECTOR_METHOD).any():
        problems.append("reference_method names the S5 detector instead of how evidence_reference was obtained")
    if (incidents.loc[incidents["evidence_scope"] != "channel_network", "evidence_zscore"].notna()).any():
        problems.append("evidence_zscore is only defined for channel incidents")
    if (incidents.loc[incidents["evidence_scope"] != "channel_network", "affected_merchants_on_channel"] != 0).any():
        problems.append("affected_merchants_on_channel must be 0 outside channel incidents")
    if (incidents.loc[incidents["scope"] == "merchant", "merchant_count"] != 1).any():
        problems.append("a single-merchant incident has several merchants")
    if (incidents.loc[incidents["scope"] == "shared", "merchant_count"] < config.min_shared_merchants).any():
        problems.append("a shared incident has too few merchants")

    text = " ".join(" ".join(map(str, incidents[c])) for c in TEXT_COLUMNS).lower()
    for word in FORBIDDEN_WORDS:
        if word in text:
            problems.append(f"forbidden wording '{word}' in the incident text")
    if CARD_PATTERN.search(text) or any("masked_pan" in c for c in list(incidents.columns) + list(members.columns)):
        problems.append("card data in the output")
    if problems:
        _fail("the incident result failed validation: " + "; ".join(problems))


# --- build and write -------------------------------------------------------------------------

def build(anomalies_path=DEFAULT_ANOMALIES, processed_dir=DEFAULT_PROCESSED, config: CorrelationConfig | None = None):
    """Load and validate every input, correlate, and validate the result. Writes nothing."""
    config = config or CorrelationConfig()
    anomalies = load_anomalies(anomalies_path)
    merchant_day, transactions = load_processed(processed_dir)
    _check_anomalies_match_processed(anomalies, merchant_day)
    evidence = build_evidence(transactions, merchant_day.drop(columns="split"))
    try:
        result = correlate(anomalies, evidence, config)
        check_result(result, anomalies, config)
    except ValueError as exc:
        _fail(str(exc))
    incidents, members = format_outputs(result)
    validate_outputs(incidents, members, anomalies, config)
    return incidents, members, result


def write_outputs(incidents: pd.DataFrame, members: pd.DataFrame, outputs_dir=DEFAULT_OUTPUTS):
    """Write both files to temporary names first, then move them into place."""
    outputs_dir = Path(outputs_dir)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    targets = [(incidents, outputs_dir / INCIDENTS_FILE), (members, outputs_dir / MEMBERS_FILE)]
    temporary = [target.with_name(f".{target.name}.tmp") for _, target in targets]
    try:
        for (frame, _), tmp in zip(targets, temporary):
            frame.to_csv(tmp, index=False)
        for (_, target), tmp in zip(targets, temporary):
            os.replace(tmp, target)
    finally:
        for tmp in temporary:
            tmp.unlink(missing_ok=True)


def summary(incidents: pd.DataFrame, result: CorrelationResult) -> str:
    lines = []
    for split in SPLITS:
        part = incidents[incidents["split"] == split]
        excluded = (result.excluded["split"] == split).sum()
        lines.append(f"  {split}: {(part['scope'] == 'shared').sum()} shared, "
                     f"{(part['scope'] == 'merchant').sum()} single-merchant incident(s); "
                     f"{excluded} short-history S5 row(s) excluded")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Group model-flagged anomalies into incidents (E4).")
    parser.add_argument("--anomalies", type=Path, default=DEFAULT_ANOMALIES)
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED)
    parser.add_argument("--outputs", type=Path, default=DEFAULT_OUTPUTS)
    args = parser.parse_args(argv)
    try:
        incidents, members, result = build(args.anomalies, args.processed)
        write_outputs(incidents, members, args.outputs)
    except BuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print(f"No incident files were written to {args.outputs}.", file=sys.stderr)
        return 1
    print(f"{args.outputs / INCIDENTS_FILE}: {len(incidents)} incidents; "
          f"{args.outputs / MEMBERS_FILE}: {len(members)} members")
    print(summary(incidents, result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
