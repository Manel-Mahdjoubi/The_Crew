"""
Unit tests for backend/incidents/evidence.py on small synthetic frames.

    pytest backend/tests/test_incident_evidence.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "incidents"))

import evidence as E  # noqa: E402

CHANNEL = "E-commerce (CIB / Edahabia)"


def days(n, start="2026-09-01"):
    return [d.strftime("%Y-%m-%d") for d in pd.date_range(start, periods=n)]


def transactions(spec):
    """spec: list of (merchant_id, date, channel, accepted, declined)."""
    rows = []
    for merchant, date, channel, accepted, declined in spec:
        rows += [{"merchant_id": merchant, "date": date, "payment_channel": channel,
                  "transaction_status": "Accepted"}] * accepted
        rows += [{"merchant_id": merchant, "date": date, "payment_channel": channel,
                  "transaction_status": "Declined"}] * declined
    return pd.DataFrame(rows)


def steady_channel(n_days=40, accepted=19, declined=1, merchants=("M1", "M2")):
    return [(m, d, CHANNEL, accepted, declined) for d in days(n_days) for m in merchants]


# --- channel-day rejection ------------------------------------------------------------

def test_reference_uses_only_previous_days():
    tx = transactions(steady_channel())
    base = E.channel_day_rejection(E.merchant_channel_day(tx)).set_index("date")
    target = days(40)[30]
    spiked = transactions([s if s[1] != target else (s[0], s[1], s[2], 5, 15) for s in steady_channel()])
    after = E.channel_day_rejection(E.merchant_channel_day(spiked)).set_index("date")

    # The spike day's own reference and every earlier day are unchanged...
    assert after.loc[target, "reference_rate"] == pytest.approx(base.loc[target, "reference_rate"])
    earlier = [d for d in days(40) if d <= target]
    pd.testing.assert_series_equal(after.loc[earlier, "reference_rate"], base.loc[earlier, "reference_rate"])
    # ...and the next day's reference does include it.
    assert after.loc[days(40)[31], "reference_rate"] > base.loc[days(40)[31], "reference_rate"]
    # The spike itself is detected as a large positive deviation.
    assert after.loc[target, "rejection_rate"] == pytest.approx(30 / 40)
    assert after.loc[target, "zscore"] > 10


def test_reference_needs_enough_past_days():
    out = E.channel_day_rejection(E.merchant_channel_day(transactions(steady_channel()))).set_index("date")
    first_with_reference = days(40)[E.MIN_REFERENCE_DAYS]
    assert out.loc[days(40)[: E.MIN_REFERENCE_DAYS], "reference_rate"].isna().all()
    assert out.loc[first_with_reference, "reference_rate"] == pytest.approx(0.05)
    assert out.loc[first_with_reference, "reference_days"] == E.MIN_REFERENCE_DAYS


def test_window_is_28_calendar_days_not_28_rows():
    every_other_day = [s for i, s in enumerate(steady_channel(n_days=60, merchants=("M1",))) if i % 2 == 0]
    out = E.channel_day_rejection(E.merchant_channel_day(transactions(every_other_day))).set_index("date")
    assert out["reference_days"].max() == E.REFERENCE_WINDOW_DAYS // 2


def test_zero_history_rate_uses_the_floor_instead_of_dividing_by_zero():
    spec = [("M1", d, CHANNEL, 20, 0) for d in days(20)] + [("M1", days(21)[20], CHANNEL, 18, 2)]
    out = E.channel_day_rejection(E.merchant_channel_day(transactions(spec))).set_index("date")
    last = out.loc[days(21)[20]]
    assert last["reference_rate"] == 0
    assert np.isfinite(last["zscore"]) and last["zscore"] > 0


def test_merchants_with_declines_counts_distinct_merchants():
    spec = [("M1", "2026-09-01", CHANNEL, 5, 2), ("M2", "2026-09-01", CHANNEL, 5, 0),
            ("M3", "2026-09-01", CHANNEL, 5, 1), ("M3", "2026-09-01", "Mobile App", 5, 3)]
    out = E.channel_day_rejection(E.merchant_channel_day(transactions(spec))).set_index("payment_channel")
    assert out.loc[CHANNEL, "merchants_with_declines"] == 2
    assert out.loc[CHANNEL, "declined"] == 3 and out.loc[CHANNEL, "transactions"] == 18
    assert out.loc["Mobile App", "merchants_with_declines"] == 1


# --- category and network volume --------------------------------------------------------

def merchant_day(rows):
    """rows: (merchant_id, date, category, count, reference)."""
    return pd.DataFrame([{"merchant_id": m, "date": d, "merchant_category": c, "history_days": 30,
                          "transaction_count": n, "hist_mean_count_28d": r} for m, d, c, n, r in rows])


def test_category_loss_compares_observed_with_summed_past_references():
    md = merchant_day([("A", "d", "Food", 5, 20.0), ("B", "d", "Food", 15, 20.0), ("C", "d", "Retail", 10, 10.0)])
    out = E.category_day_volume(md).set_index("merchant_category")
    assert out.loc["Food", "activity_loss"] == pytest.approx(0.5)
    assert out.loc["Retail", "activity_loss"] == pytest.approx(0.0)
    network = E.network_day_volume(md).iloc[0]
    assert network["activity_loss"] == pytest.approx((50 - 30) / 50)


def test_merchants_without_reference_are_left_out_of_both_sides():
    md = merchant_day([("A", "d", "Food", 10, 10.0), ("NEW", "d", "Food", 0, np.nan)])
    row = E.category_day_volume(md).iloc[0]
    assert row["merchants"] == 1 and row["transaction_count"] == 10 and row["activity_loss"] == 0


def test_zero_reference_gives_undefined_loss_not_zero():
    row = E.category_day_volume(merchant_day([("A", "d", "Food", 3, 0.0)])).iloc[0]
    assert pd.isna(row["activity_loss"])


# --- inputs ---------------------------------------------------------------------------

def test_missing_columns_raise_clear_errors():
    with pytest.raises(ValueError, match="transactions is missing"):
        E.merchant_channel_day(pd.DataFrame({"merchant_id": ["M1"]}))
    with pytest.raises(ValueError, match="merchant_day is missing"):
        E.category_day_volume(pd.DataFrame({"merchant_id": ["M1"]}))


def test_extra_input_columns_such_as_card_data_never_reach_the_evidence():
    tx = transactions(steady_channel(n_days=3)).assign(masked_pan="4000 12** **** 0001")
    md = merchant_day([("M1", "2026-09-01", "Food", 10, 10.0)]).assign(masked_pan="x", is_anomaly=1)
    ev = E.build_evidence(tx, md)
    for frame in [ev.merchant_channel_day, ev.channel_day, ev.category_day, ev.network_day, ev.merchant_context]:
        assert "masked_pan" not in frame.columns and "is_anomaly" not in frame.columns
