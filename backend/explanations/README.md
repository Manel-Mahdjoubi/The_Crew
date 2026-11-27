# backend/explanations — evidence-based explanations

Turns a detected anomaly (merchant, date, signal) into a plain-language
explanation. Every number in it is computed from `data/processed/`.
It meets specification §2.4: merchant, period, indicator, observed value
vs normal reference, contributing factors, a plain-language explanation,
how the reference is calculated, and a suggested next step.

> **Status: not connected to the detection pipeline yet.** `backend/detection/predict.py`
> still writes the explanations in `outputs/anomalies.csv` with its own
> `backend/detection/explanations.py`, and nothing in the pipeline or the API calls
> this module. It can be run on its own (command line below) and is tested by
> `backend/tests/test_explanations.py`. See decision D-019.

**Intended direction of use:** the detector will call this module; this module
never calls the detector. Once connected, `predict.py` reruns and regenerates the
explanations whenever the detector changes.

## Intended use from `backend/detection/predict.py` (not wired in yet)

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # repository root
from backend.explanations import build_context, explain_many

# use_training_labels=False: labels must not be used at runtime (project rule)
context = build_context(exclude=detections, use_training_labels=False)   # detections: merchant_id, date, is_anomaly
anomalies = explain_many(detections, context) # adds signal, anomaly_type, indicator, observed_value,
                                              # reference_value, reference_method, deviation_pct,
                                              # contributing_factors, explanation
```

- `detections` may contain `signal` (S1–S5), `anomaly_score` and `criticality`. Without `signal`, the clearest pattern in the evidence is used (`signal_inferred`).
- Rows with `is_anomaly = 0` get empty explanation columns (contracts §2).
- `exclude` keeps the detector's flagged days out of later references, so a long outage does not lower its own reference.

## Command line (demo, checks)

```bash
python -m backend.explanations MER-3964 2026-10-18 S4
python -m backend.explanations MER-1741 2026-11-05          # signal inferred
python -m backend.explanations --labelled                    # all 31 labelled training anomalies
```

## How the normal reference is calculated

References use only days **before** the date. They leave out public holidays
and days already known to be anomalous: training labels, plus the detector's
flags passed in `exclude`.

| Indicator | Reference |
|---|---|
| Number of payments | Merchant's median day over the previous 28 days × the network's usual level for that weekday. A new merchant uses the median of its category's other merchants |
| Rejection rate | Declined ÷ all payments over the previous 28 days |
| Total value | Median daily total over the previous 28 days |
| Average payment | Known amounts ÷ known-amount payments over the previous 28 days |
| Per channel | Mean daily count and declined rate per channel, previous 28 days |

## Contributing factors computed

| Signal | Factors |
|---|---|
| S1 activity drop | Channel carrying the shortfall · consecutive low days · rejection rise · other merchants in the category |
| S2 unusual surge | Distinct cards vs payments (spread vs repeated) · channel driving it · value · consecutive days · peers. For amounts: average and largest payment |
| S3 rejection increase | Channel of the declines · **same channel at other merchants** (channel-level vs merchant-specific) · consecutive days · whether volume was normal |
| S4 interruption | Consecutive silent days · time of last payment · other silent merchants (named) · peers |
| S5 atypical | The 3 indicators furthest from the merchant's own normal |

Always added when relevant: public holiday, new merchant, few payments.

## Wording rules (draft of B4)

See `wording.py`:
- Operational vocabulary only. Forbidden terms (e.g. "fraud", "suspicious") and causal claims ("caused by") raise an error.
- Causes are worded "may indicate", "is consistent with" or "a possible explanation is".
- No currency symbol, since the data does not state the currency.
- No card data; only the count of distinct cards.

## Files

| File | Role |
|---|---|
| `references.py` | Loads the data once; computes past-only references (`build_context`) |
| `evidence.py` | One builder per signal: indicator, factors, interpretation, next step |
| `wording.py` | Formatting and the forbidden-wording guard |
| `explain.py` | `explain()` and `explain_many()` |
| `public_holidays.py` | Algerian public-holiday calendar (cited) |

Tests: `backend/tests/test_explanations.py`.
