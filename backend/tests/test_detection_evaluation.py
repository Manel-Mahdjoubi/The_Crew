"""
Tests for backend/detection/evaluate.py, the script that generates
docs/model_evaluation.md.

    pytest backend/tests/test_detection_evaluation.py

Synthetic tests pin the metric functions; real-data tests check that the
windows are derived as documented, that calibration is independent of the
evaluation labels, that the measured production decisions are exactly the
committed outputs, and that the committed report is what the code produces.
Nothing is written: the report is rendered in memory and compared.
"""

import importlib.util
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
DET = ROOT / "backend" / "detection"
sys.path.insert(0, str(DET))


def _load(name):
    spec = importlib.util.spec_from_file_location(f"eval_{name}", DET / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"eval_{name}"] = module
    spec.loader.exec_module(module)
    return module


EV = _load("evaluate")
P = _load("predict")

PROCESSED = ROOT / "data" / "processed"
needs_data = pytest.mark.skipif(not (PROCESSED / "train_merchant_day.csv").exists(),
                                reason="data/processed/ not present")
KEYS = {"merchant_id": str, "date": str}


# --- metric functions (synthetic) ------------------------------------------------

def test_wilson_interval_known_values():
    low, high = EV.wilson(7, 7)
    assert high == 1.0 and 0.64 < low < 0.65
    low, high = EV.wilson(8, 12)
    assert 0.39 < low < 0.40 and 0.85 < high < 0.87
    assert all(math.isnan(v) for v in EV.wilson(0, 0))


def test_confusion_counts_and_rates():
    r = EV.confusion([1, 1, 0, 0, 0], [1, 0, 1, 0, 0])
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (1, 1, 1, 2)
    assert r["precision"] == 0.5 and r["recall"] == 0.5 and r["f1"] == 0.5
    assert r["fpr"] == pytest.approx(1 / 3) and r["fnr"] == 0.5
    nothing = EV.confusion([1, 0], [0, 0])
    assert math.isnan(nothing["precision"]) and nothing["f1"] == 0.0


def _days(merchant, dates, **columns):
    return pd.DataFrame({"merchant_id": merchant, "date": dates, **columns})


def test_episodes_split_on_gaps_and_never_join_merchants():
    frame = pd.concat([
        _days("A", ["2026-01-01", "2026-01-02", "2026-01-04"], flag=[1, 1, 1]),
        _days("B", ["2026-01-02", "2026-01-03"], flag=[1, 0]),
    ], ignore_index=True)
    runs = EV.episodes(frame, "flag")
    assert runs == [("A", {"2026-01-01", "2026-01-02"}), ("A", {"2026-01-04"}), ("B", {"2026-01-02"})]


def test_episode_metrics_count_touching_episodes():
    frame = _days("A", ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-05", "2026-01-07"],
                  label=[1, 1, 0, 0, 1], flag=[0, 1, 1, 1, 0])
    m = EV.episode_metrics(frame, "flag")
    # predicted: {02,03} touches a positive; {05} does not. labelled: {01,02} found; {07} missed.
    assert m == {"predicted": 2, "predicted_hit": 1, "labelled": 2, "labelled_found": 1}


def test_evaluate_window_reports_types_errors_and_intervals():
    frame = _days("A", ["2026-01-01", "2026-01-02", "2026-01-03"], label=[1, 0, 1],
                  label_type=["DROP_VOLUME", "NORMAL", "INTERRUPTION"], flag=[1, 1, 0],
                  score=[99.0, 96.0, 10.0])
    r = EV.evaluate_window(frame)
    assert r["by_type"]["DROP_VOLUME"] == (1, 1) and r["by_type"]["INTERRUPTION"] == (0, 1)
    assert len(r["errors"]["fn"]) == 1 and len(r["errors"]["fp"]) == 1
    assert r["precision_ci"][0] <= r["precision"] <= r["precision_ci"][1]


def test_report_formatting_handles_missing_values():
    assert EV._p(float("nan")) == "n/a" and EV._ci((float("nan"), float("nan"))) == "n/a"


def test_evaluation_code_names_no_date_or_merchant():
    """Windows are derived from predict.CALIBRATION_END and the data, never typed in."""
    code = (DET / "evaluate.py").read_text(encoding="utf-8")
    code = re.sub(r'""".*?"""', "", code, flags=re.S)
    code = "\n".join(line.split("#")[0] for line in code.splitlines())
    assert not re.search(r"20\d\d-\d\d-\d\d", code)
    assert not re.search(r"MER-\d{4}", code)


# --- the real evaluation ---------------------------------------------------------

@pytest.fixture(scope="module")
def ev():
    return EV.run_evaluation()


@needs_data
def test_windows_are_derived_and_disjoint(ev):
    w = ev["windows"]
    labels = pd.read_csv(PROCESSED / "train_merchant_day.csv", dtype=KEYS)
    assert w["region_a"][1] == P.CALIBRATION_END
    assert w["labelled"][0] > P.CALIBRATION_END >= w["region_a"][0]
    assert w["region_a_positives"] == 0, "calibration must contain no positive label"
    assert w["labelled_positives"] == int(labels["is_anomaly"].sum()), "every label must be in the window"
    assert w["test"][0] > w["labelled"][1]


@needs_data
def test_every_model_is_measured_on_the_same_rows(ev):
    for result in list(ev["results"].values()) + list(ev["alternatives"].values()):
        r = result["window"]
        assert r["tp"] + r["fp"] + r["fn"] + r["tn"] == ev["windows"]["labelled_rows"]
        assert r["tp"] + r["fn"] == ev["windows"]["labelled_positives"]


@needs_data
def test_calibration_does_not_depend_on_the_evaluation_labels(ev):
    """The thresholds evaluated are the shipped ones, and inverting every label changes none of them."""
    train_md, test_md, _ = P.R.load_merchant_day()
    _, _, shipped, _ = P.prepare(train_md.copy(), test_md.copy())
    assert ev["thresholds"] == shipped
    inverted = train_md.copy()
    inverted["is_anomaly"] = 1 - inverted["is_anomaly"]
    _, _, after, _ = P.prepare(inverted, test_md.copy())
    assert after == shipped


@needs_data
def test_measured_production_decisions_are_the_committed_outputs(ev):
    anomalies = pd.read_csv(ROOT / "outputs" / "anomalies.csv", dtype=KEYS)
    submission = pd.read_csv(ROOT / "outputs" / "y_pred_anomalies.csv", dtype=KEYS)
    production = ev["results"]["Production statistical detector"]
    assert production["test"]["flags"] == int(submission["is_anomaly"].sum())
    window = anomalies[(anomalies["split"] == "train") & (anomalies["date"] > P.CALIBRATION_END)]
    r = production["window"]
    assert r["tp"] + r["fp"] == int(window["is_anomaly"].sum())
    region_a = anomalies[(anomalies["split"] == "train") & (anomalies["date"] <= P.CALIBRATION_END)]
    assert production["region_a_rate"] == pytest.approx(region_a["is_anomaly"].mean())


@needs_data
def test_episode_precision_of_the_production_detector_clears_the_floor(ev):
    """Development evidence only, but a regression below the specification's floor must fail loudly."""
    assert ev["results"]["Production statistical detector"]["window"]["episode_precision"] > EV.PRECISION_FLOOR


@needs_data
def test_committed_report_is_exactly_what_the_code_produces(ev):
    rendered = EV.render_report(ev)
    on_disk = (ROOT / "docs" / "model_evaluation.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert on_disk == rendered, "docs/model_evaluation.md is stale: rerun python backend/detection/evaluate.py"
    assert EV.render_report(ev) == rendered, "the report must be deterministic"


@needs_data
def test_report_states_its_limits_and_uses_no_forbidden_wording(ev):
    text = EV.render_report(ev)
    assert "there is no labelled hold-out" in text and "not a generalization estimate" in text
    assert "95% Wilson" in text and "Rejected alternatives" in text
    assert "fraud" not in text.lower() and "masked_pan" not in text
    # every Markdown table row has the same number of cells as its header
    for block in re.split(r"\n\n", text):
        rows = [line for line in block.splitlines() if line.startswith("|")]
        if rows:
            assert len({line.count("|") for line in rows}) == 1, rows[0]


# --- specification wording: labels, ranking, and what the evaluation cannot capture -------------

@needs_data
def test_labels_are_clean_train_labels_and_match_the_merchant_day_copy():
    labels = EV.load_labels()
    clean = pd.read_csv(PROCESSED / "clean_train_labels.csv", dtype=KEYS)
    assert EV.LABELS_FILE == "clean_train_labels.csv"
    assert len(labels) == len(clean)
    merged = labels.merge(clean, on=["merchant_id", "date"], validate="one_to_one")
    assert (merged["label"] == merged["is_anomaly"]).all() and (merged["label_type"] == merged["anomaly_type"]).all()


def test_precision_recall_table_is_a_ranking():
    window = pd.DataFrame({"label": [1, 1, 0, 0, 1], "score": [99.0, 96.0, 97.0, 10.0, 60.0]})
    rows = EV.precision_recall_table(window, (50.0, 95.0, 98.0))
    recalls = [r["recall"] for _, r in rows]
    assert recalls == sorted(recalls, reverse=True), "recall cannot rise as the cut-off rises"
    assert [r["tp"] + r["fn"] for _, r in rows] == [3, 3, 3]


@needs_data
def test_precision_recall_row_at_the_alert_level_matches_the_main_result(ev):
    at_alert = dict(ev["pr_table"])[95.0]
    main = ev["results"]["Production statistical detector"]["window"]
    assert (at_alert["tp"], at_alert["fp"], at_alert["fn"]) == (main["tp"], main["fp"], main["fn"])


@needs_data
def test_report_states_what_supervised_evaluation_cannot_capture(ev):
    text = EV.render_report(ev)
    section = text.split("## 7. What this evaluation cannot tell you")[1].split("## 8.")[0]
    for topic in ("Public holidays", "New merchants", "Gradual drift", "Multi-merchant systemic outages"):
        assert topic in section, topic
    assert "cannot be computed here" in section and "not a substitute" in section
    assert "clean_train_labels.csv" in text and "chronological" in text
    facts = ev["blind_spots"]
    assert facts["test_holidays"] and not facts["window_holidays"], "the facts the section rests on changed"
