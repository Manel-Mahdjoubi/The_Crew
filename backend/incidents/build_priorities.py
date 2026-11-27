"""
Incident prioritization (E3) entry point. Run from the repository root:

    python backend/incidents/build_priorities.py

backend/pipeline.py runs it as stage 5, after incident correlation (E4).

Reads (read-only):
    outputs/incidents.csv, outputs/incident_members.csv   E4's incidents (never modified)
    outputs/anomalies.csv                                  the model's daily flags
    data/processed/{train,test}_merchant_day.csv           indicators and past-only references
    data/processed/clean_{train,test}_transactions.csv     channel rejection, for channel incidents

Writes, only if every input and output check passes:
    outputs/incident_priority.csv   one row per incident (docs/contracts.md section 4c)

On any problem it exits with code 1 and writes nothing. The training labels
and card data are never read. Options for tests: --inputs DIR (folder with
the three outputs files above), --processed DIR, --outputs DIR.
"""

import argparse
import os
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# Loading and validation helpers shared with the E4 builder (imported, not changed).
from build_incidents import (  # noqa: E402
    CARD_PATTERN, BuildError, _check_dates, _check_not_empty, _check_numeric, _check_unique, _fail,
    _read_csv, load_anomalies,
)
from correlation import FORBIDDEN_WORDS, INCIDENT_COLUMNS, MEMBER_COLUMNS  # noqa: E402
from evidence import TRANSACTION_COLUMNS, channel_day_rejection, merchant_channel_day  # noqa: E402
from prioritization import (  # noqa: E402
    KIND, OWNERS, PRIORITY_COLUMNS, STATUSES, Context, PrioritizationConfig, prioritize,
)

ROOT = HERE.parents[1]
DEFAULT_INPUTS = ROOT / "outputs"
DEFAULT_PROCESSED = ROOT / "data" / "processed"
DEFAULT_OUTPUTS = ROOT / "outputs"
PRIORITY_FILE = "incident_priority.csv"
SPLITS = ("train", "test")
KEYS = ["merchant_id", "date"]

MERCHANT_DAY_COLUMNS = ["merchant_id", "date", "transaction_count", "declined_count", "rejection_rate",
                        "total_amount", "hist_mean_count_28d", "hist_rejection_rate_28d",
                        "hist_mean_total_amount_28d"]
COMPONENTS = ["impact", "urgency", "confidence", "actionability", "priority_score"]


# --- inputs ------------------------------------------------------------------------------

def load_incidents(inputs_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """E4's two files, checked against E4's schema."""
    text = ["incident_id", "scope", "incident_type", "split", "start_date", "end_date", "merchant_ids",
            "channels", "categories", "signals", "evidence_scope", "evidence_indicator", "reference_method",
            "grouping_reason"]
    incidents = _read_csv(Path(inputs_dir) / "incidents.csv", INCIDENT_COLUMNS, text)
    members = _read_csv(Path(inputs_dir) / "incident_members.csv", MEMBER_COLUMNS,
                        ["incident_id", "merchant_id", "date", "signal", "role"])
    if list(incidents.columns) != INCIDENT_COLUMNS:
        _fail("incidents.csv does not have E4's columns in order")
    if incidents["incident_id"].duplicated().any():
        _fail("incidents.csv has duplicate incident_id values")
    _check_not_empty(incidents, ["incident_id", "incident_type", "split", "start_date", "end_date",
                                 "merchant_ids", "merchant_count"], "incidents.csv")
    unknown_types = set(incidents["incident_type"]) - set(KIND)
    if unknown_types:
        _fail(f"incidents.csv has unknown incident_type values {sorted(unknown_types)}")
    if not incidents["split"].isin(SPLITS).all():
        _fail("incidents.csv: split must be train or test")
    for column in ["start_date", "end_date"]:
        _check_dates(incidents.rename(columns={column: "date"})[["date"]], f"incidents.csv {column}")
    _check_dates(members, "incident_members.csv")
    _check_unique(members, "incident_members.csv")
    if set(members["incident_id"]) != set(incidents["incident_id"]):
        _fail("incident_members.csv and incidents.csv do not reference the same incident_ids")
    if not (members.groupby("incident_id")["role"].apply(lambda r: (r == "seed").any())).all():
        _fail("an incident has no seed member")
    incidents["channels"] = incidents["channels"].fillna("")
    return incidents, members


def load_merchant_days(processed_dir: Path) -> pd.DataFrame:
    """Only the indicator and reference columns: the label columns are never loaded."""
    parts = []
    for split in SPLITS:
        name = f"{split}_merchant_day.csv"
        frame = _read_csv(Path(processed_dir) / name, MERCHANT_DAY_COLUMNS, ["merchant_id", "date"])
        _check_not_empty(frame, ["merchant_id", "date", "transaction_count", "declined_count"], name)
        _check_numeric(frame, MERCHANT_DAY_COLUMNS[2:], name)
        _check_dates(frame, name)
        _check_unique(frame, name)
        parts.append(frame.assign(split=split))
    merchant_day = pd.concat(parts, ignore_index=True)
    _check_unique(merchant_day, "train + test merchant-day files")
    return merchant_day


def load_channel_days(processed_dir: Path) -> pd.DataFrame:
    parts = []
    for split in SPLITS:
        name = f"clean_{split}_transactions.csv"
        tx = _read_csv(Path(processed_dir) / name, TRANSACTION_COLUMNS, TRANSACTION_COLUMNS)
        _check_not_empty(tx, TRANSACTION_COLUMNS, name)
        _check_dates(tx, name)
        parts.append(tx)
    return channel_day_rejection(merchant_channel_day(pd.concat(parts, ignore_index=True)))


def build_context(merchant_day, channel_day, anomalies) -> Context:
    as_of = {s: merchant_day.loc[merchant_day["split"] == s, "date"].max() for s in SPLITS}
    dates = {s: sorted(merchant_day.loc[merchant_day["split"] == s, "date"].unique()) for s in SPLITS}
    flagged = anomalies[anomalies["is_anomaly"] == 1]
    return Context(
        merchant_day=merchant_day.set_index(KEYS).sort_index(),
        channel_day=channel_day.set_index(["payment_channel", "date"]).sort_index(),
        flagged=frozenset(zip(flagged["merchant_id"], flagged["date"])),
        as_of=as_of, dates=dates,
    )


def _check_incidents_match_processed(incidents, members, merchant_day):
    split_of = merchant_day.set_index(KEYS)["split"]
    keys = pd.MultiIndex.from_arrays([members["merchant_id"], members["date"]])
    member_split = split_of.reindex(keys).to_numpy()
    if pd.isna(member_split).any():
        _fail("incident_members.csv has merchant-days that are not in the processed data")
    expected = members["incident_id"].map(incidents.set_index("incident_id")["split"]).to_numpy()
    if (member_split != expected).any():
        _fail("an incident's members are not all in the incident's split")


# --- outputs -------------------------------------------------------------------------------

def validate_priorities(priority: pd.DataFrame, incidents: pd.DataFrame, ctx: Context, config: PrioritizationConfig):
    problems = []
    if list(priority.columns) != PRIORITY_COLUMNS:
        problems.append("incident_priority.csv columns differ from the expected schema")
    if len(priority) != len(incidents) or set(priority["incident_id"]) != set(incidents["incident_id"]):
        problems.append("there must be exactly one priority row per incident")
    if priority["incident_id"].duplicated().any():
        problems.append("duplicate incident_id in the priority file")
    split_of = incidents.set_index("incident_id")["split"]
    if (priority["split"] != priority["incident_id"].map(split_of)).any():
        problems.append("a priority row's split differs from its incident's split")
    if not priority["status"].isin(STATUSES).all():
        problems.append(f"status must be one of {STATUSES}")
    if (priority["status_as_of"] != priority["split"].map(ctx.as_of)).any():
        problems.append("status_as_of is not the last date of the incident's split")
    for column in COMPONENTS:
        if not priority[column].between(0, 100).all():
            problems.append(f"{column} must be between 0 and 100")
    w = config.weights
    recomputed = (w["impact"] * priority["impact"] + w["urgency"] * priority["urgency"]
                  + w["confidence"] * priority["confidence"] + w["actionability"] * priority["actionability"])
    if ((recomputed - priority["priority_score"]).abs() > 0.011).any():
        problems.append("priority_score is not the weighted sum of the components")
    for split, group in priority.groupby("split"):
        if sorted(group["priority_rank"]) != list(range(1, len(group) + 1)):
            problems.append(f"{split}: priority_rank is not a strict 1..n sequence")
        ordered = group.sort_values("priority_rank")
        keys = list(zip(-ordered["priority_score"], -ordered["urgency"], -ordered["impact"], ordered["incident_id"]))
        if keys != sorted(keys):
            problems.append(f"{split}: ranks do not follow priority, urgency, impact, incident_id")
    if not priority["suggested_owner"].isin(set(OWNERS.values())).all():
        problems.append("suggested_owner is not one of the documented roles")
    late = [d for reason, as_of in zip(priority["status_reason"], priority["status_as_of"])
            for d in re.findall(r"\d{4}-\d{2}-\d{2}", reason) if d > as_of]
    if late:
        problems.append("a status reason uses a date after its split's as-of date")
    text = " ".join(" ".join(map(str, priority[c])) for c in ["status_reason", "suggested_action",
                                                                "priority_reason", "suggested_owner"]).lower()
    for word in FORBIDDEN_WORDS:
        if word in text:
            problems.append(f"forbidden wording '{word}'")
    if CARD_PATTERN.search(text) or "masked_pan" in text:
        problems.append("card data in the output")
    if problems:
        _fail("the priority result failed validation: " + "; ".join(problems))


def build(inputs_dir=DEFAULT_INPUTS, processed_dir=DEFAULT_PROCESSED, config: PrioritizationConfig | None = None):
    """Load and validate every input, prioritize, and validate the result. Writes nothing."""
    config = config or PrioritizationConfig()
    incidents, members = load_incidents(inputs_dir)
    anomalies = load_anomalies(Path(inputs_dir) / "anomalies.csv")
    merchant_day = load_merchant_days(processed_dir)
    _check_incidents_match_processed(incidents, members, merchant_day)
    ctx = build_context(merchant_day, load_channel_days(processed_dir), anomalies)
    priority = prioritize(incidents, members, ctx, config)
    for column in ["frozen_reference", "estimated_affected_transactions"]:
        priority[column] = pd.to_numeric(priority[column]).astype("float64")
    validate_priorities(priority, incidents, ctx, config)
    return priority


def write_output(priority: pd.DataFrame, outputs_dir=DEFAULT_OUTPUTS):
    outputs_dir = Path(outputs_dir)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    target = outputs_dir / PRIORITY_FILE
    tmp = target.with_name(f".{target.name}.tmp")
    try:
        priority.to_csv(tmp, index=False)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Prioritize E4's incidents (E3).")
    parser.add_argument("--inputs", type=Path, default=DEFAULT_INPUTS)
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED)
    parser.add_argument("--outputs", type=Path, default=DEFAULT_OUTPUTS)
    args = parser.parse_args(argv)
    try:
        priority = build(args.inputs, args.processed)
        write_output(priority, args.outputs)
    except BuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print(f"No priority file was written to {args.outputs}.", file=sys.stderr)
        return 1
    print(f"{args.outputs / PRIORITY_FILE}: {len(priority)} incidents prioritized")
    for split in ("test", "train"):
        part = priority[priority["split"] == split].sort_values("priority_rank")
        counts = part["status"].value_counts().reindex(list(STATUSES), fill_value=0)
        top = part.iloc[0] if len(part) else None
        print(f"  {split}: " + ", ".join(f"{n} {s}" for s, n in counts.items())
              + (f"; rank 1: {top['incident_id']} (priority {top['priority_score']:.2f})" if top is not None else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
