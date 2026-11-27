"""
Run the whole SATIM pipeline in order, from the repository root:

    python backend/pipeline.py

Each stage is a standalone script that reads files and writes files
(see docs/architecture.md). Required stages must exist and succeed.
Optional stages are skipped with a message until their team adds the script,
so the pipeline never produces placeholder results.
"""

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
ROOT = BACKEND.parent

# (name, script, required)
STAGES = [
    ("Data preparation", BACKEND / "data" / "prepare_data.py", True),
    ("Data quality checks", BACKEND / "data" / "quality_checks.py", True),
    ("Anomaly detection", BACKEND / "detection" / "predict.py", False),
    ("Activity forecast (E1)", BACKEND / "forecast" / "forecast.py", False),
    ("Incident detection", BACKEND / "incidents" / "build_incidents.py", False),
    ("Incident prioritization", BACKEND / "incidents" / "build_priorities.py", False),
    # Off unless ALERT_AUTO_SEND=true; never sends on its first run; always exits 0.
    ("Email alerts (optional)", BACKEND / "alerts" / "auto.py", False),
]


def main():
    for number, (name, script, required) in enumerate(STAGES, start=1):
        label = f"[{number}/{len(STAGES)}] {name}"
        relative = script.relative_to(ROOT).as_posix()

        if not script.exists():
            if required:
                print(f"{label}: FAILED, {relative} is missing")
                return 1
            print(f"{label}: skipped ({relative} not implemented yet)")
            continue

        print(f"{label}: running {relative}")
        result = subprocess.run([sys.executable, str(script)], cwd=ROOT)
        if result.returncode != 0:
            print(f"{label}: FAILED (exit code {result.returncode}), pipeline stopped")
            return result.returncode
        print(f"{label}: done")

    print("Pipeline finished.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
