"""Replayable inventory of investigation items for retained citation research.

An item records a specific observed evidence gap, not an instruction to
change a physician decision, retry a provider call, or accept a source.
The original frozen response roster and exact artifact commitments remain
authoritative. No raw text, external calls, mutation or clinical approval.

Stable finding identifiers bind a study design and response cell to a
kind and subject. A changed reason changes the finding fingerprint, not
its identity. The registry is a restricted metadata projection; even
opaque identifiers and small counts may be sensitive.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_retained_cohort as protected
from . import citation_research_separation as separation
from . import citation_evaluator_artifacts as artifacts
from . import citation_evaluator_comparison as ev

REPORT = "citation-retained-investigation-inventory/1"
PROTECTED_REPORT = "citation-protected-investigation-inventory/1"
FINDING = "citation-retained-investigation-finding/1"
FINGERPRINT = "citation-retained-investigation-fingerprint/1"
MAX_FINDINGS = 50_000
KINDS = (
    "response_unavailable", "response_plan_not_supplied",
    "evaluator_inventory_not_supplied", "evaluator_batch_not_supplied",
    "evaluator_attempt_unavailable", "evaluator_attempt_invalid",
    "reference_not_supplied", "reviewer_submission_not_supplied",
    "coverage_reference_unresolved", "coverage_omission",
    "source_missing", "source_noncurrent", "source_reference_adverse",
    "source_reference_unresolved", "claim_uncited", "no_mapped_claims",
)
ADVERSE = ("contradicted", "inapplicable", "unsupported")
NONCURRENT = ("superseded", "not_yet_effective", "expired")
INVALID_PARSE = tuple(s for s in artifacts.PARSE_STATES if s not in ("decoded", "unavailable"))


def _index(rows, key):
    result = {}
    for row in rows:
        ident = key(row)
        qual.require(ident not in result, "duplicate investigation evidence row")
        result[ident] = row
    return result


def _identity(design_pin, cell, kind, subject):
    return qual.hash_value(FINDING, {
        "design_sha256": design_pin, "unit_id": cell["unit_id"],
        "arm_id": cell["arm_id"], "kind": kind, "subject": subject,
    })


def _item(design_pin, cell, kind, subject, detail, count):
    qual.require(kind in KINDS, "unknown investigation item kind")
    qual.integer(count, 0, 100000)
    # A missing entire inventory or response can have a zero known task
    # count. That is still an observed missing artifact, not zero defects.
    value = {
        "finding_id": _identity(design_pin, cell, kind, subject),
        "unit_id": cell["unit_id"], "arm_id": cell["arm_id"],
        "group_id": cell["group_id"], "kind": kind,
        "subject": subject, "detail": detail, "observed_count": count,
        "plan_sha256": cell["plan_sha256"],
    }
    value["fingerprint_sha256"] = qual.hash_value(FINGERPRINT, value)
    return value


def _emit(items, design_pin, cell, kind, subject, detail, count=1):
    qual.require(len(items) < MAX_FINDINGS, "investigation finding budget exceeded")
    items.append(_item(design_pin, cell, kind, subject, detail, count))


def _evaluator_findings(items, design_pin, cell):
    total = sum(cell["planned_task_counts"].values())
    for row in cell["evaluators"]:
        ident = row["evaluator_id"]
        subject = {"evaluator_id": ident}
        state = row["attempt_inventory_status"]
        if state == "not_supplied":
            qual.require(row["parse_state_counts"] is None and
                         row["missing_attempt_task_count"] == total,
                         "missing evaluator inventory denominator differs")
            _emit(items, design_pin, cell, "evaluator_inventory_not_supplied", subject,
                  {"expected_packet_sha256": row["packet_sha256"],
                   "expected_manifest_sha256": row["manifest_sha256"]}, total)
            continue
        parse = row["parse_state_counts"]
        qual.require(state in ("complete", "partial_batch") and
                     sum(parse.values()) == total, "evaluator attempt denominator differs")
        if state == "partial_batch":
            qual.require(row["missing_batch_indices"] is not None, "missing batch roster absent")
            _emit(items, design_pin, cell, "evaluator_batch_not_supplied", subject,
                  {"manifest_sha256": row["manifest_sha256"],
                   "missing_batch_indices": row["missing_batch_indices"]},
                  row["missing_attempt_task_count"])
        if parse["unavailable"]:
            _emit(items, design_pin, cell, "evaluator_attempt_unavailable", subject,
                  {"artifact_receipt_sha256": row["artifact_receipt_sha256"]}, parse["unavailable"])
        for reason in INVALID_PARSE:
            if parse[reason]:
                _emit(items, design_pin, cell, "evaluator_attempt_invalid",
                      {**subject, "parse_state": reason},
                      {"artifact_receipt_sha256": row["artifact_receipt_sha256"]}, parse[reason])


def _reference_findings(items, design_pin, cell, data, proof, original):
    plan = data[0]
    submissions, ref, status = retained._reference(proof, plan)
    p = qual.verify(plan, plan["sha256"], submissions, ref, ref["sha256"])["payload"]
    qual.require(status == original["reference_status"], "investigation reference association differs")
    if proof is None:
        _emit(items, design_pin, cell, "reference_not_supplied", {}, {}, 1)
    # Missing reviewer slots are independent of whether the entire report
    # was absent. They count declared roles, not missing clinical cases.
    declared = plan["payload"]["roles"]
    for role in ("coverage", "source"):
        for reviewer in sorted(set(declared[role]) & set(p["missing_reviewers"])):
            _emit(items, design_pin, cell, "reviewer_submission_not_supplied",
                  {"role": role, "reviewer_id": reviewer}, {})
    for row in p["coverage"]:
        status = row["coverage_status"]
        subject = {"segment_id": row["segment_id"]}
        if status == "omitted_claim":
            _emit(items, design_pin, cell, "coverage_omission", subject, {"reference_status": status})
        elif status not in ("complete", "not_clinical"):
            _emit(items, design_pin, cell, "coverage_reference_unresolved", subject, {"reference_status": status})
    for row in p["source_reviews"]:
        state, status = row["source_state"], row["status"]
        subject = {"claim_id": row["claim_id"], "source_id": row["source_id"]}
        if state == "missing":
            kind = "source_missing"
        elif state in NONCURRENT:
            kind = "source_noncurrent"
        elif status in ADVERSE:
            kind = "source_reference_adverse"
        elif status == "unresolved":
            kind = "source_reference_unresolved"
        else:
            qual.require(state == "current_declared" and status == "reviewed_support_and_applicability",
                         "unknown canonical source classification")
            continue
        _emit(items, design_pin, cell, kind, subject,
              {"source_state": state, "reference_status": status})
    for row in p["claims"]:
        if row["status"] == "uncited":
            _emit(items, design_pin, cell, "claim_uncited", {"claim_id": row["claim_id"]}, {})
    if not p["claim_count"]:
        _emit(items, design_pin, cell, "no_mapped_claims", {}, {})


def _collect(design_pin, locked, data, evidence, original, included=None):
    rows = _index(original["children"], cohort._key)
    refs = _index(evidence, cohort._key)
    qual.require(set(refs) <= set(data), "investigation reference has no retained plan")
    items = []
    cells = []
    for cell in locked["payload"]["cells"]:
        key = cohort._key(cell)
        if included is not None and key not in included:
            continue
        qual.require(key in rows, "investigation response missing from original report")
        old = rows[key]
        qual.require(old["response_plan_status"] == cell["status"] and
                     old["planned_task_counts"] == cell["planned_task_counts"] and
                     old["group_id"] == cell["group_id"], "investigation frozen cell differs")
        start = len(items)
        if cell["status"] == "response_unavailable":
            _emit(items, design_pin, cell, "response_unavailable", {},
                  {"inventory_reason": cell["inventory_reason"]})
        elif cell["status"] == "response_plan_not_supplied":
            _emit(items, design_pin, cell, "response_plan_not_supplied", {}, {})
        else:
            qual.require(cell["status"] == "response_plan_replayed" and key in data,
                         "investigation retained plan absent")
            _evaluator_findings(items, design_pin, cell)
            _reference_findings(items, design_pin, cell, data[key], refs.get(key), old)
        cells.append({"unit_id": key[0], "arm_id": key[1], "group_id": cell["group_id"],
                      "response_plan_status": cell["status"],
                      "reference_status": old["reference_status"],
                      "planned_task_counts": cell["planned_task_counts"],
                      "finding_count": len(items)-start})
    qual.require(len(cells) == len(rows), "investigation response denominator differs")
    _index(items, lambda row: row["finding_id"])
    return cells, sorted(items, key=lambda row: row["finding_id"])


def _summary(cells, findings):
    groups = {c["group_id"] for c in cells}
    affected = {r["group_id"] for r in findings}
    keys = {cohort._key(c) for c in cells}
    qual.require(all(cohort._key(r) in keys for r in findings),
                 "finding has no planned response")
    qual.require(sum(c["finding_count"] for c in cells) == len(findings),
                 "investigation finding denominator differs")
    by_kind = []
    for kind in KINDS:
        rows = [r for r in findings if r["kind"] == kind]
        by_kind.append({"kind": kind, "finding_count": len(rows),
                        "observed_count": sum(r["observed_count"] for r in rows),
                        "affected_response_count": len({cohort._key(r) for r in rows}),
                        "affected_declared_group_count": len({r["group_id"] for r in rows})})
    return {"planned_response_count": len(cells), "planned_declared_group_count": len(groups),
            "responses_with_findings": sum(c["finding_count"] > 0 for c in cells),
            "declared_groups_with_findings": len(affected),
            "finding_count": len(findings), "by_kind": by_kind,
            "finding_counts_are_not_independent_clinical_events": True}


def _view(design_pin, locked, data, evidence, original, included=None):
    cells, findings = _collect(design_pin, locked, data, evidence, original, included)
    qual.require(len(cells) == original["overall"]["planned_response_count"],
                 "investigation original response denominator differs")
    return {"cells": cells, "findings": findings, "overall": _summary(cells, findings),
            "by_arm": [{"arm_id": arm["arm_id"], **_summary(
                [c for c in cells if c["arm_id"] == arm["arm_id"]],
                [r for r in findings if r["arm_id"] == arm["arm_id"]])}
                for arm in original["by_arm"]]}


def _boundary():
    return {"classification": "restricted_research_metadata",
            "investigation_only": True, "actual_remediation_performed": False,
            "finding_absence_establishes_safety": False,
            "reviewer_independence_verified": False, "actual_provider_execution_verified": False,
            "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
            "limitations": [
                "Findings are overlapping diagnostic categories, not independent clinical events.",
                "Missing artifacts and unknown references are not negative safety labels.",
                "A finding can disappear when evidence is withdrawn; disappearance is not proof of remediation.",
                "No clinician judgment, policy decision, source or retained artifact is modified.",
            ]}


def report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin,
           evidence, base_report, base_pin):
    common = (cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
              evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    base = retained.verify(*common, evidence, base_report, base_pin)
    locked, data, _, _, _, _ = retained._replay_stage(*common)
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "study_design_sha256": design_pin, "pre_reference_artifact_lock_sha256": lock_pin,
        "base_report_sha256": base_pin,
        **_view(design_pin, locked, data, evidence, base["payload"]), **_boundary(),
    })


def verify(*args, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(*args)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "investigation inventory does not replay")
    return rebuilt


def protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, evidence, access, attestations, as_of,
                     separation_receipt, separation_pin, base_report, base_pin):
    common = (cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
              evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
              retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    base = protected.verify(*common, evidence, access, attestations, as_of,
                            separation_receipt, separation_pin, base_report, base_pin)["payload"]
    _, replayed, split_units = protected._replay(*common)
    locked, data, _, _, _, _ = replayed
    views = []
    for original in base["by_partition"]:
        partition = original["partition"]
        qual.require(partition in separation.PROTECTED, "nonprotected investigation partition")
        included = {cohort._key(c) for c in locked["payload"]["cells"]
                    if split_units[c["unit_id"]]["partition"] == partition}
        relevant = [row for row in evidence if cohort._key(row) in included]
        view = _view(design_pin, locked, data, relevant, original, included)
        views.append({"partition": partition, **view})
    qual.require(sum(v["overall"]["planned_response_count"] for v in views) ==
                 base["protected_planned_cell_count"], "investigation protected denominator differs")
    qual.require(sum(v["overall"]["finding_count"] for v in views) <= MAX_FINDINGS,
                 "investigation finding budget exceeded")
    return qual.seal(PROTECTED_REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "study_design_sha256": design_pin, "split_design_sha256": split_pin,
        "pre_reference_artifact_lock_sha256": lock_pin, "base_report_sha256": base_pin,
        "separation_report_sha256": separation_pin,
        "declared_split_metadata_checks_clear": base["declared_split_metadata_checks_clear"],
        "nonprotected_cells_excluded": base["nonprotected_cells_excluded"],
        "by_partition": views, "qualification_and_external_pooled": False, **_boundary(),
    })


def verify_protected(*args, receipt, receipt_pin):
    qual.open_envelope(receipt, PROTECTED_REPORT, receipt_pin)
    rebuilt = protected_report(*args)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "protected investigation inventory does not replay")
    return rebuilt
