"""
Tests for weekday-aware expected volume.

Run with: pytest backend/tests/test_detection_weekday.py (ported from test_weekday.py on feature/model-improvements)

These check that the weekday correction is estimated and applied as intended,
that it cannot hide a genuine anomaly on any day of the week, that it leaves
the amount, decline and interruption detectors untouched, and that it reads no
label and no future data.

SYNTHETIC DATA NOTICE. Most tests below build small artificial frames. A
synthetic case can establish the direction, ordering and invariance of a
statistic -- which is what these assert. It cannot establish real-world
detection performance, and nothing here should be read as evidence of it.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
DET = ROOT / "backend" / "detection"
sys.path.insert(0, str(DET))


def _load(name):
    """
    Load a detection module from its file under a unique name. `predict` is
    imported bare by test_detection.py too; loading by path keeps the two
    sessions' module objects from being confused.
    """
    spec = importlib.util.spec_from_file_location(f"stat_{name}", DET / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"stat_{name}"] = module
    spec.loader.exec_module(module)
    return module


C = _load("calibration")
D = _load("detectors")
P = _load("predict")
R = _load("reference_levels")

PROCESSED = ROOT / "data" / "processed"
processed_available = (PROCESSED / "train_merchant_day.csv").exists()
needs_data = pytest.mark.skipif(not processed_available, reason="processed data not present")

#: 2026-01-05 is a Monday, so day i of this range has weekday i % 7.
FIRST_MONDAY = "2026-01-05"


def _frame(counts, merchant="SYN-0001", reference=12.0, start=FIRST_MONDAY,
           median_amount=5000.0, declined=0):
    """
    A merchant-day frame with one row per consecutive day from `start`.

    `reference` is the merchant's own trailing reference, set directly so these
    tests exercise the detector rather than the reference builder.
    """
    dates = pd.date_range(start, periods=len(counts), freq="D")
    rows = []
    for date, count in zip(dates, counts):
        rows.append({
            "merchant_id": merchant,
            "date": date.strftime("%Y-%m-%d"),
            "merchant_category": "Synthetic",
            "transaction_count": count,
            "declined_count": declined,
            "unique_cards": count,
            "has_activity": 1 if count > 0 else 0,
            "total_amount": count * median_amount,
            "median_amount": median_amount,
            "rejection_rate": (declined / count) if count else np.nan,
            "cancellation_rate": 0.0,
            "refund_rate": 0.0,
            "channel_ecommerce_count": count,
            "history_days": 30,
            "monitoring_state": "monitored",
            "reference_source": "merchant_own_28d_median",
            "ref_count": reference,
            "own_ref_count": reference,
            "cat_ref_count": np.nan,
            "cat_dispersion": np.nan,
            "own_past_tx_total": reference * 28,
            "own_past_declined_total": declined * 28,
            "log_median_amount": np.log(median_amount),
            "own_ref_log_amount": np.log(median_amount),
            "own_ref_log_amount_mad": 0.05,
            "own_ref_log_amount_sigma": max(0.05 * 1.4826, 0.10),
        })
    return pd.DataFrame(rows)


def _calibration_frame(weekend_lift=1.16, days=280, merchants=6, reference=12.0):
    """
    A frame big enough to estimate weekday factors from, with a controllable
    Friday/Saturday lift. `days` is per merchant.
    """
    frames = []
    rng = np.random.default_rng(7)
    for m in range(merchants):
        dates = pd.date_range(FIRST_MONDAY, periods=days // merchants, freq="D")
        counts = []
        for date in dates:
            lift = weekend_lift if date.dayofweek in (4, 5) else 1.0
            counts.append(int(round(reference * lift + rng.normal(0, 0.3))))
        frames.append(_frame(counts, merchant=f"SYN-{m:04d}", reference=reference,
                             start=dates[0].strftime("%Y-%m-%d")))
    return pd.concat(frames, ignore_index=True)


# --- estimating the factors -------------------------------------------------

def test_factors_are_normalised_to_mean_one():
    """
    The correction re-weights expectation across the week; it must not inflate
    or deflate the total.
    """
    factors = R.weekday_factors(_calibration_frame())
    assert set(factors) == set(range(7))
    assert np.isclose(np.mean(list(factors.values())), 1.0), \
        "factors must average exactly 1.0"


def test_factors_recover_a_known_weekend_lift():
    """A planted +30% Friday/Saturday pattern must come back out."""
    factors = R.weekday_factors(_calibration_frame(weekend_lift=1.30))
    weekend = np.mean([factors[4], factors[5]])
    weekday = np.mean([factors[d] for d in (0, 1, 2, 3, 6)])
    assert weekend / weekday > 1.20, f"expected a clear lift, got {weekend / weekday:.3f}"


def test_factors_are_flat_when_there_is_no_weekday_pattern():
    """No pattern in, no correction out -- within sampling noise."""
    factors = R.weekday_factors(_calibration_frame(weekend_lift=1.0))
    spread = max(factors.values()) - min(factors.values())
    assert spread < 0.10, f"invented a weekday pattern where none exists: {spread:.3f}"


def test_factors_fall_back_to_neutral_without_enough_observations():
    """
    Below MIN_WEEKDAY_ROWS per weekday the estimate is too noisy to trust, so
    the detector must keep its existing behaviour rather than correct with it.
    """
    factors = R.weekday_factors(_frame([12] * 14))
    assert factors == {day: 1.0 for day in range(7)}


def test_factors_are_neutral_on_an_empty_frame():
    factors = R.weekday_factors(_frame([12] * 10).iloc[0:0])
    assert factors == {day: 1.0 for day in range(7)}


def test_partial_weekday_coverage_makes_no_correction():
    """
    Correcting only some weekdays would shift the overall expectation, so
    partial coverage must produce no correction at all.
    """
    frame = _calibration_frame()
    # drop every Sunday, leaving six well-populated weekdays and one empty
    weekday = pd.to_datetime(frame["date"]).dt.dayofweek
    factors = R.weekday_factors(frame[weekday != 6])
    assert factors == {day: 1.0 for day in range(7)}


def test_factors_read_no_label():
    """Deleting the label columns must not move a single factor."""
    frame = _calibration_frame()
    frame["is_anomaly"] = 0
    frame["anomaly_type"] = "NORMAL"
    with_labels = R.weekday_factors(frame)
    without = R.weekday_factors(frame.drop(columns=["is_anomaly", "anomaly_type"]))
    assert with_labels == without


def test_factors_are_independent_of_row_order():
    frame = _calibration_frame()
    forward = R.weekday_factors(frame)
    shuffled = R.weekday_factors(frame.sample(frac=1.0, random_state=3))
    for day in range(7):
        assert np.isclose(forward[day], shuffled[day]), f"weekday {day} depends on row order"


# --- applying the factors ---------------------------------------------------

def test_apply_preserves_ref_count_and_row_order():
    """
    `ref_count` must survive untouched so both the raw and adjusted references
    stay inspectable, and row order must not change.
    """
    frame = _frame([12] * 14)
    factors = {0: 0.9, 1: 0.9, 2: 0.9, 3: 0.9, 4: 1.2, 5: 1.2, 6: 0.9}
    out = R.apply_weekday_factors(frame, factors)
    assert list(out["date"]) == list(frame["date"])
    np.testing.assert_array_equal(out["ref_count"].to_numpy(), frame["ref_count"].to_numpy())
    expected = frame["ref_count"].to_numpy() * np.array(
        [factors[pd.Timestamp(d).dayofweek] for d in frame["date"]])
    np.testing.assert_allclose(out["ref_count_weekday_adjusted"].to_numpy(), expected)


def test_adjustment_leaves_amount_decline_and_interruption_untouched():
    """
    The weekday effect does not exist in amounts (p = 0.192) or declines
    (p = 0.429) on region A, so those detectors must be bit-identical. S4 is
    deliberately left on the unadjusted reference too.
    """
    frame = _frame([12, 3, 12, 12, 0, 12, 12], declined=2)
    neutral = R.apply_weekday_factors(frame, {d: 1.0 for d in range(7)})
    adjusted = R.apply_weekday_factors(
        frame, {0: 0.9, 1: 0.9, 2: 0.9, 3: 0.9, 4: 1.2, 5: 1.2, 6: 0.9})

    before = D.compute_detector_statistics(neutral, 1.168)
    after = D.compute_detector_statistics(adjusted, 1.168)

    for detector in ("S2_amount", "S3_declined", "S4_interruption"):
        np.testing.assert_array_equal(
            pd.to_numeric(before[detector], errors="coerce").to_numpy(),
            pd.to_numeric(after[detector], errors="coerce").to_numpy(),
            err_msg=f"{detector} must not be affected by the weekday correction",
        )
    # and the volume detectors must have moved, or the test proves nothing
    assert not np.array_equal(
        pd.to_numeric(before["S1_drop"], errors="coerce").to_numpy(),
        pd.to_numeric(after["S1_drop"], errors="coerce").to_numpy(), equal_nan=True)


def test_absent_adjustment_column_falls_back_to_the_plain_reference():
    """A caller that never applied factors must get the old behaviour exactly."""
    frame = _frame([12, 3, 12, 12, 5, 12, 12])
    without = D.compute_detector_statistics(frame, 1.168)
    neutral = D.compute_detector_statistics(
        R.apply_weekday_factors(frame, {d: 1.0 for d in range(7)}), 1.168)
    for detector in D.DETECTOR_NAMES:
        np.testing.assert_array_equal(
            pd.to_numeric(without[detector], errors="coerce").to_numpy(),
            pd.to_numeric(neutral[detector], errors="coerce").to_numpy(),
            err_msg=f"{detector} changed without any factor being applied",
        )


# --- generalization: the correction must not hide a real anomaly ------------

@needs_data
def test_a_genuine_drop_is_still_detected_on_every_weekday():
    """
    The central risk. Raising Friday/Saturday expectation and lowering
    Tuesday-Thursday changes how extreme the same drop looks. A severe drop
    must remain detectable on all seven days, or the correction has bought
    accuracy on normal days at the cost of missing real events.
    """
    _, _, thresholds, dispersion = P.prepare()
    threshold = thresholds["S1_drop"][0]
    factors = {0: 0.9962, 1: 0.9094, 2: 0.9376, 3: 0.9196,
               4: 1.1276, 5: 1.1134, 6: 0.9962}

    missed = []
    for offset in range(7):
        # 20 steady days, then a collapse to 1 transaction on weekday `offset`
        counts = [12] * 20
        counts[-1] = 1
        start = (pd.Timestamp(FIRST_MONDAY) + pd.Timedelta(days=offset - 19)).strftime("%Y-%m-%d")
        frame = R.apply_weekday_factors(_frame(counts, start=start), factors)
        assert pd.Timestamp(frame["date"].iloc[-1]).dayofweek == offset
        statistic = float(D.compute_detector_statistics(frame, dispersion)["S1_drop"].iloc[-1])
        if statistic < threshold:
            missed.append((offset, round(statistic, 3)))
    assert not missed, f"a severe drop became undetectable on weekdays {missed}"


@needs_data
def test_a_merchant_with_an_inverted_weekday_pattern_is_not_falsely_flagged():
    """
    The risk flagged in the audit: 2 of 35 real merchants show no weekend lift
    at all (factor below 1.0). A pooled factor raises their Friday/Saturday
    expectation wrongly, which could manufacture drop alerts.

    This builds the adversarial case -- a merchant that is BUSIER midweek and
    quieter at the weekend, the opposite of the pooled pattern -- and requires
    that its ordinary days stay unflagged.
    """
    _, _, thresholds, dispersion = P.prepare()
    factors = {0: 0.9962, 1: 0.9094, 2: 0.9376, 3: 0.9196,
               4: 1.1276, 5: 1.1134, 6: 0.9962}

    dates = pd.date_range(FIRST_MONDAY, periods=28, freq="D")
    # inverted: 10 at the weekend, 14 midweek, against a reference of 12
    counts = [10 if d.dayofweek in (4, 5) else 14 for d in dates]
    frame = R.apply_weekday_factors(_frame(counts, reference=12.0), factors)
    scored = C.apply_scores(D.compute_detector_statistics(frame, dispersion), thresholds)

    flagged = scored[scored["is_anomaly_statistical"] == 1]
    assert len(flagged) == 0, (
        "a merchant whose weekday pattern is the opposite of the pooled one was "
        f"flagged on {len(flagged)} ordinary day(s): "
        f"{list(zip(flagged['date'], flagged['anomaly_score'].round(1)))}")


@needs_data
def test_a_low_volume_merchant_is_not_destabilised():
    """
    A multiplier on a small reference is a small absolute change. A merchant
    averaging 2 transactions a day must not start alerting on ordinary days.
    """
    _, _, thresholds, dispersion = P.prepare()
    factors = {0: 0.9962, 1: 0.9094, 2: 0.9376, 3: 0.9196,
               4: 1.1276, 5: 1.1134, 6: 0.9962}
    frame = R.apply_weekday_factors(_frame([2, 2, 3, 1, 2, 2, 2, 3, 2, 1, 2, 2, 2, 3],
                                           reference=2.0), factors)
    scored = C.apply_scores(D.compute_detector_statistics(frame, dispersion), thresholds)
    assert int((scored["is_anomaly_statistical"] == 1).sum()) == 0


def test_rows_without_a_reference_are_unaffected():
    """A merchant with no own reference has nothing to adjust."""
    frame = _frame([12] * 7)
    frame["ref_count"] = np.nan
    frame["own_ref_count"] = np.nan
    frame["monitoring_state"] = "not_monitored"
    out = R.apply_weekday_factors(frame, {d: 1.2 for d in range(7)})
    assert out["ref_count_weekday_adjusted"].isna().all()
    statistics = D.compute_detector_statistics(out, 1.168)
    for detector in D.DETECTOR_NAMES:
        assert pd.to_numeric(statistics[detector], errors="coerce").isna().all()


def test_no_weekday_is_hardcoded_as_anomalous_or_normal():
    """
    The factors must come from the data, not from a rule naming a day. A
    hardcoded weekday would be exactly the memorisation this is meant to avoid.
    """
    import ast

    names = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
             "sunday", "weekend"}
    for module in ("reference_levels.py", "detectors.py", "calibration.py"):
        tree = ast.parse((DET / module).read_text(encoding="utf-8"))

        # Docstrings and comments may discuss weekdays freely -- that is
        # documentation, not logic. Only executable strings and identifiers
        # matter, so collect the docstring nodes and exclude them.
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                body = getattr(node, "body", [])
                if (body and isinstance(body[0], ast.Expr)
                        and isinstance(body[0].value, ast.Constant)
                        and isinstance(body[0].value.value, str)):
                    docstrings.add(id(body[0].value))

        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                    and id(node) not in docstrings:
                assert not any(day in node.value.lower() for day in names), \
                    f"{module} names a weekday in an executable string: {node.value!r}"
            if isinstance(node, ast.Name):
                assert not any(day in node.id.lower() for day in names), \
                    f"{module} has an identifier naming a weekday: {node.id}"


# --- against the real data -------------------------------------------------

@needs_data
def test_fitted_factors_match_the_measured_weekday_pattern():
    """
    The factors the pipeline actually fits must reproduce the audited pattern:
    Friday and Saturday above 1, the other five below or at 1.
    """
    train, _, _, _ = P.prepare()
    calibration = train[pd.to_datetime(train["date"]) <= P.CALIBRATION_END]
    factors = R.weekday_factors(calibration)

    assert factors[4] > 1.05 and factors[5] > 1.05, "expected a Friday/Saturday lift"
    for day in (0, 1, 2, 3, 6):
        assert factors[day] <= 1.01, f"weekday {day} unexpectedly above 1"
    assert np.isclose(np.mean(list(factors.values())), 1.0)


@needs_data
def test_factors_come_from_the_calibration_region_only():
    """
    The factors are a fitted parameter, so corrupting the development window
    must not move them -- the same guarantee phi and the thresholds have.
    """
    train_md, test_md, _ = R.load_merchant_day()
    train_ref, _ = R.build_references(train_md, test_md)
    calibration_mask = pd.to_datetime(train_ref["date"]) <= P.CALIBRATION_END

    reference = R.weekday_factors(train_ref[calibration_mask])

    tampered = train_ref.copy()
    after = ~calibration_mask
    tampered.loc[after, "transaction_count"] = tampered.loc[after, "transaction_count"] * 50
    assert R.weekday_factors(tampered[calibration_mask]) == reference


@needs_data
def test_published_output_carries_both_references():
    """Both the raw and the adjusted reference stay available downstream."""
    train, test, _, _ = P.prepare()
    for frame in (train, test):
        assert "ref_count" in frame.columns
        assert "ref_count_weekday_adjusted" in frame.columns
        assert "weekday_factor" in frame.columns
        scored = frame[frame["monitoring_state"] == "monitored"]
        assert scored["weekday_factor"].between(0.5, 2.0).all(), \
            "a weekday factor outside [0.5, 2.0] is implausible and probably a bug"
