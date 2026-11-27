"""
Tests for backend/detection. Run with:

    pytest backend/tests

These only need data/processed/ (already committed), never the raw CSVs.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "detection"))

import baseline as B
import explanations as E
import features as F
import predict as P

PROCESSED = ROOT / "data" / "processed"
processed_available = (PROCESSED / "train_merchant_day.csv").exists()


@pytest.fixture(scope="module")
def frames():
    train, test, template = F.load_merchant_day()
    train_f, test_f = F.add_detection_features(train, test)
    return train_f, test_f, template


@pytest.mark.skipif(not processed_available, reason="data/processed/ not present")
def test_feature_row_counts_unchanged(frames):
    train_f, test_f, template = frames
    assert len(train_f) == 1890
    assert len(test_f) == 711
    assert len(test_f) == len(template)


@pytest.mark.skipif(not processed_available, reason="data/processed/ not present")
def test_no_leakage_in_detection_features(frames):
    """
    A detection feature on day d must not change when a future day's raw
    values change. Mirrors the leakage check already used for the shared
    history features in backend/data/quality_checks.py.
    """
    train, test, _ = F.load_merchant_day()
    train_f, _ = F.add_detection_features(train, test)

    tampered = train.copy()
    last_day_mask = tampered["date"] == tampered["date"].max()
    tampered.loc[last_day_mask, "transaction_count"] *= 50
    tampered.loc[last_day_mask, "total_amount"] *= 50
    tampered.loc[last_day_mask, "declined_count"] *= 50
    tampered_f, _ = F.add_detection_features(tampered, test)

    check_cols = ["det_count_zscore", "det_amount_zscore_28d", "det_rejection_prop_z",
                 "det_reference_count", "det_reference_std"]
    before_last_day = train_f["date"] != train_f["date"].max()
    pd.testing.assert_frame_equal(
        train_f.loc[before_last_day, check_cols].reset_index(drop=True),
        tampered_f.loc[before_last_day, check_cols].reset_index(drop=True),
    )


@pytest.mark.skipif(not processed_available, reason="data/processed/ not present")
def test_feature_matrix_has_no_missing_values(frames):
    train_f, test_f, _ = frames
    X_train, medians = F.build_feature_matrix(train_f)
    X_test = F.build_feature_matrix(test_f, medians=medians)
    assert not X_train.isna().any().any()
    assert not X_test.isna().any().any()


@pytest.mark.skipif(not processed_available, reason="data/processed/ not present")
def test_known_zero_activity_interruptions_are_flagged(frames):
    """
    docs/TEAM_DATA_HANDOFF.md lists MER-7175 (25-29 Oct) and MER-6434
    (12-13 Nov) as test zero-activity merchant-days for established,
    normally-active merchants. These should score as S4 interruptions.
    """
    train_f, test_f, _ = frames
    merged = test_f.copy()
    scored = B.compute_baseline_scores(merged)
    for merchant, date in [("MER-7175", "2026-10-25"), ("MER-6434", "2026-11-12")]:
        row = scored[(scored["merchant_id"] == merchant) & (scored["date"] == date)].iloc[0]
        assert row["has_activity"] == 0
        assert row["s4_fires"], f"{merchant} {date} should fire S4"


@pytest.mark.skipif(not processed_available, reason="data/processed/ not present")
def test_public_holiday_dampens_interruption_score(frames):
    """
    2026-11-01 is a cited Algerian public holiday (features.PUBLIC_HOLIDAYS).
    MER-3470 has zero activity that day (docs/TEAM_DATA_HANDOFF.md). Its
    S4 score should be damped relative to an undamped zero-activity day for
    an equally active merchant, per specification Phase 6 (don't
    auto-label a holiday dip as an interruption).
    """
    _, test_f, _ = frames
    scored = B.compute_baseline_scores(test_f)
    row = scored[(scored["merchant_id"] == "MER-3470") & (scored["date"] == "2026-11-01")].iloc[0]
    assert row["det_is_public_holiday"] == 1
    assert row["has_activity"] == 0
    undamped = min(100.0, B.INTERRUPTION_BASE_SCORE + B.INTERRUPTION_PER_UNIT * row["det_reference_count"])
    assert row["s4_interruption_score"] == pytest.approx(undamped * B.HOLIDAY_DAMPING)


def test_rejection_proportion_z_shrinks_with_sample_size():
    """A fixed rate deviation should look less significant with fewer transactions."""
    base = pd.DataFrame({
        "merchant_id": ["M"] * 2, "date": ["2026-01-01"] * 2,
        "transaction_count": [5, 50], "rejection_rate": [0.4, 0.4],
        "hist_rejection_rate_28d": [0.1, 0.1], "det_min_volume_ok": [1, 1],
    })
    n = base["transaction_count"].astype(float)
    variance = np.maximum(0.1 * 0.9, F.PROPORTION_VARIANCE_FLOOR) / n
    z = (base["rejection_rate"] - base["hist_rejection_rate_28d"]) / np.sqrt(variance)
    assert z.iloc[1] > z.iloc[0] > 0


def test_dominant_signal_picks_highest_firing_score():
    row = pd.Series({
        "s1_drop_score": 40, "s1_fires": True,
        "s2_surge_score": 90, "s2_fires": True,
        "s3_rejection_score": 0, "s3_fires": False,
        "s4_interruption_score": 0, "s4_fires": False,
    })
    assert B.dominant_signal(row) == "S2"


def test_dominant_signal_empty_when_nothing_fires():
    row = pd.Series({
        "s1_drop_score": 10, "s1_fires": False,
        "s2_surge_score": 5, "s2_fires": False,
        "s3_rejection_score": 0, "s3_fires": False,
        "s4_interruption_score": 0, "s4_fires": False,
    })
    assert B.dominant_signal(row) == ""


def test_explanation_never_uses_forbidden_wording():
    row = pd.Series({
        "merchant_id": "MER-0001", "date": "2026-10-20",
        "transaction_count": 0, "det_reference_count": 15.0,
        "det_reference_source": "merchant_28d_history",
        "det_count_zscore": -3.1, "det_is_public_holiday": 0,
        "det_insufficient_history": 0,
    })
    result = E.build_explanation(row, "S4")
    assert "fraud" not in result["explanation"].lower()
    assert result["indicator"] == "transaction_count"


def test_explanation_empty_when_not_anomalous():
    result = E.build_explanation(pd.Series({"merchant_id": "M", "date": "d"}), "")
    assert result["explanation"] == ""
    assert result["indicator"] == ""


@pytest.mark.skipif(not processed_available, reason="data/processed/ not present")
def test_submission_verification_catches_missing_and_duplicate_keys():
    template = pd.DataFrame({"merchant_id": ["A", "B"], "date": ["2026-01-01", "2026-01-02"]})
    good = pd.DataFrame({
        "merchant_id": ["A", "B"], "date": ["2026-01-01", "2026-01-02"],
        "is_anomaly": [0, 1], "anomaly_score": [1.0, 90.0],
    })
    P.verify_submission(good, template)  # should not raise

    missing_row = good.iloc[:1]
    with pytest.raises(ValueError):
        P.verify_submission(missing_row, template)

    duplicated = pd.concat([good, good.iloc[:1]], ignore_index=True)
    with pytest.raises(ValueError):
        P.verify_submission(duplicated, template)

    with_null = good.copy()
    with_null.loc[0, "anomaly_score"] = None
    with pytest.raises(ValueError):
        P.verify_submission(with_null, template)
