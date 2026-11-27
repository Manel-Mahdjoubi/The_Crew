"""
Tests for the anomaly endpoints (backend/api/routes/anomalies.py).

    pytest backend/tests/test_api_anomalies.py

Expected numbers are computed from outputs/anomalies.csv itself, so the
tests follow the model when it is retrained instead of hard-coding results.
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
from backend.api.outputs.anomalies import COLUMNS, load_anomalies  # noqa: E402
from backend.api.store import DataError  # noqa: E402

OUTPUTS = ROOT / "outputs"
PROCESSED = ROOT / "data" / "processed"
PAN_PATTERN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")
KEYS = ["merchant_id", "date"]

pytestmark = pytest.mark.skipif(not (OUTPUTS / "anomalies.csv").exists(),
                                reason="outputs/anomalies.csv not generated yet")


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


@pytest.fixture(scope="module")
def model():
    return pd.read_csv(OUTPUTS / "anomalies.csv", dtype={"merchant_id": str, "date": str})


def get(client, url, status=200):
    response = client.get(url)
    assert response.status_code == status, response.text
    return response.json()


def get_all(client, url):
    """Every page of a list endpoint."""
    items, offset = [], 0
    while True:
        body = get(client, f"{url}{'&' if '?' in url else '?'}limit=1000&offset={offset}")
        items += body["items"]
        offset += 1000
        if offset >= body["total"]:
            return items, body["total"]


def app_with_outputs(folder):
    """A fresh app reading model outputs from `folder` (the processed data stays the real one)."""
    app = create_app()
    app.state.outputs_dir = Path(folder)
    return TestClient(app)


# --- listing --------------------------------------------------------------------

def test_default_lists_flagged_test_period_predictions(client, model):
    body = get(client, "/api/anomalies")
    expected = model[(model["split"] == "test") & (model["is_anomaly"] == 1)]
    assert body["total"] == len(expected)
    assert {i["split"] for i in body["items"]} == {"test"}
    assert {i["is_anomaly"] for i in body["items"]} == {1}
    assert "not the training labels" in body["note"]


def test_items_have_exactly_the_contract_fields_plus_category(client):
    item = get(client, "/api/anomalies")["items"][0]
    assert set(item) == set(COLUMNS) | {"merchant_category"}


def test_split_and_is_anomaly_can_be_widened(client, model):
    assert get(client, "/api/anomalies?split=all&is_anomaly=all&limit=1")["total"] == len(model)
    assert get(client, "/api/anomalies?split=train")["total"] == \
        ((model["split"] == "train") & (model["is_anomaly"] == 1)).sum()
    assert get(client, "/api/anomalies?split=all")["total"] == (model["is_anomaly"] == 1).sum()
    assert get(client, "/api/anomalies?is_anomaly=0&limit=1")["total"] == \
        ((model["split"] == "test") & (model["is_anomaly"] == 0)).sum()


def test_values_match_the_model_file_exactly(client, model):
    items, _ = get_all(client, "/api/anomalies?split=all&is_anomaly=all")
    api = pd.DataFrame(items).set_index(KEYS).sort_index()
    expected = model.set_index(KEYS).sort_index()
    assert list(api.index) == list(expected.index)
    for column in ["split", "is_anomaly", "criticality", "anomaly_type"]:
        assert (api[column] == expected[column]).all(), column
    assert (api["anomaly_score"] - expected["anomaly_score"]).abs().max() < 1e-9
    pd.testing.assert_series_equal(api["signal"].fillna(""), expected["signal"].fillna(""), check_names=False)


def test_unflagged_rows_have_null_evidence(client):
    item = get(client, "/api/anomalies?is_anomaly=0&limit=1")["items"][0]
    assert item["signal"] is None and item["explanation"] is None and item["indicator"] is None


# --- filters ------------------------------------------------------------------

def test_filter_by_merchant_and_dates(client, model):
    flagged = model[(model["split"] == "test") & (model["is_anomaly"] == 1)]
    merchant = flagged["merchant_id"].value_counts().index[0]
    body = get(client, f"/api/anomalies?merchant_id={merchant}")
    assert body["total"] == (flagged["merchant_id"] == merchant).sum()
    assert {i["merchant_id"] for i in body["items"]} == {merchant}

    start, end = sorted(flagged["date"].unique())[2], sorted(flagged["date"].unique())[-3]
    body = get(client, f"/api/anomalies?start_date={start}&end_date={end}")
    assert body["total"] == flagged["date"].between(start, end).sum()
    assert all(start <= i["date"] <= end for i in body["items"])


def test_filter_by_signal_type_criticality_and_score(client, model):
    flagged = model[model["is_anomaly"] == 1]
    for signal in sorted(flagged["signal"].dropna().unique()):
        body = get(client, f"/api/anomalies?split=all&signal={signal}")
        assert body["total"] == (flagged["signal"] == signal).sum()
        assert {i["signal"] for i in body["items"]} == {signal}
    for kind in sorted(flagged["anomaly_type"].unique()):
        assert get(client, f"/api/anomalies?split=all&anomaly_type={kind}")["total"] == \
            (flagged["anomaly_type"] == kind).sum()
    assert get(client, "/api/anomalies?split=all&criticality=critical")["total"] == \
        (flagged["criticality"] == "critical").sum()
    body = get(client, "/api/anomalies?split=all&min_score=99")
    assert body["total"] == (flagged["anomaly_score"] >= 99).sum()
    assert all(i["anomaly_score"] >= 99 for i in body["items"])


def test_filter_by_category(client, model):
    category = get(client, "/api/anomalies")["items"][0]["merchant_category"]
    items, total = get_all(client, f"/api/anomalies?split=all&is_anomaly=all&category={category.replace('&', '%26')}")
    assert {i["merchant_category"] for i in items} == {category}
    calendar = pd.read_csv(PROCESSED / "test_merchant_day.csv", usecols=["merchant_id", "merchant_category"])
    in_category = set(calendar.loc[calendar["merchant_category"] == category, "merchant_id"])
    assert total == model["merchant_id"].isin(in_category).sum()


# --- sorting and paging ------------------------------------------------------------

def test_sorted_by_score_descending_by_default(client):
    scores = [i["anomaly_score"] for i in get(client, "/api/anomalies?split=all")["items"]]
    assert scores == sorted(scores, reverse=True)
    dates = [i["date"] for i in get(client, "/api/anomalies?sort_by=date&order=asc")["items"]]
    assert dates == sorted(dates)


def test_pagination_has_no_overlap_and_covers_everything(client):
    total = get(client, "/api/anomalies?split=all")["total"]
    first = get(client, "/api/anomalies?split=all&limit=10")
    second = get(client, "/api/anomalies?split=all&limit=10&offset=10")
    assert first["total"] == second["total"] == total
    assert (first["limit"], first["offset"], second["offset"]) == (10, 0, 10)
    keys = lambda body: {(i["merchant_id"], i["date"]) for i in body["items"]}  # noqa: E731
    assert len(keys(first)) == len(keys(second)) == 10 and not keys(first) & keys(second)
    every, _ = get_all(client, "/api/anomalies?split=all")
    assert len({(i["merchant_id"], i["date"]) for i in every}) == total


# --- detail ---------------------------------------------------------------------

def test_detail_returns_a_flagged_day_with_its_evidence(client, model):
    row = model[(model["split"] == "test") & (model["is_anomaly"] == 1)].iloc[0]
    body = get(client, f"/api/anomalies/{row['merchant_id']}/{row['date']}")
    assert (body["merchant_id"], body["date"], body["is_anomaly"]) == (row["merchant_id"], row["date"], 1)
    assert body["signal"] == row["signal"] and body["anomaly_type"] == row["anomaly_type"]
    assert body["explanation"] == row["explanation"]
    assert body["anomaly_score"] == pytest.approx(row["anomaly_score"])


def test_detail_returns_an_unflagged_day_too(client, model):
    row = model[model["is_anomaly"] == 0].iloc[0]
    body = get(client, f"/api/anomalies/{row['merchant_id']}/{row['date']}")
    assert body["is_anomaly"] == 0 and body["explanation"] is None


def test_detail_unknown_merchant_or_day_returns_404(client, model):
    assert "unknown merchant_id" in get(client, "/api/anomalies/MER-0000/2026-11-05", status=404)["detail"]
    merchant = model["merchant_id"].iloc[0]
    assert "no scored day" in get(client, f"/api/anomalies/{merchant}/2030-01-01", status=404)["detail"]


# --- errors ---------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "/api/anomalies?start_date=2026-02-30",
    "/api/anomalies?start_date=2026-11-10&end_date=2026-11-01",
    "/api/anomalies?merchant_id=MER-0000",
    "/api/anomalies?category=Unknown category",
    "/api/anomalies?channel=Mobile App",
    "/api/anomalies?split=validation",
    "/api/anomalies?is_anomaly=yes",
    "/api/anomalies?signal=S9",
    "/api/anomalies?anomaly_type=NOT_A_TYPE",
    "/api/anomalies?criticality=extreme",
    "/api/anomalies?min_score=101",
    "/api/anomalies?min_score=-1",
    "/api/anomalies?limit=5000",
    "/api/anomalies?sort_by=masked_pan",
    "/api/anomalies/MER-1000/2026-13-01",
])
def test_bad_parameters_return_400(client, url):
    assert "detail" in get(client, url, status=400)


def test_s5_filters_return_an_empty_page_when_the_file_has_no_s5_rows(tmp_path, model):
    """
    Regression: the Anomalies page offers "Atypical pattern" (ATYPICAL_PATTERN, the S5 type).
    A detector that raised no S5 alert used to make that filter an HTTP 400, because only
    values present in the file were accepted. A known taxonomy type must give 200 + empty.
    The file is the real output with any S5 row removed, so this holds whatever the detector.
    """
    no_s5 = model[(model["signal"].fillna("") != "S5") & (model["anomaly_type"] != "ATYPICAL_PATTERN")]
    no_s5.to_csv(tmp_path / "anomalies.csv", index=False)
    local = app_with_outputs(tmp_path)
    reference = get(local, "/api/anomalies?split=all&is_anomaly=all")
    for url in ["/api/anomalies?anomaly_type=ATYPICAL_PATTERN",
                "/api/anomalies?anomaly_type=ATYPICAL_PATTERN&split=all&is_anomaly=all",
                "/api/anomalies?signal=S5&split=all",
                "/api/anomalies?signal=S5&anomaly_type=ATYPICAL_PATTERN&split=all&is_anomaly=all"]:
        body = get(local, url)
        assert body["items"] == [] and body["total"] == 0, url
        assert set(body) == set(reference), "the response structure must not change"
    # every other filter keeps its behaviour: a truly unknown type is still refused ...
    assert "unknown anomaly_type" in get(local, "/api/anomalies?anomaly_type=NOT_A_TYPE", status=400)["detail"]
    # ... and a type present in the file still filters exactly as before
    present = no_s5.loc[no_s5["is_anomaly"] == 1, "anomaly_type"].iloc[0]
    _, total = get_all(local, f"/api/anomalies?anomaly_type={present}&split=all")
    assert total == int(((no_s5["anomaly_type"] == present) & (no_s5["is_anomaly"] == 1)).sum())


def test_s5_filter_still_returns_s5_rows_when_they_exist(v1_baseline_outputs):
    """With a genuine detector output that has S5 rows (the V1 baseline), the filter returns them."""
    baseline = pd.read_csv(v1_baseline_outputs / "anomalies.csv", dtype={"merchant_id": str, "date": str})
    expected = int(((baseline["anomaly_type"] == "ATYPICAL_PATTERN") & (baseline["is_anomaly"] == 1)).sum())
    assert expected > 0
    items, total = get_all(app_with_outputs(v1_baseline_outputs),
                           "/api/anomalies?anomaly_type=ATYPICAL_PATTERN&split=all")
    assert total == expected and {i["signal"] for i in items} == {"S5"}


# --- missing vs invalid file ------------------------------------------------------

def test_missing_file_gives_empty_list_and_404(tmp_path):
    assert load_anomalies(tmp_path) is None
    client = app_with_outputs(tmp_path)
    body = get(client, "/api/anomalies")
    assert body["items"] == [] and body["total"] == 0
    assert "does not exist yet" in get(client, "/api/anomalies/MER-1000/2026-11-05", status=404)["detail"]


@pytest.mark.parametrize("breakage", ["missing_column", "bad_score", "duplicate_key", "bad_split",
                                      "score_out_of_range", "unknown_merchant", "not_csv",
                                      "unpadded_date", "impossible_date"])
def test_invalid_file_is_a_server_error_never_an_empty_result(tmp_path, model, breakage):
    broken = model.head(50).copy()
    if breakage == "missing_column":
        broken = broken.drop(columns="anomaly_score")
    elif breakage == "bad_score":
        broken["anomaly_score"] = broken["anomaly_score"].astype(object)
        broken.loc[broken.index[0], "anomaly_score"] = "abc"
    elif breakage == "duplicate_key":
        broken = pd.concat([broken, broken.head(1)])
    elif breakage == "bad_split":
        broken.loc[broken.index[0], "split"] = "validation"
    elif breakage == "score_out_of_range":
        broken.loc[broken.index[0], "anomaly_score"] = 150
    elif breakage == "unknown_merchant":
        broken.loc[broken.index[0], "merchant_id"] = "MER-0000"
    elif breakage == "unpadded_date":
        broken.loc[broken.index[0], "date"] = "2026-9-1"
    elif breakage == "impossible_date":
        broken.loc[broken.index[0], "date"] = "2026-02-30"
    if breakage == "not_csv":
        (tmp_path / "anomalies.csv").write_bytes(b"\x00\xff\xfe binary \x00")
    else:
        broken.to_csv(tmp_path / "anomalies.csv", index=False)

    client = app_with_outputs(tmp_path)
    for url in ["/api/anomalies", "/api/anomalies/MER-1000/2026-11-05"]:
        detail = get(client, url, status=500)["detail"]
        assert "anomalies.csv" in detail, detail


@pytest.mark.parametrize("bad_date", ["2026-9-1", "2026-09-1", "20260901", "2026-02-30", "2026/09/01"])
def test_loader_rejects_dates_not_written_yyyy_mm_dd(tmp_path, model, bad_date):
    broken = model.head(5).copy()
    broken.loc[broken.index[0], "date"] = bad_date
    broken.to_csv(tmp_path / "anomalies.csv", index=False)
    with pytest.raises(DataError, match="YYYY-MM-DD"):
        load_anomalies(tmp_path)


def test_fixed_file_is_picked_up_without_restart(tmp_path, model):
    client = app_with_outputs(tmp_path)
    model.head(5).drop(columns="split").to_csv(tmp_path / "anomalies.csv", index=False)
    get(client, "/api/anomalies", status=500)
    model.to_csv(tmp_path / "anomalies.csv", index=False)
    assert get(client, "/api/anomalies?split=all&is_anomaly=all&limit=1")["total"] == len(model)


# --- privacy and separation from the training labels ---------------------------------

def test_api_returns_model_predictions_not_training_labels(client, model):
    labels = pd.read_csv(PROCESSED / "clean_train_labels.csv", dtype={"merchant_id": str, "date": str})
    joined = model[model["split"] == "train"].merge(labels, on=KEYS, suffixes=("_model", "_label"))
    disagree = joined[(joined["is_anomaly_model"] != joined["is_anomaly_label"])
                      | (joined["anomaly_type_model"] != joined["anomaly_type_label"])]
    assert len(disagree) > 0, "test needs days where the model and the labels differ"

    items, _ = get_all(client, "/api/anomalies?split=train&is_anomaly=all")
    api = pd.DataFrame(items).set_index(KEYS)
    for _, row in disagree.iterrows():
        served = api.loc[(row["merchant_id"], row["date"])]
        assert served["is_anomaly"] == row["is_anomaly_model"] != row["is_anomaly_label"] \
            or served["anomaly_type"] == row["anomaly_type_model"] != row["anomaly_type_label"]
    detail = get(client, f"/api/anomalies/{disagree.iloc[0]['merchant_id']}/{disagree.iloc[0]['date']}")
    assert detail["is_anomaly"] == disagree.iloc[0]["is_anomaly_model"]


def test_anomaly_module_never_references_label_files():
    for path in [ROOT / "backend/api/outputs/anomalies.py", ROOT / "backend/api/routes/anomalies.py"]:
        code = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                         if not line.lstrip().startswith("#"))
        code = re.sub(r'"""[\s\S]*?"""', "", code)  # docstrings explain the rule; check only code
        for forbidden in ["clean_train_labels", "merchant_day", "PROCESSED_DIR", "y_train_labels"]:
            assert forbidden not in code, f"{path.name} references {forbidden}"


def test_a_labels_file_placed_as_anomalies_csv_is_refused(tmp_path):
    labels = pd.read_csv(PROCESSED / "clean_train_labels.csv")
    labels.to_csv(tmp_path / "anomalies.csv", index=False)
    with pytest.raises(DataError, match="missing column"):
        load_anomalies(tmp_path)


def test_file_with_card_column_is_refused(tmp_path, model):
    model.head(5).assign(masked_pan="4000 12** **** 0001").to_csv(tmp_path / "anomalies.csv", index=False)
    with pytest.raises(DataError, match="forbidden"):
        load_anomalies(tmp_path)
    detail = get(app_with_outputs(tmp_path), "/api/anomalies", status=500)["detail"]
    assert "forbidden" in detail and "4000" not in detail


def test_no_card_data_or_forbidden_wording_in_anomaly_responses(client, model):
    row = model[model["is_anomaly"] == 1].iloc[0]
    for url in ["/api/anomalies?split=all&is_anomaly=all&limit=1000",
                f"/api/anomalies/{row['merchant_id']}/{row['date']}", "/openapi.json"]:
        text = client.get(url).text
        assert not PAN_PATTERN.search(text), url
        assert "masked_pan" not in text, url
        assert "fraud" not in text.lower(), url


def test_test_period_predictions_match_the_submission_file(client):
    items, total = get_all(client, "/api/anomalies?split=test&is_anomaly=all")
    submission = pd.read_csv(OUTPUTS / "y_pred_anomalies.csv", dtype={"merchant_id": str, "date": str})
    assert total == len(submission)
    api = pd.DataFrame(items).set_index(KEYS).loc[list(zip(submission["merchant_id"], submission["date"]))]
    assert (api["is_anomaly"].values == submission["is_anomaly"].values).all()
    assert abs(api["anomaly_score"].values - submission["anomaly_score"].values).max() < 1e-9


def test_existing_endpoints_still_carry_no_prediction_or_label_fields(client):
    for url in ["/api/dashboard", "/api/merchants", "/api/merchants/MER-1000"]:
        text = client.get(url).text
        assert "is_anomaly" not in text and "anomaly_type" not in text, url
