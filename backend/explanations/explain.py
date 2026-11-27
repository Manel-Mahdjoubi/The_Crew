"""
Public interface of the explanation generator.

The detector (backend/detection/predict.py) calls this; this module never
calls the detector.

    from backend.explanations import build_context, explain, explain_many

    context = build_context(exclude=detections)   # once; detections = DataFrame merchant_id, date, is_anomaly
    one = explain("MER-3964", "2026-10-18", "S4", score=0.93, criticality="high", context=context)
    print(one.explanation)

    table = explain_many(detected_rows, context)  # adds the contract columns of outputs/anomalies.csv
"""

from dataclasses import dataclass

import pandas as pd

from . import wording as w
from .evidence import BUILDERS, infer_signal
from .references import EvidenceContext, build_context

# Columns of outputs/anomalies.csv (docs/contracts.md §2) filled by explain_many.
CONTRACT_COLUMNS = ["signal", "anomaly_type", "indicator", "observed_value", "reference_value",
                    "reference_method", "deviation_pct", "contributing_factors", "explanation"]
EXTRA_COLUMNS = ["suggested_action", "reference_description", "caveats"]


@dataclass
class Explanation:
    merchant_id: str
    date: str
    signal: str
    signal_label: str
    signal_inferred: bool
    anomaly_type: str
    indicator: str
    observed_value: float | None
    reference_value: float | None
    reference_method: str | None
    reference_description: str
    deviation_pct: float | None
    contributing_factors: list[str]      # short labels
    factor_sentences: list[str]
    caveats: list[str]
    suggested_action: str
    score: float | None
    criticality: str | None
    explanation: str                     # the full plain-language text

    def to_row(self, extended=False) -> dict:
        row = {
            "signal": self.signal, "anomaly_type": self.anomaly_type, "indicator": self.indicator,
            "observed_value": self.observed_value, "reference_value": self.reference_value,
            "reference_method": self.reference_method, "deviation_pct": self.deviation_pct,
            "contributing_factors": "; ".join(self.contributing_factors), "explanation": self.explanation,
        }
        if extended:
            row.update(suggested_action=self.suggested_action, reference_description=self.reference_description,
                       caveats=" ".join(self.caveats))
        return row


_default_context = None


def _context(context):
    global _default_context
    if context is not None:
        return context
    if _default_context is None:
        _default_context = build_context()
    return _default_context


def explain(merchant_id: str, date: str, signal: str | None = None, *, score: float | None = None,
            criticality: str | None = None, context: EvidenceContext | None = None) -> Explanation:
    """Explain one detected anomaly with evidence computed from the cleaned data.

    signal: "S1".."S5" from the detector. If None, the clearest pattern in the
    evidence is used and `signal_inferred` is True.
    """
    ctx = _context(context)
    date = str(pd.Timestamp(date).date())
    row = ctx.row(merchant_id, date)
    inferred = signal is None
    signal = signal or infer_signal(row)
    if signal not in BUILDERS:
        raise ValueError(f"unknown signal '{signal}'; expected one of {sorted(BUILDERS)}")

    finding = BUILDERS[signal](ctx, merchant_id, date, row)

    parts = [finding.what]
    parts += [sentence for _, sentence in finding.factors]
    parts.append(finding.interpretation)
    parts += finding.caveats
    parts.append(f"Normal level: {finding.reference_description}.")
    parts.append(f"Suggested next step: {finding.action}")
    if criticality or score is not None:
        detail = w.join([f"criticality {criticality}" if criticality else "",
                         f"anomaly score {score:.2f}" if score is not None else ""])
        parts.append(f"Detection: {detail}.")
    text = w.check_wording(" ".join(p.strip() for p in parts if p))

    return Explanation(
        merchant_id=merchant_id, date=date, signal=signal, signal_label=w.SIGNAL_LABELS[signal],
        signal_inferred=inferred, anomaly_type=finding.anomaly_type, indicator=finding.indicator,
        observed_value=finding.observed_value, reference_value=finding.reference_value,
        reference_method=finding.reference_method, reference_description=finding.reference_description,
        deviation_pct=finding.deviation_pct,
        contributing_factors=[w.check_wording(short) for short, _ in finding.factors],
        factor_sentences=[s for _, s in finding.factors], caveats=finding.caveats,
        suggested_action=finding.action, score=score, criticality=criticality, explanation=text)


def explain_many(rows: pd.DataFrame, context: EvidenceContext | None = None, extended=False) -> pd.DataFrame:
    """Add the explanation columns to detected anomalies.

    rows: merchant_id, date and optionally signal, anomaly_score, criticality.
    Rows with is_anomaly = 0 (if that column exists) get empty explanation
    columns, as docs/contracts.md §2 requires.
    """
    ctx = _context(context)
    out = rows.copy()
    columns = CONTRACT_COLUMNS + (EXTRA_COLUMNS if extended else [])
    values = []
    for r in out.itertuples(index=False):
        if getattr(r, "is_anomaly", 1) != 1:
            values.append({c: None for c in columns})
            continue
        signal = getattr(r, "signal", None)
        signal = None if signal is None or pd.isna(signal) or signal == "" else signal
        score = getattr(r, "anomaly_score", None)
        crit = getattr(r, "criticality", None)
        e = explain(r.merchant_id, r.date, signal, context=ctx,
                    score=None if score is None or pd.isna(score) else float(score),
                    criticality=None if crit is None or pd.isna(crit) else str(crit))
        values.append(e.to_row(extended))
    table = pd.DataFrame(values, index=out.index, columns=columns)
    return pd.concat([out.drop(columns=[c for c in columns if c in out], errors="ignore"), table], axis=1)
