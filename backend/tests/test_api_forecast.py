"""
Tests for the forecast endpoints (backend/api/routes/forecast.py, extension E1).

    pytest backend/tests/test_api_forecast.py

Expected numbers are read from the forecast output files themselves, so the
tests follow the forecast when it is rerun instead of hard-coding results.
"""

import json
import re
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.api.main import create_app  # noqa: E402
from backend.api.outputs.forecast import FILES, load_forecast  # noqa: E402
from backend.api.store import DataError  # noqa: E402

OUTPUTS = ROOT / "outputs"
PAN_PATTERN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")

pytestmark = pytest.mark.skipif(not all((OUTPUTS / f).exists() for f in FILES),
                                reason="forecast outputs not generated yet (python backend/forecast/forecast.py)")


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


@pytest.fixture(scope="module")
def files():
    dtypes = {"merchant_id": str, "date": str}
    return {
        "merchants": pd.read_csv(OUTPUTS / "forecasts.csv", dtype=dtypes),
        "network": pd.read_csv(OUTPUTS / "forecast_network.csv", dtype=dtypes),
        "backtest": pd.read_csv(OUTPUTS / "forecast_backtest.csv", dtype={"horizon": str}),
        "summary": json.loads((OUTPUTS / "forecast_summary.json").read_text(encoding="utf-8")),
    }


def get(client, url, status=200):
    response = client.get(url)
    assert response.status_code == status, response.text
    return response.json()


def app_with_outputs(folder):
    """A fresh app reading model outputs from `folder` (the processed data stays the real one)."""
    app = create_app()
    app.state.outputs_dir = Path(folder)
    return TestClient(app)


def copy_forecast(tmp_path, skip=()):
    for name in FILES:
        if name not in skip:
            shutil.copy(OUTPUTS / name, tmp_path / name)
    return tmp_path


# --- GET /api/forecast ------------------------------------------------------------

def test_overview_equals_the_files(client, files):
    body = get(client, "/api/forecast")
    summary, network = files["summary"], files["network"]
    assert body["available"] is True
    assert body["origin"] == summary["origin"]
    assert body["method"] == summary["chosen_method"]
    assert [d["date"] for d in body["network"]] == list(network["date"])
    assert [d["forecast_count"] for d in body["network"]] == pytest.approx(list(network["forecast_count"]))
    assert body["model"]["detector_flags_used"] == summary["detector_flags_used"]
    assert body["expected_transactions_total"] == pytest.approx(network["forecast_count"].sum(), abs=0.01)
    assert body["model"]["candidate_wape_normal_days"] == summary["candidate_wape_normal_days"]
    assert "not a guarantee" in body["note"]


def test_network_is_the_sum_of_merchants(client):
    network = {d["date"]: d["forecast_count"] for d in get(client, "/api/forecast")["network"]}
    totals = {}
    for m in get(client, "/api/forecast/merchants")["items"]:
        for d in m["days"]:
            totals[d["date"]] = totals.get(d["date"], 0) + d["forecast_count"]
    assert network.keys() == totals.keys()
    for day, value in network.items():
        assert value == pytest.approx(totals[day], abs=0.05)


def test_intervals_are_ordered(client):
    days = get(client, "/api/forecast")["network"]
    days += [d for m in get(client, "/api/forecast/merchants")["items"] for d in m["days"]]
    for d in days:
        assert 0 <= d["lower_95"] <= d["lower_80"] <= d["upper_80"] <= d["upper_95"]
        assert d["lower_80"] - 0.5 <= d["forecast_count"] <= d["upper_80"] + 0.5


def test_alert_counts_match_the_merchant_list(client, files):
    body = get(client, "/api/forecast")
    with_alerts = files["merchants"].dropna(subset=["alerts"])["merchant_id"].nunique()
    assert body["merchants_with_alerts"] == with_alerts
    for code, n in body["alert_counts"].items():
        assert get(client, f"/api/forecast/merchants?alert={code}")["total"] == n


# --- GET /api/forecast/merchants -------------------------------------------------------

def test_every_merchant_has_seven_days(client, files):
    body = get(client, "/api/forecast/merchants")
    assert body["total"] == files["merchants"]["merchant_id"].nunique()
    for m in body["items"]:
        assert len(m["days"]) == files["summary"]["horizon_days"]
        assert m["expected_transactions_7d"] == pytest.approx(sum(d["forecast_count"] for d in m["days"]), abs=1e-3)


def test_merchant_endpoint_equals_the_file(client, files):
    rows = files["merchants"][files["merchants"]["merchant_id"] == "MER-6060"]
    body = get(client, "/api/forecast/merchants/MER-6060")
    assert [d["date"] for d in body["days"]] == list(rows["date"])
    assert [d["forecast_count"] for d in body["days"]] == pytest.approx(list(rows["forecast_count"]))
    assert body["merchant_category"] == rows["merchant_category"].iloc[0]


def test_filters_and_sorting(client, files):
    category = files["merchants"]["merchant_category"].iloc[0]
    items = get(client, f"/api/forecast/merchants?category={category.replace('&', '%26')}")["items"]
    assert items and {i["merchant_category"] for i in items} == {category}
    ranked = get(client, "/api/forecast/merchants?sort_by=expected_transactions_7d&order=desc")["items"]
    values = [i["expected_transactions_7d"] for i in ranked]
    assert values == sorted(values, reverse=True)


@pytest.mark.parametrize("url", [
    "/api/forecast/merchants?alert=not_an_alert",
    "/api/forecast/merchants?category=Nope",
    "/api/forecast/merchants?merchant_id=MER-0000",
    "/api/forecast/merchants?sort_by=masked_pan",
    "/api/forecast/backtest?scope=planet",
    "/api/forecast/backtest?method=not_a_method",
])
def test_bad_parameters_return_400(client, url):
    assert "detail" in get(client, url, status=400)


def test_unknown_merchant_returns_404(client):
    assert get(client, "/api/forecast/merchants/MER-0000", status=404)["detail"].startswith("unknown merchant_id")


# --- GET /api/forecast/backtest ----------------------------------------------------------

def test_backtest_equals_the_file(client, files):
    body = get(client, "/api/forecast/backtest?scope=merchant&subset=normal")
    expected = files["backtest"][(files["backtest"]["scope"] == "merchant") & (files["backtest"]["subset"] == "normal")
                                 & (files["backtest"]["horizon"] == "all")]
    assert body["total"] == len(expected)
    wape = {i["method"]: i["wape"] for i in body["items"]}
    assert wape == pytest.approx(dict(zip(expected["method"], expected["wape"])))
    assert body["chosen_method"] == files["summary"]["chosen_method"]
    assert wape[body["chosen_method"]] == min(w for m, w in wape.items() if m in files["summary"]["candidate_wape_normal_days"])


# --- missing, incomplete and invalid files -------------------------------------------------

def test_missing_files_give_empty_results(tmp_path):
    empty = app_with_outputs(tmp_path)
    assert get(empty, "/api/forecast")["available"] is False
    assert get(empty, "/api/forecast")["network"] == []
    assert get(empty, "/api/forecast")["expected_transactions_total"] is None
    assert get(empty, "/api/forecast/merchants")["items"] == []
    assert get(empty, "/api/forecast/backtest")["items"] == []
    assert "does not exist yet" in get(empty, "/api/forecast/merchants/MER-1000", status=404)["detail"]


def test_incomplete_set_is_a_server_error(tmp_path):
    partial = app_with_outputs(copy_forecast(tmp_path, skip={"forecast_summary.json"}))
    assert "incomplete" in get(partial, "/api/forecast", status=500)["detail"]


def test_invalid_file_is_refused(tmp_path):
    folder = copy_forecast(tmp_path)
    rows = pd.read_csv(folder / "forecasts.csv")
    rows.loc[0, "lower_80"] = rows.loc[0, "upper_95"] + 5   # break the interval order
    rows.to_csv(folder / "forecasts.csv", index=False)
    with pytest.raises(DataError, match="intervals"):
        load_forecast(folder)
    assert get(app_with_outputs(folder), "/api/forecast", status=500)["detail"]


def test_card_column_is_refused(tmp_path):
    folder = copy_forecast(tmp_path)
    rows = pd.read_csv(folder / "forecast_network.csv").assign(masked_pan="x")
    rows.to_csv(folder / "forecast_network.csv", index=False)
    with pytest.raises(DataError, match="forbidden"):
        load_forecast(folder)


# --- privacy and wording ---------------------------------------------------------------------

def test_no_card_data_or_forbidden_wording(client):
    for url in ["/api/forecast", "/api/forecast/merchants", "/api/forecast/merchants/MER-6434",
                "/api/forecast/backtest"]:
        text = client.get(url).text
        assert not PAN_PATTERN.search(text), url
        assert "masked_pan" not in text and "fraud" not in text.lower(), url
