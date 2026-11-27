"""
Tests for the activity forecast (extension E1).

    pytest backend/tests

They only read data/processed/ (and outputs/anomalies.csv if it exists).
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "forecast"))

import backtest as bt  # noqa: E402
import model as fm  # noqa: E402
from holidays import holiday_name, is_public_holiday  # noqa: E402


@pytest.fixture(scope="module")
def hist():
    return fm.load_history()


@pytest.fixture(scope="module")
def forecast(hist):
    model = fm.fit(hist)
    merchants, network = fm.predict(model, horizon=7)
    return model, merchants, network


def test_holiday_calendar():
    assert holiday_name("2026-11-01") == "Revolution Day"
    assert is_public_holiday("2027-07-05")
    assert not is_public_holiday("2026-11-02")


def test_forecast_covers_every_merchant_for_next_7_days(hist, forecast):
    _, merchants, network = forecast
    last = hist["date"].max()
    expected_dates = set(pd.date_range(last + pd.Timedelta(days=1), periods=7))
    assert set(merchants["date"]) == expected_dates
    assert set(network["date"]) == expected_dates
    assert merchants.groupby("date")["merchant_id"].nunique().eq(hist["merchant_id"].nunique()).all()
    assert not merchants.duplicated(["merchant_id", "date"]).any()


def test_intervals_are_ordered_and_non_negative(forecast):
    _, merchants, network = forecast
    for frame in (merchants, network):
        assert (frame["lower_95"] >= 0).all()
        assert (frame["lower_95"] <= frame["lower_80"]).all()
        assert (frame["lower_80"] <= frame["forecast_count"]).all()
        assert (frame["forecast_count"] <= frame["upper_80"]).all()
        assert (frame["upper_80"] <= frame["upper_95"]).all()


def test_network_is_sum_of_merchants(forecast):
    _, merchants, network = forecast
    total = merchants.groupby("date")["forecast_count"].sum()
    assert np.allclose(network.set_index("date")["forecast_count"], total)


def test_no_future_leakage(hist):
    """Changing every day after the origin must not change the forecast."""
    origin = pd.Timestamp("2026-10-20")
    past = hist[hist["date"] <= origin]
    altered = hist.copy()
    altered.loc[altered["date"] > origin, "count"] *= 10
    a, _ = fm.predict(fm.fit(past), 7)
    b, _ = fm.predict(fm.fit(altered[altered["date"] <= origin]), 7)
    pd.testing.assert_series_equal(a["forecast_count"], b["forecast_count"])


def test_anomalous_days_do_not_drag_the_level_down(hist):
    """MER-3964 was interrupted 18-23 Oct (0 transactions): its level must stay near normal."""
    history = hist[hist["date"] <= "2026-10-24"]
    with_exclusion = fm.fit(history).merchants.loc["MER-3964", "level"]
    without = fm.fit(history, exclude_unusual=False).merchants.loc["MER-3964", "level"]
    normal_mean = history[(history["merchant_id"] == "MER-3964") & (history["label"] == 0)]["count"].mean()
    assert without < with_exclusion
    assert abs(with_exclusion - normal_mean) / normal_mean < 0.10


def test_unlabelled_interruptions_are_excluded(hist):
    """Zero-activity days in the test period are caught without labels or detector.
    Holidays are not in this list: they are modelled by the holiday factor instead."""
    excluded = fm.fit(hist).excluded
    zero_days = hist[(hist["count"] == 0) & hist["label"].isna() & ~hist["is_holiday"]]
    assert len(zero_days) == 10
    keys = set(zip(excluded["merchant_id"], excluded["date"]))
    assert all((m, d) in keys for m, d in zip(zero_days["merchant_id"], zero_days["date"]))


def test_holiday_lowers_the_forecast(hist):
    model = fm.fit(hist)
    assert model.holiday_days_seen == 1 and model.holiday_factor < 0.8
    # Forecast across a holiday: put the origin on 31 Oct with 1 Nov in the history of a later fit.
    later = fm.fit(hist[hist["date"] <= "2026-11-13"])
    later.origin = pd.Timestamp("2027-10-31")  # 1 Nov 2027 is the next Revolution Day
    merchants, _ = fm.predict(later, horizon=2)
    day = merchants.groupby("date")["forecast_count"].sum()
    assert day[pd.Timestamp("2027-11-01")] < 0.8 * day[pd.Timestamp("2027-11-02")]


def test_new_merchant_has_wider_relative_interval(forecast):
    _, merchants, _ = forecast
    width = (merchants["upper_80"] - merchants["lower_80"]) / merchants["forecast_count"]
    new = merchants["history_days"] < fm.LOW_HISTORY_DAYS
    assert new.any()
    assert width[new].mean() > width[~new].mean()


def test_backtest_beats_baselines_on_a_short_window(hist):
    origins = bt.origins_for(hist)[::8]
    metrics, _ = bt.evaluate(bt.run(hist, origins), bt.scoring_flags(hist))
    view = metrics[(metrics["subset"] == "normal") & (metrics["horizon"] == "all")].set_index("method")["wape"]
    assert view["gamma_poisson_all"] < view["weekday_mean_4"] < view["seasonal_naive"]


def test_outputs_contain_no_card_data_or_forbidden_wording():
    outputs = fm.OUTPUTS
    files = [outputs / name for name in ["forecasts.csv", "forecast_network.csv", "forecast_backtest.csv"]]
    if not all(f.exists() for f in files):
        pytest.skip("run backend/forecast/forecast.py first")
    for f in files:
        text = f.read_text(encoding="utf-8").lower()
        assert "masked_pan" not in text
        assert "fraud" not in text


def test_detector_output_is_used_when_present(tmp_path):
    """Days flagged by the detector in outputs/anomalies.csv are kept out of 'normal'."""
    flagged = pd.DataFrame({"merchant_id": ["MER-1000"], "date": ["2026-11-10"], "is_anomaly": [1]})
    path = tmp_path / "anomalies.csv"
    flagged.to_csv(path, index=False)
    history = fm.load_history(anomalies_path=path)
    excluded = fm.fit(history).excluded
    row = excluded[(excluded["merchant_id"] == "MER-1000") & (excluded["date"] == "2026-11-10")]
    assert list(row["reason"]) == ["anomaly"]
