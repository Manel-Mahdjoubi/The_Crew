"""
V1 -- the original hybrid detector, kept as the BASELINE / rejected alternative.

Until the statistical detector (backend/detection/predict.py) replaced it, this
file was predict.py and produced outputs/anomalies.csv. It is kept so the new
model can always be compared with it by the same code on the same data
(specification section 9, D2: "chosen approach compared with at least one
tried/rejected alternative"). Run from the repository root:

    python backend/detection/v1_predict.py

It scores everything in memory and prints a summary. It WRITES NOTHING: the
pipeline's outputs belong to predict.py, and this baseline must never overwrite
them. Use `score_all()` to obtain its tables in code.

Why it was replaced (measured on the same data and windows): its drop score is
capped well below its alert threshold, so it found 1 of 11 labelled drop days;
its Isolation Forest score is a percentile rank, so about 5% of ordinary days
reach the threshold by construction (84 training flags, none on a labelled
anomaly, twice as often for large merchants); and its threshold was chosen on
the same labelled window it reports metrics on.

Original model description (chosen and justified in docs/model_evaluation.md and
docs/decision_log.md, from the chronological validation in evaluate.py):
hybrid score = max(statistical baseline rule score, normalized Isolation
Forest score). The baseline drives the four required, interpretable signals
(S1-S4); the Isolation Forest adds the catch-all S5 for atypical
combinations no single rule catches. A supervised classifier (Approach C)
was tried and rejected -- see evaluate.py for why.

FINAL_THRESHOLD = 95 was chosen from the validation run: at this threshold
the hybrid scores precision=0.947, recall=0.581, F1=0.720 on the 2026-10-17
to 2026-10-24 validation window (31 labelled anomalies; figures re-run after
the D-030 amount rule, previously 0.857 / 0.581 / 0.692), comfortably above
the specification's 0.40 precision floor (section 8), favouring precision
per decision D-004. This is NOT a calibrated probability.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline as B
import explanations as E
import features as F
import isolation_forest as IF

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs"

FINAL_THRESHOLD = 95.0

CRITICALITY_BANDS = [
    (98.0, "critical"),
    (95.0, "high"),
    (80.0, "medium"),
    (55.0, "low"),
]
CRITICALITY_NONE = "none"

ANOMALY_TYPE_BY_SIGNAL = {
    "S1": "DROP_VOLUME",
    "S3": "SPIKE_DECLINED",
    "S4": "INTERRUPTION",
    "S5": "ATYPICAL_PATTERN",
}

ANOMALIES_COLUMNS = [
    "merchant_id", "date", "split", "anomaly_score", "is_anomaly", "criticality",
    "signal", "anomaly_type", "indicator", "observed_value", "reference_value",
    "reference_method", "deviation_pct", "contributing_factors", "explanation",
]


def criticality_band(score):
    for floor, label in CRITICALITY_BANDS:
        if score >= floor:
            return label
    return CRITICALITY_NONE


def amount_dominant_signal2(row):
    count_z, amount_z = row["det_count_zscore"], row["det_amount_zscore_28d"]
    count_z = count_z if count_z == count_z else float("-inf")   # NaN-safe
    amount_z = amount_z if amount_z == amount_z else float("-inf")
    return amount_z > count_z


def score_split(df, if_model, if_medians, if_reference_raw):
    """Baseline + Isolation Forest scores for one split (train or test)."""
    scored = B.compute_baseline_scores(df)
    raw = IF.raw_scores(if_model, if_medians, df)
    scored["if_score_normalized"] = IF.normalize_scores(raw, if_reference_raw)
    scored["anomaly_score"] = np.maximum(scored["baseline_rule_score"], scored["if_score_normalized"])
    scored["is_anomaly"] = (scored["anomaly_score"] >= FINAL_THRESHOLD).astype(int)
    return scored


def assign_signal_and_type(row):
    if not row["is_anomaly"]:
        return "", "NORMAL"
    signal = B.dominant_signal(row)
    if not signal:
        signal = "S5"  # flagged only by the multivariate Isolation Forest comparison
    if signal == "S2":
        anomaly_type = "SPIKE_AMOUNT" if amount_dominant_signal2(row) else "ATYPICAL_SURGE"
    else:
        anomaly_type = ANOMALY_TYPE_BY_SIGNAL[signal]
    return signal, anomaly_type


def build_anomalies_table(scored, split_name):
    rows = []
    for _, row in scored.iterrows():
        signal, anomaly_type = assign_signal_and_type(row)
        evidence = E.build_explanation(row, signal)
        criticality = criticality_band(row["anomaly_score"])
        rows.append({
            "merchant_id": row["merchant_id"],
            "date": row["date"],
            "split": split_name,
            "anomaly_score": round(float(row["anomaly_score"]), 4),
            "is_anomaly": int(row["is_anomaly"]),
            "criticality": criticality,
            "signal": signal,
            "anomaly_type": anomaly_type,
            **evidence,
        })
    return pd.DataFrame(rows, columns=ANOMALIES_COLUMNS)


def verify_submission(pred, template):
    """
    Specification section 8 / contracts.md section 3: before writing,
    verify row count, missing/extra/duplicate keys, nulls and numeric scores.
    Raises instead of writing an invalid file.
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
    if pred[["merchant_id", "date", "is_anomaly", "anomaly_score"]].isna().any().any():
        errors.append("null values found in required columns")
    if not pred["is_anomaly"].isin([0, 1]).all():
        errors.append("is_anomaly must be 0 or 1")
    if not pd.api.types.is_numeric_dtype(pred["anomaly_score"]):
        errors.append("anomaly_score is not numeric")

    if errors:
        raise ValueError("y_pred_anomalies.csv failed verification: " + "; ".join(errors))


def score_all():
    """
    Run the V1 baseline exactly as it shipped and return
    (all_anomalies, submission) as DataFrames. Writes nothing.
    """
    train, test, template = F.load_merchant_day()
    train_f, test_f = F.add_detection_features(train, test)

    if_model, if_medians, if_fit_raw = IF.fit_isolation_forest(train_f, exclude_labelled_anomalies=True)

    train_scored = score_split(train_f, if_model, if_medians, if_fit_raw)
    test_scored = score_split(test_f, if_model, if_medians, if_fit_raw)

    train_anomalies = build_anomalies_table(train_scored, "train")
    test_anomalies = build_anomalies_table(test_scored, "test")
    all_anomalies = pd.concat([train_anomalies, test_anomalies], ignore_index=True)

    submission = template[["merchant_id", "date"]].merge(
        test_anomalies[["merchant_id", "date", "is_anomaly", "anomaly_score"]],
        on=["merchant_id", "date"], how="left", validate="one_to_one")
    verify_submission(submission, template)
    return all_anomalies, submission


def main():
    all_anomalies, submission = score_all()
    print(f"V1 baseline (in memory, nothing written): {len(all_anomalies)} scored rows")
    print(f"  test period: {len(submission)} rows, {int(submission['is_anomaly'].sum())} flagged "
          f"({100 * submission['is_anomaly'].mean():.1f}% of test rows)")


if __name__ == "__main__":
    main()
