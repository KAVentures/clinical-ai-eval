"""Native controlled citation evidence handoff, replaying existing components.

This is a fixed research artifact inventory, not a safety-case decision
engine or a new clinical reference. The native package, supplemental
reference, retained provenance and screening reports are all replayed
against the same original plan, collection and independently retained pins.
A replayed adverse or malformed artifact is not a favorable result.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_controlled_bridge as bridge
from . import citation_controlled_provenance as provenance
from . import citation_controlled_screening as screening

DESIGN = "controlled-citation-handoff-design/1"
REPORT = "controlled-citation-handoff-report/1"
COMPONENTS = ("supplemental_reference", "source_catalog", "retained_execution", "screening_attempts")


def _spec(spec):
    qual.fields(spec, ("handoff_id", "protocol_sha256", "required_components",
                       "source_policy_sha256", "source_catalog_sha256",
                       "screening_design_sha256", "research_only"))
    qual.require(spec["research_only"] is True, "research-only handoff required")
    qual.token(spec["handoff_id"])
    qual.digest(spec["protocol_sha256"])
    names = qual.array(spec["required_components"], len(COMPONENTS), 1)
    for name in names:
        qual.require(name in COMPONENTS, "unknown required component")
    qual.require(len(set(names)) == len(names), "duplicate required component")
    for field in ("source_policy_sha256", "source_catalog_sha256", "screening_design_sha256"):
        if spec[field] is not None:
            qual.digest(spec[field])
    if set(names) & {"source_catalog", "retained_execution"}:
        qual.digest(spec["source_policy_sha256"])
    if "source_catalog" in names:
        qual.digest(spec["source_catalog_sha256"])
    if "screening_attempts" in names:
        qual.digest(spec["screening_design_sha256"])
    if spec["source_catalog_sha256"] is not None:
        qual.digest(spec["source_policy_sha256"])
    return spec


def freeze(native_plan, native_pin, bridge_design, bridge_pin, spec):
    """Freeze required components and expected design/catalog commitments."""
    bridge._open(native_plan, native_pin, bridge_design, bridge_pin)
    _spec(spec)
    return qual.seal(DESIGN, {
        "native_plan_hash": native_pin, "bridge_design_sha256": bridge_pin, "spec": spec,
    })


def _open(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin):
    v = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(v, ("native_plan_hash", "bridge_design_sha256", "spec"))
    rebuilt = freeze(native_plan, native_pin, bridge_design, bridge_pin, v["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design), "controlled handoff design does not replay")
    return v["spec"]


def _reference(comparison, evidence):
    """Distinguish report presence, complete reviewers, and favorable findings."""
    p = comparison["payload"]
    completed = sum(row["native_status"] == "complete" for row in p["queries"])
    complete_rosters = sum(not proof["report"]["payload"]["missing_reviewers"] for proof in evidence)
    reviewed = len(evidence)
    qual.require(0 <= complete_rosters <= reviewed <= completed, "reference roster count mismatch")
    return {
        "status": "replayed" if complete_rosters == completed else "partial_replay",
        "planned_query_count": p["planned_query_count"], "completed_query_count": completed,
        "unavailable_response_count": p["planned_query_count"] - completed,
        "supplied_reference_report_count": reviewed,
        "completed_response_full_reviewer_roster_count": complete_rosters,
        "completed_response_missing_reference_report_count": completed - reviewed,
        "completed_response_partial_reviewer_roster_count": reviewed - complete_rosters,
        "comparison_report_sha256": comparison["sha256"],
    }


def _missing_provenance():
    return ({"status": "not_supplied", "source_catalog_receipt_sha256": None,
             "controlled_source_count": None},
            {"status": "not_supplied", "provenance_report_sha256": None,
             "completed_responses_missing_proof": None, "unavailable_responses": None})


def _provenance(spec, common, proof):
    if proof is None:
        return _missing_provenance()
    qual.fields(proof, ("policy", "source_proof", "execution_proofs", "receipt", "receipt_sha256"))
    policy_pin = qual.digest(spec["source_policy_sha256"])
    if proof["source_proof"] is not None:
        qual.fields(proof["source_proof"], ("catalog", "catalog_sha256", "documents"))
        qual.require(proof["source_proof"]["catalog_sha256"] == qual.digest(spec["source_catalog_sha256"]),
                     "retained catalog differs from frozen handoff")
    result = provenance.verify(*common, proof["policy"], policy_pin,
                               proof["source_proof"], proof["execution_proofs"],
                               proof["receipt"], proof["receipt_sha256"])
    p = result["payload"]
    catalog = p["controlled_source_catalog_receipt"]
    counts = p["proof_status_counts"]
    return (
        {"status": "not_supplied" if catalog is None else "replayed",
         "source_catalog_receipt_sha256": None if catalog is None else catalog["sha256"],
         "controlled_source_count": None if catalog is None else catalog["payload"]["controlled_source_count"]},
        {"status": "replayed" if counts["retained_execution_not_supplied"] == 0 else "partial_replay",
         "provenance_report_sha256": result["sha256"],
         "completed_responses_missing_proof": counts["retained_execution_not_supplied"],
         "unavailable_responses": counts["response_unavailable"]},
    )


def _screening(spec, common, evidence, proof, reference_pin):
    if proof is None:
        return {"status": "not_supplied", "screening_report_sha256": None,
                "completed_response_evaluator_inventories_missing": None,
                "missing_attempt_task_count": None, "retained_unavailable_task_count": None,
                "retained_invalid_task_count": None}
    qual.fields(proof, ("design", "attempt_sets", "receipt", "receipt_sha256"))
    expected = qual.digest(spec["screening_design_sha256"])
    result = screening.verify(*common[:4], proof["design"], expected, *common[4:],
                              evidence, proof["attempt_sets"], proof["receipt"], proof["receipt_sha256"])
    p = result["payload"]
    qual.require(p["supplemental_reference_report_sha256"] == reference_pin,
                 "screening reference differs from verified supplemental reference")
    inventory = p["overall"]["retained_attempt_inventory_by_evaluator"]
    missing_inventories = sum(row["completed_responses_without_attempt_inventory"] +
                              row.get("completed_responses_with_incomplete_batched_inventory", 0)
                              for row in inventory)
    missing_tasks = sum(row["tasks_without_attempt_inventory"] for row in inventory)
    parse = Counter()
    for row in inventory:
        parse.update(row["retained_attempt_parse_state_counts"])
    invalid = sum(count for state, count in parse.items() if state not in ("decoded", "unavailable"))
    component = {
        "status": "replayed" if missing_inventories == 0 else "partial_replay",
        "screening_report_sha256": result["sha256"],
        "completed_response_evaluator_inventories_missing": missing_inventories,
        "missing_attempt_task_count": missing_tasks,
        "retained_unavailable_task_count": parse["unavailable"],
        "retained_invalid_task_count": invalid,
    }
    if "presentation_locked_by_design" in p:
        component.update(presentation_locked_by_design=p["presentation_locked_by_design"],
                         presentation_roster_sha256=p["presentation_roster_sha256"],
                         prospective_presentation_registration_independently_verified=False)
    return component


def report(native_package, package_pin, bridge_design, bridge_pin, design, design_pin,
           inventory, inventory_pin, evidence, bridge_receipt, bridge_receipt_pin,
           native_comparison, native_comparison_pin, provenance_proof, screening_proof):
    """Replay the native package and required supplemental research artifacts.

    Completeness is conditional on completed candidate responses, and the
    original failed response denominator is separately retained. A present
    full-roster evaluator attempt may decode to unavailable or invalid.
    No absence of an adverse finding is asserted.
    """
    comparison = bridge.verify_native_comparison(
        native_package, package_pin, bridge_design, bridge_pin, inventory, inventory_pin,
        evidence, bridge_receipt, bridge_receipt_pin, native_comparison, native_comparison_pin)
    p = comparison["payload"]
    native_plan = native_package["plan"]
    native_pin = p["native_plan_hash"]
    spec = _open(native_plan, native_pin, bridge_design, bridge_pin, design, design_pin)
    common = (native_plan, native_pin, bridge_design, bridge_pin, native_package["responses"],
              p["native_tracepack_hash"], inventory, inventory_pin)
    ref = _reference(comparison, evidence)
    catalog, execution = _provenance(spec, common, provenance_proof)
    screen = _screening(spec, common, evidence, screening_proof, bridge_receipt_pin)
    components = {"supplemental_reference": ref, "source_catalog": catalog,
                  "retained_execution": execution, "screening_attempts": screen}
    gaps = sorted(name for name in spec["required_components"]
                  if components[name]["status"] != "replayed")
    return qual.seal(REPORT, {
        "native_package_digest": package_pin, "native_plan_hash": native_pin,
        "native_report_digest": p["native_report_digest"], "native_tracepack_hash": p["native_tracepack_hash"],
        "bridge_design_sha256": bridge_pin, "handoff_design_sha256": design_pin,
        "inventory_sha256": inventory_pin, "supplemental_report_sha256": bridge_receipt_pin,
        "native_comparison_sha256": comparison["sha256"],
        "required_components": spec["required_components"], "components": components,
        "required_components_not_fully_replayed": gaps,
        "required_artifact_rosters_complete_for_completed_responses": not gaps,
        "all_planned_responses_returned": ref["unavailable_response_count"] == 0,
        "required_artifact_rosters_complete_for_all_planned_responses":
            not gaps and ref["unavailable_response_count"] == 0,
        "comparison_status_counts": p["comparison_status_counts"],
        "queries_with_declared_reviewer_overlap": p["queries_with_declared_reviewer_overlap"],
        "native_package_replayed": True, "clinical_reference_replaced": False,
        "publisher_authenticity_verified": False, "actual_provider_execution_verified": False,
        "reference_independence_verified": False, "clinical_validation": False,
        "canonical_requirements_satisfied": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "The original native reference is replayed unchanged; no clinical finding is promoted.",
            "Required artifact roster completeness does not establish favorable labels or valid predictions.",
            "Failed candidate responses remain in the planned denominator.",
            "Identity, publisher provenance, actual execution and independence require external evidence.",
        ],
    })


def verify(native_package, package_pin, bridge_design, bridge_pin, design, design_pin,
           inventory, inventory_pin, evidence, bridge_receipt, bridge_receipt_pin,
           native_comparison, native_comparison_pin, provenance_proof, screening_proof,
           receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(native_package, package_pin, bridge_design, bridge_pin, design, design_pin,
                     inventory, inventory_pin, evidence, bridge_receipt, bridge_receipt_pin,
                     native_comparison, native_comparison_pin, provenance_proof, screening_proof)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "controlled handoff does not replay")
    return rebuilt
