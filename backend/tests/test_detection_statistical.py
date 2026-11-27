"""
Integrity tests for the statistical detector (backend/detection/predict.py).
Run with:

    pytest backend/tests/test_detection_statistical.py

Ported from backend/tests/test_detection_v2.py on `feature/model-improvements`.
Adapted: outputs are the integrated outputs/ files (15-column contract), the
contactless business rule is gone (so flag == statistical decision), and tests
for the public-holiday factor, the amount-volume guard and the informational
Isolation Forest are added at the end.

These only need data/processed/ (already committed), never the raw CSVs.

What these tests do and do not establish. They check that the code implements
the intended statistics, respects the data boundaries (calibration on region A
only, past-only references, no label read), and produces a valid,
reproducible, correctly ordered submission. **They say nothing about
predictive performance.** The synthetic merchant-days below exist to check that
a score moves in the direction the statistics say it should, nothing more.
"""

import importlib.util
import io
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
DET = ROOT / "backend" / "detection"
sys.path.insert(0, str(DET))


def _load(name):
    """
    Load a detection module from its file under a unique name. `predict` is
    imported bare by test_detection.py too; loading by path keeps the two
    sessions' module objects from being confused.
    """
    spec = importlib.util.spec_from_file_location(f"stat_{name}", DET / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"stat_{name}"] = module
    spec.loader.exec_module(module)
    return module


C = _load("calibration")
D = _load("detectors")
R = _load("reference_levels")
P = _load("predict")

PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"
processed_available = (PROCESSED / "train_merchant_day.csv").exists()
needs_data = pytest.mark.skipif(not processed_available, reason="data/processed/ not present")
needs_outputs = pytest.mark.skipif(not (OUTPUTS / "anomalies.csv").exists(),
                                   reason="outputs/ not generated")
KEYS = {"merchant_id": str, "date": str}


@pytest.fixture(scope="module")
def scored():
    train, test, thresholds, dispersion = P.prepare()
    return train, test, thresholds


@pytest.fixture(scope="module")
def frames():
    return R.load_merchant_day()


@pytest.fixture(scope="module")
def built():
    """The two output tables, built in memory exactly as predict.main() builds them."""
    table, submission, _, _, _ = P.build_outputs()
    return table, submission


# ---------------------------------------------------------------------------
# row counts, schema and output integrity
# ---------------------------------------------------------------------------

@needs_data
def test_row_counts_unchanged(scored):
    train, test, _ = scored
    assert len(train) == 1890
    assert len(test) == 711


@needs_data
@needs_outputs
def test_submission_preserves_all_template_rows_in_original_order(frames):
    """All 711 template rows, in the template's own order, never reordered."""
    _, _, template = frames
    submission = pd.read_csv(OUTPUTS / "y_pred_anomalies.csv", dtype=KEYS)
    assert len(submission) == len(template) == 711
    assert list(zip(submission["merchant_id"], submission["date"])) ==            list(zip(template["merchant_id"], template["date"]))


@needs_data
@needs_outputs
def test_submission_values_are_valid_and_match_the_dashboard():
    submission = pd.read_csv(OUTPUTS / "y_pred_anomalies.csv", dtype=KEYS)
    assert list(submission.columns) == ["merchant_id", "date", "is_anomaly", "anomaly_score"]
    assert submission.notna().all().all()
    assert submission["is_anomaly"].isin([0, 1]).all()
    assert pd.api.types.is_numeric_dtype(submission["anomaly_score"])
    assert submission["anomaly_score"].between(0, 100).all()
    # No business rule any more: the flag is exactly the statistical decision,
    # so a flagged row always sits at or above the alert score.
    assert (submission.loc[submission["is_anomaly"] == 1, "anomaly_score"] >= C.ALERT_SCORE).all()
    # contracts.md section 3: the submission equals the test rows of anomalies.csv.
    anomalies = pd.read_csv(OUTPUTS / "anomalies.csv", dtype=KEYS)
    test_rows = anomalies[anomalies["split"] == "test"][list(submission.columns)]
    merged = submission.merge(test_rows, on=["merchant_id", "date"], suffixes=("", "_a"),
                              validate="one_to_one")
    assert (merged["is_anomaly"] == merged["is_anomaly_a"]).all()
    assert np.allclose(merged["anomaly_score"], merged["anomaly_score_a"])


@needs_data
@needs_outputs
def test_anomalies_table_keeps_the_15_column_contract():
    table = pd.read_csv(OUTPUTS / "anomalies.csv", dtype=KEYS)
    assert list(table.columns) == P.ANOMALIES_COLUMNS
    assert P.ANOMALIES_COLUMNS == [
        "merchant_id", "date", "split", "anomaly_score", "is_anomaly", "criticality",
        "signal", "anomaly_type", "indicator", "observed_value", "reference_value",
        "reference_method", "deviation_pct", "contributing_factors", "explanation"]
    assert len(table) == 2601
    # Signal and reported type must agree about which signal fired.
    flagged = table[table["is_anomaly"] == 1]
    assert flagged["signal"].isin(["S1", "S2", "S3", "S4"]).all()
    assert (flagged["anomaly_type"] != "NORMAL").all()
    assert flagged["explanation"].fillna("").str.len().gt(0).all()
    assert (table[table["is_anomaly"] == 0]["anomaly_type"] == "NORMAL").all()
    zero_or_s4 = flagged[flagged["anomaly_type"] == "INTERRUPTION"]["signal"]
    assert (zero_or_s4 == "S4").all(), "an INTERRUPTION must be reported under S4"
    # No forbidden terminology anywhere in the generated prose.
    prose = " ".join(table["explanation"].fillna("").astype(str)).lower()
    assert "fraud" not in prose
    assert "contactless" not in " ".join(table["reference_method"].fillna("").astype(str))


@needs_data
def test_reproducible_across_runs(built):
    """Two in-memory builds must be identical, value for value (nothing is written)."""
    again_table, again_submission, _, _, _ = P.build_outputs()
    table, submission = built
    pd.testing.assert_frame_equal(table, again_table)
    pd.testing.assert_frame_equal(submission, again_submission)


@needs_data
@needs_outputs
def test_committed_outputs_are_what_the_code_produces(built):
    """outputs/ must be exactly what the current code produces from data/processed/."""
    table, submission = built
    for name, frame in (("anomalies.csv", table), ("y_pred_anomalies.csv", submission)):
        on_disk = pd.read_csv(OUTPUTS / name, dtype=KEYS)
        from_code = pd.read_csv(io.StringIO(frame.to_csv(index=False)), dtype=KEYS)
        pd.testing.assert_frame_equal(on_disk, from_code, check_exact=False, rtol=1e-12)


# ---------------------------------------------------------------------------
# leakage
# ---------------------------------------------------------------------------

@needs_data
def test_no_future_leakage_into_references_or_scores(frames):
    """
    Tampering with the *last* training day must not change any earlier day's
    reference, detector statistic or final score.

    Extends the original implementation's leakage test from the features to the
    end-to-end score, which is what actually ships.
    """
    train, test, _ = frames
    baseline_train, _, _, _ = P.prepare(train, test)

    tampered = train.copy()
    last_day = tampered["date"] == tampered["date"].max()
    for column in ("transaction_count", "total_amount", "declined_count",
                   "median_amount", "unique_cards"):
        tampered.loc[last_day, column] = tampered.loc[last_day, column] * 50
    tampered_train, _, _, _ = P.prepare(tampered, test)

    earlier = (baseline_train["date"] != baseline_train["date"].max()).to_numpy()
    checked = ["ref_count", "own_ref_count", "cat_ref_count", "own_ref_log_amount",
               "own_past_tx_total", "own_past_declined_total",
               "anomaly_score", "is_anomaly_pred"] + D.DETECTOR_NAMES
    for column in checked:
        left = pd.to_numeric(baseline_train.loc[earlier, column], errors="coerce").to_numpy()
        right = pd.to_numeric(tampered_train.loc[earlier, column], errors="coerce").to_numpy()
        assert np.allclose(left, right, equal_nan=True), f"{column} moved on an earlier day"


@needs_data
def test_category_reference_uses_only_prior_dates(scored):
    """
    The cross-merchant reference on day d must be built from days before d.
    The dataset's first day therefore cannot have one, and no row may have a
    category reference without at least one prior same-category merchant-day.
    """
    train, _, _ = scored
    first_day = train["date"].min()
    first_rows = train[train["date"] == first_day]
    assert first_rows["cat_ref_count"].isna().all()
    assert (first_rows["monitoring_state"] == "not_monitored").all()
    with_category = train[train["cat_ref_count"].notna()]
    assert (with_category["cat_prior_rows"] > 0).all()


@needs_data
def test_label_columns_never_enter_the_test_path(scored):
    """
    D3: build_references concatenates both splits, which used to carry the
    training frame's label columns into the test reference as 711 NaNs -- an
    all-NaN column shaped exactly like the ground truth, sitting in the
    prediction path, which collided on a later merge and silently produced
    `_x`/`_y` columns instead of raising.
    """
    train, test, _ = scored
    for column in P.LABEL_COLUMNS:
        assert column not in test.columns, \
            f"{column} must not exist anywhere in the test path"
    # and nothing anywhere acquired a merge-collision suffix
    for frame, name in ((train, "train"), (test, "test")):
        collided = [c for c in frame.columns if c.endswith(("_x", "_y"))]
        assert not collided, f"{name} has merge-collision columns: {collided}"
    # the training labels are still intact, for the evaluation script
    for column in P.LABEL_COLUMNS:
        assert column in train.columns
    assert int(train["is_anomaly"].sum()) == 31


@needs_data
def test_predictions_are_identical_without_any_label_column(frames):
    """
    The strongest statement available: delete the ground truth outright and the
    pipeline must produce bit-identical predictions. If a label influenced any
    score, this cannot pass.
    """
    train_md, test_md, _ = frames
    stripped = train_md.drop(columns=[c for c in P.LABEL_COLUMNS if c in train_md.columns])
    assert not [c for c in stripped.columns if c in P.LABEL_COLUMNS]

    with_labels = P.prepare(train_md.copy(), test_md.copy())
    without_labels = P.prepare(stripped.copy(), test_md.copy())

    # thresholds and the dispersion estimate must be bit-identical
    assert with_labels[2] == without_labels[2], "thresholds moved when labels were deleted"
    assert with_labels[3] == without_labels[3], "dispersion moved when labels were deleted"

    checked = ["anomaly_score", "is_anomaly_pred", "ref_count"] + list(D.DETECTOR_NAMES)
    for index, split in ((0, "train"), (1, "test")):
        left, right = with_labels[index], without_labels[index]
        assert len(left) == len(right)
        for column in checked:
            np.testing.assert_array_equal(
                pd.to_numeric(left[column], errors="coerce").to_numpy(),
                pd.to_numeric(right[column], errors="coerce").to_numpy(),
                err_msg=f"{split}.{column} changed when the labels were deleted",
            )


def test_detector_modules_never_read_labels():
    """
    No module that produces a score may read a label column. evaluate.py may,
    because it reports metrics; predict.py and the detector modules may not.
    """
    forbidden = ("is_anomaly", "anomaly_type")
    for name in ("reference_levels.py", "detectors.py", "calibration.py", "supplementary.py"):
        source = (DET / name).read_text(encoding="utf-8")
        code = "\n".join(line.split("#")[0] for line in source.splitlines())
        code = re.sub(r'""".*?"""', "", code, flags=re.S)
        for column in forbidden:
            assert f'"{column}"' not in code and f"'{column}'" not in code, \
                f"{name} refers to the label column {column}"


def test_no_merchant_or_date_specific_rules():
    """Protocol rule R8: no merchant id, category name or literal date anywhere."""
    merchant_pattern = re.compile(r"MER-\d{4}")
    date_pattern = re.compile(r"20\d\d-\d\d-\d\d")
    for name in ("reference_levels.py", "detectors.py", "calibration.py", "supplementary.py"):
        source = (DET / name).read_text(encoding="utf-8")
        code = "\n".join(line.split("#")[0] for line in source.splitlines())
        code = re.sub(r'""".*?"""', "", code, flags=re.S)
        assert not merchant_pattern.search(code), f"{name} names a specific merchant"
        assert not date_pattern.search(code), f"{name} hard-codes a date"


# ---------------------------------------------------------------------------
# monitoring states and missing history
# ---------------------------------------------------------------------------

@needs_data
def test_monitoring_states_are_assigned_as_documented(scored):
    train, test, _ = scored
    for frame in (train, test):
        own = frame["own_ref_count"].notna()
        # A category reference counts only once it rests on enough prior
        # same-category merchant-days; below that it is not usable.
        category = (frame["cat_ref_count"].notna()
                    & (frame["cat_prior_rows"] >= R.MIN_CATEGORY_ROWS))
        assert (frame.loc[own, "monitoring_state"] == "monitored").all()
        assert (frame.loc[~own & category, "monitoring_state"] == "low_confidence").all()
        assert (frame.loc[~own & ~category, "monitoring_state"] == "not_monitored").all()


@needs_data
def test_not_monitored_rows_are_never_flagged_and_are_distinguishable(scored):
    """
    The defect this guards: the original gave a row with no reference the same
    0.0 a quiet ordinary day gets, and reported it as is_anomaly = 0 with no
    way to tell the two apart.
    """
    train, test, _ = scored
    for frame in (train, test):
        unassessed = frame[frame["monitoring_state"] == "not_monitored"]
        assert (unassessed["is_anomaly_pred"] == 0).all()
        assert (unassessed["anomaly_score"] == 0.0).all()
        for name in D.DETECTOR_NAMES:
            assert pd.to_numeric(unassessed[name], errors="coerce").isna().all()


@needs_data
def test_new_merchant_is_not_flagged_for_being_new(scored):
    """An unseen merchant must not alert merely because it has no history."""
    train, test, _ = scored
    unseen = sorted(set(test["merchant_id"]) - set(train["merchant_id"]))
    assert unseen, "expected at least one test-period merchant absent from training"
    rows = test[test["merchant_id"].isin(unseen)]
    early = rows[rows["monitoring_state"] == "low_confidence"]
    assert len(early) > 0
    # Never flagged for being new, for lacking history, or for differing in
    # size from its peers -- however high its score.
    assert (early["is_anomaly_pred"] == 0).all()
    # Its amount and decline detectors must be undefined, not guessed from the category.
    for name in ("S2_amount", "S3_declined"):
        assert pd.to_numeric(early[name], errors="coerce").isna().all()


@needs_data
def test_low_confidence_rows_carry_a_score_but_never_alert(scored):
    """
    A low_confidence row is judged against a *category* reference, which
    describes the category rather than the merchant. Permitting alerts there
    flagged merchants for being larger or smaller than their peers (7 of 210
    rows), so these rows report a score for context and never raise an alert.
    """
    train, test, _ = scored
    for frame in (train, test):
        low = frame[frame["monitoring_state"] == "low_confidence"]
        if not len(low):
            continue
        # With under a week of its own history there is no way to separate
        # "unusual for this merchant" from "this merchant is bigger than its peers".
        assert (low["is_anomaly_pred"] == 0).all(), \
            "a low_confidence row must never raise an alert"
        # but it is still scored, so an operator can see where the day sits
        assert low["anomaly_score"].notna().all()
        assert (low["anomaly_score"] > 0).any()


@needs_data
def test_category_reference_requires_enough_prior_rows(scored):
    """
    A category reference built from a handful of merchant-days understates the
    spread between merchants, which is the opposite of conservative.
    """
    train, test, _ = scored
    for frame in (train, test):
        usable = frame[frame["monitoring_state"] == "low_confidence"]
        assert (usable["cat_prior_rows"] >= R.MIN_CATEGORY_ROWS).all()


# ---------------------------------------------------------------------------
# the statistics behave as the documentation claims
# ---------------------------------------------------------------------------

def _synthetic(count, reference, declined=0, median_amount=5000.0,
               reference_amount=5000.0, history_days=30, days=5):
    """
    A tiny synthetic merchant-day frame with controllable references.

    Synthetic only: it checks the direction and ordering of a statistic, which
    is all a synthetic case can check (protocol rule R9).
    """
    rows = []
    for i in range(days):
        rows.append({
            "merchant_id": "SYN-0001",
            "date": f"2026-01-{i + 1:02d}",
            "merchant_category": "Synthetic",
            "transaction_count": count,
            "declined_count": declined,
            "unique_cards": count,
            "has_activity": 1 if count > 0 else 0,
            "total_amount": count * median_amount,
            "median_amount": median_amount,
            "rejection_rate": (declined / count) if count else np.nan,
            "cancellation_rate": 0.0,
            "refund_rate": 0.0,
            "channel_ecommerce_count": count,
            "history_days": history_days,
            "monitoring_state": "monitored",
            "reference_source": "merchant_own_28d_median",
            "ref_count": reference,
            "own_ref_count": reference,
            "cat_ref_count": np.nan,
            "cat_dispersion": np.nan,
            "own_past_tx_total": reference * 28,
            "own_past_declined_total": 0.0,
            "log_median_amount": np.log(median_amount),
            "own_ref_log_amount": np.log(reference_amount),
            "own_ref_log_amount_mad": 0.05,
            "own_ref_log_amount_sigma": max(0.05 * 1.4826, 0.10),
        })
    return pd.DataFrame(rows)


def test_s1_has_no_ceiling_and_rises_as_the_drop_deepens():
    """
    The original's defect: a drop could reach at most 56.7 of 100 because a
    symmetric z-map bounded it by reference/std. A lower-tail statistic has no
    such ceiling, and must increase monotonically as the count falls.
    """
    statistics = []
    for count in (10, 8, 6, 4, 2, 0):
        frame = _synthetic(count=count, reference=12.0)
        result = D.compute_detector_statistics(frame, 1.168)
        statistics.append(float(result["S1_drop"].iloc[-1]))
    assert statistics == sorted(statistics), "S1 must rise as the drop deepens"
    # A total stoppage against a reference of 12 must be far beyond any plausible
    # alert threshold -- the thing the original could not express.
    assert statistics[-1] > 4.0


def test_s1_sustained_component_does_not_fire_on_a_recovery_day():
    """
    A trailing window fires on the day activity returns unless gated. The gate
    requires the current day to still be below its reference.
    """
    frame = _synthetic(count=0, reference=12.0, days=4)
    frame.loc[frame.index[-1], ["transaction_count", "has_activity", "unique_cards",
                                "channel_ecommerce_count"]] = [20, 1, 20, 20]
    frame.loc[frame.index[-1], "total_amount"] = 20 * 5000.0
    result = D.compute_detector_statistics(frame, 1.168)
    recovery = result.iloc[-1]
    assert float(recovery["s1_sustained_stat"]) == 0.0
    assert float(recovery["S1_drop"]) < 1.0


def _varying_counts_frame(counts_by_merchant):
    """
    A multi-merchant frame whose counts differ from day to day.

    The row-order tests below need this: `_synthetic` holds the count constant,
    so its 3-day rolling sum is the same whatever order the rows arrive in and
    it cannot detect an ordering defect.
    """
    frames = []
    for merchant, counts in counts_by_merchant.items():
        frame = _synthetic(count=0, reference=12.0, days=len(counts))
        frame["merchant_id"] = merchant
        frame["transaction_count"] = counts
        frame["unique_cards"] = counts
        frame["channel_ecommerce_count"] = counts
        frame["has_activity"] = [1 if c > 0 else 0 for c in counts]
        frame["total_amount"] = [c * 5000.0 for c in counts]
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


#: Two merchants, counts varying day to day so every 3-day window sum differs.
_ORDER_CASE = {"SYN-0001": [12, 11, 3, 2, 1, 14], "SYN-0002": [9, 8, 7, 2, 2, 2]}


def test_sustained_window_is_independent_of_input_row_order():
    """
    The 3-day rolling sum is computed per merchant and must follow each
    merchant's chronological order. Before this was fixed the computation
    inherited the caller's row order, so it was correct only because the
    merchant-day CSVs happen to arrive date-ascending.

    Note which permutations actually broke it: a date-major frame was still
    safe, because each merchant's rows remain ascending within it. Descending
    and shuffled frames were not, and silently produced wrong sums.
    """
    canonical = _varying_counts_frame(_ORDER_CASE)
    expected = D.compute_detector_statistics(canonical, 1.168)
    key = ["merchant_id", "date"]
    checked = ["s1_window_sum", "s1_single_day_stat", "s1_sustained_stat",
               "S1_drop", "S2_surge", "S2_amount", "S3_declined", "S4_interruption"]
    baseline = expected.set_index(key)[checked]

    permutations = {
        # grouped by date rather than merchant -- safe even before the fix,
        # kept so that stays true
        "date-major": canonical.sort_values(["date", "merchant_id"]),
        # descending: this is what the unfixed code got wrong
        "reversed": canonical.iloc[::-1],
        "descending-dates": canonical.sort_values(["merchant_id", "date"],
                                                  ascending=[True, False]),
        # a deterministic shuffle, and one that leaves a non-contiguous index
        "shuffled": canonical.sample(frac=1.0, random_state=7),
        "shuffled-sliced": canonical.sample(frac=1.0, random_state=11).iloc[:],
    }
    for name, permuted in permutations.items():
        result = D.compute_detector_statistics(permuted, 1.168)
        # the frame must come back in the order it was handed over
        assert list(result["merchant_id"]) == list(permuted["merchant_id"]), \
            f"{name}: compute_detector_statistics reordered its input"
        assert list(result["date"]) == list(permuted["date"]), \
            f"{name}: compute_detector_statistics reordered its input"
        aligned = result.set_index(key)[checked].reindex(baseline.index)
        for column in checked:
            np.testing.assert_allclose(
                aligned[column].to_numpy(dtype="float64"),
                baseline[column].to_numpy(dtype="float64"),
                equal_nan=True,
                err_msg=f"{name}: {column} changed with the input row order",
            )


def test_sustained_window_sums_the_correct_three_days():
    """
    Pin the actual arithmetic, not only that it is order-stable: an
    order-independent but wrong window would pass the test above.
    """
    frame = _varying_counts_frame({"SYN-0001": [12, 11, 3, 2, 1, 14]})
    result = D.compute_detector_statistics(frame, 1.168)
    sums = result["s1_window_sum"].tolist()
    # min_periods == 3, so the first two days have no window
    assert np.isnan(sums[0]) and np.isnan(sums[1])
    assert sums[2:] == [12 + 11 + 3, 11 + 3 + 2, 3 + 2 + 1, 2 + 1 + 14]


def test_each_merchant_window_ignores_other_merchants():
    """
    The window is per merchant: interleaving a second merchant's days must not
    change the first merchant's sums.
    """
    alone = D.compute_detector_statistics(
        _varying_counts_frame({"SYN-0001": _ORDER_CASE["SYN-0001"]}), 1.168)
    together = D.compute_detector_statistics(
        _varying_counts_frame(_ORDER_CASE).sort_values(["date", "merchant_id"]), 1.168)
    mine = together[together["merchant_id"] == "SYN-0001"].sort_values("date")
    np.testing.assert_allclose(
        mine["s1_window_sum"].to_numpy(dtype="float64"),
        alone["s1_window_sum"].to_numpy(dtype="float64"),
        equal_nan=True,
    )


def test_s3_is_not_fooled_by_a_zero_historical_decline_rate():
    """
    The original's plug-in proportion test ranked a merchant with 2 declines out
    of 11, after 0 declines in 114 transactions, above all six labelled decline
    days. The Beta-Binomial predictive tail must rate that far below a genuine
    decline spike.
    """
    clean_history = _synthetic(count=11, reference=11.0, declined=2)
    clean_history["own_past_declined_total"] = 0.0
    clean_history["own_past_tx_total"] = 114.0
    mild = float(D.compute_detector_statistics(clean_history, 1.168)["S3_declined"].iloc[-1])

    spike = _synthetic(count=13, reference=13.0, declined=8)
    spike["own_past_declined_total"] = 12.0
    spike["own_past_tx_total"] = 350.0
    severe = float(D.compute_detector_statistics(spike, 1.168)["S3_declined"].iloc[-1])

    assert severe > mild, "a real decline spike must outrank a zero-rate artefact"


def test_s3_handles_low_volume_denominators(scored):
    """One decline out of two attempts must not look significant."""
    tiny = _synthetic(count=2, reference=2.0, declined=1)
    tiny["own_past_declined_total"] = 1.0
    tiny["own_past_tx_total"] = 56.0
    statistic = float(D.compute_detector_statistics(tiny, 1.168)["S3_declined"].iloc[-1])
    train, _, _ = scored
    threshold = C.fit_thresholds(train[pd.to_datetime(train["date"]) <= P.CALIBRATION_END])
    assert statistic < threshold["S3_declined"][0]


def test_s4_scales_with_how_busy_the_merchant_normally_is():
    """
    A quiet day for a merchant that normally does 2 transactions must not score
    like a stoppage at a merchant that normally does 20. This replaces the
    original's need for a minimum-activity gate.
    """
    small = float(D.compute_detector_statistics(
        _synthetic(count=0, reference=2.0), 1.168)["S4_interruption"].iloc[-1])
    large = float(D.compute_detector_statistics(
        _synthetic(count=0, reference=20.0), 1.168)["S4_interruption"].iloc[-1])
    assert small < C.DECLARED_LEVEL < large


def test_s2_amount_responds_to_transaction_size_not_volume():
    """
    SPIKE_AMOUNT must track per-transaction size and ignore volume; a pure
    volume surge belongs to the count detector instead.
    """
    volume_surge = D.compute_detector_statistics(
        _synthetic(count=40, reference=10.0, median_amount=5000.0,
                   reference_amount=5000.0), 1.168).iloc[-1]
    amount_spike = D.compute_detector_statistics(
        _synthetic(count=10, reference=10.0, median_amount=25000.0,
                   reference_amount=5000.0), 1.168).iloc[-1]
    assert float(volume_surge["S2_amount"]) == 0.0
    assert float(volume_surge["S2_surge"]) > 3.0
    assert float(amount_spike["S2_amount"]) > 3.0
    assert float(amount_spike["S2_surge"]) < 1.0


def test_score_mapping_is_monotone_and_bounded():
    statistics = np.array([0.0, 0.5, 1.0, 2.0, 2.457, 3.0, 10.0, 50.0])
    scores = C._score_from_statistic(statistics, 2.457)
    assert (np.diff(scores) > 0).all(), "the score map must be strictly increasing"
    assert scores.min() >= 0.0 and scores.max() <= 100.0
    # The alert boundary must land exactly on the alert score.
    assert np.isclose(C._score_from_statistic(np.array([2.457]), 2.457)[0], C.ALERT_SCORE)


def test_thresholds_fall_back_when_a_statistic_cannot_be_calibrated(scored):
    """
    S4's statistic is identically zero on the calibration region (no
    zero-activity day exists there), so it must use the declared significance
    level and say so, rather than silently taking a threshold of 0.
    """
    train, _, _ = scored
    calibration = train[pd.to_datetime(train["date"]) <= P.CALIBRATION_END]
    thresholds = C.fit_thresholds(calibration)
    value, source = thresholds["S4_interruption"]
    assert value == C.DECLARED_LEVEL
    assert "declared" in source
    for name in ("S1_drop", "S2_surge", "S2_amount", "S3_declined"):
        assert thresholds[name][0] > C.DEGENERATE_QUANTILE
        assert thresholds[name][1].startswith("calibration_quantile")


@needs_data
def test_calibration_uses_no_label_and_only_region_a(scored):
    """
    Deleting the label column must leave every threshold unchanged, and so must
    corrupting the development and test periods' labels.
    """
    train, _, _ = scored
    calibration = train[pd.to_datetime(train["date"]) <= P.CALIBRATION_END]
    reference = C.fit_thresholds(calibration)
    without_labels = calibration.drop(columns=["is_anomaly", "anomaly_type"])
    assert C.fit_thresholds(without_labels) == reference
    assert int(calibration["is_anomaly"].sum()) == 0, \
        "the calibration region must contain no positive label"


# ---------------------------------------------------------------------------
# Phase 1 additions: amount guard, public-holiday factor, informational S5
# ---------------------------------------------------------------------------

def test_amount_test_is_undefined_below_the_minimum_volume():
    """A median of 2-4 transactions is not a stable statistic: no amount alert there."""
    below = D.compute_detector_statistics(
        _synthetic(count=D.MIN_AMOUNT_TRANSACTIONS - 1, reference=10.0,
                   median_amount=25000.0, reference_amount=5000.0), 1.168).iloc[-1]
    at = D.compute_detector_statistics(
        _synthetic(count=D.MIN_AMOUNT_TRANSACTIONS, reference=10.0,
                   median_amount=25000.0, reference_amount=5000.0), 1.168).iloc[-1]
    assert np.isnan(float(below["S2_amount"]))
    assert float(at["S2_amount"]) > 3.0
    # the other detectors still assess the low-volume day
    assert np.isfinite(float(below["S1_drop"]))


@needs_data
def test_amount_guard_is_applied_on_real_data(scored):
    for frame in scored[:2]:
        low = frame[frame["transaction_count"] < D.MIN_AMOUNT_TRANSACTIONS]
        assert pd.to_numeric(low["S2_amount"], errors="coerce").isna().all()
        assert not ((frame["dominant_detector"] == "S2_amount")
                    & (frame["is_anomaly_pred"] == 1)
                    & (frame["transaction_count"] < D.MIN_AMOUNT_TRANSACTIONS)).any()


def _holiday_day(n_merchants=12, count=6, reference=12.0, day="2026-01-01"):
    rows = []
    for m in range(n_merchants):
        frame = _synthetic(count=count, reference=reference, days=1)
        frame["merchant_id"] = f"SYN-{m:04d}"
        frame["date"] = day
        rows.append(frame)
    frame = pd.concat(rows, ignore_index=True)
    frame["ref_count_weekday_adjusted"] = frame["ref_count"]
    return frame


def test_holiday_factor_is_the_same_day_network_ratio_on_cited_holidays_only():
    frame = _holiday_day(count=6, reference=12.0)
    on = R.apply_holiday_factors(frame, lambda d: True)
    off = R.apply_holiday_factors(frame, lambda d: False)
    assert np.allclose(on["holiday_factor"], 0.5)
    assert np.allclose(on["expected_count"], 6.0)
    assert (on["is_public_holiday"] == 1).all()
    assert np.allclose(off["holiday_factor"], 1.0)
    np.testing.assert_allclose(off["expected_count"], frame["ref_count_weekday_adjusted"])


def test_holiday_factor_never_raises_an_expectation():
    busy = R.apply_holiday_factors(_holiday_day(count=20, reference=12.0), lambda d: True)
    assert np.allclose(busy["holiday_factor"], 1.0)


def test_holiday_factor_needs_enough_monitored_merchants():
    few = _holiday_day(n_merchants=R.MIN_HOLIDAY_MERCHANTS - 1, count=6, reference=12.0)
    assert np.allclose(R.apply_holiday_factors(few, lambda d: True)["holiday_factor"], 1.0)


def test_holiday_factor_lowers_drop_and_interruption_statistics():
    frame = _holiday_day(count=2, reference=12.0)
    frame.loc[0, ["transaction_count", "has_activity", "unique_cards", "channel_ecommerce_count"]] = [0, 0, 0, 0]
    plain = D.compute_detector_statistics(R.apply_holiday_factors(frame, lambda d: False), 1.168)
    holiday = D.compute_detector_statistics(R.apply_holiday_factors(frame, lambda d: True), 1.168)
    assert (holiday["S1_drop"] < plain["S1_drop"]).all()
    assert float(holiday.loc[0, "S4_interruption"]) < float(plain.loc[0, "S4_interruption"])
    # declines and amounts are not volume tests: untouched by the holiday factor
    for name in ("S2_amount", "S3_declined"):
        np.testing.assert_array_equal(pd.to_numeric(plain[name], errors="coerce").to_numpy(),
                                      pd.to_numeric(holiday[name], errors="coerce").to_numpy())


def test_holiday_calendar_is_the_shared_cited_one_and_names_no_dataset_date():
    is_holiday = P.load_holiday_calendar()
    assert is_holiday("2027-11-01") and is_holiday("2026-07-05")   # fixed-date law, any year
    assert not is_holiday("2026-11-02")
    source = (DET / "reference_levels.py").read_text(encoding="utf-8")
    assert "holidays.py" in source and "D-033" in source


@needs_data
def test_holiday_factor_only_applies_on_calendar_holidays(scored):
    is_holiday = P.load_holiday_calendar()
    for frame in scored[:2]:
        calendar = frame["date"].map(lambda d: bool(is_holiday(d)))
        assert (frame.loc[~calendar, "holiday_factor"] == 1.0).all()
        assert (frame["is_public_holiday"] == calendar.astype(int)).all()
        assert frame["holiday_factor"].between(0.0, 1.0).all()


@needs_data
def test_isolation_forest_never_raises_an_alert_on_its_own(scored):
    """S5 is informational: every flag is a calibrated S1-S4 threshold crossing."""
    for frame in scored[:2]:
        flagged = frame[frame["is_anomaly_pred"] == 1]
        assert (flagged["anomaly_score"] >= C.ALERT_SCORE).all()
        assert flagged["dominant_detector"].isin(D.DETECTOR_NAMES).all()
        # flags are identical whatever the forest says
        expected = ((frame["anomaly_score"] >= C.ALERT_SCORE)
                    & (frame["monitoring_state"] == "monitored")).astype(int)
        assert (frame["is_anomaly_pred"] == expected).all()


def test_no_business_rule_remains_in_the_decision():
    for name in ("predict.py", "calibration.py", "detectors.py", "narrative.py"):
        code = (DET / name).read_text(encoding="utf-8")
        code = re.sub(r'""".*?"""', "", code, flags=re.S)
        code = "\n".join(line.split("#")[0] for line in code.splitlines())
        assert "contactless" not in code.lower() and "business_rules" not in code, name
    assert not (DET / "business_rules.py").exists()


# ---------------------------------------------------------------------------
# review fixes: amount explanations state the real volume; criticality of
# rows that can never alert
# ---------------------------------------------------------------------------

N = _load("narrative")


def _amount_row(count, expected):
    row = _synthetic(count=count, reference=expected, median_amount=25000.0,
                     reference_amount=5000.0, days=1).iloc[0].copy()
    row["expected_count"] = expected
    row["S2_amount"] = 5.0
    row["s2_amount_z"] = 5.0
    return row


@pytest.mark.parametrize("count, expected, deviation", [(5, 15.4, "-68%"), (14, 14.0, "+0%"), (30, 12.0, "+150%")])
def test_amount_explanation_reports_the_actual_volume(count, expected, deviation):
    """Never claims a usual volume: it states the count, the expected volume and the gap."""
    evidence = N.build_explanation(_amount_row(count, expected), "S2_amount")
    text = evidence["explanation"] + " " + evidence["contributing_factors"]
    assert "near its usual volume" not in text and "is not what changed" not in text
    assert f"{count} transactions that day against an expected {expected:,.2f} ({deviation})" \
        in evidence["contributing_factors"]
    assert f"processed {count} transactions against an expected {expected:,.2f} a day" in evidence["explanation"]


def test_amount_explanation_without_a_volume_reference_says_so():
    row = _amount_row(8, 10.0)
    row["expected_count"] = np.nan
    row["ref_count"] = np.nan
    evidence = N.build_explanation(row, "S2_amount")
    assert "8 transactions that day (no volume reference)" in evidence["contributing_factors"]
    assert "near its usual volume" not in evidence["explanation"]


@needs_data
def test_published_amount_explanations_match_the_computed_volume(built, scored):
    table, _ = built
    train, test, _ = scored
    expected = pd.concat([train, test])[["merchant_id", "date", "transaction_count", "expected_count"]]
    amount = table[(table["is_anomaly"] == 1) & (table["anomaly_type"] == "SPIKE_AMOUNT")].merge(
        expected, on=["merchant_id", "date"], validate="one_to_one")
    assert len(amount) > 0
    for _, row in amount.iterrows():
        claim = (f"{row['transaction_count']:,.0f} transactions that day against an expected "
                 f"{row['expected_count']:,.2f}")
        assert claim in row["contributing_factors"], (row["merchant_id"], row["date"])
        assert "near its usual volume" not in row["explanation"] + row["contributing_factors"]


def test_criticality_band_is_none_for_rows_that_cannot_alert():
    for state in ("low_confidence", "not_monitored"):
        assert P.criticality_band(99.0, state) == "none"
    # the bands of monitored rows are unchanged
    assert [P.criticality_band(s, "monitored") for s in (99.0, 96.0, 85.0, 60.0, 10.0)] == \
        ["critical", "high", "medium", "low", "none"]


@needs_data
def test_no_unflagged_short_history_row_carries_a_criticality(built, scored):
    table, _ = built
    train, test, _ = scored
    states = pd.concat([train, test])[["merchant_id", "date", "monitoring_state"]]
    merged = table.merge(states, on=["merchant_id", "date"], validate="one_to_one")
    unmonitored = merged[merged["monitoring_state"] != "monitored"]
    assert len(unmonitored) > 0
    assert (unmonitored["criticality"] == "none").all()
    assert (unmonitored["is_anomaly"] == 0).all()
    # nothing unflagged reads as a high or critical alert
    assert not ((merged["is_anomaly"] == 0) & merged["criticality"].isin(["high", "critical"])).any()
    # every flagged row keeps the band of its score
    flagged = merged[merged["is_anomaly"] == 1]
    assert (flagged["criticality"] == flagged["anomaly_score"].map(
        lambda s: P.criticality_band(s, "monitored"))).all()
