"""
Deterministic, evidence-grounded explanation generator (specification section
2.4 / project brief section 2.3). No language model is used: every sentence
is built from the row's own computed values.

Wording rules (project brief "Non-negotiable terminology and privacy rules",
provisional pending the business team's B4 explanation standard):
- Never the word "fraud".
- Operational language only: drop, surge, rejection increase, interruption,
  atypical behaviour.
- Uncertainty wording ("may indicate", "is consistent with") instead of
  causal claims.
- A suggested investigation step, not an instruction to act.
"""

SIGNAL_LABELS = {
    "S1": "a sudden drop in transaction activity",
    "S2": "an unusual surge in transaction volume or amount",
    "S3": "an abnormal rise in the rejected-transaction rate",
    "S4": "an unusual interruption of activity",
    "S5": "activity that is atypical compared with the merchant's own history",
}

SIGNAL_INDICATOR = {
    "S1": "transaction_count",
    "S2": "transaction_count",  # overridden to total_amount when the amount side dominates
    "S3": "rejection_rate",
    "S4": "transaction_count",
    "S5": "transaction_count",
}

INVESTIGATION_STEPS = {
    "S1": "Check whether the merchant's terminals, gateway connectivity or acquiring link "
          "were affected around this date.",
    "S2": "Confirm whether the higher volume or amount corresponds to a known promotion, "
          "seasonal event or a change in how the merchant processes payments.",
    "S3": "Check the channel and category breakdown for this merchant-day for a concentration "
          "of declines in one payment channel, which may point to a gateway or terminal issue.",
    "S4": "Confirm whether the merchant was expected to be closed (e.g. a public holiday) or "
          "whether its terminals/connectivity should be checked.",
    "S5": "Review the merchant's full daily indicators for this date; no single rule crossed "
          "its own threshold, so the pattern should be read as a combination of smaller factors.",
}


def _fmt(value, decimals=2):
    if value is None or (isinstance(value, float) and value != value):  # NaN
        return "unknown"
    if isinstance(value, float):
        return f"{value:,.{decimals}f}"
    return str(value)


def _deviation_pct(observed, reference):
    if reference in (None, 0) or (isinstance(reference, float) and reference != reference) or reference == 0:
        return None
    return 100 * (observed - reference) / reference


def build_explanation(row, signal):
    """
    row: a dict-like (pandas Series) with the merchant-day + detection columns.
    signal: 'S1'..'S5' or '' when not anomalous.
    Returns a dict matching the outputs/anomalies.csv evidence columns
    (docs/contracts.md section 2): indicator, observed_value, reference_value,
    reference_method, deviation_pct, contributing_factors, explanation.
    """
    if not signal:
        return {
            "indicator": "", "observed_value": "", "reference_value": "",
            "reference_method": "", "deviation_pct": "",
            "contributing_factors": "", "explanation": "",
        }

    merchant, date = row["merchant_id"], row["date"]
    holiday_note = (
        " This date coincides with a cited public holiday in Algeria, which may partly "
        "or fully explain a reduced activity level rather than an operational issue."
        if row.get("det_is_public_holiday") == 1 and signal in ("S1", "S4") else ""
    )
    insufficient_note = (
        " This merchant has limited history on record, so the reference level below is "
        "a lower-confidence fallback (category- or network-level), not the merchant's own "
        "28-day baseline."
        if row.get("det_insufficient_history") == 1 else ""
    )

    factors = []
    if signal == "S1":
        indicator, observed, reference = "transaction_count", row["transaction_count"], row["det_reference_count"]
        reference_method = row.get("det_reference_source", "")
        dev = _deviation_pct(observed, reference)
        factors.append(f"count z-score {_fmt(row['det_count_zscore'])}")
        text = (
            f"Merchant {merchant} had {_fmt(observed, 0)} transactions on {date}, "
            f"well below its historical reference of {_fmt(reference)} "
            f"({reference_method}). This pattern is consistent with a sudden drop in "
            f"activity (S1).{holiday_note}{insufficient_note} Further investigation is recommended."
        )

    elif signal == "S2":
        count_z, amount_z = row["det_count_zscore"], row["det_amount_zscore_28d"]
        amount_dominant = (amount_z is not None and amount_z == amount_z
                           and (count_z != count_z or amount_z > count_z))
        if amount_dominant:
            indicator, observed, reference = "total_amount", row["total_amount"], row["hist_mean_total_amount_28d"]
            reference_method = "hist_mean_total_amount_28d"
            factors.append(f"amount z-score {_fmt(amount_z)}")
        else:
            indicator, observed, reference = "transaction_count", row["transaction_count"], row["det_reference_count"]
            reference_method = row.get("det_reference_source", "")
            factors.append(f"count z-score {_fmt(count_z)}")
        dev = _deviation_pct(observed, reference)
        text = (
            f"Merchant {merchant} showed an unusual surge on {date}: {indicator} was "
            f"{_fmt(observed)} against a historical reference of {_fmt(reference)} "
            f"({reference_method}). This is consistent with an unusual surge in activity (S2). "
            f"Further investigation is recommended to confirm whether this reflects a known "
            f"business event."
        )

    elif signal == "S3":
        indicator, observed, reference = "rejection_rate", row["rejection_rate"], row["hist_rejection_rate_28d"]
        reference_method = "hist_rejection_rate_28d"
        dev = _deviation_pct(observed, reference)
        factors.append(f"rejection proportion z-test {_fmt(row['det_rejection_prop_z'])}")
        factors.append(f"{_fmt(row['transaction_count'], 0)} transactions that day")
        text = (
            f"Merchant {merchant} had a rejection rate of {_fmt(observed * 100, 1)}% on {date}, "
            f"against a historical reference of {_fmt(reference * 100, 1)}% ({reference_method}), "
            f"based on {_fmt(row['transaction_count'], 0)} transactions that day. This may indicate "
            f"an abnormal rise in rejected transactions (S3). Further investigation is recommended."
        )

    elif signal == "S4":
        indicator, observed, reference = "transaction_count", 0, row["det_reference_count"]
        reference_method = row.get("det_reference_source", "")
        dev = _deviation_pct(observed, reference)
        factors.append("zero transactions on a normally active day")
        text = (
            f"Merchant {merchant} recorded no transactions at all on {date}, although it "
            f"normally processes about {_fmt(reference, 1)} transactions a day "
            f"({reference_method}). This is consistent with an unusual interruption of activity "
            f"(S4).{holiday_note}{insufficient_note} Further investigation is recommended."
        )

    else:  # S5 - catch-all, flagged by the multivariate Isolation Forest comparison
        indicator, observed, reference = "transaction_count", row["transaction_count"], row["det_reference_count"]
        reference_method = "multivariate_isolation_forest"
        dev = _deviation_pct(observed, reference)
        factors.append(f"isolation-forest score {_fmt(row.get('if_score_normalized'))}")
        text = (
            f"Merchant {merchant}'s overall daily pattern on {date} is atypical compared with "
            f"its own history, although no single required signal (S1-S4) crossed its own "
            f"threshold individually. This was flagged by a historical-pattern comparison "
            f"across several indicators at once (S5). Further investigation is recommended."
        )

    return {
        "indicator": indicator,
        "observed_value": observed,
        "reference_value": reference,
        "reference_method": reference_method,
        "deviation_pct": "" if dev is None else round(dev, 2),
        "contributing_factors": "; ".join(factors),
        "explanation": text,
    }
