"""
Approach C: supervised Random Forest classifier, for comparison only.

The project brief and specification both ask the team to try and document a
supervised alternative, even if it is ultimately rejected. This module is
not used by predict.py to produce the submitted predictions; it exists so
evaluate.py can report real numbers on it before deciding against it (see
docs/model_evaluation.md and the decision log for the evidence and reasoning).
"""

from sklearn.ensemble import RandomForestClassifier

from features import build_feature_matrix

RANDOM_STATE = 42
N_ESTIMATORS = 300


def fit_random_forest(train_df):
    X, medians = build_feature_matrix(train_df)
    y = train_df["is_anomaly"].values
    model = RandomForestClassifier(
        n_estimators=N_ESTIMATORS, class_weight="balanced",
        min_samples_leaf=2, random_state=RANDOM_STATE)
    model.fit(X, y)
    return model, medians


def predict_scores(model, medians, df):
    """Return a 0-100 score from the positive-class probability."""
    X = build_feature_matrix(df, medians=medians)
    return model.predict_proba(X)[:, 1] * 100
