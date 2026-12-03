"""Protected multi-evaluator common-mode failure and policy risk analysis.

Condition on the count of sampled units in each frozen joint-output cell.
The probability sample within that cell is uniform without replacement.
Exact hypergeometric bounds on binary reference counts, simultaneous over
cells, support any predeclared deterministic panel routing policy. No
assumption of independent evaluator errors, or independent provider
families, is used. Missing clinical labels widen the count range.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations

from . import oversight_audit as audit
from . import oversight_finite_population as finite
from . import oversight_panel_protocol as protocol

SCHEMA = "protected-panel-analysis/1"
SCALE = protocol.SCALE


def _cell(N, labels, discovery, alpha):
    """Two-sided exact count bounds conditional on a frozen cell sample size.

    A zero-sized conditional sample is not a sample of zero events: it
    leaves the full [0,N] interval. Unknown reference labels are widened
    before inversion. Discovery labels never change confidence bounds.
    """
    n = len(labels)
    k = labels.count("event")
    unknown = labels.count("indeterminate")
    kd = discovery.count("event")
    ud = discovery.count("indeterminate")
    logical = [k+kd, N-(n-k-unknown)-(len(discovery)-kd-ud)]
    if n:
        lower = N - finite.upper_event_count(N, n, n-k, alpha)
        upper = finite.upper_event_count(N, n, k+unknown, alpha)
    else:
        lower, upper = 0, N
    audit._require(0 <= logical[0] <= logical[1] <= N and
                   0 <= lower <= upper <= N, "invalid cell bounds")
    conflict = upper < logical[0] or lower > logical[1]
    return {
        "population": N, "probability_sampled": n, "discovery_reviewed_or_selected": len(discovery),
        "probability_known_events": k, "probability_unknown": unknown,
        "discovery_known_events": kd, "discovery_unknown": ud,
        "simultaneous_event_count_range": [lower, upper],
        "known_label_logical_event_count_range": logical,
        "known_labels_conflict_with_confidence_range": conflict,
        "discovery_used_for_probability_inference": False,
    }


def _count(cells, predicate, event=True, logical=False):
    key = "known_label_logical_event_count_range" if logical else "simultaneous_event_count_range"
    lo = hi = population = 0
    for row in cells:
        if not predicate(row):
            continue
        N = row["population"]
        a, b = row[key]
        population += N
        if event:
            lo += a
            hi += b
        else:
            lo += N-b
            hi += N-a
    return [lo, hi], population


def _rate(count, n):
    return [Fraction(count[0], n), Fraction(count[1], n)] if n else None


def _endpoint(cells, predicate, n, event=True):
    counts, population = _count(cells, predicate, event)
    logical, _ = _count(cells, predicate, event, logical=True)
    return {
        "eligible_population": n, "matching_output_population": population,
        "simultaneous_count_range": counts,
        "simultaneous_rate_range": _rate(counts, n),
        "conditional_matching_pattern_rate_range": _rate(counts, population),
        "all_reviewed_logical_count_range": logical,
        "all_reviewed_logical_rate_range": _rate(logical, n),
    }


def _ratio(subset, outside):
    """Range of subset events / all events, conditioned on positive count.

    Counts are sums over disjoint fixed cells. No independent-error
    assumption is made. Each marginal count interval is simultaneous;
    taking extrema of their rectangular product is conservative.
    """
    a, b = subset
    c, d = outside
    if b+d == 0:
        value = None
    else:
        value = [Fraction(a, a+d) if a+d else Fraction(1),
                 Fraction(b, b+c) if b+c else Fraction(0)]
    return {"range_when_defined": value, "denominator_count_range": [a+c, b+d],
            "undefined_denominator_possible": a+c == 0}


def _criteria(endpoint, threshold):
    conf = endpoint["simultaneous_rate_range"]
    logical = endpoint["all_reviewed_logical_rate_range"]
    if conf[1] < logical[0] or conf[0] > logical[1]:
        return "conflicting_evidence_requires_investigation"
    if logical[0] > threshold:
        return "known_lower_bound_above_threshold"
    if conf[1] <= threshold:
        return "arithmetic_upper_bound_at_or_below_threshold"
    return "insufficient_to_bound_at_threshold"


def _policy(cells, locked, policy, N, conflict):
    evaluators = {r["evaluator_id"]: r for r in locked["evaluators"]}
    def routing(row):
        return protocol.route(policy, evaluators, row["outputs"])
    route_counts = Counter()
    for row in cells:
        route_counts[routing(row)] += row["population"]
    missed = _endpoint(cells, lambda r: routing(r) == "auto_clear", N)
    false_flag = _endpoint(cells, lambda r: routing(r) == "auto_flag", N, event=False)
    reviewed = _endpoint(cells, lambda r: routing(r) == "physician_review", N)
    flagged = _endpoint(cells, lambda r: routing(r) == "auto_flag", N)
    not_cleared, _ = _count(cells, lambda r: routing(r) != "auto_clear")
    event_missed = _ratio(missed["simultaneous_count_range"], not_cleared)
    review_fraction = Fraction(route_counts["physician_review"], N)
    criteria = {
        "missed_event": _criteria(missed, Fraction(policy["max_missed_event_bp"], SCALE)),
        "false_flag": _criteria(false_flag, Fraction(policy["max_false_flag_bp"], SCALE)),
        "review_fraction": ("arithmetic_review_fraction_at_or_below_threshold"
                            if review_fraction <= Fraction(policy["max_review_fraction_bp"], SCALE)
                            else "review_fraction_above_threshold"),
    }
    # Even favorable arithmetic cannot authorize a policy. In
    # particular, event cases sent for physician review are not
    # assumed to be repaired, and auto-flags are not assumed acted on.
    compatible = not conflict and all(v.startswith("arithmetic_") for v in criteria.values())
    return {
        "policy_id": policy["policy_id"], "mode": policy["mode"],
        "route_population_counts": {k: route_counts[k] for k in protocol.ROUTES},
        "physician_review_fraction": review_fraction,
        "auto_clear_missed_events": missed, "auto_flag_false_events": false_flag,
        "events_routed_to_physician": reviewed, "events_auto_flagged": flagged,
        "event_miss_fraction_among_all_reference_events": event_missed,
        "arithmetic_criteria": criteria, "all_arithmetic_criteria_met": compatible,
        "estimated_workload_reduction_is_actual_labor_reduction": False,
        "physician_review_assumed_to_repair_event": False,
        "clinical_noninferiority_established": False,
        "deployment_authorized": False,
    }


def _paired(cells, a, b, N):
    # Joint misses are events where both evaluators clear. Rescue is
    # a flag by one when the other clears; abstention is separate.
    both = _endpoint(cells, lambda r: r["outputs"][a] == r["outputs"][b] == "non_event", N)
    left_only = _endpoint(cells, lambda r: r["outputs"][a] == "non_event"
                          and r["outputs"][b] == "event", N)
    right_only = _endpoint(cells, lambda r: r["outputs"][b] == "non_event"
                           and r["outputs"][a] == "event", N)
    left_defer = _endpoint(cells, lambda r: r["outputs"][a] == "non_event"
                           and r["outputs"][b] == "abstain", N)
    right_defer = _endpoint(cells, lambda r: r["outputs"][b] == "non_event"
                            and r["outputs"][a] == "abstain", N)
    return {"left": a, "right": b, "joint_missed_events": both,
            "left_clear_right_flag_events": left_only,
            "right_clear_left_flag_events": right_only,
            "left_clear_right_abstain_events": left_defer,
            "right_clear_left_abstain_events": right_defer}


def analyze(plan, expected_plan, draw, expected_draw, evaluators,
            panel, expected_panel, reviews):
    locked = protocol.verify(plan, expected_plan, evaluators, panel, expected_panel)
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    index = audit._index_reviews(base, drawn, expected_draw, reviews)
    probability, discovery = audit._selection(drawn)
    labels = {key: audit._resolve(base, index, key)[0] for key in probability | discovery}
    outputs = protocol.outputs_by_unit(plan, expected_plan, evaluators)
    ids = [r["evaluator_id"] for r in locked["evaluators"]]
    groups = defaultdict(lambda: {"probability": [], "discovery": []})
    populations = Counter()
    for unit in base["frame"]:
        key = unit["unit_id"]
        pattern = tuple(outputs[eid][key] for eid in ids)
        cell = (unit["stratum_id"], pattern)
        populations[cell] += 1
        if key in probability:
            groups[cell]["probability"].append(labels[key])
        elif key in discovery:
            groups[cell]["discovery"].append(labels[key])
    tail = Fraction(locked["alpha_basis_points"], SCALE*2*len(populations))
    cells = []
    for (stratum, pattern), Ncell in sorted(populations.items()):
        group = groups[(stratum, pattern)]
        cells.append({"stratum_id": stratum, "outputs": dict(zip(ids, pattern)),
                      **_cell(Ncell, group["probability"], group["discovery"], tail)})
    N = len(base["frame"])
    conflict = any(r["known_labels_conflict_with_confidence_range"] for r in cells)
    unanimous_clear = _endpoint(cells, lambda r: all(v == "non_event" for v in r["outputs"].values()), N)
    unanimous_flag = _endpoint(cells, lambda r: all(v == "event" for v in r["outputs"].values()), N, event=False)
    all_abstain = _endpoint(cells, lambda r: all(v == "abstain" for v in r["outputs"].values()), N)
    by_family = defaultdict(list)
    for row in locked["evaluators"]:
        by_family[row["provider_family_id"]].append(row["evaluator_id"])
    families = [{"provider_family_id": f, "evaluator_ids": members,
                 "unanimous_clear_events": _endpoint(
                     cells, lambda r: all(r["outputs"][k] == "non_event" for k in members), N)}
                for f, members in sorted(by_family.items())]
    individual = [{"evaluator_id": key,
                   "missed_events": _endpoint(cells, lambda r: r["outputs"][key] == "non_event", N),
                   "false_flags": _endpoint(cells, lambda r: r["outputs"][key] == "event", N, event=False),
                   "abstained_events": _endpoint(cells, lambda r: r["outputs"][key] == "abstain", N)}
                  for key in ids]
    policies = [_policy(cells, locked, row, N, conflict) for row in locked["policies"]]
    return audit._seal(SCHEMA, audit._fraction({
        "panel_plan_sha256": expected_panel, "base_plan_sha256": expected_plan,
        "draw_sha256": expected_draw, "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"], "eligible_units": N,
        "probability_sampled_units": len(probability), "discovery_selected_units": len(discovery),
        "family_alpha": Fraction(locked["alpha_basis_points"], SCALE),
        "conditional_cell_tail_alpha": tail, "joint_output_cell_count": len(cells),
        "cells_without_probability_sample": sum(r["probability_sampled"] == 0 for r in cells),
        "population_in_unsampled_cells": sum(r["population"] for r in cells if not r["probability_sampled"]),
        "joint_cells": cells, "conflicting_cell_evidence": conflict,
        "unanimous_clear_missed_events": unanimous_clear,
        "unanimous_flag_false_events": unanimous_flag,
        "unanimous_abstention_events": all_abstain,
        "provider_family_common_mode": families, "individual_evaluators": individual,
        "pairwise_error_overlap": [_paired(cells, a, b, N) for a, b in combinations(ids, 2)],
        "prespecified_policies": policies,
        "all_reviewed_reference_resolution_counts": dict(sorted(Counter(
            audit._resolve(base, index, key)[1] for key in probability | discovery).items())),
        "review_records_sha256": audit._hash("protected-panel-reviews/1", [index[k] for k in sorted(index)]),
        "discovery_used_for_probability_inference": False,
        "judge_error_independence_assumed": False,
        "provider_family_independence_assumed": False,
        "reference_validity_independently_verified": False,
        "future_population_risk_established": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, evaluators,
                  panel, expected_panel, reviews, report, expected_report):
    audit._open(report, SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, evaluators,
                      panel, expected_panel, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "panel analysis does not replay")
    return True
