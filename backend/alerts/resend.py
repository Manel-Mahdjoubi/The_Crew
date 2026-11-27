"""
Send one email through Resend's HTTPS API (https://resend.com/docs/api-reference/emails/send-email),
using only the standard library. The API key is sent in the Authorization header and is never
logged, raised or returned. Tests replace `opener` so they never reach the network.
"""

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass

from .config import EmailConfig

RESEND_URL = "https://api.resend.com/emails"
TIMEOUT_SECONDS = 15
log = logging.getLogger("satim.alerts")


class DeliveryError(RuntimeError):
    """The provider refused or could not be reached. The message is safe to show to an operator."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Delivery:
    provider_id: str


def _safe(text: str, config: EmailConfig) -> str:
    """Provider text with the API key removed, in case a provider ever echoes it."""
    return text.replace(config.api_key, "[redacted]")[:300] if config.api_key else text[:300]


# What the operator sees. The provider's own text can contain account details (e.g. the Resend
# account's address), so it is written to the server log only, never returned to the browser.
HINTS = {
    401: "Check RESEND_API_KEY.",
    403: "Check RESEND_API_KEY, and that ALERT_EMAIL_FROM uses a domain verified in Resend "
         "(onboarding@resend.dev can only send to the Resend account's own address).",
    422: "Check ALERT_EMAIL_FROM and ALERT_EMAIL_TO.",
    429: "The provider's rate limit was reached; try again in a few minutes.",
}


def send_email(config: EmailConfig, subject: str, html: str, text: str, *,
               idempotency_key: str | None = None, opener=urllib.request.urlopen) -> Delivery:
    payload = {"from": config.sender, "to": list(config.recipients), "subject": subject, "html": html, "text": text}
    headers = {"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json",
               "User-Agent": "satim-monitoring-alerts/1.0"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key[:256]
    request = urllib.request.Request(RESEND_URL, data=json.dumps(payload).encode("utf-8"),
                                     headers=headers, method="POST")
    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:
            body = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8") or "{}").get("message") or exc.reason
        except (ValueError, AttributeError):
            detail = exc.reason
        log.warning("Email provider refused the alert (HTTP %s): %s", exc.code, _safe(str(detail), config))
        hint = HINTS.get(exc.code, "See the API log for the provider's message.")
        raise DeliveryError(f"The email provider refused the alert (HTTP {exc.code}). {hint}", status=exc.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.warning("Email provider unreachable: %s", type(exc).__name__)
        raise DeliveryError("The email provider could not be reached. Check the network connection and try again.") from None
    except ValueError:
        raise DeliveryError("The email provider returned an unreadable response.") from None
    provider_id = str(body.get("id") or "")
    if not provider_id:
        raise DeliveryError("The email provider did not confirm the message (no message id returned).")
    log.info("Email alert accepted by the provider (id %s)", provider_id)
    return Delivery(provider_id=provider_id)
