"""
Calibration: turning detector statistics into a 0-100 score and a decision.

The whole detector has **one** free parameter: `ALERT_BUDGET` (alpha), the
fraction of calibration-region merchant-days a single detector is allowed to
alert on. Everything else is either measured from the data (the dispersion
factor, the reference windows) or derived from the definition of a signal.

How a threshold is obtained (docs/evaluation_protocol.md rule R5):

    threshold_k = the (1 - alpha) quantile of detector k's statistic
                  over the calibration region's `monitored` rows

The calibration region's labels are all negative, so this reads the
*distribution* of each statistic and never the labels: deleting the label
column would not change a single threshold. It also sidesteps a real problem --
the five statistics are not on a common scale, and a nominal p-value is only as
trustworthy as the tail model behind it. Calibrating each detector by its own
realised alert rate makes them comparable by the thing that actually matters
operationally (how often it speaks) rather than by a nominal probability.

Two honest caveats, both reported rather than hidden:

1. The calibration region appears to contain unlabelled real events (one
   merchant-day shows 6 transactions against a reference of 19.5, p ~ 3.6e-4,
   labelled NORMAL). So `alpha` bounds the alert rate from above; it is not a
   measured false-alert rate.
2. One detector cannot be calibrated this way at all. There is no zero-activity
   day anywhere in the calibration region, so S4's statistic is identically 0
   there and has no meaningful quantile. S4 therefore falls back to a
   **declared** significance level, DECLARED_LEVEL, and the report says so.
"""

import numpy as np
import pandas as pd

from business_rules import RULE_DETECTOR
from detectors import DETECTOR_NAMES

#: The single tuning parameter. Fixed from the operational target in
#: docs/evaluation_protocol.md section 3 -- at most ~0.15 spurious alerts per
#: merchant-week -- and NOT from development-window metrics. Development recall
#: is identical for every alpha between 0.003 and 0.02; only precision moves.
ALERT_BUDGET = 0.005

#: Used where an empirical quantile does not exist (see caveat 2 above).
#: -log10(1e-3): a declared one-in-a-thousand significance level.
DECLARED_LEVEL = 3.0

#: Below this, a quantile is treated as degenerate (the statistic is
#: essentially always zero on the calibration region).
DEGENERATE_QUANTILE = 0.05

#: The score an alert sits at. Keeping the operating point at 95 preserves the
#: existing outputs/anomalies.csv contract and the criticality bands in
#: docs/contracts.md; the decision itself lives in ALERT_BUDGET, not here.
ALERT_SCORE = 95.0


def fit_thresholds(calibration_df, alert_budget=ALERT_BUDGET):
    """
    Return {detector_name: (threshold, source)} measured on `calibration_df`.

    `calibration_df` must be the calibration region only. Only `monitored` rows
    are used: a `low_confidence` row is scored against a different (wider)
    reference, so its statistics follow a different distribution and would
    distort the quantile. The resulting thresholds are then applied unchanged to
    `low_confidence` rows, which makes them conservative there -- the wider
    reference produces smaller statistics for the same observation.
    """
    monitored = calibration_df[calibration_df["monitoring_state"] == "monitored"]
    thresholds = {}
    for name in DETECTOR_NAMES:
        values = pd.to_numeric(monitored[name], errors="coerce").dropna()
        if len(values) == 0:
            thresholds[name] = (DECLARED_LEVEL, "declared_no_calibration_rows")
            continue
        quantile = float(np.quantile(values, 1.0 - alert_budget))
        if quantile <= DEGENERATE_QUANTILE:
            thresholds[name] = (DECLARED_LEVEL, "declared_statistic_degenerate_on_calibration")
        else:
            thresholds[name] = (quantile, f"calibration_quantile_{1 - alert_budget:.4f}")
    return thresholds


def _score_from_statistic(statistic, threshold):
    """
    Monotone rescaling of one detector's statistic onto 0-100, anchored so that
    the alert threshold lands exactly on ALERT_SCORE.

    Below the threshold the map is linear, so a score of 47.5 means "half as far
    into the tail as the alert boundary". Above it the map saturates towards 100
    so the score stays bounded as required by the output contract, while
    remaining strictly increasing so ranking (and therefore average precision)
    is never distorted.

    This is a rescaling of a statistic. It is NOT a probability and must not be
    read as one.
    """
    statistic = np.asarray(statistic, dtype="float64")
    ratio = statistic / threshold
    below = ALERT_SCORE * np.clip(ratio, 0.0, 1.0)
    excess = np.clip(ratio - 1.0, 0.0, None)
    above = ALERT_SCORE + (100.0 - ALERT_SCORE) * (1.0 - np.exp(-excess))
    return np.where(ratio > 1.0, above, below)


def apply_scores(df, thresholds):
    """
    Add per-detector scores, the combined `anomaly_score`, the dominant
    detector and the binary decision.

    A `not_monitored` row has no reference and therefore no statistic at all. It
    gets `anomaly_score = 0.0` and `is_anomaly = 0`, but `monitoring_state`
    records that this is an *absence of assessment*, not a finding of normality.
    That distinction is the whole point of carrying the state through to the
    output: the original silently gave these rows the same 0.0 a quiet, ordinary
    day gets.
    """
    out = df.copy()
    score_columns = []
    for name in DETECTOR_NAMES:
        threshold = thresholds[name][0]
        column = f"score_{name}"
        out[column] = _score_from_statistic(
            pd.to_numeric(out[name], errors="coerce").to_numpy(dtype="float64"), threshold)
        out.loc[pd.to_numeric(out[name], errors="coerce").isna(), column] = np.nan
        score_columns.append(column)

    scores = out[score_columns]
    any_scored = scores.notna().any(axis=1)
    filled = scores.fillna(-1.0)
    out["anomaly_score"] = np.where(any_scored, filled.max(axis=1), 0.0)
    out["anomaly_score"] = out["anomaly_score"].clip(lower=0.0, upper=100.0)
    dominant = filled.idxmax(axis=1).str.replace("score_", "", regex=False)
    out["dominant_detector"] = np.where(any_scored, dominant, "")

    # A zero-activity day makes the drop and interruption tests numerically
    # identical -- P(X <= 0) is P(X = 0) -- so which one "wins" would otherwise
    # be decided by their different thresholds, and the reported signal could
    # disagree with the reported type. A complete absence of activity is the
    # more specific description, so S4 is preferred whenever it alerts.
    zero_day = (out["has_activity"].to_numpy() == 0)
    s4_alerts = pd.to_numeric(out["score_S4_interruption"], errors="coerce").fillna(-1.0) >= ALERT_SCORE
    out.loc[zero_day & s4_alerts.to_numpy(), "dominant_detector"] = "S4_interruption"

    # The prediction is deliberately NOT written to `is_anomaly`: in the
    # training frame that column is the ground-truth label, and overwriting it
    # would make an evaluation silently compare predictions against themselves.
    #
    # Two prediction columns are written, and the distinction is load-bearing:
    #
    #   is_anomaly_statistical  the statistical decision alone -- a calibrated
    #                           threshold on anomaly_score, then the two
    #                           suppression gates. THIS is the column every
    #                           statistical metric must be measured on.
    #   is_anomaly_pred         the operational decision: statistical OR a
    #                           mandatory business-rule violation.
    #
    # Folding the business rule into a single column would corrupt every
    # statistical metric computed from it. Measured on this data: development
    # precision falls from 0.875 to 0.162 and F1 from 0.889 to 0.276, and the
    # region-A alert rate reads 54.66% against a 0.5% calibration budget --
    # not because detection changed, but because a mandated-limit breach is
    # not a statistical prediction and must not be scored as one.
    out["is_anomaly_statistical"] = (out["anomaly_score"] >= ALERT_SCORE).astype(int)
    # Defensive: a row that was never assessed must never be flagged.
    out.loc[out["monitoring_state"] == "not_monitored", "is_anomaly_statistical"] = 0

    # A `low_confidence` row carries a score for context but never raises an
    # alert. A cross-merchant reference describes the *category*, not the
    # merchant: with fewer than a week of its own history there is no way to
    # separate "unusual for this merchant" from "this merchant is larger or
    # smaller than its peers". Permitting alerts here flagged 7 of 210 such rows
    # -- a merchant with 24 transactions against a category median of 12 is a
    # bigger-than-typical merchant, not an anomaly -- which is precisely the
    # "never flag a merchant simply because it is new" rule being broken
    # (docs/evaluation_protocol.md section 5). The detector declines to decide
    # and says so through the monitoring state instead.
    out.loc[out["monitoring_state"] == "low_confidence", "is_anomaly_statistical"] = 0

    # The operational decision starts as the statistical one and is only ever
    # widened below, never narrowed.
    out["is_anomaly_pred"] = out["is_anomaly_statistical"]

    # ---- mandatory business rules -------------------------------------------
    # Applied last, deliberately. Everything above is statistical: a calibrated
    # threshold, then two suppression gates. A mandated limit is none of those
    # things, so it is injected after all three and cannot be hidden by a
    # threshold, by `not_monitored` or by `low_confidence`.
    #
    # The score is left alone. Forcing it to ALERT_SCORE would corrupt a
    # calibrated statistical quantity -- and every average-precision figure
    # computed from it -- in order to express something that is not a
    # probability. The consequence is that `is_anomaly_pred` and
    # `anomaly_score` are no longer equivalent: a row can be flagged with a low
    # score. Consumers must read the flag, not threshold the score -- and
    # anything measuring detection quality must read `is_anomaly_statistical`.
    if "contactless_limit_exceeded" in out.columns:
        rule_hit = out["contactless_limit_exceeded"].to_numpy() == 1
        out.loc[rule_hit, "is_anomaly_pred"] = 1
        # Name the rule as the dominant signal unless a statistical detector
        # genuinely alerted and was not suppressed. `dominant_detector` is the
        # arg-max detector on every scored row, firing or not, so testing it
        # for emptiness would misattribute a rule-only alert to whichever
        # detector merely scored highest below its threshold. A suppressed
        # row's statistic was judged untrustworthy, so the rule is the honest
        # attribution there too. Where a detector did alert -- a real decline
        # spike that also breaches the limit -- S3 remains the better
        # description, and the rule stays visible in its own columns regardless.
        statistical_alert = ((out["anomaly_score"].to_numpy() >= ALERT_SCORE)
                             & (out["monitoring_state"].to_numpy() == "monitored"))
        out.loc[rule_hit & ~statistical_alert, "dominant_detector"] = RULE_DETECTOR
    return out


def threshold_report(thresholds):
    """One line per detector, for the evaluation report and stdout."""
    lines = []
    for name in DETECTOR_NAMES:
        value, source = thresholds[name]
        lines.append(f"{name:16s} threshold={value:7.3f}  source={source}")
    return "\n".join(lines)
