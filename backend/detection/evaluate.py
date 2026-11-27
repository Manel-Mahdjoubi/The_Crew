"""
Reproducible evaluation of the production detector against the V1 baseline.
Run from the repository root:

    python backend/detection/evaluate.py

Writes docs/model_evaluation.md (nothing else) and prints the same report.
The report is generated entirely from code and the committed data/processed/
files: rerunning this script must reproduce it byte for byte
(backend/tests/test_detection_evaluation.py checks that).

WINDOWS (derived, never typed in as dates here):

    region A      training days <= predict.CALIBRATION_END. Contains no
                  positive label. The production detector fits everything it
                  fits here (dispersion, weekday factors, thresholds, forest),
                  WITHOUT reading a label.
    labelled      training days after CALIBRATION_END: the only labelled
    window        positives in the data. Used ONLY to measure, here.
    test period   the 711 template merchant-days. No labels exist: described,
                  never scored for accuracy.

Both models are measured by the same functions on the same rows. Labels are
read in this file only, and only to compute metrics after every score is final.

THERE IS NO GENUINE LABELLED HOLD-OUT. The labelled window is the only labelled
data; V1's alert threshold (95) was chosen on it, and the production detector's
development inspected it. Its figures are development evidence, not a
generalization estimate -- the report says so in its first section.
"""

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibration as C  # noqa: E402
import detectors as D  # noqa: E402
import features as F  # noqa: E402
import isolation_forest as IF  # noqa: E402
import narrative as N  # noqa: E402
import predict as P  # noqa: E402
import reference_levels as R  # noqa: E402
import supervised as SUP  # noqa: E402
import v1_predict as V1  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"
REPORT = ROOT / "docs" / "model_evaluation.md"
KEYS = ["merchant_id", "date"]
TYPES = ["DROP_VOLUME", "INTERRUPTION", "SPIKE_DECLINED", "SPIKE_AMOUNT", "ATYPICAL_SURGE"]

#: Specification section 8: held-out episode precision below this caps the score.
PRECISION_FLOOR = 0.40
#: Sensitivity only (never used to choose the shipped value, which is C.ALERT_BUDGET).
SENSITIVITY_BUDGETS = (0.0025, 0.005, 0.01)
#: Score cut-offs for the precision-recall table (reporting only; the alert score is fixed at 95).
PR_THRESHOLDS = (50.0, 60.0, 70.0, 80.0, 90.0, 95.0, 97.5, 99.0)
#: The validation labels (spec: "validation splits over clean_train_labels.csv").
LABELS_FILE = "clean_train_labels.csv"
#: The rejected contactless rule, re-measured here so the report can show why.
CONTACTLESS_CHANNEL = "Contactless / NFC"
CONTACTLESS_LIMIT = 2500.0


# ---------------------------------------------------------------------------
# metric functions -- the single implementation used for every model
# ---------------------------------------------------------------------------

def wilson(successes, total, z=1.96):
    """95% Wilson score interval for a proportion; (nan, nan) when total is 0."""
    if total == 0:
        return float("nan"), float("nan")
    p = successes / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return max(0.0, centre - half), min(1.0, centre + half)


def confusion(y_true, flag):
    y_true, flag = np.asarray(y_true).astype(int), np.asarray(flag).astype(int)
    tp = int(((y_true == 1) & (flag == 1)).sum())
    fp = int(((y_true == 0) & (flag == 1)).sum())
    fn = int(((y_true == 1) & (flag == 0)).sum())
    tn = int(((y_true == 0) & (flag == 0)).sum())
    precision = tp / (tp + fp) if tp + fp else float("nan")
    recall = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * precision * recall / (precision + recall) if tp else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall,
            "f1": f1, "fpr": fp / (fp + tn) if fp + tn else float("nan"),
            "fnr": fn / (fn + tp) if fn + tp else float("nan")}


def episodes(frame, column):
    """Runs of consecutive calendar days with `column` == 1, per merchant: [(merchant, {dates})]."""
    out = []
    flagged = frame[frame[column] == 1].sort_values(KEYS)
    for merchant, group in flagged.groupby("merchant_id", sort=True):
        days = sorted(pd.to_datetime(group["date"]))
        run = [days[0]]
        for day in days[1:]:
            if (day - run[-1]).days == 1:
                run.append(day)
            else:
                out.append((merchant, {d.strftime("%Y-%m-%d") for d in run}))
                run = [day]
        out.append((merchant, {d.strftime("%Y-%m-%d") for d in run}))
    return out


def episode_metrics(frame, flag_column, label_column="label"):
    """
    Episode precision: share of predicted episodes that touch a labelled positive day.
    Episode recall: share of labelled episodes with at least one flagged day.
    """
    positives = set(zip(frame.loc[frame[label_column] == 1, "merchant_id"],
                        frame.loc[frame[label_column] == 1, "date"]))
    flagged = set(zip(frame.loc[frame[flag_column] == 1, "merchant_id"],
                      frame.loc[frame[flag_column] == 1, "date"]))
    predicted, labelled = episodes(frame, flag_column), episodes(frame, label_column)
    hit_pred = sum(any((m, d) in positives for d in days) for m, days in predicted)
    hit_true = sum(any((m, d) in flagged for d in days) for m, days in labelled)
    return {"predicted": len(predicted), "predicted_hit": hit_pred,
            "labelled": len(labelled), "labelled_found": hit_true}


def ratio(numerator, denominator):
    return numerator / denominator if denominator else float("nan")


def evaluate_window(frame, flag_column="flag", score_column="score"):
    """Every labelled-window metric for one model. `frame` holds label, label_type, flag, score."""
    result = confusion(frame["label"], frame[flag_column])
    result["ap"] = float(average_precision_score(frame["label"], frame[score_column]))
    result["precision_ci"] = wilson(result["tp"], result["tp"] + result["fp"])
    result["recall_ci"] = wilson(result["tp"], result["tp"] + result["fn"])
    ep = episode_metrics(frame, flag_column)
    result["episodes"] = ep
    result["episode_precision"] = ratio(ep["predicted_hit"], ep["predicted"])
    result["episode_precision_ci"] = wilson(ep["predicted_hit"], ep["predicted"])
    result["episode_recall_ci"] = wilson(ep["labelled_found"], ep["labelled"])
    positives = frame[frame["label"] == 1]
    result["by_type"] = {t: (int(positives.loc[positives["label_type"] == t, flag_column].sum()),
                             int((positives["label_type"] == t).sum())) for t in TYPES}
    result["errors"] = {
        "fn": frame[(frame["label"] == 1) & (frame[flag_column] == 0)],
        "fp": frame[(frame["label"] == 0) & (frame[flag_column] == 1)],
    }
    return result


# ---------------------------------------------------------------------------
# scoring each model (no label is read by any scoring code in this section,
# except V1's own documented exclusion of labelled days from its forest fit)
# ---------------------------------------------------------------------------

def load_labels():
    """
    The validation labels: data/processed/clean_train_labels.csv (the cleaned copy of the official
    y_train_labels.csv). The merchant-day file carries the same two columns; they must agree exactly,
    or the evaluation stops rather than measure against the wrong labels.
    """
    columns = KEYS + ["is_anomaly", "anomaly_type"]
    labels = pd.read_csv(PROCESSED / LABELS_FILE, dtype={"merchant_id": str, "date": str}, usecols=columns)
    copy = pd.read_csv(PROCESSED / "train_merchant_day.csv", dtype={"merchant_id": str, "date": str},
                       usecols=columns)
    joined = labels.merge(copy, on=KEYS, how="outer", suffixes=("", "_md"), indicator=True)
    if (joined["_merge"] != "both").any() or not (
            (joined["is_anomaly"] == joined["is_anomaly_md"]).all()
            and (joined["anomaly_type"] == joined["anomaly_type_md"]).all()):
        raise ValueError(f"{LABELS_FILE} and train_merchant_day.csv disagree on the labels")
    return labels.rename(columns={"is_anomaly": "label", "anomaly_type": "label_type"})


def precision_recall_table(window, thresholds=None):
    """Precision and recall of one model at several score cut-offs (ranking view; nothing is chosen from it)."""
    rows = []
    for cut in thresholds or PR_THRESHOLDS:
        rows.append((cut, confusion(window["label"], (window["score"] >= cut).astype(int))))
    return rows


def blind_spot_facts(labels, train_md, test_md, production, in_window):
    """
    Facts about what the labelled window contains, compared with the test period, for the section
    "What this evaluation cannot tell you". Computed from the data and the cited holiday calendar.
    """
    is_holiday = P.load_holiday_calendar()
    window = labels[in_window(labels)]
    positives = window[window["label"] == 1]
    history = train_md.set_index(KEYS)["history_days"]
    window_short = int(sum(history.get((m, d), 0) < R.MIN_OWN_DAYS
                           for m, d in zip(window["merchant_id"], window["date"])))
    test_flags = production[(production["split"] == "test") & (production["flag"] == 1)]
    same_day_same_type = test_flags.groupby(["date", "type"])["merchant_id"].nunique()
    largest = (same_day_same_type.idxmax(), int(same_day_same_type.max())) if len(same_day_same_type) else (None, 0)
    labelled_same = positives.groupby(["date", "label_type"])["merchant_id"].nunique()
    return {
        "window_days": int(window["date"].nunique()),
        "history_days": int(labels["date"].nunique()),
        "window_holidays": sorted(d for d in window["date"].unique() if is_holiday(d)),
        "test_holidays": sorted(d for d in test_md["date"].unique() if is_holiday(d)),
        "window_short_history_rows": window_short,
        "test_only_merchants": sorted(set(test_md["merchant_id"]) - set(labels["merchant_id"])),
        "labelled_episodes": int(positives["merchant_id"].nunique()),
        "labelled_max_same_day_same_type": int(labelled_same.max()) if len(labelled_same) else 0,
        "test_largest_same_day_same_type": largest,
    }


def production_frame(train, test):
    """The production detector's decisions as one frame (train + test)."""
    columns = KEYS + ["anomaly_score", "is_anomaly_pred", "dominant_detector", "monitoring_state",
                      "if_tail_ratio", "transaction_count", "has_activity"]
    frame = pd.concat([train[columns].assign(split="train"), test[columns].assign(split="test")],
                      ignore_index=True)
    frame["type"] = [N.anomaly_type_for(row, row["dominant_detector"] if row["is_anomaly_pred"] else "")
                     for row in frame.to_dict("records")]
    return frame.rename(columns={"anomaly_score": "score", "is_anomaly_pred": "flag"})


def score_v1(forest_fit="shipped"):
    """
    V1 hybrid. "shipped": the forest fit on every training day not labelled
    anomalous, exactly as V1 shipped (its labelled-window metrics are therefore
    partly in-sample). "region_a": the forest fit on region A only, the
    protocol of V1's own evaluation report.
    """
    train, test, _ = F.load_merchant_day()
    train_f, test_f = F.add_detection_features(train, test)
    fit_rows = train_f if forest_fit == "shipped" else train_f[train_f["date"] <= P.CALIBRATION_END]
    model, medians, reference = IF.fit_isolation_forest(fit_rows, exclude_labelled_anomalies=True)
    parts = []
    for frame, split in ((train_f, "train"), (test_f, "test")):
        scored = V1.score_split(frame, model, medians, reference)
        types = [V1.assign_signal_and_type(row)[1] for _, row in scored.iterrows()]
        parts.append(pd.DataFrame({
            "merchant_id": scored["merchant_id"], "date": scored["date"], "split": split,
            "score": scored["anomaly_score"].astype(float), "flag": scored["is_anomaly"].astype(int),
            "type": types, "baseline_score": scored["baseline_rule_score"].astype(float),
            "forest_score": scored["if_score_normalized"].astype(float),
            "transaction_count": scored["transaction_count"],
        }))
    return pd.concat(parts, ignore_index=True)


def contactless_days():
    """Merchant-days with a contactless transaction above the rejected 2,500 limit."""
    days = set()
    for split in ("train", "test"):
        tx = pd.read_csv(PROCESSED / f"clean_{split}_transactions.csv", dtype={"merchant_id": str, "date": str},
                         usecols=KEYS + ["payment_channel", "amount"])
        hit = tx[(tx["payment_channel"] == CONTACTLESS_CHANNEL) & (tx["amount"] > CONTACTLESS_LIMIT)]
        days |= set(zip(hit["merchant_id"], hit["date"]))
    return days


def random_forest_check():
    """The supervised alternative (D-015): can it be fitted chronologically at all?"""
    train, test, _ = F.load_merchant_day()
    train_f, _ = F.add_detection_features(train, test)
    region_a = train_f[train_f["date"] <= P.CALIBRATION_END]
    positives = int(region_a["is_anomaly"].sum())
    model, _ = SUP.fit_random_forest(region_a)
    classes = sorted(int(c) for c in model.classes_)
    if classes == [0]:
        outcome = ("the classifier fits but learns a single class (normal) and can never score a day "
                   "as anomalous")
    else:
        outcome = f"the classifier learns classes {classes}"
    return positives, len(region_a), outcome


def perturbation_flips(base_test_flags, train_md, test_md, delta):
    """How many test flags change when every test day has `delta` more transactions."""
    tampered = test_md.copy()
    count = (tampered["transaction_count"] + delta).clip(lower=0)
    tampered["transaction_count"] = count
    tampered["declined_count"] = np.minimum(tampered["declined_count"], count)
    tampered["has_activity"] = (count > 0).astype(int)
    _, test, _, _ = P.prepare(train_md.copy(), tampered)
    return int((test["is_anomaly_pred"].to_numpy() != base_test_flags).sum())


def budget_sensitivity(train, labels, in_window, in_region_a):
    """Labelled-window metrics under other alert budgets. Reported, never used to choose."""
    rows = []
    calibration = train[in_region_a(train)]
    for budget in SENSITIVITY_BUDGETS:
        rescored = C.apply_scores(train, C.fit_thresholds(calibration, budget))
        frame = rescored[KEYS + ["is_anomaly_pred"]].merge(labels, on=KEYS)
        result = confusion(frame.loc[in_window(frame), "label"], frame.loc[in_window(frame), "is_anomaly_pred"])
        rows.append((budget, result, float(rescored.loc[in_region_a(rescored), "is_anomaly_pred"].mean())))
    return rows


def describe_test_period(test_rows, test_md):
    """What a model did on the unlabelled test period. Counts only; no correctness claim."""
    is_holiday = P.load_holiday_calendar()
    flagged = test_rows[test_rows["flag"] == 1]
    history = test_md.set_index(KEYS)["history_days"]
    short = [history.get((m, d), 0) < R.MIN_OWN_DAYS for m, d in zip(flagged["merchant_id"], flagged["date"])]
    per_day = flagged["date"].value_counts()
    top = int(per_day.max()) if len(per_day) else 0
    return {
        "flags": len(flagged), "rate": len(flagged) / len(test_rows),
        "by_type": {t: int(c) for t, c in sorted(flagged["type"].value_counts().items())},
        "holiday_flags": int(sum(bool(is_holiday(d)) for d in flagged["date"])),
        "short_history_flags": int(sum(short)),
        "merchants": int(flagged["merchant_id"].nunique()),
        "episodes": len(episodes(test_rows, "flag")),
        "busiest_days": (sorted(d for d, c in per_day.items() if c == top), top),
    }


# ---------------------------------------------------------------------------
# the whole evaluation, as data
# ---------------------------------------------------------------------------

def run_evaluation():
    labels = load_labels()
    train_md, test_md, _ = R.load_merchant_day()
    last_labelled_day = labels["date"].max()

    def in_window(frame):
        return (frame["date"] > P.CALIBRATION_END) & (frame["date"] <= last_labelled_day)

    def in_region_a(frame):
        return frame["date"] <= P.CALIBRATION_END

    train, test, thresholds, dispersion = P.prepare(train_md.copy(), test_md.copy())
    production = production_frame(train, test)
    models = {"V1 hybrid (as shipped)": score_v1("shipped"),
              "V1 hybrid (forest fit on region A)": score_v1("region_a"),
              "Production statistical detector": production}

    def window_frame(frame):
        merged = frame[frame["split"] == "train"].merge(labels, on=KEYS, validate="one_to_one")
        return merged[in_window(merged)].copy()

    def summarise(frame):
        train_rows = frame[frame["split"] == "train"]
        return {"window": evaluate_window(window_frame(frame)),
                "region_a_rate": float(train_rows.loc[in_region_a(train_rows), "flag"].mean()),
                "region_a_rows": int(in_region_a(train_rows).sum()),
                "test": describe_test_period(frame[frame["split"] == "test"], test_md)}

    results = {name: summarise(frame) for name, frame in models.items()}

    # Rejected alternatives, measured by exactly the same functions.
    forest_alerts = production.assign(flag=((production["flag"] == 1)
                                            | ((production["if_tail_ratio"] >= 1.0)
                                               & (production["monitoring_state"] == "monitored"))).astype(int))
    rule_days = contactless_days()
    with_rule = production.assign(flag=((production["flag"] == 1)
                                        | pd.Series([k in rule_days for k in zip(production["merchant_id"],
                                                                                  production["date"])],
                                                    index=production.index)).astype(int))
    v1 = models["V1 hybrid (forest fit on region A)"]
    alternatives = {
        "Production + Isolation Forest allowed to alert": forest_alerts,
        "Production + contactless 2,500 rule in the decision": with_rule,
        "V1 statistical rules only (score >= 95)": v1.assign(
            flag=(v1["baseline_score"] >= V1.FINAL_THRESHOLD).astype(int), score=v1["baseline_score"]),
        "V1 Isolation Forest only (score >= 95)": v1.assign(
            flag=(v1["forest_score"] >= V1.FINAL_THRESHOLD).astype(int), score=v1["forest_score"]),
    }
    alternatives = {name: summarise(frame) for name, frame in alternatives.items()}

    return {
        "windows": {"region_a": (labels["date"].min(), P.CALIBRATION_END),
                    "labelled": (labels.loc[in_window(labels), "date"].min(), last_labelled_day),
                    "test": (test_md["date"].min(), test_md["date"].max()),
                    "region_a_positives": int(labels.loc[in_region_a(labels), "label"].sum()),
                    "labelled_positives": int(labels.loc[in_window(labels), "label"].sum()),
                    "labelled_rows": int(in_window(labels).sum()),
                    "test_rows": len(test_md)},
        "thresholds": thresholds, "dispersion": dispersion,
        "holiday_factors": {d: float(f) for d, f in
                            test.loc[test["is_public_holiday"] == 1].groupby("date")["holiday_factor"].first().items()},
        "results": results, "alternatives": alternatives,
        "sensitivity": budget_sensitivity(train, labels, in_window, in_region_a),
        "pr_table": precision_recall_table(window_frame(production)),
        "blind_spots": blind_spot_facts(labels, train_md, test_md, production, in_window),
        "random_forest": random_forest_check(),
        "perturbation": {delta: perturbation_flips(test["is_anomaly_pred"].to_numpy(), train_md, test_md, delta)
                         for delta in (-1, 1)},
    }


# ---------------------------------------------------------------------------
# the report
# ---------------------------------------------------------------------------

def _p(value, digits=3):
    return "n/a" if value is None or (isinstance(value, float) and math.isnan(value)) else f"{value:.{digits}f}"


def _ci(interval):
    low, high = interval
    return "n/a" if math.isnan(low) else f"[{low:.2f}, {high:.2f}]"


def _row(label, values):
    return f"| {label} | " + " | ".join(values) + " |"


def render_report(ev):
    w = ev["windows"]
    names = list(ev["results"])
    v1_name, new_name = names[0], names[-1]
    new, v1 = ev["results"][new_name]["window"], ev["results"][v1_name]["window"]
    head = "|---|" + "---|" * len(names)
    lines = [
        "# Model evaluation",
        "",
        "Generated by `backend/detection/evaluate.py` from the committed `data/processed/` files. "
        "Do not edit by hand: rerun `python backend/detection/evaluate.py`. Decision: D-039.",
        "",
        "## 1. Read this first: there is no labelled hold-out",
        "",
        f"All {w['labelled_positives']} labelled anomalies in the data fall in one window "
        f"({w['labelled'][0]} to {w['labelled'][1]}: {w['labelled_rows']} merchant-days, "
        f"{new['episodes']['labelled']} episodes). That window is the only labelled data, so it cannot be "
        "both a development set and an independent test:",
        "",
        "- V1's alert threshold (95) was chosen on it (D-014).",
        "- The production detector fits nothing on it and reads no label, but its development "
        "(branches `feature/model` and `feature/model-improvements`) inspected it.",
        "",
        "Every figure in section 3 is therefore **development evidence, not a generalization estimate**. "
        "With so few independent episodes the uncertainty is large: the 95% Wilson intervals below are wide, "
        "and the day-level ones are still too narrow, because the days of one episode are not independent. "
        "The test period has no labels at all, so section 5 only describes what each model did.",
        "",
        "## 2. Windows and method",
        "",
        "| Window | Dates | Merchant-days | Labelled anomalies | Used for |",
        "|---|---|---|---|---|",
        f"| Region A (calibration) | {w['region_a'][0]} to {w['region_a'][1]} | "
        f"{ev['results'][new_name]['region_a_rows']} | {w['region_a_positives']} | "
        "fitting the production detector (dispersion, weekday factors, thresholds, forest); no label read |",
        f"| Labelled window (evaluation) | {w['labelled'][0]} to {w['labelled'][1]} | {w['labelled_rows']} | "
        f"{w['labelled_positives']} | measuring both models; nothing fitted |",
        f"| Test period | {w['test'][0]} to {w['test'][1]} | {w['test_rows']} | none exist | description only |",
        "",
        f"Labels: `data/processed/{LABELS_FILE}` (the cleaned copy of the official `y_train_labels.csv`; the "
        "script stops if the merchant-day file's copy of the labels ever differs). The split is chronological, "
        "never random: everything is fitted on the earlier window and measured on the later one. There is a "
        f"single evaluation split because every labelled anomaly falls in one {ev['blind_spots']['window_days']}-day "
        "window; any earlier split "
        "would contain no positive label to measure against, and a random split would let later days inform "
        "earlier ones.",
        "",
        "Both models are scored by the same functions in this script, on the same rows. An episode is a run of "
        "consecutive flagged (or labelled) days of one merchant; a predicted episode counts as correct if it "
        f"touches a labelled anomalous day. The specification caps the score when held-out *episode* precision "
        f"is below {PRECISION_FLOOR:.2f}.",
        "",
        "V1 is shown twice: as it shipped (its forest was fit on every training day not labelled anomalous, so "
        "its labelled-window figures are partly in-sample) and with the forest fit on region A only (the "
        "protocol of V1's own report). Both use V1's threshold of 95.",
        "",
        "## 3. Labelled window: V1 versus the production detector",
        "",
        _row("Metric", names),
        head,
    ]
    metric_rows = [
        ("TP / FP / FN / TN", lambda r: f"{r['tp']} / {r['fp']} / {r['fn']} / {r['tn']}"),
        ("Precision [95% CI]", lambda r: f"{_p(r['precision'])} {_ci(r['precision_ci'])}"),
        ("Recall [95% CI]", lambda r: f"{_p(r['recall'])} {_ci(r['recall_ci'])}"),
        ("F1", lambda r: _p(r["f1"])),
        ("False-positive rate", lambda r: _p(r["fpr"], 4)),
        ("False-negative rate", lambda r: _p(r["fnr"])),
        ("Average precision (ranking by score)", lambda r: _p(r["ap"])),
        ("Episode precision [95% CI]",
         lambda r: f"{r['episodes']['predicted_hit']}/{r['episodes']['predicted']} = "
                   f"{_p(r['episode_precision'])} {_ci(r['episode_precision_ci'])}"),
        ("Episode recall [95% CI]",
         lambda r: f"{r['episodes']['labelled_found']}/{r['episodes']['labelled']} {_ci(r['episode_recall_ci'])}"),
    ]
    for label, fmt in metric_rows:
        lines.append(_row(label, [fmt(ev["results"][n]["window"]) for n in names]))
    lines.append(_row("Region A alert rate (upper bound on false alerts)",
                      [f"{100 * ev['results'][n]['region_a_rate']:.2f}%" for n in names]))
    lines += ["", "Recall by labelled type:", "", _row("Type", names), head]
    for t in TYPES:
        lines.append(_row(t, ["{}/{}".format(*ev["results"][n]["window"]["by_type"][t]) for n in names]))

    lines += [
        "",
        "**The trade-off, stated plainly.** Against V1 as shipped, the production detector raises recall from "
        f"{_p(v1['recall'])} to {_p(new['recall'])} and drop-day recall from "
        f"{v1['by_type']['DROP_VOLUME'][0]}/{v1['by_type']['DROP_VOLUME'][1]} to "
        f"{new['by_type']['DROP_VOLUME'][0]}/{new['by_type']['DROP_VOLUME'][1]}, while day precision falls from "
        f"{_p(v1['precision'])} to {_p(new['precision'])} and episode precision from "
        f"{_p(v1['episode_precision'])} to {_p(new['episode_precision'])}. This is accepted because a missed "
        "outage is the costlier error for an operations team (V1 missed most of two drop episodes), because the "
        "production detector's alert level is set on a period with no labels instead of on the window it is "
        f"measured on, and because episode precision stays above the specification's {PRECISION_FLOOR:.2f} "
        "floor. With this sample the precision difference is not statistically clear: the intervals overlap.",
        "",
        "Precision-recall ranking of the production detector's score on the labelled window (the same days, "
        "flagged at different score cut-offs; for transparency only: the alert level is fixed at 95 and is not "
        "chosen from this table). Above 95 the score is compressed, so cut-offs there separate few days.",
        "",
        "| Score cut-off | TP / FP / FN | Precision | Recall | F1 | False-positive rate |",
        "|---|---|---|---|---|---|",
        *[f"| {cut:g}{' (alert level)' if cut == C.ALERT_SCORE else ''} | {r['tp']} / {r['fp']} / {r['fn']} | "
          f"{_p(r['precision'])} | {_p(r['recall'])} | {_p(r['f1'])} | {_p(r['fpr'], 4)} |"
          for cut, r in ev["pr_table"]],
        "",
        "Labelled-window errors of the production detector:",
        "",
        "| Kind | Merchant | Date | Labelled type | Model type | Transactions | Score |",
        "|---|---|---|---|---|---|---|",
    ]
    for kind, word in (("fn", "missed"), ("fp", "false alert")):
        for _, r in new["errors"][kind].sort_values(KEYS).iterrows():
            lines.append(f"| {word} | {r['merchant_id']} | {r['date']} | {r['label_type']} | {r['type']} | "
                         f"{int(r['transaction_count'])} | {r['score']:.1f} |")

    lines += [
        "",
        "## 4. How the production detector decides (D-039)",
        "",
        "For each merchant-day, each test asks how improbable the day is against the merchant's own last 28 days "
        f"(strictly before the day). A row is `monitored` once the merchant has at least {R.MIN_OWN_DAYS} days "
        "of its own history; before that it is scored against its category for context but never flagged.",
        "",
        "| Test | Statistic | Threshold | Source |",
        "|---|---|---|---|",
    ]
    described = {
        "S1_drop": ("S1 drop", "negative-binomial lower tail of the count, single day and 3-day window, -log10 p"),
        "S2_surge": ("S2 surge", "negative-binomial upper tail of the count, -log10 p"),
        "S2_amount": ("S2 amount", f"robust z of log(median amount); only with >= {D.MIN_AMOUNT_TRANSACTIONS} "
                                   "transactions"),
        "S3_declined": ("S3 declines", "Beta-Binomial upper tail of declined / transactions, -log10 p"),
        "S4_interruption": ("S4 interruption", "P(zero transactions given the normal level), -log10 p"),
    }
    for name in D.DETECTOR_NAMES:
        value, source = ev["thresholds"][name]
        lines.append(f"| {described[name][0]} | {described[name][1]} | {value:.3f} | `{source}` |")
    holiday = "; ".join(f"{d}: x {f:.3f}" for d, f in sorted(ev["holiday_factors"].items())) or "none in the data"
    lines += [
        "",
        f"- Alert budget alpha = {C.ALERT_BUDGET} **per test**: each threshold is the (1 - alpha) quantile of that "
        "test's statistic on region A's monitored rows. The tests rarely overlap, so the combined region-A alert "
        f"rate is {100 * ev['results'][new_name]['region_a_rate']:.2f}%, not {100 * C.ALERT_BUDGET:.1f}%.",
        "- S4: region A has no zero-activity day to calibrate on, so its threshold is a declared p = 0.001. No "
        "false-alert rate can be claimed for it.",
        f"- Count dispersion (variance / mean) measured on region A: {ev['dispersion']:.4f}.",
        "- Expected volume = own 28-day median x a pooled weekday factor (fitted on region A) x a public-holiday "
        f"factor from the cited calendar (D-033): same-day network ratio, never above 1. Observed: {holiday}. "
        "A real outage on a holiday would be partly absorbed by that factor.",
        "- The Isolation Forest is computed but informational only: it never raises an alert and is not part of "
        "`anomaly_score`.",
        "- Score: each statistic is rescaled so its threshold lands on 95; `anomaly_score` is the largest. It is "
        "not a probability.",
        "- Inputs: the D-030 merchant-day files (negative amounts already converted to positive).",
        "",
        "Sensitivity to the alert budget (for transparency only; the shipped value is not chosen from it):",
        "",
        "| Alpha per test | TP / FP / FN | Precision | Recall | F1 | Region A alert rate |",
        "|---|---|---|---|---|---|",
    ]
    for budget, r, rate in ev["sensitivity"]:
        marker = " (shipped)" if budget == C.ALERT_BUDGET else ""
        lines.append(f"| {budget}{marker} | {r['tp']} / {r['fp']} / {r['fn']} | {_p(r['precision'])} | "
                     f"{_p(r['recall'])} | {_p(r['f1'])} | {100 * rate:.2f}% |")

    desc = {n: ev["results"][n]["test"] for n in names}
    lines += ["", "## 5. Test period (no labels: description only)", "", _row("", names), head]
    for label, key in (("Flagged merchant-days", "flags"), ("Merchants flagged", "merchants"),
                       ("Flagged episodes", "episodes"), ("Flags on cited public holidays", "holiday_flags"),
                       (f"Flags on merchant-days with < {R.MIN_OWN_DAYS} days of history", "short_history_flags")):
        lines.append(_row(label, [str(desc[n][key]) for n in names]))
    lines.append(_row("Share of test rows flagged", [f"{100 * desc[n]['rate']:.1f}%" for n in names]))
    lines.append(_row("Flags by type", [", ".join(f"{t} {c}" for t, c in desc[n]["by_type"].items())
                                        for n in names]))
    lines.append(_row("Busiest day(s)", [f"{', '.join(desc[n]['busiest_days'][0])} ({desc[n]['busiest_days'][1]})"
                                         for n in names]))
    lines += [
        "",
        f"Stability of the production detector: adding one transaction to every test day changes "
        f"{ev['perturbation'][1]} of {w['test_rows']} flags; removing one changes {ev['perturbation'][-1]}. "
        "Many alerts sit close to their boundary, as expected with about 13 transactions a day.",
        "",
        "## 6. Rejected alternatives",
        "",
        "Measured with the same functions on the same windows.",
        "",
        "| Alternative | TP / FP / FN | Precision | Recall | F1 | Episode precision | Region A rate | Test flags |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, a in ev["alternatives"].items():
        r, ep = a["window"], a["window"]["episodes"]
        lines.append(f"| {name} | {r['tp']} / {r['fp']} / {r['fn']} | {_p(r['precision'])} | {_p(r['recall'])} | "
                     f"{_p(r['f1'])} | {ep['predicted_hit']}/{ep['predicted']} | {100 * a['region_a_rate']:.2f}% | "
                     f"{a['test']['flags']} |")
    positives, rows_a, outcome = ev["random_forest"]
    lines += [
        "",
        "- **V1 hybrid (the replaced model):** its drop score is capped below its alert threshold, so it misses "
        "most drop days; its forest score is a percentile rank, so about 5% of ordinary days reach 95 by "
        "construction; its threshold was chosen on the evaluation window. Kept as the baseline in "
        "`backend/detection/v1_predict.py`.",
        "- **Isolation Forest allowed to alert:** adds false alerts and no detection on the labelled window.",
        f"- **Contactless {CONTACTLESS_LIMIT:,.0f} rule:** not in the specification; most contactless transactions "
        "exceed it, so it flags about half of all merchant-days. Recorded as an open question for SATIM (D-039).",
        f"- **Supervised Random Forest (D-015):** region A holds {positives} positive labels in {rows_a} rows: "
        f"{outcome}. A supervised model trained only on earlier days has nothing to learn from on this data. "
        "(D-015 says it \"cannot be fit\"; with the installed scikit-learn it fits without error but is "
        "degenerate, which leads to the same conclusion.)",
        "",
        *blind_spot_section(ev, new),
        "## 8. Limitations",
        "",
        "- No labelled hold-out (section 1): one window, few episodes, overlapping intervals.",
        "- Region A contains unlabelled real events, so its alert rate is an upper bound on false alerts.",
        "- The S4 threshold is declared, not measured; the per-test budgets add up.",
        "- The pooled weekday factor fits some merchants poorly; only one public holiday is in the data.",
        "- A network-wide event (for example a channel-wide decline day) gives one alert per merchant; grouping "
        "them is E4's job (`outputs/incidents.csv`).",
        "- Unseen anomaly types cannot be evaluated without new labels; holidays, new merchants, gradual drift and "
        "multi-merchant outages are covered in section 7.",
    ]
    return "\n".join(lines) + "\n"


def blind_spot_section(ev, production_window):
    """Section 7: what supervised evaluation on the training labels cannot establish for the test period."""
    b = ev["blind_spots"]
    low, high = production_window["episode_precision_ci"]
    test_holidays = ", ".join(b["test_holidays"]) or "none"
    window_holidays = ", ".join(b["window_holidays"]) or "none"
    test_only = ", ".join(b["test_only_merchants"]) or "none"
    (event_day, event_type), event_merchants = (b["test_largest_same_day_same_type"][0] or (None, None),
                                                b["test_largest_same_day_same_type"][1])
    floor_side = "below" if low < PRECISION_FLOOR else "above"
    return [
        "## 7. What this evaluation cannot tell you",
        "",
        f"Supervised evaluation on `{LABELS_FILE}` measures only the situations present in the labelled window. "
        "It cannot establish how the detector performs on these test-period situations:",
        "",
        f"- **Public holidays.** The labelled window contains "
        + (f"the cited public holiday(s) {window_holidays}" if b["window_holidays"] else "no cited public holiday")
        + f"; the test period contains {test_holidays}. The holiday adjustment is therefore "
        "untested against labels, and a real outage on a holiday could be partly absorbed by it.",
        f"- **New merchants.** {b['window_short_history_rows']} labelled-window merchant-days have fewer than "
        f"{R.MIN_OWN_DAYS} days of history, so the new-merchant rule is never exercised by a label; merchant(s) "
        f"seen only in the test period: {test_only}.",
        f"- **Gradual drift.** The labelled window covers {b['window_days']} consecutive days at the end of "
        f"{b['history_days']} days of history. A slow change over weeks cannot appear in it, and a 28-day "
        "reference can follow a slow drift instead of flagging it.",
        f"- **Multi-merchant systemic outages.** The labelled anomalies are {b['labelled_episodes']} single-merchant "
        f"episodes; at most {b['labelled_max_same_day_same_type']} merchant(s) share a labelled anomaly type on the "
        "same day, so no labelled event affects many merchants at once. In the test "
        + (f"period the detector flags {event_merchants} merchants with the same type ({event_type}) on {event_day}; "
           if event_day else "period no such cluster is flagged; ")
        + "how well such events are detected is not measured by any label.",
        "",
        f"**Held-out test condition.** No test-period ground truth exists in this repository (the test files are "
        f"the empty submission template and our own predictions), so episode precision on the held-out test set "
        f"(the specification caps the score below {PRECISION_FLOOR:.2f}) cannot be computed here. It will be "
        "known only from the organisers' scoring, and their episode definition may differ from ours. The "
        f"labelled-window episode precision ({_p(production_window['episode_precision'])}, 95% interval "
        f"[{low:.2f}, {high:.2f}]) is not a substitute; its lower bound is {floor_side} {PRECISION_FLOOR:.2f}.",
        "",
    ]


def main():
    try:
        report = render_report(run_evaluation())
    except Exception as exc:  # entry-script rule: write nothing on failure
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    print(f"Wrote {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
