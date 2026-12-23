"""Connect the protected audit to the existing native dataset integrity audit.

This is an offline, trusted-operator adapter. It verifies the native
manifest and its receipt instead of constructing a competing data audit.
It refuses repeated patient/lineage/content keys in the test partition:
an upstream approved independent-unit roster is required. A distinct
opaque key hides direct native record identifiers in reviewer packets.
"""
import hashlib
import hmac

from . import dataset_integrity as native
from . import oversight_audit as audit

SCHEMA = "protected-audit-native-holdout/1"


def _keys(native_key, opaque_key):
    audit._require(isinstance(native_key, bytes) and len(native_key) == 32 and
                   isinstance(opaque_key, bytes) and len(opaque_key) == 32 and
                   not hmac.compare_digest(native_key, opaque_key),
                   "distinct 32-byte native and opaque keys required")


def _mac(key, domain, value):
    return hmac.new(key, domain.encode("ascii") + b"\x00" +
                    native.canonical(value), hashlib.sha256).hexdigest()


def _verified_rows(manifest, receipt, native_key):
    audit._require(isinstance(receipt, dict) and
                   receipt.get("status") == "NO_DETECTED_OVERLAP" and
                   native.verify(manifest, native_key, receipt),
                   "native holdout audit is incomplete, failed or changed")
    rows = native.validate(manifest)
    holdout = [row for row in rows if row["partition"] == "test"]
    audit._require(1 <= len(holdout) <= audit.MAX_UNITS,
                   "holdout outside protected audit frame limit")
    for field in native.LINKS:
        keys = [row[field] for row in holdout]
        audit._require(all(key is not None for key in keys) and
                       len(set(keys)) == len(keys),
                       "holdout requires one unique patient/lineage/content unit")
    return holdout


def _sidecar(holdout, metadata):
    ids = {row["record_id"] for row in holdout}
    indexed = {}
    for row in audit._array(metadata, len(ids), len(ids)):
        audit._fields(row, ("record_id", "stratum_id", "priority",
                            "estimated_review_seconds"),
                      "invalid native holdout metadata")
        key = row["record_id"]
        audit._require(isinstance(key, str) and key in ids and key not in indexed,
                       "duplicate or unknown holdout metadata record")
        indexed[key] = {
            "record_id": key,
            "stratum_id": audit._token(row["stratum_id"]),
            "priority": audit._integer(row["priority"], 0, 10_000),
            "estimated_review_seconds": audit._integer(
                row["estimated_review_seconds"], 1, audit.MAX_DURATION_SECONDS),
        }
    audit._require(set(indexed) == ids,
                   "metadata must cover entire native test partition")
    return indexed


def _opaque(opaque_key, native_receipt_mac, row):
    # Domain separate unit identifier and source commitment. Neither raw
    # patient keys nor directly guessable unkeyed record hashes are exported.
    key = _mac(opaque_key, "protected-holdout-unit/1",
               [native_receipt_mac, row["record_id"]])
    source = _mac(opaque_key, "protected-holdout-source/1",
                  [native_receipt_mac, row["record_id"], row["content_sha256"]])
    return key, source


def freeze(manifest, receipt, native_key, opaque_key, metadata, settings):
    """Bind the entire verified native test partition to a new audit plan.

    The external protocol digest must cover approved endpoint, intended use,
    system identity, eligible-unit rule and reference procedure. This adapter
    verifies integrity and declared partition separation, not clinical
    eligibility, absence of unobserved duplicate patients or source validity.
    """
    _keys(native_key, opaque_key)
    holdout = _verified_rows(manifest, receipt, native_key)
    sidecar = _sidecar(holdout, metadata)
    audit._fields(settings, ("study_id", "endpoint_id", "protocol_sha256",
                             "strata", "discovery_budget", "seed_commitment",
                             "alpha_basis_points", "ceiling_basis_points",
                             "primary_reviewers", "adjudicator"),
                  "invalid holdout audit settings")
    protocol_digest = audit._digest(settings["protocol_sha256"])
    receipt_mac = audit._digest(receipt["receipt_mac"])
    manifest_mac = audit._digest(receipt["manifest_mac"])
    sidecar_mac = _mac(opaque_key, "protected-holdout-metadata/1",
                       [sidecar[key] for key in sorted(sidecar)])
    scope = audit._hash("protected-native-holdout-scope/1", {
        "protocol_sha256": protocol_digest,
        "native_receipt_mac": receipt_mac,
        "native_manifest_mac": manifest_mac,
        "metadata_mac": sidecar_mac,
        "study_id": audit._token(settings["study_id"]),
        "endpoint_id": audit._token(settings["endpoint_id"]),
    })
    frame = []
    for row in holdout:
        ident, source = _opaque(opaque_key, receipt_mac, row)
        meta = sidecar[row["record_id"]]
        frame.append({
            "unit_id": ident,
            "source_sha256": source,
            "stratum_id": meta["stratum_id"],
            "priority": meta["priority"],
            "estimated_review_seconds": meta["estimated_review_seconds"],
        })
    # The canonical audit validates the settings, sample sizes, roster and
    # unique opaque commitments. No native raw rows are retained in the plan.
    spec = {key: value for key, value in settings.items()
            if key != "protocol_sha256"}
    spec.update(scope_sha256=scope, frame=frame)
    plan = audit.freeze(spec)
    return audit._seal(SCHEMA, {
        "native_audit_schema": native.SCHEMA,
        "native_audit_design": receipt["design"],
        "native_receipt_mac": receipt_mac,
        "native_manifest_mac": manifest_mac,
        "metadata_mac": sidecar_mac,
        "protocol_sha256": protocol_digest,
        "native_test_units": len(holdout),
        "native_partition_counts": dict(receipt["counts"]),
        "audit_plan": plan,
        "native_source_records_verified": False,
        "independent_clinical_units_proven": False,
        "clinical_validation": False,
        "decision_grade": False,
    })


def verify(manifest, receipt, native_key, opaque_key, metadata, settings,
           binding, expected):
    audit._open(binding, SCHEMA, expected)
    rebuilt = freeze(manifest, receipt, native_key, opaque_key, metadata,
                     settings)
    audit._require(audit._canonical(rebuilt) == audit._canonical(binding),
                   "native holdout binding does not replay")
    return True


def resolve_packet(manifest, receipt, native_key, opaque_key, metadata,
                   settings, binding, expected, draw, expected_draw,
                   packet, expected_packet, reviewer_id, reviews=None):
    """Return private native record IDs only for a replayed current packet.

    This mapping is for the approved source-vault operator, NOT the reviewer.
    It contains native record identifiers and must stay in the local
    restricted workspace. The operator retrieves and blinds actual source
    material separately. No patient or lineage keys or clinical text are
    returned by the adapter. There is no authentication in this function.
    """
    verify(manifest, receipt, native_key, opaque_key, metadata, settings,
           binding, expected)
    plan = binding["payload"]["audit_plan"]
    audit._open(packet, audit.PACKET_SCHEMA, expected_packet)
    rebuilt = audit.review_packet(plan, plan["sha256"], draw, expected_draw,
                                  reviewer_id, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(packet),
                   "packet differs from current assignment")
    holdout = _verified_rows(manifest, receipt, native_key)
    mapping = {}
    for row in holdout:
        ident, source = _opaque(opaque_key, receipt["receipt_mac"], row)
        mapping[ident] = (row["record_id"], source)
    result = []
    for row in packet["payload"]["assignments"]:
        record_id, source = mapping[row["unit_id"]]
        audit._require(row["source_sha256"] == source,
                       "packet source commitment changed")
        result.append({"unit_id": row["unit_id"],
                       "source_sha256": source, "record_id": record_id})
    return {"schema": "protected-holdout-private-packet-mapping/1",
            "binding_sha256": expected,
            "packet_sha256": expected_packet,
            "reviewer_id": reviewer_id,
            "assignments": result,
            "restricted_operator_only": True,
            "decision_grade": False}
