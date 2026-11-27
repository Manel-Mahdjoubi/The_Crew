"""
S5 -- Isolation Forest, kept as a supplementary ranking signal only.

Ported unchanged from `backend/detection/v2/supplementary.py`
(`feature/model-improvements`). Its two columns are not part of the
outputs/anomalies.csv contract; on a flagged row a tail ratio >= 1 is mentioned
in `contributing_factors` as informational context (narrative._context_factors).

It does **not** raise alerts. The brief for this rebuild says not to assume it
must, and this repository offers no defensible evidence that it should:

- In the original implementation it was normalised by percentile rank against
  the rows it was fitted on. A percentile transform is uniform by construction,
  so ~5% of fitting-distribution rows score >= 95 whatever the data looks like.
  The threshold stopped meaning "unusual" and started meaning "top 5% of this
  sample". That is removed here.
- Scored absolutely instead, against the calibration region's own score
  distribution, it adds no labelled anomaly that the statistical detectors miss
  (quantified in docs/rebuild_evaluation_report.md). Letting it alert would add
  false alerts and nothing else.

So its output is published as two extra columns for operators and for the
incident-correlation work downstream -- a rank and a ratio to the calibration
tail -- and it is excluded from `anomaly_score`. If a future labelled period
shows it catching something the statistical detectors do not, that is the
evidence needed to promote it; until then it stays supplementary.

It is fitted on the calibration region **without reading any label**. The
original excluded labelled anomalies from the fit; here that is unnecessary,
because the calibration region contains no labelled anomaly at all, so fitting
on all of its rows is identical and removes a label read from the pipeline.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

RANDOM_STATE = 42
N_ESTIMATORS = 300

#: Deliberately small and scale-free, so merchants of different sizes are
#: comparable and the forest is not just re-learning merchant size.
#:
#: The first five are the quantities the statistical detectors already use; the
#: last two are the only additions, chosen because they are the behavioural
#: dimensions S1-S4 ignore entirely. That gives the forest a genuine chance to
#: contribute something new (its stated purpose) without opening the door to
#: feature selection against the labels.
FEATURE_COLUMNS = [
    "if_count_ratio",         # today's count / its reference
    "if_amount_deviation",    # robust log-amount z (same quantity S2_amount uses)
    "rejection_rate",
    "cancellation_rate",
    "refund_rate",
    "if_cards_per_tx",        # not used by any statistical detector
    "if_ecommerce_share",     # not used by any statistical detector
]


def build_feature_frame(df):
    """Scale-free behavioural features, with explicit missing-value handling."""
    out = pd.DataFrame(index=df.index)
    count = pd.to_numeric(df["transaction_count"], errors="coerce")
    reference = pd.to_numeric(df["ref_count"], errors="coerce")
    out["if_count_ratio"] = count / reference.where(reference > 0)
    out["if_amount_deviation"] = pd.to_numeric(df["s2_amount_z"], errors="coerce")
    for column in ("rejection_rate", "cancellation_rate", "refund_rate"):
        out[column] = pd.to_numeric(df[column], errors="coerce")
    out["if_cards_per_tx"] = pd.to_numeric(df["unique_cards"], errors="coerce") / count.where(count > 0)
    channel_total = sum(
        pd.to_numeric(df[c], errors="coerce").fillna(0)
        for c in df.columns if c.startswith("channel_") and c.endswith("_count"))
    out["if_ecommerce_share"] = (
        pd.to_numeric(df["channel_ecommerce_count"], errors="coerce")
        / channel_total.where(channel_total > 0))
    return out[FEATURE_COLUMNS]


def fit(calibration_df, alert_budget):
    """
    Fit on the calibration region's `monitored` rows and return
    (model, medians, reference_quantile).

    `reference_quantile` is the (1 - alert_budget) quantile of the model's own
    raw score over those rows -- an *absolute* reference level, not a percentile
    transform. A later row whose raw score exceeds it is further into the tail
    than all but `alert_budget` of the calibration region.
    """
    rows = calibration_df[calibration_df["monitoring_state"] == "monitored"]
    features = build_feature_frame(rows)
    medians = {c: (float(features[c].median()) if features[c].notna().any() else 0.0)
               for c in FEATURE_COLUMNS}
    model = IsolationForest(
        n_estimators=N_ESTIMATORS, contamination="auto", random_state=RANDOM_STATE)
    model.fit(features.fillna(medians))
    raw = -model.score_samples(features.fillna(medians))
    return model, medians, float(np.quantile(raw, 1.0 - alert_budget))


def raw_scores(model, medians, df):
    """Higher means more unusual. Not a probability and not normalised."""
    features = build_feature_frame(df).fillna(medians)
    return -model.score_samples(features)


def add_supplementary_columns(df, model, medians, reference_quantile):
    """
    Add `if_raw_score` and `if_tail_ratio`.

    `if_tail_ratio` > 1 means the row sits beyond the calibration region's own
    alert-budget tail. It is reported for triage context and is **never** mixed
    into `anomaly_score`.
    """
    out = df.copy()
    raw = raw_scores(model, medians, out)
    out["if_raw_score"] = np.round(raw, 6)
    out["if_tail_ratio"] = np.round(raw / reference_quantile, 4)
    return out
