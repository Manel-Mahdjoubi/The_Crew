"""
Tests for email alerts (backend/alerts/, backend/api/routes/alerts.py).

    pytest backend/tests/test_email_alerts.py

No test reaches the network: the provider is always replaced by a fake. Every email variable is
cleared first, so a real key in the developer's shell can never be used by a test.
"""

import io
import json
import re
import sys
import urllib.error
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.alerts import auto  # noqa: E402
from backend.alerts.config import ConfigError, config_status, load_config, mask  # noqa: E402
from backend.alerts.content import build_alert, incident_identity  # noqa: E402
from backend.alerts.resend import Delivery, DeliveryError, send_email  # noqa: E402
from backend.alerts.template import EVALUATION_WARNING, render  # noqa: E402
from backend.api.main import create_app  # noqa: E402
from backend.api.routes.alerts import SendLimiter  # noqa: E402
from backend.api.outputs.anomalies import load_anomalies  # noqa: E402
from backend.api.outputs.incidents import FILES, load_incidents  # noqa: E402

OUTPUTS = ROOT / "outputs"
ENV_NAMES = ["RESEND_API_KEY", "ALERT_EMAIL_FROM", "ALERT_EMAIL_TO", "FRONTEND_URL",
             "ALERT_AUTO_SEND", "ALERT_AUTO_MIN_SEVERITY", "ALERT_STATE_FILE"]
KEY = "re_test_0123456789abcdef"
GOOD = {"RESEND_API_KEY": KEY, "ALERT_EMAIL_FROM": "SATIM Monitoring <alerts@example.com>",
        "ALERT_EMAIL_TO": "admin@example.com", "FRONTEND_URL": "http://localhost:5173"}
PAN = re.compile(r"\d{4} \d{2}\*\* \*{4} \d{4}")
FORBIDDEN = ["masked_pan", "unique_cards", "fraud", "card number", KEY]

ACTION = {"X-SATIM-Action": "send-email-alert"}

needs_outputs = pytest.mark.skipif(not all((OUTPUTS / f).exists() for f in FILES + ("anomalies.csv",)),
                                   reason="incident outputs not generated yet")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="module")
def data():
    tables = load_incidents(OUTPUTS)
    return tables, load_anomalies(OUTPUTS)


@pytest.fixture(scope="module")
def baseline_data(v1_baseline_outputs):
    """
    The same tables built from the V1 baseline detector (conftest.py). The production detector (D-039) raises no
    S5 alert, so outputs/ holds no MERCHANT_ATYPICAL incident; the baseline output does, so the "atypical
    incidents are informational and never emailed" rule is still checked on real data instead of skipping.
    """
    return load_incidents(v1_baseline_outputs), load_anomalies(v1_baseline_outputs)


def alert_for(data, incident_type=None, split="test", eligible=True):
    tables, anomalies = data
    rows = tables.incidents[(tables.incidents["split"] == split)]
    if incident_type:
        rows = rows[rows["incident_type"] == incident_type]
    for _, row in rows.iterrows():
        alert = build_alert(row, tables.members, anomalies)
        if alert.eligible == eligible:
            return alert
    pytest.skip(f"no {incident_type or 'eligible'} incident in {split}")


class FakeSender:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def __call__(self, config, subject, html, text, idempotency_key=None):
        self.calls.append({"to": config.recipients, "subject": subject, "html": html, "text": text,
                           "key": idempotency_key})
        if self.fail:
            raise DeliveryError(self.fail, status=500)
        return Delivery(provider_id=f"msg_{len(self.calls)}")


# ---------------------------------------------------------------- configuration

def test_missing_configuration_names_the_variables_without_values():
    with pytest.raises(ConfigError) as err:
        load_config({})
    assert err.value.missing == ["RESEND_API_KEY", "ALERT_EMAIL_FROM", "ALERT_EMAIL_TO"]
    status = config_status({"RESEND_API_KEY": KEY})
    assert status["configured"] is False and status["missing"] == ["ALERT_EMAIL_FROM", "ALERT_EMAIL_TO"]
    assert KEY not in json.dumps(status)


@pytest.mark.parametrize("change, problem", [
    ({"ALERT_EMAIL_TO": "not-an-address"}, "ALERT_EMAIL_TO"),
    ({"ALERT_EMAIL_TO": "a@example.com, bad"}, "ALERT_EMAIL_TO"),
    ({"ALERT_EMAIL_TO": ",".join(f"u{i}@example.com" for i in range(6))}, "more than 5"),
    ({"ALERT_EMAIL_FROM": "SATIM <no-at-sign>"}, "ALERT_EMAIL_FROM"),
    ({"FRONTEND_URL": "javascript:alert(1)"}, "FRONTEND_URL"),
    ({"RESEND_API_KEY": "has space key"}, "RESEND_API_KEY"),
    ({"ALERT_AUTO_MIN_SEVERITY": "medium"}, "ALERT_AUTO_MIN_SEVERITY"),
])
def test_invalid_configuration_is_rejected_clearly(change, problem):
    with pytest.raises(ConfigError) as err:
        load_config(GOOD | change)
    assert problem in str(err.value)
    assert KEY not in str(err.value)


def test_valid_configuration_and_masked_status():
    config = load_config(GOOD | {"ALERT_EMAIL_TO": "admin@example.com, ops@example.org"})
    assert config.recipients == ("admin@example.com", "ops@example.org")
    assert config.auto_send is False and config.auto_min_severity == "critical"
    assert KEY not in repr(config)
    status = config_status(GOOD)
    assert status["configured"] and status["recipients"] == ["a***@example.com"]
    assert mask("admin@example.com") == "a***@example.com"


# ---------------------------------------------------------------- content and template

@needs_outputs
def test_template_contains_the_required_fields_and_historical_warning(data):
    alert = alert_for(data, "MERCHANT_INTERRUPTION")
    subject, html, text = render(alert, "http://localhost:5173")
    assert alert.severity in ("critical", "high")
    for body in (html, text):
        assert "Historical evaluation alert" in body and "not a real-time alert" in body
        assert alert.incident_id in body and alert.type_label in body and alert.merchants[0] in body
        assert alert.severity.capitalize() in body
        assert f"http://localhost:5173/incidents/{alert.incident_id}" in body
    assert EVALUATION_WARNING in text
    assert EVALUATION_WARNING == ("Historical evaluation alert — this incident was identified in the evaluation "
                                  "dataset and is not a real-time alert.")
    assert subject.startswith("[Historical evaluation]") and alert.incident_id in subject
    assert alert.evidence and alert.evidence.split(":")[0] in html
    assert alert.explanation and alert.explanation[:40] in text


@needs_outputs
def test_emails_contain_no_card_or_sensitive_data(data):
    tables, anomalies = data
    for _, row in tables.incidents.iterrows():
        subject, html, text = render(build_alert(row, tables.members, anomalies), "http://localhost:5173")
        for body in (subject, html, text):
            assert not PAN.search(body)
            for word in FORBIDDEN:
                assert word.lower() not in body.lower(), (row["incident_id"], word)
        assert "not a real-time alert" in html and "not a real-time alert" in text


@needs_outputs
def test_values_are_html_escaped(data):
    tables, anomalies = data
    row = tables.incidents.iloc[0].copy()
    row["merchant_ids"] = "<script>x</script>"
    _, html, _ = render(build_alert(row, tables.members, anomalies), "http://localhost:5173")
    assert "<script>" not in html and "&lt;script&gt;" in html


@needs_outputs
def test_shared_incident_wording_and_informational_incidents(data, baseline_data):
    tables, anomalies = data
    if (tables.incidents["scope"] == "shared").any():
        shared = alert_for(data, "CHANNEL_REJECTION")
        _, html, _ = render(shared, "http://localhost:5173")
        assert "possible shared incident" in html.lower() and "does not establish a common cause" in html
    # Every atypical incident is informational, on any output: none in the current outputs (D-039) ...
    for source_tables, source_anomalies in ((tables, anomalies), baseline_data):
        for _, row in source_tables.incidents[source_tables.incidents["incident_type"] == "MERCHANT_ATYPICAL"].iterrows():
            assert not build_alert(row, source_tables.members, source_anomalies).eligible, row["incident_id"]
    # ... and on the V1 baseline output, where such incidents do exist, the rule is checked on a real one.
    atypical = alert_for(baseline_data, "MERCHANT_ATYPICAL", eligible=False)
    assert atypical.severity is None and atypical.evidence is None
    assert "informational" in atypical.ineligible_reason


@needs_outputs
def test_identity_does_not_depend_on_the_incident_number(data):
    tables, _ = data
    row = tables.incidents.iloc[0].copy()
    before = incident_identity(row)
    row["incident_id"] = "INC-999"
    assert incident_identity(row) == before and "INC-" not in before


# ---------------------------------------------------------------- provider

def _response(payload: dict):
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    return R(json.dumps(payload).encode())


def test_provider_success_sends_the_expected_request():
    config = load_config(GOOD)
    seen = {}

    def opener(request, timeout):
        seen.update(url=request.full_url, headers=dict(request.header_items()), body=json.loads(request.data), timeout=timeout)
        return _response({"id": "abc-123"})

    delivery = send_email(config, "S", "<p>h</p>", "t", idempotency_key="inc:x", opener=opener)
    assert delivery.provider_id == "abc-123"
    assert seen["url"] == "https://api.resend.com/emails" and seen["timeout"] > 0
    assert seen["body"] == {"from": GOOD["ALERT_EMAIL_FROM"], "to": ["admin@example.com"], "subject": "S",
                            "html": "<p>h</p>", "text": "t"}
    assert seen["headers"]["Authorization"] == f"Bearer {KEY}" and seen["headers"]["Idempotency-key"] == "inc:x"


def test_provider_failure_is_reported_without_the_key():
    config = load_config(GOOD)

    def refused(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {},
                                     io.BytesIO(json.dumps({"message": f"bad key {KEY}"}).encode()))

    with pytest.raises(DeliveryError) as err:
        send_email(config, "S", "h", "t", opener=refused)
    assert err.value.status == 403 and "HTTP 403" in str(err.value) and KEY not in str(err.value)
    # The provider's own text (it can contain account details) never reaches the operator.
    assert "bad key" not in str(err.value) and "verified in Resend" in str(err.value)

    def offline(request, timeout):
        raise urllib.error.URLError("no route")

    with pytest.raises(DeliveryError, match="could not be reached"):
        send_email(config, "S", "h", "t", opener=offline)
    with pytest.raises(DeliveryError, match="did not confirm"):
        send_email(config, "S", "h", "t", opener=lambda r, timeout: _response({}))


# ---------------------------------------------------------------- API

@pytest.fixture
def client():
    app = create_app()
    app.state.email_sender = FakeSender()
    return TestClient(app), app.state.email_sender


@needs_outputs
def test_status_endpoint_never_exposes_secrets(client, monkeypatch):
    c, _ = client
    assert c.get("/api/alerts/email/status").json()["configured"] is False
    for k, v in GOOD.items():
        monkeypatch.setenv(k, v)
    body = c.get("/api/alerts/email/status").json()
    assert body["configured"] is True and body["recipients"] == ["a***@example.com"]
    assert KEY not in json.dumps(body) and "admin@example.com" not in json.dumps(body)


@needs_outputs
def test_send_endpoint_without_configuration_returns_503_and_sends_nothing(client, data):
    c, sender = client
    alert = alert_for(data)
    response = c.post(f"/api/incidents/{alert.incident_id}/email-alert", headers=ACTION)
    assert response.status_code == 503 and "RESEND_API_KEY" in response.json()["detail"]
    assert sender.calls == []


@needs_outputs
def test_send_endpoint_requires_the_dashboard_header(client, data, monkeypatch):
    c, sender = client
    for k, v in GOOD.items():
        monkeypatch.setenv(k, v)
    url = f"/api/incidents/{alert_for(data).incident_id}/email-alert"
    for headers in ({}, {"X-SATIM-Action": "something-else"}):
        response = c.post(url, headers=headers)
        assert response.status_code == 403 and "dashboard" in response.json()["detail"]
    assert sender.calls == []


def test_browser_preflight_allows_the_dashboard_and_rejects_other_sites(client):
    c, _ = client
    ask = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-satim-action"}
    ok = c.options("/api/incidents/INC-001/email-alert", headers={"Origin": "http://localhost:5173"} | ask)
    assert ok.status_code == 200 and ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    other = c.options("/api/incidents/INC-001/email-alert", headers={"Origin": "https://evil.example"} | ask)
    assert other.status_code == 400 and "access-control-allow-origin" not in other.headers


@needs_outputs
def test_cooldown_and_hourly_cap_return_429(client, data, monkeypatch):
    c, sender = client
    for k, v in GOOD.items():
        monkeypatch.setenv(k, v)
    tables, anomalies = data
    eligible = [a for _, r in tables.incidents.iterrows() if (a := build_alert(r, tables.members, anomalies)).eligible]
    first = eligible[0].incident_id
    assert c.post(f"/api/incidents/{first}/email-alert", headers=ACTION).status_code == 200
    again = c.post(f"/api/incidents/{first}/email-alert", headers=ACTION)
    assert again.status_code == 429 and int(again.headers["Retry-After"]) > 0 and "minutes ago" in again.json()["detail"]
    assert len(sender.calls) == 1
    c.app.state.email_limiter = SendLimiter(cooldown=0, hourly_cap=2)
    codes = [c.post(f"/api/incidents/{a.incident_id}/email-alert", headers=ACTION).status_code for a in eligible[:3]]
    assert codes == [200, 200, 429] and len(sender.calls) == 3


def test_limiter_allows_again_after_the_cooldown():
    now = [0.0]
    limiter = SendLimiter(cooldown=600, hourly_cap=20, clock=lambda: now[0])
    assert limiter.wait_seconds("INC-1") is None
    limiter.record("INC-1")
    assert limiter.wait_seconds("INC-1")[0] > 0 and limiter.wait_seconds("INC-2") is None
    now[0] = 601
    assert limiter.wait_seconds("INC-1") is None


@needs_outputs
def test_send_endpoint_success_uses_only_configured_recipients(client, data, monkeypatch):
    c, sender = client
    for k, v in GOOD.items():
        monkeypatch.setenv(k, v)
    alert = alert_for(data)
    response = c.post(f"/api/incidents/{alert.incident_id}/email-alert", json={"to": "attacker@evil.example"},
                      params={"to": "attacker@evil.example"}, headers=ACTION)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "sent" and body["incident_id"] == alert.incident_id and body["historical"] is True
    assert body["recipients"] == ["a***@example.com"] and body["provider_id"] == "msg_1"
    assert len(sender.calls) == 1 and sender.calls[0]["to"] == ("admin@example.com",)
    assert "attacker" not in json.dumps(sender.calls[0], default=str)
    assert KEY not in response.text


@needs_outputs
def test_send_endpoint_provider_failure_returns_502(client, data, monkeypatch):
    c, _ = client
    for k, v in GOOD.items():
        monkeypatch.setenv(k, v)
    c.app.state.email_sender = FakeSender(fail="The email provider refused the alert (HTTP 500): down")
    response = c.post(f"/api/incidents/{alert_for(data).incident_id}/email-alert", headers=ACTION)
    assert response.status_code == 502 and "refused" in response.json()["detail"]


@needs_outputs
def test_send_endpoint_rejects_informational_and_unknown_incidents(client, baseline_data, v1_baseline_outputs,
                                                                   monkeypatch):
    c, sender = client
    for k, v in GOOD.items():
        monkeypatch.setenv(k, v)
    # An atypical incident exists only in the V1 baseline output (see baseline_data), so the API reads that folder.
    c.app.state.outputs_dir = v1_baseline_outputs
    atypical = alert_for(baseline_data, "MERCHANT_ATYPICAL", eligible=False)
    assert c.post(f"/api/incidents/{atypical.incident_id}/email-alert", headers=ACTION).status_code == 409
    assert c.post("/api/incidents/INC-999/email-alert", headers=ACTION).status_code == 404
    assert sender.calls == []


@needs_outputs
def test_preview_renders_without_configuration_or_sending(client, data):
    c, sender = client
    response = c.get(f"/api/incidents/{alert_for(data).incident_id}/email-alert/preview")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/html")
    assert "not a real-time alert" in response.text and sender.calls == []


def test_existing_get_endpoints_still_work_and_cors_allows_post(client):
    c, _ = client
    assert c.get("/api/health").status_code == 200
    pre = c.options("/api/alerts/email/status", headers={"Origin": "http://localhost:5173",
                                                          "Access-Control-Request-Method": "POST"})
    assert "POST" in pre.headers.get("access-control-allow-methods", "")


# ---------------------------------------------------------------- automatic stage

@needs_outputs
def test_automatic_alerts_baseline_then_only_new_incidents_once(data, tmp_path):
    tables, anomalies = data
    config = load_config(GOOD | {"ALERT_AUTO_SEND": "true", "ALERT_STATE_FILE": str(tmp_path / "state.json")})
    sender = FakeSender()
    first = auto.run(config, tables.incidents, tables.members, anomalies, sender=sender)
    assert first["baseline"] == len(tables.incidents) and sender.calls == []      # never emails history

    # A genuinely new critical incident appears (same content as an existing one, later start date).
    critical = next(a for _, r in tables.incidents.iterrows()
                    if (a := build_alert(r, tables.members, anomalies)).eligible and a.severity == "critical")
    row = tables.incidents[tables.incidents["incident_id"] == critical.incident_id].iloc[0].copy()
    new_row = row.copy()
    new_row["start_date"] = new_row["end_date"] = "2026-11-14"
    new_row["incident_id"] = "INC-900"
    members = pd.concat([tables.members, tables.members[tables.members["incident_id"] == row["incident_id"]]
                         .assign(incident_id="INC-900")], ignore_index=True)
    incidents = tables.incidents.copy()
    incidents.loc[len(incidents)] = new_row

    second = auto.run(config, incidents, members, anomalies, sender=sender)
    assert second["sent"] == ["INC-900"] and len(sender.calls) == 1
    assert sender.calls[0]["key"] == incident_identity(new_row)

    # Rerun (even after renumbering): nothing is sent again.
    renumbered = incidents.assign(incident_id=incidents["incident_id"].str.replace("INC-900", "INC-901"))
    third = auto.run(config, renumbered, members.assign(incident_id=members["incident_id"].str.replace("INC-900", "INC-901")),
                     anomalies, sender=sender)
    assert third["sent"] == [] and len(sender.calls) == 1


@needs_outputs
def test_automatic_alerts_failure_is_retried_and_never_raises(data, tmp_path):
    tables, anomalies = data
    config = load_config(GOOD | {"ALERT_AUTO_SEND": "true", "ALERT_STATE_FILE": str(tmp_path / "state.json"),
                                 "ALERT_AUTO_MIN_SEVERITY": "high"})
    auto.save_state(config.state_file, {"version": 1, "seen": [], "sent": {}})   # no baseline: all are new
    failing = FakeSender(fail="provider down")
    summary = auto.run(config, tables.incidents, tables.members, anomalies, sender=failing)
    assert summary["sent"] == [] and summary["failed"]
    ok = FakeSender()
    retry = auto.run(config, tables.incidents, tables.members, anomalies, sender=ok)
    assert len(retry["sent"]) == len(summary["failed"])                            # failures retried once
    assert auto.run(config, tables.incidents, tables.members, anomalies, sender=ok)["sent"] == []


class CrashAfterFirst(FakeSender):
    """Sends one email, then the process 'crashes' (an unexpected error, not a delivery failure)."""

    def __call__(self, *args, **kwargs):
        if self.calls:
            raise RuntimeError("process killed")
        return super().__call__(*args, **kwargs)


def _new_incidents(tables, count, start="2026-11-14"):
    """`count` copies of existing eligible incidents, moved to a new data day (genuinely new)."""
    incidents, members = tables.incidents.copy(), tables.members
    sources = tables.incidents[tables.incidents["incident_type"] == "MERCHANT_INTERRUPTION"].head(count)
    for k, (_, row) in enumerate(sources.iterrows()):
        new = row.copy()
        new["incident_id"], new["start_date"], new["end_date"] = f"INC-{950 + k}", start, start
        incidents.loc[len(incidents)] = new
        members = pd.concat([members, tables.members[tables.members["incident_id"] == row["incident_id"]]
                             .assign(incident_id=f"INC-{950 + k}")], ignore_index=True)
    return incidents, members


@needs_outputs
def test_automatic_alerts_record_each_send_immediately_so_a_crash_never_resends(data, tmp_path):
    tables, anomalies = data
    config = load_config(GOOD | {"ALERT_AUTO_SEND": "true", "ALERT_STATE_FILE": str(tmp_path / "state.json"),
                                 "ALERT_AUTO_MIN_SEVERITY": "high"})
    auto.run(config, tables.incidents, tables.members, anomalies, sender=FakeSender())          # baseline
    incidents, members = _new_incidents(tables, 2)
    crashing = CrashAfterFirst()
    with pytest.raises(RuntimeError):
        auto.run(config, incidents, members, anomalies, sender=crashing)
    assert len(crashing.calls) == 1
    assert not config.state_file.with_suffix(".lock").exists()                                  # lock released
    after = FakeSender()
    summary = auto.run(config, incidents, members, anomalies, sender=after)
    assert len(after.calls) == 1 and len(summary["sent"]) == 1                                  # only the unsent one
    assert {c["key"] for c in crashing.calls}.isdisjoint({c["key"] for c in after.calls})


@needs_outputs
def test_regenerated_incidents_on_old_dates_are_never_emailed(data, tmp_path):
    tables, anomalies = data
    config = load_config(GOOD | {"ALERT_AUTO_SEND": "true", "ALERT_STATE_FILE": str(tmp_path / "state.json"),
                                 "ALERT_AUTO_MIN_SEVERITY": "high"})
    auto.run(config, tables.incidents, tables.members, anomalies, sender=FakeSender())          # baseline
    # A rerun on changed data moves an old incident's start date: new identity, but historical dates.
    regenerated = tables.incidents.copy()
    idx = regenerated.index[regenerated["incident_type"] == "MERCHANT_INTERRUPTION"][0]
    regenerated.loc[idx, "start_date"] = "2026-10-26"
    sender = FakeSender()
    summary = auto.run(config, regenerated, tables.members, anomalies, sender=sender)
    assert sender.calls == [] and summary["regenerated"] == 1


@needs_outputs
def test_a_second_concurrent_run_is_refused(data, tmp_path):
    tables, anomalies = data
    config = load_config(GOOD | {"ALERT_AUTO_SEND": "true", "ALERT_STATE_FILE": str(tmp_path / "state.json")})
    with auto.StateLock(config.state_file):
        with pytest.raises(auto.Busy):
            auto.run(config, tables.incidents, tables.members, anomalies, sender=FakeSender())


def test_automatic_stage_is_off_by_default_and_exits_zero(capsys):
    assert auto.main() == 0
    assert "skipped" in capsys.readouterr().out
