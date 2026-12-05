"""Public-report regression for unequal-cluster protected workload trials.

The independent model uses the frozen allocation and raw synthetic
observations, not production measurement.project or inference._metric.
It checks both assigned-policy estimands and separate unit-weighted
descriptives. No clinical outcomes, actual labor savings or approval
are established by these fictional records.
"""
from collections import Counter
import copy
from fractions import Fraction
from itertools import combinations, product
from math import comb
import random

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_workload_inference as inference
from caeval import oversight_workload_measurement as measurement
from caeval import oversight_workload_protocol as protocol
from tests_unit.test_oversight_workload import (
    context, d, frac, interval, observed, report, session,
)

ZERO = Fraction(0)
ONE = Fraction(1)
COMPONENTS = (
    "primary_review", "additional_review", "adjudication", "escalation",
    "context_retrieval", "coordination", "documentation", "policy_maintenance",
)
LABELS = ("event", "non_event", "indeterminate")


def unequal_spec(cap):
    def transform(spec):
        # Five clusters with unequal sizes; two blocks with unequal
        # cluster counts and different allocation probabilities.
        roster = ("c0", "c1", "c2", "c2", "c3", "c4", "c4", "c4")
        for row, key in zip(spec["units"], roster):
            row.update(cluster_id=key, block_id="b0" if key < "c3" else "b1")
        spec["blocks"] = [
            {"block_id": "b0", "candidate_clusters": 2},
            {"block_id": "b1", "candidate_clusters": 1},
        ]
        spec["cost_cap_seconds_per_unit"] = cap
        spec["minimum_seconds_saved_per_unit"] = min(20, cap)
    return transform


def mean(values):
    values = tuple(values)
    return sum(values, ZERO) / len(values)


def ref_resolution(status, rows):
    """Independent reference decision table on raw observations."""
    if status["output_status"] == "unavailable":
        return "indeterminate", "policy_output_unavailable"
    index = {r["reviewer_id"]: r for r in rows}
    left, right, third = (index.get(key) for key in ("p1", "p2", "p3"))
    if left is None or right is None:
        return "indeterminate", "missing_primary"
    if any(not row["blinded_attested"] for row in rows):
        return "indeterminate", "blinding_not_attested"
    if left["label"] == right["label"] != "indeterminate":
        return left["label"], "primary_agreement"
    if third is None:
        return "indeterminate", "adjudication_pending"
    return third["label"], ("third_indeterminate" if third["label"] == "indeterminate"
                            else "third_review")


def add_reference(raw, key, label, blinded=True):
    primary = next(row for row in raw["reference_reviews"]
                   if row["unit_id"] == key and row["reviewer_id"] == "p1")
    raw["reference_reviews"].append(dict(
        primary, reviewer_id="p3", label=label, blinded_attested=blinded,
        reference_basis_sha256=d("third-" + key)))


def mutate_observations(ctx, mode, seed):
    raw = observed(ctx)
    if mode == "complete":
        return raw
    rng = random.Random(seed)
    plan = ctx[2]["payload"]
    policies = {plan["candidate_policy_sha256"], plan["control_policy_sha256"]}
    for i, status in enumerate(raw["unit_statuses"]):
        key = status["unit_id"]
        # The deterministic rotation covers every incomplete reference
        # class. Measurement and adherence states vary separately.
        case = (i + seed) % 8
        if mode == "all_missing":
            case = 0
        if case == 0:
            status.update(output_status="unavailable", policy_output_sha256=None,
                          adherence="not_delivered", actual_policy_sha256=None)
            raw["reference_reviews"] = [r for r in raw["reference_reviews"]
                                        if r["unit_id"] != key]
        elif case == 1:
            raw["reference_reviews"] = [r for r in raw["reference_reviews"]
                                        if (r["unit_id"], r["reviewer_id"]) != (key, "p2")]
        elif case == 2:
            for r in raw["reference_reviews"]:
                if r["unit_id"] == key and r["reviewer_id"] == "p1":
                    r["blinded_attested"] = False
        elif case in (3, 4, 5, 6):
            for r in raw["reference_reviews"]:
                if r["unit_id"] == key:
                    r["label"] = "event" if r["reviewer_id"] == "p1" else "non_event"
            if case == 4:
                add_reference(raw, key, "indeterminate")
            elif case == 5:
                add_reference(raw, key, "event")
            elif case == 6:
                add_reference(raw, key, "non_event", blinded=False)
        elif case == 7:
            for r in raw["reference_reviews"]:
                if r["unit_id"] == key:
                    r["label"] = "non_event"
        if case != 0 and rng.random() < 0.35:
            status.update(adherence="crossed_over",
                          actual_policy_sha256=next(iter(policies - {status["actual_policy_sha256"]})))
        if mode == "all_missing":
            state = "unavailable"
        else:
            state = rng.choice(("complete_attested", "partial", "unavailable"))
        status["measurement_state"] = state
        raw["unit_sessions"] = [r for r in raw["unit_sessions"]
                                if r["target_id"] != key]
        if state != "unavailable":
            seconds = rng.choice((0, 7, 29, 60, 140, 230))
            # Distinct nonoverlapping unit sessions, including valid
            # zero-observation complete-attested units.
            if seconds:
                raw["unit_sessions"].append(session(
                    "unit-" + key, key, COMPONENTS[i % 7], i * 1000, seconds))
    for i, state in enumerate(raw["shared_statuses"]):
        key = state["cluster_id"]
        state["measurement_state"] = ("unavailable" if mode == "all_missing" else
                                      rng.choice(("complete_attested", "partial", "unavailable")))
        raw["shared_sessions"] = [r for r in raw["shared_sessions"] if r["target_id"] != key]
        if state["measurement_state"] != "unavailable":
            seconds = rng.choice((0, 11, 80, 210))
            if seconds:
                raw["shared_sessions"].append(session(
                    "overhead-" + key, key, "policy_maintenance",
                    10000 + i * 1000, seconds, "worker-b"))
    return raw


def oracle_clusters(ctx, raw):
    plan, allocation = ctx[2]["payload"], ctx[4]["payload"]
    cap = Fraction(plan["cost_cap_seconds_per_unit"])
    output = {}
    for assignment in allocation["clusters"]:
        key = assignment["cluster_id"]
        members = {r["unit_id"] for r in plan["units"] if r["cluster_id"] == key}
        n = len(members)
        statuses = [r for r in raw["unit_statuses"] if r["unit_id"] in members]
        shared = next(r for r in raw["shared_statuses"] if r["cluster_id"] == key)
        overhead = [r for r in raw["shared_sessions"] if r["target_id"] == key]
        sessions = overhead + [r for r in raw["unit_sessions"] if r["target_id"] in members]
        seconds = sum(r["active_seconds"] for r in sessions)
        by_component = {k: sum(r["active_seconds"] for r in sessions if r["component"] == k)
                        for k in COMPONENTS}
        complete = all(r["measurement_state"] == "complete_attested"
                       for r in statuses + [shared])
        values = [ref_resolution(status, [r for r in raw["reference_reviews"]
                                          if r["unit_id"] == status["unit_id"]])
                  for status in statuses]
        labels = Counter(v[0] for v in values)
        resolutions = Counter(v[1] for v in values)
        lower = min(cap, Fraction(seconds, n))
        output[key] = {
            **assignment, "eligible_units": n, "observed_labor_seconds": seconds,
            "observed_labor_by_component": by_component,
            "observed_shared_labor_seconds": sum(r["active_seconds"] for r in overhead),
            "all_labor_complete_attested": complete,
            "unit_measurement_state_counts": dict(Counter(r["measurement_state"] for r in statuses)),
            "shared_measurement_state": shared["measurement_state"],
            "uncapped_observed_labor_seconds_per_unit": Fraction(seconds, n),
            "capped_labor_seconds_per_unit_range": (lower, lower if complete else cap),
            "actual_observed_cost_exceeds_cap": Fraction(seconds, n) > cap,
            "reference_counts": {k: labels[k] for k in LABELS},
            "reference_resolution_counts": dict(resolutions),
            "policy_output_status_counts": dict(Counter(r["output_status"] for r in statuses)),
            "residual_event_rate_range": (Fraction(labels["event"], n),
                                          Fraction(labels["event"] + labels["indeterminate"], n)),
            "adherence_counts": dict(Counter(r["adherence"] for r in statuses)),
            "actual_policy_crossover_or_nonadherence": any(r["adherence"] != "as_assigned"
                                                            for r in statuses),
        }
    return output


def decode_fractions(value):
    if isinstance(value, dict):
        if set(value) == {"numerator", "denominator"}:
            return frac(value)
        return {k: decode_fractions(v) for k, v in value.items()}
    if isinstance(value, list):
        return tuple(decode_fractions(v) for v in value)
    return value


def oracle_metric(plan, clusters, key, span):
    """Enumerate observed interval endpoints and counterfactual endpoints.

    Every possible completion of the five assigned cluster averages is
    considered. For logical potential-outcome bounds the unobserved
    opposite-policy outcome can independently attain 0 or the cap.
    The fixed-size block assignment estimand is not unit weighted.
    """
    rows = list(clusters.values())
    N = len(rows)
    block_rows = [[i for i, r in enumerate(rows) if r["block_id"] == b["block_id"]]
                  for b in plan["blocks"]]
    treated = {i for i, r in enumerate(rows) if r["assigned_arm"] == "candidate"}
    values = [tuple(set(r[key])) for r in rows]

    def statistic(observed, assignment):
        total = ZERO
        for group in block_rows:
            a = [observed[i] for i in group if i in assignment]
            b = [observed[i] for i in group if i not in assignment]
            total += Fraction(len(group), N) * (mean(a) - mean(b))
        return total

    observed_estimates, logical = [], []
    for completion in product(*values):
        observed_estimates.append(statistic(completion, treated))
        for opposite in product((ZERO, span), repeat=N):
            effects = [completion[i] - opposite[i] if i in treated else opposite[i] - completion[i]
                       for i in range(N)]
            logical.append(mean(effects))
    point = min(observed_estimates), max(observed_estimates)
    logical_bounds = min(logical), max(logical)
    variance = ZERO
    details = {}
    for b, group in zip(plan["blocks"], block_rows):
        n = len(group)
        m = b["candidate_clusters"]
        # Independent bounded-population variance formula, with exact
        # rational evaluation and cluster-population weights.
        var = span * span * Fraction(n*n, 4*(n-1)*m*(n-m))
        w = Fraction(n, N)
        variance += w*w*var
        endpoints = []
        for vals in product(*(values[i] for i in group)):
            v = dict(zip(group, vals))
            endpoints.append(mean(v[i] for i in group if i in treated) -
                             mean(v[i] for i in group if i not in treated))
        details[b["block_id"]] = (n, m, w, var, (min(endpoints), max(endpoints)))
    tail = Fraction(plan["family_alpha_bp"], 40000)
    target = variance * (1-tail) / tail
    return point, logical_bounds, variance, tail, target, details, statistic, block_rows, treated


def assert_metric(plan, clusters, actual, key, span, sharp):
    point, logical, variance, tail, target, details, stat, groups, treated = oracle_metric(
        plan, clusters, key, span)
    assert actual["candidate_minus_control_estimator_range"] == point
    assert actual["deterministic_potential_outcome_range"] == logical
    assert actual["randomization_variance_upper_bound"] == variance
    assert actual["one_sided_tail_alpha"] == tail
    radius = actual["cantelli_radius_rounded_outward"]
    # Independent inequality on the exact rational grid, without using
    # the implementation's square root rounding function.
    assert radius * radius >= target
    assert radius == ZERO or (radius - Fraction(1, 10**9))**2 < target
    assert (radius * 10**9).denominator == 1
    bounded = max(-span, point[0]-radius), min(span, point[1]+radius)
    assert actual["randomization_interval"] == bounded
    final = max(bounded[0], logical[0]), min(bounded[1], logical[1])
    assert actual["simultaneous_interval_intersected_with_logical_range"] == final
    assert len(actual["block_details"]) == len(groups)
    for row in actual["block_details"]:
        n, m, weight, var, estimate = details[row["block_id"]]
        assert row["eligible_clusters"] == n
        assert row["candidate_clusters"] == m
        assert row["control_clusters"] == n-m
        assert row["cluster_population_weight"] == weight
        assert row["variance_upper_bound"] == var
        assert row["observed_difference_estimator_range"] == estimate
    if any(r[key][0] != r[key][1] for r in clusters.values()):
        assert sharp == {"status": "not_assessable_incomplete_outcomes",
                         "exact_two_sided_p_value": None, "assignments": None}
    else:
        values = [r[key][0] for r in clusters.values()]
        observed_stat = stat(values, treated)
        assignments = [set(i for part in a for i in part)
                       for a in product(*(combinations(g, b["candidate_clusters"])
                                          for g, b in zip(groups, plan["blocks"])))]
        extreme = sum(abs(stat(values, a)) >= abs(observed_stat) for a in assignments)
        assert sharp == {
            "status": "exploratory_sharp_null_test", "assignments": len(assignments),
            "observed_statistic": observed_stat, "extreme_assignments": extreme,
            "exact_two_sided_p_value": Fraction(extreme, len(assignments)),
            "average_effect_noninferiority_test": False,
            "included_in_primary_multiplicity_family": False,
        }
    return final


def assert_descriptives(clusters, actual):
    for arm in actual:
        rows = [r for r in clusters.values() if r["assigned_arm"] == arm["assigned_arm"]]
        units = sum(r["eligible_units"] for r in rows)
        seconds = sum(r["observed_labor_seconds"] for r in rows)
        counts = {k: sum(r["reference_counts"][k] for r in rows) for k in LABELS}
        assert arm["assigned_clusters"] == len(rows)
        assert arm["eligible_units"] == units
        assert arm["observed_uncapped_labor_seconds"] == seconds
        assert arm["observed_uncapped_labor_seconds_per_eligible_unit"] == Fraction(seconds, units)
        assert arm["observed_shared_labor_seconds"] == sum(r["observed_shared_labor_seconds"] for r in rows)
        assert arm["complete_attested_labor_clusters"] == sum(r["all_labor_complete_attested"] for r in rows)
        assert arm["clusters_exceeding_capped_labor_estimand"] == sum(
            r["actual_observed_cost_exceeds_cap"] for r in rows)
        assert arm["reference_counts"] == counts
        assert arm["registered_unit_logical_event_rate_range"] == (
            Fraction(counts["event"], units),
            Fraction(counts["event"] + counts["indeterminate"], units))
        assert not arm["unit_weighted_descriptives_are_primary_cluster_estimand"]
        for component in COMPONENTS:
            assert arm["observed_labor_by_component"][component] == sum(
                r["observed_labor_by_component"][component] for r in rows)
        for k, v in arm["adherence_counts"].items():
            assert v == sum(r["adherence_counts"].get(k, 0) for r in rows)


def verify_case(ctx, raw):
    result, obs = report(ctx, raw)
    plan = ctx[2]["payload"]
    p = decode_fractions(result["payload"])
    oracle = oracle_clusters(ctx, raw)
    assert p["eligible_clusters"] == len(oracle) == 5
    assert p["eligible_units"] == 8
    assert p["estimand"] == "equal_cluster_weighted_intention_to_treat"
    actual = {r["cluster_id"]: r for r in p["cluster_outcomes"]}
    for key, row in oracle.items():
        expected = dict(row, assignment_probability=frac(row["assignment_probability"]))
        assert actual[key] == expected, key
    assert_descriptives(oracle, p["arm_descriptive_results"])
    labor = assert_metric(plan, oracle, p["capped_labor_candidate_minus_control"],
                          "capped_labor_seconds_per_unit_range",
                          Fraction(plan["cost_cap_seconds_per_unit"]),
                          p["exploratory_sharp_null_labor"])
    risk = assert_metric(plan, oracle, p["residual_event_candidate_minus_control"],
                         "residual_event_rate_range", ONE, p["exploratory_sharp_null_risk"])
    margin = Fraction(plan["candidate_minus_control_event_margin_bp"], 10000)
    savings = -plan["minimum_seconds_saved_per_unit"]
    expected_risk = ("arithmetic_upper_bound_at_or_below_margin" if risk[1] <= margin
                     else "arithmetic_lower_bound_above_margin" if risk[0] > margin
                     else "insufficient_to_bound_at_margin")
    expected_labor = ("arithmetic_upper_bound_at_or_below_negative_minimum_savings" if labor[1] <= savings
                      else "arithmetic_lower_bound_above_negative_minimum_savings" if labor[0] > savings
                      else "insufficient_to_bound_minimum_savings")
    assert p["arithmetic_criteria"] == {
        "event_margin_status": expected_risk, "capped_labor_savings_status": expected_labor,
        "both_prespecified_arithmetic_criteria_met": risk[1] <= margin and labor[1] <= savings,
        "clinical_noninferiority_established": False,
        "actual_uncapped_workload_reduction_established": False,
        "clinical_deployment_authorized": False,
    }
    assert p["all_assigned_clusters_retained"] is True
    for flag in ("actual_policy_adherence_required_for_inclusion", "missing_outcomes_assumed_random",
                 "independent_uniform_block_randomization_assumption_verified",
                 "fixed_potential_outcomes_and_no_interference_verified",
                 "reference_validity_independently_verified", "observed_labor_sources_independently_verified",
                 "clinical_validation", "decision_grade", "deployment_authorized"):
        assert p[flag] is False
    assert inference.verify_report(*ctx, obs, obs["sha256"], result, result["sha256"])
    shuffled = copy.deepcopy(raw)
    for value in shuffled.values():
        if isinstance(value, list):
            value.reverse()
    assert report(ctx, shuffled) == (result, obs)
    return p


@pytest.mark.parametrize("cap", [10, 70, 1000])
@pytest.mark.parametrize("mode", ["complete", "all_missing", "mixed"])
def test_public_workload_report_against_unequal_cluster_oracle(cap, mode):
    ctx = context(unequal_spec(cap))
    for seed in range(12 if mode == "mixed" else 1):
        p = verify_case(ctx, mutate_observations(ctx, mode, seed))
        if mode == "all_missing":
            assert all(r["residual_event_rate_range"] == (ZERO, ONE)
                       for r in p["cluster_outcomes"])
            assert all(r["capped_labor_seconds_per_unit_range"] == (ZERO, cap)
                       for r in p["cluster_outcomes"])
            assert p["exploratory_sharp_null_risk"]["exact_two_sided_p_value"] is None
        if mode == "complete":
            assert p["exploratory_sharp_null_labor"]["assignments"] == 6
            assert p["exploratory_sharp_null_risk"]["assignments"] == 6


@pytest.mark.parametrize("mutation", ["wrong_output", "missing_status", "shared_missing",
                                      "duplicate_review", "wrong_allocation", "concordant_third"])
def test_unequal_cluster_trial_refuses_unbound_or_incomplete_roster(mutation):
    ctx = context(unequal_spec(100))
    raw = observed(ctx)
    if mutation == "wrong_output":
        raw["reference_reviews"][0]["policy_output_sha256"] = d("different-output")
    elif mutation == "missing_status":
        raw["unit_statuses"].pop()
    elif mutation == "shared_missing":
        raw["shared_statuses"].pop()
    elif mutation == "duplicate_review":
        raw["reference_reviews"].append(copy.deepcopy(raw["reference_reviews"][0]))
    elif mutation == "wrong_allocation":
        raw["reference_reviews"][0]["allocation_sha256"] = d("other-allocation")
    else:
        add_reference(raw, raw["unit_statuses"][0]["unit_id"], "event")
    with pytest.raises(audit.AuditError):
        measurement.freeze(*ctx, raw)


def test_forged_assigned_arm_and_denominator_do_not_replay():
    ctx = context(unequal_spec(100))
    result, obs = report(ctx, mutate_observations(ctx, "mixed", 7))
    for change in ("arm", "cluster_count", "unit_count", "reference", "clinical"):
        p = copy.deepcopy(result["payload"])
        if change == "arm":
            r = p["cluster_outcomes"][0]
            r["assigned_arm"] = "candidate" if r["assigned_arm"] == "control" else "control"
        elif change == "cluster_count":
            p["eligible_clusters"] -= 1
        elif change == "unit_count":
            p["eligible_units"] -= 1
        elif change == "reference":
            p["cluster_outcomes"][0]["reference_counts"]["indeterminate"] = 0
            p["cluster_outcomes"][0]["reference_counts"]["non_event"] += 1
        else:
            p["arithmetic_criteria"]["clinical_noninferiority_established"] = True
        forged = audit._seal(inference.SCHEMA, p)
        with pytest.raises(audit.AuditError, match="replay"):
            inference.verify_report(*ctx, obs, obs["sha256"], forged, forged["sha256"])
