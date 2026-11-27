"""
Tests for the shared data-preparation outputs.

    pytest backend/tests

The full quality-check run needs the raw official CSVs in data/ and is
skipped without them. The other tests only read data/processed/.
"""

import re
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data"
PROCESSED = RAW_DIR / "processed"
RAW_FILES = ["X_train_transactions.csv", "y_train_labels.csv",
             "X_test_transactions.csv", "y_pred_template.csv"]
PAN_PATTERN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")
KEYS = ["merchant_id", "date"]

raw_available = all((RAW_DIR / name).exists() for name in RAW_FILES)


def read(name):
    return pd.read_csv(PROCESSED / name, dtype={"merchant_id": str, "date": str})


@pytest.mark.skipif(not raw_available, reason="official raw CSVs not present in data/")
def test_all_quality_checks_pass():
    result = subprocess.run(
        [sys.executable, str(ROOT / "backend" / "data" / "quality_checks.py")],
        cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_processed_files_contain_no_card_data():
    for path in PROCESSED.glob("*.csv"):
        text = path.read_text(encoding="utf-8")
        assert "masked_pan" not in text.splitlines()[0], path.name
        assert not PAN_PATTERN.search(text), path.name


def test_test_merchant_day_keys_match_template():
    template = read("clean_test_template.csv")
    test_md = read("test_merchant_day.csv")
    assert len(test_md) == len(template)
    assert set(map(tuple, test_md[KEYS].values)) == set(map(tuple, template[KEYS].values))


def test_merchant_day_keys_are_unique():
    for name in ("train_merchant_day.csv", "test_merchant_day.csv"):
        assert not read(name).duplicated(KEYS).any(), name
