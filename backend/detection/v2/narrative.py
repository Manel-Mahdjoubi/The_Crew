"""
Deterministic, evidence-grounded explanations for the rebuilt detector.

Named `narrative` rather than `explanations` on purpose: the original package
already has a top-level `explanations` module, and both directories end up on
`sys.path` whenever anything imports from each. Sharing the name meant whichever
was imported first won, so this module silently lost to the original's version
when both test files ran in one session. Unique module names remove the hazard.

No language model: every sentence is assembled from the row's own computed
values. Wording rules carried over unchanged from the original
`backend/detection/explanations.py` (project brief, "Non-negotiable terminology
and privacy rules"):

- never the word "fraud";
- operational language only -- drop, surge, rejection increase, interruption;
- uncertainty wording ("is consistent with", "may indicate"), never a causal
  claim;
- a suggested investigation step, not an instruction to act.

Added here: every explanation states the monitoring state and, where the
reference is not the merchant's own history, says so plainly. A detected
anomaly is also expressed in terms of how improbable the day is under the
merchant's own normal model, which is what the detector actually measures.
"""

import numpy as np

SIGNAL_OF_DETECTOR = {
    "S1_drop": "S1",
    "S2_surge": "S2",
    "S2_amount": "S2",
    "S3_declined": "S3",
    "S4_interruption": "S4",
    #: Not a statistical signal: a mandated business rule. Kept distinct so a
    #: compliance breach is never read as a statistical finding.
    "B1_contactless": "B1",
}

#: Taxonomy type per detector. Zero-activity days are discussed in
#: `anomaly_type_for` below.
TYPE_OF_DETECTOR = {
    "S1_drop": "DROP_VOLUME",
    "S2_surge": "ATYPICAL_SURGE",
    "S2_amount": "SPIKE_AMOUNT",
    "S3_declined": "SPIKE_DECLINED",
    "S4_interruption": "INTERRUPTION",
    "B1_contactless": "CONTACTLESS_LIMIT_EXCEEDED",
}

INDICATOR_OF_DETECTOR = {
    "S1_drop": "transaction_count",
    "S2_surge": "transaction_count",
    "S2_amount": "median_amount",
    "S3_declined": "rejection_rate",
    "S4_interruption": "transaction_count",
    "B1_contactless": "contactless_max_amount",
}

INVESTIGATION_STEP = {
    "S1_drop": "Check whether the merchant's terminals, gateway connectivity or acquiring "
               "link were affected around this date.",
    "S2_surge": "Confirm whether the higher volume corresponds to a known promotion, "
                "seasonal event or a change in how the merchant processes payments.",
    "S2_amount": "Confirm whether the larger per-transaction amounts correspond to a known "
                 "change in the merchant's product mix, pricing or customer base.",
    "S3_declined": "Check the channel breakdown for this merchant-day for a concentration of "
                   "declines in one payment channel, which may point to a terminal or "
                   "gateway issue.",
    "S4_interruption": "Confirm whether the merchant was expected to be closed, or whether "
                       "its terminals and connectivity should be checked.",
    "B1_contactless": "Mandatory limit breach, not a statistical deviation. Verify the "
                      "contactless transactions on this merchant-day against the permitted "
                      "per-transaction ceiling and confirm whether the terminal was "
                      "correctly configured.",
}

STATE_NOTE = {
    "monitored": "",
    "low_confidence": " This merchant does not yet have enough history of its own, so the "
                      "reference below comes from other merchants in the same category and is "
                      "lower confidence; only volume-based signals are assessed for it.",
    "not_monitored": " This merchant-day was not assessed: there is no usable reference for it "
                     "yet. This is an absence of assessment, not a finding of normal behaviour.",
}


def anomaly_type_for(row, detector):
    """
    Map the dominant detector to a taxonomy type.

    Known limitation, stated rather than papered over: a zero-activity day
    cannot be assigned between DROP_VOLUME and INTERRUPTION using past and
    present information only. In the labelled data, one merchant's zero day sits
    inside a longer partially-active episode and is labelled DROP_VOLUME, while
    another merchant's run of zero days is labelled INTERRUPTION -- the
    difference is whether activity resumes, which is *future* information. This
    detector therefore types every zero-activity day as INTERRUPTION, the more
    specific operational reading. The binary decision is unaffected (both
    detectors alert on such a day); only the reported type differs, and the
    evaluation report publishes the resulting type-confusion explicitly.
    """
    if not detector:
        return "NORMAL"
    # A business-rule breach is typed by the rule, not by activity level. It is
    # checked first so the zero-activity reading below cannot override it; in
    # practice a contactless transaction implies activity, so this is a guard
    # rather than a live branch.
    if detector == "B1_contactless":
        return TYPE_OF_DETECTOR[detector]
    if row.get("has_activity") == 0:
        return "INTERRUPTION"
    return TYPE_OF_DETECTOR[detector]


def _fmt(value, decimals=2):
    if value is None:
        return "unknown"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not np.isfinite(value):
        return "unknown"
    return f"{value:,.{decimals}f}"


def _deviation_pct(observed, reference):
    try:
        observed = float(observed)
        reference = float(reference)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(observed) or not np.isfinite(reference) or reference == 0:
        return None
    return 100.0 * (observed - reference) / reference


def _probability_phrase(statistic):
    """Render a -log10(p) statistic as a readable rarity statement."""
    try:
        statistic = float(statistic)
    except (TypeError, ValueError):
        return ""
    if not np.isfinite(statistic) or statistic <= 0:
        return ""
    return (f" Under the merchant's own historical pattern a day at least this extreme "
            f"would be expected about once in {10 ** statistic:,.0f} days.")


def build_explanation(row, detector):
    """
    Return the evidence columns of outputs/anomalies.csv (docs/contracts.md
    section 2) for one row. `detector` is '' when the row is not flagged.
    """
    empty = {"indicator": "", "observed_value": "", "reference_value": "",
             "reference_method": "", "deviation_pct": "",
             "contributing_factors": "", "explanation": ""}
    if not detector:
        return empty

    merchant, date = row["merchant_id"], row["date"]
    state = row.get("monitoring_state", "monitored")
    state_note = STATE_NOTE.get(state, "")
    indicator = INDICATOR_OF_DETECTOR[detector]
    reference_method = row.get("reference_source", "")
    factors = []

    if detector == "S1_drop":
        observed, reference = row["transaction_count"], row["ref_count"]
        single = row.get("s1_single_day_stat")
        sustained = row.get("s1_sustained_stat")
        driver = ("a run of consecutive quiet days"
                  if (sustained is not None and single is not None
                      and np.isfinite(float(sustained)) and np.isfinite(float(single))
                      and float(sustained) > float(single))
                  else "today's volume on its own")
        factors.append(f"lower-tail statistic {_fmt(row[detector])} (-log10 p)")
        factors.append(f"driven by {driver}")
        factors.append(f"3-day volume {_fmt(row.get('s1_window_sum'), 0)} "
                       f"against an expected {_fmt(3 * float(reference) if np.isfinite(float(reference)) else np.nan, 1)}")
        text = (f"Merchant {merchant} recorded {_fmt(observed, 0)} transactions on {date}, "
                f"below its reference level of {_fmt(reference)} transactions a day "
                f"({reference_method}). This is consistent with a drop in transaction "
                f"activity (S1), driven by {driver}."
                f"{_probability_phrase(row[detector])}{state_note} "
                f"{INVESTIGATION_STEP[detector]}")

    elif detector == "S2_surge":
        observed, reference = row["transaction_count"], row["ref_count"]
        factors.append(f"upper-tail statistic {_fmt(row[detector])} (-log10 p)")
        text = (f"Merchant {merchant} recorded {_fmt(observed, 0)} transactions on {date}, "
                f"above its reference level of {_fmt(reference)} transactions a day "
                f"({reference_method}). This is consistent with an unusual surge in "
                f"transaction volume (S2)."
                f"{_probability_phrase(row[detector])}{state_note} "
                f"{INVESTIGATION_STEP[detector]}")

    elif detector == "S2_amount":
        observed = row["median_amount"]
        reference = np.exp(float(row["own_ref_log_amount"])) if np.isfinite(
            float(row.get("own_ref_log_amount", np.nan))) else np.nan
        reference_method = "merchant_own_28d_median_of_median_amount"
        factors.append(f"robust amount z-score {_fmt(row.get('s2_amount_z'))}")
        factors.append(f"{_fmt(row['transaction_count'], 0)} transactions that day, "
                       f"near its usual volume" if np.isfinite(float(row.get("ref_count", np.nan)))
                       else "transaction volume unknown")
        text = (f"Merchant {merchant}'s typical transaction size on {date} was "
                f"{_fmt(observed)} against a usual median of {_fmt(reference)} "
                f"({reference_method}). The number of transactions is not what changed -- the "
                f"individual amounts are larger than this merchant's own pattern, which is "
                f"consistent with an unusual rise in transaction amounts (S2/SPIKE_AMOUNT)."
                f"{state_note} {INVESTIGATION_STEP[detector]}")

    elif detector == "S3_declined":
        observed, reference = row["rejection_rate"], row.get("own_past_declined_total")
        past_total = row.get("own_past_tx_total")
        historical_rate = (float(reference) / float(past_total)
                           if past_total and np.isfinite(float(past_total)) and float(past_total) > 0
                           else np.nan)
        reference = historical_rate
        reference_method = "merchant_own_28d_declined_share"
        factors.append(f"beta-binomial upper-tail statistic {_fmt(row[detector])} (-log10 p)")
        factors.append(f"{_fmt(row['declined_count'], 0)} declined of "
                       f"{_fmt(row['transaction_count'], 0)} transactions")
        text = (f"Merchant {merchant} had {_fmt(row['declined_count'], 0)} declined "
                f"transactions out of {_fmt(row['transaction_count'], 0)} on {date}, a rate of "
                f"{_fmt(float(observed) * 100 if observed is not None and np.isfinite(float(observed)) else np.nan, 1)}% "
                f"against a historical {_fmt(historical_rate * 100 if np.isfinite(historical_rate) else np.nan, 1)}% "
                f"({reference_method}). This may indicate an abnormal rise in rejected "
                f"transactions (S3)."
                f"{_probability_phrase(row[detector])}{state_note} "
                f"{INVESTIGATION_STEP[detector]}")

    elif detector == "B1_contactless":
        # A mandated limit, not a statistic: the reference is the limit itself,
        # there is no probability to quote, and no historical reference is
        # involved. Worded so it cannot be read as a statistical finding.
        from business_rules import CONTACTLESS_LIMIT
        observed, reference = row.get("contactless_max_amount"), CONTACTLESS_LIMIT
        reference_method = "mandated_business_limit"
        count = row.get("contactless_violation_count")
        total = row.get("contactless_txn_count")
        factors.append(f"{_fmt(count, 0)} of {_fmt(total, 0)} contactless transactions "
                       f"above the permitted {_fmt(reference, 0)} per transaction")
        factors.append(f"largest contactless amount {_fmt(observed)}")
        text = (f"Merchant {merchant} processed {_fmt(count, 0)} contactless "
                f"transaction(s) above the permitted limit of {_fmt(reference, 0)} on "
                f"{date}; the largest was {_fmt(observed)}. This is a breach of a "
                f"mandatory business limit, not a statistical deviation from the "
                f"merchant's own behaviour, so it is reported regardless of the "
                f"statistical score.{state_note} {INVESTIGATION_STEP[detector]}")

    else:  # S4_interruption
        observed, reference = 0, row["ref_count"]
        factors.append(f"zero transactions against a reference of {_fmt(reference)} a day")
        factors.append(f"interruption statistic {_fmt(row[detector])} (-log10 p)")
        text = (f"Merchant {merchant} recorded no transactions at all on {date}, although it "
                f"normally processes about {_fmt(reference, 1)} a day ({reference_method}). "
                f"This is consistent with an interruption of activity (S4)."
                f"{_probability_phrase(row[detector])}{state_note} "
                f"{INVESTIGATION_STEP[detector]}")

    deviation = _deviation_pct(observed, reference)
    return {
        "indicator": indicator,
        "observed_value": observed,
        "reference_value": "" if reference is None or not np.isfinite(
            float(reference) if reference != "" else np.nan) else round(float(reference), 4),
        "reference_method": reference_method,
        "deviation_pct": "" if deviation is None else round(deviation, 2),
        "contributing_factors": "; ".join(factors),
        "explanation": text,
    }
