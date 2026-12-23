"""Strict structural profiles for the existing detached native schemas.

These are projections of the original /1 envelopes, not new schemas or
a second scoring engine. Exact field rosters reject undeclared payload
extensions and misspelled safety flags. This does not authenticate
operator-provided identifiers, guarantee anonymization, or prove that
a field's content is true. Original native replay remains necessary.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_study_bundle as bundle

COMMON_PINS = (
    "cohort_design_sha256", "cohort_inventory_sha256",
)
LOCK_REPORT_PINS = COMMON_PINS + ("evaluator_design_sha256", "retained_design_sha256")
PROTECTED_PINS = ("split_design_sha256", "policy_design_sha256", "protected_retained_design_sha256")
SUPPLEMENT_PINS = COMMON_PINS + ("pre_reference_artifact_lock_sha256",)
MATCHED_SUPPLEMENT_PINS = SUPPLEMENT_PINS + ("retained_design_sha256",)
PROTECTED_SUPPLEMENT_PINS = SUPPLEMENT_PINS + ("split_design_sha256", "protected_retained_design_sha256")

RESEARCH_FALSE = ("clinical_validation", "decision_grade", "deployment_authorized")
LOCK_FALSE = RESEARCH_FALSE + (
    "reference_labels_consumed", "actual_provider_execution_verified",
    "output_frozen_before_reference_access_verified",
)
REPORT_FALSE = RESEARCH_FALSE + (
    "output_frozen_before_reference_access_verified", "actual_provider_execution_verified",
    "policy_selected", "actual_review_effectiveness_measured", "population_inference",
)
MATCHED_LOCK_FIELDS = (
    "presentation_roster_sha256", "planned_cell_count", "response_plan_status_counts",
    "planned_task_counts_on_retained_plans", "retained_plan_bytes_replayed",
    "retained_raw_bytes_replayed", "cells", "limitations",
)
PROTECTED_LOCK_FIELDS = (
    "retained_artifact_lock_sha256", "protected_planned_cell_count",
    "nonprotected_cells_excluded", "by_partition", "cells",
)
PROTECTED_REPORT_FIELDS = (
    "separation_report_sha256", "declared_split_metadata_checks_clear",
    "diagnostic_only_due_to_detected_or_unknown_split_metadata", "protected_planned_cell_count",
    "nonprotected_cells_excluded", "by_partition",
)
VIEW_FIELDS = ("children", "overall", "by_arm")
SUMMARY_FIELDS = (
    "planned_response_count", "reference_status_counts", "known_task_roster_response_count",
    "planned_task_counts_on_known_rosters", "evaluator_results_on_known_task_rosters",
    "policy_results_on_known_task_rosters", "artifact_inventory_by_evaluator",
)
CHILD_FIELDS = (
    "unit_id", "arm_id", "group_id", "response_plan_status", "reference_status",
    "reference_report_sha256", "comparison_report_sha256", "paired_report_sha256",
    "policy_report_sha256", "planned_task_counts",
)
INTEGRITY_VIEW = ("cells", "by_target_arm", "matched_target_arm_diagnostics")
ROUTING_VIEW = ("by_target_arm", "matched_target_arm_diagnostics")
ROUTING_ARM = (
    "arm_id", "planned_declared_group_count", "planned_response_cell_count",
    "response_cells_with_known_task_roster", "groups_with_complete_response_task_rosters",
    "groups_with_no_known_response_task_roster", "domains",
)
ROUTING_POLICY = (
    "policy_id", "known_task_route_counts", "groups_with_at_least_one_known_task_routed",
    "groups_with_unknown_response_task_roster", "actual_clinician_minutes_measured", "events",
)
ROUTING_EVENT = (
    "event", "groups_with_event_established_on_known_tasks",
    "groups_with_event_excluded_on_complete_task_rosters",
    "groups_with_uncertain_event_on_known_tasks", "groups_with_unknown_response_task_roster",
    "known_task_roster_logical_range", "all_planned_group_conservative_outer_range",
)
PAIRED_EVENT = (
    "event", "known_task_roster_second_minus_first",
    "all_planned_group_second_minus_first_outer_range", "known_task_roster_state_distribution",
    "all_planned_group_outer_state_distribution", "direction_is_not_policy_ranking",
)
MATCHED_ARM_EVENT = (
    "event", "planned_matched_group_count", "matched_groups_with_complete_both_arm_task_rosters",
    "matched_groups_with_no_known_task_roster_in_either_arm",
    "known_task_roster_second_minus_first", "all_planned_group_second_minus_first_outer_range",
    "known_task_roster_state_distribution", "all_planned_group_outer_state_distribution",
    "shared_reference_labels_assumed_across_arms", "direction_is_not_model_ranking",
)
LINEAGE_VIEW = (
    "planned_response_count", "response_plan_status_counts", "response_plans_with_known_catalog",
    "responses_with_unknown_catalog", "distinct_declared_source_identity_count",
    "distinct_declared_source_version_count", "distinct_exact_source_text_digest_count",
    "catalog_and_cited_occurrences", "citation_pairs_on_known_plans",
    "missing_catalog_citation_pair_count", "missing_catalog_cited_identity_count",
    "missing_catalog_cited_identities", "missing_pairs_with_identity_present_elsewhere_in_view",
    "missing_pairs_with_identity_absent_from_all_known_catalogs_in_view", "version_summaries",
    "lineage_issues", "target_arm_overlap", "target_arm_shared_version_differences", "cells",
)
HANDOFF_FIELDS = (
    "scope", "handoff_design_sha256", "cohort_design_sha256", "cohort_inventory_sha256",
    "pre_reference_artifact_lock_sha256", "base_report_sha256", "components",
    "missing_required_components", "all_required_components_replayed",
    "all_supported_components_replayed", "declared_split_metadata_checks_clear",
    "nonprotected_cells_excluded", "separation_report_sha256", "views",
    "qualification_and_external_pooled", "target_arms_pooled", *RESEARCH_FALSE,
    "actual_provider_execution_verified", "prospective_registration_verified",
    "classification", "limitations",
)


def _fields(value, keys):
    qual.fields(value, keys, "detached native payload field roster differs")


def _false(value, names):
    for name in names:
        qual.require(value[name] is False, "detached evidence claims clinical authority")


def _bool(value):
    qual.require(type(value) is bool, "detached diagnostic flag must be Boolean")
    return value


def _pins(value, names):
    for name in names:
        qual.digest(value[name])


def _limitations(value):
    for line in qual.array(value, 32, 1):
        qual.string(line, 2000)


def _boundary(value, expected):
    for name, original in expected.items():
        qual.require(qual.canonical(value[name]) == qual.canonical(original),
                     "detached native boundary metadata differs")


def _partition_views(value, keys):
    parts = sorted(bundle.separation.PROTECTED)
    views = qual.array(value, len(parts), len(parts))
    for part, view in zip(parts, views):
        _fields(view, ("partition", *keys))
        qual.require(view["partition"] == part, "detached native partition order differs")
    return views


def _summary(summary, *, arm=False):
    _fields(summary, (*SUMMARY_FIELDS, "arm_id") if arm else SUMMARY_FIELDS)
    if arm:
        qual.token(summary["arm_id"])
    maximum = bundle.retained.MAX_CELLS
    for name in ("planned_response_count", "known_task_roster_response_count"):
        qual.integer(summary[name], 0, maximum)
    for name, fields, limit in (
        ("evaluator_results_on_known_task_rosters", ("evaluator_id", "identity_sha256", "domains"),
         bundle.retained.ev.MAX_EVALUATORS),
        ("policy_results_on_known_task_rosters", ("policy_id", "rule", "domains"),
         bundle.retained.routing.MAX_POLICIES),
        ("artifact_inventory_by_evaluator", ("evaluator_id", "complete_inventories",
         "partial_batch_inventories", "missing_inventories", "missing_attempt_tasks",
         "retained_parse_state_counts"), bundle.retained.ev.MAX_EVALUATORS),
    ):
        rows = qual.array(summary[name], limit, 1)
        for row in rows:
            _fields(row, fields)
        ids = [qual.token(row[fields[0]]) for row in rows]
        qual.require(ids == sorted(set(ids)), "detached native summary identity order differs")


def _report_view(view, pins):
    keys = []
    for row in qual.array(view["children"], bundle.retained.MAX_CELLS):
        _fields(row, CHILD_FIELDS)
        keys.append((qual.token(row["unit_id"]), qual.token(row["arm_id"])))
        # Every native child receipt binds its unique response plan.
        # The same report pin cannot be reused under a different cell
        # or role. Missing evidence retains its explicit null.
        for field in ("reference_report_sha256", "comparison_report_sha256",
                      "paired_report_sha256", "policy_report_sha256"):
            if row[field] is not None:
                pin = qual.digest(row[field])
                qual.require(pin not in pins, "detached native child receipt pin reused")
                pins.add(pin)
    qual.require(keys == sorted(set(keys)), "detached native child response order differs")
    _summary(view["overall"])
    for arm in qual.array(view["by_arm"], bundle.cohort.MAX_ARMS, 2):
        _summary(arm, arm=True)


def _lock(scope, p):
    if scope == "matched":
        _fields(p, (*LOCK_REPORT_PINS, *LOCK_FALSE, *MATCHED_LOCK_FIELDS))
        _pins(p, LOCK_REPORT_PINS)
        _boundary(p, {"limitations": list(bundle.retained.STAGE_LIMITATIONS)})
        _false(p, LOCK_FALSE)
    else:
        _fields(p, (*LOCK_REPORT_PINS, *PROTECTED_PINS, *LOCK_FALSE,
                    "provider_training_contamination_excluded", *PROTECTED_LOCK_FIELDS))
        _pins(p, (*LOCK_REPORT_PINS, *PROTECTED_PINS))
        _false(p, (*LOCK_FALSE, "provider_training_contamination_excluded"))
        _partition_views(p["by_partition"], ("response_plan_status_counts",))


def _report(scope, p):
    pins = (*LOCK_REPORT_PINS, "pre_reference_artifact_lock_sha256", "canonical_cohort_report_sha256")
    if scope == "matched":
        flags = (*REPORT_FALSE, "independence_verified")
        _fields(p, (*pins, *flags, *VIEW_FIELDS, "limitations"))
        _pins(p, pins)
        _false(p, flags)
        views = [p]
    else:
        flags = (*REPORT_FALSE, "qualification_and_external_pooled",
                 "provider_training_contamination_excluded", "reviewer_blinding_verified")
        _fields(p, (*pins, *PROTECTED_PINS, *flags, *PROTECTED_REPORT_FIELDS, "limitations"))
        _pins(p, (*pins, *PROTECTED_PINS, "separation_report_sha256"))
        _false(p, flags)
        clear = _bool(p["declared_split_metadata_checks_clear"])
        qual.require(p["diagnostic_only_due_to_detected_or_unknown_split_metadata"] is (not clear),
                     "detached separation diagnostic differs")
        views = _partition_views(p["by_partition"], VIEW_FIELDS)
    native = bundle.retained if scope == "matched" else bundle.protected
    _boundary(p, {"limitations": list(native.REPORT_LIMITATIONS)})
    child_pins = set()
    for view in views:
        _report_view(view, child_pins)


def _routing_view(view):
    for arm in qual.array(view["by_target_arm"], bundle.cohort.MAX_ARMS, 2):
        _fields(arm, ROUTING_ARM)
        _fields(arm["domains"], bundle.routing.DOMAINS)
        for domain in arm["domains"].values():
            _fields(domain, ("known_task_count", "policy_results", "paired_policy_results"))
            limit = bundle.retained.routing.MAX_POLICIES
            for row in qual.array(domain["policy_results"], limit, 1):
                _fields(row, ROUTING_POLICY)
                for event in qual.array(row["events"], len(bundle.routing.EVENTS), len(bundle.routing.EVENTS)):
                    _fields(event, ROUTING_EVENT)
            for pair in qual.array(domain["paired_policy_results"], limit*(limit-1)//2):
                _fields(pair, ("first_policy", "second_policy", "events"))
                for event in qual.array(pair["events"], len(bundle.routing.EVENTS), len(bundle.routing.EVENTS)):
                    _fields(event, PAIRED_EVENT)
    n = bundle.cohort.MAX_ARMS
    for pair in qual.array(view["matched_target_arm_diagnostics"], n*(n-1)//2):
        _fields(pair, ("first_arm", "second_arm", "planned_matched_group_count", "domains",
                       "causal_comparison_established"))
        _fields(pair["domains"], bundle.routing.DOMAINS)
        for records in pair["domains"].values():
            for record in qual.array(records, bundle.retained.routing.MAX_POLICIES, 1):
                _fields(record, ("policy_id", "events"))
                for event in qual.array(record["events"], len(bundle.routing.EVENTS), len(bundle.routing.EVENTS)):
                    _fields(event, MATCHED_ARM_EVENT)


def _supplement(scope, role, p):
    if role == "group_routing":
        boundary = {**bundle.routing._authority(), "target_arms_pooled": False,
                    "limitations": bundle.routing._limitations()}
        view = ROUTING_VIEW
    elif role == "group_integrity":
        boundary = bundle.integrity._boundary()
        view = INTEGRITY_VIEW
    else:
        boundary = bundle.lineage._boundary()
        view = LINEAGE_VIEW
    if scope == "matched":
        pins = MATCHED_SUPPLEMENT_PINS
        extras = () if role == "source_lineage" else ("retained_report_sha256",)
        pins = (*pins, *extras)
        _fields(p, (*pins, *view, *boundary,
                    *(("declared_group_count",) if role == "group_routing" else ())))
        _pins(p, pins)
        views = [p]
        if role == "group_routing":
            qual.integer(p["declared_group_count"], 0, bundle.cohort.MAX_UNITS)
    else:
        pins = PROTECTED_SUPPLEMENT_PINS
        if role == "source_lineage":
            extras = ("protected_planned_response_count", "cross_protected_partition_overlap",
                      "cross_protected_partition_shared_version_differences")
            boundary = {**boundary, "qualification_and_external_pooled": False,
                        "separation_attestation_audit_replayed": False, "development_catalogs_inspected": False}
        else:
            pins = (*pins, "protected_report_sha256", "separation_report_sha256")
            extras = ("declared_split_metadata_checks_clear", "diagnostic_only_due_to_detected_or_unknown_split_metadata")
            boundary = {**boundary, "qualification_and_external_pooled": False}
            clear = _bool(p["declared_split_metadata_checks_clear"])
            qual.require(p["diagnostic_only_due_to_detected_or_unknown_split_metadata"] is (not clear),
                         "detached separation diagnostic differs")
        _fields(p, (*pins, *extras, "nonprotected_cells_excluded", "by_partition", *boundary))
        _pins(p, pins)
        views = _partition_views(p["by_partition"], view)
    _boundary(p, boundary)
    if role == "group_routing":
        for value in views:
            _routing_view(value)


def check(scope, role, value):
    """Check a decoded role after its native schema and pin have been checked.

    The manifest and attachment already have exact field checks in the
    native export inspector. Handoff views are reconstructed there.
    Do not introduce a second parser for their scientific content.
    """
    qual.require(scope in ("matched", "protected"), "unknown detached study scope")
    p = value["payload"]
    if role == "pre_reference_lock":
        _lock(scope, p)
    elif role == "original_report":
        _report(scope, p)
    elif role in ("group_routing", "group_integrity", "source_lineage"):
        _supplement(scope, role, p)
    elif role == "handoff_design":
        _fields(p, ("scope", "cohort_design_sha256", "study_design_sha256", "spec"))
        qual.require(p["scope"] == scope, "detached handoff design scope differs")
        _pins(p, ("cohort_design_sha256", "study_design_sha256"))
        bundle.handoff._spec(p["spec"])
    elif role == "handoff":
        _fields(p, HANDOFF_FIELDS)
        _pins(p, ("handoff_design_sha256", "cohort_design_sha256", "cohort_inventory_sha256",
                  "pre_reference_artifact_lock_sha256", "base_report_sha256"))
        qual.require(p["scope"] == scope, "detached handoff scope differs")
        if scope == "protected":
            qual.digest(p["separation_report_sha256"])
            _bool(p["declared_split_metadata_checks_clear"])
        else:
            qual.require(all(p[name] is None for name in ("separation_report_sha256",
                         "nonprotected_cells_excluded", "declared_split_metadata_checks_clear")),
                         "matched detached handoff contains separation metadata")
        _false(p, (*RESEARCH_FALSE, "actual_provider_execution_verified",
                   "prospective_registration_verified", "qualification_and_external_pooled", "target_arms_pooled"))
        qual.require(p["classification"] == "restricted_research_metadata", "invalid detached classification")
        _limitations(p["limitations"])
        for component in qual.array(p["components"], len(bundle.COMPONENTS), len(bundle.COMPONENTS)):
            _fields(component, ("component", "status", "receipt_sha256", "required"))
    else:
        qual.require(role in ("input_manifest", "reference_attachment"), "unknown detached native role")
