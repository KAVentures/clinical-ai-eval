"""Declared-group routing diagnostics on the existing retained cohort.

A group is a frozen operator-declared unit of dependence, not necessarily
an independent patient or encounter. These are descriptive logical
completion bounds for citation/coverage reference labels. They are not
confidence intervals, clinical outcomes, or estimates of patient risk.

For paired policies, the same unknown task label is completed once and
shared between the policies. An OR-state dynamic program retains the
exact attainable pair of group-level events on the known task roster.
Unavailable response plans introduce separate unknown-roster outer
bounds; they are not fabricated as zero-task observations.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_paired as paired
from . import citation_screening_policy as routing
from . import citation_research_separation as separation
from . import citation_protected_retained_cohort as protected

REPORT = "citation-retained-group-routing-diagnostics/1"
PROTECTED_REPORT = "citation-protected-group-routing-diagnostics/1"
DOMAINS = (*ev.DOMAINS, "combined")
EVENTS = ("adverse_no_review", "adverse_defer", "nonadverse_review")
MAX_GROUPS = cohort.MAX_UNITS
# Each state is the two-bit OR of all event indicators: bit 0 first
# policy, bit 1 second policy. A set of states is itself a four-bit mask.
INITIAL = 1
ALL_STATES = 15


def _event(event):
    qual.require(event in EVENTS, "unknown group routing endpoint")
    return {"adverse_no_review": ("adverse", "no_review"),
            "adverse_defer": ("adverse", "defer"),
            "nonadverse_review": ("nonadverse", "review")}[event]


def _advance(mask, reference, first_route, second_route, event):
    """Exact attainable OR states under a single shared binary completion."""
    qual.integer(mask, 1, ALL_STATES)
    qual.require(reference in ev.REFERENCES and first_route in routing.ROUTES and
                 second_route in routing.ROUTES, "invalid group reference or route")
    target, route = _event(event)
    bits = int(first_route == route) | (int(second_route == route) << 1)
    if reference == target:
        options = (bits,)
    elif reference == "unknown":
        options = (0, bits)
    else:
        options = (0,)
    result = 0
    for state in range(4):
        if mask & (1 << state):
            for option in options:
                result |= 1 << (state | option)
    return result


def _combine(first, second):
    """OR-convolve independent sets of attainable states."""
    qual.integer(first, 1, ALL_STATES)
    qual.integer(second, 1, ALL_STATES)
    result = 0
    for a in range(4):
        if first & (1 << a):
            for b in range(4):
                if second & (1 << b):
                    result |= 1 << (a | b)
    return result


def _outer(mask, unknown_roster):
    """Conservative outer set, not a sharp completion of absent tasks.

    An unknown roster can only add to an OR event already established by
    known tasks. It may add either event, both, or neither. No assertion
    is made that every added state is attainable under the actual policy.
    """
    qual.require(type(unknown_roster) is bool, "invalid unknown roster flag")
    return _combine(mask, ALL_STATES) if unknown_roster else mask


def _states(mask):
    qual.integer(mask, 1, ALL_STATES)
    return tuple(s for s in range(4) if mask & (1 << s))


def _event_bounds(mask, bit):
    states = _states(mask)
    values = [int(bool(s & bit)) for s in states]
    return min(values), max(values)


def _contrast_bounds(mask):
    states = _states(mask)
    values = [int(bool(s & 2)) - int(bool(s & 1)) for s in states]
    return min(values), max(values)


def _range(low, high, n):
    qual.integer(n, 0, MAX_GROUPS)
    qual.require(type(low) is int and type(high) is int and -n <= low <= high <= n,
                 "invalid group-level count bounds")
    return {"lower_count": low, "upper_count": high,
            "lower_fraction_of_planned_groups": ev._fraction(low, n),
            "upper_fraction_of_planned_groups": ev._fraction(high, n)}


def _group():
    return {"planned_cells": 0, "known_cells": 0,
            "task_counts": Counter(), "routes": {},
            "single": {}, "pairs": {}}


def _key_domain(domain):
    return (domain, "combined")


def _add_cell(group, plan, outputs, cd, ref, models, policies):
    tasks = [ev._task_key(t) for t in cd["payload"]["tasks"]]
    references = ev._reference(ref)
    qual.require(set(tasks) == set(references), "group reference task roster differs")
    predictions = paired._predictions(plan, plan["sha256"], cd, cd["sha256"],
                                      outputs, tasks, models)
    ids = sorted(policies)
    pairs = list(combinations(ids, 2))
    group["known_cells"] += 1
    for key in tasks:
        reference = references[key]
        routes = {ident: routing._route(policies[ident],
                  [predictions[e][key] for e in policies[ident]["evaluators"]])
                  for ident in ids}
        for domain in _key_domain(key[0]):
            group["task_counts"][domain] += 1
            for ident in ids:
                route = routes[ident]
                group["routes"].setdefault((domain, ident), Counter())[route] += 1
                for event in EVENTS:
                    idx = domain, ident, event
                    old = group["single"].get(idx, INITIAL)
                    group["single"][idx] = _advance(old, reference, route, route, event)
            for first, second in pairs:
                for event in EVENTS:
                    idx = domain, first, second, event
                    old = group["pairs"].get(idx, INITIAL)
                    group["pairs"][idx] = _advance(
                        old, reference, routes[first], routes[second], event)


def _groups(locked, data, models, policies, units, evidence, included=None):
    """Join original reference proofs to exact locked task rosters."""
    refs = {cohort._key(row): row for row in evidence}
    qual.require(set(refs) <= set(data), "reference has no pre-reference retained plan")
    groups = {}
    for cell in locked["payload"]["cells"]:
        key = cohort._key(cell)
        if included is not None and key not in included:
            continue
        group_id = units[key[0]]["group_id"]
        group = groups.setdefault((key[1], group_id), _group())
        group["planned_cells"] += 1
        if key in data:
            plan, outputs, cd, _ = data[key]
            proof = refs.get(key)
            _, reference, _ = retained._reference(proof, plan)
            _add_cell(group, plan, outputs, cd, reference, models, policies)
    for group in groups.values():
        qual.require(0 <= group["known_cells"] <= group["planned_cells"],
                     "group response denominator differs")
        qual.require(group["task_counts"]["combined"] ==
                     sum(group["task_counts"][d] for d in ev.DOMAINS),
                     "group task domain counts differ")
    return groups


def _single_view(groups, domain, ident, event):
    lower = upper = outer_low = outer_high = 0
    uncertain_reference = unknown_roster = 0
    known_positive = known_negative_complete = 0
    for group in groups:
        missing = group["known_cells"] != group["planned_cells"]
        mask = group["single"].get((domain, ident, event), INITIAL)
        lo, hi = _event_bounds(mask, 1)
        full_lo, full_hi = _event_bounds(_outer(mask, missing), 1)
        lower += lo
        upper += hi
        outer_low += full_lo
        outer_high += full_hi
        uncertain_reference += lo != hi
        unknown_roster += missing
        known_positive += lo == 1
        known_negative_complete += hi == 0 and not missing
    n = len(groups)
    return {
        "event": event, "groups_with_event_established_on_known_tasks": known_positive,
        "groups_with_event_excluded_on_complete_task_rosters": known_negative_complete,
        "groups_with_uncertain_event_on_known_tasks": uncertain_reference,
        "groups_with_unknown_response_task_roster": unknown_roster,
        "known_task_roster_logical_range": _range(lower, upper, n),
        "all_planned_group_conservative_outer_range": _range(outer_low, outer_high, n),
    }


def _route_view(groups, domain, ident):
    total = Counter()
    groups_with_route = Counter()
    groups_with_unknown = 0
    for group in groups:
        counts = group["routes"].get((domain, ident), Counter())
        qual.require(sum(counts.values()) == group["task_counts"][domain],
                     "group route task denominator differs")
        total.update(counts)
        for route in routing.ROUTES:
            groups_with_route[route] += counts[route] > 0
        groups_with_unknown += group["known_cells"] != group["planned_cells"]
    return {
        "known_task_route_counts": {r: total[r] for r in routing.ROUTES},
        "groups_with_at_least_one_known_task_routed": {r: groups_with_route[r] for r in routing.ROUTES},
        "groups_with_unknown_response_task_roster": groups_with_unknown,
        "actual_clinician_minutes_measured": False,
    }


def _distribution(counter):
    return [{"attainable_event_pairs": [
                {"first": bool(s & 1), "second": bool(s & 2)} for s in _states(mask)],
             "group_count": count} for mask, count in sorted(counter.items())]


def _pair_view(groups, domain, first, second, event):
    lower = upper = outer_low = outer_high = 0
    masks = Counter()
    outer_masks = Counter()
    for group in groups:
        mask = group["pairs"].get((domain, first, second, event), INITIAL)
        # Exact within-group completion preserves the shared unknown label
        # across both policy decisions. Group contrasts are additive.
        low, high = _contrast_bounds(mask)
        full = _outer(mask, group["known_cells"] != group["planned_cells"])
        full_low, full_high = _contrast_bounds(full)
        lower += low
        upper += high
        outer_low += full_low
        outer_high += full_high
        masks[mask] += 1
        outer_masks[full] += 1
    n = len(groups)

    return {
        "event": event,
        "known_task_roster_second_minus_first": _range(lower, upper, n),
        "all_planned_group_second_minus_first_outer_range": _range(outer_low, outer_high, n),
        "known_task_roster_state_distribution": _distribution(masks),
        "all_planned_group_outer_state_distribution": _distribution(outer_masks),
        "direction_is_not_policy_ranking": True,
    }


def _summary(groups, policies):
    n = len(groups)
    qual.integer(n, 0, MAX_GROUPS)
    ids = sorted(policies)
    return {
        "planned_declared_group_count": n,
        "planned_response_cell_count": sum(g["planned_cells"] for g in groups),
        "response_cells_with_known_task_roster": sum(g["known_cells"] for g in groups),
        "groups_with_complete_response_task_rosters": sum(
            g["known_cells"] == g["planned_cells"] for g in groups),
        "groups_with_no_known_response_task_roster": sum(g["known_cells"] == 0 for g in groups),
        "domains": {
            domain: {
                "known_task_count": sum(g["task_counts"][domain] for g in groups),
                "policy_results": [
                    {"policy_id": ident, **_route_view(groups, domain, ident),
                     "events": [_single_view(groups, domain, ident, event) for event in EVENTS]}
                    for ident in ids],
                "paired_policy_results": [
                    {"first_policy": first, "second_policy": second,
                     "events": [_pair_view(groups, domain, first, second, event) for event in EVENTS]}
                    for first, second in combinations(ids, 2)],
            } for domain in DOMAINS},
    }


def _views(groups, arms, policies):
    # A group can occur in multiple arms; do not aggregate those copies as
    # if they were distinct groups. Each target arm has its own denominator.
    return [{"arm_id": arm, **_summary([g for (a, _), g in groups.items() if a == arm], policies)}
            for arm in sorted(arms)]



def _matched_arm_mask(first, second, domain, ident, event, include_missing):
    """Match the same declared group across different response arms.

    Unlike a within-response policy comparison, references for different
    arms describe different responses. Their unknown labels are not tied
    together merely because the same clinical group generated both.
    Cartesian completion is exact under unrestricted arm-specific
    binary labels; no causal or clinical equivalence assumption is made.
    """
    def possibilities(group):
        mask = group["single"].get((domain, ident, event), INITIAL)
        if include_missing:
            mask = _outer(mask, group["known_cells"] != group["planned_cells"])
        return {int(bool(state & 1)) for state in _states(mask)}
    result = 0
    for a in possibilities(first):
        for b in possibilities(second):
            result |= 1 << (a | (b << 1))
    return result


def _matched_arm_event(first, second, domain, ident, event):
    """Bounds for paired declared groups, keeping missing response cells."""
    qual.require(set(first) == set(second), "matched arm group rosters differ")
    low = high = outer_low = outer_high = 0
    complete_pair = no_known_pair = 0
    known_masks = Counter()
    outer_masks = Counter()
    for group_id in sorted(first):
        a, b = first[group_id], second[group_id]
        qual.require(a["planned_cells"] == b["planned_cells"],
                     "matched arm group response rosters differ")
        complete_pair += (a["known_cells"] == a["planned_cells"] and
                          b["known_cells"] == b["planned_cells"])
        no_known_pair += a["known_cells"] == b["known_cells"] == 0
        mask = _matched_arm_mask(a, b, domain, ident, event, False)
        outer = _matched_arm_mask(a, b, domain, ident, event, True)
        l, h = _contrast_bounds(mask)
        ol, oh = _contrast_bounds(outer)
        low += l
        high += h
        outer_low += ol
        outer_high += oh
        known_masks[mask] += 1
        outer_masks[outer] += 1
    n = len(first)
    return {
        "event": event, "planned_matched_group_count": n,
        "matched_groups_with_complete_both_arm_task_rosters": complete_pair,
        "matched_groups_with_no_known_task_roster_in_either_arm": no_known_pair,
        "known_task_roster_second_minus_first": _range(low, high, n),
        "all_planned_group_second_minus_first_outer_range": _range(outer_low, outer_high, n),
        "known_task_roster_state_distribution": _distribution(known_masks),
        "all_planned_group_outer_state_distribution": _distribution(outer_masks),
        "shared_reference_labels_assumed_across_arms": False,
        "direction_is_not_model_ranking": True,
    }


def _matched_arm_views(groups, arms, policies):
    indexed = {arm: {group: value for (a, group), value in groups.items() if a == arm}
               for arm in arms}
    results = []
    for first, second in combinations(sorted(arms), 2):
        a, b = indexed[first], indexed[second]
        qual.require(set(a) == set(b), "matched arm group rosters differ")
        results.append({
            "first_arm": first, "second_arm": second,
            "planned_matched_group_count": len(a),
            "domains": {
                domain: [{
                    "policy_id": ident,
                    "events": [_matched_arm_event(a, b, domain, ident, event) for event in EVENTS],
                } for ident in sorted(policies)] for domain in DOMAINS
            },
            "causal_comparison_established": False,
        })
    return results


def _limitations():
    return [
        "Declared groups are operator metadata, not necessarily independent encounters.",
        "Events mean at least one task meeting a citation/coverage reference and routing condition.",
        "Known-roster ranges are sharp under unrestricted shared binary label completion, not statistical intervals.",
        "Unknown response task rosters use conservative outer sets; those states need not all be attainable.",
        "The same group in two target arms is not pooled as two independent observations.",
        "Matched arm contrasts use distinct arm-specific response labels, not a shared reference.",
        "No reviewed task is assumed repaired, and no routing event is equated to patient harm.",
    ]


def _authority():
    return {"group_independence_verified": False, "actual_clinician_time_measured": False,
            "actual_review_effectiveness_measured": False, "clinical_outcomes_measured": False,
            "population_inference": False, "policy_selected": False, "clinical_validation": False,
            "decision_grade": False, "deployment_authorized": False}


def report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin,
           evidence, retained_report, retained_report_pin):
    """Replay the original retained report before deriving group diagnostics."""
    base = retained.verify(cohort_design, cohort_pin, inventory, inventory_pin,
                           evaluator_design, evaluator_pin, design, design_pin, plans,
                           attempt_sets, lock_receipt, lock_pin, evidence,
                           retained_report, retained_report_pin)
    locked, data, models, policies, arms, units = retained._replay_stage(
        cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
        evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin)
    groups = _groups(locked, data, models, policies, units, evidence)
    views = _views(groups, arms, policies)
    qual.require(sum(v["planned_response_cell_count"] for v in views) ==
                 base["payload"]["overall"]["planned_response_count"],
                 "group diagnostics differ from original response denominator")
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "retained_design_sha256": design_pin, "pre_reference_artifact_lock_sha256": lock_pin,
        "retained_report_sha256": retained_report_pin,
        "declared_group_count": len({u["group_id"] for u in units.values()}),
        "by_target_arm": views, "target_arms_pooled": False,
        "matched_target_arm_diagnostics": _matched_arm_views(groups, arms, policies),
        **_authority(), "limitations": _limitations(),
    })


def verify(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin,
           evidence, retained_report, retained_report_pin, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                     evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin,
                     evidence, retained_report, retained_report_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "group routing diagnostics do not replay")
    return rebuilt


def protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, evidence, access, attestations, as_of,
                     separation_receipt, separation_pin, protected_receipt, protected_pin):
    """Replay the original protected report and preserve partition boundaries."""
    common = (cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
              evaluator_design, evaluator_pin, policy_design, policy_pin,
              retained_design, retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    base = protected.verify(*common, evidence, access, attestations, as_of,
                            separation_receipt, separation_pin, protected_receipt, protected_pin)
    _, replayed, split_units = protected._replay(*common)
    locked, data, models, policies, arms, units = replayed
    views = []
    for partition in sorted(separation.PROTECTED):
        included = {cohort._key(row) for row in locked["payload"]["cells"]
                    if split_units[row["unit_id"]]["partition"] == partition}
        relevant = [row for row in evidence if cohort._key(row) in included]
        groups = _groups(locked, data, models, policies, units, relevant, included)
        views.append({"partition": partition, "by_target_arm": _views(groups, arms, policies),
                      "matched_target_arm_diagnostics": _matched_arm_views(groups, arms, policies)})
    qual.require(sum(v["planned_response_cell_count"] for p in views for v in p["by_target_arm"]) ==
                 base["payload"]["protected_planned_cell_count"],
                 "group diagnostics differ from protected response denominator")
    return qual.seal(PROTECTED_REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "split_design_sha256": split_pin, "protected_retained_design_sha256": design_pin,
        "pre_reference_artifact_lock_sha256": lock_pin, "protected_report_sha256": protected_pin,
        "separation_report_sha256": separation_pin,
        "declared_split_metadata_checks_clear": base["payload"]["declared_split_metadata_checks_clear"],
        "diagnostic_only_due_to_detected_or_unknown_split_metadata":
            base["payload"]["diagnostic_only_due_to_detected_or_unknown_split_metadata"],
        "nonprotected_cells_excluded": base["payload"]["nonprotected_cells_excluded"],
        "by_partition": views, "qualification_and_external_pooled": False,
        "target_arms_pooled": False, **_authority(), "limitations": _limitations(),
    })


def verify_protected(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, evidence, access, attestations, as_of,
                     separation_receipt, separation_pin, protected_receipt, protected_pin,
                     receipt, receipt_pin):
    qual.open_envelope(receipt, PROTECTED_REPORT, receipt_pin)
    rebuilt = protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                               evaluator_design, evaluator_pin, policy_design, policy_pin,
                               retained_design, retained_pin, design, design_pin, plans, attempts,
                               lock_receipt, lock_pin, evidence, access, attestations, as_of,
                               separation_receipt, separation_pin, protected_receipt, protected_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "protected group routing diagnostics do not replay")
    return rebuilt
