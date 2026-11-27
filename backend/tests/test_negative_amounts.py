"""
Tests for rule D-030: negative transaction amounts become positive (absolute
value) during cleaning, and amount_is_negative records the original sign.

    pytest backend/tests/test_negative_amounts.py

The unit tests use small in-memory frames. The output tests read
data/processed/ and the official CSVs in data/ (skipped if those are absent).
"""

import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "data"))
import prepare_data as prep  # noqa: E402

RAW_DIR = ROOT / "data"
PROCESSED = RAW_DIR / "processed"
raw_available = all(p.exists() for p in prep.RAW_FILES.values())
needs_raw = pytest.mark.skipif(not raw_available, reason="official raw CSVs not present in data/")


def raw_frame(amounts, statuses=None, merchants=None, dates=None):
    """A raw-like transaction frame, as load_transactions returns it."""
    n = len(amounts)
    df = pd.DataFrame({
        "merchant_id": merchants or ["MER-1"] * n,
        "masked_pan": [f"1111 22** **** {i:04d}" for i in range(n)],
        "transaction_date": dates or [f"2026-10-01 10:00:{i:02d}" for i in range(n)],
        "amount": pd.array(amounts, dtype="float64"),
        "payment_channel": ["Mobile App"] * n,
        "transaction_status": statuses or ["Accepted"] * n,
        "merchant_category": ["Retail"] * n,
    })
    df.insert(0, "source_line", df.index + 2)
    return df


def clean(amounts, **kw):
    return prep.clean_transactions(raw_frame(amounts, **kw), {"MER-1": "Retail", "MER-2": "Retail"}, "TR")


# ---------------------------------------------------------------- unit: clean_transactions

def test_negative_amount_becomes_positive():
    out = clean([-12.5, -0.01])
    assert out["amount"].tolist() == [12.5, 0.01]


def test_positive_amount_unchanged():
    assert clean([30.25, 600000.0])["amount"].tolist() == [30.25, 600000.0]


def test_zero_stays_zero():
    out = clean([0.0])
    assert out["amount"].iloc[0] == 0 and out["amount_is_zero"].iloc[0] == 1
    assert out["amount_is_negative"].iloc[0] == 0


def test_missing_stays_missing():
    out = clean([np.nan, -5.0])
    assert pd.isna(out["amount"].iloc[0])
    assert out["amount_is_missing"].tolist() == [1, 0]
    assert out["amount_is_negative"].tolist() == [0, 1]


def test_negative_flag_marks_original_sign():
    out = clean([-12.5, 12.5, 0.0, np.nan])
    assert out["amount_is_negative"].tolist() == [1, 0, 0, 0]
    # After conversion the -12.5 and 12.5 rows differ only by the flag.
    assert out["amount"].iloc[0] == out["amount"].iloc[1]


def test_only_amount_column_is_transformed():
    raw = raw_frame([-12.5, 30.0, 0.0, np.nan])
    out = prep.clean_transactions(raw, {"MER-1": "Retail"}, "TR")
    for column in ("source_line", "merchant_id", "transaction_date", "transaction_status",
                   "payment_channel", "merchant_category", "masked_pan"):
        assert out[column].tolist() == raw[column].tolist(), column
    assert out["transaction_id"].tolist() == [f"TR-{n:06d}" for n in raw["source_line"]]
    assert out["date"].tolist() == ["2026-10-01"] * 4


def test_input_frame_is_not_modified():
    raw = raw_frame([-12.5, 30.0])
    before = raw.copy()
    prep.clean_transactions(raw, {"MER-1": "Retail"}, "TR")
    pd.testing.assert_frame_equal(raw, before)


def test_conversion_is_deterministic():
    a, b = clean([-12.5, 30.0, 0.0, np.nan]), clean([-12.5, 30.0, 0.0, np.nan])
    pd.testing.assert_frame_equal(a, b)


# ---------------------------------------------------------------- unit: merchant-day aggregates

def aggregate(tx, start="2026-10-01", end="2026-10-02"):
    first_seen = tx.groupby("merchant_id")["date"].min().map(pd.Timestamp).to_dict()
    calendar = prep.build_calendar(first_seen, pd.Timestamp(start), pd.Timestamp(end))
    no_dups = pd.DataFrame(columns=["merchant_id", "date"])
    return prep.aggregate_merchant_day(tx, calendar, {"MER-1": "Retail"}, {"MER-1"}, first_seen, no_dups)


def test_merchant_day_aggregates_use_converted_amounts():
    tx = clean([-100.0, 40.0, 0.0, np.nan, -10.0],
               statuses=["Accepted", "Accepted", "Accepted", "Accepted", "Declined"])
    day = aggregate(tx).set_index("date").loc["2026-10-01"]
    assert day["total_amount"] == pytest.approx(150.0)          # 100 + 40 + 0 + 10
    assert day["accepted_amount"] == pytest.approx(140.0)       # Accepted only: 100 + 40 + 0
    assert day["min_amount"] == 0.0 and day["max_amount"] == 100.0
    assert day["average_amount"] == pytest.approx(37.5)         # known amounts only
    assert day["amount_known_count"] == 4 and day["missing_amount_count"] == 1
    assert day["negative_amount_count"] == 2
    assert day["declined_count"] == 1                           # status handling unchanged


def test_zero_activity_day_is_preserved():
    md = aggregate(clean([-5.0])).set_index("date")
    empty = md.loc["2026-10-02"]
    assert empty["transaction_count"] == 0 and empty["has_activity"] == 0
    assert empty["total_amount"] == 0 and empty["accepted_amount"] == 0
    assert pd.isna(empty["average_amount"]) and pd.isna(empty["rejection_rate"])


# ---------------------------------------------------------------- generated outputs

def read_processed(name):
    return pd.read_csv(PROCESSED / name, dtype={"merchant_id": str, "date": str})


@needs_raw
@pytest.mark.parametrize("split", ["train", "test"])
def test_processed_transactions_follow_the_rule(split):
    raw = pd.read_csv(prep.RAW_FILES[f"{split}_transactions"])
    tx = read_processed(f"clean_{split}_transactions.csv").sort_values("source_line")
    original = raw.loc[tx["source_line"] - 2, "amount"].reset_index(drop=True)
    amount = tx["amount"].reset_index(drop=True)
    assert not (amount < 0).any()
    assert original.isna().equals(amount.isna())
    assert np.allclose(original.abs().dropna(), amount.dropna(), rtol=0, atol=1e-9)
    assert tx["amount_is_negative"].sum() == (original < 0).sum() > 0
    assert (tx["amount_is_negative"].to_numpy() == (original < 0).astype(int).to_numpy()).all()


@pytest.mark.parametrize("name", ["train_merchant_day.csv", "test_merchant_day.csv"])
def test_processed_merchant_day_has_no_negative_amounts(name):
    md = read_processed(name)
    columns = ["total_amount", "accepted_amount", "average_amount", "median_amount",
               "min_amount", "max_amount", "hist_mean_total_amount_28d"]
    assert not (md[columns] < 0).any().any()


@needs_raw
def test_pipeline_is_deterministic_and_leaves_raw_files_unchanged(tmp_path, monkeypatch, capsys):
    digest = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    raw_before = {k: digest(p) for k, p in prep.RAW_FILES.items()}
    runs = []
    for n in (1, 2):
        out = tmp_path / f"run{n}"
        monkeypatch.setattr(prep, "OUT_DIR", out)
        prep.main()
        runs.append({p.name: digest(p) for p in sorted(out.iterdir())})
    capsys.readouterr()
    assert runs[0] == runs[1]
    assert {k: digest(p) for k, p in prep.RAW_FILES.items()} == raw_before
    # The shared files in data/processed/ were produced by this same code.
    for name, value in runs[0].items():
        assert digest(PROCESSED / name) == value, f"data/processed/{name} is stale: rerun prepare_data.py"
