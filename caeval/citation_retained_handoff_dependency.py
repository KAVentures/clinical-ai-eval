"""Dependency reconciliation between historical retained research handoffs.

Both handoffs and the original reference revision are independently
replayed on one immutable collection and evaluator artifact lock. This
projection distinguishes reference-dependent diagnostics from the
reference-free source lineage receipt. It never invalidates institutional
claims, supersedes earlier evidence or selects a reference as truth.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_retained_cohort_handoff as handoff
from . import citation_retained_reference_revision as revision
from . import citation_research_separation as separation
from . import citation_evaluator_comparison as ev

REPORT = "citation-retained-handoff-reference-dependency/1"
REFERENCE_DEPENDENT = ("group_routing", "group_integrity")
REFERENCE_FREE = ("source_lineage",)
CHANGES = ("unchanged", "changed", "newly_supplied", "no_longer_supplied", "neither_supplied")


def _snapshot(row):
    qual.fields(row, ("evidence", "base_report", "base_report_sha256", "supplements",
                      "handoff", "handoff_sha256"))
    qual.digest(row["base_report_sha256"])
    qual.digest(row["handoff_sha256"])
    return row


def _index(rows, key, label):
    values = {}
    for row in rows:
        ident = key(row)
        qual.require(ident not in values, "duplicate " + label)
        values[ident] = row
    return values


def _changed(old, new):
    if old is None and new is None:
        return "neither_supplied"
    if old is None:
        return "newly_supplied"
    if new is None:
        return "no_longer_supplied"
    return "unchanged" if old == new else "changed"


def _components(previous, current, base_changed):
    first = _index(previous["components"], lambda r: r["component"], "handoff component")
    second = _index(current["components"], lambda r: r["component"], "handoff component")
    qual.require(set(first) == set(second) == set(handoff.COMPONENTS),
                 "handoff component roster differs")
    rows = []
    for name in handoff.COMPONENTS:
        a, b = first[name], second[name]
        qual.require(a["required"] == b["required"], "handoff requirement roster changed")
        x, y = a["receipt_sha256"], b["receipt_sha256"]
        change = _changed(x, y)
        if name in REFERENCE_FREE:
            # Same immutable artifact lock => same reference-free lineage
            # computation, when both receipts are supplied.
            qual.require(change != "changed", "reference-free receipt changed under same lock")
        elif base_changed and x is not None and y is not None:
            # These canonical projections bind the base report digest.
            qual.require(change == "changed", "reference-dependent receipt did not bind revised report")
        elif not base_changed:
            qual.require(change != "changed", "same base report yielded different component")
        rows.append({
            "component": name, "required": a["required"],
            "dependency": "reference_dependent" if name in REFERENCE_DEPENDENT else "reference_free",
            "previous_receipt_sha256": x, "current_receipt_sha256": y,
            "receipt_change": change, "previous_status": a["status"], "current_status": b["status"],
            "earlier_receipt_still_replays_for_earlier_evidence": x is not None,
            "earlier_receipt_reusable_for_current_base": (
                None if x is None else name in REFERENCE_FREE or not base_changed),
            "replay_missing_for_current_handoff": y is None,
            "reference_revision_requires_new_component_replay": name in REFERENCE_DEPENDENT and base_changed,
            "current_component_independently_replayed": y is not None,
        })
    return rows


def _fixed_roster(previous, current, diagnostics):
    for field in ("planned_response_count", "known_task_roster_response_count"):
        qual.require(previous[field] == current[field] == diagnostics["overall"][field],
                     "handoff dependency response denominator differs")
    task_counts = {d: diagnostics["overall"]["domains"][d]["planned_task_count"] for d in ev.DOMAINS}
    qual.require(previous["known_task_counts"] == current["known_task_counts"] == task_counts,
                 "handoff dependency task denominator differs")
    # Use the original reference revision's exact attachment transitions
    # to reconcile both handoff marginals, not an inferred clinical score.
    transitions = diagnostics["overall"]["reference_attachment_transitions"]
    for side, prior in (("previous", previous), ("current", current)):
        counts = Counter()
        for row in transitions:
            counts[row[side]] += row["count"]
        qual.require(dict(counts) == prior["reference_status_counts"],
                     "handoff dependency reference marginal differs")
    return task_counts


def _cell(row):
    changes = {d: row["domains"][d]["changed_binary_label_count"] for d in ev.DOMAINS} if row["domains"] else None
    reversals = {d: row["domains"][d]["reversed_determinate_label_count"] for d in ev.DOMAINS} if row["domains"] else None
    report_change = row["reference_report_change"]
    return {
        "unit_id": row["unit_id"], "arm_id": row["arm_id"], "group_id": row["group_id"],
        "previous_reference_status": row["previous_reference_status"],
        "current_reference_status": row["current_reference_status"],
        "reference_report_change": report_change,
        "review_submission_roster_change": row["review_submission_roster_change"],
        "binary_label_change_counts": changes, "determinate_label_reversal_counts": reversals,
        "comparison_report_changed": _changed(row["previous_comparison_report_sha256"],
                                              row["current_comparison_report_sha256"]),
        "policy_report_changed": _changed(row["previous_policy_report_sha256"],
                                         row["current_policy_report_sha256"]),
        "reference_evidence_changed": report_change in ("changed", "newly_supplied", "no_longer_supplied"),
        "reference_truth_selected": False,
    }


def _view(partition, previous, current, diagnostics):
    tasks = _fixed_roster(previous, current, diagnostics)
    a = _index(previous["by_arm"], lambda r: r["arm_id"], "previous arm")
    b = _index(current["by_arm"], lambda r: r["arm_id"], "current arm")
    c = _index(diagnostics["by_arm"], lambda r: r["arm_id"], "revision arm")
    qual.require(set(a) == set(b) == set(c), "handoff dependency arm roster differs")
    children = [_cell(row) for row in diagnostics["children"]]
    qual.require(len(_index(children, cohort._key, "revision cell")) == previous["planned_response_count"],
                 "handoff dependency cell roster differs")
    by_arm = []
    for ident in sorted(a):
        prior, now, diff = a[ident], b[ident], c[ident]
        known = _fixed_roster(prior, now, {"overall": diff})
        subset = [r for r in children if r["arm_id"] == ident]
        qual.require(len(subset) == prior["planned_response_count"], "handoff dependency arm cells differ")
        changes = {d: sum((r["binary_label_change_counts"] or {}).get(d, 0) for r in subset)
                   for d in ev.DOMAINS}
        reversals = {d: sum((r["determinate_label_reversal_counts"] or {}).get(d, 0) for r in subset)
                     for d in ev.DOMAINS}
        for domain in ev.DOMAINS:
            qual.require(changes[domain] == diff["domains"][domain]["changed_binary_label_count"] and
                         reversals[domain] == diff["domains"][domain]["reversed_determinate_label_count"],
                         "handoff dependency changed-label denominator differs")
        by_arm.append({
            "arm_id": ident, "planned_response_count": prior["planned_response_count"],
            "known_task_roster_response_count": prior["known_task_roster_response_count"],
            "known_task_counts": known,
            "responses_with_changed_reference_evidence": sum(r["reference_evidence_changed"] for r in subset),
            "binary_label_change_counts": changes, "determinate_label_reversal_counts": reversals,
            "previous_reference_status_counts": prior["reference_status_counts"],
            "current_reference_status_counts": now["reference_status_counts"],
        })
    return {
        "partition": partition, "planned_response_count": previous["planned_response_count"],
        "known_task_roster_response_count": previous["known_task_roster_response_count"],
        "known_task_counts": tasks,
        "responses_with_changed_reference_evidence": sum(r["reference_evidence_changed"] for r in children),
        "binary_label_change_counts": {d: sum(r["binary_label_change_counts"][d] for r in by_arm)
                                       for d in ev.DOMAINS},
        "determinate_label_reversal_counts": {d: sum(r["determinate_label_reversal_counts"][d] for r in by_arm)
                                              for d in ev.DOMAINS},
        "previous_reference_status_counts": previous["reference_status_counts"],
        "current_reference_status_counts": current["reference_status_counts"],
        "by_arm": by_arm, "cells": children,
    }


def _report(first, second, diff, handoff_design_pin):
    a, b, d = first["payload"], second["payload"], diff["payload"]
    fields = ("scope", "cohort_design_sha256", "cohort_inventory_sha256",
              "pre_reference_artifact_lock_sha256", "handoff_design_sha256",
              "separation_report_sha256", "declared_split_metadata_checks_clear",
              "nonprotected_cells_excluded")
    qual.require(all(a[k] == b[k] for k in fields), "handoff dependency frozen context differs")
    qual.require(a["handoff_design_sha256"] == handoff_design_pin,
                 "handoff dependency contract pin differs")
    qual.require(d["previous_report_sha256"] == a["base_report_sha256"] and
                 d["current_report_sha256"] == b["base_report_sha256"],
                 "reference revision and handoff base report pins differ")
    changed = a["base_report_sha256"] != b["base_report_sha256"]
    components = _components(a, b, changed)
    if a["scope"] == "protected":
        x = _index(a["views"], lambda r: r["partition"], "previous partition")
        y = _index(b["views"], lambda r: r["partition"], "current partition")
        z = _index(d["by_partition"], lambda r: r["partition"], "revision partition")
        qual.require(set(x) == set(y) == set(z) == set(separation.PROTECTED),
                     "handoff dependency protected partition roster differs")
        views = [_view(key, x[key], y[key], z[key]) for key in sorted(x)]
    else:
        qual.require(len(a["views"]) == len(b["views"]) == 1, "matched handoff view differs")
        views = [_view(None, a["views"][0], b["views"][0], d)]
    return qual.seal(REPORT, {
        **{k: a[k] for k in fields},
        "previous_handoff_sha256": first["sha256"], "current_handoff_sha256": second["sha256"],
        "previous_base_report_sha256": a["base_report_sha256"],
        "current_base_report_sha256": b["base_report_sha256"],
        "reference_revision_sha256": diff["sha256"],
        "base_reference_report_changed": changed,
        "handoff_changed": first["sha256"] != second["sha256"],
        "component_dependencies": components,
        "previous_required_components_replayed": a["all_required_components_replayed"],
        "current_required_components_replayed": b["all_required_components_replayed"],
        "views": views,
        "prior_handoff_superseded": False, "reference_selected_as_truth": False,
        "monitor_baseline_automatically_rebound": False, "institutional_claims_invalidated": False,
        "qualification_and_external_pooled": False, "target_arms_pooled": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "Both handoffs and their reference revision independently replay against the same immutable artifacts.",
            "Reference-dependent reports bind their original base report; the earlier report is not deleted or superseded.",
            "Source lineage depends on the frozen response artifacts, not the later physician labels.",
            "Missing diagnostic components are explicit and cannot establish zero defects.",
            "A revised handoff does not automatically rebind a version-monitor baseline or invalidate clinical claims.",
            "No correctness, causal effect, clinical qualification or chronology is independently established.",
        ],
    })


def _replay(common, audit, hd, hp, previous, current, scoped):
    a, b = _snapshot(previous), _snapshot(current)
    verifier = handoff.verify_protected if scoped else handoff.verify
    first, second = [verifier(*common, row["evidence"], *audit, row["base_report"],
                              row["base_report_sha256"], hd, hp, row["supplements"],
                              receipt=row["handoff"], receipt_pin=row["handoff_sha256"])
                     for row in (a, b)]
    snapshots = [{"evidence": r["evidence"], "receipt": r["base_report"],
                  "receipt_sha256": r["base_report_sha256"]} for r in (a, b)]
    compare = revision.protected_report if scoped else revision.report
    diff = compare(*common, *audit, *snapshots)
    return _report(first, second, diff, hp)


def report(common, handoff_design, handoff_pin, previous, current):
    return _replay(common, (), handoff_design, handoff_pin, previous, current, False)


def protected_report(common, audit, handoff_design, handoff_pin, previous, current):
    return _replay(common, audit, handoff_design, handoff_pin, previous, current, True)


def verify(common, handoff_design, handoff_pin, previous, current, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(common, handoff_design, handoff_pin, previous, current)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "handoff dependency revision does not replay")
    return rebuilt


def verify_protected(common, audit, handoff_design, handoff_pin, previous, current, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = protected_report(common, audit, handoff_design, handoff_pin, previous, current)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "protected handoff dependency revision does not replay")
    return rebuilt
