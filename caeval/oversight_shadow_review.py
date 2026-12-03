"""Opaque, role-separated reviewer assignment for shadow outcome references.

The private key is externally governed and must be independently generated.
Packets contain only opaque assignment/source commitments and no prediction
content, arm identity, source event ID, patient grouping key or episode key.
The restricted custodian resolution is not an authenticated data delivery
boundary. Source content must be independently blinded before delivery.
"""
import hashlib
import hmac

from . import oversight_audit as audit
from . import oversight_shadow_protocol as protocol
from . import oversight_shadow_ledger as ledger

PLAN_SCHEMA = "protected-shadow-review-plan/1"
PACKET_SCHEMA = "protected-shadow-review-packet/1"
RESOLUTION_SCHEMA = "protected-shadow-review-restricted-resolution/1"
SUBMISSION_SCHEMA = "protected-shadow-review-prepared-submission/1"
REVIEW_ROLES = ("primary_a", "primary_b", "adjudicator")
MAX_ASSIGNMENTS = 500


def _key(value):
    return bytes.fromhex(audit._digest(value))


def key_commitment(key_hex):
    return hashlib.sha256(b"protected-shadow-review-key/1\x00" + _key(key_hex)).hexdigest()


def _mac(key, domain, value):
    return hmac.new(key, domain.encode("ascii") + b"\x00" +
                    audit._canonical(value), hashlib.sha256).hexdigest()


def freeze(snapshot, expected_snapshot, locked, expected_protocol, spec):
    """Lock a separate blinded reference delivery protocol and key commitment."""
    p = protocol.verify(snapshot, expected_snapshot, locked, expected_protocol)
    audit._fields(spec, ("review_protocol_sha256", "private_key_commitment",
                         "packet_size"), "invalid shadow review plan")
    return audit._seal(PLAN_SCHEMA, {
        "shadow_protocol_sha256": expected_protocol,
        "endpoint_id": p["endpoint_id"],
        "reference_protocol_sha256": p["reference_protocol_sha256"],
        "review_protocol_sha256": audit._digest(spec["review_protocol_sha256"]),
        "private_key_commitment": audit._digest(spec["private_key_commitment"]),
        "packet_size": audit._integer(spec["packet_size"], 1, MAX_ASSIGNMENTS),
        "source_content_blinding_independently_verified": False,
        "reviewer_authentication_established": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def _verify(snapshot, expected_snapshot, locked, expected_protocol, plan, expected_plan):
    p = audit._open(plan, PLAN_SCHEMA, expected_plan)
    fields = ("review_protocol_sha256", "private_key_commitment", "packet_size")
    audit._require(isinstance(p, dict) and all(k in p for k in fields),
                   "invalid shadow review plan envelope")
    rebuilt = freeze(snapshot, expected_snapshot, locked, expected_protocol,
                     {k: p[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(plan),
                   "shadow review plan does not replay")
    return p


def _role(state, site, reviewer):
    audit._require(site in state.sites, "unknown shadow review site")
    roles = state.sites[site]["actors"]
    matches = [role for role in REVIEW_ROLES if roles[role] == reviewer]
    audit._require(len(matches) == 1, "reviewer not assigned to this shadow site")
    return matches[0]


def _eligible(ep, reviewer, role):
    source = ep["outcome_source"]
    if source is None or source["status"] == "unavailable":
        return False
    if source["linkage"] != "verified_by_custodian":
        return False
    # Incomplete horizon sources cannot establish a non-event. Delay
    # routine primary assignment until a complete or event-observed
    # source exists; the ledger retains unresolved partial acquisitions.
    if source["status"] not in ("complete_horizon", "event_observed"):
        return False
    if role != "adjudicator":
        return reviewer not in ep["primary"] and ep["adjudication"] is None
    if ep["adjudication"] is not None or len(ep["primary"]) != 2:
        return False
    a, b = list(ep["primary"].values())
    return a["label"] != b["label"] or a["label"] == "indeterminate"


def _material(snapshot, expected_snapshot, locked, expected_protocol,
              plan, expected_plan, events, expected_head, key_hex, site, reviewer):
    p = _verify(snapshot, expected_snapshot, locked, expected_protocol, plan, expected_plan)
    state = ledger.replay(snapshot, expected_snapshot, locked, expected_protocol,
                          events, expected_head)
    audit._require(hmac.compare_digest(key_commitment(key_hex), p["private_key_commitment"]),
                   "shadow review private key mismatch")
    site, reviewer = audit._token(site), audit._token(reviewer)
    role = _role(state, site, reviewer)
    key = _key(key_hex)
    records = []
    seen = set()
    for ep in state.episodes.values():
        if ep["site_id"] != site or not _eligible(ep, reviewer, role):
            continue
        source = ep["outcome_source"]
        # Assignment IDs are role-specific and source-revision-specific.
        # An independently assigned primary cannot reuse another reader's
        # packet or a stale outcome source commitment.
        binding = [expected_plan, site, reviewer, role, ep["episode_key"],
                   source["event_sha256"], source["source_sha256"]]
        assignment = _mac(key, "protected-shadow-review-assignment/1", binding)
        commitment = _mac(key, "protected-shadow-review-source/1", binding)
        audit._require(assignment not in seen, "opaque assignment collision")
        seen.add(assignment)
        records.append({
            "assignment_id": assignment,
            "source_commitment": commitment,
            "episode_key": ep["episode_key"],
            "outcome_source_event_sha256": source["event_sha256"],
            "outcome_source_sha256": source["source_sha256"],
            "outcome_linkage_basis_sha256": source["linkage_basis_sha256"],
        })
    # Keyed deterministic ordering avoids exposing exposure chronology.
    # This is assignment ordering, NOT a random sample or a statistical
    # probability draw. Do not infer independence from this order.
    records.sort(key=lambda r: _mac(
        key, "protected-shadow-review-order/1",
        [expected_plan, site, reviewer, r["assignment_id"]]))
    return p, state, role, records[:p["packet_size"]], len(records)


def _packet(p, state, role, records, total, expected_plan, site, reviewer):
    return audit._seal(PACKET_SCHEMA, {
        "review_plan_sha256": expected_plan,
        "shadow_protocol_sha256": state.expected,
        "ledger_head_sha256": state.head,
        "endpoint_id": p["endpoint_id"],
        "reviewer_id": reviewer, "site_id": site,
        "assignments": [{"assignment_id": r["assignment_id"],
                         "source_commitment": r["source_commitment"]}
                        for r in records],
        # Omit total queue size, roles and source metadata from packet.
        "operator_must_enforce_external_content_blinding": True,
    })


def packet(snapshot, expected_snapshot, locked, expected_protocol,
           plan, expected_plan, events, expected_head, key_hex, site, reviewer):
    p, state, role, records, total = _material(
        snapshot, expected_snapshot, locked, expected_protocol,
        plan, expected_plan, events, expected_head, key_hex, site, reviewer)
    return _packet(p, state, role, records, total, expected_plan, site, reviewer)


def _verified_packet(context, site, reviewer, supplied_packet, expected_packet):
    p, state, role, records, total = _material(*context, site, reviewer)
    audit._open(supplied_packet, PACKET_SCHEMA, expected_packet)
    rebuilt = _packet(p, state, role, records, total, context[5], site, reviewer)
    audit._require(audit._canonical(rebuilt) == audit._canonical(supplied_packet),
                   "shadow reviewer packet stale or altered")
    return state, role, records


def resolve_packet(context, site, reviewer, supplied_packet, expected_packet):
    """Restricted source resolution; NEVER deliver this object to the reader."""
    state, role, records = _verified_packet(context, site, reviewer,
                                          supplied_packet, expected_packet)
    return audit._seal(RESOLUTION_SCHEMA, {
        "packet_sha256": expected_packet, "ledger_head_sha256": state.head,
        "site_id": site, "reviewer_id": reviewer,
        "source_records": records, "restricted_custodian_only": True,
        "reviewer_delivery_authorized": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def prepare_submission(context, site, reviewer, supplied_packet, expected_packet,
                       recorded_at, rows):
    """Validate blinded submissions and prepare exact raw journal events.

    Each submission is bound to the packet and exact source commitment.
    A subset may be submitted; missing assignments remain pending.
    This pure function DOES NOT persist events or advance a head.
    The returned events must be appended atomically using the exact
    original packet head. If the head changes, reissue and revalidate
    under an approved custodian procedure; do not silently rebind.
    """
    state, role, records = _verified_packet(context, site, reviewer,
                                           supplied_packet, expected_packet)
    index = {r["assignment_id"]: r for r in records}
    pending = []
    seen = set()
    for raw in audit._array(rows, len(records), 1):
        audit._fields(raw, ("assignment_id", "source_commitment", "label",
                            "reference_basis_sha256", "endpoint_event_at",
                            "blinded_attested"), "invalid blinded submission")
        key = audit._digest(raw["assignment_id"])
        audit._require(key in index and key not in seen,
                       "duplicate or unknown blinded assignment")
        seen.add(key)
        source = index[key]
        audit._require(audit._digest(raw["source_commitment"]) == source["source_commitment"],
                       "blinded submission source mismatch")
        pending.append({
            "kind": "adjudication" if role == "adjudicator" else "primary",
            "site_id": site, "actor_id": reviewer, "recorded_at": recorded_at,
            "data": {"episode_key": source["episode_key"],
                     "outcome_source_event_sha256": source["outcome_source_event_sha256"],
                     "label": raw["label"], "reference_basis_sha256": raw["reference_basis_sha256"],
                     "endpoint_event_at": raw["endpoint_event_at"],
                     "blinded_attested": raw["blinded_attested"]},
        })
    # The canonical ledger performs all endpoint and chronology checks
    # before an event batch is returned to the trusted custodian.
    previous = state.head
    events = []
    for raw in pending:
        event = ledger._event(state.count + 1, state.head, state.expected, raw)
        state.apply(event)
        events.append(event)
    return audit._seal(SUBMISSION_SCHEMA, {
        "packet_sha256": expected_packet, "previous_head_sha256": previous,
        "proposed_head_sha256": state.head,
        "raw_events": pending, "validated_event_sha256s": [e["sha256"] for e in events],
        "submission_count": len(pending), "restricted_custodian_only": True,
        "persisted": False, "external_checkpoint_updated": False,
        "reviewer_authentication_established": False,
        "decision_grade": False, "deployment_authorized": False,
    })
