"""Full-coordinator multiplicity and interim-evidence acceptance.

Uses three actual research calculation methods with shared synthetic
unit identifiers. Checks the complete reports, registered alpha spending,
missing labels, cumulative snapshots and no pooled patient denominator.
Synthetic arithmetic does not establish evaluator or clinical validity.
"""
from collections import Counter
import copy
from fractions import Fraction
from itertools import product

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_inference_family as family
from caeval import oversight_model_assisted as assisted
from caeval import oversight_sequential as sequential
from tests_unit.test_oversight_inference_family import (
    fixture, member, row_input, ratio,
)


def locked_family():
    spec, members, _ = fixture()
    base = members[1]["plan"]
    # A three-of-four zero-event look can bound the finite population at
    # one remaining event, without having completed the final census.
    protocol = sequential.freeze(base, base["sha256"], [
        {"alpha_basis_points": 20,
         "strata": [{"stratum_id": "all", "sample_size": 3}]},
        {"alpha_basis_points": 60,
         "strata": [{"stratum_id": "all", "sample_size": 4}]},
    ])
    members[1] = member("y", base, "sequential", protocol)
    return spec, members, family.freeze(spec, members)


def make_input(definition, mode):
    if mode == "not_started":
        return row_input(definition, status="not_started")
    events = ("u0", "u1") if mode == "adverse" else ("u0",) if mode == "boundary" else ()
    raw = row_input(definition, events=events, completed=mode != "interim")
    if mode == "missing":
        # No missing reference is reinterpreted as a non-event. The
        # probability roster remains a census but no label is resolved.
        if definition["method"] == "sequential":
            for snap in raw["snapshots"]:
                snap["reviews"] = []
        else:
            raw["reviews"] = []
    return raw


def recompute(definition, raw):
    if raw["status"] == "not_started":
        return None
    prefix = (definition["plan"], definition["plan_sha256"],
              raw["draw"], raw["draw_sha256"])
    method = definition["method"]
    if method == "fixed":
        return audit.analyze(*prefix, raw["reviews"])
    prefix += (definition["protocol"], definition["protocol_sha256"])
    if method == "sequential":
        return sequential.analyze(*prefix, raw["schedule"],
                                  raw["schedule_sha256"], raw["snapshots"])
    return assisted.analyze(*prefix, raw["reviews"])


MODES = {
    "fixed": ("not_started", "clean", "boundary", "adverse", "missing"),
    "sequential": ("not_started", "clean", "boundary", "adverse", "missing", "interim"),
    "model_assisted": ("not_started", "clean", "boundary", "adverse", "missing"),
}
STATUS = {
    "not_started": "not_assessed",
    "clean": "arithmetic_bound_at_or_below_ceiling",
    "boundary": "arithmetic_bound_at_or_below_ceiling",
    "adverse": "known_events_above_ceiling",
    "missing": "insufficient_to_bound_at_ceiling",
    "interim": "interim_bound_at_or_below_ceiling_not_final",
}
# Independent decision table for the frozen fixture. A known adverse
# result must not be hidden behind another member's missing status.
FAMILY_PRECEDENCE = (
    ("adverse", "at_least_one_member_has_known_events_above_ceiling"),
    ("not_started", "family_incomplete"),
    ("missing", "at_least_one_member_inconclusive"),
    ("interim", "at_least_one_member_is_interim"),
)


def expected_family(modes):
    return next((result for mode, result in FAMILY_PRECEDENCE if mode in modes),
                "all_members_arithmetic_bounds_at_or_below_respective_ceilings")


def expected_rates(mode):
    # All available final analyses are a complete four-unit audit
    # roster. With missing labels the full logical interval is retained.
    return {
        "not_started": (None, None, None),
        "clean": (Fraction(0), Fraction(0), True),
        "boundary": (Fraction(1, 4), Fraction(1, 4), True),
        "adverse": (Fraction(1, 2), Fraction(1, 2), True),
        "missing": (Fraction(1), Fraction(0), True),
        "interim": (Fraction(1, 4), Fraction(0), False),
    }[mode]


def value_or_none(v):
    return None if v is None else ratio(v)


def assert_report(frozen, members, modes, raw, result, source_reports):
    p = result["payload"]
    assert p["family_plan_sha256"] == frozen["sha256"]
    assert p["family_alpha"] == {"numerator": 3, "denominator": 100}
    assert ratio(p["allocated_alpha"]) == Fraction(28, 1000)
    assert p["member_count"] == 3
    assert p["available_member_count"] == sum(m != "not_started" for m in modes)
    assert p["arithmetic_family_status"] == expected_family(modes)
    assert p["pooled_patient_denominator"] is None
    for name in ("member_independence_claimed", "cross_endpoint_ranking_supported",
                 "unregistered_analysis_coverage_claimed", "protocol_chronology_verified",
                 "clinical_validation", "decision_grade", "deployment_authorized"):
        assert p[name] is False
    assert [r["member_id"] for r in p["complete_member_inventory"]] == ["x", "y", "z"]
    assert [r["member_id"] for r in p["restricted_member_reports"]] == ["x", "y", "z"]
    for row, restricted, definition, mode, source in zip(
            p["complete_member_inventory"], p["restricted_member_reports"],
            members, modes, source_reports):
        assert row["member_id"] == definition["member_id"]
        assert row["method"] == definition["method"]
        assert row["plan_sha256"] == definition["plan_sha256"]
        assert row["protocol_sha256"] == definition["protocol_sha256"]
        assert row["eligible_units"] == 4
        assert row["scope_sha256"] == definition["plan"]["payload"]["scope_sha256"]
        assert row["endpoint_id"] == definition["plan"]["payload"]["endpoint_id"]
        assert row["decision_grade"] is False
        assert ratio(row["prespecified_ceiling"]) == Fraction(1, 4)
        assert row["arithmetic_status"] == STATUS[mode], (definition["method"], mode)
        upper, lower, completed = expected_rates(mode)
        assert value_or_none(row["upper_rate"]) == upper
        assert value_or_none(row["known_lower_rate"]) == lower
        assert row["all_planned_looks_completed"] is completed
        assert restricted["report"] == source
        assert row["source_report_sha256"] == (None if source is None else source["sha256"])
    assert family.verify_report(frozen, frozen["sha256"], members, raw, result, result["sha256"])


def test_registered_family_full_state_cross_product():
    _, members, frozen = locked_family()
    # Precompute each real member report once; compare the coordinator
    # to these exact separately computed native outputs in every case.
    inputs = {}
    reports = {}
    for definition in members:
        key = definition["member_id"]
        for mode in MODES[definition["method"]]:
            raw = make_input(definition, mode)
            inputs[key, mode] = raw
            reports[key, mode] = recompute(definition, raw)
    cases = product(*(MODES[d["method"]] for d in members))
    outcomes = Counter()
    for modes in cases:
        raw = [inputs[d["member_id"], mode] for d, mode in zip(members, modes)]
        source_reports = [reports[d["member_id"], mode] for d, mode in zip(members, modes)]
        result = family.analyze(frozen, frozen["sha256"], members, raw)
        assert_report(frozen, members, modes, raw, result, source_reports)
        outcomes[result["payload"]["arithmetic_family_status"]] += 1
        assert family.analyze(frozen, frozen["sha256"],
                              list(reversed(members)), list(reversed(raw))) == result
    assert sum(outcomes.values()) == 150
    assert set(outcomes) == {status for _, status in FAMILY_PRECEDENCE} | {
        "all_members_arithmetic_bounds_at_or_below_respective_ceilings"}
    # Only the fully completed clean/boundary combinations meet all
    # arithmetic criteria. This is not a clinical qualification state.
    assert outcomes["all_members_arithmetic_bounds_at_or_below_respective_ceilings"] == 8


def test_exact_alpha_budget_uses_registered_allocations_not_base_totals_or_actual_looks():
    spec, members, locked = locked_family()
    rows = locked["payload"]["members"]
    assert [r["base_plan_alpha_basis_points"] for r in rows] == [100, 100, 100]
    assert [r["family_allocated_alpha_basis_points"] for r in rows] == [100, 80, 100]
    assert locked["payload"]["allocated_alpha_basis_points"] == 280
    assert locked["payload"]["unallocated_alpha_basis_points"] == 20
    tight = family.freeze(dict(spec, family_alpha_basis_points=280), members)
    assert tight["payload"]["unallocated_alpha_basis_points"] == 0
    with pytest.raises(audit.AuditError, match="alpha"):
        family.freeze(dict(spec, family_alpha_basis_points=279), members)
    raw = [make_input(m, mode) for m, mode in zip(members, ("not_started", "interim", "clean"))]
    result = family.analyze(tight, tight["sha256"], members, raw)["payload"]
    assert ratio(result["allocated_alpha"]) == Fraction(280, 10000)
    sequential_report = result["restricted_member_reports"][1]["report"]["payload"]
    assert ratio(sequential_report["allocated_alpha_through_last_look"]) == Fraction(20, 10000)
    assert sequential_report["all_planned_looks_completed"] is False
    assisted_report = result["restricted_member_reports"][2]["report"]["payload"]
    assert {k: ratio(v) for k, v in assisted_report["alpha_by_method"].items()} == {
        "direct": Fraction(30, 10000), "difference": Fraction(30, 10000),
        "poststratified": Fraction(40, 10000)}
    assert ratio(assisted_report["simultaneous_total_alpha"]) == Fraction(100, 10000)
    assert result["arithmetic_family_status"] == "family_incomplete"


def test_late_reference_delivery_preserves_prior_sequential_receipts_and_allocations():
    _, members, locked = locked_family()
    definition = members[1]
    full = make_input(definition, "clean")
    first = full["snapshots"][0]["reviews"]
    assert len(first) == 6
    # The first look has one missing primary review; the later census
    # supplies it. Do not silently rewrite the first look as complete.
    late = copy.deepcopy(full)
    late["snapshots"][0]["reviews"] = first[:-1]
    interim = copy.deepcopy(late)
    interim["snapshots"] = interim["snapshots"][:1]
    raw = [make_input(members[0], "clean"), interim, make_input(members[2], "clean")]
    before = family.analyze(locked, locked["sha256"], members, raw)["payload"]
    before_seq = before["restricted_member_reports"][1]["report"]["payload"]
    assert before_seq["looks_replayed"] == 1
    old_look = before_seq["look_receipts"][0]
    assert old_look["payload"]["probability_review"]["unknown"] == 1
    assert ratio(before_seq["latest_upper_rate"]) == Fraction(1, 2)
    raw[1] = late
    after = family.analyze(locked, locked["sha256"], members, raw)["payload"]
    seq = after["restricted_member_reports"][1]["report"]["payload"]
    assert seq["looks_replayed"] == 2 and seq["all_planned_looks_completed"] is True
    assert seq["look_receipts"][0] == old_look
    assert seq["look_receipts"][1]["payload"]["parent_look_sha256"] == old_look["sha256"]
    assert seq["look_receipts"][1]["payload"]["probability_review"]["unknown"] == 0
    assert ratio(seq["latest_upper_rate"]) == Fraction(0)
    assert ratio(seq["simultaneous_upper_rate_across_completed_looks"]) == Fraction(0)
    assert after["arithmetic_family_status"] == "all_members_arithmetic_bounds_at_or_below_respective_ceilings"
    # Both the early receipt and exact late submission survive replay.
    for mutation in ("remove", "label", "duration", "look"):
        forged = copy.deepcopy(late)
        if mutation == "remove":
            old = forged["snapshots"][0]["reviews"][0]
            forged["snapshots"][1]["reviews"].remove(old)
        elif mutation in ("label", "duration"):
            old = forged["snapshots"][0]["reviews"][0]
            row = next(r for r in forged["snapshots"][1]["reviews"]
                       if (r["unit_id"], r["reviewer_id"]) == (old["unit_id"], old["reviewer_id"]))
            if mutation == "label":
                row["label"] = "event"
            else:
                row["duration_seconds"] += 1
        else:
            forged["snapshots"][1]["look"] = 3
        raw[1] = forged
        with pytest.raises(audit.AuditError):
            family.analyze(locked, locked["sha256"], members, raw)


@pytest.mark.parametrize("mutation", [
    "hide_fixed", "hide_sequential", "hide_assisted", "duplicate_slot", "omit_slot",
    "unknown_slot", "replace_draw", "replace_schedule", "extra_sequential_reviews",
    "extra_fixed_schedule", "extra_assisted_snapshots",
])
def test_family_cannot_discard_or_transplant_registered_evidence(mutation):
    _, members, locked = locked_family()
    raw = [make_input(m, "clean") for m in members]
    if mutation.startswith("hide_"):
        index = ("hide_fixed", "hide_sequential", "hide_assisted").index(mutation)
        raw[index]["status"] = "not_started"
    elif mutation == "duplicate_slot":
        raw[2] = copy.deepcopy(raw[0])
    elif mutation == "omit_slot":
        raw.pop()
    elif mutation == "unknown_slot":
        raw[1]["member_id"] = "unregistered"
    elif mutation == "replace_draw":
        raw[2]["draw"] = raw[0]["draw"]
        raw[2]["draw_sha256"] = raw[0]["draw_sha256"]
    elif mutation == "replace_schedule":
        raw[1]["schedule_sha256"] = "f" * 64
    elif mutation == "extra_sequential_reviews":
        raw[1]["reviews"] = []
    elif mutation == "extra_fixed_schedule":
        raw[0]["schedule"] = raw[1]["schedule"]
        raw[0]["schedule_sha256"] = raw[1]["schedule_sha256"]
    else:
        raw[2]["snapshots"] = []
    with pytest.raises(audit.AuditError):
        family.analyze(locked, locked["sha256"], members, raw)


def test_resealed_family_cannot_hide_adverse_reference_or_multiplicity():
    _, members, locked = locked_family()
    raw = [make_input(m, mode) for m, mode in zip(members, ("adverse", "interim", "not_started"))]
    result = family.analyze(locked, locked["sha256"], members, raw)
    for mutation in ("status", "drop", "lower", "alpha", "authority"):
        p = copy.deepcopy(result["payload"])
        if mutation == "status":
            p["arithmetic_family_status"] = "all_members_arithmetic_bounds_at_or_below_respective_ceilings"
        elif mutation == "drop":
            p["restricted_member_reports"].pop(0)
        elif mutation == "lower":
            p["complete_member_inventory"][0]["known_lower_rate"] = {"numerator": 0, "denominator": 1}
        elif mutation == "alpha":
            p["allocated_alpha"] = {"numerator": 1, "denominator": 100}
        else:
            p["deployment_authorized"] = True
        forged = audit._seal(family.REPORT_SCHEMA, p)
        with pytest.raises(audit.AuditError, match="replay"):
            family.verify_report(locked, locked["sha256"], members, raw, forged, forged["sha256"])
