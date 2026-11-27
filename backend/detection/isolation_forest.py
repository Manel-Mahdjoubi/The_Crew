"""
Approach B: Isolation Forest over the daily behavioural feature matrix.

Unlike baseline.py (one interpretable rule per required signal), this model
looks at all features together and can flag unusual *combinations* that no
single rule catches -- the intended role for the catch-all S5 signal
("atypical compared with the merchant's own history").

Fit only on training merchant-days with is_anomaly == 0, so the model
learns what "normal" looks like without the 31 already-known anomalous days
pulling the boundary. The raw Isolation Forest score is not a probability;
it is normalized to 0-100 by ranking it against the training distribution
it was fit on (a percentile transform fit on train only, applied unchanged
to validation/test rows), and documented as such everywhere it is used.
"""

import numpy as np
from sklearn.ensemble import IsolationForest

from features import ML_FEATURE_COLUMNS, build_feature_matrix

RANDOM_STATE = 42
N_ESTIMATORS = 200


def fit_isolation_forest(train_df, exclude_labelled_anomalies=True):
    """
    Fit on train_df (must contain is_anomaly). Returns (model, medians,
    train_raw_scores) where train_raw_scores is the model's own
    score_samples() over the *same* rows it was fit on -- the reference
    distribution for normalize_scores().
    """
    fit_rows = train_df[train_df["is_anomaly"] == 0] if exclude_labelled_anomalies else train_df
    X_fit, medians = build_feature_matrix(fit_rows)
    model = IsolationForest(
        n_estimators=N_ESTIMATORS, contamination="auto", random_state=RANDOM_STATE)
    model.fit(X_fit)
    train_raw_scores = -model.score_samples(X_fit)  # higher = more unusual
    return model, medians, train_raw_scores


def raw_scores(model, medians, df):
    X = build_feature_matrix(df, medians=medians)
    return -model.score_samples(X)  # higher = more unusual


def normalize_scores(raw, reference_raw_scores):
    """
    Percentile-rank each raw score against the training reference
    distribution, clipped to [0, 100]. This is a monotonic rescaling only;
    it is not calibrated into a probability.
    """
    sorted_ref = np.sort(reference_raw_scores)
    percentiles = np.searchsorted(sorted_ref, raw, side="left") / len(sorted_ref) * 100
    return np.clip(percentiles, 0, 100)
