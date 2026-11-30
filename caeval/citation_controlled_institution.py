"""Server-side adapter to the existing institutional citation research store.

This module is not a public endpoint, independent authentication mechanism,
or new persistence layer. The caller must pass an actor resolved by the
existing authenticated institution server, enforce its CSRF/export controls,
and explicitly approve restricted research evidence access. Native access
checks, native evidence export and audit history are reused unchanged.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_controlled_bridge as bridge
from . import experimental_evidence as portable
from . import institution_access as access
from . import institution_research as studio

SCHEMA = "institution-citation-applicability-comparison/1"


def _authorized_study(directory, actor, identifier, native_plan_pin, native_report_pin):
    """Check current native study association under the existing account model."""
    with access.db(directory) as conn:
        studio._schema(conn)
        studio._actor(conn, actor, "admin")
        row = studio._row(conn, identifier)
        if (row["kind"] != "citation" or row["state"] != "analyzed" or
                row["plan_hash"] != native_plan_pin or row["report_hash"] != native_report_pin):
            raise access.AccessDenied("exact analyzed citation study required")
        return row


def _package(directory, actor, identifier, native_plan_pin, native_report_pin):
    _authorized_study(directory, actor, identifier, native_plan_pin, native_report_pin)
    package = portable.from_study(directory, actor, identifier, confirmed=True)
    qual.require(package["kind"] == "citation" and package["plan"]["plan_hash"] == native_plan_pin
                 and package["report"]["digest"] == native_report_pin,
                 "native export no longer matches approved study")
    return package


def _audit_success(directory, actor, identifier, native_plan_pin, native_report_pin, action):
    # Recheck association and account before recording a successful replay.
    with access.db(directory) as conn:
        studio._schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        studio._actor(conn, actor, "admin")
        row = studio._row(conn, identifier)
        if (row["kind"] != "citation" or row["state"] != "analyzed" or
                row["plan_hash"] != native_plan_pin or row["report_hash"] != native_report_pin):
            raise access.AccessDenied("native study association changed during replay")
        studio._report(directory, conn, row)
        access._audit(conn, actor["user_id"], action, identifier)


def compare_study(directory, actor, identifier, *, native_plan_pin, native_report_pin,
                  package_pin, design, design_pin, inventory, inventory_pin, evidence,
                  bridge_receipt, bridge_receipt_pin, confirmed=False):
    """Return a restricted metadata-only association receipt for a native study.

    The native package is read by the approved institutional export routine,
    not returned to the caller. That routine logs access to restricted
    material even if later supplemental replay fails. On success the native
    active administrator and current analyzed study pins are checked again
    and a separate comparison event is appended to the existing audit table.
    """
    if confirmed is not True:
        raise access.AccessDenied("explicit restricted research comparison approval required")
    for pin in (native_plan_pin, native_report_pin, package_pin, design_pin,
                inventory_pin, bridge_receipt_pin):
        qual.digest(pin)
    package = _package(directory, actor, identifier, native_plan_pin, native_report_pin)
    comparison = bridge.compare_native(package, package_pin, design, design_pin,
                                       inventory, inventory_pin, evidence,
                                       bridge_receipt, bridge_receipt_pin)
    result = _projection(identifier, native_plan_pin, native_report_pin,
                         package_pin, comparison)
    _audit_success(directory, actor, identifier, native_plan_pin, native_report_pin,
                   "research-citation-applicability-comparison")
    return result


def _projection(identifier, native_plan_pin, native_report_pin, package_pin, comparison):
    qual.token(identifier)
    p = comparison["payload"]
    return qual.seal(SCHEMA, {
        "native_study_id": identifier, "native_plan_hash": native_plan_pin,
        "native_report_digest": native_report_pin, "native_package_digest": package_pin,
        "native_comparison_sha256": comparison["sha256"],
        "supplemental_report_sha256": p["supplemental_report_sha256"],
        "planned_query_count": p["planned_query_count"],
        "comparison_status_counts": p["comparison_status_counts"],
        "queries_with_declared_reviewer_overlap": p["queries_with_declared_reviewer_overlap"],
        "classification": "restricted_research_metadata",
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "canonical_requirements_satisfied": False,
        "limitations": [
            "The native institution export and reference are not replaced.",
            "The receipt does not contain raw prompts, responses, source documents or reviewer labels.",
            "Metadata can still be sensitive and is not an anonymization certificate.",
            "An offline receipt cannot establish current account access or authenticate authorship.",
        ],
    })


def verify_projection(identifier, native_plan_pin, native_report_pin, package, package_pin,
                      design, design_pin, inventory, inventory_pin, evidence,
                      bridge_receipt, bridge_receipt_pin, receipt, receipt_pin):
    """Replay the association's content offline; never reassert live authorization.

    The study identifier is caller-retained provenance. Verifying this
    projection does not prove that the package came from a live institution
    or that the original access event was authentic. That requires native
    institutional custody and audit review.
    """
    qual.open_envelope(receipt, SCHEMA, receipt_pin)
    comparison = bridge.compare_native(package, package_pin, design, design_pin,
                                       inventory, inventory_pin, evidence,
                                       bridge_receipt, bridge_receipt_pin)
    p = comparison["payload"]
    qual.require(p["native_plan_hash"] == qual.digest(native_plan_pin) and
                 p["native_report_digest"] == qual.digest(native_report_pin),
                 "native association pins differ")
    rebuilt = _projection(identifier, native_plan_pin, native_report_pin, package_pin, comparison)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "institutional comparison projection does not replay")
    return rebuilt


HANDOFF_SCHEMA = "institution-citation-research-handoff/1"


def _handoff_projection(identifier, native_plan_pin, native_report_pin, package_pin, result):
    qual.token(identifier)
    p = result["payload"]
    qual.require(p["native_plan_hash"] == native_plan_pin and
                 p["native_report_digest"] == native_report_pin and
                 p["native_package_digest"] == package_pin, "handoff native association differs")
    return qual.seal(HANDOFF_SCHEMA, {
        "native_study_id": identifier, "native_plan_hash": native_plan_pin,
        "native_report_digest": native_report_pin, "native_package_digest": package_pin,
        "handoff_report_sha256": result["sha256"],
        "required_components": p["required_components"],
        "required_components_not_fully_replayed": p["required_components_not_fully_replayed"],
        "required_artifact_rosters_complete_for_completed_responses":
            p["required_artifact_rosters_complete_for_completed_responses"],
        "required_artifact_rosters_complete_for_all_planned_responses":
            p["required_artifact_rosters_complete_for_all_planned_responses"],
        "all_planned_responses_returned": p["all_planned_responses_returned"],
        "comparison_status_counts": p["comparison_status_counts"],
        "classification": "restricted_research_metadata",
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "canonical_requirements_satisfied": False,
        "limitations": [
            "The original native study is retained; no clinical reference or decision is replaced.",
            "Required artifact completeness does not imply favorable evidence.",
            "Restricted metadata can still be sensitive.",
            "Offline projection replay does not establish current account access or audit authorship.",
        ],
    })


def handoff_study(directory, actor, identifier, *, native_plan_pin, native_report_pin,
                  package_pin, bridge_design, bridge_pin, handoff_design, handoff_pin,
                  inventory, inventory_pin, evidence, bridge_receipt, bridge_receipt_pin,
                  native_comparison, native_comparison_pin, provenance_proof,
                  screening_proof, confirmed=False):
    """Replay the native study and full supplemental handoff inside the existing boundary.

    The caller must pass a server-resolved actor with the existing session
    and CSRF controls. This does not register a new route or persist the
    supplied supplemental evidence. Native export and successful handoff
    comparison are independently logged through the existing audit API.
    """
    from . import citation_controlled_handoff as handoff
    if confirmed is not True:
        raise access.AccessDenied("explicit restricted research handoff approval required")
    for pin in (native_plan_pin, native_report_pin, package_pin, bridge_pin, handoff_pin,
                inventory_pin, bridge_receipt_pin, native_comparison_pin):
        qual.digest(pin)
    package = _package(directory, actor, identifier, native_plan_pin, native_report_pin)
    result = handoff.report(package, package_pin, bridge_design, bridge_pin,
                            handoff_design, handoff_pin, inventory, inventory_pin,
                            evidence, bridge_receipt, bridge_receipt_pin,
                            native_comparison, native_comparison_pin, provenance_proof, screening_proof)
    projection = _handoff_projection(identifier, native_plan_pin, native_report_pin, package_pin, result)
    _audit_success(directory, actor, identifier, native_plan_pin, native_report_pin,
                   "research-citation-applicability-handoff")
    return projection


def verify_handoff_projection(identifier, native_plan_pin, native_report_pin,
                              package, package_pin, bridge_design, bridge_pin,
                              handoff_design, handoff_pin, inventory, inventory_pin,
                              evidence, bridge_receipt, bridge_receipt_pin,
                              native_comparison, native_comparison_pin, provenance_proof,
                              screening_proof, receipt, receipt_pin):
    """Independently replay projection content from retained native evidence."""
    from . import citation_controlled_handoff as handoff
    qual.open_envelope(receipt, HANDOFF_SCHEMA, receipt_pin)
    result = handoff.report(package, package_pin, bridge_design, bridge_pin,
                            handoff_design, handoff_pin, inventory, inventory_pin,
                            evidence, bridge_receipt, bridge_receipt_pin,
                            native_comparison, native_comparison_pin, provenance_proof, screening_proof)
    rebuilt = _handoff_projection(identifier, qual.digest(native_plan_pin),
                                  qual.digest(native_report_pin), package_pin, result)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "institutional handoff projection does not replay")
    return rebuilt
