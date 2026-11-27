# Project status

_Last updated: 2026-11-27, on branch `feature/backend-api` at `dbb66ee`. Update this file whenever a
feature is finished, started or found broken._

## Current phase

The backend is complete for the MVP: pipeline, anomaly detection, data, anomaly and incident API, and
two extensions (E4 incident correlation and E3 prioritization), all committed on `feature/backend-api`.
**Nothing from this branch is pushed or merged into `main` yet.** Next phase: the frontend (plan
proposed, awaiting approval). The business pack (B1–B4) has not started.

### Git state

| Branch | Position | Notes |
|---|---|---|
| `main` (local = GitHub) | `6bd5082` | Data preparation only (PR #1) |
| `feature/project-structure` | local `4067e6b`, GitHub `1ca2c70` | Structure + model; local is 1 commit ahead (not pushed) |
| `feature/backend-api` (current) | `dbb66ee` | Structure + model + data API + anomaly API + E4 + E3 + incident API. **Never pushed** |
| `origin/feature/model` | `4067e6b` | Detection model (teammate; may keep changing) |
| `origin/feature/api` | `0aa586a` | Data API (teammate; merged into `feature/backend-api`) |
| `origin/feature/explanations` | `802d9a2` | Explanation module (teammate); merged into `feature/frontend` through `feature/forecast-integration`, not connected to the detector (see issues) |

Commits on `feature/backend-api` after `main`:

```text
dbb66ee feat: add incident API endpoints
1f78478 docs: add CLAUDE.md, project status and decisions summary
2d1a121 feat: implement incident prioritization (E3)
9def8c8 feat: implement cross-merchant incident correlation (E4)
9cd3859 feat: add anomaly prediction API endpoints
2241ee4 Merge feature/api: read-only FastAPI backend into feature/backend-api
0aa586a feat: add read-only FastAPI backend over the cleaned datasets   (teammate)
4067e6b first version before testing data                              (teammate: model)
1ca2c70 chore: organize project structure and add pipeline entry point
```

Working tree: clean (this status update is committed on top of `dbb66ee`).

## Implemented (verified in code and tests)

| Area | What exists | Where |
|---|---|---|
| Data preparation | Cleaning, merchant-day calendar (zero-activity days kept), past-only features, negative amounts converted to positive, 66 quality checks | `backend/data/`, `data/processed/`, D-001–D-011, D-030 |
| Anomaly detection | Hybrid: statistical baseline S1–S4 + Isolation Forest S5, score 0–100, threshold 95, provisional criticality bands, explanations; validation report (after D-030: precision 0.947, recall 0.581, F1 0.720) | `backend/detection/`, `docs/model_evaluation.md`, D-014–D-017 |
| Submission file | `outputs/y_pred_anomalies.csv`, 711 template rows (38 flagged after D-030), verified before writing | `backend/detection/predict.py` |
| Data API | `/api/health`, `/api/filters`, `/api/dashboard`, `/api/merchants`, `/api/merchants/{id}`, `/api/transactions` | `backend/api/`, D-018 |
| Anomaly API | `/api/anomalies` (default `split=test`, `is_anomaly=1`), `/api/anomalies/{merchant_id}/{date}`; missing file → empty/404, invalid file → 500 | `backend/api/{outputs,routes}/anomalies.py`, `schemas_anomalies.py` |
| Incident API | `/api/incidents` (E4 `incidents.csv` joined with E3 `incident_priority.csv`; default `split=test` in rank order; filters `split`, `status`, `scope`, `incident_type`, `min_priority`, `merchant_id`, date overlap; sort and paging) and `/api/incidents/{id}` (adds members with their anomaly rows); missing files → empty/404, incomplete or invalid → 500 | `backend/api/{outputs,routes}/incidents.py`, `schemas_incidents.py`, contracts §5 |
| E4 incident correlation | Rules R1–R4; 34 incidents (test: 1 shared + 16 single-merchant; train: 0 + 17), regenerated after D-030; `incidents.csv`, `incident_members.csv` | `backend/incidents/{evidence,correlation,build_incidents}.py`, D-020–D-024 |
| E3 prioritization | Status per split (frozen-reference recovery), transaction estimates, 4 components, weighted priority, strict per-split rank, owner, action, reasons; `incident_priority.csv` (test rank 1: INC-032, active interruption at MER-6434) | `backend/incidents/{prioritization,build_priorities}.py`, D-025–D-029 |
| Pipeline | 5 stages, `python backend/pipeline.py`; outputs reproduce byte-identically | `backend/pipeline.py` |
| Tests | **292 passing** (`pytest backend/tests`), 1 warning: data API 25, anomaly API 51, incident API 45, data pipeline 4, detection 11, E4 97, E3 59 | `backend/tests/` |
| Docs | Run guide, architecture, contracts (§4, §4b, §4c), data docs, model evaluation, decision log (28 entries), `CLAUDE.md`, this file, `docs/DECISIONS.md` | `README.md`, `docs/` |

## Session log — 2026-11-27

### Features completed (all committed on `feature/backend-api`)

1. **Model integrated:** fast-forwarded `feature/project-structure` to the teammate's `feature/model` (`4067e6b`), then created `feature/backend-api` from it.
2. **Teammate's data API integrated:** merged `origin/feature/api` with `--no-ff` (`2241ee4`); the only conflict (decision log) was resolved by keeping both sides.
3. **Anomaly API** (`9cd3859`): two endpoints following the API plug-in pattern; 51 tests.
4. **E4 incident correlation** (`9def8c8`): evidence, grouping rules, entry point, two outputs, contract §4/§4b, D-020–D-024; 97 tests.
5. **E3 prioritization** (`2d1a121`): status, recovery, estimates, components, ranking, owner, action, reasons, pipeline stage 5, contract §4c, D-025–D-029; 59 tests.
6. **Project memory docs** (`1f78478`): `CLAUDE.md`, `PROJECT_STATUS.md`, `docs/DECISIONS.md`.
7. **Incident API** (`dbb66ee`): `/api/incidents` and `/api/incidents/{id}` over the existing E3/E4 files (no output schema changed); 45 tests; contracts §5.

Environment: FastAPI 0.165 and uvicorn 0.54 installed into the Anaconda base Python (no project virtualenv exists).
Frontend tooling (outside the repo): the `frontend-design` plugin (user scope) and the Playwright MCP server
(local scope) are installed; the 21st.dev MCP server still needs the user's API key.

### Files and components changed

| Commit | Files |
|---|---|
| `9cd3859` anomaly API | `backend/api/main.py` (2 lines), `backend/api/outputs/{__init__,anomalies}.py`, `backend/api/routes/anomalies.py`, `backend/api/schemas_anomalies.py`, `backend/tests/test_api_anomalies.py`, `backend/api/README.md`, `README.md` |
| `9def8c8` E4 | `backend/incidents/{evidence,correlation,build_incidents}.py`, `backend/tests/test_{incident_evidence,incident_correlation,build_incidents}.py`, `outputs/{incidents,incident_members}.csv`, `backend/incidents/README.md`, `outputs/README.md`, `docs/contracts.md`, `docs/decision_log.md`, `README.md` |
| `2d1a121` E3 | `backend/incidents/{prioritization,build_priorities}.py`, `backend/tests/test_{incident_prioritization,build_priorities}.py`, `outputs/incident_priority.csv`, `backend/pipeline.py` (1 line), `docs/contracts.md`, `docs/decision_log.md`, `backend/incidents/README.md`, `outputs/README.md`, `README.md` |
| `1f78478` docs | `CLAUDE.md`, `PROJECT_STATUS.md`, `docs/DECISIONS.md` |
| `dbb66ee` incident API | `backend/api/main.py` (router registration), `backend/api/outputs/incidents.py`, `backend/api/routes/incidents.py`, `backend/api/schemas_incidents.py`, `backend/tests/test_api_incidents.py`, `backend/api/README.md`, `docs/contracts.md`, `README.md` |

Not changed this session: the detection model and its outputs, data preparation, `data/processed/`, the teammate's data API modules.

### Bugs fixed

| Bug | Fix |
|---|---|
| Anomaly loader accepted unpadded dates such as `2026-9-1` (would break text-based filtering and lookups) | Exact `YYYY-MM-DD` pattern plus calendar check; tests added |
| E4 "lower-confidence fallback" wording was wrong for merchants with their own short history | Replaced by an accurate limited-history sentence |
| E4 `max_anomaly_score` could come from a supporting S5 row (INC-023) | Now taken from seed members only |
| E4 S5 incidents reported `reference_method = multivariate_isolation_forest`, which names the detector, not the reference | Now `merchant_28d_history` when it matches the 28-day mean, else `s5_display_metric_reference` |
| E4 descriptions said "Strongest day" / "1 consecutive flagged day(s)" even with supporting days | Now separate seed days, supporting days and calendar span |
| Single-merchant channel shares showed only rounded percentages | Now actual counts, e.g. "2 of 3 declined payments (67%)" |
| Outdated docs: `CorrelationConfig` docstring, contracts §5 API status, §4.4 "listed" → "counted" | Corrected |

### Roadmap changes

- **E3's output moved to a separate file**, `outputs/incident_priority.csv`, instead of new columns in `incidents.csv` (D-025). E4's outputs stay as E4 writes them.
- **Pipeline has a fifth stage** (E3 prioritization).
- **Integration happens on `feature/backend-api`**, which now contains the model, both API parts, E4 and E3. It replaces `feature/project-structure` as the branch to push and open the PR from.
- **Decision numbering skips D-019**, which the unmerged `feature/explanations` branch uses.

## In progress

**On `feature/forecast-integration` (2026-11-27)** — the SATIM look below is pushed (`185f1a0`, `87ab9a3`,
`03ca043`, D-039). Merged after it and pushed to `feature/forecast-integration`: manel's
`feature/email-notification`, adapted to the SATIM look. Its **notification centre** stays: the bell sits in a
white top bar (desktop) and the white header (mobile), her components use the SATIM tokens, one favicon (SATIM),
and the guide describes Notifications. Its **email alerts were then removed** at the user's request because they
did not work properly (D-040): `backend/alerts/`, the email endpoints and panel, `.env.example` and the pipeline's
email stage are gone, and the API is read-only again. Manel's own branch still has them.

- SATIM look: the team-supplied logo in the menu and as the browser icon, SATIM red for identity and actions,
  neutral charts with teal kept only for the normal level, a white menu.
- Overview: "Types of problems" (evaluation-period incidents by type) and a network-pulse switch between
  transactions and rejection rate, with public holidays marked; `/api/filters` now returns `holidays`.
- Plain language: no internal codes on any page; the checks have names; pipeline texts are shown through
  `plainText()` (output files unchanged). "How it works" rewritten as a guide for controllers, with Look ahead.
- The merchant forecast panel asks for its 28-day history at once, in parallel with the forecast: this removes
  the cancelled request that made the "no failed requests" end-to-end test fail after the pull.

## Not yet implemented

- **Anomaly fields in data endpoints**: active anomalies on the dashboard, latest score per merchant, anomaly history.
- **Business pack B1–B4** (D5): `business/` holds only its README. E3's impact order and roles are stand-ins until B1/B2 exist.
- **Extension E2 (conversational analyst)**: not started (not planned so far). E1, the 7-day forecast, is
  implemented and shown on the Look ahead page and each merchant page (D-031–D-037).
- **Demo and Q&A preparation** (D6).

## Known issues and limitations

| Issue | Detail |
|---|---|
| Two explanation engines | `backend/detection/explanations.py` (used by the model) and `backend/explanations/` (D-019, merged with the forecast branch but **not connected** to the detection pipeline). Connecting it is a separate task; it must then run with `use_training_labels=False` |
| Detector misses most drops (S1) | e.g. labelled MER-8410 drop: 0 of 3 days flagged; 12 of 31 labelled train days unflagged |
| First-week S5 false alarms in train | 83 of 84 train S5 flags fall in 1–7 Sep (short history); E4 excludes them |
| Validation is optimistic | Threshold chosen on the same 8-day labelled window used to report metrics |
| Hard-coded holiday date | `PUBLIC_HOLIDAYS = {"2026-11-01"}` in `backend/detection/features.py`, without a cited source |
| Score saturation | 15 of 34 incidents have `max_anomaly_score = 100` (E3 deliberately does not use it) |
| Incident IDs renumbered by D-030 | E4 IDs are a gap-free sequence, so removing 4 incidents shifted later IDs (e.g. the active MER-6434 interruption was INC-036, now INC-032). Do not hard-code incident IDs |
| Provisional parameters | Criticality bands (D-017), E4 thresholds (D-022), E3 weights/bases/thresholds (D-026–D-028), roles (D-029) |
| Contracts not agreed | `contracts.md` §2, §4, §4b, §4c, §5 are proposed / awaiting team agreement; §2 lacks the score range, threshold and type vocabulary |
| `docs/architecture.md` outdated | Data flow and ownership table stop at `incidents.csv` (no `incident_members.csv`, no E3 stage) |
| Stale outputs after failure | A failed E3/E4 build writes nothing, so older output files remain until the next successful run |
| Dependency warning | Starlette warns that `httpx` is deprecated for its test client (`httpx2`) |
| Not shared with the team | `feature/backend-api` exists only locally; teammates cannot see E3, E4 or the anomaly and incident API yet |
| Incident detail depends on the anomaly file | If `anomalies.csv` is invalid, `/api/incidents/{id}` returns 500 (it shares the anomaly loader); if missing, member anomaly fields are null |

## Next recommended tasks

1. Push `feature/backend-api` (with approval) so teammates can review and build on it.
2. Approve the frontend plan (21st.dev key, branch, stack, design direction), then build the frontend MVP:
   overview, incidents queue and detail, anomalies, merchants and transactions (talks to the API only).
3. Decide the explanation-engine question with the model and API teammates.
4. Business pack B1–B4, then replace E3's stand-ins (impact order, roles) with a new decision entry.
5. Update `docs/architecture.md`, get team agreement on the contracts, and open the PR to `main`.

## Remaining MVP milestones (specification §9)

| Deliverable | Status |
|---|---|
| D1 Working web platform | 🟡 backend, full API and frontend (all pages, forecast, SATIM look) done; final review and merge to `main` pending |
| D2 AI engine | ✅ model, alternative tried, validation report (limitations above) |
| D3 Source code and predictions | ✅ pipeline, README, `y_pred_anomalies.csv` (not yet on `main`) |
| D4 Technical documentation | 🟡 contracts and decision log (28 entries, ≥ 8 required) current; architecture outdated |
| D5 Business pack B1–B4 | ❌ not started |
| D6 Final demonstration | ❌ not started |
| Extensions (E3 + E4) | ✅ both committed on `feature/backend-api` (not on `main`) |
