"""Protected partition adapter for reference-free retained evaluator evidence.

All scientific calculations are delegated to the canonical cohort,
separation, evaluator and routing engines. Qualification and external
partitions remain separate. No protected artifact is decoded before the
declared split and exact protected roster are validated.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_policy_cohort as protected
from . import citation_research_separation as separation

DESIGN = "citation-protected-retained-evaluator-design/1"
STAGE = "citation-protected-pre-reference-artifact-lock/1"
REPORT = "citation-protected-retained-evaluator-report/1"


def freeze(cohort_design, cohort_pin, split, split_pin, evaluator_design, evaluator_pin,
           policy_design, policy_pin, retained_design, retained_pin):
    """Bind the existing split, policy and retained designs to one protocol."""
    separation._open(cohort_design, cohort_pin, split, split_pin)
    policy_spec = protected._open(cohort_design, cohort_pin, split, split_pin,
                                  evaluator_design, evaluator_pin, policy_design, policy_pin)
    _, _, _, spec = retained._open(cohort_design, cohort_pin, evaluator_design,
                                   evaluator_pin, retained_design, retained_pin)
    qual.require(qual.canonical(policy_spec) == qual.canonical(spec["policy_spec"]),
                 "retained routing protocol differs from protected policy design")
    return qual.seal(DESIGN, {
        "cohort_design_sha256": cohort_pin, "split_design_sha256": split_pin,
        "evaluator_design_sha256": evaluator_pin, "policy_design_sha256": policy_pin,
        "retained_design_sha256": retained_pin, "research_only": True,
    })


def _open(cohort_design, cohort_pin, split, split_pin, evaluator_design, evaluator_pin,
          policy_design, policy_pin, retained_design, retained_pin, design, design_pin):
    value = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(value, ("cohort_design_sha256", "split_design_sha256",
                        "evaluator_design_sha256", "policy_design_sha256",
                        "retained_design_sha256", "research_only"))
    rebuilt = freeze(cohort_design, cohort_pin, split, split_pin, evaluator_design,
                     evaluator_pin, policy_design, policy_pin, retained_design, retained_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(design),
                 "protected retained evaluator design does not replay")
    _, _, units, _ = separation._open(cohort_design, cohort_pin, split, split_pin)
    return units


def _allowed(rows, units, label):
    """Reject nonprotected or unknown units before interpreting their payloads."""
    for row in qual.array(rows, retained.MAX_CELLS):
        qual.require(isinstance(row, dict), "invalid protected " + label)
        unit_id = qual.token(row.get("unit_id"))
        qual.require(unit_id in units and units[unit_id]["partition"] in separation.PROTECTED,
                     "nonprotected or unknown unit in protected " + label)


def child_design(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                 evaluator_design, evaluator_pin, policy_design, policy_pin,
                 retained_design, retained_pin, design, design_pin, unit_id, arm_id, plan):
    units = _open(cohort_design, cohort_pin, split, split_pin, evaluator_design,
                  evaluator_pin, policy_design, policy_pin, retained_design,
                  retained_pin, design, design_pin)
    _allowed([{"unit_id": unit_id}], units, "child design")
    original = protected.child_design(cohort_design, cohort_pin, split, split_pin,
                                       evaluator_design, evaluator_pin, policy_design,
                                       policy_pin, inventory, inventory_pin, unit_id, arm_id, plan)
    result = retained.child_design(cohort_design, cohort_pin, inventory, inventory_pin,
                                    evaluator_design, evaluator_pin, retained_design,
                                    retained_pin, unit_id, arm_id, plan)
    for name in ("comparison", "policy"):
        qual.require(qual.canonical(original[name]) == qual.canonical(result[name]),
                     "protected child design differs from original policy protocol")
    return result


def _lock(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
          evaluator_design, evaluator_pin, policy_design, policy_pin,
          retained_design, retained_pin, design, design_pin, plans, attempts):
    units = _open(cohort_design, cohort_pin, split, split_pin, evaluator_design,
                  evaluator_pin, policy_design, policy_pin, retained_design,
                  retained_pin, design, design_pin)
    _allowed(plans, units, "response plans")
    _allowed(attempts, units, "evaluator attempts")
    result = retained._stage(cohort_design, cohort_pin, inventory, inventory_pin,
                             evaluator_design, evaluator_pin, retained_design,
                             retained_pin, plans, attempts)
    base, _, _, _, _, _ = result
    cells = []
    excluded = Counter()
    counts = Counter()
    for row in base["payload"]["cells"]:
        partition = units[row["unit_id"]]["partition"]
        if partition not in separation.PROTECTED:
            excluded[partition] += 1
            continue
        counts[partition, row["status"]] += 1
        cells.append({
            "unit_id": row["unit_id"], "arm_id": row["arm_id"],
            "partition": partition, "response_plan_status": row["status"],
            "plan_sha256": row["plan_sha256"], "presentation_sha256": row["presentation_sha256"],
            "planned_task_counts": row["planned_task_counts"],
        })
    receipt = qual.seal(STAGE, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "split_design_sha256": split_pin, "evaluator_design_sha256": evaluator_pin,
        "policy_design_sha256": policy_pin, "retained_design_sha256": retained_pin,
        "protected_retained_design_sha256": design_pin,
        "retained_artifact_lock_sha256": base["sha256"],
        "protected_planned_cell_count": len(cells),
        "nonprotected_cells_excluded": dict(sorted(excluded.items())),
        "by_partition": [
            {"partition": p, "response_plan_status_counts": {s: counts[p, s] for s in retained.STATES}}
            for p in sorted(separation.PROTECTED)
        ],
        "cells": cells, "reference_labels_consumed": False,
        "actual_provider_execution_verified": False,
        "output_frozen_before_reference_access_verified": False,
        "provider_training_contamination_excluded": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })
    return receipt, result, units


def lock(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
         evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
         retained_pin, design, design_pin, plans, attempts):
    return _lock(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                 evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
                 retained_pin, design, design_pin, plans, attempts)[0]


def _replay(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
            evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
            retained_pin, design, design_pin, plans, attempts, receipt, receipt_pin):
    qual.open_envelope(receipt, STAGE, receipt_pin)
    result = _lock(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                   evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
                   retained_pin, design, design_pin, plans, attempts)
    qual.require(qual.canonical(result[0]) == qual.canonical(receipt),
                 "protected pre-reference lock does not replay")
    return result


def verify_lock(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
                retained_pin, design, design_pin, plans, attempts, receipt, receipt_pin):
    return _replay(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                   evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
                   retained_pin, design, design_pin, plans, attempts, receipt, receipt_pin)[0]


def report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
           evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
           retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin,
           evidence, access, attestations, as_of, separation_receipt, separation_pin):
    _, result, split_units = _replay(
        cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
        evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
        retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    _allowed(evidence, split_units, "reference evidence")
    audit = separation.verify(cohort_design, cohort_pin, split, split_pin, access, attestations,
                              as_of, separation_receipt, separation_pin)
    base, data, models, policies, arms, units = result
    canonical = cohort.report(cohort_design, cohort_pin, inventory, inventory_pin, evidence)
    views = []
    total = 0
    for partition in sorted(separation.PROTECTED):
        included = {cohort._key(row) for row in base["payload"]["cells"]
                    if split_units[row["unit_id"]]["partition"] == partition}
        relevant = [row for row in evidence if cohort._key(row) in included]
        view = retained._analyze(base, data, models, policies, arms, units, relevant, included)
        total += view["overall"]["planned_response_count"]
        views.append({"partition": partition, **view})
    qual.require(total == lock_receipt["payload"]["protected_planned_cell_count"],
                 "protected retained response denominator mismatch")
    clear = audit["payload"]["declared_metadata_checks_clear"]
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "split_design_sha256": split_pin, "evaluator_design_sha256": evaluator_pin,
        "policy_design_sha256": policy_pin, "retained_design_sha256": retained_pin,
        "protected_retained_design_sha256": design_pin,
        "pre_reference_artifact_lock_sha256": lock_pin,
        "canonical_cohort_report_sha256": canonical["sha256"],
        "separation_report_sha256": separation_pin,
        "declared_split_metadata_checks_clear": clear,
        "diagnostic_only_due_to_detected_or_unknown_split_metadata": not clear,
        "protected_planned_cell_count": total,
        "nonprotected_cells_excluded": lock_receipt["payload"]["nonprotected_cells_excluded"],
        "by_partition": views, "qualification_and_external_pooled": False,
        "output_frozen_before_reference_access_verified": False,
        "actual_provider_execution_verified": False, "provider_training_contamination_excluded": False,
        "reviewer_blinding_verified": False, "policy_selected": False,
        "actual_review_effectiveness_measured": False, "population_inference": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The original declared separation audit is replayed; it does not prove actual independence.",
            "Only protected response plans, evaluator attempts and reference evidence are consumed.",
            "Qualification and external partitions remain separate, including unknown task rosters.",
            "The artifact lock cannot prove prospective chronology or actual dispatch.",
            "No policy or model is selected, clinically qualified or authorized.",
        ],
    })


def verify(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
           evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
           retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin,
           evidence, access, attestations, as_of, separation_receipt, separation_pin,
           receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
                     retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin,
                     evidence, access, attestations, as_of, separation_receipt, separation_pin)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "protected retained evaluator report does not replay")
    return rebuilt
