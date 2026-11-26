# frontend — Frontend team

React dashboard. Create the app in this folder (e.g. `npm create vite@latest . -- --template react`).

## Rules

- **Talk to the backend API only.** Never read CSV files, and never hard-code metrics, merchants or alerts.
- Put every API call in one place (`src/api/client.js`) so endpoint changes touch a single file.
- Show loading and error states. Show `null` values as "n/a", not 0.
- Never display card numbers. Never use the word "fraud".

## Suggested layout

```text
src/
├── api/client.js     # all fetch calls
├── pages/            # Overview, Merchants, MerchantDetail, Transactions, Anomalies, Incidents
├── components/       # charts, KPI cards, filters, tables
└── App.jsx
```

Endpoints and response fields: [docs/contracts.md](../docs/contracts.md).
Required filters: merchant, period, merchant category, payment channel.
