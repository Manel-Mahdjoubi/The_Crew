"""
Evidence for one anomaly, per signal (specification §2.3):

S1 activity drop, S2 unusual surge, S3 rejection increase,
S4 activity interruption, S5 atypical behaviour vs the merchant's own history.

Each builder returns a Finding: the main indicator, its observed value and
normal reference, the contributing factors (each as a short label and a
sentence), an interpretation worded with uncertainty, caveats and a next step.
Every number is read from the EvidenceContext; nothing is invented.
"""

import math
from dataclasses import dataclass, field

import pandas as pd

from . import wording as w
from .references import CHANNELS, REFERENCE_METHODS, REFERENCE_SUFFIX, EvidenceContext

LOW_VOLUME = 10          # rates based on fewer payments are flagged as uncertain
FEW_PER_DAY = 5          # merchants usually below this have naturally noisy days
DROP_RATIO = 0.6         # a day below 60% of usual counts as "still low" for episodes
SURGE_RATIO = 1.6
REJECTION_JUMP = 0.15    # +15 points counts as "still high" for episodes
SHARED_BELOW = 0.8       # peers at <= 80% of usual -> consistent with a shared cause
CONCENTRATED = 0.6       # one channel carries >= 60% of the change -> concentrated


@dataclass
class Finding:
    signal: str
    anomaly_type: str
    indicator: str
    observed_value: float | None
    reference_value: float | None
    reference_method: str | None
    reference_description: str
    what: str
    factors: list = field(default_factory=list)      # [(short label, sentence)]
    interpretation: str = ""
    action: str = ""
    caveats: list = field(default_factory=list)

    @property
    def deviation_pct(self):
        o, r = self.observed_value, self.reference_value
        if o is None or r is None or pd.isna(o) or pd.isna(r) or r == 0:
            return None
        return round(100 * (o - r) / r, 1)


# --- shared helpers ----------------------------------------------------------

def _num(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) or pd.isna(x) else round(float(x), 4)


def _describe_reference(row, method):
    if method is None:
        return "no reference is available (no usable history)"
    text = REFERENCE_METHODS[method].format(
        median=w.count(row["ref_count_28d"]), factor=f"{row['weekday_factor']:.2f}",
        weekday=row["day_of_week"], category=row["merchant_category"])
    return text + REFERENCE_SUFFIX


def _merchant_days(ctx: EvidenceContext, merchant_id, date):
    """The merchant's rows up to and including `date` (never later)."""
    rows = ctx.days.xs(merchant_id, level="merchant_id")
    return rows[rows.index <= date]


def _streak(ctx, merchant_id, date, condition):
    """Consecutive days up to `date` where condition(row) holds; returns (length, first day)."""
    rows = _merchant_days(ctx, merchant_id, date)
    length, start = 0, date
    for d, r in rows.iloc[::-1].iterrows():
        if not condition(r):
            break
        length, start = length + 1, d
    return length, start


def _peers(ctx, merchant_id, date, category=None):
    """Other merchants that day (optionally one category): median of count / usual."""
    same = ctx.same_day(date).drop(index=merchant_id, errors="ignore")
    if category:
        same = same[same["merchant_category"] == category]
    same = same[same["ref_count"] >= 3]
    if same.empty:
        return None, 0
    return float((same["transaction_count"] / same["ref_count"]).median()), len(same)


def _peer_factor(ctx, merchant_id, date, row, direction):
    ratio, n = _peers(ctx, merchant_id, date, row["merchant_category"])
    if ratio is None:
        return None
    cat = row["merchant_category"]
    level = w.pct(ratio)
    if direction == "down" and ratio <= SHARED_BELOW:
        return (f"other {cat} merchants also low ({level} of usual)",
                f"The other {n} {cat} merchants were also below their usual level that day (median {level} of usual).")
    if direction == "up" and ratio >= 1 / SHARED_BELOW:
        return (f"other {cat} merchants also high ({level} of usual)",
                f"The other {n} {cat} merchants were also above their usual level that day (median {level} of usual), "
                "which is consistent with a shared cause such as seasonal demand.")
    return (f"other {cat} merchants normal ({level} of usual)",
            f"The other {n} {cat} merchants were close to their usual level that day (median {level} of usual), "
            "so the change appears specific to this merchant.")


def _channel_changes(row):
    """(channel, observed, usual) for every channel with some usual activity."""
    out = []
    for name, key in CHANNELS.items():
        usual = row.get(f"ref_ch_{key}_28d")
        if usual is not None and not pd.isna(usual) and usual >= 0.5:
            out.append((name, int(row[f"channel_{key}_count"]), float(usual)))
    return out


def _context_caveats(row, date):
    caveats = []
    if isinstance(row["holiday"], str):
        caveats.append(f"{w.day(date)} is a public holiday "
                       f"({row['holiday']}): activity is normally lower on such days, which may explain part of the change.")
    if row["ref_count_method"] == "category_median":
        caveats.append("This merchant is new and has little history, so its reference is borrowed from its category "
                       "and is less reliable.")
    return caveats


def _base(row, signal, anomaly_type, indicator, observed, reference, method):
    return Finding(signal=signal, anomaly_type=anomaly_type, indicator=indicator,
                   observed_value=_num(observed), reference_value=_num(reference), reference_method=method,
                   reference_description=_describe_reference(row, method), what="")


# --- S1: activity drop --------------------------------------------------------

def activity_drop(ctx, merchant_id, date, row):
    obs, ref = row["transaction_count"], row["ref_count"]
    f = _base(row, "S1", "DROP_VOLUME", "transaction_count", obs, ref, row["ref_count_method"])
    f.what = (f"{merchant_id} processed {w.n(obs, 'payment')} on {w.day(date)}, against a usual level of about "
              f"{w.count(ref)} ({w.change(obs, ref)}).")

    changes = [(ch, o, u, u - o) for ch, o, u in _channel_changes(row)]
    shortfall = sum(max(d, 0) for *_, d in changes)
    if shortfall > 0:
        changes.sort(key=lambda c: c[3], reverse=True)
        ch, o, u, d = changes[0]
        if d / shortfall >= CONCENTRATED:
            f.factors.append((f"{ch} {w.count(o)} vs usual {w.count(u)}",
                              f"Most of the decrease is on {ch}: {w.n(o, 'payment')} against about {w.count(u)} usually."))
            f.interpretation = (f"Because the decrease is concentrated on one channel, a problem with {ch} acceptance at "
                                "this merchant is a possible explanation.")
            f.action = f"Check that {ch} payments are working for this merchant, then contact the merchant if they are."
        else:
            top = [c for c in changes[:2] if c[3] > 0]
            f.factors.append(("decrease spread across channels",
                              "The decrease is spread across channels (" + w.join(
                                  f"{c[0]}: {w.count(c[1])} vs {w.count(c[2])}" for c in top) + ")."))

    n, start = _streak(ctx, merchant_id, date,
                       lambda r: not pd.isna(r["ref_count"]) and r["transaction_count"] <= DROP_RATIO * r["ref_count"])
    if n >= 2:
        f.factors.append((f"day {n} of low activity",
                          f"This is day {n} in a row below {w.pct(DROP_RATIO)} of its usual level (since {w.short_day(start)})."))

    if not pd.isna(row["rejection_rate"]) and not pd.isna(row["ref_rejection_28d"]) \
            and row["rejection_rate"] - row["ref_rejection_28d"] >= 0.10 and row["declined_count"] >= 2:
        f.factors.append((f"declines {w.pct(row['rejection_rate'])}",
                          f"Declined payments also rose to {w.pct(row['rejection_rate'])} (usually "
                          f"{w.pct(row['ref_rejection_28d'])})."))

    peer = _peer_factor(ctx, merchant_id, date, row, "down")
    if peer:
        f.factors.append(peer)
        if "also low" in peer[0] and not f.action:
            f.interpretation = ("Since other merchants were affected too, the drop may not come from this merchant: "
                                "a cause shared by several merchants (for example a public holiday or a channel-wide "
                                "problem) is a possible explanation.")
            f.action = ("Check whether other merchants on the same channels are affected before contacting this "
                        "merchant; group them as a possible shared incident if so.")

    f.interpretation = f.interpretation or ("This is consistent with a disruption in the merchant's payment "
                                            "acceptance, a local event or lower customer demand; the data alone "
                                            "does not show which.")
    f.action = f.action or "Contact the merchant to confirm whether it is operating and accepting payments normally."
    if not pd.isna(ref) and ref < FEW_PER_DAY:
        f.caveats.append(f"This merchant usually has few payments per day (about {w.count(ref)}), so daily changes "
                         "are naturally large.")
    f.caveats += _context_caveats(row, date)
    return f


# --- S4: activity interruption ------------------------------------------------

def interruption(ctx, merchant_id, date, row):
    obs, ref = row["transaction_count"], row["ref_count"]
    f = _base(row, "S4", "INTERRUPTION", "transaction_count", obs, ref, row["ref_count_method"])
    f.what = (f"{merchant_id} recorded no payments at all on {w.day(date)}, while it usually processes about "
              f"{w.count(ref)} on that day.")

    n, start = _streak(ctx, merchant_id, date, lambda r: r["transaction_count"] == 0)
    if n >= 2:
        f.factors.append((f"day {n} without payments",
                          f"This is day {n} in a row without any payment (since {w.short_day(start)})."))

    tx = ctx.transactions
    before = tx[(tx["merchant_id"] == merchant_id) & (tx["date"] < date)]
    if not before.empty:
        last = pd.Timestamp(before["transaction_date"].max())
        f.factors.append((f"last payment {w.short_day(last)} {last:%H:%M}",
                          f"The last recorded payment was on {w.day(last)} at {last:%H:%M}."))

    same = ctx.same_day(date).drop(index=merchant_id, errors="ignore")
    silent = sorted(same.index[(same["transaction_count"] == 0) & (same["ref_count"] >= 3)])
    if silent:
        names = w.join(silent) if len(silent) <= 3 else f"{len(silent)} other merchants"
        f.factors.append((f"also silent: {names}",
                          f"{names} also had no payments that day, which is consistent with a possible shared "
                          "incident."))
        f.action = ("Check for a shared cause (channel, acquiring bank or network) affecting the silent merchants "
                    "together, before contacting each merchant.")
    ratio, n_peers = _peers(ctx, merchant_id, date, row["merchant_category"])
    if ratio is not None:
        cat = row["merchant_category"]
        if ratio <= SHARED_BELOW:
            sentence = (f"The other {n_peers} {cat} merchants were also well below their usual level that day "
                        f"(median {w.pct(ratio)}) but did not stop completely, so a shared cause may explain part of "
                        "the change, not necessarily the full stop.")
        else:
            sentence = (f"The other {n_peers} {cat} merchants kept operating normally that day (median "
                        f"{w.pct(ratio)} of their usual level), so the stop appears specific to this merchant.")
        f.factors.append((f"other {cat} merchants at {w.pct(ratio)} of usual", sentence))

    f.interpretation = ("A complete stop for a normally active merchant may indicate a terminal, connection or "
                        "account problem, or a planned closure; the data does not show which.")
    f.action = f.action or ("Contact the merchant or its acquiring bank to confirm whether it is open and whether its "
                            "payment terminals and online payments are connected.")
    f.caveats += _context_caveats(row, date)
    return f


# --- S3: rejection increase ---------------------------------------------------

def rejection_increase(ctx, merchant_id, date, row):
    obs, ref = row["rejection_rate"], row["ref_rejection_28d"]
    declined, total = int(row["declined_count"]), int(row["transaction_count"])
    f = _base(row, "S3", "SPIKE_DECLINED", "rejection_rate", obs, ref, row["ref_rejection_method"])
    f.what = (f"{declined} of {total} payments to {merchant_id} were declined on {w.day(date)} ({w.pct(obs)}), "
              f"against a usual rejection rate of {w.pct(ref)}" +
              (f" ({w.points(obs, ref)})." if not pd.isna(ref) else "."))

    by_channel = [(name, int(row[f"declined_{key}"]), int(row[f"channel_{key}_count"]), row.get(f"ref_decl_{key}_28d"))
                  for name, key in CHANNELS.items() if row[f"declined_{key}"] > 0]
    by_channel.sort(key=lambda c: c[1], reverse=True)
    if by_channel and declined:
        ch, k, n_ch, usual = by_channel[0]
        key = CHANNELS[ch]
        if k / declined >= CONCENTRATED:
            share = f"All {declined} declines" if k == declined else f"{k} of the {declined} declines"
            f.factors.append((f"{ch} declines {k}/{n_ch}",
                              f"{share} were on {ch}, where {w.pct(k / n_ch)} of payments were "
                              f"declined" + (f" (usually {w.pct(usual)})." if usual is not None and not pd.isna(usual) else ".")))
            network = _channel_network(ctx, merchant_id, date, key)
            if network:
                rate, usual_rate, affected, shared = network
                if shared:
                    f.factors.append((f"{ch} declines high network-wide ({w.pct(rate)})",
                                      f"Across the other merchants, {ch} payments were also declined at {w.pct(rate)} "
                                      f"that day (usually {w.pct(usual_rate)}), with high decline rates at {affected} merchants, which is "
                                      "consistent with a channel-level issue rather than a problem at this merchant."))
                    f.interpretation = f"The pattern may indicate a problem with {ch} processing on that day."
                    f.action = (f"Check the status of {ch} authorisation on {w.short_day(date)} with the channel's "
                                "technical team; treat the affected merchants as one possible shared incident.")
                else:
                    f.factors.append((f"{ch} normal at other merchants ({w.pct(rate)})",
                                      f"Other merchants' {ch} payments were declined at a normal rate that day "
                                      f"({w.pct(rate)}), so the issue appears specific to this merchant."))
            f.interpretation = f.interpretation or (f"A possible explanation is a problem with this merchant's {ch} "
                                                    "set-up or with the bank handling its payments.")
            f.action = f.action or (f"Review this merchant's {ch} declines with its acquiring bank (configuration, "
                                    "limits or connectivity).")
        else:
            top = by_channel[:2]
            f.factors.append(("declines spread across channels",
                              "The declines are spread across channels (" +
                              w.join(f"{c[0]}: {c[1]} of {c[2]}" for c in top) + ")."))

    n, start = _streak(ctx, merchant_id, date,
                       lambda r: not pd.isna(r["rejection_rate"]) and not pd.isna(r["ref_rejection_28d"])
                       and r["rejection_rate"] - r["ref_rejection_28d"] >= REJECTION_JUMP)
    if n >= 2:
        f.factors.append((f"day {n} of high declines",
                          f"This is day {n} in a row with an unusually high rejection rate (since {w.short_day(start)})."))

    if not pd.isna(row["ref_count"]):
        ratio = total / row["ref_count"] if row["ref_count"] else None
        if ratio is not None and 0.75 <= ratio <= 1.33:
            f.factors.append(("volume normal", f"The number of payments itself was normal ({total} vs about "
                                               f"{w.count(row['ref_count'])}): the change is in how many were declined, not in demand."))

    f.interpretation = f.interpretation or ("This is consistent with a technical or authorisation problem affecting "
                                            "this merchant's payments; the data does not show the exact cause.")
    f.action = f.action or "Review the declined payments for this merchant with its acquiring bank."
    if total < LOW_VOLUME:
        f.caveats.append(f"This rate is based on only {total} payments, so it is uncertain.")
    f.caveats += _context_caveats(row, date)
    return f


def _channel_network(ctx, merchant_id, date, key):
    """Declined rate on one channel across the other merchants that day, vs their usual."""
    same = ctx.same_day(date).drop(index=merchant_id, errors="ignore")
    volume = same[f"channel_{key}_count"]
    if volume.sum() < 20:
        return None
    rate = same[f"declined_{key}"].sum() / volume.sum()
    usual = (same[f"ref_decl_{key}_28d"].fillna(same["ref_rejection_28d"]) * volume).sum() / volume.sum()
    merchant_rate = same[f"declined_{key}"] / volume.where(volume > 0)
    affected = int(((merchant_rate >= usual + REJECTION_JUMP) & (same[f"declined_{key}"] >= 2)).sum())
    shared = rate >= 2 * usual and rate - usual >= 0.05 and affected >= 3
    return rate, usual, affected, shared


# --- S2: unusual surge --------------------------------------------------------

def surge(ctx, merchant_id, date, row):
    count, ref_count = row["transaction_count"], row["ref_count"]
    total, ref_total = row["total_amount"], row["ref_total_amount_28d"]
    count_ratio = count / ref_count if ref_count else float("nan")
    amount_ratio = total / ref_total if ref_total and not pd.isna(total) else float("nan")
    by_amount = not pd.isna(amount_ratio) and amount_ratio >= 1.5 and (
        pd.isna(count_ratio) or amount_ratio > 1.3 * count_ratio)

    if by_amount:
        f = _base(row, "S2", "SPIKE_AMOUNT", "total_amount", total, ref_total, "median_28d")
        f.reference_description = "its median daily total over the previous 28 days" + REFERENCE_SUFFIX
        f.what = (f"Payments to {merchant_id} totalled {w.amount(total)} on {w.day(date)}, against a usual "
                  f"{w.amount(ref_total)} ({w.change(total, ref_total)}), while the number of payments "
                  f"({w.count(count)}) was "
                  f"{'close to' if 0.75 <= count_ratio <= 1.33 else 'above' if count_ratio > 1.33 else 'below'} "
                  f"its usual level (about {w.count(ref_count)}).")
        ticket, usual_ticket = row["average_amount"], row["ref_ticket_28d"]
        if not pd.isna(ticket) and not pd.isna(usual_ticket):
            f.factors.append((f"average payment {w.amount(ticket)} vs {w.amount(usual_ticket)}",
                              f"The average payment was {w.amount(ticket)} against {w.amount(usual_ticket)} usually "
                              f"({w.change(ticket, usual_ticket)})."))
        if not pd.isna(row["max_amount"]):
            f.factors.append((f"largest payment {w.amount(row['max_amount'])}",
                              f"The largest single payment was {w.amount(row['max_amount'])}."))
        streak_test = lambda r: (not pd.isna(r["ref_total_amount_28d"]) and r["ref_total_amount_28d"] > 0
                                 and not pd.isna(r["total_amount"]) and r["total_amount"] >= 1.5 * r["ref_total_amount_28d"])
        f.interpretation = ("Larger payments than usual may reflect a different mix of purchases (for example "
                            "high-value items or bulk orders); it is not necessarily a problem.")
        f.action = "Confirm with the merchant whether larger payments were expected; if not, review the largest payments of the day."
    else:
        f = _base(row, "S2", "ATYPICAL_SURGE", "transaction_count", count, ref_count, row["ref_count_method"])
        f.what = (f"{merchant_id} processed {w.n(count, 'payment')} on {w.day(date)}, against a usual level of about "
                  f"{w.count(ref_count)} ({w.change(count, ref_count)}).")
        cards = row["unique_cards"]
        if count:
            if cards / count >= 0.9:
                f.factors.append((f"{int(cards)} different cards",
                                  f"The payments came from {int(cards)} different cards, so the increase is spread "
                                  "across many customers rather than repeated payments."))
            elif cards / count <= 0.6:
                f.factors.append((f"only {int(cards)} cards for {int(count)} payments",
                                  f"Only {int(cards)} different cards made the {int(count)} payments, so part of the "
                                  "increase comes from repeated payments with the same cards."))
        changes = sorted(((ch, o, u, o - u) for ch, o, u in _channel_changes(row)), key=lambda c: c[3], reverse=True)
        excess = sum(max(c[3], 0) for c in changes)
        if changes and excess > 0 and changes[0][3] / excess >= CONCENTRATED:
            ch, o, u, _ = changes[0]
            f.factors.append((f"{ch} {w.count(o)} vs usual {w.count(u)}",
                              f"Most of the increase is on {ch}: {w.n(o, 'payment')} against about {w.count(u)} usually."))
        if not pd.isna(total) and not pd.isna(ref_total):
            f.factors.append((f"value {w.change(total, ref_total)}",
                              f"The total value was {w.amount(total)} against {w.amount(ref_total)} usually."))
        streak_test = lambda r: (not pd.isna(r["ref_count"]) and r["ref_count"] > 0
                                 and r["transaction_count"] >= SURGE_RATIO * r["ref_count"])
        f.interpretation = ("A surge may reflect a promotion, seasonal or one-off demand, or repeated payment "
                            "attempts; it is not necessarily a problem.")
        f.action = ("Confirm with the merchant whether higher activity was expected (for example a promotion); "
                    "if not, check whether customers are retrying failed payments.")

    n, start = _streak(ctx, merchant_id, date, streak_test)
    if n >= 2:
        f.factors.append((f"day {n} of high activity",
                          f"This is day {n} in a row well above its usual level (since {w.short_day(start)})."))
    peer = _peer_factor(ctx, merchant_id, date, row, "up")
    if peer and not by_amount:
        f.factors.append(peer)
    f.caveats += _context_caveats(row, date)
    return f


# --- S5: atypical vs own history ------------------------------------------------

def atypical(ctx, merchant_id, date, row):
    """Rank several indicators by how far they are from the merchant's own normal."""
    candidates = []

    def ratio(indicator, label, observed, usual, fmt):
        if pd.isna(observed) or pd.isna(usual) or usual <= 0 or observed < 0:
            return
        strength = abs(math.log2(max(observed, 0.5) / usual))
        candidates.append((strength, indicator, label, observed, usual,
                           f"{label}: {fmt(observed)} vs usual {fmt(usual)} ({w.change(observed, usual)})"))

    ratio("transaction_count", "number of payments", row["transaction_count"], row["ref_count"], w.count)
    ratio("total_amount", "total value", row["total_amount"], row["ref_total_amount_28d"], w.amount)
    ratio("average_amount", "average payment", row["average_amount"], row["ref_ticket_28d"], w.amount)
    ratio("unique_cards", "distinct cards", row["unique_cards"], row["ref_cards_28d"], w.count)
    if not pd.isna(row["rejection_rate"]) and not pd.isna(row["ref_rejection_28d"]):
        diff = row["rejection_rate"] - row["ref_rejection_28d"]
        candidates.append((abs(diff) / 0.1, "rejection_rate", "rejection rate", row["rejection_rate"],
                           row["ref_rejection_28d"],
                           f"rejection rate: {w.pct(row['rejection_rate'])} vs usual {w.pct(row['ref_rejection_28d'])}"))
    usual_total = sum(u for _, _, u in _channel_changes(row))
    if row["transaction_count"] and usual_total:
        for ch, o, u in _channel_changes(row):
            share, usual_share = o / row["transaction_count"], u / usual_total
            candidates.append((abs(share - usual_share) / 0.2, f"channel_{CHANNELS[ch]}_count", f"{ch} share", o, u,
                               f"{ch} share: {w.pct(share)} of payments vs usual {w.pct(usual_share)}"))

    candidates.sort(key=lambda c: c[0], reverse=True)
    top = candidates[:3]
    if not top:
        f = _base(row, "S5", "ATYPICAL_BEHAVIOUR", "transaction_count", row["transaction_count"], row["ref_count"],
                  row["ref_count_method"])
        f.what = f"{merchant_id}'s activity on {w.day(date)} differed from its usual pattern."
    else:
        _, indicator, _, observed, usual, _ = top[0]
        method = row["ref_count_method"] if indicator == "transaction_count" else (
            "rate_28d" if indicator == "rejection_rate" else "ticket_28d" if indicator == "average_amount" else "median_28d")
        f = _base(row, "S5", "ATYPICAL_BEHAVIOUR", indicator, observed, usual, method)
        if indicator.startswith("channel_"):
            f.reference_description = "its mean daily count on that channel over the previous 28 days" + REFERENCE_SUFFIX
        f.what = (f"{merchant_id}'s activity on {w.day(date)} differed from its own usual pattern, mainly in "
                  f"{w.join(c[2] for c in top)}.")
        for c in top:
            f.factors.append((c[5], c[5][0].upper() + c[5][1:] + "."))
    f.interpretation = ("This combination is unusual for this merchant; it may reflect a change in its business or an "
                        "operational issue that does not show as a clear drop, surge or rejection increase.")
    f.action = "Review the merchant's recent days to see whether the change persists before escalating."
    f.caveats += _context_caveats(row, date)
    return f


BUILDERS = {"S1": activity_drop, "S2": surge, "S3": rejection_increase, "S4": interruption, "S5": atypical}


def infer_signal(row) -> str:
    """Fallback when the detector gives no signal: the clearest pattern in the evidence."""
    ref = row["ref_count"]
    if row["transaction_count"] == 0 and not pd.isna(ref) and ref >= 3:
        return "S4"
    if not pd.isna(row["rejection_rate"]) and not pd.isna(row["ref_rejection_28d"]) \
            and row["rejection_rate"] - row["ref_rejection_28d"] >= REJECTION_JUMP and row["declined_count"] >= 3:
        return "S3"
    if not pd.isna(ref) and ref > 0 and row["transaction_count"] <= 0.5 * ref:
        return "S1"
    big_amount = (not pd.isna(row["total_amount"]) and not pd.isna(row["ref_total_amount_28d"])
                  and row["ref_total_amount_28d"] > 0 and row["total_amount"] >= 2 * row["ref_total_amount_28d"])
    if (not pd.isna(ref) and ref > 0 and row["transaction_count"] >= SURGE_RATIO * ref) or big_amount:
        return "S2"
    return "S5"
