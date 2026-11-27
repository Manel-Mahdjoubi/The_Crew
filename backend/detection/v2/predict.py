"""
Rebuilt anomaly detector -- prediction entry point. Run from the repo root:

    python backend/detection/v2/predict.py

Reads data/processed/{train,test}_merchant_day.csv and clean_test_template.csv.
Writes, **without touching the original implementation's outputs**:

    outputs/v2/anomalies.csv         one row per scored merchant-day (train + test)
    outputs/v2/y_pred_anomalies.csv  the submission, exactly the template's keys/order

Model, in one sentence: for each merchant-day, test how improbable that day is
against the merchant's own past behaviour under an explicit statistical model
per signal, and alert when any one of those tests is further into its tail than
a calibrated false-alert budget allows.

Calibration uses **region A only** (2026-09-01 .. 2026-10-16). The model is not
refitted afterwards, so the configuration measured in
docs/rebuild_evaluation_report.md is exactly the configuration that ships
(docs/evaluation_protocol.md rule R4).

What this file does NOT do: read any label for fitting, calibration or
thresholding; read the test period in aggregate; or refer to any merchant,
category or date.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import business_rules as B
import calibration as C
import detectors as D
import narrative as E
import references as R
import supplementary as S

ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = ROOT / "outputs" / "v2"

#: End of the calibration region (inclusive). Everything at or before this date
#: is region A; the labelled development window follows it.
CALIBRATION_END = "2026-10-16"

#: Columns that carry ground truth, held out of the scoring path entirely.
#: Named here, in the one module that is allowed to know about them, so the
#: reference and detector modules never mention them at all.
LABEL_COLUMNS = ("is_anomaly", "anomaly_type")

CRITICALITY_BANDS = [(98.0, "critical"), (95.0, "high"), (80.0, "medium"), (55.0, "low")]
CRITICALITY_NONE = "none"

ANOMALIES_COLUMNS = [
    "merchant_id", "date", "split", "anomaly_score", "is_anomaly", "criticality",
    "monitoring_state", "signal", "anomaly_type", "indicator", "observed_value",
    "reference_value", "reference_method", "deviation_pct", "contributing_factors",
    "explanation", "if_raw_score", "if_tail_ratio",
    # mandatory business rule, reported separately from the statistical signals
    "contactless_limit_exceeded", "contactless_max_amount", "contactless_rule_state",
    # how this row came to be flagged, so a consumer never has to guess
    "is_anomaly_statistical", "detection_source",
]


#: A mandated-limit breach is never reported as "none", whatever its
#: statistical score, and never below this band. Its score is a statistical
#: quantity that the rule deliberately does not inflate, so without a floor a
#: flagged compliance breach could be published as un-triageable.
RULE_CRITICALITY_FLOOR = "medium"


def criticality_band(score, monitoring_state, rule_violation=0):
    if rule_violation:
        for floor, label in CRITICALITY_BANDS:
            if score >= floor:
                return label
        return RULE_CRITICALITY_FLOOR
    if monitoring_state == "not_monitored":
        return CRITICALITY_NONE
    for floor, label in CRITICALITY_BANDS:
        if score >= floor:
            return label
    return CRITICALITY_NONE


def prepare(train_md=None, test_md=None):
    """
    Build references and detector statistics for both splits, calibrate on
    region A, and return (train_scored, test_scored, thresholds, dispersion).

    Exposed separately from main() so the evaluation script and the tests use
    the exact same pipeline the submission is produced from.
    """
    if train_md is None or test_md is None:
        train_md, test_md, _ = R.load_merchant_day()

    # Label-shaped columns are removed before anything else touches the data.
    #
    # build_references concatenates the two splits onto one continuous calendar,
    # which used to carry the training frame's `is_anomaly` and `anomaly_type`
    # into the *test* reference as columns of 711 NaNs. Nothing read them, but
    # they are a standing hazard: an all-NaN column shaped exactly like the
    # ground truth, present in the prediction path, which collided on a later
    # merge and produced `_x`/`_y` suffixed columns instead of an error.
    #
    # Stripping them here rather than inside references.py keeps that module
    # free of the label names entirely -- which is what
    # test_detector_modules_never_read_labels checks -- and means the scoring
    # path provably cannot see a label, because the columns do not exist in it.
    # They are reattached to the training frame at the end, after every score is
    # final, solely so the evaluation script can measure against them.
    held_back = [column for column in LABEL_COLUMNS if column in train_md.columns]
    labels = train_md[["merchant_id", "date"] + held_back] if held_back else None
    train_features = train_md.drop(columns=held_back)
    test_features = test_md.drop(columns=[c for c in LABEL_COLUMNS if c in test_md.columns])

    train_ref, test_ref = R.build_references(train_features, test_features)

    # Mandatory business rules are evaluated from the transaction files, which
    # the merchant-day files cannot express: they carry a contactless *count*,
    # not an amount. Attached before scoring so calibration.apply_scores can
    # inject the flag after its suppression gates.
    train_tx, test_tx = B.load_transactions()
    train_ref = B.attach(train_ref, train_tx)
    test_ref = B.attach(test_ref, test_tx)

    calibration_mask = pd.to_datetime(train_ref["date"]) <= CALIBRATION_END
    dispersion = R.pooled_dispersion(train_ref[calibration_mask])

    # Weekday factors are a fitted parameter, so they come from the calibration
    # region only and are then frozen -- exactly as the dispersion estimate and
    # all five thresholds already are. Region A precedes both the development
    # and test periods in full, so applying the frozen factors there uses only
    # information that existed beforehand. They read no labels, and region A
    # contains no positive label in any case.
    factors = R.weekday_factors(train_ref[calibration_mask])
    train_ref = R.apply_weekday_factors(train_ref, factors)
    test_ref = R.apply_weekday_factors(test_ref, factors)

    train_stats = D.compute_detector_statistics(train_ref, dispersion)
    test_stats = D.compute_detector_statistics(test_ref, dispersion)

    calibration_rows = train_stats[calibration_mask.to_numpy()]
    thresholds = C.fit_thresholds(calibration_rows)

    train_scored = C.apply_scores(train_stats, thresholds)
    test_scored = C.apply_scores(test_stats, thresholds)

    model, medians, reference_quantile = S.fit(calibration_rows, C.ALERT_BUDGET)
    train_scored = S.add_supplementary_columns(train_scored, model, medians, reference_quantile)
    test_scored = S.add_supplementary_columns(test_scored, model, medians, reference_quantile)

    # Every score above is now final. Reattaching the held-back labels to the
    # training frame cannot influence them; it only lets the evaluation script
    # measure against the ground truth. The test frame never gets them back:
    # it has no labels, and a column of NaNs pretending otherwise is exactly
    # the hazard this removed.
    if labels is not None:
        before = len(train_scored)
        train_scored = train_scored.merge(labels, on=["merchant_id", "date"],
                                          how="left", validate="one_to_one")
        assert len(train_scored) == before, "reattaching labels changed the row count"

    return train_scored, test_scored, thresholds, dispersion


#: Values of the `detection_source` column.
SOURCE_NONE = ""
SOURCE_STATISTICAL = "statistical"
SOURCE_BUSINESS_RULE = "business_rule"
SOURCE_BOTH = "statistical+business_rule"


def detection_source(row):
    """
    Why this row is flagged, kept explicit so no consumer has to infer it.

    A statistical alert and a mandated-limit breach are different kinds of
    claim: the first is a probabilistic statement about the merchant's own
    behaviour, the second a matter of fact about a transaction. Anything
    measuring detection quality must count only `statistical`.
    """
    statistical = bool(row["is_anomaly_statistical"])
    rule = bool(row.get("contactless_limit_exceeded", 0))
    if statistical and rule:
        return SOURCE_BOTH
    if statistical:
        return SOURCE_STATISTICAL
    if rule:
        return SOURCE_BUSINESS_RULE
    return SOURCE_NONE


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
            "criticality": criticality_band(float(row["anomaly_score"]),
                                            row["monitoring_state"],
                                            int(row["contactless_limit_exceeded"])),
            "monitoring_state": row["monitoring_state"],
            "signal": E.SIGNAL_OF_DETECTOR.get(detector, ""),
            "anomaly_type": E.anomaly_type_for(row, detector),
            "if_raw_score": row["if_raw_score"],
            "if_tail_ratio": row["if_tail_ratio"],
            "is_anomaly_statistical": int(row["is_anomaly_statistical"]),
            "detection_source": detection_source(row),
            "contactless_limit_exceeded": int(row["contactless_limit_exceeded"]),
            "contactless_max_amount": row["contactless_max_amount"],
            "contactless_rule_state": row["contactless_rule_state"],
            **evidence,
        })
    return pd.DataFrame(rows, columns=ANOMALIES_COLUMNS)


def verify_submission(pred, template):
    """
    Refuse to write an invalid submission. Same contract as the original
    (specification section 8 / contracts.md section 3), plus an explicit check
    that the template's row *order* is preserved, not merely its key set.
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
    if pred_keys != template_keys:
        errors.append("prediction rows are not in the template's original order")
    if pred[["merchant_id", "date", "is_anomaly", "anomaly_score"]].isna().any().any():
        errors.append("null values found in required columns")
    if not pred["is_anomaly"].isin([0, 1]).all():
        errors.append("is_anomaly must be 0 or 1")
    if not pd.api.types.is_numeric_dtype(pred["anomaly_score"]):
        errors.append("anomaly_score is not numeric")
    if not pred["anomaly_score"].between(0, 100).all():
        errors.append("anomaly_score outside 0-100")

    if errors:
        raise ValueError("y_pred_anomalies.csv failed verification: " + "; ".join(errors))


def main():
    train_md, test_md, template = R.load_merchant_day()
    train_scored, test_scored, thresholds, dispersion = prepare(train_md, test_md)

    print(f"Calibration region: 2026-09-01 .. {CALIBRATION_END} "
          f"({int((pd.to_datetime(train_scored['date']) <= CALIBRATION_END).sum())} merchant-days)")
    print(f"Measured count dispersion (variance/mean): {dispersion:.4f}")
    print(f"Alert budget alpha = {C.ALERT_BUDGET}")
    print(C.threshold_report(thresholds))
    print()

    train_anomalies = build_anomalies_table(train_scored, "train")
    test_anomalies = build_anomalies_table(test_scored, "test")
    all_anomalies = pd.concat([train_anomalies, test_anomalies], ignore_index=True)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_anomalies.to_csv(OUT_DIR / "anomalies.csv", index=False)

    submission = template[["merchant_id", "date"]].merge(
        test_anomalies[["merchant_id", "date", "is_anomaly", "anomaly_score"]],
        on=["merchant_id", "date"], how="left", validate="one_to_one")
    verify_submission(submission, template)
    submission.to_csv(OUT_DIR / "y_pred_anomalies.csv", index=False)

    print(f"outputs/v2/anomalies.csv: {len(all_anomalies)} rows "
          f"({len(train_anomalies)} train, {len(test_anomalies)} test)")
    print(f"outputs/v2/y_pred_anomalies.csv: {len(submission)} rows, "
          f"{int(submission['is_anomaly'].sum())} flagged "
          f"({100 * submission['is_anomaly'].mean():.1f}% of test rows)")
    print("Monitoring states (test period):")
    for state, n in test_anomalies["monitoring_state"].value_counts().items():
        print(f"  {state}: {n}")
    print("Verification passed: row count, key set, row order, nulls, types and score range.")


if __name__ == "__main__":
    main()
