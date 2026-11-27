"""
Tests for the explanation generator (backend/explanations).

    pytest backend/tests

They need only data/processed/. Training labels are used only to choose
which days to explain, never as evidence.
"""

import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.explanations import CONTRACT_COLUMNS, build_context, explain, explain_many  # noqa: E402
from backend.explanations.wording import FORBIDDEN_TERMS, check_wording  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
LABEL_TO_SIGNAL = {"DROP_VOLUME": "S1", "ATYPICAL_SURGE": "S2", "SPIKE_AMOUNT": "S2",
                   "SPIKE_DECLINED": "S3", "INTERRUPTION": "S4"}


@pytest.fixture(scope="module")
def ctx():
    return build_context()


@pytest.fixture(scope="module")
def labelled():
    labels = pd.read_csv(PROCESSED / "clean_train_labels.csv", dtype={"merchant_id": str, "date": str})
    return labels[labels["is_anomaly"] == 1]


@pytest.fixture(scope="module")
def merchant_day():
    dtypes = {"merchant_id": str, "date": str}
    days = pd.concat([pd.read_csv(PROCESSED / "train_merchant_day.csv", dtype=dtypes),
                      pd.read_csv(PROCESSED / "test_merchant_day.csv", dtype=dtypes)])
    return days.set_index(["merchant_id", "date"])


# --- every labelled anomaly gets a correct, grounded explanation ------------------

def test_all_labelled_anomalies_are_explained(ctx, labelled, merchant_day):
    for r in labelled.itertuples():
        e = explain(r.merchant_id, r.date, LABEL_TO_SIGNAL[r.anomaly_type], context=ctx)
        text = e.explanation
        assert r.merchant_id in text
        assert pd.Timestamp(r.date).strftime("%B") in text
        assert e.reference_value is not None and e.reference_description
        assert "Suggested next step:" in text
        # the observed value is exactly the processed data
        assert e.observed_value == pytest.approx(merchant_day.loc[(r.merchant_id, r.date), e.indicator], abs=1e-3)
        # direction matches the signal
        if e.signal in ("S1", "S4"):
            assert e.deviation_pct < 0
        else:
            assert e.deviation_pct > 0
        assert not any(term in text.lower() for term in FORBIDDEN_TERMS)


def test_training_labels_are_never_evidence(ctx):
    assert "is_anomaly" not in ctx.days.columns and "anomaly_type" not in ctx.days.columns
    assert "masked_pan" not in ctx.days.columns and "masked_pan" not in ctx.transactions.columns


# --- references ----------------------------------------------------------------

def test_reference_is_not_pulled_down_by_the_anomaly(ctx):
    """MER-3964 was silent 18-23 Oct: its reference must stay at its normal level."""
    refs = ctx.days.loc["MER-3964"].loc["2026-10-18":"2026-10-23", "ref_count_28d"]
    assert refs.min() >= 13 and refs.max() - refs.min() <= 1
    # MER-5940's rejection reference stays at its normal ~4% during its 5-day episode
    assert ctx.days.loc[("MER-5940", "2026-10-21"), "ref_rejection_28d"] < 0.05


def test_detector_exclusions_are_used(ctx):
    """Days passed in `exclude` are left out of later references."""
    flagged = pd.DataFrame({"merchant_id": ["MER-7175"] * 5,
                            "date": [f"2026-10-{d}" for d in range(25, 30)], "is_anomaly": 1})
    with_exclusion = build_context(exclude=flagged)
    without = ctx.days.loc[("MER-7175", "2026-11-10"), "ref_count_28d"]
    assert with_exclusion.days.loc[("MER-7175", "2026-11-10"), "ref_count_28d"] > without


def test_references_use_past_days_only(tmp_path):
    """Changing every day after 1 Nov must not change any reference up to 1 Nov."""
    for f in PROCESSED.glob("*.csv"):
        shutil.copy(f, tmp_path / f.name)
    test = pd.read_csv(tmp_path / "test_merchant_day.csv", dtype={"merchant_id": str, "date": str})
    later = test["date"] > "2026-11-01"
    for col in ["transaction_count", "declined_count", "total_amount", "unique_cards"]:
        test.loc[later, col] = test.loc[later, col] * 10
    test.to_csv(tmp_path / "test_merchant_day.csv", index=False)

    original, altered = build_context(), build_context(tmp_path)
    cols = [c for c in original.days.columns if c.startswith("ref_") or c == "weekday_factor"]
    before = original.days.index.get_level_values("date") <= "2026-11-01"
    pd.testing.assert_frame_equal(original.days.loc[before, cols], altered.days.loc[before, cols])


# --- specific situations ------------------------------------------------------------

def test_interruption_reports_last_payment_and_streak(ctx):
    e = explain("MER-3964", "2026-10-20", "S4", context=ctx)
    assert e.observed_value == 0
    assert "day 3 in a row without any payment" in e.explanation
    assert "17 October 2026 at" in e.explanation


def test_channel_level_rejection_incident_is_recognised(ctx):
    """5 Nov: E-commerce declines rose across many merchants (no labels in the test period)."""
    e = explain("MER-1741", "2026-11-05", "S3", context=ctx)
    assert "channel-level issue" in e.explanation
    assert "possible shared incident" in e.suggested_action


def test_merchant_specific_rejection_is_recognised(ctx):
    e = explain("MER-5940", "2026-10-21", "S3", context=ctx)
    assert "appears specific to this merchant" in e.explanation


def test_holiday_is_mentioned(ctx):
    e = explain("MER-3470", "2026-11-01", context=ctx)
    assert "public holiday (Revolution Day)" in e.explanation


def test_new_merchant_uses_category_reference(ctx):
    e = explain("MER-6060", "2026-11-05", "S1", context=ctx)
    assert e.reference_method == "category_median"
    assert "new and has little history" in e.explanation


def test_low_volume_caveat(ctx):
    e = explain("MER-5940", "2026-10-18", "S3", context=ctx)   # 8 payments
    assert "based on only 8 payments" in e.explanation


def test_signal_is_inferred_when_missing(ctx):
    assert explain("MER-7175", "2026-10-25", context=ctx).signal == "S4"
    assert explain("MER-4705", "2026-10-21", context=ctx).signal == "S2"
    e = explain("MER-5940", "2026-10-21", context=ctx)
    assert e.signal == "S3" and e.signal_inferred


def test_score_and_criticality_are_shown_when_given(ctx):
    e = explain("MER-3964", "2026-10-18", "S4", score=0.934, criticality="high", context=ctx)
    assert "Detection: criticality high and anomaly score 0.93." in e.explanation


# --- batch interface for predict.py ---------------------------------------------------

def test_explain_many_fills_contract_columns(ctx):
    rows = pd.DataFrame({
        "merchant_id": ["MER-3964", "MER-1000", "MER-5940"],
        "date": ["2026-10-18", "2026-10-18", "2026-10-21"],
        "is_anomaly": [1, 0, 1],
        "anomaly_score": [0.9, 0.1, 0.8],
        "signal": ["S4", None, None],
    })
    out = explain_many(rows, ctx)
    assert all(c in out.columns for c in CONTRACT_COLUMNS)
    assert out.loc[1, "explanation"] is None            # not an anomaly -> empty
    assert out.loc[2, "signal"] == "S3"                  # inferred
    assert "; " in out.loc[0, "contributing_factors"] or out.loc[0, "contributing_factors"]


# --- wording rules ----------------------------------------------------------------------

@pytest.mark.parametrize("text", ["This looks like fraud.", "Suspicious payments.", "It was caused by the bank."])
def test_forbidden_wording_is_rejected(text):
    with pytest.raises(ValueError):
        check_wording(text)


def test_errors_are_clear(ctx):
    with pytest.raises(KeyError):
        explain("MER-0000", "2026-10-18", "S1", context=ctx)
    with pytest.raises(ValueError):
        explain("MER-3964", "2026-10-18", "S9", context=ctx)
