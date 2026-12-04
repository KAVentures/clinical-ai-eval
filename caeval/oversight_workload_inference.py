"""Finite-frame cluster-randomized workload and residual-risk inference.

The estimands are mean cluster-average capped labor and residual binary
event risk over the fixed eligible cluster roster. Every assigned cluster
remains in its original arm, including crossover and missing outcomes.
The conservative randomization bounds require fixed potential outcomes,
no cross-cluster interference, and genuinely uniform independent
within-block randomization. They do not require independent patients
inside a cluster or normal approximations.
"""
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, product
from math import comb, isqrt

from . import oversight_audit as audit
from . import oversight_workload_protocol as protocol
from . import oversight_workload_measurement as measurement

SCHEMA = "protected-workload-trial-report/1"
MAX_ENUMERATIONS = 100000
MAX_ENUMERATION_WORK = 2000000
ROUNDING = 10 ** 9
METRICS = (
    "capped_labor_seconds_per_unit_range",
    "residual_event_rate_range",
)


def _sqrt_up(value):
    """Outward-round a nonnegative rational square root to a fixed grid."""
    audit._require(value >= 0, "negative variance bound")
    n, d = value.numerator * ROUNDING ** 2, value.denominator
    root = isqrt(n // d)
    if root * root * d < n:
        root += 1
    return Fraction(root, ROUNDING)


def _mean(values):
    return sum(values, Fraction(0)) / len(values)


def _difference_interval(treated, control, key):
    t = [_mean([r[key][i] for r in treated]) for i in (0, 1)]
    c = [_mean([r[key][i] for r in control]) for i in (0, 1)]
    return [t[0] - c[1], t[1] - c[0]]


def _block_variance_bound(n, m, span):
    """Bound variance of block difference in assigned cluster means.

    Neyman's exact randomization identity is
      Var(D) = S1^2/m + S0^2/(n-m) - Stau^2/n.
    Each finite population variance with divisor n-1 is at most
    n/(n-1) * span^2/4 by the bounded-variable variance inequality.
    Dropping the nonpositive treatment-effect variance term yields
    this conservative, distribution-free finite-population bound.
    """
    audit._require(0 < m < n and span > 0, "invalid block variance inputs")
    return Fraction(n, n - 1) * span ** 2 / 4 * (Fraction(1, m) + Fraction(1, n - m))


def _metric(rows, blocks, key, span, tail_alpha):
    """Simultaneous one-sided Cantelli intervals, rounded outward.

    The lower and upper possible observed estimators bracket the actual
    estimator pathwise, even under arbitrarily informative missingness.
    With a valid randomization variance bound V, Cantelli's inequality
    supplies each one-sided error probability <= tail_alpha at radius
    sqrt(V*(1-alpha)/alpha). Four tails (two outcomes) share one frozen
    family alpha budget. We also intersect with deterministic full-frame
    potential-outcome bounds based only on observed assigned outcomes.
    """
    by_block = defaultdict(list)
    for row in rows:
        by_block[row["block_id"]].append(row)
    N = len(rows)
    point = [Fraction(0), Fraction(0)]
    variance = Fraction(0)
    logical = [Fraction(0), Fraction(0)]
    details = []
    for block in blocks:
        group = by_block[block["block_id"]]
        n, m = block["eligible_clusters"], block["candidate_clusters"]
        t = [r for r in group if r["assigned_arm"] == "candidate"]
        c = [r for r in group if r["assigned_arm"] == "control"]
        audit._require(len(group) == n and len(t) == m and len(c) == n-m,
                       "block allocation differs from plan")
        w = Fraction(n, N)
        diff = _difference_interval(t, c, key)
        var = _block_variance_bound(n, m, span)
        variance += w*w*var
        for i in (0, 1):
            point[i] += w*diff[i]
        # Observed assigned outcomes constrain their own cluster's
        # counterfactual contrast; the unobserved potential outcome
        # can range anywhere in [0,span]. These are deterministic
        # bounds, not estimates of counterfactual observations.
        block_lo = sum((r[key][0] - span for r in t), Fraction(0))
        block_lo -= sum((r[key][1] for r in c), Fraction(0))
        block_hi = sum((r[key][1] for r in t), Fraction(0))
        block_hi += sum((span-r[key][0] for r in c), Fraction(0))
        logical[0] += block_lo/N
        logical[1] += block_hi/N
        details.append({
            "block_id": block["block_id"], "eligible_clusters": n,
            "candidate_clusters": m, "control_clusters": n-m,
            "cluster_population_weight": w,
            "observed_difference_estimator_range": diff,
            "variance_upper_bound": var,
        })
    radius = _sqrt_up(variance * (1-tail_alpha) / tail_alpha)
    raw = [max(-span, point[0]-radius), min(span, point[1]+radius)]
    final = [max(raw[0], logical[0]), min(raw[1], logical[1])]
    audit._require(final[0] <= final[1], "inconsistent randomization bounds")
    return {
        "candidate_minus_control_estimator_range": point,
        "randomization_variance_upper_bound": variance,
        "cantelli_radius_rounded_outward": radius,
        "one_sided_tail_alpha": tail_alpha,
        "randomization_interval": raw,
        "deterministic_potential_outcome_range": logical,
        "simultaneous_interval_intersected_with_logical_range": final,
        "block_details": details,
    }


def _permutation_stat(blocks, chosen, values):
    n_total = sum(len(members) for members, _ in blocks)
    stat = Fraction(0)
    for (members, m), treated in zip(blocks, chosen):
        t = set(treated)
        a = _mean([values[key] for key in members if key in t])
        b = _mean([values[key] for key in members if key not in t])
        stat += Fraction(len(members), n_total) * (a-b)
    return stat


def _sharp_null_test(rows, blocks, key):
    """Exact two-sided Fisher test only for complete observed outcomes.

    The sharp null says each cluster's outcome would be identical under
    either policy. It is not the null of zero average effect, a
    noninferiority test, or evidence of equivalent clinical performance.
    This separate exploratory calculation is not included in the four
    primary confidence tails or used in the margin assessment.
    """
    if any(r[key][0] != r[key][1] for r in rows):
        return {"status": "not_assessable_incomplete_outcomes",
                "exact_two_sided_p_value": None, "assignments": None}
    roster = []
    chosen = []
    values = {r["cluster_id"]: r[key][0] for r in rows}
    by_block = defaultdict(list)
    for row in rows:
        by_block[row["block_id"]].append(row)
    count = 1
    for block in blocks:
        group = by_block[block["block_id"]]
        ids = sorted(r["cluster_id"] for r in group)
        m = block["candidate_clusters"]
        roster.append((ids, m))
        chosen.append(tuple(r["cluster_id"] for r in group
                            if r["assigned_arm"] == "candidate"))
        count *= comb(len(ids), m)
    if count > MAX_ENUMERATIONS or count * len(rows) > MAX_ENUMERATION_WORK:
        return {"status": "not_assessable_enumeration_limit",
                "exact_two_sided_p_value": None, "assignments": count}
    observed = _permutation_stat(roster, chosen, values)
    extreme = 0
    for assignment in product(*(combinations(ids, m) for ids, m in roster)):
        value = _permutation_stat(roster, assignment, values)
        extreme += abs(value) >= abs(observed)
    return {"status": "exploratory_sharp_null_test", "assignments": count,
            "observed_statistic": observed, "extreme_assignments": extreme,
            "exact_two_sided_p_value": Fraction(extreme, count),
            "average_effect_noninferiority_test": False,
            "included_in_primary_multiplicity_family": False}


def _arm(rows, arm):
    group = [r for r in rows if r["assigned_arm"] == arm]
    units = sum(r["eligible_units"] for r in group)
    observed = sum(r["observed_labor_seconds"] for r in group)
    by_component = {k: sum(r["observed_labor_by_component"][k] for r in group)
                    for k in protocol.COMPONENTS}
    refs = {k: sum(r["reference_counts"][k] for r in group) for k in sorted(audit.LABELS)}
    return {
        "assigned_arm": arm, "assigned_clusters": len(group), "eligible_units": units,
        "complete_attested_labor_clusters": sum(r["all_labor_complete_attested"] for r in group),
        "clusters_exceeding_capped_labor_estimand": sum(
            r["actual_observed_cost_exceeds_cap"] for r in group),
        "observed_uncapped_labor_seconds": observed,
        "observed_uncapped_labor_seconds_per_eligible_unit": Fraction(observed, units),
        "observed_labor_by_component": by_component,
        "observed_shared_labor_seconds": sum(r["observed_shared_labor_seconds"] for r in group),
        "reference_counts": refs,
        "adherence_counts": {k: sum(r["adherence_counts"].get(k, 0) for r in group)
                             for k in sorted(measurement.ADHERENCE)},
        "registered_unit_logical_event_rate_range": [
            Fraction(refs["event"], units),
            Fraction(refs["event"]+refs["indeterminate"], units)],
        "unit_weighted_descriptives_are_primary_cluster_estimand": False,
    }


def _criteria(risk, labor, risk_margin, minimum_savings):
    risk_bound = risk["simultaneous_interval_intersected_with_logical_range"]
    labor_bound = labor["simultaneous_interval_intersected_with_logical_range"]
    risk_status = ("arithmetic_upper_bound_at_or_below_margin" if risk_bound[1] <= risk_margin
                   else "arithmetic_lower_bound_above_margin" if risk_bound[0] > risk_margin
                   else "insufficient_to_bound_at_margin")
    labor_status = ("arithmetic_upper_bound_at_or_below_negative_minimum_savings"
                    if labor_bound[1] <= -minimum_savings
                    else "arithmetic_lower_bound_above_negative_minimum_savings"
                    if labor_bound[0] > -minimum_savings
                    else "insufficient_to_bound_minimum_savings")
    both = (risk_status == "arithmetic_upper_bound_at_or_below_margin" and
            labor_status == "arithmetic_upper_bound_at_or_below_negative_minimum_savings")
    return {
        "event_margin_status": risk_status, "capped_labor_savings_status": labor_status,
        "both_prespecified_arithmetic_criteria_met": both,
        "clinical_noninferiority_established": False,
        "actual_uncapped_workload_reduction_established": False,
        "clinical_deployment_authorized": False,
    }


def analyze(base_plan, expected_base, plan, expected_plan, allocation,
            expected_allocation, observations, expected_observations):
    p, a = protocol.verify_allocation(base_plan, expected_base, plan, expected_plan,
                                      allocation, expected_allocation)
    observed = measurement.verify(base_plan, expected_base, plan, expected_plan,
                                  allocation, expected_allocation, observations,
                                  expected_observations)
    rows = measurement.project(p, a, observed)
    tail = Fraction(p["family_alpha_bp"], 10000*4)
    labor = _metric(rows, p["blocks"], METRICS[0], Fraction(p["cost_cap_seconds_per_unit"]), tail)
    risk = _metric(rows, p["blocks"], METRICS[1], Fraction(1), tail)
    margin = Fraction(p["candidate_minus_control_event_margin_bp"], 10000)
    savings = p["minimum_seconds_saved_per_unit"]
    return audit._seal(SCHEMA, audit._fraction({
        "trial_plan_sha256": expected_plan, "allocation_sha256": expected_allocation,
        "observations_sha256": expected_observations,
        "base_plan_sha256": expected_base, "endpoint_id": p["endpoint_id"],
        "eligible_clusters": len(rows), "eligible_units": len(p["units"]),
        "estimand": "equal_cluster_weighted_intention_to_treat",
        "cluster_outcomes": rows, "arm_descriptive_results": [_arm(rows, arm) for arm in protocol.ARMS],
        "family_alpha": Fraction(p["family_alpha_bp"], 10000),
        "per_tail_alpha": tail,
        "capped_labor_candidate_minus_control": labor,
        "residual_event_candidate_minus_control": risk,
        "prespecified_residual_event_margin": margin,
        "prespecified_minimum_capped_seconds_saved": savings,
        "arithmetic_criteria": _criteria(risk, labor, margin, savings),
        "exploratory_sharp_null_labor": _sharp_null_test(rows, p["blocks"], METRICS[0]),
        "exploratory_sharp_null_risk": _sharp_null_test(rows, p["blocks"], METRICS[1]),
        "cost_cap_is_estimand_not_actual_cost_upper_bound": True,
        "all_assigned_clusters_retained": True,
        "actual_policy_adherence_required_for_inclusion": False,
        "missing_outcomes_assumed_random": False,
        "independent_uniform_block_randomization_assumption_verified": False,
        "fixed_potential_outcomes_and_no_interference_verified": False,
        "reference_validity_independently_verified": False,
        "observed_labor_sources_independently_verified": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(base_plan, expected_base, plan, expected_plan, allocation,
                  expected_allocation, observations, expected_observations,
                  report, expected_report):
    audit._open(report, SCHEMA, expected_report)
    rebuilt = analyze(base_plan, expected_base, plan, expected_plan, allocation,
                      expected_allocation, observations, expected_observations)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "workload trial report does not replay")
    return True
