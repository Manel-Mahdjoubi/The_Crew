"""
Incident alert email: subject, HTML (table layout with inline styles, as email clients require)
and a plain-text alternative. Every value is HTML-escaped. Wording rules: historical data is never
described as live; a shared incident is "possible"; no card data; no causal claims.
"""

from datetime import date
from html import escape
from urllib.parse import quote

from .content import STATUS_LABELS, IncidentAlert

EVALUATION_WARNING = ("Historical evaluation alert — this incident was identified in the evaluation dataset "
                      "and is not a real-time alert.")
HISTORY_WARNING = ("Historical alert — this incident was identified in the history (training) period of the "
                   "dataset and is not a real-time alert.")
SEVERITY_COLORS = {"critical": ("#B42318", "#FFFFFF"), "high": ("#FBEFE2", "#7A4108")}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def date_range(start: str, end: str) -> str:
    if start == end:
        return _day(start)
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    if (s.year, s.month) == (e.year, e.month):
        return f"{s.day}–{_day(end)}"
    return f"{_day(start)} – {_day(end)}"


def warning(alert: IncidentAlert) -> str:
    return EVALUATION_WARNING if alert.split == "test" else HISTORY_WARNING


def incident_url(alert: IncidentAlert, frontend_url: str) -> str:
    return f"{frontend_url.rstrip('/')}/incidents/{quote(alert.incident_id)}"


def subject(alert: IncidentAlert) -> str:
    who = alert.merchants[0] if len(alert.merchants) == 1 else f"{len(alert.merchants)} merchants"
    severity = (alert.severity or "informational").capitalize()
    prefix = "[Historical evaluation]" if alert.split == "test" else "[Historical]"
    return f"{prefix} {severity} · {alert.type_label} · {who} · {alert.incident_id}"


def _rows(alert: IncidentAlert) -> list[tuple[str, str]]:
    rows = [
        ("Incident reference", alert.incident_id),
        ("Severity", (alert.severity or "informational").capitalize()),
        ("Incident type", alert.type_label + (" (possible shared incident)" if alert.scope == "shared" else "")),
        ("Affected merchant(s)", ", ".join(alert.merchants)),
    ]
    if alert.channels:
        rows.append(("Payment channel", alert.channels))
    rows += [
        ("Incident date(s)", date_range(alert.start_date, alert.end_date)),
        ("Dataset period", alert.period_label),
        ("Status on the last data day", STATUS_LABELS.get(alert.status, alert.status or "n/a")
         + (f" — {alert.status_reason}" if alert.status_reason else "")),
    ]
    if alert.evidence:
        rows.append(("Evidence", alert.evidence + (f" ({alert.reference_note})" if alert.reference_note else "")))
    if alert.explanation:
        rows.append(("Explanation (strongest flagged day)", alert.explanation))
    if alert.estimated_affected_transactions is not None:
        rows.append(("Estimated affected transactions",
                     f"about {alert.estimated_affected_transactions:,.0f} (approximate; not a financial loss)"))
    if alert.suggested_action:
        rows.append(("Suggested first check", alert.suggested_action + " (suggestion; roles are not confirmed)"))
    return rows


def render_text(alert: IncidentAlert, frontend_url: str) -> str:
    lines = [warning(alert), "", subject(alert), ""]
    lines += [f"{label}: {value}" for label, value in _rows(alert)]
    if alert.scope == "shared":
        lines += ["", "These merchants were flagged on the same day with shared evidence. Daily data does not "
                      "establish a common cause."]
    lines += ["", f"Open the incident: {incident_url(alert, frontend_url)}", "",
              "Sent by the SATIM anomaly monitoring prototype from historical daily aggregates. "
              "No card data is included."]
    return "\n".join(lines)


def render_html(alert: IncidentAlert, frontend_url: str) -> str:
    sev_bg, sev_fg = SEVERITY_COLORS.get(alert.severity or "", ("#F3F5F8", "#3A4556"))
    url = escape(incident_url(alert, frontend_url), quote=True)
    rows = "".join(
        f'<tr><td style="padding:10px 0;border-top:1px solid #E8ECF1;width:38%;vertical-align:top;'
        f'color:#566173;font-size:13px;">{escape(label)}</td>'
        f'<td style="padding:10px 0 10px 12px;border-top:1px solid #E8ECF1;vertical-align:top;'
        f'color:#1C2532;font-size:14px;line-height:1.45;">{escape(value)}</td></tr>'
        for label, value in _rows(alert))
    shared = ("" if alert.scope != "shared" else
              '<p style="margin:16px 0 0;padding:10px 12px;border:1px solid #C9CEEB;background:#E9EBF6;'
              'color:#3F4FA0;font-size:13px;line-height:1.45;border-radius:4px;">Possible shared incident: these '
              "merchants were flagged on the same day with shared evidence. Daily data does not establish a "
              "common cause.</p>")
    title = escape(f"{alert.type_label} · " + (alert.merchants[0] if len(alert.merchants) == 1
                                                else f"{len(alert.merchants)} merchants"))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>{escape(subject(alert))}</title></head>
<body style="margin:0;padding:0;background:#F3F5F8;font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F3F5F8;"><tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#FFFFFF;border:1px solid #D8DEE6;border-radius:6px;">
<tr><td style="background:#1C2532;padding:14px 24px;border-radius:6px 6px 0 0;">
<span style="color:#FFFFFF;font-size:15px;font-weight:600;letter-spacing:.01em;">SATIM</span>
<span style="color:#9AA5B4;font-size:13px;">&nbsp;·&nbsp;Payment operations desk — incident alert</span></td></tr>
<tr><td style="padding:20px 24px 0;">
<p style="margin:0;padding:10px 12px;border:1px solid #EBC9A6;background:#FBEFE2;color:#7A4108;font-size:13px;line-height:1.45;border-radius:4px;"><strong>{escape(warning(alert))}</strong></p>
</td></tr>
<tr><td style="padding:20px 24px 4px;">
<span style="display:inline-block;padding:3px 8px;border-radius:3px;background:{sev_bg};color:{sev_fg};font-size:12px;font-weight:600;">{escape((alert.severity or "informational").capitalize())}</span>
<span style="color:#566173;font-size:13px;">&nbsp;{escape(alert.incident_id)} · {escape(date_range(alert.start_date, alert.end_date))}</span>
<h1 style="margin:10px 0 0;color:#1C2532;font-size:20px;line-height:1.3;font-weight:600;">{title}</h1>
</td></tr>
<tr><td style="padding:8px 24px 0;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{rows}</table>{shared}</td></tr>
<tr><td style="padding:22px 24px 26px;">
<a href="{url}" style="display:inline-block;background:#0E6B68;color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:10px 16px;border-radius:4px;">Open the incident in the dashboard</a>
<p style="margin:10px 0 0;color:#566173;font-size:12px;word-break:break-all;">{url}</p>
</td></tr>
<tr><td style="padding:14px 24px;border-top:1px solid #E8ECF1;color:#566173;font-size:12px;line-height:1.5;">
Sent by the SATIM anomaly monitoring prototype from historical daily aggregates (data through the end of the evaluation dataset). No card data is included in this message.
</td></tr>
</table></td></tr></table></body></html>"""


def render(alert: IncidentAlert, frontend_url: str) -> tuple[str, str, str]:
    return subject(alert), render_html(alert, frontend_url), render_text(alert, frontend_url)
