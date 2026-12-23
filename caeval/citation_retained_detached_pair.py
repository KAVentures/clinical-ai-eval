"""Historical detached transport comparison for one frozen retained study.

Both original detached exports must independently pass transport
inspection. This module checks invariants that remain fixed when the
physician reference attachment changes. It never replays raw responses,
assigns labels, computes per-task reference transitions or establishes
that equal aggregate margins imply equal individual predictions.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_export as export
from . import citation_retained_detached_aggregates as aggregates

SCHEMA = "citation-retained-detached-pair-inspection/1"
IMMUTABLE_ROLES = ("input_manifest", "pre_reference_lock", "handoff_design")
FIXED_CELL_FIELDS = ("unit_id", "arm_id", "group_id", "response_plan_status", "planned_task_counts")
REFERENCE_FIELDS = ("reference_status", "reference_report_sha256")
CHILD_PINS = ("comparison_report_sha256", "paired_report_sha256", "policy_report_sha256")
ROUTING_ARM_FIELDS = ("planned_declared_group_count", "planned_response_cell_count",
                      "response_cells_with_known_task_roster", "groups_with_complete_response_task_rosters",
                      "groups_with_no_known_response_task_roster")
ROUTING_POLICY_FIELDS = ("known_task_route_counts", "groups_with_at_least_one_known_task_routed",
                         "groups_with_unknown_response_task_roster", "actual_clinician_minutes_measured")


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _index_links(previous, current):
    a, b = previous["payload"], current["payload"]
    for field in ("scope", "input_manifest_sha256", "prepared_sha256"):
        qual.require(a[field] == b[field], "detached snapshots do not share frozen study")
    return a["scope"]


def preflight_indexes(previous, previous_pin, current, current_pin):
    """Reject inconsistent pinned historical commitments before member reads.

    Index integrity is not evidence of original study execution. The caller
    must still verify both complete transports and compare their native
    receipts. This check is intentionally limited to commitments already
    present in the two indexes and never opens a member.
    """
    left, first = export._index_header(previous, previous_pin)
    right, second = export._index_header(current, current_pin)
    scope = _index_links(previous, current)
    qual.require(set(first) == set(second), "detached selected component rosters differ")
    for role in (*IMMUTABLE_ROLES, "source_lineage"):
        if role in first:
            _equal(first[role], second[role], "detached frozen native commitment differs")
    # The required-component selection and status belong to the frozen
    # handoff design, not to the evolving reference attachment.
    for field in ("missing_required_components", "all_required_components_replayed"):
        _equal(left[field], right[field], "detached historical component status differs")
    same_attachment = left["reference_attachment_sha256"] == right["reference_attachment_sha256"]
    same_result = left["study_result_sha256"] == right["study_result_sha256"]
    # A canonical result binds its attachment and the complete fixed
    # preparation. Equal attachment inputs must replay deterministically.
    qual.require(same_attachment == same_result,
                 "detached historical attachment and result commitments disagree")
    if same_attachment:
        for role in sorted(first):
            _equal(first[role], second[role], "identical detached attachment has different member commitment")
    return scope


def _attachment_links(scope, previous, current):
    """Only the evidence commitment may change between reference snapshots."""
    a, b = previous["payload"], current["payload"]
    qual.require(a["prepared_sha256"] == b["prepared_sha256"] and a["scope"] == b["scope"] == scope,
                 "detached reference snapshots differ in preparation")
    if scope == "protected":
        qual.require(a["separation_receipt_sha256"] == b["separation_receipt_sha256"],
                     "detached protected separation report differs")
        _equal([row for row in a["entries"] if row["role"] != "evidence"],
               [row for row in b["entries"] if row["role"] != "evidence"],
               "detached protected separation commitments differ")


def _fixed_receipts(scope, a, b):
    qual.require(set(a) == set(b), "detached selected component rosters differ")
    for role in IMMUTABLE_ROLES:
        _equal(a[role], b[role], "detached frozen native receipt differs")
    if "source_lineage" in a:
        _equal(a["source_lineage"], b["source_lineage"],
               "detached reference-free source lineage differs")
    _attachment_links(scope, a["reference_attachment"], b["reference_attachment"])
    if a["reference_attachment"]["sha256"] == b["reference_attachment"]["sha256"]:
        for role in sorted(a):
            _equal(a[role], b[role], "identical detached attachment has different native receipt")


def _view_index(scope, report):
    if scope == "matched":
        return {None: report}
    return bundle.handoff._partitions(report)


def _select(row, fields):
    return {field: row[field] for field in fields}


def _fixed_integrity(a, b):
    """Plan counts do not depend on physician reference revisions."""
    left, right = export._cell_index(a["cells"]), export._cell_index(b["cells"])
    qual.require(set(left) == set(right), "detached historical integrity cell roster differs")
    for key in left:
        previous, current = left[key], right[key]
        fields = ("unit_id", "arm_id", "group_id", "response_plan_status", "plan_sha256", "plan_counts")
        _equal(_select(previous, fields), _select(current, fields),
               "detached historical integrity plan metadata differs")
        if _select(previous, REFERENCE_FIELDS) == _select(current, REFERENCE_FIELDS):
            _equal(_select(previous, ("reference_counts", "events")),
                   _select(current, ("reference_counts", "events")),
                   "unchanged detached reference has different integrity cell projection")


def _fixed_routing(a, b):
    """Group-level route counts are fixed by the retained policy outputs.

    Reference-dependent adverse/nonadverse events and paired state masks
    can legitimately change. Do not equate group route counts with the
    group identities or individual task decisions.
    """
    left = bundle.handoff._named(a["by_target_arm"], "arm_id")
    right = bundle.handoff._named(b["by_target_arm"], "arm_id")
    qual.require(set(left) == set(right), "detached historical routing arm roster differs")
    for arm in left:
        x, y = left[arm], right[arm]
        _equal(_select(x, ROUTING_ARM_FIELDS), _select(y, ROUTING_ARM_FIELDS),
               "detached historical routing group denominator differs")
        qual.require(set(x["domains"]) == set(y["domains"]), "detached historical routing domain roster differs")
        for domain in x["domains"]:
            p, q = x["domains"][domain], y["domains"][domain]
            _equal(p["known_task_count"], q["known_task_count"], "detached historical routing task denominator differs")
            policies = bundle.handoff._named(p["policy_results"], "policy_id")
            other = bundle.handoff._named(q["policy_results"], "policy_id")
            qual.require(set(policies) == set(other), "detached historical routing policy roster differs")
            for ident in policies:
                _equal(_select(policies[ident], ROUTING_POLICY_FIELDS),
                       _select(other[ident], ROUTING_POLICY_FIELDS),
                       "detached historical group route counts differ")


def _fixed_supplement_projections(scope, a, b):
    for role, compare in (("group_integrity", _fixed_integrity), ("group_routing", _fixed_routing)):
        if role not in a:
            continue
        left = _view_index(scope, a[role]["payload"])
        right = _view_index(scope, b[role]["payload"])
        qual.require(set(left) == set(right), "detached historical supplement partition roster differs")
        for partition in left:
            compare(left[partition], right[partition])


def _fixed_cells(a, b):
    left, right = export._cell_index(a["children"]), export._cell_index(b["children"])
    qual.require(set(left) == set(right), "detached historical response cell roster differs")
    for key in left:
        _equal({field: left[key][field] for field in FIXED_CELL_FIELDS},
               {field: right[key][field] for field in FIXED_CELL_FIELDS},
               "detached historical fixed response metadata differs")
        if _select(left[key], REFERENCE_FIELDS) == _select(right[key], REFERENCE_FIELDS):
            _equal(_select(left[key], CHILD_PINS), _select(right[key], CHILD_PINS),
                   "unchanged detached reference has different child report pins")
    return len(left)


def _fixed_margins(a, b):
    """Compare native contingency-table margins, not individual assignments."""
    left, right = aggregates._summary(a), aggregates._summary(b)
    aggregates._same_roster(left, right)
    qual.require(left["known"] == right["known"] and left["tasks"] == right["tasks"],
                 "detached historical task denominator differs")
    for key, counts in left["model_cells"].items():
        other = right["model_cells"][key]
        qual.require(aggregates._outcomes(counts, aggregates.ev.PREDICTIONS) ==
                     aggregates._outcomes(other, aggregates.ev.PREDICTIONS),
                     "detached historical prediction margins differ")
    for key, counts in left["policy_cells"].items():
        other = right["policy_cells"][key]
        qual.require(aggregates._outcomes(counts, aggregates.routing.ROUTES) ==
                     aggregates._outcomes(other, aggregates.routing.ROUTES),
                     "detached historical policy route margins differ")
    for ident, (counts, missing, parse) in left["inventories"].items():
        current = right["inventories"][ident]
        qual.require(aggregates._same_counts(counts, current[0])
                     and missing == current[1] and aggregates._same_counts(parse, current[2]),
                     "detached historical artifact inventory differs")
    return {"known_task_roster_response_count": left["known"],
            "planned_task_counts_on_known_rosters": dict(left["tasks"]),
            "evaluator_domain_margins_checked": len(left["model_cells"]),
            "policy_domain_margins_checked": len(left["policy_cells"]),
            "artifact_inventory_margins_checked": len(left["inventories"])}


def _fixed_view(partition, a, b):
    n = _fixed_cells(a, b)
    overall = _fixed_margins(a["overall"], b["overall"])
    left = bundle.handoff._named(a["by_arm"], "arm_id")
    right = bundle.handoff._named(b["by_arm"], "arm_id")
    qual.require(set(left) == set(right), "detached historical target arm roster differs")
    arms = [{"arm_id": ident, **_fixed_margins(left[ident], right[ident])} for ident in sorted(left)]
    return {"partition": partition, "planned_response_count": n, "overall": overall, "by_arm": arms}


def _inspect_verified(previous_index, previous_files, current_index, current_files):
    """Internal composition after both complete transport inspections."""
    scope = _index_links(previous_index, current_index)
    _fixed_receipts(scope, previous_files, current_files)
    _fixed_supplement_projections(scope, previous_files, current_files)
    a = _view_index(scope, previous_files["original_report"]["payload"])
    b = _view_index(scope, current_files["original_report"]["payload"])
    qual.require(set(a) == set(b), "detached historical partition roster differs")
    views = [_fixed_view(part, a[part], b[part]) for part in a]
    left, right = previous_index["payload"], current_index["payload"]
    return qual.seal(SCHEMA, {
        "scope": scope, "input_manifest_sha256": left["input_manifest_sha256"],
        "prepared_sha256": left["prepared_sha256"],
        "pre_reference_lock_sha256": previous_files["pre_reference_lock"]["sha256"],
        "previous_index_sha256": previous_index["sha256"],
        "current_index_sha256": current_index["sha256"],
        "previous_reference_attachment_sha256": left["reference_attachment_sha256"],
        "current_reference_attachment_sha256": right["reference_attachment_sha256"],
        "previous_study_result_sha256": left["study_result_sha256"],
        "current_study_result_sha256": right["study_result_sha256"],
        "same_reference_attachment": left["reference_attachment_sha256"] == right["reference_attachment_sha256"],
        "same_study_result": left["study_result_sha256"] == right["study_result_sha256"],
        "views": views,
        "both_detached_transports_inspected": True,
        "fixed_native_receipts_equal": True,
        "fixed_aggregate_prediction_and_route_margins_equal": True,
        "individual_predictions_independently_replayed": False,
        "individual_reference_transitions_reconstructed": False,
        "original_bundles_independently_replayed": False,
        "chronological_order_independently_verified": False,
        "qualification_and_external_pooled": False,
        "previous_reference_superseded": False,
        "current_reference_selected_as_truth": False,
        "actual_provider_execution_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "Both detached transports and their original fixed native commitments were checked.",
            "Only aggregate prediction and routing margins and retained inventory counts are compared.",
            "Equal margins do not establish equal task-level outputs or true reference labels.",
            "Original locked inputs and full native reference revision replay are required for individual transitions.",
            "No chronology, clinical qualification, or deployment authorization is established.",
        ],
    })


def inspect(previous_index, previous_pin, previous_files, current_index, current_pin, current_files):
    """Check two pinned detached transports without loading raw study inputs."""
    preflight_indexes(previous_index, previous_pin, current_index, current_pin)
    export.inspect(previous_index, previous_pin, previous_files)
    export.inspect(current_index, current_pin, current_files)
    return _inspect_verified(previous_index, previous_files, current_index, current_files)


def verify(previous_index, previous_pin, previous_files, current_index, current_pin, current_files,
           receipt, receipt_pin):
    qual.open_envelope(receipt, SCHEMA, receipt_pin)
    expected = inspect(previous_index, previous_pin, previous_files, current_index, current_pin, current_files)
    _equal(expected, receipt, "detached historical inspection does not replay")
    return expected
