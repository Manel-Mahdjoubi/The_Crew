# backend/alerts — email alerts for incidents

An administrator can email an important incident from its page in the dashboard
("Send email alert"). An optional pipeline stage can also email genuinely new incidents.
The dataset is historical (it ends on 13 Nov 2026), so every email says:

> Historical evaluation alert — this incident was identified in the evaluation dataset and is not a real-time alert.

## Configure

Copy `.env.example` (repository root) to `.env` (git-ignored) and fill in:

| Variable | Required | Meaning |
|---|---|---|
| `RESEND_API_KEY` | yes | Resend API key. Secret: stays on the server, never logged or returned |
| `ALERT_EMAIL_FROM` | yes | Sender, on a domain verified in Resend (`onboarding@resend.dev` works only to your own Resend address) |
| `ALERT_EMAIL_TO` | yes | Administrator address(es), comma-separated, at most 5. The dashboard cannot choose recipients |
| `FRONTEND_URL` | no | Dashboard address for the incident link (default `http://localhost:5173`) |
| `ALERT_AUTO_SEND` | no | `true` enables the automatic pipeline stage (default off) |
| `ALERT_AUTO_MIN_SEVERITY` | no | `critical` (default) or `high` for the automatic stage |

Then start the API with the file: `uvicorn backend.api.main:app --reload --reload-dir backend --env-file .env`
(or set the variables in the shell). Without them, the dashboard shows which variables are missing and
the send endpoint returns **503**; nothing crashes.

## API

| Endpoint | |
|---|---|
| `GET /api/alerts/email/status` | Configured or not, missing variable *names*, masked recipients. Never the key |
| `GET /api/incidents/{id}/email-alert/preview` | The email as HTML. Sends nothing; works without configuration |
| `POST /api/incidents/{id}/email-alert` | Sends to `ALERT_EMAIL_TO`. No body; requires the header `X-SATIM-Action: send-email-alert`. **403** header missing, **404** unknown incident, **409** not eligible, **429** limit reached, **503** not configured or invalid, **502** provider failure |

Abuse protection (there are no user accounts):
- The required custom header makes browsers send a CORS preflight, which other websites fail
  (`SATIM_CORS_ORIGINS` lists the allowed dashboard origins), so a page on another site cannot trigger a send.
- At most one email per incident every 10 minutes and 20 per hour, per API process (in memory): **429** with `Retry-After`.
- Provider error text, which can contain account details, is written to the API log only; the dashboard
  gets a generic message with a hint.
- Keep the API on `127.0.0.1` (the default). Anyone who can reach it can press the button.

Eligible: incidents whose strongest seed day has Critical or High criticality. Atypical-pattern
(S5-only) incidents are informational (lower confidence) and are not emailed, as in the notification centre.

## Automatic stage (`auto.py`, pipeline stage 7)

Off unless `ALERT_AUTO_SEND=true`. Its **first run sends nothing**: it records every existing incident and
the last data date as seen, so a pipeline run never emails the historical dataset. Later runs email an
incident only if its identity (split, type, scope, merchants, start date; not the INC number, which E4
renumbers) was never seen, it **starts after the last data date already seen** (an incident that only looks
new because outputs were regenerated on old dates is recorded, not emailed), and its severity meets
`ALERT_AUTO_MIN_SEVERITY`. Each send is recorded immediately, so a crash never causes a resend; a failed
send is retried on the next run. A lock file stops two runs at once; the state is written atomically to
`backend/alerts/state/sent_alerts.json` (git-ignored, per machine). The stage always exits 0, so an email
problem never stops the pipeline.

## Content and privacy

Built only from the outputs the dashboard serves (`incidents.csv`, `incident_priority.csv`,
`incident_members.csv`, `anomalies.csv`): reference, severity, type, merchants, dates, period, status,
evidence, the strongest day's explanation, the approximate transaction estimate and the suggested first
check. No card data exists in these files and none is added; every value is HTML-escaped.

## Files

| File | Role |
|---|---|
| `config.py` | Reads and validates the environment; safe status summary |
| `content.py` | Incident → alert fields, identity, severity, eligibility |
| `template.py` | Subject, HTML and plain-text email |
| `resend.py` | Sends through Resend's HTTPS API (standard library only) |
| `auto.py` | Optional automatic stage |

Tests: `backend/tests/test_email_alerts.py` (the provider is always faked; no test sends a real email).
