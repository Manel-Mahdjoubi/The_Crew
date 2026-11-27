"""
Approach A: interpretable, merchant-specific statistical baseline.

Computes one score per minimum required signal (S1-S4) directly from the
merchant-day columns and the det_* features in features.py. Every input is
already past-only (see features.py and backend/data/prepare_data.py), so
this module adds no new leakage.

Each sub-score is a z-score (or a proportion z-test for rejections) linearly
mapped onto a 0-100 scale, clipped at a practical ceiling. Thresholds below
were chosen from the chronological validation run in evaluate.py
(docs/model_evaluation.md); they are not tuned on the test period.
"""

import numpy as np
import pandas as pd

Z_SCALE = 6.0            # |z| = 6 maps to a 0-100 score of 100 (clipped beyond)
Z_FIRE = 2.0             # a sub-signal is reported as "firing" above this z

HOLIDAY_DAMPING = 0.5    # S1/S4 scores are halved on a cited public holiday,
                          # per spec Phase 6: don't auto-label a holiday dip
                          # as an interruption, but don't ignore it either.

INTERRUPTION_BASE_SCORE = 50.0
INTERRUPTION_PER_UNIT = 5.0  # + this many points per typical daily transaction


def _scale(z, ceiling=Z_SCALE):
    return np.clip(100 * np.abs(z) / ceiling, 0, 100)


def compute_baseline_scores(df):
    """
    Return a copy of df with columns: s1_drop_score, s2_surge_score,
    s3_rejection_score, s4_interruption_score, plus the per-signal "fires"
    booleans used to choose which signal to report (not used to gate
    is_anomaly; see predict.py for the final combination).
    """
    out = df.copy()
    z = out["det_count_zscore"]
    amount_z = out["det_amount_zscore_28d"]
    rej_z = out["det_rejection_prop_z"]
    reference_ok = out["det_reference_count"] >= 3  # MIN_REFERENCE_LEVEL, see features.py

    # S1 - sudden drop: count far below its own historical reference.
    drop_score = np.where((z < 0) & reference_ok, _scale(z), 0.0)
    is_holiday = out["det_is_public_holiday"] == 1
    drop_score = np.where(is_holiday, drop_score * HOLIDAY_DAMPING, drop_score)
    out["s1_drop_score"] = drop_score
    out["s1_fires"] = (z <= -Z_FIRE) & reference_ok

    # S2 - unusual surge: count or amount far above the historical reference.
    count_surge = np.where(z > 0, _scale(z), 0.0)
    amount_surge = np.where(amount_z > 0, _scale(amount_z), 0.0)
    out["s2_surge_score"] = np.maximum(count_surge, amount_surge)
    out["s2_fires"] = (z >= Z_FIRE) | (amount_z >= Z_FIRE)

    # S3 - rejection-rate increase: only trusted at a minimum daily volume
    # (TEAM_DATA_HANDOFF section 5.2: a single declined payment can swing the rate
    # on a quiet day). det_rejection_prop_z already shrinks with low n, this
    # gate additionally refuses to report the signal below MIN_VOLUME_FOR_RATE,
    # and requires the historical rate itself to rest on a reasonable sample
    # (half the 28-day window) before trusting a deviation from it.
    rate_history_ok = out["history_days"] >= 14
    s3_ok = (out["det_min_volume_ok"] == 1) & rate_history_ok
    rejection_score = np.where((rej_z > 0) & s3_ok, _scale(rej_z), 0.0)
    out["s3_rejection_score"] = rejection_score
    out["s3_fires"] = (rej_z >= Z_FIRE) & s3_ok

    # S4 - activity interruption: zero transactions on a day the merchant is
    # normally active. Score grows with how established/busy the merchant
    # normally is, so a single quiet day for an already-tiny merchant does
    # not score as high as a well-established merchant going fully silent.
    normally_active = out["det_reference_count"] >= 3
    interruption_score = np.where(
        (out["has_activity"] == 0) & normally_active,
        np.minimum(100.0, INTERRUPTION_BASE_SCORE + INTERRUPTION_PER_UNIT * out["det_reference_count"]),
        0.0,
    )
    interruption_score = np.where(is_holiday, interruption_score * HOLIDAY_DAMPING, interruption_score)
    out["s4_interruption_score"] = interruption_score
    out["s4_fires"] = (out["has_activity"] == 0) & normally_active

    out["baseline_rule_score"] = out[
        ["s1_drop_score", "s2_surge_score", "s3_rejection_score", "s4_interruption_score"]
    ].max(axis=1)
    return out


def dominant_signal(row):
    """Pick the firing S1-S4 signal with the highest score, or '' if none fires."""
    candidates = [
        ("S1", row["s1_drop_score"], row["s1_fires"]),
        ("S2", row["s2_surge_score"], row["s2_fires"]),
        ("S3", row["s3_rejection_score"], row["s3_fires"]),
        ("S4", row["s4_interruption_score"], row["s4_fires"]),
    ]
    firing = [(name, score) for name, score, fires in candidates if fires]
    if not firing:
        return ""
    return max(firing, key=lambda pair: pair[1])[0]
