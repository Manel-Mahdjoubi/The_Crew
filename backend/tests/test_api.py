"""
Tests for the read-only API (backend/api).

    pytest backend/tests

They need only data/processed/. Numbers are checked against the processed
merchant-day files, so the API and the shared datasets can never disagree.
"""

import re
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.api.main import create_app  # noqa: E402
from backend.api.store import DataError, load_store  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
PAN_PATTERN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


@pytest.fixture(scope="module")
def merchant_day():
    dtypes = {"merchant_id": str, "date": str}
    return pd.concat([pd.read_csv(PROCESSED / "train_merchant_day.csv", dtype=dtypes),
                      pd.read_csv(PROCESSED / "test_merchant_day.csv", dtype=dtypes)], ignore_index=True)


def get(client, url, status=200):
    response = client.get(url)
    assert response.status_code == status, response.text
    return response.json()


# --- basic endpoints ----------------------------------------------------------

def test_health_reports_loaded_files(client):
    body = get(client, "/api/health")
    assert body["status"] == "ok"
    assert body["files"]["clean_train_transactions.csv"] == 24429
    assert body["files"]["clean_test_transactions.csv"] == 8732
    assert body["date_range"] == {"start_date": "2026-09-01", "end_date": "2026-11-13"}


def test_filter_options(client):
    body = get(client, "/api/filters")
    assert len(body["merchants"]) == 36
    assert len(body["categories"]) == 7
    assert "Unknown" in body["channels"] and len(body["channels"]) == 6
    assert body["statuses"] == ["Accepted", "Declined", "Cancelled", "Refunded"]
    assert body["periods"]["test"] == {"start_date": "2026-10-25", "end_date": "2026-11-13"}


def test_filter_options_list_every_public_holiday_in_the_date_range(client):
    """Holidays come from the forecast's cited calendar; expected values are computed from it, not typed in."""
    from backend.forecast.holidays import holiday_name
    body = get(client, "/api/filters")
    first, last = body["date_range"]["start_date"], body["date_range"]["end_date"]
    expected = [{"date": d.strftime("%Y-%m-%d"), "name": holiday_name(d)}
                for d in pd.date_range(first, last, freq="D") if holiday_name(d)]
    assert body["holidays"] == expected
    assert all(first <= h["date"] <= last and h["name"] for h in body["holidays"])


# --- numbers match the processed files ---------------------------------------------

def test_dashboard_totals_match_merchant_day_files(client, merchant_day):
    kpis = get(client, "/api/dashboard")["kpis"]
    assert kpis["transaction_count"] == merchant_day["transaction_count"].sum() == 24429 + 8732
    assert kpis["declined_count"] == merchant_day["declined_count"].sum()
    assert kpis["total_amount"] == pytest.approx(merchant_day["total_amount"].sum(), abs=0.05)
    assert kpis["accepted_amount"] == pytest.approx(merchant_day["accepted_amount"].sum(), abs=0.05)
    assert kpis["merchant_days"] == len(merchant_day)
    assert kpis["zero_activity_merchant_days"] == (merchant_day["has_activity"] == 0).sum() == 18


def test_daily_trend_matches_and_has_every_day(client, merchant_day):
    daily = pd.DataFrame(get(client, "/api/dashboard")["daily"]).set_index("date")
    expected = merchant_day.groupby("date")["transaction_count"].sum()
    assert list(daily.index) == list(expected.index)          # 74 days, none missing
    assert (daily["transaction_count"] == expected).all()


def test_merchant_daily_matches_file_including_zero_days(client, merchant_day):
    body = get(client, "/api/merchants/MER-7175?start_date=2026-10-20&end_date=2026-10-31")
    daily = pd.DataFrame(body["daily"]).set_index("date")
    expected = merchant_day[(merchant_day["merchant_id"] == "MER-7175")
                            & merchant_day["date"].between("2026-10-20", "2026-10-31")].set_index("date")
    assert list(daily.index) == list(expected.index)
    assert (daily["transaction_count"] == expected["transaction_count"]).all()
    pd.testing.assert_series_equal(daily["rejection_rate"], expected["rejection_rate"],
                                   check_names=False, atol=1e-4)
    zero = daily.loc["2026-10-25"]
    assert zero["transaction_count"] == 0
    assert zero["rejection_rate"] is None or pd.isna(zero["rejection_rate"])   # empty, never 0
    assert body["merchant"]["zero_activity_days"] == 5


def test_channel_breakdown_adds_up_and_channel_filter_agrees(client):
    body = get(client, "/api/dashboard")
    by_channel = {row["payment_channel"]: row["transaction_count"] for row in body["by_channel"]}
    assert sum(by_channel.values()) == body["kpis"]["transaction_count"]
    mobile = get(client, "/api/dashboard?channel=Mobile App")["kpis"]["transaction_count"]
    assert mobile == by_channel["Mobile App"]


def test_category_filter(client, merchant_day):
    body = get(client, "/api/dashboard?category=Food %26 Dining")
    food = merchant_day[merchant_day["merchant_category"] == "Food & Dining"]
    assert body["kpis"]["transaction_count"] == food["transaction_count"].sum()
    assert body["kpis"]["monitored_merchants"] == food["merchant_id"].nunique()


def test_previous_period_comparison(client):
    body = get(client, "/api/dashboard?start_date=2026-11-07&end_date=2026-11-13")
    assert body["previous_period"]["period"] == {"start_date": "2026-10-31", "end_date": "2026-11-06"}
    assert "change_pct" in body["previous_period"]["changes"]["transaction_count"]
    assert get(client, "/api/dashboard")["previous_period"] is None  # nothing before the first day


def test_new_merchant_starts_at_first_transaction(client):
    body = get(client, "/api/merchants/MER-6060")
    assert body["merchant"]["has_training_history"] == 0
    assert body["daily"][0]["date"] == "2026-11-03"
    assert len(body["daily"]) == 11


def test_merchant_list_sorting(client):
    items = get(client, "/api/merchants?sort_by=rejection_rate&order=desc")["items"]
    rates = [i["rejection_rate"] for i in items]
    assert rates == sorted(rates, reverse=True)
    assert len(items) == 36


def test_channel_filter_hides_all_channel_references(client):
    body = get(client, "/api/merchants/MER-1000?channel=Mobile App")
    assert all(day["hist_mean_count_28d"] is None for day in body["daily"])
    assert all(day["unique_cards"] is None for day in body["daily"])


def test_transactions_paging_and_filters(client):
    first = get(client, "/api/transactions?merchant_id=MER-1000&limit=10&order=asc")
    second = get(client, "/api/transactions?merchant_id=MER-1000&limit=10&offset=10&order=asc")
    assert first["total"] == second["total"] > 20
    assert len(first["items"]) == 10
    assert first["items"][-1]["transaction_date"] <= second["items"][0]["transaction_date"]
    declined = get(client, "/api/transactions?status=Declined&limit=1000")
    assert all(t["transaction_status"] == "Declined" for t in declined["items"])


def test_missing_amount_is_null(client):
    total = get(client, "/api/transactions?limit=1")["total"]
    missing = []
    for offset in range(0, total, 1000):
        items = get(client, f"/api/transactions?limit=1000&offset={offset}&order=asc")["items"]
        missing += [t for t in items if t["amount_is_missing"] == 1]
    assert len(missing) == 44 + 22
    assert all(t["amount"] is None for t in missing)


# --- errors -------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "/api/dashboard?category=Unknown category",
    "/api/dashboard?channel=Cash",
    "/api/dashboard?merchant_id=MER-0000",
    "/api/dashboard?start_date=2026-02-30",
    "/api/dashboard?start_date=2026-11-10&end_date=2026-11-01",
    "/api/transactions?limit=5000",
    "/api/transactions?status=Pending",
    "/api/merchants?sort_by=masked_pan",
])
def test_bad_filters_return_400(client, url):
    assert "detail" in get(client, url, status=400)


def test_unknown_merchant_returns_404(client):
    assert get(client, "/api/merchants/MER-0000", status=404)["detail"].startswith("unknown merchant_id")


# --- privacy and wording ---------------------------------------------------------

def test_no_card_data_labels_or_forbidden_wording_in_any_response(client):
    urls = ["/api/health", "/api/filters", "/api/dashboard", "/api/merchants",
            "/api/merchants/MER-3964", "/api/transactions?limit=1000", "/openapi.json"]
    for url in urls:
        text = client.get(url).text
        assert not PAN_PATTERN.search(text), url
        assert "masked_pan" not in text, url
        assert "fraud" not in text.lower(), url
        if url != "/openapi.json":
            assert "is_anomaly" not in text and "anomaly_type" not in text, url


def test_store_refuses_files_with_card_column(tmp_path):
    for name in ["clean_train_transactions.csv", "train_merchant_day.csv",
                 "clean_test_transactions.csv", "test_merchant_day.csv"]:
        frame = pd.read_csv(PROCESSED / name, nrows=5)
        if name == "clean_train_transactions.csv":
            frame["masked_pan"] = "x"
        frame.to_csv(tmp_path / name, index=False)
    with pytest.raises(DataError, match="forbidden"):
        load_store(tmp_path)


def test_store_reports_missing_files_clearly(tmp_path):
    with pytest.raises(DataError, match="not found"):
        load_store(tmp_path)
