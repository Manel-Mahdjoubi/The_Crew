"""
Anomaly detection entry point. Run from the repository root:

    python backend/detection/predict.py

Reads data/processed/{train,test}_merchant_day.csv and clean_test_template.csv
(never the raw CSVs) and writes:

    outputs/anomalies.csv          one row per scored merchant-day (train + test),
                                   the 15 columns of docs/contracts.md section 2
    outputs/y_pred_anomalies.csv   official submission, exactly the template's keys/order

Model, in one sentence: for each merchant-day, test how improbable that day is
against the merchant's own past behaviour under an explicit statistical model
per signal, and alert when any one of those tests is further into its tail than
a calibrated false-alert budget allows.

    S1 drop          negative-binomial lower tail of the count, single day and
                     3-day sustained window, weekday- and holiday-adjusted
    S2 surge         negative-binomial upper tail of the count (same expectation)
    S2 amount        robust z of log(median amount) vs own 28-day median/MAD,
                     only on days with >= 5 transactions
    S3 declines      Beta-Binomial upper tail of declined / transactions
    S4 interruption  P(zero transactions | normal level); declared threshold,
                     because the calibration region has no zero-activity day
    S5               Isolation Forest, informational only: it never raises an
                     alert (it added false alerts and no detection when tested)

Origin: the statistical engine of the `feature/model-improvements` branch
(backend/detection/v2), integrated here. The contactless business rule of that
branch is NOT part of the decision. The previous hybrid detector is kept as the
baseline in v1_predict.py.

Calibration uses region A only (2026-09-01 .. CALIBRATION_END), which contains
no labelled anomaly; thresholds are its (1 - alpha) quantiles. No label is read
for fitting, calibration or thresholding (labels are stripped before scoring
and reattached afterwards only so evaluation code can measure against them).

Entry-script rule (CLAUDE.md): everything is validated before anything is
written; on any failure nothing is written and the exit code is 1.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibration as C  # noqa: E402
import detectors as D  # noqa: E402
import narrative as E  # noqa: E402
import reference_levels as R  # noqa: E402
import supplementary as S  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs"
HOLIDAY_CALENDAR = ROOT / "backend" / "forecast" / "holidays.py"

#: End of the calibration region (inclusive). Everything at or before this date
#: is region A; the labelled window (2026-10-17 .. 2026-10-24) follows it.
CALIBRATION_END = "2026-10-16"

#: Columns that carry ground truth, held out of the scoring path entirely.
LABEL_COLUMNS = ("is_anomaly", "anomaly_type")

CRITICALITY_BANDS = [(98.0, "critical"), (95.0, "high"), (80.0, "medium"), (55.0, "low")]
CRITICALITY_NONE = "none"

#: docs/contracts.md section 2, in contract order (unchanged from the original).
ANOMALIES_COLUMNS = [
    "merchant_id", "date", "split", "anomaly_score", "is_anomaly", "criticality",
    "signal", "anomaly_type", "indicator", "observed_value", "reference_value",
    "reference_method", "deviation_pct", "contributing_factors", "explanation",
]


def load_holiday_calendar():
    """
    The shared, cited Algerian public-holiday calendar (backend/forecast/holidays.py,
    decision D-033), loaded by path under a unique module name so it can never be
    confused with another module called `holidays`. Returns its
    `is_public_holiday(day)` function.
    """
    spec = importlib.util.spec_from_file_location("forecast_holiday_calendar", HOLIDAY_CALENDAR)
    if spec is None or not HOLIDAY_CALENDAR.exists():
        raise FileNotFoundError(f"holiday calendar not found: {HOLIDAY_CALENDAR}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.is_public_holiday


def criticality_band(score, monitoring_state):
    """
    Criticality band of a scored row. A row that is not `monitored` can never be
    flagged (no reference at all, or a short-history `low_confidence` row judged
    only against its category), so it is `none` whatever its score: a `high`
    band on a NORMAL row would read as an alert that was never raised.
    """
    if monitoring_state != "monitored":
        return CRITICALITY_NONE
    for floor, label in CRITICALITY_BANDS:
        if score >= floor:
            return label
    return CRITICALITY_NONE


def prepare(train_md=None, test_md=None):
    """
    Build references and detector statistics for both splits, calibrate on
    region A, and return (train_scored, test_scored, thresholds, dispersion).

    Exposed separately from main() so evaluation code and tests use the exact
    pipeline the submission is produced from.
    """
    if train_md is None or test_md is None:
        train_md, test_md, _ = R.load_merchant_day()

    # Label-shaped columns are removed before anything else touches the data,
    # so the scoring path provably cannot see a label (they do not exist in it).
    held_back = [column for column in LABEL_COLUMNS if column in train_md.columns]
    labels = train_md[["merchant_id", "date"] + held_back] if held_back else None
    train_features = train_md.drop(columns=held_back)
    test_features = test_md.drop(columns=[c for c in LABEL_COLUMNS if c in test_md.columns])

    train_ref, test_ref = R.build_references(train_features, test_features)

    calibration_mask = pd.to_datetime(train_ref["date"]) <= CALIBRATION_END
    dispersion = R.pooled_dispersion(train_ref[calibration_mask])

    # Weekday factors are fitted on region A only and then frozen.
    factors = R.weekday_factors(train_ref[calibration_mask])
    train_ref = R.apply_weekday_factors(train_ref, factors)
    test_ref = R.apply_weekday_factors(test_ref, factors)

    # Public-holiday factor: same-day, network-wide, on cited holidays only.
    is_public_holiday = load_holiday_calendar()
    train_ref = R.apply_holiday_factors(train_ref, is_public_holiday)
    test_ref = R.apply_holiday_factors(test_ref, is_public_holiday)

    train_stats = D.compute_detector_statistics(train_ref, dispersion)
    test_stats = D.compute_detector_statistics(test_ref, dispersion)

    calibration_rows = train_stats[calibration_mask.to_numpy()]
    thresholds = C.fit_thresholds(calibration_rows)

    train_scored = C.apply_scores(train_stats, thresholds)
    test_scored = C.apply_scores(test_stats, thresholds)

    model, medians, reference_quantile = S.fit(calibration_rows, C.ALERT_BUDGET)
    train_scored = S.add_supplementary_columns(train_scored, model, medians, reference_quantile)
    test_scored = S.add_supplementary_columns(test_scored, model, medians, reference_quantile)

    # Every score is final. Reattaching the held-back labels to the training
    # frame cannot influence them; it only lets evaluation measure against them.
    if labels is not None:
        before = len(train_scored)
        train_scored = train_scored.merge(labels, on=["merchant_id", "date"],
                                          how="left", validate="one_to_one")
        assert len(train_scored) == before, "reattaching labels changed the row count"

    return train_scored, test_scored, thresholds, dispersion


def build_anomalies_table(scored, split_name):
    rows = []
    for _, row in scored.iterrows():
        detector = row["dominant_detector"] if row["is_anomaly_pred"] else ""
        evidence = E.build_explanation(row, detector)
        rows.append({
            "merchant_id": row["merchant_id"],
            "date": row["date"],
            "split": split_name,
            "anomaly_score": round(float(row["anomaly_score"]), 4),
            "is_anomaly": int(row["is_anomaly_pred"]),
            "criticality": criticality_band(float(row["anomaly_score"]), row["monitoring_state"]),
            "signal": E.SIGNAL_OF_DETECTOR.get(detector, ""),
            "anomaly_type": E.anomaly_type_for(row, detector),
            **evidence,
        })
    return pd.DataFrame(rows, columns=ANOMALIES_COLUMNS)


def verify_anomalies(table, n_train, n_test):
    """Refuse to write an anomalies table that breaks docs/contracts.md section 2."""
    errors = []
    if list(table.columns) != ANOMALIES_COLUMNS:
        errors.append("columns differ from the 15-column contract")
    if len(table) != n_train + n_test:
        errors.append(f"row count {len(table)} != {n_train} train + {n_test} test")
    if table.duplicated(["merchant_id", "date"]).any():
        errors.append("duplicate merchant_id/date keys")
    if table[["merchant_id", "date", "split", "anomaly_score", "is_anomaly",
              "criticality", "anomaly_type"]].isna().any().any():
        errors.append("empty values in required columns")
    if not table["is_anomaly"].isin([0, 1]).all():
        errors.append("is_anomaly must be 0 or 1")
    if not table["anomaly_score"].between(0, 100).all():
        errors.append("anomaly_score outside 0-100")
    flagged = table["is_anomaly"] == 1
    if not table.loc[flagged, "signal"].isin(["S1", "S2", "S3", "S4", "S5"]).all():
        errors.append("a flagged row has no valid signal")
    if (table.loc[flagged, "anomaly_type"] == "NORMAL").any() \
            or (table.loc[~flagged, "anomaly_type"] != "NORMAL").any():
        errors.append("anomaly_type disagrees with is_anomaly")
    if table.loc[flagged, "explanation"].fillna("").str.len().eq(0).any():
        errors.append("a flagged row has no explanation")
    if " ".join(table["explanation"].fillna("").astype(str)).lower().count("fraud"):
        errors.append("forbidden wording in explanations")
    if errors:
        raise ValueError("anomalies.csv failed verification: " + "; ".join(errors))


def verify_submission(pred, template):
    """
    Refuse to write an invalid submission (specification section 8 /
    contracts.md section 3): row count, key set, row order, nulls, types, range.
    """
    errors = []
    pred_keys = list(zip(pred["merchant_id"], pred["date"]))
    template_keys = list(zip(template["merchant_id"], template["date"]))

    if len(pred) != len(template):
        errors.append(f"row count {len(pred)} != template {len(template)}")
    if len(set(pred_keys)) != len(pred_keys):
        errors.append("duplicate merchant_id/date keys in predictions")
    missing = set(template_keys) - set(pred_keys)
    extra = set(pred_keys) - set(template_keys)
    if missing:
        errors.append(f"{len(missing)} template keys missing from predictions")
    if extra:
        errors.append(f"{len(extra)} prediction keys not in the template")
    if not missing and not extra and pred_keys != template_keys:
        errors.append("prediction rows are not in the template's original order")
    if pred[["merchant_id", "date", "is_anomaly", "anomaly_score"]].isna().any().any():
        errors.append("null values found in required columns")
    if not pred["is_anomaly"].isin([0, 1]).all():
        errors.append("is_anomaly must be 0 or 1")
    if not pd.api.types.is_numeric_dtype(pred["anomaly_score"]):
        errors.append("anomaly_score is not numeric")
    elif not pred["anomaly_score"].between(0, 100).all():
        errors.append("anomaly_score outside 0-100")

    if errors:
        raise ValueError("y_pred_anomalies.csv failed verification: " + "; ".join(errors))


def build_outputs(train_md=None, test_md=None, template=None):
    """Score, build and verify both output tables in memory. Writes nothing."""
    if train_md is None or test_md is None or template is None:
        train_md, test_md, template = R.load_merchant_day()
    train_scored, test_scored, thresholds, dispersion = prepare(train_md, test_md)
    train_anomalies = build_anomalies_table(train_scored, "train")
    test_anomalies = build_anomalies_table(test_scored, "test")
    all_anomalies = pd.concat([train_anomalies, test_anomalies], ignore_index=True)
    verify_anomalies(all_anomalies, len(train_md), len(test_md))

    submission = template[["merchant_id", "date"]].merge(
        test_anomalies[["merchant_id", "date", "is_anomaly", "anomaly_score"]],
        on=["merchant_id", "date"], how="left", validate="one_to_one")
    verify_submission(submission, template)
    return all_anomalies, submission, thresholds, dispersion, test_scored


def main():
    try:
        all_anomalies, submission, thresholds, dispersion, test_scored = build_outputs()
    except Exception as exc:  # entry-script rule: write nothing on failure
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_anomalies.to_csv(OUT_DIR / "anomalies.csv", index=False)
    submission.to_csv(OUT_DIR / "y_pred_anomalies.csv", index=False)

    holiday_rows = test_scored[test_scored["is_public_holiday"] == 1]
    print(f"Calibration region: 2026-09-01 .. {CALIBRATION_END}; alert budget alpha = {C.ALERT_BUDGET}; "
          f"count dispersion = {dispersion:.4f}")
    print(C.threshold_report(thresholds))
    for day, factor in holiday_rows.groupby("date")["holiday_factor"].first().items():
        print(f"Public holiday {day}: expected volume x {factor:.3f} (same-day network ratio)")
    test_rows = all_anomalies[all_anomalies["split"] == "test"]
    print(f"outputs/anomalies.csv: {len(all_anomalies)} rows "
          f"({int((all_anomalies['split'] == 'train').sum())} train, {len(test_rows)} test)")
    print(f"outputs/y_pred_anomalies.csv: {len(submission)} rows, "
          f"{int(submission['is_anomaly'].sum())} flagged "
          f"({100 * submission['is_anomaly'].mean():.1f}% of test rows)")
    print("Verification passed: contract columns, keys, row order, nulls, types and score range.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
