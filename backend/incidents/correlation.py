"""
Incident correlation (E4): turn model-flagged merchant-days into incidents.

Input: the rows of outputs/anomalies.csv (model predictions, never the
training labels) and the Evidence computed in evidence.py.
Output: one row per incident plus its member anomalies.

Rules, applied in this order (each flagged row ends in at most one incident):

  Only rows with is_anomaly = 1 are considered. Rows with signal S1-S4 are
  "seeds" and can start incidents; S5 (atypical, Isolation Forest) cannot
  start a shared incident.
  Signal families: volume loss {S1, S4}, surge {S2}, rejection {S3}. Only
  rows of the same family are ever linked.

  R1  Shared channel rejection: on one day, >= min_shared_merchants S3 seeds
      that each declined payments on one channel, with >= min_channel_decline_share
      of their declines on it, while that channel's rejection rate across all
      merchants is unusual against its own previous 28 days (z >= channel_z_min).
  R2  Shared category activity loss: on one day, >= min_shared_merchants S1/S4
      seeds in one category, the category's volume >= category_loss_min below
      expected, and at least category_vs_network_margin worse than the whole
      network (a network-wide dip is more consistent with a calendar or demand
      effect than with a shared incident).
      R1 and R2 merge consecutive days of the same channel / category.
  R3  Single-merchant episodes: each merchant's remaining seeds, same family,
      on consecutive days. A normal day is never bridged.
  R4  S5 rows: excluded with fewer than min_history_days of history; otherwise
      attached as "supporting" to the same merchant's R3 episode if on the day
      before or after it; otherwise a MERCHANT_ATYPICAL incident (consecutive
      S5 days of one merchant form one incident).

Members are model-flagged merchant-days only. Other merchants that show the
same pattern are reported as evidence (affected_merchants_on_channel), never
added as members. Incidents never cross the train/test boundary.

Wording: groups are "possible shared incidents". The data is daily, so it
shows events on the same day, not at the same moment, and it does not
establish a root cause.
"""

from dataclasses import dataclass, field

import pandas as pd

from evidence import Evidence

FAMILIES = {"S1": "volume_loss", "S4": "volume_loss", "S2": "surge", "S3": "rejection"}
SUPPORT_SIGNAL = "S5"
ANOMALY_COLUMNS = ["merchant_id", "date", "split", "anomaly_score", "is_anomaly", "signal",
                   "anomaly_type", "indicator", "observed_value", "reference_value", "reference_method"]

INCIDENT_COLUMNS = [
    "incident_id", "scope", "incident_type", "split", "start_date", "end_date", "days",
    "merchant_count", "merchant_ids", "channels", "categories", "signals",
    "anomaly_count", "max_anomaly_score",
    "evidence_scope", "evidence_indicator", "evidence_observed", "evidence_reference", "reference_method",
    "evidence_zscore", "affected_merchants_on_channel", "low_history", "grouping_reason",
]
# What the evidence_* columns describe, per incident type, and how evidence_reference is obtained.
EVIDENCE_SCOPES = {"CHANNEL_REJECTION": "channel_network", "CATEGORY_ACTIVITY_LOSS": "category"}  # else "merchant"
CHANNEL_REFERENCE_METHOD = "channel_previous_28_days"
CATEGORY_REFERENCE_METHOD = "sum_of_merchant_28d_baselines"
# S5 rows: the detector writes "multivariate_isolation_forest" (how the row was DETECTED), while its
# reference_value is the reference of a display metric (transaction_count). E4 reports how that value
# was obtained: the merchant's own 28-day mean when it matches it exactly, otherwise this explicit label.
S5_DETECTOR_METHOD = "multivariate_isolation_forest"
S5_DISPLAY_REFERENCE_METHOD = "s5_display_metric_reference"
REFERENCE_MATCH_TOLERANCE = 5e-5   # processed baselines are stored with 4 decimals
MEMBER_COLUMNS = ["incident_id", "merchant_id", "date", "signal", "anomaly_score", "role"]
EXCLUDED_COLUMNS = ["merchant_id", "date", "split", "signal", "anomaly_score", "reason"]
FORBIDDEN_WORDS = ["fraud", "simultaneous", "root cause is", "caused by", "confirmed"]

DAILY_CAVEAT = ("The data is daily: it shows these on the same day, not at the same moment, "
                "and it does not establish a root cause.")


@dataclass(frozen=True)
class CorrelationConfig:
    """Configurable thresholds. The current defaults are documented in docs/decision_log.md (D-022).
    They remain provisional, subject to team validation, and were chosen by inspecting the
    training period only."""
    channel_z_min: float = 4.0                 # channel rejection z-score vs its previous 28 days
    min_shared_merchants: int = 3              # flagged merchants needed for a shared incident
    min_channel_decline_share: float = 0.50    # share of the merchants' declines on that channel
    category_loss_min: float = 0.30            # category volume at least 30% below expected
    category_vs_network_margin: float = 0.15   # ...and at least 15 points worse than the network
    min_history_days: int = 7                  # S5 rows with less history are excluded
    excluded_channels: tuple = ("Unknown",)    # "Unknown" (missing channel) is never a shared channel


@dataclass
class CorrelationResult:
    incidents: pd.DataFrame
    members: pd.DataFrame
    excluded: pd.DataFrame


@dataclass
class _Group:
    scope: str
    incident_type: str
    rows: pd.DataFrame                 # member rows (flagged anomalies) with a `role` column
    channels: list = field(default_factory=list)
    evidence: dict = field(default_factory=dict)
    reason: str = ""


# --- helpers -------------------------------------------------------------------

def _num(value) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    value = float(value)
    if abs(value) >= 1000:
        return f"{value:,.2f}"
    if value.is_integer():
        return str(int(value))
    return f"{value:.4g}"


def _dates(rows: pd.DataFrame) -> str:
    first, last = rows["date"].min(), rows["date"].max()
    return f"on {first}" if first == last else f"from {first} to {last}"


def _runs(rows: pd.DataFrame) -> list[pd.DataFrame]:
    """Split rows (one entity) into runs of consecutive calendar days. Never bridges a gap."""
    rows = rows.sort_values("day")
    breaks = rows["day"].diff().dt.days.ne(1).cumsum()
    return [run for _, run in rows.groupby(breaks, sort=True)]


def flagged_rows(anomalies: pd.DataFrame, context: pd.DataFrame) -> pd.DataFrame:
    """Model-flagged rows (is_anomaly = 1) with each merchant-day's category and history."""
    missing = [c for c in ANOMALY_COLUMNS if c not in anomalies.columns]
    if missing:
        raise ValueError(f"anomalies are missing column(s) {missing}")
    rows = anomalies.loc[anomalies["is_anomaly"] == 1, ANOMALY_COLUMNS]
    context_columns = ["merchant_id", "date", "merchant_category", "history_days", "hist_mean_count_28d"]
    context = context.reindex(columns=context_columns)   # hist_mean_count_28d may be absent: then empty
    rows = rows.merge(context, on=["merchant_id", "date"], how="left", validate="one_to_one")
    if rows["merchant_category"].isna().any():
        unknown = rows.loc[rows["merchant_category"].isna(), ["merchant_id", "date"]].head(3).values.tolist()
        raise ValueError(f"flagged rows without a processed merchant-day, e.g. {unknown}")
    unexpected = set(rows["signal"]) - set(FAMILIES) - {SUPPORT_SIGNAL}
    if unexpected:
        raise ValueError(f"flagged rows with unexpected signal(s) {sorted(map(str, unexpected))}")
    rows = rows.assign(day=pd.to_datetime(rows["date"]), family=rows["signal"].map(FAMILIES))
    return rows.sort_values(["date", "merchant_id"], ignore_index=True)


# --- R1: shared channel rejection ------------------------------------------------

def _channel_groups(seeds, ev: Evidence, cfg: CorrelationConfig) -> list[_Group]:
    mcd = ev.merchant_channel_day
    channel_day = ev.channel_day.set_index(["payment_channel", "date"])
    daily = []  # (split, channel, date, member rows, stats)
    for (split, date), rows in seeds[seeds["signal"] == "S3"].groupby(["split", "date"], sort=True):
        if rows["merchant_id"].nunique() < cfg.min_shared_merchants:
            continue
        declines = mcd[(mcd["date"] == date) & mcd["merchant_id"].isin(rows["merchant_id"]) & (mcd["declined"] > 0)]
        total_by_merchant = declines.groupby("merchant_id")["declined"].sum()
        candidates = (declines[~declines["payment_channel"].isin(cfg.excluded_channels)]
                      .groupby("payment_channel")["declined"].sum().sort_values(ascending=False, kind="stable"))
        taken = set()
        for channel in candidates.index:
            on_channel = declines[(declines["payment_channel"] == channel) & ~declines["merchant_id"].isin(taken)]
            merchants = sorted(on_channel["merchant_id"].unique())
            if len(merchants) < cfg.min_shared_merchants:
                continue
            on, total = int(on_channel["declined"].sum()), int(total_by_merchant[merchants].sum())
            if total == 0 or on / total < cfg.min_channel_decline_share:
                continue
            if (channel, date) not in channel_day.index:
                continue
            stats = channel_day.loc[(channel, date)]
            if pd.isna(stats["zscore"]) or stats["zscore"] < cfg.channel_z_min:
                continue
            taken.update(merchants)
            daily.append((split, channel, date, rows[rows["merchant_id"].isin(merchants)],
                          {"on": on, "total": total, **stats.to_dict()}))

    groups = []
    daily.sort(key=lambda d: (d[0], d[1], d[2]))
    current = []
    for item in daily + [None]:
        if current and (item is None or item[0] != current[-1][0] or item[1] != current[-1][1]
                        or (pd.Timestamp(item[2]) - pd.Timestamp(current[-1][2])).days != 1):
            groups.append(_channel_group(current, mcd))
            current = []
        if item is not None:
            current.append(item)
    return groups


def _channel_group(days, mcd) -> _Group:
    split, channel = days[0][0], days[0][1]
    rows = pd.concat([d[3] for d in days]).assign(role="seed")
    peak = max(days, key=lambda d: (d[4]["zscore"], d[2]))
    stats = peak[4]
    on, total = sum(d[4]["on"] for d in days), sum(d[4]["total"] for d in days)
    dates = [d[2] for d in days]
    affected = mcd[(mcd["payment_channel"] == channel) & mcd["date"].isin(dates) & (mcd["declined"] > 0)]
    affected_count = int(affected["merchant_id"].nunique())
    reason = (
        f"Possible shared incident: {rows['merchant_id'].nunique()} merchants were flagged for a rejection "
        f"increase (S3) {_dates(rows)}. {on} of their {total} declined payments were on {channel}. "
        f"On {peak[2]}, that channel's rejection rate across all merchants was {stats['rejection_rate']:.1%} "
        f"against {stats['reference_rate']:.1%} over the previous 28 days (z = {stats['zscore']:.1f}), and "
        f"{affected_count} merchants had at least one declined {channel} payment. {DAILY_CAVEAT}"
    )
    return _Group("shared", "CHANNEL_REJECTION", rows, [channel], {
        "evidence_scope": EVIDENCE_SCOPES["CHANNEL_REJECTION"],
        "evidence_indicator": "channel_rejection_rate", "evidence_observed": stats["rejection_rate"],
        "evidence_reference": stats["reference_rate"], "reference_method": CHANNEL_REFERENCE_METHOD,
        "evidence_zscore": stats["zscore"], "affected_merchants_on_channel": affected_count}, reason)


# --- R2: shared category activity loss ---------------------------------------------

def _category_groups(seeds, ev: Evidence, cfg: CorrelationConfig) -> list[_Group]:
    category_day = ev.category_day.set_index(["merchant_category", "date"])
    network_day = ev.network_day.set_index("date")
    daily = []
    volume = seeds[seeds["family"] == "volume_loss"]
    for (split, category, date), rows in volume.groupby(["split", "merchant_category", "date"], sort=True):
        if rows["merchant_id"].nunique() < cfg.min_shared_merchants or (category, date) not in category_day.index:
            continue
        cat = category_day.loc[(category, date)]
        network_loss = network_day.loc[date, "activity_loss"] if date in network_day.index else float("nan")
        network_loss = 0.0 if pd.isna(network_loss) else float(network_loss)
        if pd.isna(cat["activity_loss"]) or cat["activity_loss"] < cfg.category_loss_min:
            continue
        if cat["activity_loss"] - network_loss < cfg.category_vs_network_margin:
            continue  # the whole network is down too: not evidence of a category-specific incident
        daily.append((split, category, date, rows, {**cat.to_dict(), "network_loss": network_loss}))

    groups, current = [], []
    daily.sort(key=lambda d: (d[0], d[1], d[2]))
    for item in daily + [None]:
        if current and (item is None or item[0] != current[-1][0] or item[1] != current[-1][1]
                        or (pd.Timestamp(item[2]) - pd.Timestamp(current[-1][2])).days != 1):
            groups.append(_category_group(current))
            current = []
        if item is not None:
            current.append(item)
    return groups


def _category_group(days) -> _Group:
    category = days[0][1]
    rows = pd.concat([d[3] for d in days]).assign(role="seed")
    peak = max(days, key=lambda d: (d[4]["activity_loss"], d[2]))
    stats = peak[4]
    network = stats["network_loss"]
    network_text = f"{network:.0%} lower" if network >= 0 else f"{-network:.0%} higher"
    reason = (
        f"Possible shared incident: {rows['merchant_id'].nunique()} merchants in {category} were flagged for an "
        f"activity drop or interruption (S1/S4) {_dates(rows)}. On {peak[2]}, the category processed "
        f"{_num(stats['transaction_count'])} payments against about {_num(round(stats['reference_count']))} expected "
        f"({stats['activity_loss']:.0%} lower), while the whole network was {network_text} than expected. "
        f"{DAILY_CAVEAT}"
    )
    return _Group("shared", "CATEGORY_ACTIVITY_LOSS", rows, [], {
        "evidence_scope": EVIDENCE_SCOPES["CATEGORY_ACTIVITY_LOSS"],
        "evidence_indicator": "category_transaction_count", "evidence_observed": stats["transaction_count"],
        "evidence_reference": stats["reference_count"], "reference_method": CATEGORY_REFERENCE_METHOD,
        "evidence_zscore": None, "affected_merchants_on_channel": None}, reason)


# --- R3: single-merchant episodes ---------------------------------------------------

def _merchant_groups(seeds, ev: Evidence, cfg: CorrelationConfig) -> list[_Group]:
    groups = []
    for _, rows in seeds.groupby(["split", "merchant_id", "family"], sort=True):
        for run in _runs(rows):
            groups.append(_merchant_group(run.assign(role="seed"), ev, cfg))
    return groups


def _merchant_type(run) -> str:
    family = run["family"].iloc[0]
    if family == "rejection":
        return "MERCHANT_REJECTION"
    if family == "surge":
        return "MERCHANT_SURGE"
    return "MERCHANT_INTERRUPTION" if (run["signal"] == "S4").all() else "MERCHANT_ACTIVITY_DROP"


def _merchant_group(run, ev: Evidence, cfg: CorrelationConfig) -> _Group:
    channels, share_text = [], ""
    if run["family"].iloc[0] == "rejection":
        mcd = ev.merchant_channel_day
        declines = mcd[(mcd["merchant_id"] == run["merchant_id"].iloc[0]) & mcd["date"].isin(run["date"])]
        by_channel = declines.groupby("payment_channel")["declined"].sum().sort_values(ascending=False, kind="stable")
        if by_channel.sum() > 0 and by_channel.index[0] not in cfg.excluded_channels:
            on, total = int(by_channel.iloc[0]), int(by_channel.sum())   # actual counts, not a rounded share
            if on / total >= cfg.min_channel_decline_share:
                channels = [by_channel.index[0]]
                share_text = f" {on} of {total} declined payments ({on / total:.0%}) were on {channels[0]}."
    return _Group("merchant", _merchant_type(run), run, channels, reason=share_text)


# --- R4: S5 rows --------------------------------------------------------------------

def _attach_s5(s5, merchant_groups, cfg: CorrelationConfig):
    """Attach S5 rows to an adjacent R3 episode of the same merchant, or return them as leftovers."""
    excluded = s5[s5["history_days"] < cfg.min_history_days].assign(
        reason=f"S5 with fewer than {cfg.min_history_days} days of history")
    leftovers = []
    for index, row in s5[s5["history_days"] >= cfg.min_history_days].iterrows():
        best = None
        for position, group in enumerate(merchant_groups):
            seeds = group.rows[group.rows["role"] == "seed"]
            if seeds["merchant_id"].iloc[0] != row["merchant_id"] or seeds["split"].iloc[0] != row["split"]:
                continue
            start, end = seeds["day"].min(), seeds["day"].max()
            if start - pd.Timedelta(days=1) <= row["day"] <= end + pd.Timedelta(days=1):
                distance = min(abs((row["day"] - start).days), abs((row["day"] - end).days))
                key = (distance, start)
                if best is None or key < best[0]:
                    best = (key, position)
        if best is None:
            leftovers.append(index)
        else:
            group = merchant_groups[best[1]]
            group.rows = pd.concat([group.rows, s5.loc[[index]].assign(role="supporting")])
    leftovers = s5.loc[leftovers]
    atypical = []
    for _, rows in leftovers.groupby(["split", "merchant_id"], sort=True):
        for run in _runs(rows):
            atypical.append(_Group("merchant", "MERCHANT_ATYPICAL", run.assign(role="seed")))
    return atypical, excluded


# --- assembly -------------------------------------------------------------------------

def _days(n: int, word: str = "day") -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _top_seed(rows: pd.DataFrame) -> pd.Series:
    """The highest-scoring seed row (earliest date on ties). Supporting S5 rows never qualify."""
    seeds = rows[rows["role"] == "seed"]
    return seeds.sort_values(["anomaly_score", "date"], ascending=[False, True]).iloc[0]


def _reference_method(row: pd.Series) -> str:
    """How `reference_value` of a seed row was obtained.

    S1-S4 rows: the detector's own reference_method. S5 rows: the detector's value names the
    detection method, not the displayed reference, so it is replaced by `merchant_28d_history`
    when the displayed transaction_count reference equals the merchant-day's own 28-day mean,
    and by an explicit display-metric label otherwise."""
    if row["reference_method"] != S5_DETECTOR_METHOD:
        return row["reference_method"]
    matches_28d = (row["indicator"] == "transaction_count" and pd.notna(row["reference_value"])
                   and pd.notna(row["hist_mean_count_28d"])
                   and abs(row["reference_value"] - row["hist_mean_count_28d"]) <= REFERENCE_MATCH_TOLERANCE)
    return "merchant_28d_history" if matches_28d else S5_DISPLAY_REFERENCE_METHOD


def _span(rows: pd.DataFrame) -> int:
    return int((rows["day"].max() - rows["day"].min()).days) + 1


def _merchant_reason(group: _Group, cfg: CorrelationConfig) -> str:
    rows = group.rows
    merchant = rows["merchant_id"].iloc[0]
    seeds = rows[rows["role"] == "seed"]
    supporting = rows[rows["role"] == "supporting"]
    top = _top_seed(rows)
    span = _span(rows)
    reference = ("no historical reference" if pd.isna(top["reference_value"])
                 else f"a reference of {_num(top['reference_value'])} ({_reference_method(top)})")
    if group.incident_type == "MERCHANT_ATYPICAL":
        text = (f"Single-merchant incident: {merchant}'s overall daily pattern was flagged as atypical (S5) "
                f"{_dates(seeds)} ({_days(len(seeds), 'seed day')}), spanning {_days(span, 'calendar day')}, with no single "
                f"required signal (S1-S4) crossing its threshold. Lower confidence. Highest-scoring seed day "
                f"{top['date']}: {top['indicator']} {_num(top['observed_value'])} against {reference}; this "
                f"indicator is a representative display metric, not necessarily the feature behind the S5 "
                f"detection.")
    else:
        signals = ", ".join(sorted(seeds["signal"].unique()))
        kind = "seed day" if len(seeds) == 1 else "consecutive seed days"
        text = f"Single-merchant incident: {merchant} had {len(seeds)} {kind} ({signals}) {_dates(seeds)}"
        if len(supporting):
            text += (f" and {_days(len(supporting), 'adjacent atypical (S5) supporting day')}, spanning "
                     f"{_days(span, 'calendar day')} {_dates(rows)}.")
        else:
            text += f", spanning {_days(span, 'calendar day')}."
        text += (f" Highest-scoring seed day {top['date']}: {top['indicator']} "
                 f"{_num(top['observed_value'])} against {reference}.")
    text += group.reason
    if (rows["history_days"] < cfg.min_history_days).any():
        text += (f" Limited history (fewer than {cfg.min_history_days} days): the available historical "
                 f"evidence is less reliable.")
    return text


def _incident_row(group: _Group, cfg: CorrelationConfig) -> dict:
    rows = group.rows
    if group.scope == "merchant":
        top = _top_seed(rows)
        evidence = {"evidence_scope": "merchant", "evidence_indicator": top["indicator"],
                    "evidence_observed": top["observed_value"], "evidence_reference": top["reference_value"],
                    "reference_method": _reference_method(top),   # how evidence_reference was obtained
                    "evidence_zscore": None, "affected_merchants_on_channel": None}
        reason = _merchant_reason(group, cfg)
    else:
        evidence, reason = group.evidence, group.reason
    start, end = rows["day"].min(), rows["day"].max()
    return {
        "scope": group.scope, "incident_type": group.incident_type, "split": rows["split"].iloc[0],
        "start_date": rows["date"].min(), "end_date": rows["date"].max(), "days": int((end - start).days) + 1,
        "merchant_count": int(rows["merchant_id"].nunique()),
        "merchant_ids": "; ".join(sorted(rows["merchant_id"].unique())),
        "channels": "; ".join(group.channels),
        "categories": "; ".join(sorted(rows["merchant_category"].unique())),
        "signals": "; ".join(sorted(rows["signal"].unique())),
        "anomaly_count": int(len(rows)),
        # Seed rows only: a supporting S5 row never sets the incident's primary score.
        # This is the strongest model score among the seeds, not a confidence for the incident.
        "max_anomaly_score": float(rows.loc[rows["role"] == "seed", "anomaly_score"].max()),
        **evidence,
        "low_history": int((rows["history_days"] < cfg.min_history_days).any()),
        "grouping_reason": reason,
        "_rows": rows,
    }


def _not_in(rows: pd.DataFrame, groups: list[_Group]) -> pd.DataFrame:
    """Rows not already used by one of `groups` (each flagged row joins at most one incident)."""
    used = {(m, d) for g in groups for m, d in zip(g.rows["merchant_id"], g.rows["date"])}
    keep = pd.Series([(m, d) not in used for m, d in zip(rows["merchant_id"], rows["date"])],
                     index=rows.index, dtype=bool)
    return rows.loc[keep]


def correlate(anomalies: pd.DataFrame, ev: Evidence, config: CorrelationConfig | None = None) -> CorrelationResult:
    cfg = config or CorrelationConfig()
    flagged = flagged_rows(anomalies, ev.merchant_context)
    seeds = flagged[flagged["signal"].isin(list(FAMILIES))]
    s5 = flagged[flagged["signal"] == SUPPORT_SIGNAL]

    shared = _channel_groups(seeds, ev, cfg)                      # R1
    shared += _category_groups(_not_in(seeds, shared), ev, cfg)   # R2
    merchant = _merchant_groups(_not_in(seeds, shared), ev, cfg)  # R3
    atypical, excluded = _attach_s5(s5, merchant, cfg)            # R4

    rows = [_incident_row(g, cfg) for g in shared + merchant + atypical]
    scope_order = {"shared": 0, "merchant": 1}
    rows.sort(key=lambda r: (r["start_date"], scope_order[r["scope"]], r["incident_type"], r["merchant_ids"]))
    width = max(3, len(str(len(rows))))
    members = []
    for number, row in enumerate(rows, start=1):
        row["incident_id"] = f"INC-{number:0{width}d}"
        member = row.pop("_rows").assign(incident_id=row["incident_id"])
        members.append(member[MEMBER_COLUMNS])

    incidents = pd.DataFrame(rows, columns=INCIDENT_COLUMNS)
    members = (pd.concat(members, ignore_index=True) if members else pd.DataFrame(columns=MEMBER_COLUMNS))
    members = members.sort_values(["incident_id", "date", "merchant_id"], ignore_index=True)
    members["anomaly_score"] = members["anomaly_score"].astype(float)
    excluded = excluded[EXCLUDED_COLUMNS].sort_values(["date", "merchant_id"], ignore_index=True)
    return CorrelationResult(incidents, members, excluded)


def check_result(result: CorrelationResult, anomalies: pd.DataFrame, config: CorrelationConfig | None = None):
    """Invariants every correlation result must satisfy. Raises ValueError on the first violation."""
    cfg = config or CorrelationConfig()
    inc, mem, exc = result.incidents, result.members, result.excluded
    flagged = anomalies[anomalies["is_anomaly"] == 1]
    flagged_keys = set(zip(flagged["merchant_id"], flagged["date"]))
    member_keys = list(zip(mem["merchant_id"], mem["date"]))
    excluded_keys = set(zip(exc["merchant_id"], exc["date"]))
    problems = []
    if inc["incident_id"].duplicated().any():
        problems.append("duplicate incident_id")
    if len(member_keys) != len(set(member_keys)):
        problems.append("a merchant-day belongs to more than one incident")
    if not set(member_keys) <= flagged_keys:
        problems.append("a member is not a model-flagged row")
    if set(member_keys) & excluded_keys:
        problems.append("a row is both a member and excluded")
    if set(member_keys) | excluded_keys != flagged_keys:
        problems.append("some flagged rows are neither members nor excluded")
    if not set(mem["incident_id"]) == set(inc["incident_id"]):
        problems.append("members and incidents do not reference the same incident_ids")
    shared_ids = set(inc.loc[inc["scope"] == "shared", "incident_id"])
    shared_members = mem[mem["incident_id"].isin(shared_ids)]
    if (shared_members["signal"] == SUPPORT_SIGNAL).any():
        problems.append("an S5 row is a member of a shared incident")
    small = inc[(inc["scope"] == "shared") & (inc["merchant_count"] < cfg.min_shared_merchants)]
    if len(small):
        problems.append("a shared incident has fewer merchants than min_shared_merchants")
    mixed = inc[inc["merchant_ids"].str.contains(";") & (inc["scope"] == "merchant")]
    if len(mixed):
        problems.append("a single-merchant incident lists several merchants")
    for word in FORBIDDEN_WORDS:
        if inc["grouping_reason"].str.lower().str.contains(word, regex=False).any():
            problems.append(f"forbidden wording '{word}' in grouping_reason")
    if problems:
        raise ValueError("incident correlation result is invalid: " + "; ".join(problems))
