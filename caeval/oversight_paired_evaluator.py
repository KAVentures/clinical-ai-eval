"""Paired finite-frame evaluator comparison with shared protected references.

A comparison binds two complete frozen screening rosters and prespecified
margins before reference exposure. It reports paired changes in event and
non-event errors, not independent-sample comparisons. Exact simultaneous
count intervals cover every joint screening cell within each stratum,
conditional on a valid protected draw and correct clinical reference labels.
No automatic promotion, clinical qualification or deployment authority.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product

from . import oversight_audit as audit
from . import oversight_evaluator_qualification as qualification

PLAN_SCHEMA = "protected-paired-evaluator-plan/1"
REPORT_SCHEMA = "protected-paired-evaluator-report/1"
CATEGORIES = qualification.CATEGORIES
PAIRS = tuple(product(CATEGORIES, repeat=2))
# Maximum excess candidate-minus-baseline rate, per eligible unit.
# All three endpoints are defined explicitly; a reduction in one cannot
# compensate for an unfavorable change in another.
ENDPOINTS = ("missed_event", "false_event_flag", "event_abstention")


def freeze(plan, expected_plan, baseline, expected_baseline,
           candidate, expected_candidate, settings):
    """Lock a pair, direction, and margins without looking at reference labels."""
    spec = audit.verify_plan(plan, expected_plan)
    left = qualification._verify_predictions(
        plan, expected_plan, baseline, expected_baseline)
    right = qualification._verify_predictions(
        plan, expected_plan, candidate, expected_candidate)
    audit._require(left["evaluator_sha256"] != right["evaluator_sha256"],
                   "paired evaluators must have distinct version identities")
    audit._fields(settings, ("comparison_id", "margin_basis_points"),
                  "invalid paired comparison settings")
    margins = audit._fields(settings["margin_basis_points"], ENDPOINTS,
                            "all paired endpoints require explicit margins")
    margins = {name: audit._integer(margins[name], 0, 10_000)
               for name in ENDPOINTS}
    return audit._seal(PLAN_SCHEMA, {
        "audit_plan_sha256": expected_plan,
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "comparison_id": audit._token(settings["comparison_id"]),
        "baseline_predictions_sha256": expected_baseline,
        "candidate_predictions_sha256": expected_candidate,
        "baseline_evaluator_sha256": left["evaluator_sha256"],
        "candidate_evaluator_sha256": right["evaluator_sha256"],
        "margin_basis_points": margins,
        "alpha_basis_points": spec["alpha_basis_points"],
        "decision_grade": False,
    })


def _verify(plan, expected_plan, baseline, expected_baseline,
            candidate, expected_candidate, comparison, expected_comparison):
    payload = audit._open(comparison, PLAN_SCHEMA, expected_comparison)
    audit._fields(payload, ("audit_plan_sha256", "scope_sha256", "endpoint_id",
                            "comparison_id", "baseline_predictions_sha256",
                            "candidate_predictions_sha256",
                            "baseline_evaluator_sha256",
                            "candidate_evaluator_sha256", "margin_basis_points",
                            "alpha_basis_points", "decision_grade"),
                  "invalid paired comparison receipt")
    rebuilt = freeze(plan, expected_plan, baseline, expected_baseline,
                     candidate, expected_candidate, {
                         "comparison_id": payload["comparison_id"],
                         "margin_basis_points": payload["margin_basis_points"]})
    audit._require(audit._canonical(rebuilt) == audit._canonical(comparison),
                   "paired comparison plan does not replay")
    return payload


def _cell(frame, sample, discovery, outputs, labels, pair, alpha):
    """Bound the joint true-event indicator in one complete output pair cell."""
    N, n = len(frame), len(sample)
    population = sum(outputs[key] == pair for key in frame)
    sampled = [key for key in sample if outputs[key] == pair]
    discovered = [key for key in discovery if outputs[key] == pair]
    counts = Counter(labels[key] for key in sampled)
    found = Counter(labels[key] for key in discovered)
    k = counts["event"]
    unknown = counts["indeterminate"]
    non_event = counts["non_event"]
    lower, upper = qualification._bounds(N, n, k, unknown, population, alpha)
    upper = min(upper, population - non_event)
    consistent = 0 <= lower <= upper <= population
    # Discovery observations cannot narrow the statistical interval;
    # explicitly flag if independently known labels contradict it.
    conflict = (not consistent or
                k + found["event"] > upper or
                non_event + found["non_event"] > population - lower)
    return {
        "baseline_output": pair[0],
        "candidate_output": pair[1],
        "population": population,
        "sampled": len(sampled),
        "sampled_reference_events": k,
        "sampled_reference_non_events": non_event,
        "sampled_reference_unknown": unknown,
        "discovery_reference_events": found["event"],
        "discovery_reference_non_events": found["non_event"],
        "discovery_reference_unknown": found["indeterminate"],
        "true_event_count_range": [lower, upper] if consistent else None,
        "true_non_event_count_range": [population - upper, population - lower]
        if consistent else None,
        "conflicting_known_labels": conflict,
    }


def _indicator(endpoint, output):
    if endpoint == "missed_event":
        return int(output == "non_event"), "true_event_count_range"
    if endpoint == "false_event_flag":
        return int(output == "event"), "true_non_event_count_range"
    if endpoint == "event_abstention":
        return int(output == "abstain"), "true_event_count_range"
    raise audit.AuditError("unknown paired endpoint")


def _add(target, interval, coefficient=1):
    if coefficient == 0:
        return
    if coefficient == 1:
        target[0] += interval[0]
        target[1] += interval[1]
    elif coefficient == -1:
        target[0] -= interval[1]
        target[1] -= interval[0]
    else:
        raise ArithmeticError("unexpected paired coefficient")


def _endpoint(cells, endpoint, N, margin):
    """Use cancellation for common decisions, unlike subtracting marginal CIs."""
    baseline = [0, 0]
    candidate = [0, 0]
    excess = [0, 0]
    new_errors = [0, 0]
    repaired_errors = [0, 0]
    shared_errors = [0, 0]
    known_new_discovery_errors = 0
    known_repaired_discovery_errors = 0
    for cell in cells:
        left, metric = _indicator(endpoint, cell["baseline_output"])
        right, _ = _indicator(endpoint, cell["candidate_output"])
        interval = cell[metric]
        _add(baseline, interval, left)
        _add(candidate, interval, right)
        _add(excess, interval, right - left)
        _add(new_errors, interval, int(left == 0 and right == 1))
        _add(repaired_errors, interval, int(left == 1 and right == 0))
        _add(shared_errors, interval, int(left == right == 1))
        known = cell["discovery_reference_events" if
                     metric == "true_event_count_range" else
                     "discovery_reference_non_events"]
        if left == 0 and right == 1:
            known_new_discovery_errors += known
        if left == 1 and right == 0:
            known_repaired_discovery_errors += known
    assert excess == [new_errors[0] - repaired_errors[1],
                      new_errors[1] - repaired_errors[0]]
    lower, upper = [Fraction(x, N) for x in excess]
    # The comparison is purely numerical. It cannot confer a supported
    # clinical claim and no combined score is computed.
    if upper <= margin:
        arithmetic = "upper_excess_bound_at_or_below_margin"
    elif lower > margin:
        arithmetic = "lower_excess_bound_above_margin"
    else:
        arithmetic = "excess_bound_crosses_margin"
    return {
        "endpoint": endpoint,
        "denominator": N,
        "baseline_event_count_range": baseline,
        "candidate_event_count_range": candidate,
        "paired_excess_event_count_range": excess,
        "new_candidate_error_count_range": new_errors,
        "repaired_baseline_error_count_range": repaired_errors,
        "shared_error_count_range": shared_errors,
        "paired_excess_rate_range": [lower, upper],
        "prespecified_maximum_excess_rate": margin,
        "arithmetic_margin_comparison": arithmetic,
        "known_new_discovery_errors": known_new_discovery_errors,
        "known_repaired_discovery_errors": known_repaired_discovery_errors,
    }


def analyze(plan, expected_plan, draw, expected_draw,
            baseline, expected_baseline, candidate, expected_candidate,
            comparison, expected_comparison, reviews):
    """Replay exact joint-output strata and derive paired rate differences."""
    locked = _verify(plan, expected_plan, baseline, expected_baseline,
                     candidate, expected_candidate, comparison,
                     expected_comparison)
    spec, draw_payload = audit.verify_draw(plan, expected_plan, draw,
                                           expected_draw)
    index = audit._index_reviews(spec, draw_payload, expected_draw, reviews)
    probability, discovery = audit._selection(draw_payload)
    labels = {key: audit._resolve(spec, index, key)[0]
              for key in probability | discovery}
    left = {r["unit_id"]: r["screening_output"]
            for r in baseline["payload"]["rows"]}
    right = {r["unit_id"]: r["screening_output"]
             for r in candidate["payload"]["rows"]}
    outputs = {key: (left[key], right[key]) for key in left}
    grouped = defaultdict(list)
    for row in spec["frame"]:
        grouped[row["stratum_id"]].append(row["unit_id"])
    overall = Fraction(spec["alpha_basis_points"], 10_000)
    adjusted = overall / (2 * len(PAIRS) * len(grouped))
    strata = []
    cells = []
    for row in draw_payload["audit"]:
        name = row["stratum_id"]
        frame = grouped[name]
        found = discovery.intersection(frame)
        table = [_cell(frame, row["unit_ids"], found, outputs, labels,
                       pair, adjusted) for pair in PAIRS]
        cells.extend(table)
        strata.append({"stratum_id": name, "population": len(frame),
                       "sample_size": row["sample_size"], "joint_cells": table})
    invalid = any(c["true_event_count_range"] is None for c in cells)
    conflicting = any(c["conflicting_known_labels"] for c in cells)
    N = len(outputs)
    results = None if invalid else [
        _endpoint(cells, endpoint, N,
                  Fraction(locked["margin_basis_points"][endpoint], 10_000))
        for endpoint in ENDPOINTS]
    # Even though discovery does not enter the confidence calculations,
    # contradictions block any favorable arithmetic interpretation.
    if conflicting and results is not None:
        for endpoint in results:
            endpoint["arithmetic_margin_comparison"] = (
                "conflicting_known_labels_requires_investigation")
    transition_counts = Counter(outputs.values())
    rows = [index[key] for key in sorted(index)]
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "comparison_sha256": expected_comparison,
        "audit_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "review_records_sha256": audit._hash("protected-audit-reviews/1", rows),
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "baseline_evaluator_sha256": locked["baseline_evaluator_sha256"],
        "candidate_evaluator_sha256": locked["candidate_evaluator_sha256"],
        "eligible_units": N,
        "probability_units": len(probability),
        "unknown_probability_references": sum(
            labels[key] == "indeterminate" for key in probability),
        "discovery_units": len(discovery),
        "alpha": overall,
        "per_direction_joint_cell_stratum_alpha": adjusted,
        "strata": strata,
        "full_frame_screening_transitions": [
            {"baseline_output": a, "candidate_output": b,
             "count": transition_counts[(a, b)]} for a, b in PAIRS],
        "changed_screening_output_count": sum(
            count for (a, b), count in transition_counts.items() if a != b),
        "paired_endpoints": results,
        "conflicting_known_labels": conflicting,
        "intervals_inconsistent": invalid,
        "assumptions": [
            "same frozen eligible units and reference endpoint for both versions",
            "screening outputs and comparison margins locked before reference exposure",
            "valid protected simple random sample in every fixed stratum",
            "accurate clinical reference labels under approved protocol",
            "unknown references propagated into exact joint-indicator bounds",
            "simultaneous Bonferroni coverage across two directions and nine cells",
            "paired endpoint differences cancel shared screening errors",
            "no correction for comparing additional separately selected pairs",
            "finite-frame evidence only; no future population or outcome guarantee",
        ],
        "discovery_used_for_probability_inference": False,
        "automatic_preference_or_deployment_decision": False,
        "clinical_validation": False,
        "decision_grade": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw,
                  baseline, expected_baseline, candidate, expected_candidate,
                  comparison, expected_comparison, reviews, report, expected):
    audit._open(report, REPORT_SCHEMA, expected)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw,
                      baseline, expected_baseline, candidate, expected_candidate,
                      comparison, expected_comparison, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "paired evaluator report does not replay")
    return True
