"""
Shared fixtures for the backend tests.

`v1_baseline_outputs` -- the E4/E3 outputs built from the V1 BASELINE detector
(backend/detection/v1_predict.py) on the real processed data, in a temporary
folder. Never written to outputs/.

Why it exists. The production detector (backend/detection/predict.py) never
raises an S5 (Isolation Forest) alert and never flags a merchant with under a
week of history, so the real outputs/ files legitimately contain no S5
supporting member, no MERCHANT_ATYPICAL incident and no low-history incident.
Several E4/E3/API tests check how those cases are handled on REAL data. Rather
than drop those checks, they also run on this second genuine detector output,
in which the cases do occur. Nothing here is invented: every row comes from
running the V1 detector, then the unchanged E4 and E3 entry scripts.

Each step runs in its own subprocess, exactly as a user would run it, so the
V1 modules' bare names (features, baseline, explanations...) can never collide
with modules imported by the tests themselves.
"""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROCESSED = ROOT / "data" / "processed"

V1_SCORE = (
    "import sys; sys.path.insert(0, {det!r}); import v1_predict as V; "
    "table, _ = V.score_all(); table.to_csv({out!r}, index=False)"
)


def _run(args):
    result = subprocess.run([sys.executable, *args], cwd=str(ROOT), capture_output=True, text=True)
    assert result.returncode == 0, f"{args[0]} failed:\n{result.stdout}\n{result.stderr}"


@pytest.fixture(scope="session")
def v1_baseline_outputs(tmp_path_factory):
    """Folder with anomalies.csv, incidents.csv, incident_members.csv, incident_priority.csv."""
    if not (PROCESSED / "train_merchant_day.csv").exists():
        pytest.skip("data/processed/ not present")
    folder = tmp_path_factory.mktemp("v1_baseline_outputs")
    anomalies = folder / "anomalies.csv"
    _run(["-c", V1_SCORE.format(det=str(ROOT / "backend" / "detection"), out=str(anomalies))])
    _run([str(ROOT / "backend" / "incidents" / "build_incidents.py"),
          "--anomalies", str(anomalies), "--outputs", str(folder)])
    _run([str(ROOT / "backend" / "incidents" / "build_priorities.py"),
          "--inputs", str(folder), "--outputs", str(folder)])
    return folder
