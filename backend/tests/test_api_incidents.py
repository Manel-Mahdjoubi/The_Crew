"""
Tests for the incident endpoints (backend/api/routes/incidents.py).

    pytest backend/tests/test_api_incidents.py

Expected values are computed from the output files themselves, so the tests
follow the pipeline when it is rerun. Broken-file tests use copies in pytest's
temporary folders; the real outputs/ files are never modified.
"""

import hashlib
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
from backend.api.outputs.incidents import FILES, load_incidents  # noqa: E402
from backend.api.schemas_incidents import Incident, IncidentMember  # noqa: E402
from backend.api.store import DataError  # noqa: E402

OUTPUTS = ROOT / "outputs"
PAN_PATTERN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")
D = {"merchant_id": str, "date": str}

pytestmark = pytest.mark.skipif(not all((OUTPUTS / f).exists() for f in FILES + ("anomalies.csv",)),
                                reason="incident outputs not generated yet")


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


@pytest.fixture(scope="module")
def files():
    incidents = pd.read_csv(OUTPUTS / "incidents.csv")
    priority = pd.read_csv(OUTPUTS / "incident_priority.csv")
    members = pd.read_csv(OUTPUTS / "incident_members.csv", dtype=D)
    anomalies = pd.read_csv(OUTPUTS / "anomalies.csv", dtype=D)
    return incidents, priority, members, anomalies


def get(client, url, status=200):
    response = client.get(url)
    assert response.status_code == status, response.text
    return response.json()


def get_all(client, url):
    body = get(client, f"{url}{'&' if '?' in url else '?'}limit=1000")
    assert len(body["items"]) == body["total"]
    return body["items"]


def app_with_outputs(folder):
    app = create_app()
    app.state.outputs_dir = Path(folder)
    return TestClient(app)


def source_client_and_files(source, client, files, request):
    """
    The API over one of two genuine detector outputs: "current" (outputs/) or
    "v1_baseline" (the V1 baseline detector through the unchanged E4 and E3, built
    in a temporary folder by conftest.py), in which S5 supporting members and
    low-history incidents without estimates occur.
    """
    if source == "current":
        return client, files
    folder = request.getfixturevalue("v1_baseline_outputs")
    baseline_files = (pd.read_csv(folder / "incidents.csv"), pd.read_csv(folder / "incident_priority.csv"),
                      pd.read_csv(folder / "incident_members.csv", dtype=D),
                      pd.read_csv(folder / "anomalies.csv", dtype=D))
    return app_with_outputs(folder), baseline_files


def copy_outputs(tmp_path, names=FILES + ("anomalies.csv",)):
    folder = tmp_path / "outputs"
    folder.mkdir()
    for name in names:
        shutil.copy(OUTPUTS / name, folder / name)
    return folder


# --- list -----------------------------------------------------------------------------

def test_default_list_is_the_test_queue_in_rank_order(client):
    body = get(client, "/api/incidents")
    priority = pd.read_csv(OUTPUTS / "incident_priority.csv")
    assert body["total"] == (priority["split"] == "test").sum()
    assert {i["split"] for i in body["items"]} == {"test"}
    assert [i["priority_rank"] for i in body["items"]] == list(range(1, body["total"] + 1))
    assert (body["limit"], body["offset"]) == (100, 0)


def test_items_have_exactly_the_documented_fields(client):
    item = get(client, "/api/incidents")["items"][0]
    assert list(item) == list(Incident.model_fields)


def test_list_is_the_exact_join_of_e4_and_e3(client, files):
    incidents, priority, _, _ = files
    items = pd.DataFrame(get_all(client, "/api/incidents?split=all")).set_index("incident_id").sort_index()
    joined = incidents.merge(priority.drop(columns="split"), on="incident_id").set_index("incident_id").sort_index()
    assert list(items.index) == list(joined.index)
    for column in items.columns:
        api, expected = items[column], joined[column]
        if pd.api.types.is_numeric_dtype(expected):
            pd.testing.assert_series_equal(api.astype(float), expected.astype(float), check_names=False)
        else:
            assert (api.fillna("") == expected.fillna("")).all(), column


@pytest.mark.parametrize("source", ["current", "v1_baseline"])
def test_nulls_are_null_not_zero_or_empty_strings(client, files, source, request):
    client, files = source_client_and_files(source, client, files, request)
    incidents, priority, _, _ = files
    items = {i["incident_id"]: i for i in get_all(client, "/api/incidents?split=all")}
    no_estimate = priority.loc[priority["estimated_affected_transactions"].isna(), "incident_id"]
    if source == "v1_baseline":
        assert len(no_estimate) > 0, "the V1 baseline output must exercise a missing estimate on real data"
    assert all(items[i]["estimated_affected_transactions"] is None for i in no_estimate)
    # and a present estimate is returned as that number, never turned into null
    with_estimate = priority.dropna(subset=["estimated_affected_transactions"])
    assert len(with_estimate) > 0
    for _, row in with_estimate.iterrows():
        assert items[row["incident_id"]]["estimated_affected_transactions"] == \
            pytest.approx(row["estimated_affected_transactions"])
    merchant_rows = incidents.loc[incidents["scope"] == "merchant", "incident_id"]
    assert all(items[i]["evidence_zscore"] is None for i in merchant_rows)
    assert all(items[i]["affected_merchants_on_channel"] == 0 for i in merchant_rows)


@pytest.mark.parametrize("query, column, value", [
    ("status=resolved", "status", "resolved"),
    ("status=active", "status", "active"),
    ("scope=shared", "scope", "shared"),
    ("scope=merchant", "scope", "merchant"),
    ("incident_type=MERCHANT_SURGE", "incident_type", "MERCHANT_SURGE"),
    ("split=train", "split", "train"),
])
def test_filters(client, files, query, column, value):
    incidents, priority, _, _ = files
    joined = incidents.merge(priority.drop(columns="split"), on="incident_id")
    split = "train" if "split=train" in query else "test"
    expected = joined[(joined["split"] == split) & (joined[column] == value)]
    items = get_all(client, f"/api/incidents?{query}")
    assert len(items) == len(expected) and {i[column] for i in items} <= {value}


def test_min_priority_merchant_and_date_filters(client, files):
    incidents, priority, _, _ = files
    joined = incidents.merge(priority.drop(columns="split"), on="incident_id")
    test = joined[joined["split"] == "test"]
    items = get_all(client, "/api/incidents?min_priority=50")
    assert len(items) == (test["priority_score"] >= 50).sum() and all(i["priority_score"] >= 50 for i in items)

    shared = test.loc[test["scope"] == "shared"].iloc[0]
    merchant = shared["merchant_ids"].split("; ")[0]
    items = get_all(client, f"/api/incidents?merchant_id={merchant}")
    assert shared["incident_id"] in {i["incident_id"] for i in items}
    assert all(merchant in i["merchant_ids"].split("; ") for i in items)

    day = shared["start_date"]
    items = get_all(client, f"/api/incidents?start_date={day}&end_date={day}")
    expected = test[(test["start_date"] <= day) & (test["end_date"] >= day)]
    assert {i["incident_id"] for i in items} == set(expected["incident_id"])


def test_sorting_and_pagination(client):
    total = get(client, "/api/incidents")["total"]
    first, second = get(client, "/api/incidents?limit=5"), get(client, "/api/incidents?limit=5&offset=5")
    ids = lambda body: [i["incident_id"] for i in body["items"]]  # noqa: E731
    assert len(ids(first)) == 5 and not set(ids(first)) & set(ids(second)) and first["total"] == total
    scores = [i["priority_score"] for i in get(client, "/api/incidents?sort_by=priority_score&order=desc")["items"]]
    assert scores == sorted(scores, reverse=True)
    dates = [i["start_date"] for i in get(client, "/api/incidents?sort_by=start_date")["items"]]
    assert dates == sorted(dates)
    assert get(client, "/api/incidents?offset=1000")["items"] == []


def test_train_and_test_ranks_never_mix(client):
    for split in ("train", "test"):
        items = get_all(client, f"/api/incidents?split={split}")
        assert {i["split"] for i in items} == {split}
        assert sorted(i["priority_rank"] for i in items) == list(range(1, len(items) + 1))
        assert len({i["status_as_of"] for i in items}) == 1
    all_items = get_all(client, "/api/incidents?split=all")
    ranks = [(i["priority_rank"], i["split"]) for i in all_items]
    assert ranks == sorted(ranks, key=lambda r: (r[0], r[1]))       # rank, then test before train


@pytest.mark.parametrize("url", [
    "/api/incidents?split=validation", "/api/incidents?status=open", "/api/incidents?scope=group",
    "/api/incidents?incident_type=NOT_A_TYPE", "/api/incidents?min_priority=101", "/api/incidents?min_priority=-1",
    "/api/incidents?merchant_id=MER-0000", "/api/incidents?start_date=2026-13-01",
    "/api/incidents?start_date=2026-11-10&end_date=2026-11-01", "/api/incidents?sort_by=masked_pan",
    "/api/incidents?limit=5000", "/api/incidents?limit=0",
])
def test_bad_parameters_return_400(client, url):
    assert "detail" in get(client, url, status=400)


# --- detail ----------------------------------------------------------------------------

def test_detail_has_the_incident_its_priority_and_its_members(client, files):
    incidents, priority, members, anomalies = files
    shared = incidents[incidents["scope"] == "shared"].iloc[0]
    body = get(client, f"/api/incidents/{shared['incident_id']}")
    assert set(body) == set(Incident.model_fields) | {"members", "note"}
    row = priority.set_index("incident_id").loc[shared["incident_id"]]
    assert (body["status"], body["priority_rank"]) == (row["status"], row["priority_rank"])
    assert body["grouping_reason"] == shared["grouping_reason"]
    mine = members[members["incident_id"] == shared["incident_id"]]
    assert len(body["members"]) == len(mine) == shared["anomaly_count"]
    assert {(m["merchant_id"], m["date"], m["role"]) for m in body["members"]} == \
        set(zip(mine["merchant_id"], mine["date"], mine["role"]))
    assert list(body["members"][0]) == list(IncidentMember.model_fields)


def test_members_carry_their_own_anomaly_rows(client, files):
    incidents, _, members, anomalies = files
    by_key = anomalies.set_index(["merchant_id", "date"])
    for incident_id in members["incident_id"].unique():
        for member in get(client, f"/api/incidents/{incident_id}")["members"]:
            source = by_key.loc[(member["merchant_id"], member["date"])]
            assert member["is_anomaly"] == 1 == source["is_anomaly"]
            assert member["criticality"] == source["criticality"]
            assert member["anomaly_type"] == source["anomaly_type"]
            assert member["anomaly_score"] == pytest.approx(source["anomaly_score"])


@pytest.mark.parametrize("source", ["current", "v1_baseline"])
def test_supporting_members_are_s5_and_detail_keeps_the_split(client, files, source, request):
    client, files = source_client_and_files(source, client, files, request)
    incidents, _, members, anomalies = files
    supporting = members[members["role"] == "supporting"]
    # Supporting members are adjacent S5 days, so they can exist only if the model raised S5.
    assert (supporting["signal"] == "S5").all()
    if not ((anomalies["is_anomaly"] == 1) & (anomalies["signal"] == "S5")).any():
        assert supporting.empty
    if source == "v1_baseline":
        assert len(supporting) > 0, "the V1 baseline output must exercise supporting members on real data"
    with_support = set(supporting["incident_id"])
    by_id = incidents.set_index("incident_id")
    # Every incident with a supporting member, plus the first few incidents of the file.
    for incident_id in sorted(with_support | set(incidents["incident_id"].iloc[:3])):
        body = get(client, f"/api/incidents/{incident_id}")
        roles = {m["role"] for m in body["members"]}
        if incident_id in with_support:
            assert roles == {"seed", "supporting"}, incident_id
        else:
            assert roles == {"seed"}, incident_id
        assert all(m["signal"] == "S5" for m in body["members"] if m["role"] == "supporting")
        assert body["split"] == by_id.loc[incident_id, "split"]
        assert all(m["date"] <= body["status_as_of"] for m in body["members"])


def test_unknown_incident_returns_404(client):
    assert "unknown incident_id" in get(client, "/api/incidents/INC-999", status=404)["detail"]


# --- wording, privacy ------------------------------------------------------------------

def test_shared_incidents_are_possible_correlations_not_causes(client):
    body = get(client, "/api/incidents?scope=shared&split=all")
    assert "not a confirmed cause" in body["note"] and "not a financial loss" in body["note"]
    for item in body["items"]:
        assert item["grouping_reason"].startswith("Possible shared incident")
        assert "does not establish a root cause" in item["grouping_reason"]
        detail = get(client, f"/api/incidents/{item['incident_id']}")
        assert "not a confirmed cause" in detail["note"]


def test_no_card_data_labels_or_forbidden_wording(client):
    urls = ["/api/incidents?split=all&limit=1000", "/openapi.json"]
    urls += [f"/api/incidents/{i['incident_id']}" for i in get_all(client, "/api/incidents?split=all")]
    for url in urls:
        text = client.get(url).text
        assert not PAN_PATTERN.search(text), url
        assert "masked_pan" not in text, url
        assert "fraud" not in text.lower(), url
        if url != "/openapi.json":            # the merchant endpoint's card COUNT is documented there
            assert "unique_cards" not in text, url


# --- missing and invalid files --------------------------------------------------------------

def test_missing_files_give_an_empty_list_and_404(tmp_path):
    client = app_with_outputs(tmp_path)
    body = get(client, "/api/incidents")
    assert body["items"] == [] and body["total"] == 0 and "not a confirmed cause" in body["note"]
    assert "do not exist yet" in get(client, "/api/incidents/INC-001", status=404)["detail"]


def test_incomplete_outputs_are_a_server_error(tmp_path):
    folder = copy_outputs(tmp_path, names=("incidents.csv", "incident_members.csv"))
    detail = get(app_with_outputs(folder), "/api/incidents", status=500)["detail"]
    assert "incomplete" in detail and "incident_priority.csv" in detail


@pytest.mark.parametrize("breakage", ["missing_column", "duplicate_id", "priority_id_mismatch", "bad_status",
                                      "split_mismatch", "member_unknown_incident", "duplicate_member",
                                      "bad_date", "card_column", "not_csv"])
def test_invalid_outputs_are_a_server_error_never_empty(tmp_path, breakage):
    folder = copy_outputs(tmp_path)
    incidents = pd.read_csv(folder / "incidents.csv", dtype=str, keep_default_na=False)
    priority = pd.read_csv(folder / "incident_priority.csv", dtype=str, keep_default_na=False)
    members = pd.read_csv(folder / "incident_members.csv", dtype=str, keep_default_na=False)
    if breakage == "missing_column":
        priority = priority.drop(columns="priority_rank")
    elif breakage == "duplicate_id":
        incidents = pd.concat([incidents, incidents.head(1)])
    elif breakage == "priority_id_mismatch":
        priority.loc[0, "incident_id"] = "INC-999"
    elif breakage == "bad_status":
        priority.loc[0, "status"] = "open"
    elif breakage == "split_mismatch":
        priority.loc[0, "split"] = "train" if priority.loc[0, "split"] == "test" else "test"
    elif breakage == "member_unknown_incident":
        members.loc[0, "incident_id"] = "INC-999"
    elif breakage == "duplicate_member":
        members = pd.concat([members, members.head(1)])
    elif breakage == "bad_date":
        incidents.loc[0, "start_date"] = "2026-9-1"
    elif breakage == "card_column":
        members = members.assign(masked_pan="4000 12** **** 0001")
    incidents.to_csv(folder / "incidents.csv", index=False)
    priority.to_csv(folder / "incident_priority.csv", index=False)
    members.to_csv(folder / "incident_members.csv", index=False)
    if breakage == "not_csv":
        (folder / "incident_priority.csv").write_bytes(b"\x00\xff\xfe not a csv")
    with pytest.raises(DataError):
        load_incidents(folder)
    client = app_with_outputs(folder)
    for url in ["/api/incidents", "/api/incidents/INC-001"]:
        detail = get(client, url, status=500)["detail"]
        assert ".csv" in detail and "4000 12" not in detail


def test_missing_anomaly_file_leaves_member_anomaly_fields_null(tmp_path):
    folder = copy_outputs(tmp_path, names=FILES)
    incident_id = pd.read_csv(folder / "incidents.csv")["incident_id"].iloc[0]
    member = get(app_with_outputs(folder), f"/api/incidents/{incident_id}")["members"][0]
    assert member["merchant_id"] and member["role"] and member["anomaly_score"] is not None
    assert member["criticality"] is None and member["explanation"] is None and member["is_anomaly"] is None


def test_requests_never_modify_the_output_files(client):
    before = {f: hashlib.sha256((OUTPUTS / f).read_bytes()).hexdigest() for f in FILES}
    get_all(client, "/api/incidents?split=all")
    get(client, "/api/incidents/INC-001")
    assert before == {f: hashlib.sha256((OUTPUTS / f).read_bytes()).hexdigest() for f in FILES}
