"""Detached reference-revision sensitivity without reconstructing labels.

Reuse the native historical pair gate and native aggregate metric tables.
For each target arm and semantic task domain, derive scalar bounds from
reference margins, fixed evaluator-output strata, fixed policy-route
strata and, when disclosed, response-level reference margins. Intersect
necessary intervals, then sum disjoint arms. These are outer bounds,
not joint identified transition tables or statistical confidence limits.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_aggregates as aggregates
from . import citation_retained_detached_pair as pair
from . import citation_retained_detached_revision_bounds as bounds
from . import citation_retained_study_export as export

SCHEMA = "citation-retained-detached-revision-sensitivity/1"
LIMITATIONS = (
    "Both supplied native detached transports and the fixed historical pair constraints were inspected.",
    "Reference transition bounds use disclosed marginal counts, not individual assignments.",
    "Unknown is a distinct reference status, not an imputed adverse or nonadverse label.",
    "Each fixed outcome stratum has exact scalar transportation bounds; overlapping constraints are intersected.",
    "The resulting outer ranges need not be jointly attainable and are not confidence intervals.",
    "Different reference commitments do not imply different labels; matching commitments preserve disclosed reference identity.",
    "Protected partitions and target arm views retain their own denominators; tasks are not independent patients.",
    "No later reference is selected as truth, and original scientific replay remains necessary.",
)


def _marginal(counts, outcome):
    return {ref: counts[ref, outcome] for ref in aggregates.ev.REFERENCES}


def _conditioned(previous, current, outcomes, identical):
    records = []
    for outcome in outcomes:
        old, new = _marginal(previous, outcome), _marginal(current, outcome)
        record = bounds.bounds(old, new, identical_reference_commitment=identical)
        records.append({"fixed_outcome": outcome, **record})
    return records, bounds.summed(records)


def _count_rows(rows, field):
    return sum(row[field] for row in rows)


def _reference_status_counts(rows):
    return dict(sorted(Counter(row["reference_status"] for row in rows).items()))


def _reference_identity(row):
    return tuple(row[field] for field in pair.REFERENCE_FIELDS)


def _unchanged_cells(left, right):
    previous = export._cell_index(left)
    current = export._cell_index(right)
    qual.require(set(previous) == set(current), "detached revision response roster differs")
    changed, unchanged, unknown = [], [], []
    for key in sorted(previous):
        a, b = previous[key], current[key]
        if a["planned_task_counts"] is None:
            qual.require(b["planned_task_counts"] is None,
                         "detached revision changed unknown task roster")
            unknown.append(key)
        elif _reference_identity(a) == _reference_identity(b):
            unchanged.append(key)
        else:
            changed.append(key)
    return previous, current, unchanged, changed, unknown


def _cell_metadata(left, right):
    previous, current, unchanged, changed, unknown = _unchanged_cells(left, right)
    return {
        "planned_response_count": len(previous),
        "unknown_task_roster_response_count": len(unknown),
        "known_task_roster_response_count": len(unchanged) + len(changed),
        "same_reference_commitment_response_count": len(unchanged),
        "different_reference_commitment_response_count": len(changed),
        "previous_reference_status_counts": _reference_status_counts(left),
        "current_reference_status_counts": _reference_status_counts(right),
        "known_tasks_with_same_reference_commitment": {
            d: sum(previous[k]["planned_task_counts"][d] for k in unchanged)
            for d in aggregates.ev.DOMAINS
        },
        "known_tasks_with_different_reference_commitment": {
            d: sum(previous[k]["planned_task_counts"][d] for k in changed)
            for d in aggregates.ev.DOMAINS
        },
    }


def _integrity_cell_bounds(previous, current, domain, old_integrity, new_integrity):
    """Use exact per-response margins only if the optional supplement exists."""
    if old_integrity is None:
        qual.require(new_integrity is None, "detached revision integrity availability differs")
        return None
    old = export._cell_index(old_integrity)
    new = export._cell_index(new_integrity)
    qual.require(set(old) == set(new) == set(previous) == set(current),
                 "detached revision integrity roster differs")
    records = []
    for key in sorted(old):
        a, b = old[key], new[key]
        row, other = previous[key], current[key]
        if row["planned_task_counts"] is None:
            qual.require(a["reference_counts"] is None and b["reference_counts"] is None,
                         "unknown task roster has detached reference margins")
            continue
        x = a["reference_counts"]["binary_reference_counts"][domain]
        y = b["reference_counts"]["binary_reference_counts"][domain]
        record = bounds.bounds(x, y, identical_reference_commitment=
                               _reference_identity(row) == _reference_identity(other))
        qual.require(record["planned_task_count"] == row["planned_task_counts"][domain],
                     "detached per-response revision denominator differs")
        records.append(record)
    return records


def _restrict_changed_capacity(intervals, changed_count, n):
    """No off-diagonal transition can occur on unchanged reference tasks."""
    out = dict(intervals)
    for a, b in bounds.PAIRS:
        key = ("cell", a, b)
        lo, hi = out[key]
        if a != b:
            hi = min(hi, changed_count)
        qual.require(lo <= hi, "detached label changes exceed changed reference commitment capacity")
        out[key] = lo, hi
    for name, event in bounds.EVENTS.items():
        key = ("event", name)
        lo, hi = out[key]
        if all(a != b for a, b in event):
            hi = min(hi, changed_count)
        qual.require(0 <= lo <= hi <= n, "detached event exceeds changed reference commitment capacity")
        out[key] = lo, hi
    return out


def _domain(previous, current, domain, metadata, children, integrity):
    n = previous["tasks"][domain]
    changed = metadata["known_tasks_with_different_reference_commitment"][domain]
    same = metadata["known_tasks_with_same_reference_commitment"][domain]
    qual.require(same + changed == n == current["tasks"][domain],
                 "detached revision task denominator differs")
    identical = changed == 0
    base = bounds.bounds(dict(previous["references"][domain]),
                         dict(current["references"][domain]),
                         identical_reference_commitment=identical)
    candidates = [bounds.intervals(base)]
    models, policies = [], []
    for ident in sorted(previous["models"]):
        records, summed = _conditioned(previous["model_cells"][ident, domain],
                                      current["model_cells"][ident, domain],
                                      aggregates.ev.PREDICTIONS, identical)
        candidates.append(summed)
        models.append({
            "evaluator_id": ident,
            "identity_sha256": previous["models"][ident],
            "fixed_prediction_strata": records,
            "stratified_count_ranges": bounds.projection(summed),
        })
    for ident in sorted(previous["policies"]):
        records, summed = _conditioned(previous["policy_cells"][ident, domain],
                                      current["policy_cells"][ident, domain],
                                      aggregates.routing.ROUTES, identical)
        candidates.append(summed)
        policies.append({
            "policy_id": ident,
            "rule": previous["policies"][ident],
            "fixed_route_strata": records,
            "stratified_count_ranges": bounds.projection(summed),
        })
    per_cell = _integrity_cell_bounds(*children, domain, *integrity)
    per_cell_projection = None
    if per_cell is not None:
        qual.require(sum(r["planned_task_count"] for r in per_cell) == n,
                     "detached response-level revision task sum differs")
        for field in ("previous_reference_counts", "current_reference_counts"):
            counts = Counter()
            for row in per_cell:
                counts.update(row[field])
            qual.require(dict(counts) == base[field] or
                         all(counts[label] == base[field][label] for label in bounds.LABELS),
                         "detached per-response reference margins differ from native aggregate")
        summed = bounds.summed(per_cell)
        candidates.append(summed)
        per_cell_projection = {
            "known_response_count": len(per_cell),
            "stratified_count_ranges": bounds.projection(summed),
        }
    outer = _restrict_changed_capacity(bounds.intersect(candidates, n), changed, n)
    return {
        "planned_task_count": n,
        "same_reference_commitment_task_count": same,
        "different_reference_commitment_task_count": changed,
        "marginal_only": base,
        "by_fixed_evaluator_prediction": models,
        "by_fixed_policy_route": policies,
        "by_response_reference_margins": per_cell_projection,
        "constraint_family_count": len(candidates),
        "combined_necessary_outer_count_ranges": bounds.projection(outer),
        "joint_transition_assignment_established": False,
    }


def _coordinates(view):
    return bounds.intervals(view["combined_necessary_outer_count_ranges"])


def _sum_arm_constraints(overall, arms):
    """Tighten overall bounds by the disjoint target-arm decomposition."""
    for domain in aggregates.ev.DOMAINS:
        target = overall["domains"][domain]
        rows = [arm["domains"][domain] for arm in arms]
        n = target["planned_task_count"]
        qual.require(sum(row["planned_task_count"] for row in rows) == n,
                     "detached revision target arm task sum differs")
        combined = bounds.summed([r["combined_necessary_outer_count_ranges"] for r in rows])
        target["disjoint_arm_count_ranges"] = bounds.projection(combined)
        target["combined_necessary_outer_count_ranges"] = bounds.projection(
            bounds.intersect([_coordinates(target), combined], n))


def _summary(old, new, old_rows, new_rows, old_integrity, new_integrity):
    previous, current = aggregates._summary(old), aggregates._summary(new)
    aggregates._same_roster(previous, current)
    qual.require(previous["tasks"] == current["tasks"],
                 "detached revision aggregate task roster differs")
    metadata = _cell_metadata(old_rows, new_rows)
    qual.require(previous["known"] == current["known"] == metadata["known_task_roster_response_count"],
                 "detached revision response denominator differs")
    children = (export._cell_index(old_rows), export._cell_index(new_rows))
    return {
        **metadata,
        "domains": {domain: _domain(previous, current, domain, metadata, children,
                                    (old_integrity, new_integrity))
                    for domain in aggregates.ev.DOMAINS},
    }


def _arm_rows(rows, ident):
    if rows is None:
        return None
    return [row for row in rows if row["arm_id"] == ident]


def _view(partition, old, new, old_integrity, new_integrity):
    old_rows, new_rows = old["children"], new["children"]
    a = None if old_integrity is None else old_integrity["cells"]
    b = None if new_integrity is None else new_integrity["cells"]
    overall = _summary(old["overall"], new["overall"], old_rows, new_rows, a, b)
    previous = pair.bundle.handoff._named(old["by_arm"], "arm_id")
    current = pair.bundle.handoff._named(new["by_arm"], "arm_id")
    qual.require(set(previous) == set(current), "detached revision target arm roster differs")
    arms = []
    for ident in sorted(previous):
        summary = _summary(previous[ident], current[ident],
                           _arm_rows(old_rows, ident), _arm_rows(new_rows, ident),
                           _arm_rows(a, ident), _arm_rows(b, ident))
        arms.append({"arm_id": ident, **summary})
    _sum_arm_constraints(overall, arms)
    return {"partition": partition, "overall": overall, "by_arm": arms}


def _from_verified(previous_index, previous_files, current_index, current_files, comparison):
    scope = comparison["payload"]["scope"]
    left = pair._view_index(scope, previous_files["original_report"]["payload"])
    right = pair._view_index(scope, current_files["original_report"]["payload"])
    a = b = {}
    if "group_integrity" in previous_files:
        a = pair._view_index(scope, previous_files["group_integrity"]["payload"])
        b = pair._view_index(scope, current_files["group_integrity"]["payload"])
        qual.require(set(a) == set(b) == set(left), "detached revision integrity partition roster differs")
    views = [_view(part, left[part], right[part], a.get(part), b.get(part))
             for part in left]
    return qual.seal(SCHEMA, {
        "scope": scope,
        "previous_index_sha256": previous_index["sha256"],
        "current_index_sha256": current_index["sha256"],
        "native_pair_inspection_sha256": comparison["sha256"],
        "input_manifest_sha256": comparison["payload"]["input_manifest_sha256"],
        "prepared_sha256": comparison["payload"]["prepared_sha256"],
        "pre_reference_lock_sha256": comparison["payload"]["pre_reference_lock_sha256"],
        "response_reference_margins_supplied": bool(a),
        "views": views,
        "both_detached_transports_inspected": True,
        "native_pair_constraints_checked": True,
        "individual_reference_transitions_reconstructed": False,
        "joint_transition_assignment_established": False,
        "statistical_confidence_intervals_computed": False,
        "qualification_and_external_pooled": False,
        "previous_reference_superseded": False,
        "current_reference_selected_as_truth": False,
        "original_bundles_independently_replayed": False,
        "actual_provider_execution_verified": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def report(previous_index, previous_pin, previous_files, current_index, current_pin, current_files):
    comparison = pair.inspect(previous_index, previous_pin, previous_files,
                              current_index, current_pin, current_files)
    return _from_verified(previous_index, previous_files, current_index, current_files, comparison)


def verify(previous_index, previous_pin, previous_files, current_index, current_pin, current_files,
           receipt, receipt_pin):
    qual.open_envelope(receipt, SCHEMA, receipt_pin)
    expected = report(previous_index, previous_pin, previous_files,
                      current_index, current_pin, current_files)
    pair._equal(expected, receipt, "detached revision sensitivity does not replay")
    return expected
