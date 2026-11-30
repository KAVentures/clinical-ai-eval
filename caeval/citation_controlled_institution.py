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
    _authorized_study(directory, actor, identifier, native_plan_pin, native_report_pin)
    package = portable.from_study(directory, actor, identifier, confirmed=True)
    qual.require(package["kind"] == "citation" and package["plan"]["plan_hash"] == native_plan_pin
                 and package["report"]["digest"] == native_report_pin,
                 "native export no longer matches approved study")
    comparison = bridge.compare_native(package, package_pin, design, design_pin,
                                       inventory, inventory_pin, evidence,
                                       bridge_receipt, bridge_receipt_pin)
    result = _projection(identifier, native_plan_pin, native_report_pin,
                         package_pin, comparison)
    # Do not publish a success audit for a changed study or disabled account.
    # This preserves the existing native store's concurrency/OS-admin boundary.
    with access.db(directory) as conn:
        studio._schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        studio._actor(conn, actor, "admin")
        row = studio._row(conn, identifier)
        if (row["kind"] != "citation" or row["state"] != "analyzed" or
                row["plan_hash"] != native_plan_pin or row["report_hash"] != native_report_pin):
            raise access.AccessDenied("native study association changed during replay")
        studio._report(directory, conn, row)
        access._audit(conn, actor["user_id"], "research-citation-applicability-comparison", identifier)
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
