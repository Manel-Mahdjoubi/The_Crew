"""
Optional pipeline stage: email genuinely NEW qualifying incidents, once.

    python backend/alerts/auto.py      (run by backend/pipeline.py after E3)

Off unless ALERT_AUTO_SEND=true (and the email variables are set). Safety rules:
- First run (no state file): record every current incident as already seen and the last data date
  ("data_through"), and send NOTHING, so a pipeline run never emails the historical dataset.
- Later runs: only incidents that (a) were never seen, (b) START AFTER data_through, i.e. come from
  new data days, (c) are eligible (Critical/High, not informational) and (d) reach
  ALERT_AUTO_MIN_SEVERITY. An incident that only looks new because outputs were regenerated on old
  dates (its identity changed) is recorded as seen and never emailed.
- The state is saved after EVERY successful send, so a crash cannot cause a resend; a failed send is
  not recorded and is retried on the next run. Resend also receives the identity as an Idempotency-Key.
- A lock file prevents two runs at the same time; the state is written atomically (temp file + rename).
- This stage never fails the pipeline: every problem is reported and the exit code is 0.
"""

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

try:
    from backend.alerts.config import ConfigError, EmailConfig, load_config
    from backend.alerts.content import build_alert
    from backend.alerts.resend import DeliveryError, send_email
    from backend.alerts.template import render
    IMPORT_ERROR = None
except Exception as exc:   # even a broken import must not fail the pipeline
    IMPORT_ERROR = exc

OUTPUTS = ROOT / "outputs"
RANK = {"high": 1, "critical": 2}
STALE_LOCK_SECONDS = 1800


class Busy(RuntimeError):
    """Another run holds the lock."""


def load_state(path: Path) -> dict | None:
    if not path.exists():
        return None
    state = json.loads(path.read_text(encoding="utf-8"))
    state.setdefault("seen", [])
    state.setdefault("sent", {})
    state.setdefault("data_through", "")
    return state


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


class StateLock:
    def __init__(self, state_file: Path):
        self.path = state_file.with_suffix(".lock")

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and time.time() - self.path.stat().st_mtime > STALE_LOCK_SECONDS:
            self.path.unlink(missing_ok=True)          # left behind by a crashed run
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise Busy(f"another email-alert run is in progress ({self.path.name} exists)") from None
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)
        return False


def run(config: "EmailConfig", incidents, members, anomalies, sender=None, now=None) -> dict:
    """Decide and send. Returns a summary; a delivery failure never raises."""
    sender = sender or send_email
    now = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    alerts = [build_alert(row, members, anomalies) for _, row in incidents.iterrows()]
    latest = max((a.end_date for a in alerts), default="")
    with StateLock(config.state_file):
        state = load_state(config.state_file)
        if state is None:
            save_state(config.state_file, {"version": 2, "baseline_at": now, "data_through": latest,
                                           "seen": sorted({a.identity for a in alerts}), "sent": {}})
            return {"baseline": len(alerts), "sent": [], "failed": [], "skipped": 0, "regenerated": 0}
        seen, data_through = set(state["seen"]), state["data_through"]
        threshold = RANK[config.auto_min_severity]
        sent, failed, skipped, regenerated = [], [], 0, 0
        for alert in sorted(alerts, key=lambda a: (a.start_date, a.identity)):
            if alert.identity in seen or alert.identity in state["sent"]:
                continue
            if data_through and alert.start_date <= data_through:
                seen.add(alert.identity)       # old dates under a new identity: regenerated, not new
                regenerated += 1
                continue
            if not alert.eligible or RANK.get(alert.severity or "", 0) < threshold:
                seen.add(alert.identity)
                skipped += 1
                continue
            subject, html, text = render(alert, config.frontend_url)
            try:
                delivery = sender(config, subject, html, text, idempotency_key=alert.identity)
            except DeliveryError as exc:
                failed.append({"incident_id": alert.incident_id, "error": str(exc)})
                continue                       # not recorded: retried next run
            seen.add(alert.identity)
            state["sent"][alert.identity] = {"incident_id": alert.incident_id, "severity": alert.severity,
                                             "sent_at": now, "provider_id": delivery.provider_id}
            state["seen"] = sorted(seen)
            save_state(config.state_file, state)   # recorded before the next send: no resend after a crash
            sent.append(alert.incident_id)
        state["seen"] = sorted(seen)
        if not failed:
            state["data_through"] = max(data_through, latest)
        save_state(config.state_file, state)
    return {"baseline": None, "sent": sent, "failed": failed, "skipped": skipped, "regenerated": regenerated}


def main() -> int:
    try:
        if IMPORT_ERROR is not None:
            print(f"Email alerts: skipped (could not load the alert module: {type(IMPORT_ERROR).__name__})")
            return 0
        try:
            config = load_config()
        except ConfigError as exc:
            print(f"Email alerts: skipped ({exc})")
            return 0
        if not config.auto_send:
            print("Email alerts: skipped (automatic sending is off; set ALERT_AUTO_SEND=true to enable)")
            return 0
        from backend.api.outputs.anomalies import load_anomalies
        from backend.api.outputs.incidents import load_incidents
        tables = load_incidents(OUTPUTS)
        if tables is None:
            print("Email alerts: skipped (no incident outputs yet)")
            return 0
        summary = run(config, tables.incidents, tables.members, load_anomalies(OUTPUTS))
        if summary["baseline"] is not None:
            print(f"Email alerts: first run, {summary['baseline']} existing incident(s) recorded as seen; "
                  f"nothing sent (state: {config.state_file})")
        else:
            print(f"Email alerts: {len(summary['sent'])} sent {summary['sent']}, {len(summary['failed'])} failed, "
                  f"{summary['skipped']} below the threshold, {summary['regenerated']} regenerated (not new)")
            for failure in summary["failed"]:
                print(f"  not sent {failure['incident_id']}: {failure['error']}")
    except Busy as exc:
        print(f"Email alerts: skipped ({exc})")
    except Exception as exc:   # an email problem must never stop the detection pipeline
        print(f"Email alerts: skipped after an error ({type(exc).__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
