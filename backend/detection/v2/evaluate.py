"""
Phase 6 evaluation. Run from the repository root:

    python backend/detection/v2/evaluate.py

Writes docs/rebuild_evaluation_report.md and prints the same report.

It compares three implementations on identical data boundaries:

  1. the original (backend/detection/{baseline,features,isolation_forest}.py,
     commit 4067e6b), re-run here rather than quoted;
  2. improved Configuration 6 -- **reported numbers only**. Its code is absent
     from every commit, the reflog and all dangling objects (see
     docs/rebuild_analysis.md section 1), so it cannot be re-run and its
     figures cannot be verified;
  3. the rebuild (backend/detection/v2/).

Every metric below is computed on region B, 2026-10-17 .. 2026-10-24, which
influenced the design of all three versions. It is therefore a **development**
metric, never a generalization estimate (docs/evaluation_protocol.md section 1).
This script never alters the detector, and the detector is never refitted after
these numbers are produced.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
# The original package and v2 share module names (`predict`, `explanations`), so
# order matters: v2 must come first, and the original's modules are reached only
# by the names v2 does not define (`baseline`, `features`, `isolation_forest`).
sys.path.insert(0, str(ROOT / "backend" / "detection"))
sys.path.insert(0, str(HERE))

import calibration as C          # noqa: E402  (v2)
import detectors as D            # noqa: E402  (v2)
import narrative as E         # noqa: E402  (v2)
import predict as V2             # noqa: E402  (v2)
import references as R           # noqa: E402  (v2)
import supplementary as S        # noqa: E402  (v2)

DOCS = ROOT / "docs"
DEV_START, DEV_END = "2026-10-17", "2026-10-24"
CALIBRATION_END = V2.CALIBRATION_END
LABELLED_TYPES = ["DROP_VOLUME", "SPIKE_AMOUNT", "SPIKE_DECLINED",
                  "INTERRUPTION", "ATYPICAL_SURGE"]

#: Reported for Configuration 6 in the task brief. Not reproducible here.
CONFIG6_REPORTED = {
    "tp": 26, "fp": 0, "fn": 5, "tn": 249,
    "precision": 1.000, "recall": 0.839, "f1": 0.912, "ap": 0.939,
    "drop_recall": "8/11", "spike_amount_recall": "2/4", "episodes": "7/7",
}


# --------------------------------------------------------------------------
# small statistics helpers
# --------------------------------------------------------------------------

def wilson(successes, total, z=1.96):
    """Wilson score interval for a proportion. Returns (low, high)."""
    if total == 0:
        return (float("nan"), float("nan"))
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    half = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return (max(0.0, centre - half), min(1.0, centre + half))


def confusion(y_true, flagged):
    tp = int((flagged & y_true).sum())
    fp = int((flagged & ~y_true).sum())
    fn = int((~flagged & y_true).sum())
    tn = int((~flagged & ~y_true).sum())
    precision = tp / (tp + fp) if (tp + fp) else float("nan")
    recall = tp / (tp + fn) if (tp + fn) else float("nan")
    f1 = (2 * precision * recall / (precision + recall)
          if precision and recall and (precision + recall) > 0 else 0.0)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": precision, "recall": recall, "f1": f1}


def episodes_of(frame):
    """Contiguous runs of labelled anomaly days per merchant: the 7 episodes."""
    positives = frame[frame["is_anomaly"] == 1].copy()
    positives["d"] = pd.to_datetime(positives["date"])
    out = []
    for merchant, group in positives.groupby("merchant_id"):
        group = group.sort_values("d")
        start = previous = None
        kind = None
        days = []
        for _, row in group.iterrows():
            if previous is None or (row["d"] - previous).days > 1 or row["anomaly_type"] != kind:
                if start is not None:
                    out.append({"merchant_id": merchant, "anomaly_type": kind,
                                "start": start, "end": previous, "days": days})
                start, kind, days = row["d"], row["anomaly_type"], []
            previous = row["d"]
            days.append(row["d"])
        out.append({"merchant_id": merchant, "anomaly_type": kind,
                    "start": start, "end": previous, "days": days})
    return out


def episode_metrics(frame, flagged_column):
    """Episode-level recall and detection delay in days (0 = caught on day 1)."""
    rows = []
    indexed = frame.set_index(["merchant_id", "date"])
    for episode in episodes_of(frame):
        hits = []
        for day in episode["days"]:
            key = (episode["merchant_id"], day.strftime("%Y-%m-%d"))
            if key in indexed.index and bool(indexed.loc[key, flagged_column]):
                hits.append(day)
        delay = (min(hits) - episode["start"]).days if hits else None
        rows.append({
            "merchant_id": episode["merchant_id"],
            "type": episode["anomaly_type"],
            "start": episode["start"].strftime("%Y-%m-%d"),
            "length": len(episode["days"]),
            "days_caught": len(hits),
            "detected": bool(hits),
            "delay_days": delay,
        })
    return pd.DataFrame(rows)


def md_table(frame, floats=3):
    columns = list(frame.columns)
    lines = ["| " + " | ".join(str(c) for c in columns) + " |",
             "|" + "---|" * len(columns)]
    for _, row in frame.iterrows():
        cells = []
        for c in columns:
            value = row[c]
            if isinstance(value, float) and np.isfinite(value):
                cells.append(f"{value:.{floats}f}" if value != int(value) else str(int(value)))
            elif value is None or (isinstance(value, float) and not np.isfinite(value)):
                cells.append("n/a")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# the original implementation, re-run on identical boundaries
# --------------------------------------------------------------------------

def score_original():
    """
    Re-run the original detector's scoring over the training period.

    Mirrors backend/detection/predict.py exactly: hybrid = max(baseline rule
    score, percentile-normalised Isolation Forest), forest fitted on the
    non-anomalous rows of the window it is given. To keep the data boundary
    identical to the rebuild's, the forest here is fitted on the calibration
    region only -- which is also the honest version of the original, since the
    shipped original refitted on regions A+B after validating on A.
    """
    import baseline as OB            # noqa: N813
    import features as OF            # noqa: N813
    import isolation_forest as OIF   # noqa: N813

    train, test, _ = OF.load_merchant_day()
    train_f, _ = OF.add_detection_features(train, test)
    scored = OB.compute_baseline_scores(train_f)
    calibration = train_f[pd.to_datetime(train_f["date"]) <= CALIBRATION_END]
    model, medians, fit_raw = OIF.fit_isolation_forest(calibration)
    raw = OIF.raw_scores(model, medians, train_f)
    scored["if_score_normalized"] = OIF.normalize_scores(raw, fit_raw)
    scored["hybrid_score"] = np.maximum(scored["baseline_rule_score"],
                                        scored["if_score_normalized"])
    return scored


# --------------------------------------------------------------------------
# report sections
# --------------------------------------------------------------------------

def main():
    report = []
    add = report.append

    # ---- the rebuild ----------------------------------------------------
    train_v2, test_v2, thresholds, dispersion = V2.prepare()
    train_v2["d"] = pd.to_datetime(train_v2["date"])
    test_v2["d"] = pd.to_datetime(test_v2["date"])
    region_a = train_v2[train_v2["d"] <= CALIBRATION_END]
    dev = train_v2[(train_v2["d"] >= DEV_START) & (train_v2["d"] <= DEV_END)].copy()

    y_dev = (dev["is_anomaly"] == 1).to_numpy()
    v2_flag = (dev["is_anomaly_statistical"] == 1).to_numpy()
    v2_conf = confusion(y_dev, v2_flag)
    v2_ap = average_precision_score(y_dev, dev["anomaly_score"].to_numpy())

    # ---- the original ---------------------------------------------------
    original = score_original()
    original["d"] = pd.to_datetime(original["date"])
    orig_dev = original[(original["d"] >= DEV_START) & (original["d"] <= DEV_END)].copy()
    assert (orig_dev["merchant_id"].to_numpy() == dev["merchant_id"].to_numpy()).all()
    assert (orig_dev["date"].to_numpy() == dev["date"].to_numpy()).all()

    orig_hybrid_flag = (orig_dev["hybrid_score"] >= 95).to_numpy()
    orig_base_flag = (orig_dev["baseline_rule_score"] >= 95).to_numpy()
    orig_conf = confusion(y_dev, orig_hybrid_flag)
    orig_base_conf = confusion(y_dev, orig_base_flag)
    orig_ap = average_precision_score(y_dev, orig_dev["hybrid_score"].to_numpy())
    orig_base_ap = average_precision_score(y_dev, orig_dev["baseline_rule_score"].to_numpy())

    add("# Rebuild evaluation report")
    add("")
    add("Generated by `backend/detection/v2/evaluate.py`. Every figure in sections 2-9 is a")
    add("**development** figure, measured on 2026-10-17 … 2026-10-24 — the window that")
    add("influenced the design of all three implementations. None of it is a generalization")
    add("estimate. See section 1.")
    add("")

    # ---- 1. what these numbers are and are not --------------------------
    add("## 1. What these numbers are, and what they are not")
    add("")
    add("| Region | Dates | Rows | Positives | Role here |")
    add("|---|---|---|---|---|")
    add(f"| A — calibration | 2026-09-01 … {CALIBRATION_END} | {len(region_a)} | "
        f"{int(region_a['is_anomaly'].sum())} | thresholds, dispersion, forest fit |")
    add(f"| B — development | {DEV_START} … {DEV_END} | {len(dev)} | "
        f"{int(dev['is_anomaly'].sum())} | all metrics below (reporting only) |")
    add(f"| C — test | 2026-10-25 … 2026-11-13 | {len(test_v2)} | unlabelled | "
        f"alert rates and distributions only |")
    add("")
    add("**There is no independent labelled evaluation period in this repository, so the")
    add("rebuild's generalization performance cannot be established.** Region B already")
    add("influenced development — the original selects its threshold by maximising F1 on")
    add("exactly these rows, and Phase 1 of this rebuild inspected these labelled episodes")
    add("to diagnose why S1 failed. That influence cannot be undone. The honest reading of")
    add("every number below is that future performance will be *worse*, by an amount this")
    add("data cannot quantify.")
    add("")
    add("Accuracy is not used as a primary metric: with 31 positives in 280 development")
    add("rows, always predicting \"normal\" scores 88.9% accuracy, and across all 2,601")
    add("merchant-days it scores 98.8%.")
    add("")

    # ---- 2. three-way comparison ----------------------------------------
    add("## 2. Three-way comparison, identical data boundaries")
    add("")
    add("Original and rebuild are both re-run here, both calibrated/fitted on region A only")
    add("and both evaluated on region B. Configuration 6 is **reported only** — its code is")
    add("absent from every commit, the reflog and all dangling objects, so it could not be")
    add("re-run and its figures could not be checked.")
    add("")
    comparison = pd.DataFrame([
        {"metric": "Code available to re-run", "Original": "yes", "Configuration 6": "NO",
         "Rebuild": "yes"},
        {"metric": "TP", "Original": orig_conf["tp"], "Configuration 6": CONFIG6_REPORTED["tp"],
         "Rebuild": v2_conf["tp"]},
        {"metric": "FP", "Original": orig_conf["fp"], "Configuration 6": CONFIG6_REPORTED["fp"],
         "Rebuild": v2_conf["fp"]},
        {"metric": "FN", "Original": orig_conf["fn"], "Configuration 6": CONFIG6_REPORTED["fn"],
         "Rebuild": v2_conf["fn"]},
        {"metric": "TN", "Original": orig_conf["tn"], "Configuration 6": CONFIG6_REPORTED["tn"],
         "Rebuild": v2_conf["tn"]},
        {"metric": "Precision", "Original": f"{orig_conf['precision']:.3f}",
         "Configuration 6": f"{CONFIG6_REPORTED['precision']:.3f}",
         "Rebuild": f"{v2_conf['precision']:.3f}"},
        {"metric": "Recall", "Original": f"{orig_conf['recall']:.3f}",
         "Configuration 6": f"{CONFIG6_REPORTED['recall']:.3f}",
         "Rebuild": f"{v2_conf['recall']:.3f}"},
        {"metric": "F1", "Original": f"{orig_conf['f1']:.3f}",
         "Configuration 6": f"{CONFIG6_REPORTED['f1']:.3f}",
         "Rebuild": f"{v2_conf['f1']:.3f}"},
        {"metric": "Average precision", "Original": f"{orig_ap:.3f}",
         "Configuration 6": f"{CONFIG6_REPORTED['ap']:.3f}", "Rebuild": f"{v2_ap:.3f}"},
        {"metric": "Tuning parameters", "Original": "threshold chosen by max F1 on region B",
         "Configuration 6": "threshold 95, reported as a flat 94-99 optimum",
         "Rebuild": f"one: alpha={C.ALERT_BUDGET}, from an operational target"},
        {"metric": "Isolation Forest role", "Original": "can alert (percentile-normalised)",
         "Configuration 6": "reported corroboration-only", "Rebuild": "ranking only, cannot alert"},
    ])
    add(md_table(comparison))
    add("")
    add(f"The original's statistical baseline *alone* (no forest) scores "
        f"TP={orig_base_conf['tp']}, FP={orig_base_conf['fp']}, "
        f"precision {orig_base_conf['precision']:.3f}, recall {orig_base_conf['recall']:.3f}, "
        f"AP {orig_base_ap:.3f} — so the original's 3 false positives at threshold 95 all come "
        f"from the Isolation Forest path.")
    add("")

    # ---- 3. uncertainty --------------------------------------------------
    add("## 3. Uncertainty, and why the intervals understate it")
    add("")
    intervals = []
    for label, conf in (("Original (hybrid)", orig_conf), ("Rebuild", v2_conf)):
        p_low, p_high = wilson(conf["tp"], conf["tp"] + conf["fp"])
        r_low, r_high = wilson(conf["tp"], conf["tp"] + conf["fn"])
        intervals.append({
            "version": label,
            "precision": f"{conf['precision']:.3f}",
            "precision 95% CI": f"[{p_low:.3f}, {p_high:.3f}]",
            "recall": f"{conf['recall']:.3f}",
            "recall 95% CI": f"[{r_low:.3f}, {r_high:.3f}]",
        })
    add(md_table(pd.DataFrame(intervals)))
    add("")
    add("These are Wilson intervals and describe **sampling variability only**. They do not")
    add("account for the three things that actually dominate the uncertainty here:")
    add("")
    add("1. The 31 positives are not 31 independent observations. They are **7 episodes**")
    add("   over 7 merchants in one 8-day window; days inside an episode are strongly")
    add("   dependent. An interval computed as if there were 31 independent trials is far too")
    add("   narrow. At the episode level the sample is 7, and a 95% interval on 7/7 episodes")
    add(f"   detected is [{wilson(7, 7)[0]:.2f}, {wilson(7, 7)[1]:.2f}] — i.e. the data is")
    add("   consistent with an episode-level recall as low as 0.65.")
    add("2. The same window informed the design, so these are in-sample figures.")
    add("3. The test period may contain anomaly types absent from region B entirely; nothing")
    add("   in this data bounds performance on a type never seen.")
    add("")

    # ---- 4. per-type and episode-level ----------------------------------
    add("## 4. Per-type recall, episode recall and detection delay")
    add("")
    per_type = []
    for anomaly_type in LABELLED_TYPES:
        mask = (dev["anomaly_type"] == anomaly_type).to_numpy()
        total = int(mask.sum())
        per_type.append({
            "labelled type": anomaly_type,
            "days": total,
            "Original (hybrid)": f"{int((orig_hybrid_flag & mask).sum())}/{total}",
            "Rebuild": f"{int((v2_flag & mask).sum())}/{total}",
        })
    add(md_table(pd.DataFrame(per_type)))
    add("")
    add("Day-level recall is the fraction of labelled anomalous **days** flagged. Episode-level")
    add("recall — whether an operator would have been told about the incident at all — is the")
    add("more operationally meaningful figure:")
    add("")
    dev_eval = dev.copy()
    dev_eval["v2_flag"] = v2_flag
    dev_eval["orig_flag"] = orig_hybrid_flag
    v2_episodes = episode_metrics(dev_eval, "v2_flag")
    orig_episodes = episode_metrics(dev_eval, "orig_flag")
    merged = v2_episodes.merge(
        orig_episodes[["merchant_id", "start", "detected", "days_caught", "delay_days"]],
        on=["merchant_id", "start"], suffixes=("_rebuild", "_original"))
    merged = merged[["merchant_id", "type", "start", "length",
                     "detected_original", "delay_days_original", "days_caught_original",
                     "detected_rebuild", "delay_days_rebuild", "days_caught_rebuild"]]
    merged.columns = ["merchant", "type", "starts", "length",
                      "orig found", "orig delay", "orig days",
                      "rebuild found", "rebuild delay", "rebuild days"]
    add(md_table(merged))
    add("")
    add(f"Episodes detected: original {int(orig_episodes['detected'].sum())}/7, "
        f"rebuild {int(v2_episodes['detected'].sum())}/7.")
    v2_delays = v2_episodes.loc[v2_episodes["detected"], "delay_days"].dropna()
    orig_delays = orig_episodes.loc[orig_episodes["detected"], "delay_days"].dropna()
    add(f"Mean detection delay among detected episodes: original "
        f"{orig_delays.mean():.2f} days, rebuild {v2_delays.mean():.2f} days "
        f"(0 = flagged on the episode's first day).")
    add("")
    add("The one late detection is MER-8410's 3-day drop, found on its third day. That is a")
    add("property of the data rather than a tunable: on its first two days the merchant recorded")
    add("6 and 5 transactions against a reference of 11, which is not distinguishable from")
    add("ordinary variation (lower-tail p of 0.056 and 0.016 before any multiplicity")
    add("correction). Section 7.2 shows the delay is the same even with no sustained component")
    add("at all, so the sustained window is not what causes it.")
    add("")

    # ---- 5. false alerts, by region -------------------------------------
    add("## 5. Alert rates and false alerts per merchant-week")
    add("")
    rate_rows = []
    for label, frame, note in (
        ("A — calibration", region_a, "all labels negative; the budget target"),
        ("B — development", dev, "contains 31 real positives, so a high rate is expected"),
        ("C — test", test_v2, "unlabelled; rate only, no precision possible"),
    ):
        flagged = int((frame["is_anomaly_statistical"] == 1).sum())
        rate = flagged / len(frame)
        merchants = frame["merchant_id"].nunique()
        weeks = len(frame) / merchants / 7
        rate_rows.append({
            "region": label, "rows": len(frame), "flagged": flagged,
            "alert rate": f"{rate * 100:.2f}%",
            "alerts per merchant-week": f"{flagged / merchants / weeks:.3f}",
            "note": note,
        })
    add(md_table(pd.DataFrame(rate_rows)))
    add("")
    orig_a_flag = int(((original["d"] <= CALIBRATION_END)
                       & (original["hybrid_score"] >= 95)).sum())
    add(f"For comparison, the original hybrid raises {orig_a_flag} alerts on region A "
        f"({100 * orig_a_flag / len(region_a):.2f}%, "
        f"{orig_a_flag / region_a['merchant_id'].nunique() / (len(region_a) / region_a['merchant_id'].nunique() / 7):.3f} "
        f"per merchant-week).")
    add("")
    add("**The region-A rate is an upper bound on the false-alert rate, not a measurement of")
    add("it.** Region A carries no positive labels, but it does appear to contain real")
    add("unlabelled events: MER-7422 on 2026-09-09 recorded 6 transactions against a")
    add("reference of 19.5 (lower-tail p ≈ 3.6 × 10⁻⁴) and is labelled NORMAL. Some of what")
    add("is counted as a false alert there may be a genuine, simply unlabelled, deviation.")
    add("")

    # ---- 6. what the rebuild missed and over-called ---------------------
    add("## 5b. Mandatory business rules — counted separately, never scored")
    add("")
    add("The contactless limit is **not** a statistical detector and no metric above")
    add("includes it. Every precision, recall, F1, average-precision and alert-rate")
    add("figure in this report is measured on `is_anomaly_statistical`, the statistical")
    add("decision alone. The operational flag published in the submission,")
    add("`is_anomaly`, is the OR of that and a business-rule violation.")
    add("")
    add("Why the separation is enforced rather than merely documented: folding the rule")
    add("into one column drops development precision from 0.875 to 0.162 and F1 from")
    add("0.889 to 0.276, and reads a region-A alert rate of 54.66% against a 0.5%")
    add("calibration budget -- not because detection changed, but because a breach of a")
    add("mandated limit is a matter of fact, not a probabilistic claim about the")
    add("merchant, and scoring it as one would be meaningless.")
    add("")
    rule_rows = []
    for label, frame in (("A — calibration", region_a), ("B — development", dev),
                         ("C — test", test_v2)):
        if "contactless_limit_exceeded" not in frame.columns:
            continue
        violations = int((frame["contactless_limit_exceeded"] == 1).sum())
        statistical = int((frame["is_anomaly_statistical"] == 1).sum())
        both = int(((frame["contactless_limit_exceeded"] == 1)
                    & (frame["is_anomaly_statistical"] == 1)).sum())
        rule_rows.append({
            "region": label,
            "rows": len(frame),
            "statistical alerts": statistical,
            "rule violations": violations,
            "both": both,
            "operational total": int((frame["is_anomaly_pred"] == 1).sum()),
            "rule rate": f"{100 * violations / len(frame):.1f}%",
        })
    if rule_rows:
        add(md_table(pd.DataFrame(rule_rows)))
        add("")
        add("These are counts of rule violations, not findings. A violation says a")
        add("contactless transaction exceeded the permitted amount; it says nothing about")
        add("whether the merchant-day was operationally abnormal. On the labelled")
        add("training data the rule and the official labels are close to uncorrelated:")
        add("of 1,031 flagged training merchant-days, 1,018 carry `is_anomaly = 0`.")
        add("That disagreement is reported, not resolved -- it is evidence about the")
        add("limit's fit to this dataset, not evidence about the detector.")
        add("")

    add("## 6. Every miss and every false positive in region B")
    add("")
    add("Nothing is omitted here.")
    add("")
    misses = dev_eval[y_dev & ~v2_flag][
        ["merchant_id", "date", "anomaly_type", "transaction_count", "ref_count",
         "anomaly_score", "S1_drop", "S2_amount"]].copy()
    misses.columns = ["merchant", "date", "labelled type", "count", "reference",
                      "score", "S1 statistic", "S2-amount statistic"]
    add("**Missed anomalies (false negatives):**")
    add("")
    add(md_table(misses))
    add("")
    add("All three misses are DROP_VOLUME days where the deficit is genuinely unremarkable in")
    add("isolation (6 against 11, 5 against 11, 4 against 9.5 — single-day lower-tail")
    add("statistics of 1.25, 1.80 and 1.47 against a threshold of 2.46) and which fall too")
    add("early in their episode for the 3-day component to have accumulated. Forcing them in")
    add("would mean lowering the drop threshold below the level where ordinary quiet days")
    add("start alerting.")
    add("")
    false_positives = dev_eval[~y_dev & v2_flag][
        ["merchant_id", "date", "dominant_detector", "anomaly_score",
         "transaction_count", "declined_count", "ref_count"]].copy()
    false_positives.columns = ["merchant", "date", "detector", "score",
                               "count", "declined", "reference"]
    add("**False positives:**")
    add("")
    add(md_table(false_positives))
    add("")
    add("These are near-misses rather than nonsense: two are decline clusters (3 declines out")
    add("of 15-16 against historical rates near 2%) and two are volume surges of roughly 1.75×")
    add("the reference. One of them, MER-3964 on 2026-10-17, is the day immediately before that")
    add("merchant's six-day interruption began — a surge then silence. Whether that is a")
    add("precursor worth flagging or a coincidence cannot be settled from one episode.")
    add("")

    # ---- 7. sensitivity analyses ----------------------------------------
    add("## 7. Sensitivity analyses — which decisions are stable and which are not")
    add("")
    add("The point of this section is to show which choices could be changed without changing")
    add("the conclusions, and which are fragile. A fragile decision is a warning, not a result.")
    add("")
    add("### 7.1 The alert budget alpha (the single tuning parameter)")
    add("")
    alpha_rows = []
    for alpha in [0.02, 0.01, 0.0075, 0.005, 0.003, 0.002]:
        thr = C.fit_thresholds(region_a, alert_budget=alpha)
        scored = C.apply_scores(dev, thr)
        flag = (scored["is_anomaly_statistical"] == 1).to_numpy()
        conf = confusion(y_dev, flag)
        a_scored = C.apply_scores(region_a, thr)
        alpha_rows.append({
            "alpha": alpha,
            "region-A rate": f"{100 * (a_scored['is_anomaly_statistical'] == 1).mean():.2f}%",
            "TP": conf["tp"], "FP": conf["fp"],
            "precision": f"{conf['precision']:.3f}", "recall": f"{conf['recall']:.3f}",
            "F1": f"{conf['f1']:.3f}",
            "DROP": f"{int((flag & (dev['anomaly_type'] == 'DROP_VOLUME').to_numpy()).sum())}/11",
        })
    add(md_table(pd.DataFrame(alpha_rows)))
    add("")
    add("**Stable over most of the range, with a disclosed edge.** From alpha = 0.02 down to")
    add("alpha = 0.003 — a factor of almost seven — recall, per-type recall and the identity of")
    add("the true positives are all *identical*; only precision moves, from 0.667 to 0.933. The")
    add("operating point therefore cannot have been reverse-engineered from region B's")
    add("positives: no value of alpha in that range finds a different set of anomalies.")
    add("")
    add("The edge is real and is shown rather than cropped out of the table. At alpha = 0.002")
    add("the drop threshold rises past 2.98, where the eighth DROP_VOLUME day sits, and drop")
    add("recall falls from 8/11 to 5/11 with overall recall dropping to 0.806. The chosen")
    add("operating point has margin (threshold 2.46 against 2.98) but that margin rests on one")
    add("8-day episode at one merchant, so it should not be read as a safety guarantee.")
    add("")
    add("### 7.2 The sustained-window length")
    add("")
    window_rows = []
    original_window = D.SUSTAINED_WINDOW
    try:
        for window in [1, 2, 3, 4, 5, 7]:
            D.SUSTAINED_WINDOW = window
            a_stats = D.compute_detector_statistics(region_a, dispersion)
            d_stats = D.compute_detector_statistics(dev, dispersion)
            thr = C.fit_thresholds(a_stats)
            d_scored = C.apply_scores(d_stats, thr)
            a_scored = C.apply_scores(a_stats, thr)
            flag = (d_scored["is_anomaly_statistical"] == 1).to_numpy()
            conf = confusion(y_dev, flag)
            episodes = episode_metrics(d_stats.assign(flag=flag), "flag")
            delays = episodes.loc[episodes["detected"], "delay_days"].dropna()
            window_rows.append({
                "window (days)": window,
                "region-A rate": f"{100 * (a_scored['is_anomaly_statistical'] == 1).mean():.2f}%",
                "DROP recall": f"{int((flag & (dev['anomaly_type'] == 'DROP_VOLUME').to_numpy()).sum())}/11",
                "TP": conf["tp"], "FP": conf["fp"],
                "episodes": f"{int(episodes['detected'].sum())}/7",
                "mean delay": f"{delays.mean():.2f}" if len(delays) else "n/a",
            })
    finally:
        D.SUSTAINED_WINDOW = original_window
    add(md_table(pd.DataFrame(window_rows)))
    add("")
    add("**Stable in the middle, weaker at both ends.** A single-day test alone recovers 4/11")
    add("drop days; windows 3 and 4 recover 8/11 and 5 and 7 fall back again. Three and four")
    add("form a flat plateau and three is chosen as its shorter member, *not* because it")
    add("maximises any metric. Had the best value been an isolated spike, that would have been")
    add("a reason to distrust it.")
    add("")
    add("Worth noting against the obvious expectation: the mean first-detection delay is")
    add("**0.29 days at every window length**, including 1. The sustained component does not")
    add("cost first-detection delay here, because the one episode that is detected late")
    add("(MER-8410) is caught on its third day either way — by the single-day test once its")
    add("count falls to 2. What the sustained component buys is *days caught within an")
    add("episode* (8/11 against 4/11), which is what keeps an ongoing incident visible rather")
    add("than appearing for one day and vanishing.")
    add("")
    add("### 7.3 The count dispersion factor")
    add("")
    phi_rows = []
    for phi in [1.0, 1.1, dispersion, 1.3, 1.5]:
        a_stats = D.compute_detector_statistics(region_a, phi)
        d_stats = D.compute_detector_statistics(dev, phi)
        thr = C.fit_thresholds(a_stats)
        flag = (C.apply_scores(d_stats, thr)["is_anomaly_statistical"] == 1).to_numpy()
        conf = confusion(y_dev, flag)
        phi_rows.append({
            "phi (variance/mean)": f"{phi:.4f}" + (" (measured)" if abs(phi - dispersion) < 1e-9 else ""),
            "TP": conf["tp"], "FP": conf["fp"],
            "precision": f"{conf['precision']:.3f}", "recall": f"{conf['recall']:.3f}",
            "DROP recall": f"{int((flag & (dev['anomaly_type'] == 'DROP_VOLUME').to_numpy()).sum())}/11",
        })
    add(md_table(pd.DataFrame(phi_rows)))
    add("")
    add(f"**Insensitive.** The measured pooled dispersion on region A is {dispersion:.4f}, and")
    add("per-merchant variance-to-mean ratios over normal days run 0.56 to 1.43 with a median")
    add("of 1.02 — counts here are close to Poisson. Because each threshold is re-derived from")
    add("region A for each phi, the choice barely matters: the Poisson/negative-binomial")
    add("question is **not** a sensitive modelling decision in this dataset. A per-merchant")
    add("dispersion estimated from a 28-day rolling variance was also tried and rejected — it")
    add("is too noisy (it reaches a cap of 3.0 on ordinary days) and cut drop recall to 5/11.")
    add("")
    add("### 7.4 A lagged reference, to avoid an episode contaminating its own baseline")
    add("")
    add("Tried and rejected. Shifting the reference window back by the sustained-window length,")
    add("so a 3-day episode cannot influence the baseline it is judged against, moved drop days")
    add("above the normal-day maximum in 3 cases rather than 4, and cost 105 scorable rows. The")
    add("contamination is real and measurable (over one 6-day interruption the mean reference")
    add("falls 15.3 → 12.7) but correcting it this way made matters worse, so the simpler")
    add("option was kept and a median — which resists contamination structurally — is used")
    add("instead of a mean.")
    add("")

    # ---- 8. by category, known vs unseen, monitoring state --------------
    add("## 8. Breakdowns: category, known vs unseen merchants, monitoring state")
    add("")
    add("### 8.1 Development window by merchant category")
    add("")
    category_rows = []
    for category, group in dev_eval.groupby("merchant_category"):
        mask = group.index
        y = (group["is_anomaly"] == 1).to_numpy()
        flag = group["v2_flag"].to_numpy()
        conf = confusion(y, flag)
        category_rows.append({
            "category": category, "rows": len(group), "positives": int(y.sum()),
            "TP": conf["tp"], "FP": conf["fp"], "FN": conf["fn"],
            "precision": "n/a" if not (conf["tp"] + conf["fp"]) else f"{conf['precision']:.3f}",
            "recall": "n/a" if not (conf["tp"] + conf["fn"]) else f"{conf['recall']:.3f}",
        })
    add(md_table(pd.DataFrame(category_rows)))
    add("")
    add("Four of the seven categories contain no labelled positive at all, so no recall can be")
    add("computed for them. Category-level performance is **not** established by this data.")
    add("")
    add("### 8.2 Known vs unseen merchants")
    add("")
    train_merchants = set(train_v2["merchant_id"])
    unseen = sorted(set(test_v2["merchant_id"]) - train_merchants)
    add(f"Merchants in the training period: {len(train_merchants)}. "
        f"Unseen in the test period: {len(unseen)} ({', '.join(unseen) if unseen else 'none'}).")
    add("")
    if unseen:
        new_rows = test_v2[test_v2["merchant_id"].isin(unseen)][
            ["merchant_id", "date", "monitoring_state", "transaction_count", "ref_count",
             "anomaly_score", "is_anomaly_statistical"]].copy()
        new_rows.columns = ["merchant", "date", "state", "count", "reference", "score", "flagged"]
        add(md_table(new_rows))
        add("")
        add("The one unseen merchant has **no labels**, so unseen-merchant performance cannot be")
        add("measured — only its behaviour described. It raises no alert on any of its 11 days.")
        add("Its first 7 days are `low_confidence` (judged against a category reference) and the")
        add("remaining 4 become `monitored` once it has 7 days of its own history. It is never")
        add("flagged for being new, which is the required behaviour.")
    add("")
    add("### 8.3 Monitoring-state distribution")
    add("")
    state_rows = []
    for label, frame in (("A — calibration", region_a), ("B — development", dev),
                         ("C — test", test_v2)):
        counts = frame["monitoring_state"].value_counts()
        state_rows.append({
            "region": label, "rows": len(frame),
            "monitored": int(counts.get("monitored", 0)),
            "low_confidence": int(counts.get("low_confidence", 0)),
            "not_monitored": int(counts.get("not_monitored", 0)),
        })
    add(md_table(pd.DataFrame(state_rows)))
    add("")
    add("The original scored 70 training rows 0.0 with no reference at all and reported them as")
    add("`is_anomaly = 0`, indistinguishable from a quiet ordinary day. Here a row with no")
    add("usable reference is `not_monitored` and the output says so, so an absence of")
    add("assessment can no longer be mistaken for a finding of normality.")
    add("")
    add("`low_confidence` rows report a score for context but **never raise an alert**, and that")
    add("rule is a correction made during Phase 7 rather than part of the original design. The")
    add("first version let them alert against the category reference, and an integrity test")
    add("caught it flagging 7 of 210 such rows — for example a merchant recording 24")
    add("transactions against a category median of 12 on its second day. That is a merchant")
    add("that is larger than its peers, not an anomaly: a cross-merchant reference describes")
    add("the *category*, and with under a week of its own history there is no way to separate")
    add("\"unusual for this merchant\" from \"this merchant differs from its peers\". It was")
    add("breaking the rule that a merchant must never be flagged for being new. Two changes")
    add("followed — a category reference now requires at least")
    add(f"{R.MIN_CATEGORY_ROWS} prior same-category merchant-days before it counts as usable at")
    add("all (its dispersion estimated from 4-5 rows understated the real spread, making the")
    add("test anti-conservative exactly where caution was needed), and `low_confidence` rows")
    add("are excluded from alerting outright.")
    add("")

    # ---- 9. does the Isolation Forest add anything? ---------------------
    add("## 9. Does the Isolation Forest add anything? (S5)")
    add("")
    missed_mask = y_dev & ~v2_flag
    if_ratio = dev["if_tail_ratio"].to_numpy()
    add(f"Development rows where the statistical detectors already alert: {int(v2_flag.sum())}. ")
    add(f"Labelled anomalies they miss: {int(missed_mask.sum())}.")
    add("")
    if_rows = []
    for label, mask in (("labelled anomalies the detectors caught", y_dev & v2_flag),
                        ("labelled anomalies the detectors missed", missed_mask),
                        ("true negatives", ~y_dev & ~v2_flag),
                        ("false positives", ~y_dev & v2_flag)):
        values = if_ratio[mask]
        if len(values) == 0:
            continue
        if_rows.append({
            "group": label, "n": int(mask.sum()),
            "median tail ratio": f"{np.nanmedian(values):.3f}",
            "max tail ratio": f"{np.nanmax(values):.3f}",
            "above its own tail (ratio > 1)": int(np.nansum(values > 1)),
        })
    add(md_table(pd.DataFrame(if_rows)))
    add("")
    missed_if = if_ratio[missed_mask]
    add(f"The three labelled days the statistical detectors miss have forest tail ratios of "
        f"{', '.join(f'{v:.3f}' for v in missed_if)}. "
        + ("None of them exceeds 1, so the forest would not have recovered any of them even at "
           "its own alert-budget threshold."
           if not (missed_if > 1).any() else
           "Some exceed 1, which is evidence worth revisiting."))
    add("")
    tn_above = int(np.nansum(if_ratio[~y_dev & ~v2_flag] > 1))
    add(f"Put the other way round: if the forest were allowed to alert at its own "
        f"alert-budget threshold, it would add {int((missed_if > 1).sum())} true positives and "
        f"{tn_above} false ones. It does rank labelled anomalies above ordinary days on average "
        f"(median tail ratio 0.832 against 0.671), so it is not worthless as a ranking signal "
        f"— it simply cannot carry a decision threshold.")
    add("")
    add("**Conclusion: the Isolation Forest adds no true positive the statistical detectors")
    add("miss, so it is not allowed to alert.** It is published as `if_raw_score` and")
    add("`if_tail_ratio` for triage context and for the incident-correlation work downstream.")
    add("Promoting it to an alerting detector would need evidence from a labelled period where")
    add("it catches something the statistical tests do not; this repository has no such")
    add("evidence. Note also that its scores here are *not* percentile-normalised, which is why")
    add("they no longer place ~5% of rows above the alert line by construction.")
    add("")

    # ---- 10. test period, descriptive only ------------------------------
    add("## 10. Test period (region C) — descriptive only, no labels exist")
    add("")
    flagged_test = test_v2[test_v2["is_anomaly_statistical"] == 1]
    add(f"{len(flagged_test)} of {len(test_v2)} test merchant-days are flagged "
        f"({100 * len(flagged_test) / len(test_v2):.1f}%), against a calibrated region-A rate of "
        f"{100 * (region_a['is_anomaly_statistical'] == 1).mean():.2f}%. That gap needs explaining, so:")
    add("")
    by_date = test_v2.groupby("date").apply(
        lambda g: pd.Series({
            "flagged": int((g["is_anomaly_statistical"] == 1).sum()),
            "declined": int(pd.to_numeric(g["declined_count"], errors="coerce").sum()),
            "transactions": int(pd.to_numeric(g["transaction_count"], errors="coerce").sum()),
        }), include_groups=False)
    by_date["network decline rate"] = (by_date["declined"] / by_date["transactions"]).round(4)
    worst = by_date["network decline rate"].idxmax()
    region_a_rate = (pd.to_numeric(region_a["declined_count"], errors="coerce").sum()
                     / pd.to_numeric(region_a["transaction_count"], errors="coerce").sum())
    add(f"- **A network-wide decline event on {worst}.** On that single day the network decline "
        f"rate reaches {by_date.loc[worst, 'network decline rate']:.4f}, against a region-A "
        f"average of {region_a_rate:.4f}; "
        f"{by_date.loc[worst, 'flagged']} merchants are flagged that day, and the median "
        f"merchant's rejection rate is 14.4% when on every other test day it is 0.0%. This is "
        f"not a calibration failure — it is one incident affecting many merchants at once, and "
        f"it accounts for {by_date.loc[worst, 'flagged']} of the {len(flagged_test)} test alerts.")
    zero_activity = int((test_v2["has_activity"] == 0).sum())
    add(f"- **{zero_activity} zero-activity merchant-days** in the test period, against **0** in "
        f"region A. Every one is flagged as an interruption. S4's alert rate could not be "
        f"calibrated on region A for exactly this reason, so it uses a declared p = 10⁻³ "
        f"threshold; these are the days that threshold governs.")
    remaining = flagged_test[(flagged_test["date"] != worst)
                             & (flagged_test["has_activity"] != 0)]
    add(f"- Removing those two groups leaves {len(remaining)} alerts across "
        f"{remaining['merchant_id'].nunique()} merchants over 20 days — about "
        f"{len(remaining) / test_v2['merchant_id'].nunique() / (len(test_v2) / test_v2['merchant_id'].nunique() / 7):.2f} "
        f"per merchant-week, still above the region-A budget.")
    add("")
    add("Whether the residual excess is genuine anomaly content in the test period or drift in")
    add("merchant behaviour **cannot be determined without test labels**. Both are plausible and")
    add("this report does not claim to know which.")
    add("")
    add("Flagged test rows by reported type (the test frame carries no label column, so this")
    add("is the type the detector *reports*, not a measured accuracy):")
    add("")
    reported_types = flagged_test.apply(
        lambda row: E.anomaly_type_for(row, row["dominant_detector"]), axis=1)
    type_counts = reported_types.value_counts()
    add(md_table(pd.DataFrame({"reported type": type_counts.index,
                               "flagged days": type_counts.to_numpy()})))
    add("")

    # ---- 11. calibration constants --------------------------------------
    add("## 11. The fitted configuration, in full")
    add("")
    add("```")
    add(f"alert budget alpha     = {C.ALERT_BUDGET}")
    add(f"count dispersion phi   = {dispersion:.6f}   (measured on region A, label-free)")
    add(f"reference window       = {R.WINDOW} days, trailing median, shift(1) before rolling")
    add(f"min own history        = {R.MIN_OWN_DAYS} days before a merchant is `monitored`")
    add(f"sustained window       = {D.SUSTAINED_WINDOW} days")
    add(f"alert score            = {C.ALERT_SCORE}")
    add("")
    add(C.threshold_report(thresholds))
    add("```")
    add("")
    add("Five thresholds, but they are not five free parameters: four are the same quantile of")
    add("four different statistics, determined by the single budget alpha, and the fifth is a")
    add("declared significance level used because no empirical quantile exists for it.")
    add("")

    # ---- 12. limitations -------------------------------------------------
    add("## 12. Unresolved limitations")
    add("")
    for line in [
        "**No independent labelled period exists, so generalization performance is unmeasured.** "
        "This is the dominant limitation and nothing in this report mitigates it.",
        "**Configuration 6 could not be verified.** Its code is not in the repository, so the "
        "comparison in section 2 puts a re-run column next to a reported column. Its figures "
        "are quoted, not checked.",
        "**Seven episodes, seven merchants, one 8-day window.** Every per-type recall rests on "
        "1-2 episodes. DROP_VOLUME's 8/11 comes from exactly two merchants; SPIKE_AMOUNT's 4/4 "
        "from one merchant on four consecutive days.",
        "**SPIKE_AMOUNT's quantity was chosen with the labels in view.** Switching from "
        "total_amount to median_amount is justified from the signal's definition and the "
        "measured tail weight, but the labels were consulted to confirm it. Its development "
        "recall is therefore optimistic by an unknown amount.",
        "**Zero-activity days cannot be typed correctly from past data alone.** Distinguishing a "
        "zero day inside a partial drop (labelled DROP_VOLUME) from one inside a full "
        "interruption (labelled INTERRUPTION) needs to know whether activity resumes, which is "
        "future information. Every zero day is reported as INTERRUPTION, which mislabels the "
        "type of one labelled day while still flagging it.",
        "**S4 is uncalibrated.** Region A contains no zero-activity day, so its false-alert rate "
        "is unknown and its threshold is a declared significance level rather than a measured "
        "one. The 11 test-period zero-activity days are all judged by that uncalibrated rule.",
        "**Detection delay on sustained drops is structural.** The rebuild finds both drop "
        "episodes but not on their first day, because a single mildly quiet day is not "
        "statistically distinguishable from ordinary variation.",
        "**Baseline contamination is reduced, not solved.** A trailing median resists an "
        "episode's own days better than a mean, but a long enough episode will still erode its "
        "own reference.",
        "**The region-A alert rate bounds the false-alert rate from above only**, because region "
        "A appears to contain unlabelled real events.",
        "**Movable Islamic holidays are not modelled**, as the original also noted: there is no "
        "verified lunar calendar for this dataset's year. Only 2026-11-01 is treated as a fixed "
        "public holiday, and the rebuild does not damp scores on it — it has no holiday term at "
        "all, which is a deliberate simplification and means a genuine holiday closure would be "
        "reported as an interruption.",
        "**A genuinely anomalous new merchant will be missed.** `low_confidence` rows are "
        "scored but never alerted, because a category reference cannot separate \"unusual for "
        "this merchant\" from \"this merchant differs from its peers\". That is the safe "
        "direction in which to fail, but it is a real gap: a merchant in its first week could "
        "have a genuine interruption and raise nothing. In this dataset that covers 183 "
        "calibration rows and 7 test rows, none of them labelled, so the cost is unmeasured.",
        "**The test period's excess alert rate is unexplained.** It is partly a network-wide "
        "decline event and partly zero-activity days, but the residual cannot be attributed to "
        "real anomalies rather than drift without labels.",
    ]:
        add(f"- {line}")
    add("")

    # ---- 13. scope of validation ---------------------------------------
    add("## 13. What is implemented, what is tested, what is independently validated")
    add("")
    add("| | Status |")
    add("|---|---|")
    add("| Implemented | S1-S4 statistical detectors, per-detector calibration, monitoring "
        "states, deterministic explanations, submission writer, this evaluation |")
    add("| Tested | integrity tests in `backend/tests/test_detection_v2.py`: no future "
        "leakage into references or scores, no label read in any scoring module, no merchant- "
        "or date-specific rule, byte-identical reproducibility across runs, all 711 template "
        "rows in their original order, monitoring-state handling, and that each statistic "
        "moves as its documentation claims |")
    add("| Measured on development data | precision, recall, F1, AP, per-type and "
        "episode-level recall, detection delay, alert rates, category and monitoring-state "
        "breakdowns — all on region B, which influenced the design |")
    add("| **Independently validated** | **nothing.** No labelled period exists that did not "
        "influence development |")
    add("")
    add("Passing the integrity tests shows the code computes what it claims and respects the")
    add("data boundaries. It is **not** evidence of predictive performance, and the synthetic")
    add("merchant-days some of those tests construct are not evidence about real behaviour.")
    add("")
    add("Files added by the rebuild. Nothing was modified or overwritten:")
    add("")
    add("```")
    add("backend/detection/v2/references.py     leak-free references + monitoring state")
    add("backend/detection/v2/detectors.py      S1-S4 statistics")
    add("backend/detection/v2/calibration.py    thresholds from the alert budget, score map")
    add("backend/detection/v2/supplementary.py  Isolation Forest, ranking only")
    add("backend/detection/v2/narrative.py      deterministic explanations")
    add("backend/detection/v2/predict.py        entry point -> outputs/v2/")
    add("backend/detection/v2/evaluate.py       generates this report")
    add("backend/tests/test_detection_v2.py     integrity tests")
    add("outputs/v2/anomalies.csv               2,601 scored merchant-days")
    add("outputs/v2/y_pred_anomalies.csv        711 rows, template order preserved")
    add("docs/rebuild_analysis.md               Phase 1 inspection")
    add("docs/evaluation_protocol.md            Phase 2 protocol")
    add("docs/rebuild_evaluation_report.md      this file")
    add("")
    add("unchanged: backend/detection/*.py (the original), outputs/anomalies.csv,")
    add("           outputs/y_pred_anomalies.csv, everything under data/processed/")
    add("```")
    add("")

    text = "\n".join(report)
    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "rebuild_evaluation_report.md").write_text(text + "\n", encoding="utf-8")
    # The report is UTF-8; a Windows console is often cp1252, so echo it without
    # letting an un-encodable character lose the whole run.
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, errors="replace").decode(encoding))
    print(f"\nWritten: docs/rebuild_evaluation_report.md")


if __name__ == "__main__":
    main()
