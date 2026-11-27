"""
Unit tests for backend/incidents/prioritization.py (E3) on small synthetic data.

    pytest backend/tests/test_incident_prioritization.py
"""

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "incidents"))

import prioritization as P  # noqa: E402
from correlation import FORBIDDEN_WORDS  # noqa: E402

D = [f"2026-11-0{i}" for i in range(1, 9)]          # 8 test days: as-of is D[-1]
T = [f"2026-10-2{i}" for i in range(1, 5)]          # 4 train days: as-of is T[-1]
ECOM = "E-commerce (CIB / Edahabia)"


class World:
    """Synthetic merchant-days, channel-days, model flags and incidents."""

    def __init__(self):
        self.days, self.channels, self.flags, self.incidents, self.members = [], [], set(), [], []

    def merchant(self, merchant, counts, ref=20.0, split="test", dates=None, declined=None, rate_ref=0.02,
                 amounts=None, amount_ref=1000.0, refs=None):
        dates = dates or (D if split == "test" else T)
        for i, (date, count) in enumerate(zip(dates, counts)):
            dec = declined[i] if declined else 0
            self.days.append({"merchant_id": merchant, "date": date, "split": split,
                              "transaction_count": count, "declined_count": dec,
                              "rejection_rate": dec / count if count else np.nan,
                              "total_amount": amounts[i] if amounts else count * 50.0,
                              "hist_mean_count_28d": refs[i] if refs else ref,
                              "hist_rejection_rate_28d": rate_ref, "hist_mean_total_amount_28d": amount_ref})
        return self

    def channel(self, date, transactions, declined, reference_rate):
        self.channels.append({"payment_channel": ECOM, "date": date, "transactions": transactions,
                              "declined": declined, "reference_rate": reference_rate})
        return self

    def flag(self, merchant, date):
        self.flags.add((merchant, date))
        return self

    def incident(self, incident_id, incident_type, start, end, merchants=("A",), split="test", channels="",
                 evidence_indicator="transaction_count", observed=0.0, reference=20.0, zscore=np.nan,
                 affected=0, low_history=0, seeds=None, supporting=(), max_score=99.0):
        scope = "shared" if incident_type in ("CHANNEL_REJECTION", "CATEGORY_ACTIVITY_LOSS") else "merchant"
        evidence_scope = {"CHANNEL_REJECTION": "channel_network", "CATEGORY_ACTIVITY_LOSS": "category"}.get(
            incident_type, "merchant")
        self.incidents.append({
            "incident_id": incident_id, "scope": scope, "incident_type": incident_type, "split": split,
            "start_date": start, "end_date": end, "merchant_count": len(merchants),
            "merchant_ids": "; ".join(merchants), "channels": channels, "categories": "Food",
            "max_anomaly_score": max_score, "evidence_scope": evidence_scope,
            "evidence_indicator": evidence_indicator, "evidence_observed": observed,
            "evidence_reference": reference, "evidence_zscore": zscore,
            "affected_merchants_on_channel": affected, "low_history": low_history})
        dates = (D if split == "test" else T)
        seed_dates = seeds or [d for d in dates if start <= d <= end and d not in supporting]
        for m in merchants:
            for d in seed_dates:
                self.members.append({"incident_id": incident_id, "merchant_id": m, "date": d, "role": "seed"})
            for d in supporting:
                self.members.append({"incident_id": incident_id, "merchant_id": m, "date": d, "role": "supporting"})
        return self

    def context(self):
        md = pd.DataFrame(self.days)
        ch = pd.DataFrame(self.channels, columns=["payment_channel", "date", "transactions", "declined",
                                                  "reference_rate"])
        return P.Context(
            merchant_day=md.set_index(["merchant_id", "date"]).sort_index(),
            channel_day=ch.set_index(["payment_channel", "date"]).sort_index(),
            flagged=frozenset(self.flags),
            as_of={"test": D[-1], "train": T[-1]},
            dates={"test": D, "train": T},
        )

    def run(self, config=None):
        return P.prioritize(pd.DataFrame(self.incidents), pd.DataFrame(self.members), self.context(), config)


def row(result, incident_id):
    return result.set_index("incident_id").loc[incident_id]


# --- status --------------------------------------------------------------------------

def test_detected_and_active_on_the_last_day():
    w = World().merchant("A", [20] * 7 + [0]).merchant("B", [20] * 6 + [0, 0])
    w.incident("I1", "MERCHANT_INTERRUPTION", D[-1], D[-1], merchants=("A",))
    w.incident("I2", "MERCHANT_INTERRUPTION", D[-2], D[-1], merchants=("B",))
    result = w.run()
    assert row(result, "I1")["status"] == "detected" and row(result, "I2")["status"] == "active"
    assert "the last test day" in row(result, "I2")["status_reason"]


def test_resolved_needs_two_consecutive_normal_days_against_the_frozen_reference():
    w = World().merchant("A", [0, 0, 18, 17, 20, 20, 20, 20])
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[1])
    r = row(w.run(), "I1")
    assert r["status"] == "resolved" and f"({D[2]} to {D[3]})" in r["status_reason"]
    assert r["frozen_reference"] == 20.0 and r["recovery_indicator"] == "transaction_count"


def test_recovering_with_one_normal_day_and_active_with_none():
    w = World().merchant("A", [0, 0, 18, 5, 5, 5, 5, 5]).merchant("B", [0, 0, 5, 5, 5, 5, 5, 5])
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[1], merchants=("A",))
    w.incident("I2", "MERCHANT_INTERRUPTION", D[0], D[1], merchants=("B",))
    result = w.run()
    assert row(result, "I1")["status"] == "recovering" and "1 of 6 day(s)" in row(result, "I1")["status_reason"]
    assert row(result, "I2")["status"] == "active"
    assert "none of the 6 later day(s)" in row(result, "I2")["status_reason"]


def test_a_missing_model_flag_alone_never_resolves_a_volume_drop():
    w = World().merchant("A", [2, 2, 2, 2, 2, 2, 2, 2])      # never flagged again, but still low
    w.incident("I1", "MERCHANT_ACTIVITY_DROP", D[0], D[0])
    assert row(w.run(), "I1")["status"] == "active"


def test_reference_is_frozen_at_the_start_and_later_contaminated_references_are_ignored():
    # The rolling reference falls after the incident (it includes the incident days): 20 -> 6.
    w = World().merchant("A", [0, 0, 8, 8, 8, 8, 8, 8], refs=[20, 20, 6, 6, 6, 6, 6, 6])
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[1])
    r = row(w.run(), "I1")
    assert r["frozen_reference"] == 20.0
    assert r["status"] == "active"                       # 8 >= 80% of 6, but not of the frozen 20


def test_channel_recovery_uses_the_frozen_channel_rate_not_the_inflated_one():
    w = World().merchant("A", [10] * 8)
    for m in ("B", "C"):
        w.merchant(m, [10] * 8)
    w.channel(D[2], 150, 60, 0.035)                       # the incident day
    w.channel(D[3], 150, 12, 0.07)                        # rate 8%: normal vs the inflated 7%, not vs 3.5%
    w.channel(D[4], 150, 12, 0.07)
    w.incident("I1", "CHANNEL_REJECTION", D[2], D[2], merchants=("A", "B", "C"), channels=ECOM,
               evidence_indicator="channel_rejection_rate", observed=0.4, reference=0.035, zscore=25.0, affected=9)
    r = row(w.run(), "I1")
    assert r["frozen_reference"] == 0.035 and r["status"] == "active"
    w.channels[1]["declined"] = w.channels[2]["declined"] = 6   # 4%: z < 2 against the frozen 3.5%
    assert row(w.run(), "I1")["status"] == "resolved"


def test_missing_reference_gives_recovering_that_cannot_be_verified():
    w = World().merchant("NEW", [3, 20, 20, 20, 20, 20, 20, 20], refs=[np.nan] + [10.0] * 7)
    w.incident("I1", "MERCHANT_ACTIVITY_DROP", D[0], D[0], merchants=("NEW",), low_history=1)
    r = row(w.run(), "I1")
    assert r["status"] == "recovering" and "Recovery cannot be verified" in r["status_reason"]
    assert pd.isna(r["frozen_reference"]) and pd.isna(r["estimated_affected_transactions"])
    assert r["estimate_basis"] == P.NOT_ESTIMABLE


def test_atypical_recovers_when_the_model_no_longer_flags_the_merchant():
    w = World().merchant("A", [20] * 8).flag("A", D[0]).flag("A", D[2])
    w.incident("I1", "MERCHANT_ATYPICAL", D[0], D[0], observed=26.0, reference=20.0)
    r = row(w.run(), "I1")
    assert r["recovery_indicator"] == "model_flag" and r["status"] == "resolved"
    assert f"({D[3]} to {D[4]})" in r["status_reason"]      # D[2] is flagged again, so it is not normal


def test_rejection_recovery_and_days_without_transactions():
    w = World().merchant("A", [10, 0, 10, 10, 10, 10, 10, 10], declined=[6, 0, 3, 0, 0, 0, 0, 0], rate_ref=0.02)
    w.incident("I1", "MERCHANT_REJECTION", D[0], D[0], evidence_indicator="rejection_rate",
               observed=0.6, reference=0.02, channels=ECOM)
    r = row(w.run(), "I1")
    # D[1] has no transactions (not normal), D[2] is 30% (> 2% + 5 points), D[3]-D[4] are normal.
    assert r["status"] == "resolved" and f"({D[3]} to {D[4]})" in r["status_reason"]
    assert r["estimated_affected_transactions"] == pytest.approx(6 - 10 * 0.02)


def test_amount_surge_recovers_on_the_amount_reference():
    w = World().merchant("A", [10] * 8, amounts=[5000, 1400, 1400] + [900] * 5, amount_ref=1000.0)
    w.incident("I1", "MERCHANT_SURGE", D[0], D[0], evidence_indicator="total_amount", observed=5000, reference=1000)
    r = row(w.run(), "I1")
    assert r["recovery_indicator"] == "total_amount" and r["frozen_reference"] == 1000.0
    assert r["status"] == "resolved" and f"({D[1]} to {D[2]})" in r["status_reason"]   # 1400 <= 150%


def test_train_incidents_never_use_later_test_days():
    w = World().merchant("A", [0, 0, 5, 5], split="train").merchant("A", [20] * 8)   # recovers only in test
    w.incident("I1", "MERCHANT_INTERRUPTION", T[0], T[1], split="train")
    r = row(w.run(), "I1")
    assert r["status_as_of"] == T[-1] and r["status"] == "active"
    assert all(d <= T[-1] for d in pd.Series(r["status_reason"]).str.findall(r"\d{4}-\d{2}-\d{2}")[0])


# --- estimates and components ----------------------------------------------------------

def test_channel_estimate_counts_the_channel_once_not_the_members():
    w = World()
    for m in ("A", "B", "C"):
        w.merchant(m, [10] * 8, declined=[5] + [0] * 7)
    w.channel(D[0], 200, 40, 0.05)
    w.incident("I1", "CHANNEL_REJECTION", D[0], D[0], merchants=("A", "B", "C"), channels=ECOM,
               evidence_indicator="channel_rejection_rate", observed=0.2, reference=0.05, zscore=12.0, affected=8)
    r = row(w.run(), "I1")
    assert r["estimate_basis"] == "channel_excess_declines"
    assert r["estimated_affected_transactions"] == pytest.approx(40 - 200 * 0.05)   # not 3 x 5 member declines


@pytest.mark.parametrize("incident_type, counts, expected, basis", [
    ("MERCHANT_INTERRUPTION", [0, 0], 40.0, "volume_shortfall"),
    ("MERCHANT_ACTIVITY_DROP", [5, 10], 25.0, "volume_shortfall"),
    ("MERCHANT_SURGE", [50, 30], 40.0, "excess_transactions"),
    ("MERCHANT_ATYPICAL", [26, 14], 12.0, "absolute_deviation"),
])
def test_merchant_estimates_against_the_frozen_mean(incident_type, counts, expected, basis):
    w = World().merchant("A", counts + [20] * 6)
    w.incident("I1", incident_type, D[0], D[1])
    r = row(w.run(), "I1")
    assert (r["estimated_affected_transactions"], r["estimate_basis"]) == (expected, basis)


def test_category_incident_is_estimated_and_checked_on_its_members():
    w = World().merchant("A", [2, 20, 20] + [20] * 5, ref=20).merchant("B", [4, 20, 20] + [20] * 5, ref=20)
    w.merchant("C", [6, 20, 20] + [20] * 5, ref=20)
    w.incident("I1", "CATEGORY_ACTIVITY_LOSS", D[0], D[0], merchants=("A", "B", "C"),
               evidence_indicator="category_transaction_count", observed=12, reference=60)
    r = row(w.run(), "I1")
    assert r["estimated_affected_transactions"] == 48.0 and r["estimate_basis"] == "category_volume_shortfall"
    assert r["recovery_indicator"] == "member_transaction_count" and r["status"] == "resolved"


def test_impact_order_is_rejection_and_interruption_then_drop_then_surge_then_atypical():
    bases = P.TYPE_IMPACT_BASE
    assert bases["MERCHANT_REJECTION"] == bases["MERCHANT_INTERRUPTION"] == bases["CHANNEL_REJECTION"]
    assert bases["MERCHANT_INTERRUPTION"] > bases["MERCHANT_ACTIVITY_DROP"] > bases["MERCHANT_SURGE"] \
        > bases["MERCHANT_ATYPICAL"]


def test_impact_adds_scale_and_breadth_and_is_capped():
    incident = {"incident_type": "CHANNEL_REJECTION", "merchant_count": 9, "affected_merchants_on_channel": 29}
    score, note = P.impact_score(incident, 1000.0, P.PrioritizationConfig())
    assert score == 100.0 and "+30.0" in note and "+20.0" in note
    score, _ = P.impact_score({**incident, "affected_merchants_on_channel": 0, "merchant_count": 1},
                              float("nan"), P.PrioritizationConfig())
    assert score == 50.0


def test_confidence_never_uses_the_model_score():
    w = World().merchant("A", [0, 0] + [20] * 6)
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[1], max_score=100.0)
    first = w.run()
    w.incidents[0]["max_anomaly_score"] = 1.0
    pd.testing.assert_frame_equal(first, w.run())


def test_confidence_rules():
    cfg = P.PrioritizationConfig()
    base = {"evidence_scope": "merchant", "evidence_zscore": np.nan, "evidence_observed": 0.0,
            "evidence_reference": 20.0, "incident_type": "MERCHANT_INTERRUPTION", "low_history": 0}
    assert P.confidence_score(base, 1, cfg)[0] == 80.0
    assert P.confidence_score(base, 5, cfg)[0] == 95.0                       # +5 per extra seed day, max 15
    assert P.confidence_score({**base, "low_history": 1}, 1, cfg)[0] == 60.0
    assert P.confidence_score({**base, "incident_type": "MERCHANT_ATYPICAL"}, 3, cfg)[0] == 40.0
    assert P.confidence_score({**base, "evidence_reference": np.nan}, 1, cfg)[0] == 40.0
    channel = {**base, "evidence_scope": "channel_network", "evidence_zscore": 10.0}
    assert P.confidence_score(channel, 1, cfg)[0] == 60.0


def test_urgency_follows_status():
    assert [P.urgency_score(s) for s in P.STATUSES] == [100.0, 100.0, 60.0, 20.0]


# --- every incident type, owners and actions ---------------------------------------------

@pytest.mark.parametrize("incident_type, owner, actionability", [
    ("CHANNEL_REJECTION", P.TECH_OPS, 90), ("MERCHANT_INTERRUPTION", P.MERCHANT_SUPPORT, 85),
    ("MERCHANT_REJECTION", P.MERCHANT_SUPPORT, 85), ("MERCHANT_ACTIVITY_DROP", P.MERCHANT_SUPPORT, 70),
    ("CATEGORY_ACTIVITY_LOSS", P.ANALYST, 60), ("MERCHANT_SURGE", P.ANALYST, 50),
    ("MERCHANT_ATYPICAL", P.ANALYST, 30),
])
def test_every_incident_type_gets_an_owner_action_and_actionability(incident_type, owner, actionability):
    w = World()
    for m in ("A", "B", "C"):
        w.merchant(m, [5] + [20] * 7, declined=[3] + [0] * 7)
    w.channel(D[0], 100, 20, 0.03)
    shared = incident_type in ("CHANNEL_REJECTION", "CATEGORY_ACTIVITY_LOSS")
    channel = ECOM if incident_type in ("CHANNEL_REJECTION", "MERCHANT_REJECTION") else ""
    w.incident("I1", incident_type, D[0], D[0], merchants=("A", "B", "C") if shared else ("A",),
               channels=channel, zscore=10.0 if incident_type == "CHANNEL_REJECTION" else np.nan, affected=5)
    r = row(w.run(), "I1")
    assert r["suggested_owner"] == owner and r["actionability"] == actionability
    assert r["suggested_action"] and D[0] in r["suggested_action"]
    assert r["status"] in P.STATUSES and 0 <= r["priority_score"] <= 100


def test_rejection_without_a_named_channel_is_less_actionable():
    w = World().merchant("A", [10] * 8, declined=[5] + [0] * 7)
    w.incident("I1", "MERCHANT_REJECTION", D[0], D[0], evidence_indicator="rejection_rate", channels="")
    assert row(w.run(), "I1")["actionability"] == 70


# --- ranking ------------------------------------------------------------------------

def test_ranks_are_strict_per_split_with_documented_tie_breaks():
    w = World().merchant("A", [0, 20, 20, 20, 20, 20, 20, 20]).merchant("B", [0, 20, 20, 20, 20, 20, 20, 20])
    w.merchant("C", [20] * 7 + [0]).merchant("A", [0, 0, 20, 20], split="train")
    w.incident("I2", "MERCHANT_INTERRUPTION", D[0], D[0], merchants=("B",))   # identical to I1
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[0], merchants=("A",))
    w.incident("I3", "MERCHANT_INTERRUPTION", D[-1], D[-1], merchants=("C",))  # open: higher urgency
    w.incident("I9", "MERCHANT_INTERRUPTION", T[0], T[1], split="train")
    result = w.run()
    test = result[result["split"] == "test"].set_index("incident_id")["priority_rank"]
    assert dict(test) == {"I3": 1, "I1": 2, "I2": 3}                         # equal scores: incident_id
    assert result.loc[result["split"] == "train", "priority_rank"].tolist() == [1]


def test_rank_tie_breaks_on_urgency_then_impact():
    table = pd.DataFrame([
        {"incident_id": "X", "split": "test", "priority_score": 50.0, "urgency": 20.0, "impact": 90.0},
        {"incident_id": "Y", "split": "test", "priority_score": 50.0, "urgency": 60.0, "impact": 10.0},
        {"incident_id": "Z", "split": "test", "priority_score": 50.0, "urgency": 60.0, "impact": 30.0},
    ])
    assert P.rank_within_split(table).tolist() == [3, 2, 1]


def test_output_is_deterministic_and_independent_of_input_order():
    w = World().merchant("A", [0, 0] + [20] * 6).merchant("B", [50, 20] + [20] * 6)
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[1], merchants=("A",))
    w.incident("I2", "MERCHANT_SURGE", D[0], D[0], merchants=("B",))
    first = w.run()
    w.incidents.reverse()
    w.members.reverse()
    pd.testing.assert_frame_equal(first, w.run())
    assert list(first.columns) == P.PRIORITY_COLUMNS


# --- explanations ------------------------------------------------------------------------

def test_priority_reason_uses_the_computed_values_and_weights():
    w = World().merchant("A", [0, 0] + [20] * 6)
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[1])
    r = row(w.run(), "I1")
    reason = r["priority_reason"]
    assert f"priority {r['priority_score']:.2f}" in reason and f"impact {r['impact']:.1f}" in reason
    assert "0.40 x impact" in reason and "0.25 x urgency" in reason and "0.20 x confidence" in reason
    assert "about 40.0 transactions below the frozen reference" in reason
    assert "not financial losses" in reason and "provisional" in reason
    for text in (reason, r["status_reason"], r["suggested_action"]):
        assert not any(word in text.lower() for word in FORBIDDEN_WORDS), text


def test_priority_score_is_the_weighted_sum():
    w = World().merchant("A", [0, 0] + [20] * 6)
    w.incident("I1", "MERCHANT_INTERRUPTION", D[0], D[1])
    r = row(w.run(), "I1")
    expected = 0.40 * r["impact"] + 0.25 * r["urgency"] + 0.20 * r["confidence"] + 0.15 * r["actionability"]
    assert math.isclose(r["priority_score"], round(expected, 2))
