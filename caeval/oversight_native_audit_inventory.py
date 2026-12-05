"""Native protected-study inventory for offline backup/restore and retention.

Read-only checks reconstruct canonical scientific ledger histories and
match native assignment and audit metadata. All protected study records
are retained. No source artifact access, automatic deletion, historical
authentication claim or clinical authorization is granted.
"""
import sqlite3

from . import oversight_audit as audit
from . import oversight_native_audit as native
from . import oversight_study_ledger as ledger
from .oversight_inventory_snapshot import read_snapshot

SCHEMA="protected-native-audit-inventory/1"
TABLES=("protected_native_audit_studies","protected_native_audit_events",
        "protected_native_audit_reviewers")


def inspect_connection(conn):
    """Verify one consistent read snapshot; never end a caller's transaction."""
    try:
        with read_snapshot(conn):
            return _inspect_snapshot(conn)
    except sqlite3.Error as exc:
        raise audit.AuditError("native protected audit inventory unavailable") from exc


def _inspect_snapshot(conn):
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        tables={r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?,?)",TABLES)}
        actions=tuple(native.AUDIT_PREFIX+k for k in native.KINDS)
        places=",".join("?" for _ in actions)
        # The inventory needs only the bounded study identifiers. Each
        # study's actual actor/action history is checked in native replay.
        logs=conn.execute(
            "SELECT CASE WHEN typeof(object_id)='text' AND length(CAST(object_id AS BLOB))=64"
            " AND instr(object_id,char(0))=0 AND object_id NOT GLOB '*[^0-9a-f]*'"
            " THEN object_id END AS object_id FROM audit WHERE outcome='ok' AND action IN ("+
            places+") ORDER BY seq LIMIT ?",
            (*actions,native.MAX_STUDIES*ledger.MAX_EVENTS+1)).fetchall()
        audit._require(len(logs)<=native.MAX_STUDIES*ledger.MAX_EVENTS,"native study audit inventory exceeds limit")
        log_ids={audit._digest(r["object_id"]) for r in logs}
        if not tables:
            audit._require(not logs,"native protected audit log exists without tables")
            identifiers=[]
        else:
            audit._require(tables==set(TABLES),"partial native protected audit table inventory")
            identifiers=native._study_ids(conn)
        audit._require(set(identifiers)==log_ids,
                       "native protected audit study inventory differs from access audit")
        events=bytes_used=0
        heads=[]
        for identifier in identifiers:
            row=native._row(conn,identifier)
            binding,state,history=native._load(conn,row)
            events+=len(history)
            bytes_used+=row["event_bytes"]
            audit._require(bytes_used<=native.MAX_WORKSPACE_BYTES,"native study inventory byte limit exceeded")
            heads.append({"native_study_id":row["id"],"binding_sha256":binding["sha256"],
                          "head_sha256":state.head,"phase":state.phase,"event_count":len(history)})
        if tables:
            audit._require(events==conn.execute("SELECT count(*) FROM protected_native_audit_events").fetchone()[0]
                           and 3*len(identifiers)==conn.execute("SELECT count(*) FROM protected_native_audit_reviewers").fetchone()[0]
                           and events==len(logs),"orphan or missing protected study event/assignment")
            for table in TABLES:
                audit._require(not conn.execute("PRAGMA foreign_key_check("+table+")").fetchone(),
                               "native study foreign key integrity failure")
        return audit._seal(SCHEMA,{
            "study_count":len(identifiers),"event_count":events,"event_bytes":bytes_used,
            "study_heads":heads,"eligible_for_automated_deletion":0,
            "external_source_cases_included":False,"native_metadata_integrity_checked":True,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    except (sqlite3.Error,TypeError,KeyError,IndexError,AttributeError) as exc:
        raise audit.AuditError("native protected audit inventory unavailable") from exc
    finally:
        conn.row_factory=previous


def check_checkpoint(conn,previous,expected_previous):
    """Compare exact independently retained pre-backup metadata to recovery."""
    audit._open(previous,SCHEMA,expected_previous)
    current=inspect_connection(conn)
    audit._require(audit._canonical(current)==audit._canonical(previous),
                   "native protected audit inventory differs from external checkpoint")
    return current
