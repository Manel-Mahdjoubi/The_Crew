# frontend — Payment operations desk

React + TypeScript + Vite dashboard over the backend API. It answers one question first:
**what needs attention, and why?** Every number comes from the API; nothing is mocked or hard-coded.

## Run

Two processes, two terminals. `npm run dev` does **not** start the API.

```bash
# 1. backend: from the REPOSITORY ROOT (needs backend/requirements.txt installed); keep it running
uvicorn backend.api.main:app --reload --reload-dir backend    # http://127.0.0.1:8000

# 2. frontend: from this folder
npm install
npm run dev                                                   # http://localhost:5173
```

The API URL comes from `VITE_API_BASE_URL`, read only in `src/api/client.ts` (default
`http://127.0.0.1:8000`; copy `.env.example` to `.env.local` to change it). The default is IPv4 on
purpose: uvicorn listens on `127.0.0.1`, and on some machines `localhost` resolves to IPv6 (`::1`)
first. The backend's CORS allows `http://localhost:5173` and `http://127.0.0.1:5173`, so keep port 5173.

If the API is not running, a banner names the command above, the API is re-checked every 4 seconds,
and every failed request runs again automatically when it answers. Requests time out after 20 seconds,
so no page waits forever.

## Check

```bash
npm run typecheck        # TypeScript
npm run build            # type check + production build into dist/
npx playwright test      # end-to-end tests against the REAL API (starts both servers itself)
```

Playwright uses the locally installed Google Chrome (`channel: "chrome"`). Projects: `desktop`
(all journeys), `tablet` and `mobile` (layout checks). The only simulated response in the suite is
a forced HTTP 500 used to test the error state.

## Pages

| Route | Page | API |
|---|---|---|
| `/` | Overview: payment-channel filter (`?channel=`) for the pulse, the KPIs and the category breakdown; Network Pulse (transactions or rejection rate, `?pulse=rejection`, public holidays marked), open-incident queue, period KPIs, types of problems (incidents by type), critical anomalies, breakdowns | `/api/filters`, `/api/dashboard`, `/api/incidents`, `/api/anomalies` |
| `/incidents` | Incident queue: all / possible shared / single-merchant, filters in the URL, expandable "why" | `/api/incidents` |
| `/incidents/:id` | Incident: evidence (E4), priority breakdown, status and recovery, estimate, timeline, members | `/api/incidents/{id}`, `/api/merchants/{id}` or `/api/dashboard` (timeline) |
| `/anomalies` | Anomaly explorer with every API filter | `/api/anomalies` |
| `/anomalies/:merchantId/:date` | One scored merchant-day and its incident | `/api/anomalies/{m}/{d}`, `/api/incidents` |
| `/merchants`, `/merchants/:id` | Directory and merchant detail, both with the payment-channel filter (activity, references, "Next 7 days" forecast panel, flagged days, incidents, transactions) | `/api/merchants`, `/api/merchants/{id}`, `/api/forecast/merchants/{id}`, `/api/anomalies`, `/api/incidents`, `/api/transactions` |
| `/forecast` | Look ahead (E1): network forecast chart with 80%/95% ranges, day-by-day table with alerts, merchants to watch, every merchant's next 7 days, measured accuracy | `/api/forecast`, `/api/forecast/merchants`, `/api/forecast/backtest`, `/api/dashboard` (recent days) |
| `/notifications` | Notification history: the evaluation period's incidents as notifications (severity, status, read/unread kept in this browser); the bell in the top bar opens the latest | `/api/incidents` |
| `/method` | How it works: a guide for controllers (what each page gives, including Look ahead and Notifications; the steps; the five checks; priority and status; forecast alerts; glossary; limits) | none |

## Structure

```text
src/
├── api/client.ts      the only module that calls the backend
├── api/types.ts       response types copied from the backend's Pydantic models
├── api/hooks.ts       TanStack Query hooks
├── lib/format.ts      numbers, dates, labels, check names, plainText(); null -> "n/a"
├── assets/            satim-logo.png (the team-supplied SATIM logo, outer white made transparent)
├── components/        Shell, ui (panels, chips, states), controls (URL-backed filters),
│                      NetworkPulse (custom SVG), ProblemTypes, TrendChart (Recharts), incident (priority bars)
└── pages/             one file per route, lazy-loaded
public/favicon.png     the logo's disc, used as the browser-tab icon
tests/e2e/             Playwright: journeys, presentation, forecast, filters, notifications, layout and screens specs
```

## Look and language

- **Colours** (tokens in `src/index.css`): SATIM red `brand` (#e0201c, sampled from the logo) for identity and
  actions: the selected menu item, buttons, focus; links use the darker `brand-ink` (#c41c18) so text stays
  readable on white and on the page grey. Red stays out of charts because red already means "active incident";
  teal (`reference`) has one job, the normal level (reference and expected lines, forecast bands); bars and
  meters are neutral grey. Status colours are only for status (D-039).
- **Words:** no internal codes on screen (pipeline stages, business items, check codes, rule or decision
  numbers). The detector's checks have names (activity-drop, surge, rejection, no-activity, overall-pattern).
  Texts written by the pipeline go through `plainText()`, which drops check codes in brackets and names the
  others; the output files are not changed. `presentation.spec.ts` fails if any page shows a code.

## Rules built in

- Data through the last day of the dataset, daily aggregates: never "live" or real-time.
- Default to the evaluation (test) period; history (train) is labelled as such.
- A shared incident is a *possible* shared incident, never a confirmed cause.
- `estimated_affected_transactions` is an estimate, not a financial loss.
- Incident priority and the model's criticality are shown separately; weights, thresholds and roles are marked provisional.
- No card data: the distinct-card count returned by one endpoint is never displayed.
- The overview's network reference line is the mean of the previous 28 days' network totals,
  computed in the browser from `/api/dashboard` daily values (the API has no network-level reference).
  For the rejection rate it is the previous 28 days' declined payments divided by all their payments.
- Public holidays on the pulse come from `/api/filters` (`holidays`); no date is typed in the frontend.
- The payment-channel filter (`?channel=`) applies to activity figures and transactions only. Anomalies,
  incidents and the forecast always cover all channels, because the model scores each merchant-day as a whole;
  a merchant's 28-day reference is hidden under a channel filter because it describes all channels (D-042).
  A channel that `/api/filters` does not list is ignored.
