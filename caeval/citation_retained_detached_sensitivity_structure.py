"""Structural reconciliation of independently pinned detached sensitivity.

Rebuild all calculations for which the retained sensitivity receipt
discloses sufficient margins. Preserve explicit limits where the
source receipt omits response-level inputs. This is not a replacement
for the native two-export replay and does not open clinical files.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_aggregates as aggregates
from . import citation_retained_detached_revision_bounds as bounds
from . import citation_retained_detached_revision_sensitivity as native
from . import citation_retained_detached_transport_constraints as transport

SCHEMA = "citation-retained-detached-sensitivity-structure/1"
FALSE_FLAGS = (
    "individual_reference_transitions_reconstructed",
    "joint_transition_assignment_established",
    "statistical_confidence_intervals_computed",
    "qualification_and_external_pooled",
    "previous_reference_superseded",
    "current_reference_selected_as_truth",
    "original_bundles_independently_replayed",
    "actual_provider_execution_verified",
    "clinical_validation",
    "decision_grade",
    "deployment_authorized",
)
TRUE_FLAGS = ("both_detached_transports_inspected", "native_pair_constraints_checked")
PINS = ("previous_index_sha256", "current_index_sha256",
        "native_pair_inspection_sha256", "input_manifest_sha256",
        "prepared_sha256", "pre_reference_lock_sha256")
SUMMARY_COUNTS = (
    "planned_response_count", "unknown_task_roster_response_count",
    "known_task_roster_response_count", "same_reference_commitment_response_count",
    "different_reference_commitment_response_count",
)
SUMMARY_FIELDS = SUMMARY_COUNTS + (
    "previous_reference_status_counts", "current_reference_status_counts",
    "known_tasks_with_same_reference_commitment",
    "known_tasks_with_different_reference_commitment", "domains",
)
DOMAIN_FIELDS = (
    "planned_task_count", "same_reference_commitment_task_count",
    "different_reference_commitment_task_count", "marginal_only",
    "by_fixed_evaluator_prediction", "by_fixed_policy_route",
    "by_response_reference_margins", "constraint_family_count",
    "combined_necessary_outer_count_ranges",
    "joint_transition_assignment_established",
)
MARGINAL_FIELDS = (
    "planned_task_count", "previous_reference_counts", "current_reference_counts",
    "transition_cell_count_ranges", "event_count_ranges",
    "identical_reference_commitment", "individual_transitions_reconstructed",
)
LIMITATIONS = (
    "Only the pinned sensitivity receipt was opened.",
    "Disclosed marginal, evaluator, policy and target-arm arithmetic was independently recomputed.",
    "Optional response-level range projections were checked for necessary consistency, not reconstructed from omitted per-response margins.",
    "Matching scalar projections are not proof that the original exports, reviewer evidence or provider execution existed.",
    "No individual transition, clinical truth, confidence interval, or authorization is established.",
)


def _same(actual, expected, message):
    qual.require(qual.canonical(actual) == qual.canonical(expected), message)


def _count(value, high):
    return qual.integer(value, 0, high)


def _status_counts(value, total):
    qual.require(isinstance(value, dict), "invalid reference status count map")
    qual.require(set(value) <= set(aggregates.retained.REFERENCE_STATES),
                 "unknown reference status")
    result = {k: _count(v, total) for k, v in value.items()}
    qual.require(all(result.values()), "reference status map contains zero entries")
    qual.require(sum(result.values()) == total, "reference status denominator differs")
    return result


def _domain_counts(value):
    qual.fields(value, aggregates.ev.DOMAINS, "reference task domain roster differs")
    return {d: _count(value[d], aggregates.ev.MAX_TASKS) for d in aggregates.ev.DOMAINS}


def _header(receipt, pin, expected_indexes):
    p = qual.open_envelope(receipt, native.SCHEMA, pin)
    qual.fields(p, ("scope", *PINS, "response_reference_margins_supplied",
                    "views", *TRUE_FLAGS, *FALSE_FLAGS, "classification", "limitations"),
                "detached sensitivity field roster differs")
    qual.require(p["scope"] in ("matched", "protected"), "invalid detached sensitivity scope")
    for field in PINS:
        qual.digest(p[field])
    if expected_indexes is not None:
        qual.fields(expected_indexes, ("previous_index_sha256", "current_index_sha256"),
                    "invalid independent index commitments")
        for field in expected_indexes:
            qual.require(qual.digest(expected_indexes[field]) == p[field],
                         "detached sensitivity differs from independent index commitment")
    qual.require(type(p["response_reference_margins_supplied"]) is bool,
                 "invalid response margin availability declaration")
    for flag in TRUE_FLAGS:
        qual.require(p[flag] is True, "missing native sensitivity declaration")
    for flag in FALSE_FLAGS:
        qual.require(p[flag] is False, "detached sensitivity claims unestablished authority")
    qual.require(p["classification"] == "restricted_research_metadata",
                 "invalid detached sensitivity classification")
    _same(p["limitations"], list(native.LIMITATIONS), "native sensitivity limitations differ")
    return p


def _marginal(record, n, identical):
    qual.fields(record, MARGINAL_FIELDS, "detached marginal field roster differs")
    old = bounds._margins(record["previous_reference_counts"])
    new = bounds._margins(record["current_reference_counts"])
    qual.require(sum(old.values()) == n == sum(new.values()), "detached marginal task count differs")
    rebuilt = bounds.bounds(old, new, identical_reference_commitment=identical)
    _same(record, rebuilt, "detached marginal bounds differ from exact recomputation")
    return rebuilt


def _strata(record, outcomes, name, n, identical, marginal):
    rows = qual.array(record[name], len(outcomes), len(outcomes))
    rebuilt = []
    for outcome, row in zip(outcomes, rows):
        qual.fields(row, ("fixed_outcome", *MARGINAL_FIELDS), "detached stratum field roster differs")
        qual.require(row["fixed_outcome"] == outcome, "detached outcome stratum order differs")
        payload = {key: value for key, value in row.items() if key != "fixed_outcome"}
        count = _count(payload["planned_task_count"], n)
        rebuilt.append(_marginal(payload, count, identical))
    qual.require(sum(r["planned_task_count"] for r in rebuilt) == n,
                 "detached outcome strata task sum differs")
    for side in ("previous_reference_counts", "current_reference_counts"):
        sums = {label: sum(r[side][label] for r in rebuilt) for label in bounds.LABELS}
        _same(sums, marginal[side], "detached stratum reference margins differ")
    combined = bounds.summed(rebuilt)
    _same(record["stratified_count_ranges"], bounds.projection(combined),
          "detached stratum sum ranges differ")
    return rebuilt, combined


def _evaluators(rows, n, identical, marginal):
    results = {}
    for row in qual.array(rows, aggregates.ev.MAX_EVALUATORS, 1):
        qual.fields(row, ("evaluator_id", "identity_sha256", "fixed_prediction_strata",
                          "stratified_count_ranges"), "detached evaluator field roster differs")
        ident = qual.token(row["evaluator_id"])
        identity = qual.digest(row["identity_sha256"])
        qual.require(ident not in results and identity not in [r[0] for r in results.values()],
                     "duplicate detached evaluator identity")
        strata, ranges = _strata(row, aggregates.ev.PREDICTIONS, "fixed_prediction_strata",
                                 n, identical, marginal)
        results[ident] = (identity, strata, ranges)
    qual.require(list(results) == sorted(results), "detached evaluator order differs")
    return results


def _policies(rows, n, identical, marginal):
    results = {}
    for row in qual.array(rows, aggregates.routing.MAX_POLICIES, 1):
        qual.fields(row, ("policy_id", "rule", "fixed_route_strata", "stratified_count_ranges"),
                    "detached policy field roster differs")
        ident = qual.token(row["policy_id"])
        rule = row["rule"]
        qual.require(ident not in results and rule in aggregates.routing.RULES,
                     "invalid detached policy identity or rule")
        strata, ranges = _strata(row, aggregates.routing.ROUTES, "fixed_route_strata",
                                 n, identical, marginal)
        if rule == "review_all":
            for route, stratum in zip(aggregates.routing.ROUTES, strata):
                qual.require(stratum["planned_task_count"] == (n if route == "review" else 0),
                             "detached review-all route stratum bypasses review")
        results[ident] = (rule, strata, ranges)
    qual.require(list(results) == sorted(results), "detached policy order differs")
    return results


def _response_projection(record, supplied, metadata, marginal, n):
    if not supplied:
        qual.require(record is None, "unexpected response-level projection")
        return None
    qual.fields(record, ("known_response_count", "stratified_count_ranges"),
                "detached response projection field roster differs")
    _same(record["known_response_count"], metadata["known_task_roster_response_count"],
          "detached response projection count differs")
    ranges = transport.parse_projection(record["stratified_count_ranges"], n)
    base = bounds.intervals(marginal)
    for key, (lo, hi) in ranges.items():
        qual.require(base[key][0] <= lo <= hi <= base[key][1],
                     "detached response projection exceeds marginal-only bounds")
    # The per-response marginal tables themselves were not retained in
    # this receipt. Their sum projection cannot be fully recomputed.
    return ranges


def _domain(row, metadata, domain, supplied, overall):
    fields = (*DOMAIN_FIELDS, "disjoint_arm_count_ranges") if overall else DOMAIN_FIELDS
    qual.fields(row, fields, "detached domain field roster differs")
    n = _count(row["planned_task_count"], aggregates.ev.MAX_TASKS)
    same = _count(row["same_reference_commitment_task_count"], n)
    different = _count(row["different_reference_commitment_task_count"], n)
    qual.require(same + different == n and
                 same == metadata["known_tasks_with_same_reference_commitment"][domain] and
                 different == metadata["known_tasks_with_different_reference_commitment"][domain],
                 "detached domain commitment capacity differs")
    qual.require(row["joint_transition_assignment_established"] is False,
                 "detached domain claims joint transition assignment")
    identical = different == 0
    marginal = _marginal(row["marginal_only"], n, identical)
    models = _evaluators(row["by_fixed_evaluator_prediction"], n, identical, marginal)
    policies = _policies(row["by_fixed_policy_route"], n, identical, marginal)
    response = _response_projection(row["by_response_reference_margins"], supplied, metadata, marginal, n)
    candidates = [bounds.intervals(marginal)] + [r[2] for r in models.values()] + [r[2] for r in policies.values()]
    if response is not None:
        candidates.append(response)
    _same(row["constraint_family_count"], len(candidates), "detached constraint family count differs")
    outer = native._restrict_changed_capacity(bounds.intersect(candidates, n), different, n)
    arm_projection = None
    if overall:
        arm_projection = transport.parse_projection(row["disjoint_arm_count_ranges"], n)
        outer = bounds.intersect([outer, arm_projection], n)
    _same(row["combined_necessary_outer_count_ranges"], bounds.projection(outer),
          "detached necessary outer bounds differ from disclosed constraints")
    return {"n": n, "same": same, "different": different, "marginal": marginal,
            "models": models, "policies": policies, "response": response,
            "outer": outer, "arm_projection": arm_projection}


def _summary(row, supplied, overall):
    fields = SUMMARY_FIELDS if overall else ("arm_id", *SUMMARY_FIELDS)
    qual.fields(row, fields, "detached sensitivity summary field roster differs")
    maximum = aggregates.retained.MAX_CELLS
    metadata = {k: _count(row[k], maximum) for k in SUMMARY_COUNTS}
    n = metadata["planned_response_count"]
    known = metadata["known_task_roster_response_count"]
    unknown = metadata["unknown_task_roster_response_count"]
    same = metadata["same_reference_commitment_response_count"]
    different = metadata["different_reference_commitment_response_count"]
    qual.require(n == known + unknown and known == same + different,
                 "detached sensitivity response denominator differs")
    for field in ("previous_reference_status_counts", "current_reference_status_counts"):
        statuses = _status_counts(row[field], n)
        qual.require(statuses.get("task_roster_unknown", 0) == unknown,
                     "detached unknown task roster status differs")
        metadata[field] = statuses
    for field in ("known_tasks_with_same_reference_commitment",
                  "known_tasks_with_different_reference_commitment"):
        metadata[field] = _domain_counts(row[field])
    for field, count in (("known_tasks_with_same_reference_commitment", same),
                         ("known_tasks_with_different_reference_commitment", different)):
        if count == 0:
            qual.require(not any(metadata[field].values()),
                         "empty detached response subset has tasks")
    qual.fields(row["domains"], aggregates.ev.DOMAINS, "detached semantic domain roster differs")
    domains = {d: _domain(row["domains"][d], metadata, d, supplied, overall)
               for d in aggregates.ev.DOMAINS}
    first = domains[aggregates.ev.DOMAINS[0]]
    for value in domains.values():
        _same({k: r[0] for k, r in value["models"].items()},
              {k: r[0] for k, r in first["models"].items()}, "detached evaluator domain identity differs")
        _same({k: r[0] for k, r in value["policies"].items()},
              {k: r[0] for k, r in first["policies"].items()}, "detached policy domain identity differs")
    return metadata, domains


def _sum_counts(values):
    result = Counter()
    for value in values:
        result.update(value)
    return dict(result)


def _sum_margins(target, parts, message):
    _same(target["planned_task_count"], sum(x["planned_task_count"] for x in parts), message)
    for field in ("previous_reference_counts", "current_reference_counts"):
        _same(target[field], _sum_counts([x[field] for x in parts]), message)


def _reconcile_domain(target, parts):
    for field in ("n", "same", "different"):
        _same(target[field], sum(r[field] for r in parts), "detached arm task count sum differs")
    _sum_margins(target["marginal"], [p["marginal"] for p in parts],
                 "detached arm reference margin sum differs")
    for family in ("models", "policies"):
        for part in parts:
            _same({k: r[0] for k, r in part[family].items()},
                  {k: r[0] for k, r in target[family].items()},
                  "detached target arm outcome identity roster differs")
        for ident, (_, strata, _) in target[family].items():
            for i, stratum in enumerate(strata):
                _sum_margins(stratum, [p[family][ident][1][i] for p in parts],
                             "detached arm outcome stratum margin sum differs")
    summed = {key: (sum(p["outer"][key][0] for p in parts),
                    sum(p["outer"][key][1] for p in parts)) for key in target["outer"]}
    _same(bounds.projection(target["arm_projection"]), bounds.projection(summed),
          "detached disjoint arm range sum differs")
    if target["response"] is not None:
        summed_response = {key: (sum(p["response"][key][0] for p in parts),
                                 sum(p["response"][key][1] for p in parts))
                           for key in target["response"]}
        _same(bounds.projection(target["response"]), bounds.projection(summed_response),
              "detached response projection arm sum differs")


def _reconcile(overall, arms):
    meta, domains = overall
    for field in SUMMARY_COUNTS:
        _same(meta[field], sum(a[0][field] for a in arms), "detached arm response count sum differs")
    for field in ("previous_reference_status_counts", "current_reference_status_counts",
                  "known_tasks_with_same_reference_commitment",
                  "known_tasks_with_different_reference_commitment"):
        _same(meta[field], _sum_counts([a[0][field] for a in arms]),
              "detached arm metadata sum differs")
    for domain, target in domains.items():
        _reconcile_domain(target, [a[1][domain] for a in arms])


def _views(p):
    expected = [None] if p["scope"] == "matched" else sorted(aggregates.separation.PROTECTED)
    rows = qual.array(p["views"], len(expected), len(expected))
    result = []
    common_arms = common_models = common_policies = None
    for partition, row in zip(expected, rows):
        qual.fields(row, ("partition", "overall", "by_arm"), "detached partition field roster differs")
        qual.require(row["partition"] == partition, "detached partition order differs")
        overall = _summary(row["overall"], p["response_reference_margins_supplied"], True)
        arms = {}
        for arm in qual.array(row["by_arm"], aggregates.retained.cohort.MAX_ARMS, 1):
            ident = qual.token(arm["arm_id"])
            qual.require(ident not in arms, "duplicate detached target arm")
            arms[ident] = _summary(arm, p["response_reference_margins_supplied"], False)
        qual.require(list(arms) == sorted(arms), "detached arm order differs")
        _reconcile(overall, list(arms.values()))
        first = overall[1][aggregates.ev.DOMAINS[0]]
        models = {k: r[0] for k, r in first["models"].items()}
        policies = {k: r[0] for k, r in first["policies"].items()}
        if common_arms is None:
            common_arms, common_models, common_policies = list(arms), models, policies
        else:
            _same(list(arms), common_arms, "detached partition target arm roster differs")
            _same(models, common_models, "detached partition evaluator roster differs")
            _same(policies, common_policies, "detached partition policy roster differs")
        result.append((partition, overall, arms))
    return result


def inspect(receipt, pin, *, expected_indexes=None):
    """Check all disclosed arithmetic without independently replaying exports."""
    p = _header(receipt, pin, expected_indexes)
    views = _views(p)
    summaries = []
    for partition, overall, arms in views:
        meta, domains = overall
        summaries.append({
            "partition": partition,
            "planned_response_count": meta["planned_response_count"],
            "target_arm_count": len(arms),
            "semantic_task_counts": {d: r["n"] for d, r in domains.items()},
            "checked_summary_count": len(arms) + 1,
            "checked_domain_count": (len(arms) + 1) * len(domains),
            "evaluator_count": len(domains[aggregates.ev.DOMAINS[0]]["models"]),
            "policy_count": len(domains[aggregates.ev.DOMAINS[0]]["policies"]),
        })
    return qual.seal(SCHEMA, {
        "sensitivity_sha256": pin,
        "scope": p["scope"],
        **{field: p[field] for field in PINS},
        "independent_index_commitments_matched": expected_indexes is not None,
        "views": summaries,
        "disclosed_marginal_and_stratum_arithmetic_recomputed": True,
        "disclosed_disjoint_arm_arithmetic_recomputed": True,
        "response_reference_projection_supplied": p["response_reference_margins_supplied"],
        "response_reference_projection_independently_recomputed": False,
        "native_transports_independently_inspected": False,
        "native_pair_independently_replayed": False,
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def verify(receipt, pin, inspection, inspection_pin, *, expected_indexes=None):
    qual.open_envelope(inspection, SCHEMA, inspection_pin)
    expected = inspect(receipt, pin, expected_indexes=expected_indexes)
    _same(expected, inspection, "detached sensitivity structural inspection does not replay")
    return expected
