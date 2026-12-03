"""Blinded offline reference packets for the randomized workload trial.

The restricted observation envelope contains arm identity, time records
and the native case/output commitments. Never deliver it to a reviewer.
Only the opaque packet projection is intended for reviewer exchange.
Actual removal of identifying source content, authentication and private
key custody are external institutional responsibilities.
"""
import hashlib
import hmac

from . import oversight_audit as audit
from . import oversight_workload_protocol as protocol
from . import oversight_workload_measurement as measurement

PACKET_SCHEMA = "protected-workload-reference-packet/1"
SOURCE_SCHEMA = "protected-workload-reference-restricted-sources/1"
SUBMISSION_SCHEMA = "protected-workload-reference-submission/1"
MAX_PACKET = 500


def key_commitment(key_hex):
    return hashlib.sha256(b"protected-workload-reference-key/1\x00" +
                          audit._seed(key_hex)).hexdigest()


def _mac(key, domain, body):
    return hmac.new(key, domain.encode("ascii") + b"\x00" +
                    audit._canonical(body), hashlib.sha256).hexdigest()


def _context(args, key_hex, reviewer_id, limit):
    base, expected_base, plan, expected_plan, allocation, expected_allocation, observations, expected_observations = args
    p, a = protocol.verify_allocation(base, expected_base, plan, expected_plan,
                                      allocation, expected_allocation)
    observed = measurement.verify(*args)
    base_spec = audit.verify_plan(base, expected_base)
    reviewer_id = audit._token(reviewer_id)
    reviewers = base_spec["primary_reviewers"]
    adjudicator = base_spec["adjudicator"]
    audit._require(reviewer_id in set(reviewers) | {adjudicator},
                   "reviewer not assigned to independent reference role")
    audit._require(hmac.compare_digest(key_commitment(key_hex),
                                       p["review_blinding_key_commitment"]),
                   "reference blinding key mismatch")
    audit._require(key_hex != a["seed_reveal"] and
                   audit.seed_commitment(key_hex) != base_spec["seed_commitment"],
                   "reference key must differ from both randomization seeds")
    limit = audit._integer(limit, 1, MAX_PACKET)
    key = audit._seed(key_hex)
    index = {(r["unit_id"], r["reviewer_id"]): r for r in observed["reference_reviews"]}
    records = []
    for row in observed["unit_statuses"]:
        unit = row["unit_id"]
        if row["output_status"] != "available" or (unit, reviewer_id) in index:
            continue
        if reviewer_id == adjudicator:
            primaries = [index.get((unit, actor)) for actor in reviewers]
            if any(r is None for r in primaries):
                continue
            if (primaries[0]["label"] == primaries[1]["label"] and
                    primaries[0]["label"] != "indeterminate"):
                continue
        # A reviewer-specific assignment is bound to the exact output
        # and allocation without exposing either the arm or source ID.
        binding = [expected_plan, expected_allocation, reviewer_id, unit,
                   row["source_sha256"], row["policy_output_sha256"]]
        records.append({
            "assignment_id": _mac(key, "protected-workload-reference-assignment/1", binding),
            "source_commitment": _mac(key, "protected-workload-reference-source/1", binding),
            "unit_id": unit, "source_sha256": row["source_sha256"],
            "policy_output_sha256": row["policy_output_sha256"],
        })
    audit._require(len({r["assignment_id"] for r in records}) == len(records),
                   "opaque reference assignment collision")
    records.sort(key=lambda r: _mac(key, "protected-workload-reference-order/1",
                                    [expected_plan, reviewer_id, r["assignment_id"]]))
    return p, observed, records[:limit], limit


def _packet(args, reviewer_id, records, limit):
    return audit._seal(PACKET_SCHEMA, {
        "trial_plan_sha256": args[3],
        "observation_checkpoint_sha256": args[7],
        "reviewer_id": reviewer_id,
        "packet_limit": limit,
        "assignments": [{"assignment_id": r["assignment_id"],
                         "source_commitment": r["source_commitment"]} for r in records],
        "source_content_blinding_independently_verified": False,
        "reviewer_authentication_established": False,
    })


def packet(args, key_hex, reviewer_id, limit):
    """Produce a bounded opaque review queue, not a probability sample."""
    _, _, records, limit = _context(args, key_hex, reviewer_id, limit)
    return _packet(args, reviewer_id, records, limit)


def _verify_packet(args, key_hex, reviewer_id, supplied, expected_packet):
    payload = audit._open(supplied, PACKET_SCHEMA, expected_packet)
    audit._require(isinstance(payload, dict) and "packet_limit" in payload,
                   "invalid workload reviewer packet")
    _, observed, records, limit = _context(args, key_hex, reviewer_id,
                                           payload["packet_limit"])
    rebuilt = _packet(args, reviewer_id, records, limit)
    audit._require(audit._canonical(rebuilt) == audit._canonical(supplied),
                   "workload reviewer packet stale or altered")
    return observed, records


def resolve_packet(args, key_hex, reviewer_id, supplied, expected_packet):
    """Return exact source commitments to the custodian only."""
    _, records = _verify_packet(args, key_hex, reviewer_id, supplied, expected_packet)
    return audit._seal(SOURCE_SCHEMA, {
        "packet_sha256": expected_packet,
        "reviewer_id": reviewer_id,
        "source_records": records,
        "restricted_custodian_only": True,
        "reviewer_delivery_authorized": False,
        "decision_grade": False,
    })


def submit(args, key_hex, reviewer_id, supplied, expected_packet, rows):
    """Validate reviewer rows and create a successor observation envelope.

    The caller must transactionally check the old pinned observation
    digest and retain both predecessor and successor. A stale packet
    cannot be silently rebound, including when a different reviewer
    has submitted in the meantime. This pure function cannot persist,
    authenticate the actor, or establish that a clinician was blinded.
    """
    observed, records = _verify_packet(args, key_hex, reviewer_id, supplied, expected_packet)
    by_id = {r["assignment_id"]: r for r in records}
    seen = set()
    added = []
    for raw in audit._array(rows, len(records), 1):
        audit._fields(raw, ("assignment_id", "source_commitment", "label",
                            "reference_basis_sha256", "blinded_attested"),
                      "invalid blinded reference submission")
        key = audit._digest(raw["assignment_id"])
        audit._require(key in by_id and key not in seen,
                       "duplicate or unknown reference assignment")
        seen.add(key)
        source = by_id[key]
        audit._require(audit._digest(raw["source_commitment"]) == source["source_commitment"],
                       "reference submission source commitment mismatch")
        added.append({
            "unit_id": source["unit_id"], "source_sha256": source["source_sha256"],
            "allocation_sha256": args[5], "reviewer_id": reviewer_id,
            "policy_output_sha256": source["policy_output_sha256"],
            "label": raw["label"], "reference_basis_sha256": raw["reference_basis_sha256"],
            "blinded_attested": raw["blinded_attested"],
        })
    fields = ("observation_protocol_sha256", "unit_statuses", "shared_statuses",
              "unit_sessions", "shared_sessions", "reference_reviews")
    spec = {name: observed[name] for name in fields}
    spec["reference_reviews"] = observed["reference_reviews"] + added
    successor = measurement.freeze(*args[:6], spec)
    return audit._seal(SUBMISSION_SCHEMA, {
        "packet_sha256": expected_packet,
        "previous_observation_sha256": args[7],
        "successor_observation_sha256": successor["sha256"],
        "successor_observation": successor,
        "submitted_reference_count": len(added),
        "persisted": False, "restricted_custodian_only": True,
        "reviewer_authentication_established": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })
