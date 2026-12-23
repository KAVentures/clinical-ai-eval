"""Reviewer-facing projection of an independently replayed detached dossier.

This adapter is a presentation layer over the canonical dossier workflow.
It preserves partitions, arms, reference categories, and denominators.
It does not introduce a clinical score, rank targets, choose a reference,
or recommend a clinical decision. All outputs remain restricted metadata.

No raw clinical input, source passage, patient identity, evaluator
attempt text, reviewer identity, or provider credential is copied into
the projection. Opaque identifiers and aggregate counts can still be
sensitive; the projection is not an anonymization certificate.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_revision_bounds as bounds
from . import citation_retained_detached_native_revision_comparison as comparison
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_detached_workflow as workflow
from . import citation_retained_detached_workflow_plan as plan

SCHEMA = "citation-retained-detached-workflow-review/1"
LIMIT = workflow.LIMIT
FLAGS = (*plan.FALSE_FLAGS, "original_scientific_replay_established",
         "native_transports_independently_inspected", "clinical_risk_estimated",
         "statistical_confidence_intervals_computed", "individual_task_assignments_reconstructed",
         "anonymization_established", "clinical_priority_assigned")
LIMITATIONS = (
    "Review counts describe declared response cells and semantic tasks, not independent patients or encounters.",
    "Unknown reference labels and unknown response task rosters are distinct and remain visible.",
    "Necessary outer intervals are integer count constraints, not clinical failure rates or confidence intervals.",
    "Aggregate enumeration completion does not establish a joint assignment across arms, evaluators or policies.",
    "A native exact matrix comparison checks disclosed arithmetic, not original scientific replay.",
    "Fixed evaluator and policy strata are overlapping views; their counts must not be added together.",
    "Repeated ordered pairs are retained but must not be treated as independent evidence.",
    "No review recommendation, clinical score, clinical qualification, or authorization is established.",
    "Opaque identifiers, counts, digests and this entire projection remain restricted research metadata.",
)
RESPONSE_FIELDS = (
    "planned_response_count", "known_task_roster_response_count", "unknown_task_roster_response_count",
    "same_reference_commitment_response_count", "different_reference_commitment_response_count",
    "previous_reference_status_counts", "current_reference_status_counts",
)
JOINT_STATES = (
    "not_selected", "completed", "node_budget_exhausted",
    "global_budget_exhausted", "not_requested",
)


def _events(projection):
    return {name: bounds.as_json(projection["event", name]) for name in bounds.EVENTS}


def _event_projection(projection):
    return _events(bounds.intervals(projection))


def _response(meta):
    return {key: meta[key] for key in RESPONSE_FIELDS}


def _joint_view(value, partition, domain, arm):
    if value is None:
        return None, None
    views = {row["partition"]: row for row in value["views"]}
    domains = {row["domain"]: row for row in views[partition]["domains"]}
    row = domains[domain]
    if arm is None:
        return row["overall_diagnostic"], row["reconciled_necessary_outer_count_ranges"]
    arms = {r["arm_id"]: r["diagnostic"] for r in row["by_arm"]}
    return arms[arm], None


def _joint_projection(value, partition, domain, arm):
    diagnostic, reconciled = _joint_view(value, partition, domain, arm)
    if diagnostic is None:
        return {
            "status": "not_selected",
            "node_budget": None, "nodes_visited": None,
            "feasible_aggregate_table_count": None,
            "flow_necessary_event_count_ranges": None,
            "exact_scalar_event_count_ranges": None,
            "reconciled_necessary_event_count_ranges": None,
        }
    e = diagnostic["enumeration"]
    exact = e["exact_scalar_count_ranges"]
    qual.require((e["status"] == "completed") is (exact is not None),
                 "review joint completion status and ranges differ")
    return {
        "status": e["status"],
        "node_budget": e["node_budget"], "nodes_visited": e["nodes_visited"],
        "feasible_aggregate_table_count": e["feasible_aggregate_table_count"],
        "flow_necessary_event_count_ranges": _event_projection(diagnostic["flow_necessary_outer_count_ranges"]),
        "exact_scalar_event_count_ranges": None if exact is None else _event_projection(exact),
        "reconciled_necessary_event_count_ranges": None if reconciled is None else _event_projection(reconciled),
    }


def _native_view(change, partition, arm):
    """Select only aggregate native view; never copy child or group rows."""
    if change is None:
        return None
    report = change["payload"]["revision_report"]["payload"]
    if partition is not None:
        matches = [row for row in report["by_partition"] if row["partition"] == partition]
        qual.require(len(matches) == 1, "review native partition roster differs")
        report = matches[0]
    if arm is None:
        return report["overall"]
    matches = [row for row in report["by_arm"] if row["arm_id"] == arm]
    qual.require(len(matches) == 1, "review native arm roster differs")
    return matches[0]


def _exact(value, projection):
    if value is None:
        return None
    counts, rebuilt = comparison._counts(value)
    comparison._within(counts, projection)
    values = comparison._values(counts)
    return {
        "planned_semantic_task_count": rebuilt["planned_task_count"],
        "previous_reference_counts": rebuilt["previous_reference_counts"],
        "current_reference_counts": rebuilt["current_reference_counts"],
        "exact_transition_counts": rebuilt["reference_transition_counts"],
        "exact_event_counts": {name: values["event", name] for name in bounds.EVENTS},
        "original_native_revision_independently_replayed": False,
    }


def _conditioned(values, native, *, key, roster, strata_field):
    by_id = {}
    if native is not None:
        for row in native:
            ident = row[key]
            qual.require(ident not in by_id, "review native conditioned roster contains duplicate")
            by_id[ident] = row
        qual.require(set(by_id) == set(values), "review native conditioned roster differs")
    result = []
    for ident, (identity, records, projected) in values.items():
        native_strata = None if native is None else by_id[ident][strata_field]
        if native_strata is not None:
            qual.require(len(native_strata) == len(roster), "review native conditioned outcome roster differs")
        strata = []
        for i, (outcome, record) in enumerate(zip(roster, records)):
            exact = None
            if native_strata is not None:
                source = native_strata[i]
                qual.require(source["fixed_outcome"] == outcome, "review native conditioned order differs")
                exact = _exact(source, bounds.intervals(record))
            strata.append({
                "fixed_outcome": outcome,
                "planned_semantic_task_count": record["planned_task_count"],
                "previous_reference_counts": record["previous_reference_counts"],
                "current_reference_counts": record["current_reference_counts"],
                "necessary_event_count_ranges": _event_projection(record),
                "disclosed_exact_native_matrix": exact,
            })
        result.append({
            key: ident,
            "identity_sha256" if key == "evaluator_id" else "rule": identity,
            "stratified_necessary_event_count_ranges": _events(projected),
            "strata": strata,
            "overlapping_outcome_strata_jointly_reconstructed": False,
        })
    return result


def _domain(value, joint_value, partition, domain, arm, native=None):
    marginal = value["marginal"]
    selected = _joint_projection(joint_value, partition, domain, arm)
    return {
        "domain": domain,
        "planned_semantic_task_count": value["n"],
        "same_reference_commitment_task_count": value["same"],
        "different_reference_commitment_task_count": value["different"],
        "previous_reference_counts": marginal["previous_reference_counts"],
        "current_reference_counts": marginal["current_reference_counts"],
        "marginal_only_event_count_ranges": _event_projection(marginal),
        "necessary_outer_event_count_ranges": _events(value["outer"]),
        "disclosed_exact_native_matrix": _exact(native, value["outer"]),
        "by_fixed_evaluator_prediction": _conditioned(
            value["models"], None if native is None else native["by_fixed_evaluator_prediction"],
            key="evaluator_id", roster=structure.aggregates.ev.PREDICTIONS, strata_field="predictions"),
        "by_fixed_policy_route": _conditioned(
            value["policies"], None if native is None else native["by_fixed_policy_route"],
            key="policy_id", roster=structure.aggregates.routing.ROUTES, strata_field="routes"),
        "fixed_evaluator_stratification_count": len(value["models"]),
        "fixed_policy_stratification_count": len(value["policies"]),
        "response_reference_margins_supplied": value["response"] is not None,
        "response_reference_margins_independently_recomputed": False,
        "joint_diagnostic": selected,
        "independent_encounter_denominator_available": False,
        "clinical_failure_rate_available": False,
    }


def _historical(row, domain):
    value = row["domains"][domain]
    return {
        "domain": domain,
        "planned_semantic_task_count": value["planned_task_count"],
        "adjacent_comparison_count": value["adjacent_comparison_count"],
        "task_transition_instance_count": value["task_transition_instance_count"],
        "endpoint_reference_attachment_identical": value["endpoint_reference_attachment_identical"],
        "endpoint_marginal_only_event_count_ranges": _event_projection(value["endpoint_marginal_only"]),
        "repeated_transition_event_count_ranges": value["repeated_transition_event_count_ranges"],
        "tasks_ever_changing_label_necessary_outer_range": value["tasks_ever_changing_label_necessary_outer_range"],
        "joint_task_trajectory_established": False,
    }


def _history_rows(files):
    historical = files["sensitivity_history"]["payload"]
    result = []
    for view in historical["views"]:
        partition = view["partition"]
        for arm, row in [(None, view["overall"]), *[(r["arm_id"], r) for r in view["by_arm"]]]:
            result.append({
                "partition": partition, "arm_id": arm,
                "planned_response_count": row["planned_response_count"],
                "known_task_roster_response_count": row["known_task_roster_response_count"],
                "unknown_task_roster_response_count": row["unknown_task_roster_response_count"],
                "domains": [_historical(row, domain) for domain in structure.aggregates.ev.DOMAINS],
            })
    return result


def _gaps(meta, domains, native_selected):
    result = []
    if meta["unknown_task_roster_response_count"]:
        result.append("unknown_response_task_roster")
    for domain in domains:
        if domain["previous_reference_counts"]["unknown"] or domain["current_reference_counts"]["unknown"]:
            result.append("unknown_semantic_reference_label:" + domain["domain"])
        if not domain["response_reference_margins_supplied"]:
            result.append("response_reference_projection_not_supplied:" + domain["domain"])
        status = domain["joint_diagnostic"]["status"]
        if status != "completed":
            result.append("joint_aggregate_search_" + status + ":" + domain["domain"])
    if not native_selected:
        result.append("native_exact_matrix_comparison_not_supplied")
    # These boundaries apply even to a completed synthetic or real
    # aggregate review. They are not prioritization or risk judgments.
    result.extend(("independent_encounter_denominator_unavailable",
                   "original_scientific_replay_not_established",
                   "clinical_validation_not_established"))
    return result


def _pairs(files, p):
    summaries = files["report"]["payload"]["by_adjacent_pair"]
    result = []
    for row in summaries:
        i = row["position"]
        first = row["first_ordered_pair_position"]
        sens = files[plan._position_role("sensitivity", i)]
        h = structure._header(sens, p["sensitivity_sha256s"][i - 1], workflow._expected_indexes(p, i))
        views = structure._views(h)
        j = files.get(plan._position_role("joint", i))
        jp = None if j is None else j["payload"]
        exact = files.get(plan._position_role("native_comparison", i))
        change = files.get(plan._position_role("native_change", i))
        qual.require((exact is None) == (change is None), "review native matrix selection differs")
        rows = []
        for partition, overall, arms in views:
            for arm, (meta, domains) in [(None, overall), *arms.items()]:
                native = _native_view(change, partition, arm)
                projected = [_domain(value, jp, partition, domain, arm,
                                     None if native is None else native["domains"][domain])
                             for domain, value in domains.items()]
                rows.append({
                    "partition": partition, "arm_id": arm,
                    "response_denominators": _response(meta),
                    "domains": projected,
                    "declared_evidence_gaps": _gaps(meta, projected, exact is not None),
                })
        result.append({
            "position": i,
            "first_ordered_pair_position": first,
            "repeated_ordered_pair": i != first,
            "previous_index_sha256": row["previous_index_sha256"],
            "current_index_sha256": row["current_index_sha256"],
            "sensitivity_sha256": row["sensitivity_sha256"],
            "sensitivity_structure_sha256": row["sensitivity_structure_sha256"],
            "joint_diagnostic_sha256": row["joint_diagnostic_sha256"],
            "joint_diagnostic_status": row["joint_diagnostic_status"],
            "native_exact_comparison_sha256": row["native_exact_comparison_sha256"],
            "native_exact_comparison_status": row["native_exact_comparison_status"],
            "native_exact_scalar_range_checks": None if exact is None else exact["payload"]["exact_scalar_range_checks"],
            "views": rows,
        })
    return result


def _coverage(pairs):
    counts = Counter()
    gaps = Counter()
    total = 0
    for pair in pairs:
        if pair["repeated_ordered_pair"]:
            continue
        for row in pair["views"]:
            total += 1
            gaps.update(row["declared_evidence_gaps"])
            for domain in row["domains"]:
                counts[domain["joint_diagnostic"]["status"]] += 1
    return {
        "distinct_ordered_pair_view_count": total,
        "distinct_ordered_pair_domain_view_count": sum(counts.values()),
        "joint_diagnostic_domain_view_status_counts": {name: counts[name] for name in JOINT_STATES},
        "evidence_gap_view_counts": dict(sorted(gaps.items())),
        "view_counts_are_not_independent_encounters": True,
    }


def review(index, pin, plan_receipt, plan_pin, files):
    verified = workflow.verify(index, pin, plan_receipt, plan_pin, files)
    p = plan.open_plan(plan_receipt, plan_pin)
    source = files["report"]["payload"]
    pairs = _pairs(files, p)
    historical = _history_rows(files)
    result = qual.seal(SCHEMA, {
        "workflow_index_sha256": pin,
        "workflow_plan_sha256": plan_pin,
        "workflow_verification_sha256": verified["sha256"],
        "workflow_report_sha256": files["report"]["sha256"],
        "history_sha256": p["history_sha256"],
        "sensitivity_history_sha256": files["sensitivity_history"]["sha256"],
        "scope": source["scope"],
        "declared_snapshot_count": source["snapshot_count"],
        "adjacent_pair_count": source["adjacent_pair_count"],
        "distinct_ordered_pair_count": source["distinct_ordered_pair_count"],
        "latest_checkpoint_sha256": source["latest_checkpoint_sha256"],
        "independent_checkpoint_anchor": p["expected_checkpoint"],
        "coverage": _coverage(pairs),
        "by_adjacent_pair": pairs,
        "historical_views": historical,
        "all_selected_metadata_calculations_independently_replayed": True,
        **{flag: False for flag in FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })
    qual.require(len(qual.canonical(result)) <= LIMIT, "review projection byte budget exceeded")
    return result


def verify(index, pin, plan_receipt, plan_pin, files, receipt, receipt_pin):
    p = qual.open_envelope(receipt, SCHEMA, receipt_pin)
    qual.require(p["workflow_index_sha256"] == qual.digest(pin) and
                 p["workflow_plan_sha256"] == qual.digest(plan_pin),
                 "review receipt belongs to different dossier")
    for flag in FLAGS:
        qual.require(p[flag] is False, "review receipt claims unestablished authority")
    rebuilt = review(index, pin, plan_receipt, plan_pin, files)
    structure._same(rebuilt, receipt, "review projection does not reproduce")
    return rebuilt
