"""
Tests for the mandatory contactless business rule.

Run with: pytest backend/tests/test_business_rules.py

These check the rule's arithmetic, its boundaries, its handling of missing and
invalid values, and that a violation cannot be suppressed by any statistical
gate. They say nothing about whether the rule's threshold is the right one.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "backend" / "detection" / "v2"
sys.path.insert(0, str(V2))


def _load_v2(name):
    """Load a v2 module by path; `predict` exists in both detector packages."""
    spec = importlib.util.spec_from_file_location(f"v2_{name}", V2 / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"v2_{name}"] = module
    spec.loader.exec_module(module)
    return module


B = _load_v2("business_rules")
C = _load_v2("calibration")
E = _load_v2("narrative")
P = _load_v2("predict")

PROCESSED = ROOT / "data" / "processed"
processed_available = (PROCESSED / "train_merchant_day.csv").exists()
needs_data = pytest.mark.skipif(not processed_available, reason="processed data not present")


def _tx(rows):
    """A transaction frame. `rows` are (merchant, date, channel, amount) tuples."""
    return pd.DataFrame(
        [{"merchant_id": m, "date": d, "payment_channel": c, "amount": a} for m, d, c, a in rows]
    )


# --- the limit itself ------------------------------------------------------

def test_limit_is_a_fixed_constant():
    """
    The limit is mandated, so it must be a literal and must not be derived from
    the data. Checked on the parsed syntax tree rather than the raw text, so
    prose explaining that the limit is *not* calibrated cannot trip it.
    """
    import ast

    assert B.CONTACTLESS_LIMIT == 2500.0
    tree = ast.parse((V2 / "business_rules.py").read_text(encoding="utf-8"))

    # the constant is assigned exactly once, from a literal
    literals = [
        node.value.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "CONTACTLESS_LIMIT" for t in node.targets)
        and isinstance(node.value, ast.Constant)
    ]
    assert literals == [2500.0], "CONTACTLESS_LIMIT must be assigned once, from a literal"

    # and nothing in the module estimates a threshold from the data
    forbidden = {"quantile", "percentile", "fit", "fit_thresholds", "std", "var"}
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute):
                called.add(func.attr)
            elif isinstance(func, ast.Name):
                called.add(func.id)
    assert not (called & forbidden), f"the limit must not be derived: {called & forbidden}"


# --- boundaries (section 4.11) ---------------------------------------------

@pytest.mark.parametrize("amount,expected", [
    (2000.00, 0),      # clearly compliant
    (2499.99, 0),      # just below
    (2500.00, 0),      # exactly at the limit is compliant
    (2500.01, 1),      # just above is a violation
    (5500.00, 1),      # clearly above
])
def test_contactless_boundary(amount, expected):
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, amount)])
    result = B.contactless_rule(frame)
    assert int(result["contactless_limit_exceeded"].iloc[0]) == expected
    assert result["contactless_rule_state"].iloc[0] == (
        B.STATE_VIOLATION if expected else B.STATE_COMPLIANT)


def test_the_brief_worked_example():
    """
    The example given with the requirement: three contactless transactions of
    1000, 1500 and 3000. The third exceeds the per-transaction limit, so the
    merchant-day is an anomaly.
    """
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, a)
                 for a in (1000.0, 1500.0, 3000.0)])
    result = B.contactless_rule(frame)
    row = result.iloc[0]
    assert int(row["contactless_limit_exceeded"]) == 1
    assert int(row["contactless_violation_count"]) == 1
    assert int(row["contactless_txn_count"]) == 3
    assert float(row["contactless_amount_total"]) == 5500.0
    assert float(row["contactless_max_amount"]) == 3000.0


# --- missing and invalid values (sections 4.12, 4.13) ----------------------

def test_missing_amount_is_never_silently_compliant():
    """A NaN amount cannot be compared to the limit, so it must not pass as compliant."""
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, np.nan)])
    row = B.contactless_rule(frame).iloc[0]
    assert row["contactless_rule_state"] == B.STATE_UNVERIFIABLE
    assert row["contactless_rule_state"] != B.STATE_COMPLIANT
    assert int(row["contactless_unknown_amount_count"]) == 1


def test_a_definite_violation_outranks_an_unknown_amount():
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, np.nan),
                 ("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, 9000.0)])
    row = B.contactless_rule(frame).iloc[0]
    assert row["contactless_rule_state"] == B.STATE_VIOLATION
    assert int(row["contactless_unknown_amount_count"]) == 1


def test_non_numeric_amount_is_treated_as_unknown_not_compliant():
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, "not-a-number")])
    row = B.contactless_rule(frame).iloc[0]
    assert row["contactless_rule_state"] == B.STATE_UNVERIFIABLE


def test_negative_amount_cannot_exceed_the_limit_but_is_still_counted():
    """
    A negative amount is below the limit arithmetically. It must not raise a
    violation, and must not be lost either.
    """
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, -14708.03)])
    row = B.contactless_rule(frame).iloc[0]
    assert int(row["contactless_limit_exceeded"]) == 0
    assert int(row["contactless_txn_count"]) == 1
    assert float(row["contactless_amount_total"]) == -14708.03


def test_zero_amount_is_compliant():
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, 0.0)])
    assert int(B.contactless_rule(frame)["contactless_limit_exceeded"].iloc[0]) == 0


def test_missing_required_column_raises_rather_than_passing_silently():
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, 9000.0)]).drop(columns=["amount"])
    with pytest.raises(ValueError, match="missing"):
        B.contactless_rule(frame)


# --- the rule applies only to contactless ----------------------------------

def test_other_channels_are_ignored():
    """A large e-commerce transaction is not a contactless violation."""
    frame = _tx([("MER-0001", "2026-09-01", "E-commerce (CIB / Edahabia)", 500000.0),
                 ("MER-0001", "2026-09-01", "TPE / POS Terminal", 90000.0)])
    assert B.contactless_rule(frame).empty


def test_merchant_day_aggregation_is_per_merchant_and_per_day():
    frame = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, 9000.0),
                 ("MER-0001", "2026-09-02", B.CONTACTLESS_CHANNEL, 100.0),
                 ("MER-0002", "2026-09-01", B.CONTACTLESS_CHANNEL, 200.0)])
    result = B.contactless_rule(frame).set_index(["merchant_id", "date"])
    assert int(result.loc[("MER-0001", "2026-09-01"), "contactless_limit_exceeded"]) == 1
    assert int(result.loc[("MER-0001", "2026-09-02"), "contactless_limit_exceeded"]) == 0
    assert int(result.loc[("MER-0002", "2026-09-01"), "contactless_limit_exceeded"]) == 0


def test_rule_is_independent_of_transaction_row_order():
    rows = [("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, a) for a in (1000.0, 1500.0, 3000.0)]
    forward = B.contactless_rule(_tx(rows)).iloc[0]
    reverse = B.contactless_rule(_tx(rows[::-1])).iloc[0]
    for column in B.RULE_COLUMNS:
        assert forward[column] == reverse[column], f"{column} depends on row order"


# --- attach() preserves the merchant-day contract --------------------------

def test_attach_preserves_row_count_and_order_and_marks_no_contactless():
    merchant_day = pd.DataFrame({
        "merchant_id": ["MER-0002", "MER-0001", "MER-0001"],
        "date": ["2026-09-01", "2026-09-02", "2026-09-01"],
    })
    transactions = _tx([("MER-0001", "2026-09-01", B.CONTACTLESS_CHANNEL, 9000.0)])
    out = B.attach(merchant_day, transactions)
    assert list(out["merchant_id"]) == list(merchant_day["merchant_id"])
    assert list(out["date"]) == list(merchant_day["date"])
    # the row with no contactless activity is distinguishable from a compliant one
    assert out["contactless_rule_state"].tolist() == [
        B.STATE_NO_CONTACTLESS, B.STATE_NO_CONTACTLESS, B.STATE_VIOLATION]
    assert out["contactless_txn_count"].tolist() == [0, 0, 1]
    # and does not pretend to have had a zero-value transaction
    assert bool(pd.isna(out["contactless_max_amount"].iloc[0]))


# --- a violation cannot be suppressed (section 4.7) ------------------------

def _scored_row(state, score_statistic, rule_flag):
    """One row carrying everything apply_scores reads."""
    row = {
        "merchant_id": "MER-0001", "date": "2026-09-01",
        "has_activity": 1, "monitoring_state": state,
        "contactless_limit_exceeded": rule_flag,
        "contactless_max_amount": 9000.0 if rule_flag else np.nan,
        "contactless_violation_count": 1 if rule_flag else 0,
        "contactless_txn_count": 1 if rule_flag else 0,
        "contactless_rule_state": B.STATE_VIOLATION if rule_flag else B.STATE_NO_CONTACTLESS,
    }
    for name in C.DETECTOR_NAMES:
        row[name] = score_statistic
    return pd.DataFrame([row])


@pytest.mark.parametrize("state", ["monitored", "low_confidence", "not_monitored"])
def test_violation_survives_every_suppression_gate(state):
    """
    The three gates that zero a statistical prediction -- the score threshold,
    `not_monitored` and `low_confidence` -- must not hide a mandated breach.
    """
    thresholds = {name: (3.0, "declared") for name in C.DETECTOR_NAMES}
    # statistic of 0.0 => score far below ALERT_SCORE, so nothing statistical fires
    result = C.apply_scores(_scored_row(state, 0.0, rule_flag=1), thresholds)
    assert int(result["is_anomaly_pred"].iloc[0]) == 1, \
        f"a mandated violation was suppressed for a {state} row"
    assert float(result["anomaly_score"].iloc[0]) < C.ALERT_SCORE, \
        "the rule must not inflate the statistical score"
    assert result["dominant_detector"].iloc[0] == B.RULE_DETECTOR


@pytest.mark.parametrize("state", ["monitored", "low_confidence", "not_monitored"])
def test_without_a_violation_the_gates_still_apply(state):
    """The rule must not weaken the existing suppression behaviour."""
    thresholds = {name: (3.0, "declared") for name in C.DETECTOR_NAMES}
    result = C.apply_scores(_scored_row(state, 0.0, rule_flag=0), thresholds)
    assert int(result["is_anomaly_pred"].iloc[0]) == 0


def test_a_real_statistical_alert_keeps_its_own_attribution():
    """
    Where a detector genuinely alerted, that detector remains the dominant
    signal even if the limit is also breached -- the rule does not mask it.
    """
    thresholds = {name: (3.0, "declared") for name in C.DETECTOR_NAMES}
    result = C.apply_scores(_scored_row("monitored", 30.0, rule_flag=1), thresholds)
    assert int(result["is_anomaly_pred"].iloc[0]) == 1
    assert result["dominant_detector"].iloc[0] != B.RULE_DETECTOR
    assert float(result["anomaly_score"].iloc[0]) >= C.ALERT_SCORE


def test_statistical_and_operational_predictions_are_separate_columns():
    """
    The separation that keeps every statistical metric meaningful. Folding the
    rule into one column drops development precision from 0.875 to 0.162 and
    reads a region-A alert rate of 54.66% against a 0.5% budget.
    """
    thresholds = {name: (3.0, "declared") for name in C.DETECTOR_NAMES}
    # a rule violation with no statistical signal at all
    result = C.apply_scores(_scored_row("monitored", 0.0, rule_flag=1), thresholds)
    assert int(result["is_anomaly_statistical"].iloc[0]) == 0, \
        "a mandated breach must never count as a statistical detection"
    assert int(result["is_anomaly_pred"].iloc[0]) == 1, \
        "but it must still raise the operational flag"


def test_operational_flag_is_statistical_or_rule_and_never_narrower():
    """The operational flag only ever widens the statistical one."""
    thresholds = {name: (3.0, "declared") for name in C.DETECTOR_NAMES}
    for statistic in (0.0, 30.0):
        for rule_flag in (0, 1):
            result = C.apply_scores(
                _scored_row("monitored", statistic, rule_flag=rule_flag), thresholds)
            statistical = int(result["is_anomaly_statistical"].iloc[0])
            operational = int(result["is_anomaly_pred"].iloc[0])
            assert operational == (statistical or rule_flag)
            # never narrower: a statistical alert is always an operational alert
            assert not (statistical == 1 and operational == 0)


def test_evaluation_measures_statistical_predictions_only():
    """
    Every metric in evaluate.py must read is_anomaly_statistical. A single
    reference to is_anomaly_pred there would silently fold business-rule
    violations into precision, recall, F1 and the alert-rate budget.
    """
    source = (V2 / "evaluate.py").read_text(encoding="utf-8")
    code = [line for line in source.splitlines()
            if not line.lstrip().startswith("#") and "add(" not in line]

    # The operational flag may be read, but only where the line says so --
    # which keeps it out of every metric by construction.
    unlabelled = [line.strip() for line in code
                  if "is_anomaly_pred" in line and "operational" not in line]
    assert not unlabelled, (
        "evaluate.py reads the operational flag without labelling it operational; "
        "statistical metrics must use is_anomaly_statistical: " + str(unlabelled))
    assert any("is_anomaly_statistical" in line for line in code)


@needs_data
def test_detection_source_distinguishes_every_flagged_row():
    """A consumer must never have to infer why a row was flagged."""
    anomalies = pd.read_csv(ROOT / "outputs" / "v2" / "anomalies.csv",
                            dtype={"merchant_id": str, "date": str})
    flagged = anomalies[anomalies["is_anomaly"] == 1]
    assert (flagged["detection_source"] != "").all()
    assert set(flagged["detection_source"]) <= {
        "statistical", "business_rule", "statistical+business_rule"}
    # the source must agree with the two underlying columns, every row
    statistical = flagged["is_anomaly_statistical"] == 1
    rule = flagged["contactless_limit_exceeded"] == 1
    assert (flagged.loc[statistical & rule, "detection_source"]
            == "statistical+business_rule").all()
    assert (flagged.loc[statistical & ~rule, "detection_source"] == "statistical").all()
    assert (flagged.loc[~statistical & rule, "detection_source"] == "business_rule").all()
    # an unflagged row names no source
    unflagged = anomalies[anomalies["is_anomaly"] == 0]
    assert unflagged["detection_source"].fillna("").eq("").all()


@needs_data
def test_statistical_detection_is_unchanged_by_the_rule():
    """
    The rule must only ever add, never alter statistical detection.

    This asserts the invariant directly -- remove the rule's column and the
    statistical decision must be identical on every row -- rather than pinning
    a specific alert count. An earlier version of this test hardcoded 69, which
    coupled a business-rule guarantee to the detector's tuning state: it broke
    when the weekday correction legitimately changed the count to 67, even
    though the rule's behaviour had not changed at all.
    """
    train, test, thresholds, _ = P.prepare()
    for name, frame in (("train", train), ("test", test)):
        assert "contactless_limit_exceeded" in frame.columns
        without_rule = C.apply_scores(
            frame.drop(columns=["contactless_limit_exceeded"]), thresholds)
        np.testing.assert_array_equal(
            frame["is_anomaly_statistical"].to_numpy(),
            without_rule["is_anomaly_statistical"].to_numpy(),
            err_msg=f"{name}: the business rule altered statistical detection",
        )
        np.testing.assert_allclose(
            frame["anomaly_score"].to_numpy(),
            without_rule["anomaly_score"].to_numpy(),
            err_msg=f"{name}: the business rule altered anomaly_score",
        )
        # every statistical alert still sits at or above the alert score
        statistical = frame[frame["is_anomaly_statistical"] == 1]
        assert (statistical["anomaly_score"] >= C.ALERT_SCORE).all()
        # and the operational flag is never narrower than the statistical one
        assert (frame.loc[frame["is_anomaly_statistical"] == 1,
                          "is_anomaly_pred"] == 1).all()


def test_rule_is_not_a_calibrated_detector():
    """
    The rule must not be a member of DETECTOR_NAMES: that list drives threshold
    calibration and the score tie-break, and a mandated limit belongs to
    neither.
    """
    assert B.RULE_DETECTOR not in C.DETECTOR_NAMES


# --- the narrative layer ---------------------------------------------------

def test_violation_gets_its_own_signal_and_type():
    """A compliance breach must never be published as NORMAL or as a statistic."""
    assert E.SIGNAL_OF_DETECTOR[B.RULE_DETECTOR] == "B1"
    assert E.TYPE_OF_DETECTOR[B.RULE_DETECTOR] == "CONTACTLESS_LIMIT_EXCEEDED"
    row = pd.Series({"has_activity": 1, "merchant_id": "MER-0001", "date": "2026-09-01",
                     "contactless_max_amount": 9000.0, "contactless_violation_count": 1,
                     "contactless_txn_count": 3, "monitoring_state": "monitored",
                     "reference_source": "merchant_own_28d_median"})
    assert E.anomaly_type_for(row, B.RULE_DETECTOR) == "CONTACTLESS_LIMIT_EXCEEDED"
    evidence = E.build_explanation(row, B.RULE_DETECTOR)
    assert evidence["reference_method"] == "mandated_business_limit"
    assert float(evidence["reference_value"]) == B.CONTACTLESS_LIMIT
    assert "mandatory business limit" in evidence["explanation"]
    # it must not be dressed up as a probability, and must never say "fraud"
    assert "once in" not in evidence["explanation"]
    assert "fraud" not in evidence["explanation"].lower()


def test_zero_activity_does_not_override_the_rule_type():
    """The rule is typed by the rule, not by activity level."""
    row = pd.Series({"has_activity": 0, "merchant_id": "MER-0001", "date": "2026-09-01",
                     "contactless_max_amount": 9000.0, "contactless_violation_count": 1,
                     "contactless_txn_count": 1, "monitoring_state": "monitored",
                     "reference_source": "merchant_own_28d_median"})
    assert E.anomaly_type_for(row, B.RULE_DETECTOR) == "CONTACTLESS_LIMIT_EXCEEDED"


# --- against the real data -------------------------------------------------

@needs_data
def test_rule_reconciles_with_the_shipped_contactless_counts():
    """
    The per-merchant-day contactless transaction count derived here must match
    `channel_contactless_count`, which the data pipeline computed independently.
    """
    train_tx, _ = B.load_transactions()
    train_md = pd.read_csv(PROCESSED / "train_merchant_day.csv",
                           dtype={"merchant_id": str, "date": str})
    attached = B.attach(train_md, train_tx)
    assert (attached["contactless_txn_count"].to_numpy()
            == attached["channel_contactless_count"].to_numpy()).all()


@needs_data
def test_no_merchant_day_is_both_violation_and_no_contactless():
    train_tx, test_tx = B.load_transactions()
    for name, transactions in (("train", train_tx), ("test", test_tx)):
        merchant_day = pd.read_csv(PROCESSED / f"{name}_merchant_day.csv",
                                   dtype={"merchant_id": str, "date": str})
        attached = B.attach(merchant_day, transactions)
        violation = attached["contactless_limit_exceeded"] == 1
        assert (attached.loc[violation, "contactless_txn_count"] > 0).all()
        no_contactless = attached["contactless_rule_state"] == B.STATE_NO_CONTACTLESS
        assert not (violation & no_contactless).any()
        assert (attached.loc[no_contactless, "contactless_txn_count"] == 0).all()
