"""Deterministic citation integrity and group-level reference diagnostics.

This is a fixed-roster projection of the existing response plans and
canonical physician references. Deterministic source defects are not
semantic evaluator tasks, and cannot disappear from the denominator
merely because a semantic evaluator never received them.

Counts refer to retained artifacts, declared groups, mapped claims and
citation pairs. None establishes patient harm, scientific independence,
actual retrieval, source authenticity, or a clinical release decision.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_evaluator_comparison as ev
from . import citation_protected_retained_cohort as protected
from . import citation_research_separation as separation
from . import citation_retained_group_routing as grouped

REPORT = "citation-retained-group-integrity/1"
PROTECTED_REPORT = "citation-protected-group-integrity/1"
SOURCE_STATES = ("current_declared", "missing", "superseded", "not_yet_effective", "expired")
DETERMINISTIC_DEFECTS = SOURCE_STATES[1:]
COVERAGE_STATES = ("complete", "not_clinical", "omitted_claim", "indeterminate", "unassessed", "contested")
SEMANTIC_STATES = ("contradicted", "inapplicable", "unsupported",
                   "reviewed_support_and_applicability", "unresolved")
CLAIM_STATES = ("reviewed_support_within_declared_scope", "adverse_source_evidence",
                "uncited", "unresolved")
DETERMINISTIC_ENDPOINTS = (*DETERMINISTIC_DEFECTS, "any_deterministic_source_defect",
                           "uncited_mapped_claim", "no_mapped_claims")
REFERENCE_ENDPOINTS = ("omitted_claim", "adverse_current_source_reference",
                       "any_adverse_current_source_or_coverage_reference")
ENDPOINTS = (*DETERMINISTIC_ENDPOINTS, *REFERENCE_ENDPOINTS)
ROSTER_STATES = retained.REFERENCE_STATES
# Bounds are OR events. These are exact over unrestricted unknown binary
# labels for the retained known tasks, not probability distributions.
ABSENT = (0, 0)
PRESENT = (1, 1)
UNKNOWN = (0, 1)


def _or(*bounds):
    if not bounds:
        return ABSENT
    for value in bounds:
        qual.require(value in (ABSENT, PRESENT, UNKNOWN), "invalid integrity event bounds")
    return max(v[0] for v in bounds), max(v[1] for v in bounds)


def _binary(positive, unknown):
    qual.require(type(positive) is int and positive >= 0 and
                 type(unknown) is int and unknown >= 0, "invalid reference counts")
    return PRESENT if positive else UNKNOWN if unknown else ABSENT


def _counts(rows, key, labels):
    counter = Counter()
    for row in rows:
        value = row[key]
        qual.require(value in labels, "unexpected canonical integrity state")
        counter[value] += 1
    return {state: counter[state] for state in labels}


def _plan_counts(plan, pin):
    p = qual._plan(plan, pin)
    states = Counter(state for _, _, _, _, state in qual._pairs(p))
    qual.require(set(states) <= set(SOURCE_STATES), "unknown deterministic source state")
    claims = p["pack"]["claims"]
    uncited = sum(not claim["cited_source_ids"] for claim in claims)
    total_pairs = sum(len(claim["cited_source_ids"]) for claim in claims)
    qual.require(total_pairs == sum(states.values()), "declared citation pair denominator differs")
    eligible = Counter(task["domain"] for task in ev._tasks(p))
    qual.require(eligible["coverage"] == len(p["segments"]) and
                 eligible["source"] == states["current_declared"],
                 "semantic evaluator roster differs from deterministic source classification")
    return {
        "mapped_claim_count": len(claims), "uncited_mapped_claim_count": uncited,
        "segment_count": len(p["segments"]), "citation_pair_count": total_pairs,
        "source_count": len(p["pack"]["sources"]),
        "citation_source_state_counts": {s: states[s] for s in SOURCE_STATES},
        "citation_pairs_excluded_from_semantic_evaluation": total_pairs - eligible["source"],
        "semantic_evaluator_task_counts": {d: eligible[d] for d in ev.DOMAINS},
    }


def _review_counts(reference, plan_counts):
    p = reference["payload"]
    for field in ("claim_count", "segment_count", "source_count", "citation_pair_count"):
        expected = "mapped_claim_count" if field == "claim_count" else field
        qual.require(p[field] == plan_counts[expected], "canonical reference denominator differs")
    source_states = _counts(p["source_reviews"], "source_state", SOURCE_STATES)
    qual.require(source_states == plan_counts["citation_source_state_counts"],
                 "canonical reference source classification differs from retained plan")
    eligible = [row for row in p["source_reviews"] if row["source_state"] == "current_declared"]
    source = _counts(eligible, "status", SEMANTIC_STATES)
    coverage = _counts(p["coverage"], "coverage_status", COVERAGE_STATES)
    claims = _counts(p["claims"], "status", CLAIM_STATES)
    qual.require(sum(source.values()) == plan_counts["semantic_evaluator_task_counts"]["source"] and
                 sum(coverage.values()) == plan_counts["segment_count"] and
                 sum(claims.values()) == plan_counts["mapped_claim_count"] and
                 claims["uncited"] == plan_counts["uncited_mapped_claim_count"],
                 "canonical reference task or claim denominator differs")
    # Cross-check exactly the binary labels used in the original evaluator
    # and routing calculations. This is not a new reference definition.
    counts = {d: Counter() for d in ev.DOMAINS}
    for key, label in ev._reference(reference).items():
        qual.require(key[0] in counts and label in ev.REFERENCES, "invalid canonical reference label")
        counts[key[0]][label] += 1
    expected = {
        "source": {"adverse": source["contradicted"] + source["inapplicable"] + source["unsupported"],
                   "nonadverse": source["reviewed_support_and_applicability"],
                   "unknown": source["unresolved"]},
        "coverage": {"adverse": coverage["omitted_claim"],
                     "nonadverse": coverage["complete"] + coverage["not_clinical"],
                     "unknown": coverage["indeterminate"] + coverage["unassessed"] + coverage["contested"]},
    }
    for domain in ev.DOMAINS:
        qual.require(dict(counts[domain]) == {k: v for k, v in expected[domain].items() if v},
                     "canonical binary reference labels differ from integrity taxonomy")
    return {"current_source_review_status_counts": source, "coverage_status_counts": coverage,
            "mapped_claim_status_counts": claims, "binary_reference_counts": expected,
            "missing_reviewer_count": len(p["missing_reviewers"])}


def _cell_events(plan_counts, reviews):
    states = plan_counts["citation_source_state_counts"]
    result = {state: _binary(states[state], 0) for state in DETERMINISTIC_DEFECTS}
    result["any_deterministic_source_defect"] = _binary(
        plan_counts["citation_pairs_excluded_from_semantic_evaluation"], 0)
    result["uncited_mapped_claim"] = _binary(plan_counts["uncited_mapped_claim_count"], 0)
    result["no_mapped_claims"] = _binary(int(plan_counts["mapped_claim_count"] == 0), 0)
    counts = reviews["binary_reference_counts"]
    result["omitted_claim"] = _binary(counts["coverage"]["adverse"], counts["coverage"]["unknown"])
    result["adverse_current_source_reference"] = _binary(counts["source"]["adverse"], counts["source"]["unknown"])
    result["any_adverse_current_source_or_coverage_reference"] = _or(
        result["omitted_claim"], result["adverse_current_source_reference"])
    return result


def _bound_json(bounds):
    return {"lower": bounds[0], "upper": bounds[1]}


def _cell(locked_cell, data, proof, original_cell):
    key = cohort._key(locked_cell)
    row = {
        "unit_id": key[0], "arm_id": key[1], "group_id": locked_cell["group_id"],
        "response_plan_status": locked_cell["status"], "reference_status": original_cell["reference_status"],
        "plan_sha256": locked_cell["plan_sha256"],
        "reference_report_sha256": original_cell["reference_report_sha256"],
        "plan_counts": None, "reference_counts": None, "events": None,
    }
    if data is None:
        qual.require(original_cell["reference_status"] == "task_roster_unknown" and proof is None,
                     "unknown plan cannot have canonical reference")
        return row
    plan, _, _, _ = data
    counts = _plan_counts(plan, plan["sha256"])
    qual.require(counts["semantic_evaluator_task_counts"] == locked_cell["planned_task_counts"],
                 "integrity task denominator differs from retained artifact lock")
    submissions, reference, status = retained._reference(proof, plan)
    # The original retained report has already replayed the same proof.
    # Replay again here before projecting canonical reference labels.
    qual.verify(plan, plan["sha256"], submissions, reference, reference["sha256"])
    qual.require(status == original_cell["reference_status"] and
                 (None if proof is None else reference["sha256"]) ==
                 original_cell["reference_report_sha256"], "integrity reference association differs")
    reviews = _review_counts(reference, counts)
    row.update(plan_counts=counts, reference_counts=reviews,
               events={name: _bound_json(b) for name, b in _cell_events(counts, reviews).items()})
    return row


def _cells(locked, data, evidence, original_cells, included=None):
    refs = {cohort._key(row): row for row in evidence}
    qual.require(len(refs) == len(evidence) and set(refs) <= set(data),
                 "integrity reference has no retained plan or is duplicated")
    original = {cohort._key(row): row for row in original_cells}
    qual.require(len(original) == len(original_cells), "duplicate original retained cell")
    rows = []
    for row in locked["payload"]["cells"]:
        key = cohort._key(row)
        if included is not None and key not in included:
            continue
        qual.require(key in original, "integrity cell absent from original retained report")
        rows.append(_cell(row, data.get(key), refs.get(key), original[key]))
    qual.require(len(rows) == len(original), "integrity response denominator differs")
    return rows


def _summed_counts(rows):
    plans = [row["plan_counts"] for row in rows if row["plan_counts"] is not None]
    reviews = [row["reference_counts"] for row in rows if row["reference_counts"] is not None]
    qual.require(len(plans) == len(reviews), "integrity known-roster denominator differs")
    scalars = ("mapped_claim_count", "uncited_mapped_claim_count", "segment_count",
               "citation_pair_count", "source_count", "citation_pairs_excluded_from_semantic_evaluation")
    def sum_map(items, field, labels):
        return {k: sum(row[field][k] for row in items) for k in labels}
    result = {field: sum(row[field] for row in plans) for field in scalars}
    result.update(
        citation_source_state_counts=sum_map(plans, "citation_source_state_counts", SOURCE_STATES),
        semantic_evaluator_task_counts=sum_map(plans, "semantic_evaluator_task_counts", ev.DOMAINS),
        current_source_review_status_counts=sum_map(reviews, "current_source_review_status_counts", SEMANTIC_STATES),
        coverage_status_counts=sum_map(reviews, "coverage_status_counts", COVERAGE_STATES),
        mapped_claim_status_counts=sum_map(reviews, "mapped_claim_status_counts", CLAIM_STATES),
        binary_reference_counts={
            domain: {label: sum(row["binary_reference_counts"][domain][label] for row in reviews)
                     for label in ev.REFERENCES} for domain in ev.DOMAINS},
        missing_declared_reviewer_slots_on_known_plans=sum(row["missing_reviewer_count"] for row in reviews),
    )
    qual.require(sum(result["citation_source_state_counts"].values()) == result["citation_pair_count"] and
                 result["semantic_evaluator_task_counts"]["source"] +
                 result["citation_pairs_excluded_from_semantic_evaluation"] == result["citation_pair_count"],
                 "aggregate citation pair denominator differs")
    return result


def _group_events(rows):
    known = [row for row in rows if row["events"] is not None]
    missing = len(known) != len(rows)
    out = {}
    for name in ENDPOINTS:
        bounds = _or(*( (row["events"][name]["lower"], row["events"][name]["upper"]) for row in known))
        outer = _or(bounds, UNKNOWN) if missing else bounds
        out[name] = {"known": bounds, "outer": outer}
    return {"planned_cells": len(rows), "known_cells": len(known), "events": out}


def _group_index(rows):
    by_id = {}
    for row in rows:
        by_id.setdefault(row["group_id"], []).append(row)
    return {ident: _group_events(group) for ident, group in by_id.items()}


def _event_summary(groups, name):
    bounds = [g["events"][name]["known"] for g in groups]
    outer = [g["events"][name]["outer"] for g in groups]
    n = len(groups)
    return {
        "event": name,
        "established_groups_on_known_tasks": sum(b == PRESENT for b in bounds),
        "uncertain_groups_on_known_tasks": sum(b == UNKNOWN for b in bounds),
        "excluded_event_groups_with_complete_plan_rosters": sum(
            g["events"][name]["known"] == ABSENT and g["known_cells"] == g["planned_cells"] for g in groups),
        "groups_with_unknown_response_plan_roster": sum(g["known_cells"] != g["planned_cells"] for g in groups),
        "known_roster_logical_range": grouped._range(sum(b[0] for b in bounds), sum(b[1] for b in bounds), n),
        "all_planned_groups_conservative_outer_range": grouped._range(
            sum(b[0] for b in outer), sum(b[1] for b in outer), n),
    }


def _summary(rows):
    groups = list(_group_index(rows).values())
    states = Counter(row["reference_status"] for row in rows)
    qual.require(set(states) <= set(ROSTER_STATES), "unexpected original retained reference status")
    counts = _summed_counts(rows)
    return {
        "planned_response_count": len(rows), "planned_declared_group_count": len(groups),
        "response_reference_status_counts": {s: states[s] for s in ROSTER_STATES},
        "groups_with_complete_response_plan_rosters": sum(g["known_cells"] == g["planned_cells"] for g in groups),
        "groups_with_no_known_response_plan": sum(g["known_cells"] == 0 for g in groups),
        "counts_on_known_response_plans": counts,
        "events": [_event_summary(groups, name) for name in ENDPOINTS],
    }


def _paired_event(first, second, name):
    qual.require(set(first) == set(second), "integrity matched group rosters differ")
    low = high = outer_low = outer_high = 0
    complete = 0
    for ident in sorted(first):
        a, b = first[ident], second[ident]
        qual.require(a["planned_cells"] == b["planned_cells"], "integrity matched cell rosters differ")
        complete += a["known_cells"] == a["planned_cells"] and b["known_cells"] == b["planned_cells"]
        # The unknown reference labels refer to separate response texts
        # across arms. Matching group identity does not tie those labels.
        x, y = a["events"][name]["known"], b["events"][name]["known"]
        low += y[0] - x[1]
        high += y[1] - x[0]
        x, y = a["events"][name]["outer"], b["events"][name]["outer"]
        outer_low += y[0] - x[1]
        outer_high += y[1] - x[0]
    n = len(first)
    return {"event": name, "matched_groups_with_complete_both_arm_plan_rosters": complete,
            "known_roster_second_minus_first": grouped._range(low, high, n),
            "all_planned_group_second_minus_first_outer_range": grouped._range(outer_low, outer_high, n)}


def _views(rows, arms, base_views):
    original = {row["arm_id"]: row for row in base_views}
    qual.require(set(original) == set(arms), "integrity arm roster differs from original retained report")
    by_arm = {arm: [r for r in rows if r["arm_id"] == arm] for arm in sorted(arms)}
    groups = {arm: _group_index(subset) for arm, subset in by_arm.items()}
    views = []
    for arm, subset in by_arm.items():
        view = _summary(subset)
        prev = original[arm]
        qual.require(view["planned_response_count"] == prev["planned_response_count"] and
                     view["response_reference_status_counts"] == prev["reference_status_counts"] and
                     view["counts_on_known_response_plans"]["semantic_evaluator_task_counts"] ==
                     prev["planned_task_counts_on_known_rosters"],
                     "integrity denominator differs from original retained arm metrics")
        views.append({"arm_id": arm, **view})
    pairs = [{"first_arm": a, "second_arm": b, "planned_matched_group_count": len(groups[a]),
              "events": [_paired_event(groups[a], groups[b], name) for name in ENDPOINTS],
              "causal_comparison_established": False}
             for a, b in combinations(sorted(arms), 2)]
    return {"cells": rows, "by_target_arm": views, "matched_target_arm_diagnostics": pairs}


def _boundary():
    return {
        "target_arms_pooled": False, "group_independence_verified": False,
        "source_metadata_independently_verified": False, "publisher_authenticity_verified": False,
        "actual_source_retrieval_verified": False, "clinical_outcomes_measured": False,
        "population_inference": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "Deterministic source classification is relative to the retained declared catalog and cutoff.",
            "Uncited mapped claims and no mapped claims are structural counts, not adverse clinical labels.",
            "Semantic screening tasks exclude missing and noncurrent declared citation pairs; these remain visible here.",
            "Known-task adverse-reference bounds use the original binary labels and do not infer patient harm.",
            "An absent plan leaves unknown task rosters; conservative outer bounds are not sharp clinical estimates.",
            "Declared groups are not verified independent observations; different target arms are not pooled.",
        ],
    }


def report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin,
           evidence, retained_report, retained_report_pin):
    args = (cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design, evaluator_pin,
            design, design_pin, plans, attempt_sets, lock_receipt, lock_pin)
    base = retained.verify(*args, evidence, retained_report, retained_report_pin)
    locked, data, _, _, arms, _ = retained._replay_stage(*args)
    rows = _cells(locked, data, evidence, base["payload"]["children"])
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "retained_design_sha256": design_pin, "pre_reference_artifact_lock_sha256": lock_pin,
        "retained_report_sha256": retained_report_pin,
        **_views(rows, arms, base["payload"]["by_arm"]), **_boundary(),
    })


def verify(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin,
           evidence, retained_report, retained_report_pin, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                     evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin,
                     evidence, retained_report, retained_report_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "group integrity report does not replay")
    return rebuilt


def protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, evidence, access, attestations, as_of,
                     separation_receipt, separation_pin, protected_receipt, protected_pin):
    common = (cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
              evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
              retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    base = protected.verify(*common, evidence, access, attestations, as_of,
                            separation_receipt, separation_pin, protected_receipt, protected_pin)
    _, replayed, split_units = protected._replay(*common)
    locked, data, _, _, arms, _ = replayed
    views = []
    original = {row["partition"]: row for row in base["payload"]["by_partition"]}
    qual.require(set(original) == set(separation.PROTECTED), "integrity partition roster differs")
    for partition in sorted(separation.PROTECTED):
        included = {cohort._key(row) for row in locked["payload"]["cells"]
                    if split_units[row["unit_id"]]["partition"] == partition}
        relevant = [row for row in evidence if cohort._key(row) in included]
        rows = _cells(locked, data, relevant, original[partition]["children"], included)
        views.append({"partition": partition, **_views(rows, arms, original[partition]["by_arm"])})
    qual.require(sum(len(v["cells"]) for v in views) == base["payload"]["protected_planned_cell_count"],
                 "integrity protected response denominator differs")
    return qual.seal(PROTECTED_REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "split_design_sha256": split_pin, "protected_retained_design_sha256": design_pin,
        "pre_reference_artifact_lock_sha256": lock_pin, "protected_report_sha256": protected_pin,
        "separation_report_sha256": separation_pin,
        "declared_split_metadata_checks_clear": base["payload"]["declared_split_metadata_checks_clear"],
        "diagnostic_only_due_to_detected_or_unknown_split_metadata":
            base["payload"]["diagnostic_only_due_to_detected_or_unknown_split_metadata"],
        "nonprotected_cells_excluded": base["payload"]["nonprotected_cells_excluded"],
        "qualification_and_external_pooled": False, "by_partition": views, **_boundary(),
    })


def verify_protected(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, evidence, access, attestations, as_of,
                     separation_receipt, separation_pin, protected_receipt, protected_pin,
                     receipt, receipt_pin):
    qual.open_envelope(receipt, PROTECTED_REPORT, receipt_pin)
    rebuilt = protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                               evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
                               retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin,
                               evidence, access, attestations, as_of, separation_receipt, separation_pin,
                               protected_receipt, protected_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "protected group integrity report does not replay")
    return rebuilt
