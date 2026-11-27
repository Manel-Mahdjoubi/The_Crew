"""
Command line, from the repository root:

    python -m backend.explanations MER-3964 2026-10-18 S4     # one explanation
    python -m backend.explanations MER-3964 2026-10-18        # signal inferred from the evidence
    python -m backend.explanations --labelled                  # every labelled training anomaly

--labelled uses the training labels only to choose which days to explain
(label type -> signal). The labels are never used as evidence.
"""

import argparse

import pandas as pd

from .explain import explain
from .references import PROCESSED, build_context

LABEL_TO_SIGNAL = {"DROP_VOLUME": "S1", "ATYPICAL_SURGE": "S2", "SPIKE_AMOUNT": "S2",
                   "SPIKE_DECLINED": "S3", "INTERRUPTION": "S4"}


def main():
    parser = argparse.ArgumentParser(description="Explain an anomaly with computed evidence.")
    parser.add_argument("merchant_id", nargs="?")
    parser.add_argument("date", nargs="?")
    parser.add_argument("signal", nargs="?", choices=["S1", "S2", "S3", "S4", "S5"])
    parser.add_argument("--labelled", action="store_true", help="explain every labelled training anomaly")
    args = parser.parse_args()

    context = build_context()
    if args.labelled:
        labels = pd.read_csv(PROCESSED / "clean_train_labels.csv", dtype={"merchant_id": str, "date": str})
        for r in labels[labels["is_anomaly"] == 1].itertuples():
            e = explain(r.merchant_id, r.date, LABEL_TO_SIGNAL[r.anomaly_type], context=context)
            print(f"--- {r.merchant_id} {r.date} [{r.anomaly_type} -> {e.signal}]\n{e.explanation}\n")
        return
    if not (args.merchant_id and args.date):
        parser.error("give MERCHANT_ID DATE [SIGNAL], or --labelled")
    e = explain(args.merchant_id, args.date, args.signal, context=context)
    print(f"Signal: {e.signal} ({e.signal_label}){' - inferred' if e.signal_inferred else ''}")
    print(f"Indicator: {e.indicator}  observed={e.observed_value}  reference={e.reference_value}  "
          f"({e.reference_method})  deviation={e.deviation_pct}%")
    print(f"Factors: {'; '.join(e.contributing_factors)}\n")
    print(e.explanation)


if __name__ == "__main__":
    main()
