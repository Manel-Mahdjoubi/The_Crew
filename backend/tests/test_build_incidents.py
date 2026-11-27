"""
Tests for the E4 entry point, backend/incidents/build_incidents.py.

    pytest backend/tests/test_build_incidents.py

Every run writes into pytest's temporary folders, never into outputs/.
Rule properties are checked on the real inputs; exact counts are not
hard-coded, so the tests keep working when the detector is retrained.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "incidents"))

import build_incidents as B  # noqa: E402
from correlation import INCIDENT_COLUMNS, MEMBER_COLUMNS  # noqa: E402

ANOMALIES = ROOT / "outputs" / "anomalies.csv"
PROCESSED = ROOT / "data" / "processed"
SCRIPT = ROOT / "backend" / "incidents" / "build_incidents.py"
NEEDED = ["train_merchant_day.csv", "test_merchant_day.csv",
          "clean_train_transactions.csv", "clean_test_transactions.csv"]
D = {"merchant_id": str, "date": str}

pytestmark = pytest.mark.skipif(not ANOMALIES.exists() or not (PROCESSED / NEEDED[0]).exists(),
                                reason="outputs/anomalies.csv or data/processed/ not available")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("incidents")
    assert B.main(["--outputs", str(out)]) == 0
    return out, pd.read_csv(out / B.INCIDENTS_FILE, dtype=D | {"start_date": str, "end_date": str}), \
        pd.read_csv(out / B.MEMBERS_FILE, dtype=D)


@pytest.fixture(scope="module")
def model():
    return pd.read_csv(ANOMALIES, dtype=D)


def outputs_in(folder):
    return sorted(p.name for p in Path(folder).iterdir()) if Path(folder).exists() else []


def merchant_day_history():
    return pd.concat([pd.read_csv(PROCESSED / f"{s}_merchant_day.csv", dtype=D,
                                  usecols=["merchant_id", "date", "history_days"]) for s in ("train", "test")])


@pytest.fixture(scope="module", params=["current", "v1_baseline"])
def source(request, built, model):
    """
    (name, incidents, members, model) for two genuine detector outputs:
    "current" -- outputs/anomalies.csv through E4 (the production detector, which
    never raises S5 or new-merchant alerts), and "v1_baseline" -- the V1 baseline
    detector's output through the same, unchanged E4 (see conftest.py), in which
    S5 and short-history rows do occur.
    """
    if request.param == "current":
        _, incidents, members = built
        return "current", incidents, members, model
    folder = request.getfixturevalue("v1_baseline_outputs")
    return ("v1_baseline",
            pd.read_csv(folder / B.INCIDENTS_FILE, dtype=D | {"start_date": str, "end_date": str}),
            pd.read_csv(folder / B.MEMBERS_FILE, dtype=D),
            pd.read_csv(folder / "anomalies.csv", dtype=D))


# --- successful build -------------------------------------------------------------------

def test_writes_both_files_with_the_expected_schema(built):
    out, incidents, members = built
    assert outputs_in(out) == [B.MEMBERS_FILE, B.INCIDENTS_FILE]
    assert list(incidents.columns) == INCIDENT_COLUMNS
    assert list(members.columns) == MEMBER_COLUMNS
    assert len(incidents) > 0 and len(members) >= len(incidents)


def test_integer_and_decimal_columns_round_trip_through_csv(built):
    _, incidents, members = built
    for column in B.INTEGER_COLUMNS:
        assert pd.api.types.is_integer_dtype(incidents[column]), column
    assert (incidents.loc[incidents["scope"] == "merchant", "affected_merchants_on_channel"] == 0).all()
    assert set(incidents["low_history"]) <= {0, 1}
    for column in ["max_anomaly_score", "evidence_observed", "evidence_reference", "evidence_zscore"]:
        assert pd.api.types.is_float_dtype(incidents[column]), column
    assert pd.api.types.is_float_dtype(members["anomaly_score"])


def test_ids_are_globally_unique_ordered_and_span_both_splits(built):
    _, incidents, _ = built
    numbers = [int(re.fullmatch(r"INC-(\d{3,})", i).group(1)) for i in incidents["incident_id"]]
    assert numbers == list(range(1, len(incidents) + 1))
    assert incidents["start_date"].is_monotonic_increasing
    assert set(incidents["split"]) == {"train", "test"}
    last_train = incidents.index[incidents["split"] == "train"].max()
    first_test = incidents.index[incidents["split"] == "test"].min()
    assert last_train < first_test                      # train incidents first, numbering continues


def test_rebuilding_gives_byte_identical_files(built, tmp_path):
    out, _, _ = built
    assert B.main(["--outputs", str(tmp_path)]) == 0
    for name in [B.INCIDENTS_FILE, B.MEMBERS_FILE]:
        assert (tmp_path / name).read_bytes() == (out / name).read_bytes(), name


def test_members_are_model_flagged_rows_each_in_one_incident(built, model):
    _, incidents, members = built
    flagged = model[model["is_anomaly"] == 1]
    keys = list(zip(members["merchant_id"], members["date"]))
    assert len(keys) == len(set(keys))
    assert set(keys) <= set(zip(flagged["merchant_id"], flagged["date"]))
    assert set(members["incident_id"]) == set(incidents["incident_id"])


def test_no_incident_mixes_train_and_test(built, model):
    _, incidents, members = built
    split = members.merge(model[["merchant_id", "date", "split"]], on=["merchant_id", "date"])
    per_incident = split.groupby("incident_id")["split"].agg(set)
    expected = incidents.set_index("incident_id")["split"]
    assert all(per_incident[i] == {expected[i]} for i in expected.index)


def test_only_s5_rows_are_supporting_and_s5_never_joins_a_shared_incident(built):
    _, incidents, members = built
    assert (members.loc[members["role"] == "supporting", "signal"] == "S5").all()
    shared = set(incidents.loc[incidents["scope"] == "shared", "incident_id"])
    assert (members.loc[members["incident_id"].isin(shared), "signal"] != "S5").all()
    atypical = set(incidents.loc[incidents["incident_type"] == "MERCHANT_ATYPICAL", "incident_id"])
    assert (members.loc[members["incident_id"].isin(atypical), "role"] == "seed").all()


def test_short_history_s5_rows_are_left_out(source):
    name, _, members, model = source
    history = merchant_day_history()
    s5 = model[(model["is_anomaly"] == 1) & (model["signal"] == "S5")].merge(history, on=["merchant_id", "date"])
    short = set(zip(s5.loc[s5["history_days"] < 7, "merchant_id"], s5.loc[s5["history_days"] < 7, "date"]))
    member_keys = set(zip(members["merchant_id"], members["date"]))
    # The rule itself, whatever the detector produced: no short-history S5 row is ever a member ...
    assert not short & member_keys
    # ... every S5 member is a flagged S5 row of the model with enough history ...
    s5_members = members[members["signal"] == "S5"].merge(history, on=["merchant_id", "date"])
    assert (s5_members["history_days"] >= 7).all()
    assert set(zip(s5_members["merchant_id"], s5_members["date"])) <= set(zip(s5["merchant_id"], s5["date"]))
    # ... and every member is a model-flagged merchant-day (no row is invented by E4).
    flagged = model[model["is_anomaly"] == 1]
    assert member_keys <= set(zip(flagged["merchant_id"], flagged["date"]))
    if name == "v1_baseline":
        assert short, "the V1 baseline output must exercise the exclusion on real data"


def test_labelled_training_episodes_stay_separate(built):
    """The labels are read HERE, in the test, only to check the result; the builder never reads them."""
    _, incidents, members = built
    labels = pd.read_csv(PROCESSED / "clean_train_labels.csv", dtype=D)
    labelled = members.merge(labels[labels["is_anomaly"] == 1], on=["merchant_id", "date"])
    assert labelled["merchant_id"].nunique() > 1, "test needs several labelled merchants among the members"
    # No incident joins two different labelled merchants (each labelled episode is one merchant).
    assert labelled.groupby("incident_id")["merchant_id"].nunique().max() == 1


def test_max_anomaly_score_is_the_highest_seed_score(built):
    _, incidents, members = built
    seed_max = members[members["role"] == "seed"].groupby("incident_id")["anomaly_score"].max()
    assert (incidents.set_index("incident_id")["max_anomaly_score"] - seed_max).abs().max() < 1e-9
    # Where a supporting S5 row scores higher than every seed (the INC-023 case), it does not set the value.
    all_max = members.groupby("incident_id")["anomaly_score"].max()
    for incident_id in all_max.index[all_max > seed_max + 1e-9]:
        assert incidents.set_index("incident_id").loc[incident_id, "max_anomaly_score"] == seed_max[incident_id]


def test_descriptions_count_seed_days_supporting_days_and_span(built):
    _, incidents, members = built
    for _, row in incidents[incidents["scope"] == "merchant"].iterrows():
        mine = members[members["incident_id"] == row["incident_id"]]
        seeds, supporting = (mine["role"] == "seed").sum(), (mine["role"] == "supporting").sum()
        reason = row["grouping_reason"]
        unit = "calendar day" if row["days"] == 1 else "calendar days"
        assert f"spanning {row['days']} {unit}" in reason, row["incident_id"]
        assert "Highest-scoring seed day" in reason and "Strongest" not in reason
        assert "consecutive flagged day(s)" not in reason
        if supporting:
            noun = "day" if supporting == 1 else "days"
            assert f"{supporting} adjacent atypical (S5) supporting {noun}" in reason, row["incident_id"]
        elif row["incident_type"] != "MERCHANT_ATYPICAL":
            assert "supporting" not in reason and f"had {seeds} " in reason


def test_low_history_wording_never_claims_a_fallback(source):
    name, incidents, members, _ = source
    # low_history is set exactly when the incident has a member with under 7 days of history.
    short_member = (members.merge(merchant_day_history(), on=["merchant_id", "date"])
                    .groupby("incident_id")["history_days"].min() < 7)
    expected = incidents["incident_id"].map(short_member).fillna(False).astype(int)
    assert (incidents["low_history"] == expected).all()
    low = incidents[incidents["low_history"] == 1]
    if name == "v1_baseline":
        assert len(low) > 0, "the V1 baseline output must exercise the low-history wording on real data"
    for _, row in low.iterrows():
        assert "Limited history (fewer than 7 days): the available historical evidence is less reliable." \
            in row["grouping_reason"]
        assert "lower-confidence fallback" not in row["grouping_reason"]
    assert not incidents.loc[incidents["low_history"] == 0, "grouping_reason"].str.contains("Limited history").any()


def test_rejection_channel_sentence_uses_actual_decline_counts(built):
    _, incidents, members = built
    tx = pd.concat([pd.read_csv(PROCESSED / f"clean_{s}_transactions.csv", dtype=D,
                                usecols=["merchant_id", "date", "payment_channel", "transaction_status"])
                    for s in ("train", "test")])
    declined = tx[tx["transaction_status"] == "Declined"]
    rows = incidents[(incidents["incident_type"] == "MERCHANT_REJECTION") & (incidents["channels"].fillna("") != "")]
    assert len(rows) > 0
    for _, row in rows.iterrows():
        days = members.loc[members["incident_id"] == row["incident_id"], "date"]
        mine = declined[(declined["merchant_id"] == row["merchant_ids"]) & declined["date"].isin(days)]
        on, total = (mine["payment_channel"] == row["channels"]).sum(), len(mine)
        assert f"{on} of {total} declined payments ({on / total:.0%}) were on {row['channels']}." \
            in row["grouping_reason"], row["incident_id"]


def test_evidence_scope_and_reference_method_are_consistent(built, model):
    _, incidents, members = built
    expected = incidents["incident_type"].map({"CHANNEL_REJECTION": "channel_network",
                                               "CATEGORY_ACTIVITY_LOSS": "category"}).fillna("merchant")
    assert (incidents["evidence_scope"] == expected).all()
    channel = incidents[incidents["evidence_scope"] == "channel_network"]
    assert (channel["reference_method"] == "channel_previous_28_days").all()
    assert channel["evidence_zscore"].notna().all() and (channel["affected_merchants_on_channel"] > 0).all()
    merchant = incidents[incidents["evidence_scope"] == "merchant"]
    assert merchant["evidence_zscore"].isna().all() and (merchant["affected_merchants_on_channel"] == 0).all()
    # A merchant incident keeps the detector's reference_method of its highest-scoring seed row,
    # except for S5 rows, whose detector value names the detection method, not the reference.
    seeds = members[members["role"] == "seed"].merge(
        model[["merchant_id", "date", "reference_method", "reference_value"]], on=["merchant_id", "date"])
    top = (seeds.sort_values(["incident_id", "anomaly_score", "date"], ascending=[True, False, True])
           .drop_duplicates("incident_id").set_index("incident_id"))
    merchant = merchant.set_index("incident_id")
    s1_s4 = top.index[(top["signal"] != "S5")].intersection(merchant.index)
    assert (merchant.loc[s1_s4, "reference_method"] == top.loc[s1_s4, "reference_method"]).all()
    assert not (incidents["reference_method"] == "multivariate_isolation_forest").any()


def test_s5_reference_method_describes_the_displayed_reference(source):
    name, incidents, members, model = source
    baselines = pd.concat([pd.read_csv(PROCESSED / f"{s}_merchant_day.csv", dtype=D,
                                       usecols=["merchant_id", "date", "hist_mean_count_28d"]) for s in ("train", "test")])
    atypical = incidents[incidents["incident_type"] == "MERCHANT_ATYPICAL"]
    # A MERCHANT_ATYPICAL incident is made of S5 rows only, so it can exist only if the model raised S5.
    assert (members[members["incident_id"].isin(atypical["incident_id"])]["signal"] == "S5").all()
    if not ((model["is_anomaly"] == 1) & (model["signal"] == "S5")).any():
        assert atypical.empty and not (members["signal"] == "S5").any()
    if name == "v1_baseline":
        assert len(atypical) > 0, "the V1 baseline output must exercise S5 incidents on real data"
    seeds = members[members["incident_id"].isin(atypical["incident_id"])].merge(baselines, on=["merchant_id", "date"])
    top = (seeds.sort_values(["incident_id", "anomaly_score", "date"], ascending=[True, False, True])
           .drop_duplicates("incident_id").set_index("incident_id"))
    for _, row in atypical.iterrows():
        matches = abs(row["evidence_reference"] - top.loc[row["incident_id"], "hist_mean_count_28d"]) <= 5e-5
        expected = "merchant_28d_history" if matches and row["evidence_indicator"] == "transaction_count" \
            else "s5_display_metric_reference"
        assert row["reference_method"] == expected, row["incident_id"]
        assert f"({expected})" in row["grouping_reason"]
    atypical = incidents[incidents["incident_type"] == "MERCHANT_ATYPICAL"]
    assert atypical["grouping_reason"].str.contains("representative display metric").all()


def test_output_validation_rejects_a_supporting_driven_max_score(built, model):
    _, incidents, members = built
    tampered = incidents.copy()
    tampered.loc[0, "max_anomaly_score"] = tampered.loc[0, "max_anomaly_score"] + 1
    with pytest.raises(B.BuildError, match="highest seed member score"):
        B.validate_outputs(tampered, members, model, B.CorrelationConfig())
    wrong_scope = incidents.copy()
    wrong_scope.loc[0, "evidence_scope"] = "category"
    with pytest.raises(B.BuildError, match="evidence_scope"):
        B.validate_outputs(wrong_scope, members, model, B.CorrelationConfig())


def test_shared_incident_wording_is_cautious(built):
    _, incidents, _ = built
    shared = incidents[incidents["scope"] == "shared"]
    for reason in shared["grouping_reason"]:
        assert reason.startswith("Possible shared incident") and "does not establish a root cause" in reason
    text = " ".join(incidents["grouping_reason"]).lower()
    assert "fraud" not in text and "masked_pan" not in text


def test_build_never_needs_the_training_labels(tmp_path, built):
    """Run on a processed folder that has no labels file and no label columns: same result."""
    processed = tmp_path / "processed"
    processed.mkdir()
    for name in NEEDED:
        frame = pd.read_csv(PROCESSED / name, dtype=str)
        frame.drop(columns=["is_anomaly", "anomaly_type"], errors="ignore").to_csv(processed / name, index=False)
    assert not (processed / "clean_train_labels.csv").exists()
    out = tmp_path / "out"
    assert B.main(["--processed", str(processed), "--outputs", str(out)]) == 0
    reference_out, _, _ = built
    for name in [B.INCIDENTS_FILE, B.MEMBERS_FILE]:
        assert (out / name).read_bytes() == (reference_out / name).read_bytes()


def test_runtime_code_never_references_label_files():
    for name in ["build_incidents.py", "correlation.py", "evidence.py"]:
        code = re.sub(r'"""[\s\S]*?"""', "", (ROOT / "backend" / "incidents" / name).read_text(encoding="utf-8"))
        code = "\n".join(line.split("#")[0] for line in code.splitlines())
        for forbidden in ["clean_train_labels", "y_train_labels", "labels.csv"]:
            assert forbidden not in code, f"{name} references {forbidden}"


# --- failures: nothing is written ---------------------------------------------------------

def broken_anomalies(tmp_path, model, breakage):
    frame = model.copy()
    if breakage == "missing_column":
        frame = frame.drop(columns="signal")
    elif breakage == "unpadded_date":
        frame.loc[0, "date"] = frame.loc[0, "date"].replace("-0", "-", 1)
    elif breakage == "impossible_date":
        frame.loc[0, "date"] = "2026-02-30"
    elif breakage == "duplicate_key":
        frame = pd.concat([frame, frame.head(1)])
    elif breakage == "bad_score":
        frame["anomaly_score"] = frame["anomaly_score"].astype(object)
        frame.loc[0, "anomaly_score"] = "high"
    elif breakage == "score_out_of_range":
        frame.loc[0, "anomaly_score"] = 120
    elif breakage == "bad_is_anomaly":
        frame.loc[0, "is_anomaly"] = 2
    elif breakage == "flagged_without_signal":
        frame.loc[frame.index[frame["is_anomaly"] == 1][0], "signal"] = None
    elif breakage == "bad_split":
        frame.loc[0, "split"] = "validation"
    elif breakage == "split_mismatch":
        frame.loc[frame.index[frame["split"] == "test"][0], "split"] = "train"
    elif breakage == "unknown_merchant_day":
        frame.loc[0, "merchant_id"] = "MER-0000"
    elif breakage == "card_column":
        frame["masked_pan"] = "4000 12** **** 0001"
    path = tmp_path / "anomalies.csv"
    if breakage == "empty_file":
        path.write_text("", encoding="utf-8")
    elif breakage == "not_csv":
        path.write_bytes(b"\x00\xff\xfe\x00 not a csv")
    else:
        frame.to_csv(path, index=False)
    return path


@pytest.mark.parametrize("breakage", [
    "missing_column", "unpadded_date", "impossible_date", "duplicate_key", "bad_score", "score_out_of_range",
    "bad_is_anomaly", "flagged_without_signal", "bad_split", "split_mismatch", "unknown_merchant_day",
    "card_column", "empty_file", "not_csv",
])
def test_invalid_anomalies_fail_and_write_nothing(tmp_path, model, breakage, capsys):
    path = broken_anomalies(tmp_path, model, breakage)
    out = tmp_path / "out"
    assert B.main(["--anomalies", str(path), "--outputs", str(out)]) == 1
    assert outputs_in(out) == []
    error = capsys.readouterr().err
    assert error.startswith("ERROR: ") and "No incident files were written" in error
    assert "4000 12" not in error                         # card values are never echoed


def test_missing_anomalies_fail_and_write_nothing(tmp_path, capsys):
    out = tmp_path / "out"
    assert B.main(["--anomalies", str(tmp_path / "anomalies.csv"), "--outputs", str(out)]) == 1
    assert outputs_in(out) == []
    assert "anomalies.csv not found" in capsys.readouterr().err


@pytest.mark.parametrize("missing", NEEDED)
def test_missing_processed_file_fails_and_writes_nothing(tmp_path, missing):
    processed = tmp_path / "processed"
    processed.mkdir()
    for name in NEEDED:
        if name != missing:
            shutil.copy(PROCESSED / name, processed / name)
    out = tmp_path / "out"
    assert B.main(["--processed", str(processed), "--outputs", str(out)]) == 1
    assert outputs_in(out) == []


def test_failure_leaves_existing_outputs_untouched(tmp_path, built, model):
    reference_out, _, _ = built
    out = tmp_path / "out"
    out.mkdir()
    for name in [B.INCIDENTS_FILE, B.MEMBERS_FILE]:
        shutil.copy(reference_out / name, out / name)
    before = {n: (out / n).read_bytes() for n in outputs_in(out)}
    path = broken_anomalies(tmp_path, model, "duplicate_key")
    assert B.main(["--anomalies", str(path), "--outputs", str(out)]) == 1
    assert {n: (out / n).read_bytes() for n in outputs_in(out)} == before


def test_output_validation_rejects_a_broken_result(built, model):
    _, incidents, members = built
    config = B.CorrelationConfig()
    broken = members.copy()
    broken.loc[0, "incident_id"] = incidents["incident_id"].iloc[-1]      # move a member to another incident
    with pytest.raises(B.BuildError, match="does not match the members"):
        B.validate_outputs(incidents, broken, model, config)
    renumbered = incidents.copy()
    renumbered.loc[0, "incident_id"] = renumbered["incident_id"].iloc[1]  # duplicate id
    with pytest.raises(B.BuildError, match="INC-001"):
        B.validate_outputs(renumbered, members, model, config)


def test_script_exit_codes(tmp_path):
    ok = subprocess.run([sys.executable, str(SCRIPT), "--outputs", str(tmp_path / "ok")],
                        cwd=ROOT, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert "train:" in ok.stdout and "test:" in ok.stdout
    failed = subprocess.run([sys.executable, str(SCRIPT), "--anomalies", str(tmp_path / "missing.csv"),
                             "--outputs", str(tmp_path / "failed")], cwd=ROOT, capture_output=True, text=True)
    assert failed.returncode == 1 and "ERROR:" in failed.stderr
    assert not (tmp_path / "failed").exists() or outputs_in(tmp_path / "failed") == []
