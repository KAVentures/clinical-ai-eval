"""Connect the offline study bundle to existing investigation and inspection tools.

This adapter consumes the original independently pinned bundle result.
It does not introduce a finding taxonomy, change reference labels,
assign clinical priorities, or create a new evidence store. Every
native investigation receipt is generated or replayed by its original
engine. All projected material remains restricted research metadata.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_study_bundle as bundle
from . import citation_retained_investigation as investigation
from . import citation_retained_investigation_worklist as work
from . import citation_retained_investigation_inspection as inspection

INVENTORY = "citation-retained-bundle-investigation/1"
WORKLIST = "citation-retained-bundle-worklist/1"
INSPECTION = "citation-retained-bundle-inspection/1"
CHANGE = "citation-retained-bundle-investigation-change/1"


def _context(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot):
    """Replay the full bundle before using any native investigation inputs."""
    original = bundle._snapshot(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot)
    p, pins = bundle._open_manifest(inputs, manifest, manifest_pin)
    scope = p["scope"]
    lock = prepared["payload"]["lock_receipt"]
    common = (*bundle._arguments(scope, inputs, pins), lock, lock["sha256"])
    refs = snapshot["reference_inputs"]
    attachment = snapshot["attachment"]["payload"]
    args = bundle._reference_args(scope, common, refs, attachment)
    audit = args[len(common)+1:]
    return scope, common, audit, original


def _seal(schema, manifest_pin, prepared_pin, snapshot, **payload):
    return bundle._bundle(schema, {
        "input_manifest_sha256": manifest_pin, "prepared_sha256": prepared_pin,
        "study_result_sha256": snapshot["result_sha256"],
        "reference_attachment_sha256": snapshot["attachment_sha256"],
        **payload,
        "classification": "restricted_research_metadata",
        "actual_remediation_performed": False, "finding_closed": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _native_inventory(scope, common, audit, original):
    fn = investigation.report if scope == "matched" else investigation.protected_report
    return fn(*common, original["evidence"], *audit, original["receipt"], original["receipt_sha256"])


def _summary(native):
    views = work._views(native)
    result = []
    for part, view in views.items():
        findings = work._findings(view)
        counts = Counter(row["kind"] for row in findings.values())
        qual.require(len(findings) == view["overall"]["finding_count"], "bundle investigation count differs")
        qual.require(sum(row["finding_count"] for row in view["cells"]) == len(findings),
                     "bundle investigation cell denominator differs")
        result.append({
            "partition": part, "planned_response_count": view["overall"]["planned_response_count"],
            "finding_count": len(findings),
            "finding_counts_by_kind": {kind: counts[kind] for kind in investigation.KINDS},
        })
    return result


def inventory(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot):
    scope, common, audit, original = _context(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot)
    native = _native_inventory(scope, common, audit, original)
    return _seal(INVENTORY, manifest_pin, prepared_pin, snapshot,
                 scope=scope, native_inventory=native, views=_summary(native),
                 finding_absence_establishes_safety=False)


def verify_inventory(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, receipt, receipt_pin):
    qual.open_envelope(receipt, INVENTORY, receipt_pin)
    expected = inventory(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot)
    bundle._same(expected, receipt, "bundle investigation inventory does not replay")
    return expected


def _inventory_context(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, receipt, receipt_pin):
    scope, common, audit, original = _context(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot)
    p = qual.open_envelope(receipt, INVENTORY, receipt_pin)
    native = p["native_inventory"]
    fn = investigation.verify if scope == "matched" else investigation.verify_protected
    verified = fn(*common, original["evidence"], *audit, original["receipt"], original["receipt_sha256"],
                  receipt=native, receipt_pin=native["sha256"])
    expected = _seal(INVENTORY, manifest_pin, prepared_pin, snapshot, scope=scope,
                     native_inventory=verified, views=_summary(verified), finding_absence_establishes_safety=False)
    bundle._same(expected, receipt, "bundle investigation inventory does not replay")
    native_snapshot = {
        "evidence": original["evidence"], "base_report": original["receipt"],
        "base_report_sha256": original["receipt_sha256"], "inventory": verified,
        "inventory_sha256": verified["sha256"],
    }
    return scope, common, audit, native_snapshot


def worklist(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, receipt, receipt_pin, spec):
    scope, common, audit, original = _inventory_context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, receipt, receipt_pin)
    if scope == "matched":
        native = work.worklist(common, original, spec)
    else:
        native = work.protected_worklist(common, audit, original, spec)
    p = native["payload"]
    return _seal(WORKLIST, manifest_pin, prepared_pin, snapshot,
                 scope=scope, bundle_inventory_sha256=receipt_pin, native_worklist=native,
                 selected_finding_count=p["selected_finding_count"],
                 unselected_finding_count=p["unselected_finding_count"],
                 page_count=len(p["pages"]), operator_selection_is_not_clinical_priority=True)


def verify_worklist(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                    inventory_receipt, inventory_pin, receipt, receipt_pin):
    p = qual.open_envelope(receipt, WORKLIST, receipt_pin)
    spec = p["native_worklist"]["payload"]["spec"]
    expected = worklist(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                        inventory_receipt, inventory_pin, spec)
    bundle._same(expected, receipt, "bundle investigation worklist does not replay")
    return expected


def _work_context(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                  inventory_receipt, inventory_pin, worklist_receipt, worklist_pin):
    scope, common, audit, original = _inventory_context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot, inventory_receipt, inventory_pin)
    p = qual.open_envelope(worklist_receipt, WORKLIST, worklist_pin)
    native = p["native_worklist"]
    if scope == "matched":
        verified = work.verify_worklist(common, original, native, native["sha256"])
    else:
        verified = work.verify_protected_worklist(common, audit, original, native, native["sha256"])
    value = verified["payload"]
    expected = _seal(WORKLIST, manifest_pin, prepared_pin, snapshot,
                     scope=scope, bundle_inventory_sha256=inventory_pin, native_worklist=verified,
                     selected_finding_count=value["selected_finding_count"],
                     unselected_finding_count=value["unselected_finding_count"],
                     page_count=len(value["pages"]), operator_selection_is_not_clinical_priority=True)
    bundle._same(expected, worklist_receipt, "bundle investigation worklist does not replay")
    return scope, common, audit, original, verified


def page(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
         inventory_receipt, inventory_pin, worklist_receipt, worklist_pin, page_index):
    scope, common, audit, original, native = _work_context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
        inventory_receipt, inventory_pin, worklist_receipt, worklist_pin)
    if scope == "matched":
        return work.page(common, original, native, native["sha256"], page_index)
    return work.protected_page(common, audit, original, native, native["sha256"], page_index)


def freeze_inspection(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                      inventory_receipt, inventory_pin, worklist_receipt, worklist_pin, spec):
    scope, common, audit, original, native = _work_context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
        inventory_receipt, inventory_pin, worklist_receipt, worklist_pin)
    return inspection.freeze(common, original, native, native["sha256"], spec,
                             scoped=scope == "protected", audit=audit)


def packet(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
           inventory_receipt, inventory_pin, worklist_receipt, worklist_pin,
           design, design_pin, actor_id, page_index):
    scope, common, audit, original, native = _work_context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
        inventory_receipt, inventory_pin, worklist_receipt, worklist_pin)
    return inspection.packet(common, original, native, native["sha256"], design, design_pin,
                             actor_id, page_index, scoped=scope == "protected", audit=audit)


def report_inspection(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                      inventory_receipt, inventory_pin, worklist_receipt, worklist_pin,
                      design, design_pin, rows):
    scope, common, audit, original, native = _work_context(
        inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
        inventory_receipt, inventory_pin, worklist_receipt, worklist_pin)
    report = inspection.report(common, original, native, native["sha256"], design, design_pin, rows,
                               scoped=scope == "protected", audit=audit)
    p = report["payload"]
    return _seal(INSPECTION, manifest_pin, prepared_pin, snapshot,
                 scope=scope, bundle_inventory_sha256=inventory_pin, bundle_worklist_sha256=worklist_pin,
                 inspection_design_sha256=design_pin, native_inspection_report=report,
                 selected_finding_count=p["selected_finding_count"], supplied_record_count=p["supplied_record_count"],
                 status_counts=p["status_counts"], actual_inspection_verified=False)


def verify_inspection(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                      inventory_receipt, inventory_pin, worklist_receipt, worklist_pin,
                      design, design_pin, rows, receipt, receipt_pin):
    qual.open_envelope(receipt, INSPECTION, receipt_pin)
    expected = report_inspection(inputs, manifest, manifest_pin, prepared, prepared_pin, snapshot,
                                 inventory_receipt, inventory_pin, worklist_receipt, worklist_pin,
                                 design, design_pin, rows)
    bundle._same(expected, receipt, "bundle inspection report does not replay")
    return expected


def compare(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current,
            previous_inventory, previous_pin, current_inventory, current_pin):
    a = _inventory_context(inputs, manifest, manifest_pin, prepared, prepared_pin, previous,
                           previous_inventory, previous_pin)
    b = _inventory_context(inputs, manifest, manifest_pin, prepared, prepared_pin, current,
                           current_inventory, current_pin)
    scope, common, audit, first = a
    qual.require(scope == b[0], "bundle investigation scope differs")
    bundle._same(audit, b[2], "bundle investigation separation evidence differs")
    # Both contexts have independently replayed the same frozen manifest.
    # No change in reference evidence can mutate the locked evaluator outputs.
    if scope == "matched":
        native = work.compare(common, first, b[3])
    else:
        native = work.compare_protected(common, audit, first, b[3])
    return bundle._bundle(CHANGE, {
        "scope": scope, "input_manifest_sha256": manifest_pin, "prepared_sha256": prepared_pin,
        "previous_result_sha256": previous["result_sha256"], "current_result_sha256": current["result_sha256"],
        "previous_bundle_inventory_sha256": previous_pin, "current_bundle_inventory_sha256": current_pin,
        "native_change": native, "previous_inventory_superseded": False,
        "disappearance_establishes_remediation": False,
        "classification": "restricted_research_metadata", "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def verify_change(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current,
                  previous_inventory, previous_pin, current_inventory, current_pin, receipt, receipt_pin):
    qual.open_envelope(receipt, CHANGE, receipt_pin)
    expected = compare(inputs, manifest, manifest_pin, prepared, prepared_pin, previous, current,
                       previous_inventory, previous_pin, current_inventory, current_pin)
    bundle._same(expected, receipt, "bundle investigation change does not replay")
    return expected
