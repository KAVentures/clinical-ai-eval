"""Native account-bound metadata association for protected replay packages.

Uses the existing institutional access database, account role checks,
buyer-plan loader and native audit log. Stores only bounded metadata and
append-only acknowledgement/withdrawal events. The restricted research
package itself stays in approved external local custody. No new clinical
claim state, live execution, browser authentication or patient records
store is introduced.

Callers MUST pass the authenticated server-side actor from the canonical
institutional session machinery, not a client-supplied actor mapping.
This module is a service boundary intended for later native routing.
"""
import json

from . import institution_access as access
from . import institution_research as studio
from . import research_buyer_coverage as native_coverage
from . import buyer_plan
from . import oversight_audit as audit
from . import oversight_audit_cli as native_io
from . import oversight_institution_handoff as handoff

ASSOCIATION_SCHEMA = "protected-institution-replay-association/1"
EVENT_SCHEMA = "protected-institution-replay-association-event/1"
VIEW_SCHEMA = "protected-institution-replay-view/1"
MAX_ASSOCIATIONS = 100
MAX_EVENTS = 2
ZERO = "0"*64
REASONS = frozenset(("scope_association_reviewed", "source_custody_uncertain",
                     "scope_or_target_changed", "incorrect_association",
                     "research_protocol_changed", "metadata_integrity_concern",
                     "institutional_withdrawal"))


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_replay_associations(
        digest TEXT PRIMARY KEY, buyer_plan_id TEXT NOT NULL,
        owner TEXT NOT NULL REFERENCES users(id),
        package_sha256 TEXT NOT NULL UNIQUE,
        payload TEXT NOT NULL, event_head TEXT NOT NULL,
        event_count INTEGER NOT NULL CHECK(event_count BETWEEN 0 AND 2))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_replay_association_events(
        association TEXT NOT NULL REFERENCES protected_replay_associations(digest),
        seq INTEGER NOT NULL,
        digest TEXT NOT NULL UNIQUE, payload TEXT NOT NULL,
        PRIMARY KEY(association,seq))""")
    conn.execute("""CREATE INDEX IF NOT EXISTS protected_replay_plan_owner
        ON protected_replay_associations(buyer_plan_id,owner)""")


def _json(raw):
    audit._require(isinstance(raw, str) and len(raw) <= handoff.MAX_METADATA_BYTES*2,
                   "invalid stored research metadata")
    return json.loads(raw, object_pairs_hook=native_io._unique,
                      parse_constant=native_io._constant)


def _actor(conn, actor, *roles):
    studio._actor(conn, actor, *roles)


def _plan(directory, plan_id):
    return native_coverage._buyer_plan(directory, audit._digest(plan_id))


def scope(directory, actor, plan_id, target_identity_sha256):
    """Prepare a scope commitment before the research programme is frozen."""
    with access.db(directory) as conn:
        _actor(conn, actor, "admin", "operator")
        result = handoff.scope(_plan(directory, plan_id), target_identity_sha256)
        access._audit(conn, actor["user_id"], "protected-replay-scope-prepared", plan_id)
        return result


def _receipt(plan_id, owner, metadata):
    return audit._seal(ASSOCIATION_SCHEMA, {
        "buyer_plan_id": plan_id,
        "owner": audit._token(owner),
        "package_sha256": metadata["payload"]["package_sha256"],
        "handoff_sha256": metadata["sha256"], "handoff": metadata,
        "association_is_clinical_approval": False,
        "independent_acknowledgement_required": True,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _stored(conn, association):
    row = conn.execute("SELECT * FROM protected_replay_associations WHERE digest=?",
                       (audit._digest(association),)).fetchone()
    if not row:
        raise access.AccessDenied("unknown research association")
    return row


def _owner_or_admin(conn, actor, row):
    _actor(conn, actor, "admin", "operator")
    if actor["role"] != "admin" and actor["user_id"] != row["owner"]:
        raise access.AccessDenied("research association unavailable")


def _read_receipt(row):
    receipt = _json(row["payload"])
    p = audit._open(receipt, ASSOCIATION_SCHEMA, row["digest"])
    metadata = p["handoff"]
    m = audit._open(metadata, handoff.HANDOFF_SCHEMA, p["handoff_sha256"])
    audit._require(p["owner"] == row["owner"] and
                   p["buyer_plan_id"] == row["buyer_plan_id"] == m["buyer_plan_id"] and
                   p["package_sha256"] == row["package_sha256"] == m["package_sha256"],
                   "stored research association differs from index")
    rebuilt = _receipt(row["buyer_plan_id"], row["owner"], metadata)
    audit._require(audit._canonical(rebuilt) == audit._canonical(receipt),
                   "stored research association does not reproduce")
    return receipt


def _event(association, seq, previous, actor_id, kind, reason, basis_sha256):
    audit._require(kind in ("acknowledge", "withdraw") and reason in REASONS,
                   "invalid research association event")
    if kind == "acknowledge":
        audit._require(reason == "scope_association_reviewed", "acknowledgement reason mismatch")
    else:
        audit._require(reason != "scope_association_reviewed", "withdrawal reason mismatch")
    return audit._seal(EVENT_SCHEMA, {
        "association_sha256": audit._digest(association),
        "sequence": audit._integer(seq, 1, MAX_EVENTS),
        "previous_event_sha256": audit._digest(previous),
        "actor_id": audit._token(actor_id), "kind": kind, "reason": reason,
        "basis_sha256": audit._digest(basis_sha256),
        "clinical_approval_recorded": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def _history(conn, row):
    receipt = _read_receipt(row)
    events = []
    previous = ZERO
    state = "awaiting_independent_acknowledgement"
    for record in conn.execute(
        "SELECT * FROM protected_replay_association_events WHERE association=? ORDER BY seq",
        (row["digest"],)
    ):
        seq = len(events)+1
        audit._require(seq <= MAX_EVENTS and record["seq"] == seq,
                       "invalid research association event sequence")
        envelope = _json(record["payload"])
        p = audit._open(envelope, EVENT_SCHEMA, record["digest"])
        audit._require(p["association_sha256"] == row["digest"] and
                       p["sequence"] == seq and p["previous_event_sha256"] == previous,
                       "broken research association event chain")
        rebuilt = _event(row["digest"], seq, previous, p["actor_id"], p["kind"],
                         p["reason"], p["basis_sha256"])
        audit._require(rebuilt == envelope, "stored association event does not reproduce")
        if p["kind"] == "acknowledge":
            audit._require(state == "awaiting_independent_acknowledgement" and
                           p["actor_id"] != row["owner"],
                           "invalid independent acknowledgement")
            state = "acknowledged_metadata_only"
        else:
            audit._require(state != "withdrawn", "withdrawn association cannot change")
            state = "withdrawn"
        previous = envelope["sha256"]
        events.append(envelope)
    audit._require(previous == row["event_head"] and len(events) == row["event_count"],
                   "stored research event head or count differs from history")
    from . import oversight_native_federation_lock as federation_lock
    federation_lock.verify_association(conn,receipt)
    from . import oversight_native_custody_registry as custody_registry
    custody_registry.association_status(conn,receipt,events)
    return receipt, state, previous, events


def attach(directory, actor, plan_id, target_identity_sha256, package,
           expected_package, mappings, custody_basis_sha256, *, confirmed=False,
           source_bridge=None, source_bridge_pins=None):
    """Explicitly attach independently pinned replay metadata to the native plan.

    The full package is verified outside the write transaction, then the
    native current plan and active actor are checked again under the
    transaction. Only the metadata receipt is persisted. Re-imports are
    rejected rather than overwriting evidence or changing its owner.
    """
    if confirmed is not True:
        raise access.AccessDenied("explicit supplementary evidence association required")
    with access.db(directory) as conn:
        _actor(conn, actor, "admin", "operator")
        native = _plan(directory, plan_id)
    metadata = handoff.prepare(native, target_identity_sha256, package,
                               expected_package, mappings, custody_basis_sha256,
                               source_bridge=source_bridge,source_bridge_pins=source_bridge_pins)
    receipt = _receipt(plan_id, actor["user_id"], metadata)
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin", "operator")
        audit._require(handoff.scope(_plan(directory, plan_id), target_identity_sha256) ==
                       metadata["payload"]["scope_binding"], "native buyer scope changed during import")
        if source_bridge is not None:
            from . import oversight_native_study_lock as prospective
            prospective.check_local_origin(conn,source_bridge,source_bridge_pins)
        if conn.execute("SELECT count(*) FROM protected_replay_associations").fetchone()[0] >= MAX_ASSOCIATIONS:
            raise access.AccessDenied("restricted research association limit reached")
        if conn.execute("SELECT digest FROM protected_replay_associations WHERE package_sha256=?",
                        (expected_package,)).fetchone():
            raise access.AccessDenied("package already associated; preserve the immutable record")
        conn.execute("INSERT INTO protected_replay_associations VALUES(?,?,?,?,?,?,?)",
                     (receipt["sha256"], plan_id, actor["user_id"], expected_package,
                      audit._canonical(receipt).decode("ascii"), ZERO, 0))
        access._audit(conn, actor["user_id"], "protected-replay-associated", receipt["sha256"])
        from . import oversight_native_federation_lock as federation_lock
        federation_lock.bind(conn,receipt)
    return {"association_sha256": receipt["sha256"], "event_head_sha256": ZERO,
            "association_status": "awaiting_independent_acknowledgement",
            "decision_grade": False, "deployment_authorized": False}


def _append(conn, actor, row, expected_head, kind, reason, basis):
    receipt, status, head, events = _history(conn, row)
    audit._require(audit._digest(expected_head) == head, "stale association event head")
    audit._require(status != "withdrawn", "association already withdrawn")
    if kind == "acknowledge":
        audit._require(status == "awaiting_independent_acknowledgement" and
                       actor["user_id"] != row["owner"],
                       "distinct active administrator acknowledgement required")
    event = _event(row["digest"], len(events)+1, head, actor["user_id"], kind, reason, basis)
    conn.execute("INSERT INTO protected_replay_association_events VALUES(?,?,?,?)",
                 (row["digest"], len(events)+1, event["sha256"],
                  audit._canonical(event).decode("ascii")))
    updated = conn.execute("UPDATE protected_replay_associations SET event_head=?,event_count=? "
                           "WHERE digest=? AND event_head=? AND event_count=?",
                           (event["sha256"], len(events)+1, row["digest"], head, len(events)))
    audit._require(updated.rowcount == 1, "association head changed during append")
    access._audit(conn, actor["user_id"], "protected-replay-"+kind, row["digest"])
    return {"association_sha256": receipt["sha256"], "event_head_sha256": event["sha256"],
            "association_status": "acknowledged_metadata_only" if kind == "acknowledge" else "withdrawn",
            "decision_grade": False, "deployment_authorized": False}


def acknowledge(directory, actor, association, expected_head, package, expected_package,
                basis_sha256, *, confirmed=False, source_bridge=None, source_bridge_pins=None):
    """Separate administrator replays exact package before acknowledgement.

    This is acknowledgement of supplementary metadata, NOT committee
    approval, clinical qualification, verified source accuracy or an
    institutional decision to deploy. The acknowledgement basis is an
    external record. A changed package cannot be acknowledged in place.
    """
    if confirmed is not True:
        raise access.AccessDenied("explicit independent acknowledgement required")
    with access.db(directory) as conn:
        _schema(conn)
        _actor(conn, actor, "admin")
        row = _stored(conn, association)
        receipt, status, head, _ = _history(conn, row)
        audit._require(status == "awaiting_independent_acknowledgement" and
                       actor["user_id"] != row["owner"] and head == audit._digest(expected_head),
                       "distinct administrator and current pending head required")
        p = receipt["payload"]
        native = _plan(directory, row["buyer_plan_id"])
    handoff.reverify(native, p["handoff"], p["handoff_sha256"], package, expected_package,
                     source_bridge=source_bridge,source_bridge_pins=source_bridge_pins)
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin")
        row = _stored(conn, association)
        audit._require(_read_receipt(row) == receipt, "association changed during replay")
        target = p["handoff"]["payload"]["scope_binding"]["payload"]["target_identity_sha256"]
        audit._require(handoff.scope(_plan(directory, row["buyer_plan_id"]), target) ==
                       p["handoff"]["payload"]["scope_binding"], "native scope changed during replay")
        if source_bridge is not None:
            from . import oversight_native_study_lock as prospective
            prospective.check_local_origin(conn,source_bridge,source_bridge_pins)
        return _append(conn, actor, row, expected_head, "acknowledge",
                       "scope_association_reviewed", basis_sha256)


def withdraw(directory, actor, association, expected_head, reason, basis_sha256,
             *, confirmed=False, expected_plan=None):
    """Record a terminal metadata withdrawal, even for an obsolete buyer plan."""
    if confirmed is not True:
        raise access.AccessDenied("explicit research association withdrawal required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin")
        row = _stored(conn, association)
        if expected_plan is not None:
            audit._require(row["buyer_plan_id"] == audit._digest(expected_plan),
                           "withdrawal does not match the selected buyer plan")
        return _append(conn, actor, row, expected_head, "withdraw", reason, basis_sha256)


def _current(directory, historical, plan_id):
    try:
        native = _plan(directory, plan_id)
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError):
        return False, historical
    return True, native


def _view_row(conn, row, native, is_current):
    receipt, status, head, events = _history(conn, row)
    p = receipt["payload"]
    metadata = p["handoff"]
    if is_current:
        bound = metadata["payload"]["scope_binding"]
        target = bound["payload"]["target_identity_sha256"]
        audit._require(handoff.scope(native, target) == bound, "research scope binding differs")
    effective = status if is_current or status == "withdrawn" else "native_scope_stale"
    from . import oversight_native_custody_registry as custody_registry
    custody = custody_registry.association_status(conn,receipt,events)
    return {
        "association_sha256": receipt["sha256"],
        "association_status": effective, "recorded_association_status": status,
        "event_head_sha256": head, "event_count": len(events),
        "handoff": metadata, "package_replayed_during_view": False,
        **({"federation_custody_reviews":custody} if custody else {}),
        "stored_metadata_integrity_checked": True,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    }


def overview(directory, actor, plan_id):
    """Restricted metadata view; native role and owner boundaries enforced.

    A stale native plan remains visible as historical metadata, never as
    current supplementary coverage. Corrupted association metadata is
    reported unavailable rather than guessed. No full package is loaded
    or replayed during a metadata view. Reviewers, observers and vendors
    cannot access this restricted view.
    """
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin", "operator")
        historical = buyer_plan.load(directory, audit._digest(plan_id), include_freshness=False)
        current, native = _current(directory, historical, plan_id)
        if actor["role"] == "admin":
            stored = conn.execute("SELECT * FROM protected_replay_associations WHERE buyer_plan_id=? ORDER BY digest",
                                  (plan_id,)).fetchall()
        else:
            stored = conn.execute("SELECT * FROM protected_replay_associations WHERE buyer_plan_id=? AND owner=? ORDER BY digest",
                                  (plan_id, actor["user_id"])).fetchall()
        rows = []
        for row in stored:
            try:
                rows.append(_view_row(conn, row, native, current))
            except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError):
                rows.append({"association_sha256": row["digest"],
                             "association_status": "metadata_unavailable",
                             "handoff": None, "package_replayed_during_view": False,
                             "decision_grade": False, "deployment_authorized": False})
        view = audit._seal(VIEW_SCHEMA, {
            "buyer_plan_id": plan_id, "native_plan_current": current,
            "scope_visibility": "all_associations" if actor["role"] == "admin" else "own_associations",
            "associations": rows, "native_suites": handoff.suite_projection(native, rows),
            "native_required_but_not_run": native["plan"]["selection"]["required_but_not_run"],
            "native_selection_modified": False, "native_claim_authority_modified": False,
            "package_replayed_during_view": False, "publication_safe": False,
            "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        })
        access._audit(conn, actor["user_id"], "protected-replay-metadata-viewed", plan_id)
        return view


HISTORY_SCHEMA = "protected-institution-replay-history/1"
REVERIFY_SCHEMA = "protected-institution-replay-reverification/1"


def history(directory, actor, association, expected_head):
    """Export exact restricted metadata history using an external head pin.

    The native store is trusted infrastructure, not an external timestamp
    or signature service. A separately retained head helps detect an
    unexpected history rewind. Full package contents remain external.
    """
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = _stored(conn, association)
        _owner_or_admin(conn, actor, row)
        receipt, status, head, events = _history(conn, row)
        audit._require(audit._digest(expected_head) == head, "association history pin mismatch")
        result = audit._seal(HISTORY_SCHEMA, {
            "association": receipt, "event_head_sha256": head,
            "recorded_association_status": status, "events": events,
            "externally_supplied_head_matches": True,
            "signature_present": False, "trusted_timestamp_present": False,
            "restricted_custodian_only": True, "publication_safe": False,
            "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        })
        access._audit(conn, actor["user_id"], "protected-replay-history-viewed", association)
        return result


def reverify(directory, actor, association, expected_head, package, expected_package, *,
             source_bridge=None, source_bridge_pins=None):
    """Recompute exact current association without adding a review event.

    Rechecks active role, native scope, association and history after the
    expensive replay. Never renews, acknowledges, unwithdraws or upgrades
    a claim. A stale/withdrawn association can be retained for history but
    is not eligible for this current-scope check.
    """
    with access.db(directory) as conn:
        _schema(conn)
        row = _stored(conn, association)
        _owner_or_admin(conn, actor, row)
        receipt, status, head, _ = _history(conn, row)
        audit._require(head == audit._digest(expected_head) and status != "withdrawn",
                       "current nonwithdrawn association head required")
        p = receipt["payload"]
        native = _plan(directory, row["buyer_plan_id"])
    handoff.reverify(native, p["handoff"], p["handoff_sha256"], package, expected_package,
                     source_bridge=source_bridge,source_bridge_pins=source_bridge_pins)
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = _stored(conn, association)
        _owner_or_admin(conn, actor, row)
        actual, actual_status, actual_head, _ = _history(conn, row)
        audit._require(actual == receipt and actual_status == status and actual_head == head,
                       "association changed during reverification")
        bound = p["handoff"]["payload"]["scope_binding"]
        target = bound["payload"]["target_identity_sha256"]
        audit._require(handoff.scope(_plan(directory, row["buyer_plan_id"]), target) == bound,
                       "native scope changed during reverification")
        if source_bridge is not None:
            from . import oversight_native_study_lock as prospective
            prospective.check_local_origin(conn,source_bridge,source_bridge_pins)
        result = audit._seal(REVERIFY_SCHEMA, {
            "association_sha256": association, "event_head_sha256": head,
            "package_sha256": expected_package, "buyer_plan_id": row["buyer_plan_id"],
            "association_status": status, "native_scope_current_at_replay": True,
            "package_recomputed": True, "association_state_changed": False,
            "acknowledgement_added": False, "scope_equivalence_verified": False,
            "scientific_success_inferred": False,
            "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        })
        access._audit(conn, actor["user_id"], "protected-replay-reverified", association)
        return result


RECOVERY_SCHEMA = "protected-institution-replay-recovery/1"


def recover(directory, actor, plan_id, package_sha256):
    """Recover metadata pins after interruption or local receipt loss.

    This is not a retry or write. The original association is located by
    exact buyer-plan and package digest. Ownership is checked before any
    metadata leaves the native service. A missing association and an
    unauthorized association both fail closed. No new package is stored
    and no clinical decision is inferred.
    """
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn, actor, "admin", "operator")
        row = conn.execute("SELECT * FROM protected_replay_associations "
                           "WHERE package_sha256=? AND buyer_plan_id=?",
                           (audit._digest(package_sha256), audit._digest(plan_id))).fetchone()
        if row is None:
            raise access.AccessDenied("research association unavailable")
        _owner_or_admin(conn, actor, row)
        receipt, status, head, events = _history(conn, row)
        result = audit._seal(RECOVERY_SCHEMA, {
            "association_sha256": receipt["sha256"],
            "event_head_sha256": head, "event_count": len(events),
            "buyer_plan_id": plan_id, "package_sha256": package_sha256,
            "recorded_association_status": status,
            "recovered_from_native_metadata": True,
            "package_recomputed": False, "association_state_changed": False,
            "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        })
        access._audit(conn, actor["user_id"], "protected-replay-recovery-viewed", receipt["sha256"])
        return result
