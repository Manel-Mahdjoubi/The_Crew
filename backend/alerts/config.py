"""
Email-alert configuration, read from environment variables only (never from code or the frontend).

    RESEND_API_KEY           Resend API key (secret; never logged or returned)
    ALERT_EMAIL_FROM         sender, e.g. "SATIM Monitoring <alerts@your-verified-domain.com>"
    ALERT_EMAIL_TO           administrator recipient(s), comma-separated (at most 5)
    FRONTEND_URL             dashboard base URL for the incident link (default http://localhost:5173)
    ALERT_AUTO_SEND          "true" to enable the automatic pipeline stage (default: off)
    ALERT_AUTO_MIN_SEVERITY  "critical" (default) or "high"
    ALERT_STATE_FILE         where the automatic stage remembers seen incidents (default backend/alerts/state/sent_alerts.json)
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FRONTEND_URL = "http://localhost:5173"
DEFAULT_STATE_FILE = ROOT / "backend" / "alerts" / "state" / "sent_alerts.json"
REQUIRED = ("RESEND_API_KEY", "ALERT_EMAIL_FROM", "ALERT_EMAIL_TO")
SEVERITY_LEVELS = ("critical", "high")
MAX_RECIPIENTS = 5

_ADDRESS = re.compile(r"^[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[A-Za-z]{2,}$")
_NAMED = re.compile(r"^[^<>\"]{1,80}<\s*([^<>\s]+)\s*>$")


class ConfigError(RuntimeError):
    """Email alerts are not configured, or configured with invalid values. The message names the
    variables involved but never contains their secret values."""

    def __init__(self, message: str, missing: list[str] | None = None, problems: list[str] | None = None):
        super().__init__(message)
        self.missing = missing or []
        self.problems = problems or []


@dataclass(frozen=True)
class EmailConfig:
    api_key: str = field(repr=False)            # never shown in repr/logs
    sender: str
    recipients: tuple[str, ...]
    frontend_url: str
    auto_send: bool
    auto_min_severity: str
    state_file: Path


def _address(value: str) -> str | None:
    """The bare address of "a@b.c" or "Name <a@b.c>", or None if invalid."""
    value = value.strip()
    named = _NAMED.match(value)
    bare = named.group(1) if named else value
    return bare if _ADDRESS.match(bare) else None


def mask(address: str) -> str:
    """a***@example.com: enough for an operator to recognise the recipient."""
    local, _, domain = address.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


def load_config(env=None) -> EmailConfig:
    env = os.environ if env is None else env
    get = lambda name: (env.get(name) or "").strip()
    missing = [name for name in REQUIRED if not get(name)]
    if missing:
        raise ConfigError(f"Email alerts are not configured on the server: set {', '.join(missing)} "
                          "(see .env.example).", missing=missing)
    problems = []
    key = get("RESEND_API_KEY")
    if any(c.isspace() for c in key) or len(key) < 8:
        problems.append("RESEND_API_KEY does not look like an API key")
    if _address(get("ALERT_EMAIL_FROM")) is None:
        problems.append("ALERT_EMAIL_FROM is not a valid sender address")
    raw_to = [p for p in get("ALERT_EMAIL_TO").split(",") if p.strip()]
    recipients = tuple(a for a in (_address(p) for p in raw_to) if a)
    if not raw_to or len(recipients) != len(raw_to):
        problems.append("ALERT_EMAIL_TO must be a comma-separated list of valid addresses")
    if len(raw_to) > MAX_RECIPIENTS:
        problems.append(f"ALERT_EMAIL_TO has more than {MAX_RECIPIENTS} recipients")
    frontend = get("FRONTEND_URL") or DEFAULT_FRONTEND_URL
    if not re.match(r"^https?://[^\s/]+", frontend):
        problems.append("FRONTEND_URL must start with http:// or https://")
    severity = (get("ALERT_AUTO_MIN_SEVERITY") or "critical").lower()
    if severity not in SEVERITY_LEVELS:
        problems.append("ALERT_AUTO_MIN_SEVERITY must be 'critical' or 'high'")
    if problems:
        raise ConfigError("Email alerts are configured with invalid values: " + "; ".join(problems) + ".",
                          problems=problems)
    return EmailConfig(
        api_key=key, sender=get("ALERT_EMAIL_FROM"), recipients=recipients,
        frontend_url=frontend.rstrip("/"),
        auto_send=get("ALERT_AUTO_SEND").lower() in ("1", "true", "yes", "on"),
        auto_min_severity=severity,
        state_file=Path(get("ALERT_STATE_FILE")) if get("ALERT_STATE_FILE") else DEFAULT_STATE_FILE,
    )


def config_status(env=None) -> dict:
    """Safe summary for the API and logs: never includes the API key or full addresses."""
    try:
        config = load_config(env)
    except ConfigError as exc:
        return {"configured": False, "message": str(exc), "missing": exc.missing, "problems": exc.problems,
                "recipients": [], "auto_send": False, "provider": "resend"}
    return {"configured": True, "message": "Email alerts are configured.", "missing": [], "problems": [],
            "recipients": [mask(r) for r in config.recipients], "auto_send": config.auto_send, "provider": "resend"}
