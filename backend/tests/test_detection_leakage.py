"""
Leakage perturbation tests T1-T6 for the rebuilt detector.

Run with: pytest backend/tests/test_detection_leakage.py (ported from test_leakage_v2.py on feature/model-improvements)

PROVENANCE. These six experiments were described in
docs/official_requirements_compliance_audit.md section 3 and reported as
passing, but the harness that ran them lived in a scratch directory and was
never committed -- so until this file existed, five of the six could not be
re-run by anyone. T6 was committed separately as
test_detection_statistical.test_predictions_are_identical_without_any_label_column and
is re-asserted here through the same harness so all six sit together.

WHAT EACH TEST ESTABLISHES. The pipeline is handed deliberately corrupted
copies of its inputs and must produce bit-identical output for every row that
could not legitimately depend on the corrupted data:

  T1  tamper the last test day              -> all train + earlier test rows inert
  T2  tamper the late test period           -> all train + earlier test rows inert
  T3  tamper the ENTIRE test period         -> all train rows inert
  T4  tamper region B (the dev window)      -> all region-A rows inert,
                                               plus phi and all five thresholds
  T5  invert EVERY training label           -> all rows inert, plus phi and
                                               thresholds
  T6  delete the label columns outright     -> pipeline runs, output identical

A test passes only when every value required to be inert is unchanged under
exact comparison, NaN for NaN. Nothing on disk is touched: every experiment
mutates in-memory copies and passes them to predict.prepare().

WHAT THESE TESTS DO NOT ESTABLISH. They show the pipeline cannot see forward in
time and cannot read a label. They say nothing about whether it detects
anomalies well. No metric appears in this file.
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

#: Scaled x50 where a test tampers a row. Chosen to drive every detector: the
#: count side (S1, S2_surge, S4), the amount side (S2_amount) and the decline
#: side (S3), so an inert result is not merely an untouched input.
TAMPER_COLUMNS = ["transaction_count", "total_amount", "accepted_amount",
                  "declined_count", "median_amount", "unique_cards"]

#: Values that must be bit-identical on any row that cannot legitimately
#: depend on the tampered data. `is_anomaly_statistical` is the statistical
#: decision alone -- the operational flag also carries business-rule
#: violations, which are read per row from the transaction files and are not
#: part of the leakage question.
INERT_VALUES = (["ref_count", "anomaly_score", "is_anomaly_statistical", "if_raw_score"]
                + list(D.DETECTOR_NAMES))


@pytest.fixture(scope="module")
def baseline():
    """The untampered pipeline, computed once."""
    train_md, test_md, _ = R.load_merchant_day()
    train, test, thresholds, dispersion = P.prepare(train_md.copy(), test_md.copy())
    return {"train_md": train_md, "test_md": test_md, "train": train, "test": test,
            "thresholds": thresholds, "dispersion": dispersion}


def _tamper(frame, mask):
    """Scale the tamper columns x50 on the masked rows of a copy."""
    out = frame.copy()
    assert mask.sum() > 0, "the tamper mask selected no rows"
    for column in TAMPER_COLUMNS:
        if column in out.columns:
            out.loc[mask, column] = pd.to_numeric(out.loc[mask, column],
                                                  errors="coerce") * 50
    return out


def _assert_inert(expected, actual, row_mask, label):
    """Every INERT_VALUES entry must be unchanged on the masked rows."""
    assert len(expected) == len(actual), f"{label}: row count changed"
    mask = row_mask.to_numpy() if hasattr(row_mask, "to_numpy") else row_mask
    changed = []
    for column in INERT_VALUES:
        if column not in expected.columns:
            continue
        left = pd.to_numeric(expected.loc[mask, column], errors="coerce").to_numpy()
        right = pd.to_numeric(actual.loc[mask, column], errors="coerce").to_numpy()
        if not np.array_equal(left, right, equal_nan=True):
            differing = int((~((left == right) | (np.isnan(left) & np.isnan(right)))).sum())
            changed.append(f"{column} ({differing} rows)")
    assert not changed, (
        f"{label}: future or label information reached rows that must not depend on it: "
        + ", ".join(changed))


def _assert_calibration_identical(baseline, thresholds, dispersion, label):
    """Phi and all five thresholds must be bit-identical."""
    assert dispersion == baseline["dispersion"], f"{label}: the dispersion estimate moved"
    assert thresholds == baseline["thresholds"], f"{label}: a threshold moved"


# ---------------------------------------------------------------------------
# T1-T3: future test data must never reach earlier predictions
# ---------------------------------------------------------------------------

@needs_data
def test_T1_tampering_the_last_test_day_changes_nothing_earlier(baseline):
    """
    T1. Corrupt the final test day. Every training row and every earlier test
    row must be bit-identical: a prediction may use the past, never the future.
    """
    test_md = baseline["test_md"]
    last_day = test_md["date"] == test_md["date"].max()
    tampered = _tamper(test_md, last_day)

    train, test, thresholds, dispersion = P.prepare(baseline["train_md"].copy(), tampered)

    _assert_inert(baseline["train"], train, np.ones(len(train), dtype=bool), "T1 train")
    _assert_inert(baseline["test"], test, (~last_day).to_numpy(), "T1 earlier test rows")
    _assert_calibration_identical(baseline, thresholds, dispersion, "T1")


@needs_data
def test_T2_tampering_the_late_test_period_changes_nothing_earlier(baseline):
    """
    T2. Corrupt the last third of the test period, not just one day. A
    single-day result could be luck; a multi-day block could not.
    """
    test_md = baseline["test_md"]
    dates = sorted(test_md["date"].unique())
    cutoff = dates[int(len(dates) * 2 / 3)]
    late = test_md["date"] >= cutoff
    tampered = _tamper(test_md, late)

    train, test, thresholds, dispersion = P.prepare(baseline["train_md"].copy(), tampered)

    _assert_inert(baseline["train"], train, np.ones(len(train), dtype=bool), "T2 train")
    _assert_inert(baseline["test"], test, (~late).to_numpy(), "T2 earlier test rows")
    _assert_calibration_identical(baseline, thresholds, dispersion, "T2")


@needs_data
def test_T3_tampering_the_entire_test_period_changes_no_training_row(baseline):
    """
    T3. Corrupt every single test row. All 1,890 training rows, the dispersion
    estimate and all five thresholds must be untouched -- the test period
    cannot influence anything fitted.
    """
    test_md = baseline["test_md"]
    everything = pd.Series(True, index=test_md.index)
    tampered = _tamper(test_md, everything)

    train, _, thresholds, dispersion = P.prepare(baseline["train_md"].copy(), tampered)

    _assert_inert(baseline["train"], train, np.ones(len(train), dtype=bool), "T3 train")
    _assert_calibration_identical(baseline, thresholds, dispersion, "T3")


# ---------------------------------------------------------------------------
# T4: the development window must not influence calibration
# ---------------------------------------------------------------------------

@needs_data
def test_T4_tampering_region_b_changes_no_calibration_row(baseline):
    """
    T4. Corrupt region B, the labelled development window. Region A is the only
    permitted source of fitted parameters, so every region-A row, phi and all
    five thresholds must be bit-identical.

    Region B is derived as the training rows after CALIBRATION_END rather than
    written as a date literal, so this test keeps working when the boundary
    moves.
    """
    train_md = baseline["train_md"]
    region_b = pd.to_datetime(train_md["date"]) > P.CALIBRATION_END
    assert region_b.sum() > 0, "expected training rows after the calibration cut-off"
    tampered = _tamper(train_md, region_b)

    train, _, thresholds, dispersion = P.prepare(tampered, baseline["test_md"].copy())

    _assert_inert(baseline["train"], train, (~region_b).to_numpy(), "T4 region A")
    _assert_calibration_identical(baseline, thresholds, dispersion, "T4")


# ---------------------------------------------------------------------------
# T5, T6: labels must not reach anything
# ---------------------------------------------------------------------------

@needs_data
def test_T5_inverting_every_training_label_changes_nothing(baseline):
    """
    T5. Invert every training label: every normal day becomes anomalous and
    every anomalous day normal. If any label influenced any fitted parameter or
    any score, this cannot pass.
    """
    train_md = baseline["train_md"].copy()
    assert "is_anomaly" in train_md.columns, "expected a labelled training frame"
    original_positives = int(train_md["is_anomaly"].sum())

    train_md["is_anomaly"] = 1 - pd.to_numeric(train_md["is_anomaly"])
    train_md["anomaly_type"] = np.where(train_md["is_anomaly"] == 1,
                                        "DROP_VOLUME", "NORMAL")
    inverted_positives = int(train_md["is_anomaly"].sum())
    assert inverted_positives == len(train_md) - original_positives, \
        "the inversion did not take effect"

    train, test, thresholds, dispersion = P.prepare(train_md, baseline["test_md"].copy())

    _assert_inert(baseline["train"], train, np.ones(len(train), dtype=bool), "T5 train")
    _assert_inert(baseline["test"], test, np.ones(len(test), dtype=bool), "T5 test")
    _assert_calibration_identical(baseline, thresholds, dispersion, "T5")


@needs_data
def test_T6_deleting_the_label_columns_changes_nothing(baseline):
    """
    T6. Delete the label columns outright. The pipeline must still run and
    produce identical output -- the strongest available statement that no score
    depends on ground truth.

    Also asserted from the other direction by
    test_detection_statistical.test_predictions_are_identical_without_any_label_column;
    kept here so all six experiments can be run and read together.
    """
    train_md = baseline["train_md"].copy()
    stripped = train_md.drop(columns=[c for c in P.LABEL_COLUMNS if c in train_md.columns])
    assert not [c for c in stripped.columns if c in P.LABEL_COLUMNS], \
        "the label columns were not removed"

    train, test, thresholds, dispersion = P.prepare(stripped, baseline["test_md"].copy())

    _assert_inert(baseline["train"], train, np.ones(len(train), dtype=bool), "T6 train")
    _assert_inert(baseline["test"], test, np.ones(len(test), dtype=bool), "T6 test")
    _assert_calibration_identical(baseline, thresholds, dispersion, "T6")


# ---------------------------------------------------------------------------
# the harness must be capable of detecting leakage at all
# ---------------------------------------------------------------------------

@needs_data
def test_the_tampering_harness_actually_perturbs_the_scores(baseline):
    """
    A guard on the six tests above. If `_tamper` silently did nothing -- a
    renamed column, a dtype that refuses the multiply -- every test would pass
    while establishing nothing. So confirm the tampered rows THEMSELVES change.
    """
    test_md = baseline["test_md"]
    last_day = test_md["date"] == test_md["date"].max()
    tampered = _tamper(test_md, last_day)

    # the input really was altered
    for column in TAMPER_COLUMNS:
        if column in test_md.columns:
            before = pd.to_numeric(test_md.loc[last_day, column], errors="coerce")
            after = pd.to_numeric(tampered.loc[last_day, column], errors="coerce")
            assert not np.array_equal(before.to_numpy(), after.to_numpy(), equal_nan=True), \
                f"{column} was not tampered"

    # and it moved the scores on the tampered rows
    _, test, _, _ = P.prepare(baseline["train_md"].copy(), tampered)
    before = baseline["test"].loc[last_day.to_numpy(), "anomaly_score"].to_numpy()
    after = test.loc[last_day.to_numpy(), "anomaly_score"].to_numpy()
    assert not np.array_equal(before, after, equal_nan=True), (
        "tampering changed no score at all, so the leakage tests prove nothing")
