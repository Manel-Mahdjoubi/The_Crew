# Decisions — summary

This is a **short index** of the project's technical decisions. The authoritative record, with
problem, options, evidence, "would change if" and timestamps, is
[decision_log.md](decision_log.md) (required by the specification, §7). If the two ever disagree,
`decision_log.md` wins. Add new decisions there first, then add one line here.

Marks: **provisional** = a starting value, not validated or officially agreed.
**Not recorded** = the choice exists in the code or plans but has no decision-log entry yet.

## Technologies

| Choice | Reason / source | Status |
|---|---|---|
| Python + pandas + NumPy | Data volume is small (about 33k transactions); every stage is a pandas script | In use; no dedicated entry (recommended in `docs/reference/project_brief.md` §8) |
| scikit-learn | Isolation Forest (the detector's S5 check); Random Forest (detector) and gradient boosting (forecast) tried and rejected | D-014, D-015, D-036 |
| FastAPI + uvicorn | Read-only JSON API with typed response models and automatic `/docs` | In use (teammate's API); stack choice **not recorded**, storage choice is D-018 |
| pytest (+ httpx for the API test client) | One test file per module | In use; **not recorded** |
| React + TypeScript + Vite (port 5173), TanStack Query, Recharts, Tailwind | The dashboard; every page reads the API only | In use; stack **not recorded**; product decisions D-037, D-039 |
| Playwright (local Chrome) | End-to-end tests on desktop, tablet and mobile against the real API | In use; **not recorded** |
| No database | CSV files between stages; API loads them into memory | D-013, D-018 |

## Data

| Decision | Entry |
|---|---|
| Analysis unit is the merchant-day | D-001 |
| `masked_pan` used only inside data preparation; raw data never committed | D-002, D-003 |
| Exact-duplicate rule; unusual amounts kept and flagged; missing channel → `Unknown`, category recovered | D-005, D-006, D-007 |
| Negative amounts converted to their absolute value; `amount_is_negative` marks the original sign | D-030 |
| `rejection_rate` = Declined / all transactions | D-008 |
| Complete calendar (zero-activity days kept); new merchants start at first transaction | D-009 |
| Past-only historical features; history spans train → test | D-010 |
| Processed files committed; quality checks are code | D-011 |

## Architecture

| Decision | Entry |
|---|---|
| One repo, one folder per team, shared files coordinated | D-012 |
| Stages communicate through CSV files; the frontend only through the API | D-013 |
| E4 is a separate stage over model detections only; labels never read at runtime | D-020 |
| E3 is a separate stage writing a separate file (`incident_priority.csv`); E4 outputs never modified | D-025 |

## Model and validation

| Decision | Entry |
|---|---|
| Chronological validation covering the only labelled window (17–24 Oct) | D-004 |
| Hybrid detector: statistical baseline S1–S4 + Isolation Forest S5, `max` of the two scores, threshold 95 | D-014 |
| Supervised Random Forest tried and rejected (no positive labels before the window) | D-015 |
| Statistical fixes from the leakage test (std floor, 14-day rejection gate, fallback restriction) | D-016 |
| Criticality bands on the score — **provisional, pending B1** | D-017 |
| `main` ships V1; the statistical detector of the other integration (`feature/final-integration`) is not adopted | D-041 |

## Incidents (E4) and prioritization (E3)

| Decision | Entry |
|---|---|
| Grouping rules R1–R4, signal families, never-group cases | D-021 |
| E4 thresholds — **provisional**, configurable | D-022 |
| Seed vs supporting members; S5 handling; seed-based `max_anomaly_score` | D-023 |
| E4 output contract (two files, deterministic IDs, evidence scope and reference method) | D-024 |
| E3 status: per-split as-of dates, reference frozen at incident start; recovery thresholds — **provisional** | D-026 |
| E3 `active` also covers an ended incident whose indicator never returned to normal (approved 2026-11-27); missing reference → `recovering`, "Recovery cannot be verified" | D-026 |
| E3 impact: approximate transaction estimates; type order is a **stand-in until B1** | D-027 |
| E3 priority: weights 0.40/0.25/0.20/0.15 — **provisional**; model score not used; strict per-split rank | D-028 |
| E3 owners: descriptive, **unconfirmed** roles; no automatic escalation | D-029 |

## Forecast (E1, "Look ahead")

Merged from `feature/forecast-integration`; numbered D-030 to D-036 on that branch and renumbered on merge.

| Decision | Entry |
|---|---|
| E1 built independently of the detector; anomalous days kept out of "normal" | D-031 |
| Gamma-Poisson model with a shared weekly shape | D-032 |
| Public holidays from a cited calendar; effect estimated network-wide | D-033 |
| Forecast = expected *normal* activity; alerts explain deviations | D-034 |
| Detector flags tested in the backtest but not used | D-035 |
| Gradient boosting tried as the ML alternative and rejected | D-036 |
| Read-only API, "Look ahead" page and merchant panel | D-037 |

## Product presentation

| Decision | Entry |
|---|---|
| SATIM logo and red for identity and actions; charts neutral, teal only for the normal level; no internal codes on screen; problem types counted by incident; holidays served by `/api/filters` | D-039 |
| Notification centre (bell, history page, read state kept in the browser) kept; email alerts removed | D-040 |

## API

| Decision | Entry / source |
|---|---|
| In-memory pandas over the processed files; model outputs added as plug-in modules | D-018, `backend/api/README.md` |
| Anomaly endpoints: defaults `split=test`, `is_anomaly=1`; `channel` rejected; missing file → empty/404, invalid file → 500 | **Not recorded**; documented in `backend/api/README.md` and `docs/contracts.md` §5 |
| Incident endpoints (`/api/incidents`, `/api/incidents/{id}`) | Implemented; documented in `docs/contracts.md` §5 and `backend/api/README.md`; **not recorded** |
| Forecast endpoints (`/api/forecast`, `/api/forecast/merchants`, `/api/forecast/backtest`) | D-037 |
| Email alerts (manual send, preview, optional automatic stage): added, then **removed** at the user's request because they did not work properly; the API is read-only again (GET only) and the notification centre stays | D-038, superseded by D-040 |

## Integration and workflow (2026-11-27)

| Decision | Entry / source |
|---|---|
| Final version integrated on `feature/forecast-integration` and pushed to `main` (an `ours` merge, then a fast-forward; never a force-push), replacing the other integration | D-041 |
| Merge teammates' branches with `--no-ff` (their commits kept unchanged); never rebase or force-push shared work | **Not recorded** |
| Install FastAPI and uvicorn into the existing Python (Anaconda base); no project virtualenv | **Not recorded**; environment choice, `backend/requirements.txt` unchanged |
| E4 output check forbids the word "confirmed"; texts say "verified" instead of weakening the check | D-026 (wording), `correlation.FORBIDDEN_WORDS` |

## Open or uncertain

- **D-019** (explanation templates, `backend/explanations/`) is merged but **not connected** to the detection
  pipeline: `predict.py` still uses `backend/detection/explanations.py`. Connecting it is a separate, undecided task.
- Holiday handling: the detector still hard-codes 1 Nov in `backend/detection/features.py` (no cited source);
  the forecast and the dashboard use the cited calendar (D-033, D-039).
- Business rules (B1–B4), real SATIM roles and recovery criteria: not decided.
- Which detector to present: V1 ships (D-041); adopting the statistical detector is a team decision.
- Every contract section except §1 and §3 is still awaiting team agreement.
