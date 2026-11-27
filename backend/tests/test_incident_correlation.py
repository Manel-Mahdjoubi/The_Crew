"""
Unit tests for backend/incidents/correlation.py on synthetic scenarios.

    pytest backend/tests/test_incident_correlation.py

Each test builds the model-flagged rows and the evidence directly, so every
rule (and every case that must NOT be grouped) is checked in isolation.
"""

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "incidents"))

import correlation as C  # noqa: E402
from evidence import Evidence  # noqa: E402

ECOM, POS = "E-commerce (CIB / Edahabia)", "TPE / POS Terminal"
D = ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]


# --- scenario builders -------------------------------------------------------------

class Scenario:
    def __init__(self, merchants, dates=D, history=60, split="test"):
        self.merchants = merchants  # {merchant_id: category}
        self.split = split if isinstance(split, dict) else {d: split for d in dates}
        self.context = pd.DataFrame([{"merchant_id": m, "date": d, "merchant_category": c,
                                      "history_days": history if not isinstance(history, dict) else history.get(m, 60)}
                                     for m, c in merchants.items() for d in dates])
        self.flags, self.declines, self.channels, self.categories, self.network = [], [], [], [], []

    def flag(self, merchant, date, signal, score=99.0, indicator="transaction_count", observed=0.0, reference=15.0,
             method="merchant_28d_history"):
        self.flags.append({"merchant_id": merchant, "date": date, "split": self.split[date],
                           "anomaly_score": score, "is_anomaly": 1, "signal": signal,
                           "anomaly_type": "X", "indicator": indicator,
                           "observed_value": observed, "reference_value": reference, "reference_method": method})
        return self

    def decline(self, merchant, date, channel, declined, transactions=None):
        self.declines.append({"merchant_id": merchant, "date": date, "payment_channel": channel,
                              "transactions": transactions or max(declined, 1) * 2, "declined": declined})
        return self

    def channel(self, channel, date, z, rate=0.40, reference=0.03, merchants_with_declines=0):
        self.channels.append({"payment_channel": channel, "date": date, "transactions": 100,
                              "declined": int(rate * 100), "rejection_rate": rate, "reference_rate": reference,
                              "reference_days": 28, "zscore": z, "merchants_with_declines": merchants_with_declines})
        return self

    def category(self, category, date, loss, reference=100.0):
        self.categories.append({"merchant_category": category, "date": date,
                                "transaction_count": round(reference * (1 - loss)), "reference_count": reference,
                                "merchants": 5, "activity_loss": loss})
        return self

    def network_loss(self, date, loss, reference=500.0):
        self.network.append({"date": date, "transaction_count": round(reference * (1 - loss)),
                             "reference_count": reference, "merchants": 30, "activity_loss": loss})
        return self

    def anomalies(self, unflagged=True):
        rows = list(self.flags)
        if unflagged:  # every other merchant-day is scored but not flagged: must be ignored
            flagged = {(r["merchant_id"], r["date"]) for r in rows}
            rows += [{"merchant_id": m, "date": d, "split": self.split[d], "anomaly_score": 90.0,
                      "is_anomaly": 0, "signal": np.nan, "anomaly_type": "NORMAL", "indicator": np.nan,
                      "observed_value": np.nan, "reference_value": np.nan, "reference_method": np.nan}
                     for m in self.merchants for d in self.split if (m, d) not in flagged]
        return pd.DataFrame(rows)

    def evidence(self):
        frame = lambda rows, cols: pd.DataFrame(rows, columns=cols)  # noqa: E731
        return Evidence(
            merchant_channel_day=frame(self.declines, ["merchant_id", "date", "payment_channel", "transactions", "declined"]),
            channel_day=frame(self.channels, ["payment_channel", "date", "transactions", "declined", "rejection_rate",
                                              "reference_rate", "reference_days", "zscore", "merchants_with_declines"]),
            category_day=frame(self.categories, ["merchant_category", "date", "transaction_count", "reference_count",
                                                 "merchants", "activity_loss"]),
            network_day=frame(self.network, ["date", "transaction_count", "reference_count", "merchants", "activity_loss"]),
            merchant_context=self.context,
        )

    def run(self, config=None):
        anomalies = self.anomalies()
        result = C.correlate(anomalies, self.evidence(), config)
        C.check_result(result, anomalies, config)   # every result must satisfy the invariants
        return result


def by_type(result, incident_type):
    return result.incidents[result.incidents["incident_type"] == incident_type]


def ecom_outage(merchants=4, z=10.0, on_ecom=3, on_pos=0, extra_affected=0):
    """S3 seeds on one day, declines mostly on E-commerce, channel unusual across the network."""
    ids = {f"M{i}": ["Food", "Retail", "Travel", "Health"][i % 4] for i in range(merchants + extra_affected)}
    s = Scenario(ids)
    for i, m in enumerate(ids):
        if i < merchants:
            s.flag(m, D[4], "S3", indicator="rejection_rate", observed=0.5, reference=0.03)
            if on_pos:
                s.decline(m, D[4], POS, on_pos)
        s.decline(m, D[4], ECOM, on_ecom)
    return s.channel(ECOM, D[4], z)


# --- R1 shared channel rejection ----------------------------------------------------------

def test_r1_groups_s3_merchants_concentrated_on_an_unusual_channel():
    result = ecom_outage(merchants=4, extra_affected=2).run()
    shared = by_type(result, "CHANNEL_REJECTION")
    assert len(shared) == 1 and len(result.incidents) == 1
    row = shared.iloc[0]
    assert (row["scope"], row["channels"], row["merchant_count"]) == ("shared", ECOM, 4)
    assert row["affected_merchants_on_channel"] == 6            # evidence includes unflagged merchants...
    members = result.members[result.members["incident_id"] == row["incident_id"]]
    assert set(members["merchant_id"]) == {"M0", "M1", "M2", "M3"}  # ...members are model-flagged only
    assert set(members["role"]) == {"seed"}
    assert row["evidence_indicator"] == "channel_rejection_rate" and row["evidence_zscore"] == 10.0
    assert row["grouping_reason"].startswith("Possible shared incident")
    assert "does not establish a root cause" in row["grouping_reason"]


@pytest.mark.parametrize("scenario, why", [
    (lambda: ecom_outage(merchants=2), "fewer than 3 S3 merchants"),
    (lambda: ecom_outage(z=3.9), "channel not unusual enough (z < 4)"),
    (lambda: ecom_outage(on_ecom=1, on_pos=2), "declines not concentrated on one channel (< 50%)"),
])
def test_r1_requires_every_condition(scenario, why):
    result = scenario().run()
    assert by_type(result, "CHANNEL_REJECTION").empty, why
    assert set(result.incidents["incident_type"]) == {"MERCHANT_REJECTION"}
    assert (result.incidents["merchant_count"] == 1).all()


def test_r1_never_uses_the_unknown_channel():
    s = Scenario({f"M{i}": "Food" for i in range(4)})
    for m in s.merchants:
        s.flag(m, D[4], "S3").decline(m, D[4], "Unknown", 3)
    s.channel("Unknown", D[4], z=20.0)
    assert by_type(s.run(), "CHANNEL_REJECTION").empty


def test_r1_merges_consecutive_days_but_not_across_a_normal_day():
    s = Scenario({f"M{i}": "Food" for i in range(3)})
    for date in [D[1], D[2], D[4]]:            # D[3] is a normal day
        for m in s.merchants:
            s.flag(m, date, "S3").decline(m, date, ECOM, 3)
        s.channel(ECOM, date, z=8.0 if date != D[2] else 12.0)
    shared = by_type(s.run(), "CHANNEL_REJECTION").sort_values("start_date")
    assert list(zip(shared["start_date"], shared["end_date"])) == [(D[1], D[2]), (D[4], D[4])]
    assert shared.iloc[0]["evidence_zscore"] == 12.0 and shared.iloc[0]["anomaly_count"] == 6


def test_r1_lower_threshold_is_configurable():
    config = C.CorrelationConfig(min_shared_merchants=2)
    assert len(by_type(ecom_outage(merchants=2).run(config), "CHANNEL_REJECTION")) == 1
    stricter = C.CorrelationConfig(channel_z_min=11.0)
    assert by_type(ecom_outage(z=10.0).run(stricter), "CHANNEL_REJECTION").empty


# --- R2 shared category activity loss -------------------------------------------------------

def category_drop(merchants=3, signal="S4", loss=0.5, network=0.1, category="Food"):
    s = Scenario({**{f"M{i}": category for i in range(merchants)}, "OTHER": "Retail"})
    for i in range(merchants):
        s.flag(f"M{i}", D[2], signal)
    return s.category(category, D[2], loss).network_loss(D[2], network)


def test_r2_groups_a_category_specific_activity_loss():
    result = category_drop().run()
    shared = by_type(result, "CATEGORY_ACTIVITY_LOSS")
    assert len(shared) == 1 and shared.iloc[0]["merchant_count"] == 3
    assert shared.iloc[0]["categories"] == "Food"
    assert "50% lower" in shared.iloc[0]["grouping_reason"]


@pytest.mark.parametrize("scenario, why", [
    (lambda: category_drop(loss=0.5, network=0.45), "network-wide dip: calendar or demand effect, not shared"),
    (lambda: category_drop(loss=0.25, network=0.0), "category loss below 30%"),
    (lambda: category_drop(merchants=2), "only 2 merchants"),
    (lambda: category_drop(merchants=1, loss=0.43, network=0.0), "one interruption pulling down its category"),
])
def test_r2_requires_every_condition(scenario, why):
    result = scenario().run()
    assert by_type(result, "CATEGORY_ACTIVITY_LOSS").empty, why
    assert (result.incidents["scope"] == "merchant").all()


def test_same_day_interruptions_in_different_categories_are_not_grouped():
    s = Scenario({"A": "Food", "B": "Retail", "C": "Travel"})
    for m, c in s.merchants.items():
        s.flag(m, D[2], "S4").category(c, D[2], loss=0.6)
    s.network_loss(D[2], 0.05)
    result = s.run()
    assert (result.incidents["scope"] == "merchant").all() and len(result.incidents) == 3
    assert set(result.incidents["incident_type"]) == {"MERCHANT_INTERRUPTION"}


def test_same_day_surges_are_never_grouped_even_in_one_category():
    s = Scenario({"A": "Food", "B": "Food", "C": "Retail", "D": "Retail"})
    for m in s.merchants:
        s.flag(m, D[2], "S2", indicator="total_amount", observed=900.0, reference=300.0)
    result = s.run()
    assert len(result.incidents) == 4 and set(result.incidents["incident_type"]) == {"MERCHANT_SURGE"}


def test_volume_drops_on_the_same_day_alone_are_not_a_shared_incident():
    """Several merchants dropping on one day, without a category-level loss, stay separate."""
    s = Scenario({f"M{i}": "Food" for i in range(5)})
    for m in s.merchants:
        s.flag(m, D[2], "S1")
    s.category("Food", D[2], loss=0.1).network_loss(D[2], 0.05)
    assert (s.run().incidents["scope"] == "merchant").all()


# --- R3 single-merchant episodes ------------------------------------------------------------

def test_consecutive_days_form_one_episode_and_a_normal_day_is_never_bridged():
    s = Scenario({"A": "Food"})
    for date in [D[0], D[1], D[3]]:
        s.flag("A", date, "S4")
    inc = s.run().incidents.sort_values("start_date")
    assert list(zip(inc["start_date"], inc["end_date"], inc["days"])) == [(D[0], D[1], 2), (D[3], D[3], 1)]


def test_a_change_of_signal_family_starts_a_new_incident():
    s = Scenario({"A": "Food"})
    for date in D[:3]:
        s.flag("A", date, "S4")
    s.flag("A", D[3], "S3", indicator="rejection_rate")
    inc = s.run().incidents.sort_values("start_date")
    assert list(inc["incident_type"]) == ["MERCHANT_INTERRUPTION", "MERCHANT_REJECTION"]


def test_both_surge_types_belong_to_one_family():
    s = Scenario({"A": "Food"})
    for date, indicator in zip(D[:4], ["transaction_count", "total_amount"] * 2):
        s.flag("A", date, "S2", indicator=indicator)
    inc = s.run().incidents
    assert len(inc) == 1 and inc.iloc[0]["days"] == 4 and inc.iloc[0]["incident_type"] == "MERCHANT_SURGE"


def test_episode_type_names_interruptions_and_drops():
    s = Scenario({"A": "Food", "B": "Food"})
    s.flag("A", D[0], "S4").flag("A", D[1], "S4")
    s.flag("B", D[0], "S1").flag("B", D[1], "S4")
    types = s.run().incidents.set_index("merchant_ids")["incident_type"]
    assert types["A"] == "MERCHANT_INTERRUPTION" and types["B"] == "MERCHANT_ACTIVITY_DROP"


def test_merchant_rejection_names_its_dominant_channel_only_when_concentrated():
    s = Scenario({"A": "Food", "B": "Food"})
    s.flag("A", D[0], "S3").decline("A", D[0], POS, 4).decline("A", D[0], ECOM, 1)
    s.flag("B", D[0], "S3").decline("B", D[0], POS, 2).decline("B", D[0], ECOM, 2).decline("B", D[0], "Mobile App", 1)
    channels = s.run().incidents.set_index("merchant_ids")["channels"]
    assert channels["A"] == POS and channels["B"] == ""


def test_incidents_never_cross_the_train_test_boundary():
    s = Scenario({"A": "Food"}, split={**{d: "train" for d in D[:3]}, **{d: "test" for d in D[3:]}})
    s.flag("A", D[2], "S4").flag("A", D[3], "S4")
    inc = s.run().incidents.sort_values("start_date")
    assert list(inc["split"]) == ["train", "test"] and (inc["days"] == 1).all()


# --- R4 S5 rows ------------------------------------------------------------------------------

def test_s5_only_cluster_never_forms_a_shared_incident():
    s = Scenario({f"M{i}": "Food" for i in range(5)})
    for m in s.merchants:
        s.flag(m, D[2], "S5")
    s.category("Food", D[2], loss=0.8).network_loss(D[2], 0.0)
    result = s.run()
    assert len(result.incidents) == 5 and set(result.incidents["incident_type"]) == {"MERCHANT_ATYPICAL"}
    assert "Lower confidence" in result.incidents.iloc[0]["grouping_reason"]


def test_s5_with_short_history_is_excluded_not_a_member():
    s = Scenario({"NEW": "Food", "OLD": "Food"}, history={"NEW": 3, "OLD": 60})
    s.flag("NEW", D[0], "S5").flag("OLD", D[0], "S5")
    result = s.run()
    assert list(result.excluded["merchant_id"]) == ["NEW"]
    assert "fewer than 7 days" in result.excluded.iloc[0]["reason"]
    assert set(result.members["merchant_id"]) == {"OLD"}


def test_s5_attaches_to_an_adjacent_episode_without_chaining():
    s = Scenario({"A": "Food"})
    s.flag("A", D[1], "S5").flag("A", D[2], "S2").flag("A", D[3], "S5").flag("A", D[5], "S5")
    result = s.run()
    episode = by_type(result, "MERCHANT_SURGE").iloc[0]
    assert (episode["start_date"], episode["end_date"], episode["anomaly_count"]) == (D[1], D[3], 3)
    roles = result.members[result.members["incident_id"] == episode["incident_id"]].set_index("date")["role"]
    assert roles[D[2]] == "seed" and roles[D[1]] == roles[D[3]] == "supporting"
    assert "1 seed day (S2)" in episode["grouping_reason"]
    assert "2 adjacent atypical (S5) supporting days, spanning 3 calendar days" in episode["grouping_reason"]
    # D[5] is two days after the seed: it does not chain through the attached D[3]
    atypical = by_type(result, "MERCHANT_ATYPICAL")
    assert list(atypical["start_date"]) == [D[5]]


def test_s5_is_never_attached_to_a_shared_incident():
    s = ecom_outage(merchants=3)
    s.flag("M0", D[5], "S5")                        # day after M0's shared-incident day
    result = s.run()
    assert set(by_type(result, "MERCHANT_ATYPICAL")["merchant_ids"]) == {"M0"}
    shared_id = by_type(result, "CHANNEL_REJECTION").iloc[0]["incident_id"]
    assert (result.members[result.members["incident_id"] == shared_id]["signal"] == "S3").all()


def test_s5_with_short_history_is_excluded_even_next_to_an_episode():
    s = Scenario({"NEW": "Food"}, history=3)
    s.flag("NEW", D[0], "S1").flag("NEW", D[1], "S5")
    result = s.run()
    assert list(result.excluded["date"]) == [D[1]]
    assert result.incidents.iloc[0]["low_history"] == 1     # the S1 seed still counts, flagged low-history


# --- general invariants ----------------------------------------------------------------------

def test_unflagged_rows_are_never_members():
    s = ecom_outage(merchants=4)
    result = s.run()
    flagged = {(r["merchant_id"], r["date"]) for r in s.flags}
    assert set(zip(result.members["merchant_id"], result.members["date"])) == flagged


def test_ids_are_deterministic_and_independent_of_row_order():
    s = ecom_outage(merchants=3)
    s.flag("M0", D[0], "S4").flag("M1", D[2], "S2")
    anomalies, ev = s.anomalies(), s.evidence()
    first = C.correlate(anomalies, ev)
    shuffled = C.correlate(anomalies.sample(frac=1, random_state=7), ev)
    pd.testing.assert_frame_equal(first.incidents, shuffled.incidents)
    pd.testing.assert_frame_equal(first.members, shuffled.members)
    assert list(first.incidents["incident_id"]) == ["INC-001", "INC-002", "INC-003"]
    assert list(first.incidents["start_date"]) == sorted(first.incidents["start_date"])


def test_shared_incidents_are_listed_before_merchant_incidents_on_the_same_day():
    s = ecom_outage(merchants=3)
    s.merchants["Z"] = "Food"
    s.context = pd.concat([s.context, pd.DataFrame([{"merchant_id": "Z", "date": d, "merchant_category": "Food",
                                                      "history_days": 60} for d in D])])
    s.flag("Z", D[4], "S4")
    inc = s.run().incidents
    assert list(inc["scope"]) == ["shared", "merchant"]


def test_no_incidents_when_nothing_is_flagged():
    s = Scenario({"A": "Food"})
    result = s.run()
    assert result.incidents.empty and result.members.empty and result.excluded.empty


def test_flagged_row_without_processed_merchant_day_is_an_error():
    s = Scenario({"A": "Food"}).flag("A", D[0], "S4")
    anomalies = s.anomalies()
    anomalies.loc[anomalies["is_anomaly"] == 1, "merchant_id"] = "GHOST"
    with pytest.raises(ValueError, match="without a processed merchant-day"):
        C.correlate(anomalies, s.evidence())


def test_check_result_catches_a_broken_result():
    s = ecom_outage(merchants=3)
    anomalies = s.anomalies()
    result = C.correlate(anomalies, s.evidence())
    result.members = pd.concat([result.members, result.members.head(1)])
    with pytest.raises(ValueError, match="more than one incident"):
        C.check_result(result, anomalies)


def test_wording_is_evidence_based_and_never_forbidden():
    s = ecom_outage(merchants=3)
    s.flag("M0", D[0], "S4").flag("M1", D[1], "S5")
    for reason in s.run().incidents["grouping_reason"]:
        lowered = reason.lower()
        assert not any(word in lowered for word in C.FORBIDDEN_WORDS), reason
        assert "fraud" not in lowered


# --- incident fields and descriptions ------------------------------------------------------

def inc023_shape():
    """One S2 seed between two adjacent S5 days, the later S5 scoring higher than the seed."""
    s = Scenario({"A": "Travel"})
    s.flag("A", D[0], "S5", score=95.27, method="multivariate_isolation_forest")
    s.flag("A", D[1], "S2", score=97.26, indicator="total_amount", observed=1323823.5, reference=757714.065,
           method="hist_mean_total_amount_28d")
    s.flag("A", D[2], "S5", score=97.85, method="multivariate_isolation_forest")
    return s


def test_max_anomaly_score_uses_seed_members_only():
    result = inc023_shape().run()
    row = result.incidents.iloc[0]
    members = result.members
    assert len(result.incidents) == 1 and len(members) == 3              # supporting rows are still members
    assert set(members.loc[members["role"] == "supporting", "date"]) == {D[0], D[2]}
    assert row["max_anomaly_score"] == 97.26                             # the seed, not the 97.85 S5 day
    assert row["evidence_indicator"] == "total_amount" and row["reference_method"] == "hist_mean_total_amount_28d"


def test_description_separates_seed_days_supporting_days_and_span():
    row = inc023_shape().run().incidents.iloc[0]
    reason = row["grouping_reason"]
    assert row["days"] == 3
    assert f"had 1 seed day (S2) on {D[1]} and 2 adjacent atypical (S5) supporting days, spanning 3 calendar days " \
           f"from {D[0]} to {D[2]}." in reason
    assert f"Highest-scoring seed day {D[1]}: total_amount 1,323,823.50 against a reference of 757,714.06 " \
           f"(hist_mean_total_amount_28d)." in reason
    assert "Strongest" not in reason and "consecutive flagged day(s)" not in reason


def test_multi_day_description_without_supporting_days():
    s = Scenario({"A": "Food"})
    for date in D[:3]:
        s.flag("A", date, "S4")
    reason = s.run().incidents.iloc[0]["grouping_reason"]
    assert f"had 3 consecutive seed days (S4) from {D[0]} to {D[2]}, spanning 3 calendar days." in reason
    assert "supporting" not in reason


@pytest.mark.parametrize("method", ["merchant_expanding_history", "category_fallback"])
def test_low_history_wording_is_accurate_whatever_the_reference(method):
    s = Scenario({"NEW": "Food"}, history=3).flag("NEW", D[0], "S1", method=method)
    row = s.run().incidents.iloc[0]
    assert row["low_history"] == 1 and row["reference_method"] == method
    assert "Limited history (fewer than 7 days): the available historical evidence is less reliable." \
        in row["grouping_reason"]
    assert "fallback." not in row["grouping_reason"].replace(f"({method})", "")


def test_single_merchant_rejection_shows_actual_decline_counts():
    s = Scenario({"A": "Food", "B": "Food"})
    s.flag("A", D[0], "S3").decline("A", D[0], ECOM, 2).decline("A", D[0], POS, 1)
    s.flag("B", D[0], "S3").flag("B", D[1], "S3")
    s.decline("B", D[0], POS, 3).decline("B", D[1], POS, 1).decline("B", D[1], ECOM, 1)   # counts over the episode
    reasons = s.run().incidents.set_index("merchant_ids")["grouping_reason"]
    assert f"2 of 3 declined payments (67%) were on {ECOM}." in reasons["A"]
    assert f"4 of 5 declined payments (80%) were on {POS}." in reasons["B"]


def test_evidence_scope_and_reference_method_per_incident_type():
    s = ecom_outage(merchants=3)
    s.flag("M0", D[0], "S4", method="merchant_28d_history")
    s.flag("M1", D[2], "S5", method="multivariate_isolation_forest")
    inc = s.run().incidents.set_index("incident_type")
    assert (inc.loc["CHANNEL_REJECTION", "evidence_scope"], inc.loc["CHANNEL_REJECTION", "reference_method"]) == \
        ("channel_network", C.CHANNEL_REFERENCE_METHOD)
    assert inc.loc["MERCHANT_INTERRUPTION", "evidence_scope"] == "merchant"
    assert inc.loc["MERCHANT_INTERRUPTION", "reference_method"] == "merchant_28d_history"
    atypical = inc.loc["MERCHANT_ATYPICAL"]
    assert atypical["evidence_scope"] == "merchant"
    assert atypical["reference_method"] == C.S5_DISPLAY_REFERENCE_METHOD   # no baseline in this context
    assert "representative display metric, not necessarily the feature behind the S5 detection" \
        in atypical["grouping_reason"]
    category = category_drop().run().incidents.set_index("incident_type").loc["CATEGORY_ACTIVITY_LOSS"]
    assert (category["evidence_scope"], category["reference_method"]) == ("category", C.CATEGORY_REFERENCE_METHOD)


def s5_only(reference, baseline, indicator="transaction_count"):
    s = Scenario({"A": "Food"})
    s.context["hist_mean_count_28d"] = baseline
    s.flag("A", D[2], "S5", indicator=indicator, observed=22.0, reference=reference,
           method=C.S5_DETECTOR_METHOD)
    return s.run().incidents.iloc[0]


def test_s5_reference_method_is_the_28d_baseline_when_the_value_matches_it():
    row = s5_only(reference=17.1, baseline=17.1)
    assert row["reference_method"] == "merchant_28d_history"
    assert "against a reference of 17.1 (merchant_28d_history)" in row["grouping_reason"]
    assert C.S5_DETECTOR_METHOD not in row["grouping_reason"]


@pytest.mark.parametrize("reference, baseline, indicator, why", [
    (12.0, 17.1, "transaction_count", "value differs from the 28-day mean (e.g. a fallback reference)"),
    (17.1, np.nan, "transaction_count", "the merchant-day has no 28-day mean"),
    (17.1, 17.1, "total_amount", "a different display metric"),
])
def test_s5_reference_method_is_explicit_when_it_cannot_be_established(reference, baseline, indicator, why):
    row = s5_only(reference=reference, baseline=baseline, indicator=indicator)
    assert row["reference_method"] == C.S5_DISPLAY_REFERENCE_METHOD, why
    assert row["evidence_reference"] == reference                 # the value itself is never altered


def test_s1_to_s4_reference_method_is_the_detectors_own():
    s = Scenario({"A": "Food"})
    s.context["hist_mean_count_28d"] = 99.0
    s.flag("A", D[2], "S4", reference=15.0, method="category_fallback")
    assert s.run().incidents.iloc[0]["reference_method"] == "category_fallback"


def test_rules_contain_no_hard_coded_merchants_or_dates():
    for path in [ROOT / "backend/incidents/correlation.py", ROOT / "backend/incidents/evidence.py"]:
        code = path.read_text(encoding="utf-8")
        assert not re.search(r"MER-\d{4}", code), path.name
        assert not re.search(r"20\d\d-\d\d-\d\d", code), path.name
