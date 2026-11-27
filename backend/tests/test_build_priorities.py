"""
Tests for the E3 entry point, backend/incidents/build_priorities.py, on the real inputs.

    pytest backend/tests/test_build_priorities.py

Every run writes into pytest's temporary folders, never into outputs/.
Properties are checked, not hard-coded counts, so the tests survive a retrained detector.
"""

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "incidents"))

import build_priorities as B  # noqa: E402
from prioritization import OWNERS, PRIORITY_COLUMNS, STATUSES, needs_positive_reference  # noqa: E402

OUTPUTS = ROOT / "outputs"
PROCESSED = ROOT / "data" / "processed"
SCRIPT = ROOT / "backend" / "incidents" / "build_priorities.py"
INPUT_FILES = ["incidents.csv", "incident_members.csv", "anomalies.csv"]
PROCESSED_FILES = ["train_merchant_day.csv", "test_merchant_day.csv",
                   "clean_train_transactions.csv", "clean_test_transactions.csv"]
D = {"merchant_id": str, "date": str}

pytestmark = pytest.mark.skipif(not all((OUTPUTS / f).exists() for f in INPUT_FILES),
                                reason="E4 outputs not generated yet")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("priority")
    before = {f: digest(OUTPUTS / f) for f in INPUT_FILES}
    assert B.main(["--outputs", str(out)]) == 0
    after = {f: digest(OUTPUTS / f) for f in INPUT_FILES}
    return out, pd.read_csv(out / B.PRIORITY_FILE), before, after


@pytest.fixture(scope="module")
def incidents():
    return pd.read_csv(OUTPUTS / "incidents.csv")


def copy_inputs(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    for f in INPUT_FILES:
        shutil.copy(OUTPUTS / f, inputs / f)
    return inputs


def files_in(folder):
    return sorted(p.name for p in Path(folder).iterdir()) if Path(folder).exists() else []


# --- successful build -------------------------------------------------------------------

def test_e4_and_model_files_are_never_modified(built):
    _, _, before, after = built
    assert before == after


def test_one_row_per_incident_with_the_documented_schema(built, incidents):
    _, priority, _, _ = built
    assert list(priority.columns) == PRIORITY_COLUMNS
    assert len(priority) == len(incidents) and set(priority["incident_id"]) == set(incidents["incident_id"])
    assert not priority["incident_id"].duplicated().any()
    assert pd.api.types.is_integer_dtype(priority["priority_rank"])
    for column in ["impact", "urgency", "confidence", "actionability", "priority_score"]:
        assert priority[column].between(0, 100).all(), column


def test_ranks_are_strict_and_ordered_within_each_split(built):
    _, priority, _, _ = built
    for _, group in priority.groupby("split"):
        assert sorted(group["priority_rank"]) == list(range(1, len(group) + 1))
        ordered = group.sort_values("priority_rank")
        keys = list(zip(-ordered["priority_score"], -ordered["urgency"], -ordered["impact"], ordered["incident_id"]))
        assert keys == sorted(keys)


def test_rebuilding_gives_a_byte_identical_file(built, tmp_path):
    out, _, _, _ = built
    assert B.main(["--outputs", str(tmp_path)]) == 0
    assert (tmp_path / B.PRIORITY_FILE).read_bytes() == (out / B.PRIORITY_FILE).read_bytes()


def test_status_uses_each_splits_own_as_of_date(built, incidents):
    _, priority, _, _ = built
    last = {s: pd.read_csv(PROCESSED / f"{s}_merchant_day.csv", usecols=["date"])["date"].max()
            for s in ("train", "test")}
    assert (priority["status_as_of"] == priority["split"].map(last)).all()
    for reason, as_of in zip(priority["status_reason"], priority["status_as_of"]):
        assert all(d <= as_of for d in re.findall(r"\d{4}-\d{2}-\d{2}", reason)), reason
    assert set(priority["status"]) <= set(STATUSES)


def test_incidents_ending_on_the_last_day_are_open(built, incidents):
    _, priority, _, _ = built
    merged = priority.merge(incidents[["incident_id", "start_date", "end_date"]], on="incident_id")
    last_day = merged[merged["end_date"] == merged["status_as_of"]]
    assert len(last_day) > 0
    assert set(last_day["status"]) <= {"detected", "active"}
    assert (last_day.loc[last_day["start_date"] == last_day["end_date"], "status"] == "detected").all()


def test_open_incidents_get_higher_urgency(built):
    _, priority, _, _ = built
    by_status = priority.groupby("status")["urgency"].first()
    assert by_status.get("active", 100) > by_status.get("recovering", 0) > by_status.get("resolved", -1)


@pytest.mark.parametrize("source", ["current", "v1_baseline"])
def test_missing_references_are_never_reported_as_recovered(built, source, request):
    """
    Run on two genuine detector outputs: the current outputs/ (whose detector never flags a
    merchant with under a week of history, so no reference is missing) and the V1 baseline's
    output through the same, unchanged E4 and E3 (conftest.py), where references are missing.
    """
    if source == "current":
        _, priority, _, _ = built
    else:
        priority = pd.read_csv(request.getfixturevalue("v1_baseline_outputs") / B.PRIORITY_FILE)
    closed = ~priority["status"].isin(["detected", "active"]) & (priority["recovery_indicator"] != "model_flag")
    positive = priority["recovery_indicator"].map(needs_positive_reference).astype(bool)
    no_reference = priority["frozen_reference"].isna() | (positive & (priority["frozen_reference"] <= 0))
    cannot_verify = priority["status_reason"].fillna("").str.startswith("Recovery cannot be verified")
    # Exactly the closed incidents without a usable reference are "recovering, cannot be verified":
    # never resolved, and the wording is never used for an incident that has a reference.
    assert (cannot_verify == (closed & no_reference)).all()
    missing = priority[closed & no_reference]
    assert (missing["status"] == "recovering").all()
    if source == "v1_baseline":
        assert len(missing) > 0, "the V1 baseline output must exercise missing references on real data"


def test_priority_score_is_the_weighted_sum_and_reasons_explain_it(built):
    _, priority, _, _ = built
    recomputed = (0.40 * priority["impact"] + 0.25 * priority["urgency"] + 0.20 * priority["confidence"]
                  + 0.15 * priority["actionability"])
    assert (recomputed - priority["priority_score"]).abs().max() <= 0.011
    for _, row in priority.iterrows():
        assert f"priority {row['priority_score']:.2f}" in row["priority_reason"]
        assert "not financial losses" in row["priority_reason"]
    assert set(priority["suggested_owner"]) <= set(OWNERS.values())
    text = " ".join(priority["priority_reason"]).lower() + " ".join(priority["suggested_action"]).lower()
    assert "fraud" not in text and "root cause is" not in text and "masked_pan" not in text


def test_model_score_does_not_change_the_priorities(built, tmp_path):
    out, _, _, _ = built
    inputs = copy_inputs(tmp_path)
    frame = pd.read_csv(inputs / "incidents.csv", dtype=str, keep_default_na=False)
    frame["max_anomaly_score"] = "1.0"
    frame.to_csv(inputs / "incidents.csv", index=False)
    assert B.main(["--inputs", str(inputs), "--outputs", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / B.PRIORITY_FILE).read_bytes() == (out / B.PRIORITY_FILE).read_bytes()


def test_build_never_needs_the_training_labels(built, tmp_path):
    out, _, _, _ = built
    processed = tmp_path / "processed"
    processed.mkdir()
    for name in PROCESSED_FILES:
        pd.read_csv(PROCESSED / name, dtype=str, keep_default_na=False).drop(
            columns=["is_anomaly", "anomaly_type"], errors="ignore").to_csv(processed / name, index=False)
    assert B.main(["--processed", str(processed), "--outputs", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / B.PRIORITY_FILE).read_bytes() == (out / B.PRIORITY_FILE).read_bytes()


def test_runtime_code_never_references_label_files():
    for name in ["build_priorities.py", "prioritization.py"]:
        code = re.sub(r'"""[\s\S]*?"""', "", (ROOT / "backend" / "incidents" / name).read_text(encoding="utf-8"))
        for forbidden in ["clean_train_labels", "y_train_labels", "labels.csv"]:
            assert forbidden not in code, f"{name} references {forbidden}"


# --- failures: nothing is written ----------------------------------------------------------

@pytest.mark.parametrize("breakage", ["missing_incidents", "missing_members", "missing_anomalies",
                                      "duplicate_incident", "unknown_member_incident", "member_wrong_split",
                                      "unknown_type", "no_seed", "card_column"])
def test_invalid_inputs_fail_and_write_nothing(tmp_path, breakage, capsys):
    inputs = copy_inputs(tmp_path)
    incidents = pd.read_csv(inputs / "incidents.csv", dtype=str, keep_default_na=False)
    members = pd.read_csv(inputs / "incident_members.csv", dtype=str, keep_default_na=False)
    if breakage == "missing_incidents":
        (inputs / "incidents.csv").unlink()
    elif breakage == "missing_members":
        (inputs / "incident_members.csv").unlink()
    elif breakage == "missing_anomalies":
        (inputs / "anomalies.csv").unlink()
    elif breakage == "duplicate_incident":
        pd.concat([incidents, incidents.head(1)]).to_csv(inputs / "incidents.csv", index=False)
    elif breakage == "unknown_member_incident":
        members.loc[0, "incident_id"] = "INC-999"
        members.to_csv(inputs / "incident_members.csv", index=False)
    elif breakage == "member_wrong_split":
        test_id = incidents.loc[incidents["split"] == "test", "incident_id"].iloc[0]
        incidents.loc[incidents["incident_id"] == test_id, "split"] = "train"
        incidents.to_csv(inputs / "incidents.csv", index=False)
    elif breakage == "unknown_type":
        incidents.loc[0, "incident_type"] = "SOMETHING_ELSE"
        incidents.to_csv(inputs / "incidents.csv", index=False)
    elif breakage == "no_seed":
        first = members.loc[0, "incident_id"]
        members.loc[members["incident_id"] == first, "role"] = "supporting"
        members.to_csv(inputs / "incident_members.csv", index=False)
    elif breakage == "card_column":
        incidents.assign(masked_pan="4000 12** **** 0001").to_csv(inputs / "incidents.csv", index=False)
    out = tmp_path / "out"
    assert B.main(["--inputs", str(inputs), "--outputs", str(out)]) == 1
    assert files_in(out) == []
    error = capsys.readouterr().err
    assert error.startswith("ERROR: ") and "No priority file was written" in error and "4000 12" not in error


def test_failure_leaves_an_existing_priority_file_untouched(tmp_path, built):
    out_ok, _, _, _ = built
    out = tmp_path / "out"
    out.mkdir()
    shutil.copy(out_ok / B.PRIORITY_FILE, out / B.PRIORITY_FILE)
    before = digest(out / B.PRIORITY_FILE)
    inputs = copy_inputs(tmp_path)
    (inputs / "incidents.csv").unlink()
    assert B.main(["--inputs", str(inputs), "--outputs", str(out)]) == 1
    assert digest(out / B.PRIORITY_FILE) == before and files_in(out) == [B.PRIORITY_FILE]


def test_output_validation_rejects_a_broken_result(built, incidents):
    _, priority, _, _ = built
    ctx = B.build_context(B.load_merchant_days(PROCESSED), B.load_channel_days(PROCESSED),
                          pd.read_csv(OUTPUTS / "anomalies.csv", dtype=D))
    config = B.PrioritizationConfig()
    tampered = priority.copy()
    tampered.loc[0, "priority_rank"] = tampered.loc[1, "priority_rank"] if tampered.loc[0, "split"] == \
        tampered.loc[1, "split"] else 99
    with pytest.raises(B.BuildError, match="strict"):
        B.validate_priorities(tampered, incidents, ctx, config)
    tampered = priority.copy()
    tampered.loc[0, "priority_score"] = tampered.loc[0, "priority_score"] + 5
    with pytest.raises(B.BuildError, match="weighted sum"):
        B.validate_priorities(tampered, incidents, ctx, config)
    with pytest.raises(B.BuildError, match="one priority row per incident"):
        B.validate_priorities(priority.iloc[1:], incidents, ctx, config)


def test_script_exit_codes(tmp_path):
    ok = subprocess.run([sys.executable, str(SCRIPT), "--outputs", str(tmp_path / "ok")],
                        cwd=ROOT, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert "test:" in ok.stdout and "train:" in ok.stdout
    failed = subprocess.run([sys.executable, str(SCRIPT), "--inputs", str(tmp_path / "missing"),
                             "--outputs", str(tmp_path / "failed")], cwd=ROOT, capture_output=True, text=True)
    assert failed.returncode == 1 and "ERROR:" in failed.stderr
    assert files_in(tmp_path / "failed") == []
