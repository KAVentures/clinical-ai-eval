"""Read-only integrity and retention inventory for native replay metadata.

This is deliberately not a deletion tool or a source-package backup.
The native institution database and access audit are the authorities.
Read-only verification checks that persisted associations and their
ordered event histories have matching existing native audit entries.
Neither this check nor a SQLite backup authenticates historical actors,
proves chronology, or protects against an administrator rewriting both
the metadata and the audit log. Independently retained pins remain
necessary.
"""
from collections import Counter
import sqlite3

from . import oversight_audit as audit
from . import oversight_institution_store as store

SCHEMA = "protected-native-replay-inventory/1"
TABLES = frozenset(("protected_replay_associations",
                    "protected_replay_association_events"))
ACTIONS = ("protected-replay-associated", "protected-replay-acknowledge",
           "protected-replay-withdraw")
MAX_AUDIT_RECORDS = store.MAX_ASSOCIATIONS * (store.MAX_EVENTS + 1)


def _tables(conn):
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?)",
        tuple(sorted(TABLES)))}


def _audit_rows(conn):
    # A legacy workspace has no replay tables or associated audit events.
    # Bounded reads refuse an oversized or inconsistent inventory.
    rows = conn.execute(
        "SELECT seq,actor,action,object_id FROM audit "
        "WHERE action IN (?,?,?) AND outcome='ok' ORDER BY seq LIMIT ?",
        (*ACTIONS, MAX_AUDIT_RECORDS+1)).fetchall()
    audit._require(len(rows) <= MAX_AUDIT_RECORDS, "protected replay audit inventory limit")
    grouped = {}
    for row in rows:
        seq, actor, action, association = tuple(row)
        audit._digest(association)
        audit._token(actor)
        audit._require(type(seq) is int and seq > 0, "invalid native replay audit sequence")
        grouped.setdefault(association, []).append((actor, action))
    return grouped


def _zero():
    return {
        "association_count": 0, "event_count": 0,
        "recorded_status_counts": {
            "awaiting_independent_acknowledgement": 0,
            "acknowledged_metadata_only": 0, "withdrawn": 0},
        "protected_association_heads": [],
        "metadata_eligible_for_automated_deletion": 0,
        "external_source_packages_included": False,
        "native_metadata_integrity_checked": True,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }


def inspect_connection(conn):
    """Check all native replay metadata using the caller's DB transaction.

    Compatible with a native database opened read-only by backup/restore.
    Does not create tables, update the audit log or inspect external
    source-package contents. Missing or partial tables and deleted
    associations are detected against the native successful-event audit.
    """
    previous_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        tables = _tables(conn)
        log = _audit_rows(conn)
        if not tables:
            audit._require(not log, "replay audit exists without metadata tables")
            return audit._seal(SCHEMA, _zero())
        audit._require(tables == TABLES, "partial native replay metadata schema")
        rows = conn.execute(
            "SELECT * FROM protected_replay_associations ORDER BY digest LIMIT ?",
            (store.MAX_ASSOCIATIONS+1,)).fetchall()
        audit._require(len(rows) <= store.MAX_ASSOCIATIONS, "protected replay association limit")
        audit._require({r["digest"] for r in rows} == set(log),
                       "protected replay association inventory differs from native audit")
        total_events = conn.execute(
            "SELECT count(*) FROM protected_replay_association_events").fetchone()[0]
        audit._require(0 <= total_events <= store.MAX_ASSOCIATIONS * store.MAX_EVENTS,
                       "protected replay event inventory limit")
        heads = []
        counts = Counter()
        known_events = 0
        for row in rows:
            receipt, status, head, events = store._history(conn, row)
            actual = [(row["owner"], "protected-replay-associated")]
            for event in events:
                p = event["payload"]
                actual.append((p["actor_id"], "protected-replay-"+p["kind"]))
            audit._require(actual == log[row["digest"]],
                           "protected replay event history differs from native audit")
            # Account role is historical, not inferred from present roles.
            # Foreign-key checks below require referenced owners exist.
            known_events += len(events)
            counts[status] += 1
            heads.append({"association_sha256": receipt["sha256"],
                          "event_head_sha256": head, "event_count": len(events),
                          "recorded_status": status})
        audit._require(known_events == total_events, "orphan or missing protected replay events")
        for table in sorted(TABLES):
            # The table identifiers are fixed constants, not input.
            audit._require(not conn.execute("PRAGMA foreign_key_check("+table+")").fetchone(),
                           "protected replay foreign-key integrity failure")
        out = _zero()
        out.update(association_count=len(rows), event_count=total_events,
                   protected_association_heads=heads,
                   recorded_status_counts={k: counts[k] for k in out["recorded_status_counts"]})
        return audit._seal(SCHEMA, out)
    except (sqlite3.Error, KeyError, TypeError, IndexError, AttributeError) as exc:
        raise audit.AuditError("protected native replay inventory unavailable") from exc
    finally:
        conn.row_factory = previous_factory


def summary(conn):
    """Counts for the native administrator retention interface."""
    p = inspect_connection(conn)["payload"]
    return {k:p[k] for k in (
        "association_count", "event_count", "recorded_status_counts",
        "metadata_eligible_for_automated_deletion", "external_source_packages_included",
        "native_metadata_integrity_checked")}


def check_checkpoint(conn, previous, expected_previous):
    """Check an independently retained pre-backup inventory against recovery.

    This requires exact equality, including every association and event
    head. It is intended for a stopped-workspace checkpoint, not a live
    workspace where legitimate new associations may appear. No restoration
    operation is performed. Does not verify the external package vault.
    """
    audit._open(previous, SCHEMA, expected_previous)
    current = inspect_connection(conn)
    audit._require(audit._canonical(current) == audit._canonical(previous),
                   "native replay metadata differs from independently retained checkpoint")
    return current
