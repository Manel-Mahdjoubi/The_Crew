"""
Deterministic, evidence-grounded explanations for the statistical detector.

Ported from `backend/detection/v2/narrative.py` (`feature/model-improvements`).
Changed here: the contactless business-rule wording is removed (the rule is not
part of the decision); volume explanations quote the expectation the test
actually used (weekday- and holiday-adjusted) instead of the unadjusted
reference; holiday days and an informational Isolation Forest note are stated
in the contributing factors.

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
}

#: Taxonomy type per detector. Zero-activity days are discussed in
#: `anomaly_type_for` below.
TYPE_OF_DETECTOR = {
    "S1_drop": "DROP_VOLUME",
    "S2_surge": "ATYPICAL_SURGE",
    "S2_amount": "SPIKE_AMOUNT",
    "S3_declined": "SPIKE_DECLINED",
    "S4_interruption": "INTERRUPTION",
}

INDICATOR_OF_DETECTOR = {
    "S1_drop": "transaction_count",
    "S2_surge": "transaction_count",
    "S2_amount": "median_amount",
    "S3_declined": "rejection_rate",
    "S4_interruption": "transaction_count",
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


def _number(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return np.nan
    return value if np.isfinite(value) else np.nan


def _volume_expectation(row):
    """
    The expected count the S1/S2 volume tests actually used, and how it was
    obtained: the merchant's own reference x the weekday factor x the
    public-holiday factor (each 1.0 when not applicable).
    """
    reference = _number(row.get("ref_count"))
    expected = _number(row.get("expected_count", row.get("ref_count_weekday_adjusted")))
    if not np.isfinite(expected):
        expected = reference
    method = str(row.get("reference_source", ""))
    adjustments = []
    weekday = _number(row.get("weekday_factor"))
    if np.isfinite(weekday) and abs(weekday - 1.0) > 1e-9:
        adjustments.append("weekday")
    holiday = _number(row.get("holiday_factor"))
    if np.isfinite(holiday) and holiday < 1.0:
        adjustments.append("holiday")
    if adjustments and method:
        method = f"{method}_{'_'.join(adjustments)}_adjusted"
    return expected, reference, method


def _amount_day_volume(row):
    """
    (factor, sentence) stating the day's transaction count against the merchant's
    expected volume, from the computed values only. The amount test does not look
    at volume, so nothing here claims the volume was normal: it reports what it was.
    """
    count = _number(row.get("transaction_count"))
    expected, _, method = _volume_expectation(row)
    if not np.isfinite(count):
        return "transaction count unknown", ""
    if not np.isfinite(expected) or expected <= 0:
        return (f"{_fmt(count, 0)} transactions that day (no volume reference)",
                f" That day it processed {_fmt(count, 0)} transactions; no volume reference "
                f"is available to compare them with.")
    deviation = _deviation_pct(count, expected)
    return (f"{_fmt(count, 0)} transactions that day against an expected {_fmt(expected)} "
            f"({deviation:+.0f}%)",
            f" That day it processed {_fmt(count, 0)} transactions against an expected "
            f"{_fmt(expected)} a day ({method}); the amount test compares the size of each "
            f"transaction, not how many there were.")


def _context_factors(row):
    """Holiday and Isolation Forest context, appended to every explained row."""
    factors = []
    holiday = _number(row.get("holiday_factor"))
    if _number(row.get("is_public_holiday")) == 1 and np.isfinite(holiday):
        factors.append(f"public holiday: network activity at {_fmt(holiday * 100, 0)}% of the "
                       f"expected level that day, so the expected volume is lowered accordingly")
    tail = _number(row.get("if_tail_ratio"))
    if np.isfinite(tail) and tail >= 1.0:
        factors.append(f"multivariate check (Isolation Forest, informational only): unusual "
                       f"combination of indicators, tail ratio {_fmt(tail)}")
    return factors


HOLIDAY_NOTE = (" This day is a public holiday; its expected volume already allows for the "
                "network-wide holiday dip, so a real outage on the same day could be partly "
                "hidden by that allowance.")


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
    if _number(row.get("is_public_holiday")) == 1 and detector in (
            "S1_drop", "S2_surge", "S4_interruption"):
        state_note = HOLIDAY_NOTE + state_note
    indicator = INDICATOR_OF_DETECTOR[detector]
    reference_method = row.get("reference_source", "")
    factors = []

    if detector == "S1_drop":
        observed = row["transaction_count"]
        reference, _, reference_method = _volume_expectation(row)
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
        observed = row["transaction_count"]
        reference, _, reference_method = _volume_expectation(row)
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
        volume_factor, volume_sentence = _amount_day_volume(row)
        factors.append(volume_factor)
        text = (f"Merchant {merchant}'s typical transaction size on {date} was "
                f"{_fmt(observed)} against a usual median of {_fmt(reference)} "
                f"({reference_method}). The individual amounts are larger than this merchant's "
                f"own pattern, which is consistent with an unusual rise in transaction amounts "
                f"(S2/SPIKE_AMOUNT).{volume_sentence}"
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

    else:  # S4_interruption
        observed = 0
        reference = _number(row.get("ref_count"))
        holiday = _number(row.get("holiday_factor"))
        if np.isfinite(holiday) and holiday < 1.0:
            reference = reference * holiday
            reference_method = f"{reference_method}_holiday_adjusted"
        factors.append(f"zero transactions against a reference of {_fmt(reference)} a day")
        factors.append(f"interruption statistic {_fmt(row[detector])} (-log10 p)")
        text = (f"Merchant {merchant} recorded no transactions at all on {date}, although it "
                f"normally processes about {_fmt(reference, 1)} a day ({reference_method}). "
                f"This is consistent with an interruption of activity (S4)."
                f"{_probability_phrase(row[detector])}{state_note} "
                f"{INVESTIGATION_STEP[detector]}")

    factors.extend(_context_factors(row))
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
