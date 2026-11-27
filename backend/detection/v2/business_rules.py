"""
Mandatory business rules, evaluated per merchant-day from transaction data.

A business rule is not a statistical detector. It encodes a fixed, externally
mandated limit, so:

  - its threshold is a constant and is never calibrated, fitted or tuned;
  - it is not a member of detectors.DETECTOR_NAMES, because that list drives
    threshold calibration and the score tie-break, and a mandated limit must
    not be subject to either;
  - a violation sets the prediction directly, after every statistical
    suppression gate, so no threshold and no monitoring state can hide it
    (see calibration.apply_scores).

CONTACTLESS DAILY LIMIT
-----------------------
A contactless transaction above CONTACTLESS_LIMIT makes its merchant-day an
anomaly. The limit applies to the amount of an individual contactless
transaction; a merchant-day is a violation when at least one of its contactless
transactions exceeds it.

This rule is evaluated from the cleaned transaction files, not from the
merchant-day files. The merchant-day files carry `channel_contactless_count`,
which is a COUNT of contactless transactions (an integer, 0..11 in this data,
and the six channel counts provably sum to transaction_count). No contactless
*amount* column exists in them, and one cannot be added through
backend/data/prepare_data.py because the raw official inputs are absent from
the repository, so that script cannot be re-run. Reading the cleaned
transaction files is therefore the only way to evaluate this rule at all.

Amounts are in the unit of the dataset's `amount` column. The repository does
not state the currency (docs/data_dictionary.md and docs/TEAM_DATA_HANDOFF.md
both say so explicitly), so "DA" is an external assumption, not a fact
recorded in the data.

A missing amount is NEVER treated as compliant: it is reported as
`unverifiable`, so an unknown value cannot silently pass the limit.
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
PROCESSED = ROOT / "data" / "processed"

#: The mandated limit. A fixed business constant: never learned, never
#: calibrated, never passed to calibration.fit_thresholds. Defined in exactly
#: one place so it can be changed in one place.
CONTACTLESS_LIMIT = 2500.0

#: The channel value marking a contactless transaction. The vocabulary is
#: closed and validated at load time by backend/data/prepare_data.py.
CONTACTLESS_CHANNEL = "Contactless / NFC"

#: Values of `contactless_rule_state`.
STATE_VIOLATION = "violation"
STATE_COMPLIANT = "compliant"
STATE_UNVERIFIABLE = "unverifiable"
STATE_NO_CONTACTLESS = "no_contactless"

#: The columns this module contributes to a merchant-day frame.
RULE_COLUMNS = [
    "contactless_txn_count",
    "contactless_amount_total",
    "contactless_max_amount",
    "contactless_violation_count",
    "contactless_unknown_amount_count",
    "contactless_limit_exceeded",
    "contactless_rule_state",
]

#: The identity a rule violation carries through the narrative layer. Not a
#: member of DETECTOR_NAMES; see the module docstring.
RULE_DETECTOR = "B1_contactless"


def load_transactions():
    """Load the cleaned transaction files. Dates stay text so joins stay exact."""
    columns = ["merchant_id", "date", "payment_channel", "amount", "amount_is_missing"]
    train = pd.read_csv(PROCESSED / "clean_train_transactions.csv",
                        dtype={"merchant_id": str, "date": str}, usecols=columns)
    test = pd.read_csv(PROCESSED / "clean_test_transactions.csv",
                       dtype={"merchant_id": str, "date": str}, usecols=columns)
    return train, test


def contactless_rule(transactions):
    """
    Evaluate the contactless limit per merchant-day.

    Returns one row per (merchant_id, date) that has at least one contactless
    transaction. Merchant-days absent from the result have no contactless
    activity at all; `attach` fills those in.

    The comparison is strictly greater-than, so a transaction exactly at the
    limit is compliant. A NaN amount cannot be compared, so it is counted
    separately and makes the day `unverifiable` unless some other transaction
    on it is already a definite violation.
    """
    required = {"merchant_id", "date", "payment_channel", "amount"}
    missing = required - set(transactions.columns)
    if missing:
        raise ValueError(f"transactions frame is missing {sorted(missing)}")

    contactless = transactions[transactions["payment_channel"] == CONTACTLESS_CHANNEL].copy()
    amount = pd.to_numeric(contactless["amount"], errors="coerce")
    contactless["_amount"] = amount
    # `> limit` on NaN is False, which is why the unknown count is tracked
    # separately rather than relied upon to surface here.
    contactless["_violation"] = (amount > CONTACTLESS_LIMIT).fillna(False)
    contactless["_unknown"] = amount.isna()

    grouped = contactless.groupby(["merchant_id", "date"], sort=False)
    out = grouped.agg(
        contactless_txn_count=("_amount", "size"),
        contactless_amount_total=("_amount", "sum"),
        contactless_max_amount=("_amount", "max"),
        contactless_violation_count=("_violation", "sum"),
        contactless_unknown_amount_count=("_unknown", "sum"),
    ).reset_index()

    out["contactless_violation_count"] = out["contactless_violation_count"].astype(int)
    out["contactless_unknown_amount_count"] = out["contactless_unknown_amount_count"].astype(int)
    out["contactless_limit_exceeded"] = (out["contactless_violation_count"] > 0).astype(int)
    out["contactless_rule_state"] = np.where(
        out["contactless_limit_exceeded"] == 1,
        STATE_VIOLATION,
        np.where(out["contactless_unknown_amount_count"] > 0,
                 STATE_UNVERIFIABLE,
                 STATE_COMPLIANT),
    )
    return out


def attach(merchant_day, transactions):
    """
    Left-join the rule columns onto a merchant-day frame.

    Row count and row order are preserved exactly. A merchant-day with no
    contactless transaction gets zero counts and `no_contactless` -- which is
    distinct from `compliant` (contactless present, all amounts known and
    within the limit) and from `unverifiable` (contactless present, an amount
    unknown).
    """
    rule = contactless_rule(transactions)
    before = len(merchant_day)
    out = merchant_day.merge(rule, on=["merchant_id", "date"], how="left",
                             validate="one_to_one")
    assert len(out) == before, "the business-rule join changed the row count"
    assert (out["merchant_id"].to_numpy() == merchant_day["merchant_id"].to_numpy()).all(), \
        "the business-rule join reordered merchant_id"
    assert (out["date"].to_numpy() == merchant_day["date"].to_numpy()).all(), \
        "the business-rule join reordered date"

    counts = ["contactless_txn_count", "contactless_violation_count",
              "contactless_unknown_amount_count", "contactless_limit_exceeded"]
    out[counts] = out[counts].fillna(0).astype(int)
    out["contactless_amount_total"] = out["contactless_amount_total"].fillna(0.0)
    out["contactless_rule_state"] = out["contactless_rule_state"].fillna(STATE_NO_CONTACTLESS)
    # contactless_max_amount stays NaN where there is no contactless
    # transaction: 0.0 would read as "a transaction of zero".
    return out


def violation_summary(frame, label):
    """A reportable count of violations in one split. Descriptive only."""
    states = frame["contactless_rule_state"].value_counts()
    return {
        "split": label,
        "merchant_days": len(frame),
        "with_contactless": int((frame["contactless_txn_count"] > 0).sum()),
        "violations": int((frame["contactless_limit_exceeded"] == 1).sum()),
        "violation_rate": f"{100 * (frame['contactless_limit_exceeded'] == 1).mean():.1f}%",
        "unverifiable": int(states.get(STATE_UNVERIFIABLE, 0)),
        "compliant": int(states.get(STATE_COMPLIANT, 0)),
        "no_contactless": int(states.get(STATE_NO_CONTACTLESS, 0)),
        "merchants_affected": int(
            frame.loc[frame["contactless_limit_exceeded"] == 1, "merchant_id"].nunique()),
    }
