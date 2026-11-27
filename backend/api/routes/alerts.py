"""
Email alerts for incidents (backend/alerts/).

    GET  /api/alerts/email/status                   is email configured? (no secrets, masked recipients)
    GET  /api/incidents/{incident_id}/email-alert/preview   the email as HTML, without sending
    POST /api/incidents/{incident_id}/email-alert           send it to the configured administrator(s)

Recipients come only from the server configuration (ALERT_EMAIL_TO); the request has no body and
cannot choose an address. Abuse protection:
- the POST requires the header `X-SATIM-Action: send-email-alert`. A custom header makes browsers send
  a CORS preflight, which other websites fail, so a page on another site cannot trigger a send;
- one email per incident every COOLDOWN_SECONDS and at most HOURLY_CAP emails per hour (in memory,
  per API process), answered with 429 and Retry-After.
The provider can be replaced on app.state.email_sender, and the limits on app.state.email_limiter (tests).
"""

import threading
import time
from collections import deque
from datetime import datetime, timezone

import pandas as pd
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ...alerts.config import ConfigError, DEFAULT_FRONTEND_URL, config_status, load_config, mask
from ...alerts.content import IncidentAlert, build_alert
from ...alerts.resend import DeliveryError, send_email
from ...alerts.template import render, render_html
from ..outputs.incidents import IncidentTables
from .anomalies import get_anomalies
from .incidents import get_incidents

router = APIRouter(prefix="/api", tags=["alerts"])

ACTION_HEADER, ACTION_VALUE = "X-SATIM-Action", "send-email-alert"
COOLDOWN_SECONDS = 600
HOURLY_CAP = 20


class SendLimiter:
    """Per-incident cooldown and a global hourly cap on successful sends (thread-safe, in memory)."""

    def __init__(self, cooldown: float = COOLDOWN_SECONDS, hourly_cap: int = HOURLY_CAP, clock=time.monotonic):
        self.cooldown, self.hourly_cap, self.clock = cooldown, hourly_cap, clock
        self.last_sent: dict[str, float] = {}
        self.recent: deque[float] = deque()
        self.lock = threading.Lock()

    def wait_seconds(self, incident_id: str) -> tuple[int, str] | None:
        """Seconds to wait and why, or None if a send is allowed now."""
        now = self.clock()
        with self.lock:
            while self.recent and now - self.recent[0] >= 3600:
                self.recent.popleft()
            last = self.last_sent.get(incident_id)
            if last is not None and now - last < self.cooldown:
                wait = int(self.cooldown - (now - last)) + 1
                return wait, f"This incident was emailed less than {int(self.cooldown // 60)} minutes ago"
            if len(self.recent) >= self.hourly_cap:
                return int(3600 - (now - self.recent[0])) + 1, f"The limit of {self.hourly_cap} email alerts per hour was reached"
        return None

    def record(self, incident_id: str) -> None:
        now = self.clock()
        with self.lock:
            self.last_sent[incident_id] = now
            self.recent.append(now)


def _limiter(request: Request) -> SendLimiter:
    state = request.app.state
    if getattr(state, "email_limiter", None) is None:
        state.email_limiter = SendLimiter()
    return state.email_limiter


class EmailStatus(BaseModel):
    configured: bool
    message: str
    missing: list[str] = Field(description="Names of missing environment variables (never their values)")
    problems: list[str]
    recipients: list[str] = Field(description="Masked administrator addresses, e.g. a***@example.com")
    auto_send: bool
    provider: str


class EmailSent(BaseModel):
    status: str
    incident_id: str
    severity: str
    recipients: list[str] = Field(description="Masked addresses")
    provider_id: str
    sent_at: str
    historical: bool = Field(description="Always true for this dataset: the email says it is not a real-time alert")


def _alert(incident_id: str, tables: IncidentTables | None, anomalies: pd.DataFrame | None) -> IncidentAlert:
    if tables is None:
        raise HTTPException(status_code=404, detail="incident outputs do not exist yet. Run: python backend/pipeline.py")
    match = tables.incidents[tables.incidents["incident_id"] == incident_id]
    if match.empty:
        raise HTTPException(status_code=404, detail=f"unknown incident_id '{incident_id}'")
    return build_alert(match.iloc[0], tables.members, anomalies)


@router.get("/alerts/email/status", response_model=EmailStatus, summary="Email alert configuration (no secrets)")
def email_status():
    return config_status()


@router.get("/incidents/{incident_id}/email-alert/preview", response_class=HTMLResponse,
            summary="Preview an incident's alert email (nothing is sent)")
def preview_email(incident_id: str, tables: IncidentTables | None = Depends(get_incidents),
                  anomalies: pd.DataFrame | None = Depends(get_anomalies)):
    alert = _alert(incident_id, tables, anomalies)
    try:
        frontend = load_config().frontend_url
    except ConfigError:
        frontend = DEFAULT_FRONTEND_URL
    return HTMLResponse(render_html(alert, frontend), headers={"Cache-Control": "no-store"})


@router.post("/incidents/{incident_id}/email-alert", response_model=EmailSent,
             summary="Send an incident's alert email to the configured administrator(s)")
def send_incident_email(incident_id: str, request: Request, tables: IncidentTables | None = Depends(get_incidents),
                        anomalies: pd.DataFrame | None = Depends(get_anomalies),
                        action: str | None = Header(None, alias=ACTION_HEADER)):
    if action != ACTION_VALUE:
        raise HTTPException(status_code=403, detail=f"Missing {ACTION_HEADER} header: email alerts can only be "
                                                    "sent from the dashboard.")
    alert = _alert(incident_id, tables, anomalies)
    if not alert.eligible:
        raise HTTPException(status_code=409, detail=alert.ineligible_reason)
    try:
        config = load_config()
    except ConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    limiter = _limiter(request)
    blocked = limiter.wait_seconds(alert.incident_id)
    if blocked:
        wait, reason = blocked
        raise HTTPException(status_code=429, headers={"Retry-After": str(wait)},
                            detail=f"{reason}; try again in about {max(1, round(wait / 60))} minute(s).")
    subject, html, text = render(alert, config.frontend_url)
    sender = getattr(request.app.state, "email_sender", None) or send_email
    try:
        delivery = sender(config, subject, html, text)
    except DeliveryError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    limiter.record(alert.incident_id)
    return EmailSent(status="sent", incident_id=alert.incident_id, severity=alert.severity or "",
                     recipients=[mask(r) for r in config.recipients], provider_id=delivery.provider_id,
                     sent_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), historical=True)
