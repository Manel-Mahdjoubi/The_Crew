"""
Incident prioritization (E3): turn E4's incidents into a "what first" queue.

For every incident this computes a status (detected, active, recovering,
resolved), four component scores (impact, urgency, confidence,
actionability), a weighted priority, a strict rank within its split, a
suggested role and first action, and plain-language reasons.

Small pure functions over pandas data: nothing is read from disk here.
build_priorities.py loads the files and calls prioritize().

Principles (decisions D-025 to D-029):
- E4's incidents and memberships are read, never changed.
- Each split is judged on its own data, up to its own last date.
- Recovery compares later days with a reference FROZEN at the incident's
  start (past days only), so an incident never lowers its own baseline.
- The model's anomaly_score is never used for confidence or priority.
- Transaction estimates are approximations, not financial losses.
- Every weight, base and threshold below is provisional.
"""

import math
from dataclasses import dataclass, field

import pandas as pd

from evidence import RATE_FLOOR

STATUSES = ("detected", "active", "recovering", "resolved")
OPEN_STATUSES = ("detected", "active")

PRIORITY_COLUMNS = [
    "incident_id", "split", "status", "status_as_of", "status_reason",
    "recovery_indicator", "frozen_reference", "estimated_affected_transactions", "estimate_basis",
    "impact", "urgency", "confidence", "actionability", "priority_score", "priority_rank",
    "suggested_owner", "suggested_action", "priority_reason",
]

# How each incident type is checked for recovery and estimated.
KIND = {
    "MERCHANT_INTERRUPTION": "volume", "MERCHANT_ACTIVITY_DROP": "volume",
    "MERCHANT_REJECTION": "rejection", "MERCHANT_SURGE": "surge", "MERCHANT_ATYPICAL": "atypical",
    "CHANNEL_REJECTION": "channel", "CATEGORY_ACTIVITY_LOSS": "category",
}
LABELS = {
    "MERCHANT_INTERRUPTION": "merchant interruption", "MERCHANT_ACTIVITY_DROP": "merchant activity drop",
    "MERCHANT_REJECTION": "merchant rejection increase", "MERCHANT_SURGE": "merchant surge",
    "MERCHANT_ATYPICAL": "atypical merchant pattern (S5)", "CHANNEL_REJECTION": "shared channel rejection",
    "CATEGORY_ACTIVITY_LOSS": "shared category activity loss",
}
# Temporary stand-in for the B1 impact matrix (D-027): rejection = interruption > drop > surge > atypical.
TYPE_IMPACT_BASE = {
    "CHANNEL_REJECTION": 50, "MERCHANT_REJECTION": 50, "MERCHANT_INTERRUPTION": 50,
    "MERCHANT_ACTIVITY_DROP": 40, "CATEGORY_ACTIVITY_LOSS": 40, "MERCHANT_SURGE": 25, "MERCHANT_ATYPICAL": 10,
}
TYPE_ACTIONABILITY = {
    "CHANNEL_REJECTION": 90, "MERCHANT_INTERRUPTION": 85, "MERCHANT_REJECTION": 85,
    "MERCHANT_ACTIVITY_DROP": 70, "CATEGORY_ACTIVITY_LOSS": 60, "MERCHANT_SURGE": 50, "MERCHANT_ATYPICAL": 30,
}
REJECTION_WITHOUT_CHANNEL_ACTIONABILITY = 70
URGENCY = {"detected": 100, "active": 100, "recovering": 60, "resolved": 20}

# Descriptive roles from the project brief: unconfirmed suggestions, not SATIM job titles (D-029).
TECH_OPS, MERCHANT_SUPPORT, ANALYST = ("Technical operations (channel / gateway)", "Merchant support",
                                       "Network monitoring analyst")
OWNERS = {
    "CHANNEL_REJECTION": TECH_OPS, "MERCHANT_INTERRUPTION": MERCHANT_SUPPORT,
    "MERCHANT_ACTIVITY_DROP": MERCHANT_SUPPORT, "MERCHANT_REJECTION": MERCHANT_SUPPORT,
    "CATEGORY_ACTIVITY_LOSS": ANALYST, "MERCHANT_SURGE": ANALYST, "MERCHANT_ATYPICAL": ANALYST,
}
ESTIMATE_PHRASES = {
    "volume_shortfall": "transactions below the frozen reference",
    "excess_declines": "declined transactions above the frozen rejection rate",
    "channel_excess_declines": "declined transactions on the channel above its frozen rate (all merchants, counted once)",
    "category_volume_shortfall": "transactions below the members' frozen references",
    "excess_transactions": "transactions above the frozen reference",
    "absolute_deviation": "transactions of absolute deviation from the frozen reference",
}
NOT_ESTIMABLE = "not_estimable_no_reference"


@dataclass(frozen=True)
class PrioritizationConfig:
    """Provisional values (D-026 to D-028). Configurable, not official SATIM rules."""
    weights: dict = field(default_factory=lambda: {"impact": 0.40, "urgency": 0.25,
                                                   "confidence": 0.20, "actionability": 0.15})
    volume_recovery_ratio: float = 0.80       # count >= 80% of the frozen mean
    rejection_recovery_margin: float = 0.05   # rate <= frozen rate + 5 points
    channel_recovery_z: float = 2.0           # channel z-score < 2 against the frozen rate
    surge_recovery_ratio: float = 1.50        # value <= 150% of the frozen mean
    resolved_consecutive_days: int = 2
    impact_scale_points: float = 30.0
    impact_scale_full: float = 100.0          # estimated transactions giving the full scale points
    impact_breadth_points: float = 20.0
    impact_breadth_full: int = 10             # merchants giving the full breadth points
    confidence_full_zscore: float = 20.0
    low_history_confidence_penalty: float = 20.0
    low_history_actionability_penalty: float = 15.0
    atypical_confidence_cap: float = 40.0


@dataclass(frozen=True)
class Context:
    """Everything prioritize() needs besides the incidents. Built by build_priorities.py."""
    merchant_day: pd.DataFrame   # indexed by (merchant_id, date); one split column; indicators and hist_* references
    channel_day: pd.DataFrame    # indexed by (payment_channel, date): transactions, declined, reference_rate
    flagged: frozenset           # (merchant_id, date) pairs the model flagged (is_anomaly = 1)
    as_of: dict                  # split -> last date of that split
    dates: dict                  # split -> sorted list of the split's dates


# --- small helpers -----------------------------------------------------------------

def _num(value, decimals=1) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return f"{value:,.{decimals}f}"


def _clamp(value, low=0.0, high=100.0) -> float:
    return max(low, min(high, value))


def _value(ctx: Context, merchant, date, column):
    key = (merchant, date)
    if key not in ctx.merchant_day.index:
        return float("nan")
    return ctx.merchant_day.at[key, column]


def _seed_rows(incident_id, members) -> pd.DataFrame:
    return members[(members["incident_id"] == incident_id) & (members["role"] == "seed")]


def _merchants(incident) -> list:
    return incident["merchant_ids"].split("; ")


# --- recovery reference and daily check ------------------------------------------------

def recovery_indicator(incident) -> str:
    kind = KIND[incident["incident_type"]]
    if kind == "surge":
        return "total_amount" if incident["evidence_indicator"] == "total_amount" else "transaction_count"
    return {"volume": "transaction_count", "rejection": "rejection_rate", "atypical": "model_flag",
            "channel": "channel_rejection_rate", "category": "member_transaction_count"}[kind]


REFERENCE_COLUMN = {"transaction_count": "hist_mean_count_28d", "total_amount": "hist_mean_total_amount_28d",
                    "rejection_rate": "hist_rejection_rate_28d"}


def frozen_reference(incident, ctx: Context) -> float:
    """The reference at the incident's START date (computed from earlier days only). NaN if none."""
    indicator, start = recovery_indicator(incident), incident["start_date"]
    if indicator == "model_flag":
        return float("nan")
    if indicator == "channel_rejection_rate":
        key = (incident["channels"], start)
        return ctx.channel_day.at[key, "reference_rate"] if key in ctx.channel_day.index else float("nan")
    if indicator == "member_transaction_count":
        refs = [_value(ctx, m, start, "hist_mean_count_28d") for m in _merchants(incident)]
        return float("nan") if any(pd.isna(r) for r in refs) else float(sum(refs))
    return float(_value(ctx, _merchants(incident)[0], start, REFERENCE_COLUMN[indicator]))


def needs_positive_reference(indicator) -> bool:
    return indicator in ("transaction_count", "total_amount", "member_transaction_count")


def is_normal_day(incident, date, reference, ctx: Context, cfg: PrioritizationConfig) -> bool:
    """Is this later day back within the normal band, against the frozen reference?"""
    indicator = recovery_indicator(incident)
    merchant = _merchants(incident)[0]
    if indicator == "model_flag":
        return (merchant, date) not in ctx.flagged and (merchant, date) in ctx.merchant_day.index
    if indicator == "channel_rejection_rate":
        key = (incident["channels"], date)
        if key not in ctx.channel_day.index:
            return False                                   # no transactions on the channel: cannot be normal
        row = ctx.channel_day.loc[key]
        p = max(reference, RATE_FLOOR)
        z = (row["declined"] / row["transactions"] - p) / math.sqrt(p * (1 - p) / row["transactions"])
        return z < cfg.channel_recovery_z
    if indicator == "member_transaction_count":
        counts = [_value(ctx, m, date, "transaction_count") for m in _merchants(incident)]
        return not any(pd.isna(c) for c in counts) and sum(counts) >= cfg.volume_recovery_ratio * reference
    value = _value(ctx, merchant, date, indicator)
    if pd.isna(value):
        return False                                       # e.g. no transactions: no rate to judge
    if indicator == "rejection_rate":
        return value <= reference + cfg.rejection_recovery_margin
    if KIND[incident["incident_type"]] == "surge":
        return value <= cfg.surge_recovery_ratio * reference
    return value >= cfg.volume_recovery_ratio * reference  # volume


def recovery_status(incident, ctx: Context, cfg: PrioritizationConfig) -> tuple[str, str, float]:
    """(status, reason, frozen reference). Uses only days of the incident's split up to its as-of date."""
    split, start, end = incident["split"], incident["start_date"], incident["end_date"]
    as_of = ctx.as_of[split]
    indicator = recovery_indicator(incident)
    reference = frozen_reference(incident, ctx)
    if end == as_of:
        status = "detected" if start == as_of else "active"
        return status, (f"Still flagged on {as_of}, the last {split} day; there is no later data yet."
                        if status == "active" else f"Started on {as_of}, the last {split} day."), reference
    missing = indicator != "model_flag" and (pd.isna(reference) or (needs_positive_reference(indicator)
                                                                     and reference <= 0))
    if missing:
        return "recovering", (f"Recovery cannot be verified: no {indicator} reference before {start} "
                              f"(insufficient history)."), reference
    later = [d for d in ctx.dates[split] if end < d <= as_of]
    normal = [is_normal_day(incident, d, reference, ctx, cfg) for d in later]
    need = cfg.resolved_consecutive_days
    band = _band(incident, indicator, reference, cfg)
    for i in range(len(later) - need + 1):
        if all(normal[i:i + need]):
            return "resolved", (f"Back within the normal band on {need} consecutive days "
                                f"({later[i]} to {later[i + need - 1]}) against the reference frozen on "
                                f"{start} ({band})."), reference
    count = sum(normal)
    if count:
        return "recovering", (f"{count} of {len(later)} day(s) since {end} back within the normal band "
                              f"({band}); {need} consecutive days are needed."), reference
    return "active", (f"No longer part of the incident after {end}, but none of the {len(later)} later day(s) "
                      f"up to {as_of} is back within the normal band ({band})."), reference


def _band(incident, indicator, reference, cfg: PrioritizationConfig) -> str:
    """The normal band in words, for the status reason."""
    if indicator == "model_flag":
        return "the model no longer flags the merchant"
    if indicator == "channel_rejection_rate":
        return f"channel z-score below {cfg.channel_recovery_z:g} against the frozen rate {reference:.1%}"
    if indicator == "rejection_rate":
        return (f"rejection rate at most {reference + cfg.rejection_recovery_margin:.1%}: frozen "
                f"{reference:.1%} + {cfg.rejection_recovery_margin * 100:g} points")
    if KIND[incident["incident_type"]] == "surge":
        return f"{indicator} at most {cfg.surge_recovery_ratio:.0%} of the frozen {_num(reference, 2)}"
    return f"{indicator} at least {cfg.volume_recovery_ratio:.0%} of the frozen {_num(reference, 2)}"


# --- estimate and components -----------------------------------------------------------

def estimate_affected(incident, members, ctx: Context) -> tuple[float, str]:
    """Approximate transactions involved, against the reference frozen at the incident's start."""
    kind = KIND[incident["incident_type"]]
    start, seeds = incident["start_date"], _seed_rows(incident["incident_id"], members)
    if kind == "channel":
        rate0 = frozen_reference(incident, ctx)
        if pd.isna(rate0):
            return float("nan"), NOT_ESTIMABLE
        total = 0.0
        for date in sorted(seeds["date"].unique()):
            key = (incident["channels"], date)
            if key in ctx.channel_day.index:
                row = ctx.channel_day.loc[key]
                total += max(0.0, row["declined"] - row["transactions"] * rate0)
        return round(total, 1), "channel_excess_declines"
    if kind == "category":
        reference = frozen_reference(incident, ctx)
        if pd.isna(reference):
            return float("nan"), NOT_ESTIMABLE
        total = 0.0
        for date in sorted(seeds["date"].unique()):
            counts = [_value(ctx, m, date, "transaction_count") for m in seeds.loc[seeds["date"] == date, "merchant_id"]]
            total += max(0.0, reference - sum(counts))
        return round(total, 1), "category_volume_shortfall"

    merchant = _merchants(incident)[0]
    count_ref = _value(ctx, merchant, start, "hist_mean_count_28d")
    if kind == "rejection":
        rate0 = _value(ctx, merchant, start, "hist_rejection_rate_28d")
        if pd.isna(rate0):
            return float("nan"), NOT_ESTIMABLE
        total = sum(max(0.0, _value(ctx, merchant, d, "declined_count") - _value(ctx, merchant, d, "transaction_count")
                        * rate0) for d in seeds["date"])
        return round(total, 1), "excess_declines"
    if pd.isna(count_ref):
        return float("nan"), NOT_ESTIMABLE
    counts = [_value(ctx, merchant, d, "transaction_count") for d in seeds["date"]]
    if kind == "volume":
        return round(sum(max(0.0, count_ref - c) for c in counts), 1), "volume_shortfall"
    if kind == "surge":
        return round(sum(max(0.0, c - count_ref) for c in counts), 1), "excess_transactions"
    return round(sum(abs(c - count_ref) for c in counts), 1), "absolute_deviation"


def impact_score(incident, estimate, cfg: PrioritizationConfig) -> tuple[float, str]:
    base = TYPE_IMPACT_BASE[incident["incident_type"]]
    scale = 0.0 if pd.isna(estimate) else cfg.impact_scale_points * min(1.0, estimate / cfg.impact_scale_full)
    merchants = int(max(incident["merchant_count"], incident["affected_merchants_on_channel"]))
    breadth = cfg.impact_breadth_points * min(1.0, (merchants - 1) / (cfg.impact_breadth_full - 1))
    score = round(_clamp(base + scale + breadth), 2)
    return score, (f"{LABELS[incident['incident_type']]} base {base}; scale +{scale:.1f}; "
                   f"{merchants} merchant(s) involved +{breadth:.1f}")


def urgency_score(status) -> float:
    return float(URGENCY[status])


def confidence_score(incident, seed_days, cfg: PrioritizationConfig) -> tuple[float, str]:
    """Strength of the incident's evidence. The model's anomaly_score is deliberately not used."""
    if incident["evidence_scope"] == "channel_network" and not pd.isna(incident["evidence_zscore"]):
        strength = min(1.0, incident["evidence_zscore"] / cfg.confidence_full_zscore)
        basis = f"channel z-score {incident['evidence_zscore']:.1f}"
    else:
        observed, reference = incident["evidence_observed"], incident["evidence_reference"]
        if pd.isna(reference) or reference <= 0 or pd.isna(observed):
            strength, basis = 0.0, "no usable reference"
        else:
            deviation = abs(observed - reference) / reference
            strength, basis = min(1.0, deviation), f"{deviation:.0%} deviation from the reference"
    score = 40 + 40 * strength + min(15, 5 * max(0, seed_days - 1))
    notes = [basis, f"{seed_days} seed day(s)"]
    if incident["incident_type"] == "MERCHANT_ATYPICAL":
        score = min(score, cfg.atypical_confidence_cap)
        notes.append(f"S5-only, capped at {cfg.atypical_confidence_cap:g}")
    if incident["low_history"] == 1:
        score -= cfg.low_history_confidence_penalty
        notes.append(f"limited history -{cfg.low_history_confidence_penalty:g}")
    return round(_clamp(score), 2), "; ".join(notes)


def actionability_score(incident, cfg: PrioritizationConfig) -> tuple[float, str]:
    kind = incident["incident_type"]
    channel = incident["channels"] if isinstance(incident["channels"], str) else ""
    score = TYPE_ACTIONABILITY[kind]
    if kind == "MERCHANT_REJECTION" and not channel:
        score = REJECTION_WITHOUT_CHANNEL_ACTIONABILITY
    note = {"CHANNEL_REJECTION": "the evidence names one channel",
            "MERCHANT_INTERRUPTION": "one merchant with no activity",
            "MERCHANT_REJECTION": f"one merchant{' and one channel' if channel else ''}",
            "MERCHANT_ACTIVITY_DROP": "one merchant", "CATEGORY_ACTIVITY_LOSS": "one category",
            "MERCHANT_SURGE": "a possible business event to verify",
            "MERCHANT_ATYPICAL": "no single indicator to check"}[kind]
    if incident["low_history"] == 1:
        score -= cfg.low_history_actionability_penalty
        note += f"; limited history -{cfg.low_history_actionability_penalty:g}"
    return round(_clamp(score), 2), note


def priority_score(components: dict, cfg: PrioritizationConfig) -> float:
    return round(sum(cfg.weights[name] * components[name] for name in cfg.weights), 2)


# --- owner and action ------------------------------------------------------------------

def owner_and_action(incident) -> tuple[str, str]:
    kind, merchants = incident["incident_type"], incident["merchant_ids"]
    when = (f"on {incident['start_date']}" if incident["start_date"] == incident["end_date"]
            else f"from {incident['start_date']} to {incident['end_date']}")
    channel = incident["channels"] if isinstance(incident["channels"], str) else ""
    actions = {
        "CHANNEL_REJECTION": (f"Check authorization and connectivity on {channel} {when}; "
                              f"{int(incident['affected_merchants_on_channel'])} merchants had declined payments on it."),
        "CATEGORY_ACTIVITY_LOSS": (f"Review the {incident['categories']} merchants {when} and check whether a "
                                   f"calendar or demand effect explains the lower activity."),
        "MERCHANT_INTERRUPTION": (f"Contact {merchants} about its payment activity {when}: check whether the "
                                  f"terminal or connection was down, or whether a closure was planned."),
        "MERCHANT_ACTIVITY_DROP": f"Contact {merchants} about its lower payment activity {when}.",
        "MERCHANT_REJECTION": (f"Review the declined payments of {merchants} {when}"
                               + (f", starting with {channel}." if channel else ".")),
        "MERCHANT_SURGE": f"Check whether a known business event explains the higher activity of {merchants} {when}.",
        "MERCHANT_ATYPICAL": (f"Review the daily indicators of {merchants} {when}; no single indicator crossed "
                              f"its threshold, so confidence is lower."),
    }
    return OWNERS[kind], actions[kind]


# --- assembly ------------------------------------------------------------------------

def rank_within_split(table: pd.DataFrame) -> pd.Series:
    """Strict 1..n per split: priority_score, then urgency, then impact (all descending), then incident_id."""
    ordered = table.sort_values(["split", "priority_score", "urgency", "impact", "incident_id"],
                                ascending=[True, False, False, False, True], kind="stable")
    ranks = ordered.groupby("split").cumcount() + 1
    return ranks.reindex(table.index)


def prioritize(incidents: pd.DataFrame, members: pd.DataFrame, ctx: Context,
               config: PrioritizationConfig | None = None) -> pd.DataFrame:
    cfg = config or PrioritizationConfig()
    rows = []
    for _, incident in incidents.iterrows():
        status, status_reason, reference = recovery_status(incident, ctx, cfg)
        estimate, basis = estimate_affected(incident, members, ctx)
        seed_days = _seed_rows(incident["incident_id"], members)["date"].nunique()
        impact, impact_note = impact_score(incident, estimate, cfg)
        confidence, confidence_note = confidence_score(incident, seed_days, cfg)
        actionability, actionability_note = actionability_score(incident, cfg)
        components = {"impact": impact, "urgency": urgency_score(status),
                      "confidence": confidence, "actionability": actionability}
        owner, action = owner_and_action(incident)
        rows.append({
            "incident_id": incident["incident_id"], "split": incident["split"], "status": status,
            "status_as_of": ctx.as_of[incident["split"]], "status_reason": status_reason,
            "recovery_indicator": recovery_indicator(incident),
            "frozen_reference": None if pd.isna(reference) else round(float(reference), 6),
            "estimated_affected_transactions": None if pd.isna(estimate) else estimate,
            "estimate_basis": basis, **components,
            "priority_score": priority_score(components, cfg),
            "suggested_owner": owner, "suggested_action": action,
            "_notes": (impact_note, confidence_note, actionability_note),
        })
    table = pd.DataFrame(rows)
    if table.empty:
        return pd.DataFrame(columns=PRIORITY_COLUMNS)
    table["priority_rank"] = rank_within_split(table).astype("int64")
    sizes = table.groupby("split")["incident_id"].transform("size")
    table["priority_reason"] = [priority_reason(row, size, cfg) for (_, row), size in zip(table.iterrows(), sizes)]
    # "test" sorts before "train": the operational queue comes first, each split in rank order.
    return table.sort_values(["split", "priority_rank"], ignore_index=True)[PRIORITY_COLUMNS]


def priority_reason(row, split_size, cfg: PrioritizationConfig) -> str:
    impact_note, confidence_note, actionability_note = row["_notes"]
    w = cfg.weights
    if pd.isna(row["estimated_affected_transactions"]):
        estimate = "affected transactions not estimable (no reference)"
    else:
        estimate = f"about {row['estimated_affected_transactions']:,.1f} {ESTIMATE_PHRASES[row['estimate_basis']]}"
    text = (f"Rank {row['priority_rank']} of {split_size} in {row['split']}: priority {row['priority_score']:.2f} = "
            f"{w['impact']:.2f} x impact {row['impact']:.1f} + {w['urgency']:.2f} x urgency {row['urgency']:.0f} + "
            f"{w['confidence']:.2f} x confidence {row['confidence']:.1f} + "
            f"{w['actionability']:.2f} x actionability {row['actionability']:.0f}. "
            f"Impact: {impact_note} ({estimate}). Urgency: {row['status']} as of {row['status_as_of']}. "
            f"Confidence: {confidence_note}. Actionability: {actionability_note}. "
            f"Estimates are approximate transaction counts, not financial losses; weights are provisional.")
    return text
