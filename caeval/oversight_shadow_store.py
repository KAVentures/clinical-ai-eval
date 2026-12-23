"""Local transactional journal for the protected shadow research ledger.

The database is a restricted research artifact, not an authenticated
clinical data store or live service. It contains opaque identifiers and
digests only. Store it in an approved, private directory; enforce
encryption, retention, authorized access and trusted external head
custody separately. The implementation uses SQLite rollback journaling
and full synchronous writes, with a bounded batch transaction and
strict replay from the original protocol on every operation.
"""
import json
import os
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_shadow_ledger as ledger
from . import oversight_shadow_protocol as protocol

SCHEMA_VERSION = 1
EXPORT_SCHEMA = "protected-shadow-journal-export/1"
BATCH_SCHEMA = "protected-shadow-journal-append/1"
MAX_BATCH = 500
MAX_EVENT_BYTES = 16384
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_TIMEOUT_SECONDS = 30
TABLES = {"shadow_meta", "shadow_events"}


def _path(path, *, create=False):
    p = Path(path)
    audit._require(p.parent.is_dir() and not p.parent.is_symlink(),
                   "journal requires trusted existing directory")
    if create:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(p, flags, 0o600)
        os.close(fd)
    info = p.lstat()
    audit._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                   "journal must be a regular single-link file")
    if os.name == "posix":
        audit._require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                       "journal must be private and owner-controlled")
    # SQLite will open sidecars by path; reject existing suspicious
    # artifacts. This is not a defense against concurrent manipulation
    # of the directory by a privileged or unauthorized user.
    for suffix in ("-journal", "-wal", "-shm"):
        auxiliary = Path(str(p) + suffix)
        if auxiliary.exists() or auxiliary.is_symlink():
            aux = auxiliary.lstat()
            audit._require(stat.S_ISREG(aux.st_mode) and aux.st_nlink == 1,
                           "unsafe journal sidecar")
            if os.name == "posix":
                audit._require(aux.st_uid == os.getuid() and not aux.st_mode & 0o077,
                               "journal sidecar not private")
    return p


@contextmanager
def _connect(path, *, write=False, timeout=5):
    p = _path(path)
    timeout = audit._integer(timeout, 0, MAX_TIMEOUT_SECONDS)
    conn = sqlite3.connect(p.resolve().as_uri() + "?mode=rw", uri=True,
                           isolation_level=None, timeout=timeout)
    try:
        conn.execute("PRAGMA trusted_schema = OFF")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        audit._require(mode == "delete", "journal requires rollback DELETE mode")
        if not write:
            conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield conn
        except BaseException:
            conn.rollback()
            raise
        else:
            conn.commit()
    finally:
        conn.close()


def _decode(raw):
    audit._require(isinstance(raw, str) and len(raw) <= MAX_EVENT_BYTES,
                   "invalid or oversized stored shadow event")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            audit._require(key not in result, "duplicate JSON key in journal")
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise audit.AuditError("invalid stored journal JSON") from None


def _encoded(event):
    raw = audit._canonical(event).decode("ascii")
    audit._require(len(raw) <= MAX_EVENT_BYTES, "shadow journal event size exceeds limit")
    return raw


def _create_schema(conn):
    conn.execute("CREATE TABLE shadow_meta (singleton INTEGER PRIMARY KEY CHECK(singleton=1), "
                 "schema_version INTEGER NOT NULL, protocol_sha256 TEXT NOT NULL, "
                 "snapshot_sha256 TEXT NOT NULL, head_sha256 TEXT NOT NULL, "
                 "event_count INTEGER NOT NULL CHECK(event_count>=0), total_bytes INTEGER NOT NULL)")
    conn.execute("CREATE TABLE shadow_events (sequence INTEGER PRIMARY KEY CHECK(sequence>0), "
                 "event_sha256 TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)")


def initialize(path, snapshot, expected_snapshot, locked, expected_protocol):
    """Create a new empty journal, never overwrite an existing file."""
    protocol.verify(snapshot, expected_snapshot, locked, expected_protocol)
    p = _path(path, create=True)
    try:
        with _connect(p, write=True) as conn:
            _create_schema(conn)
            conn.execute("INSERT INTO shadow_meta VALUES(1,?,?,?,?,?,?)",
                         (SCHEMA_VERSION, expected_protocol, expected_snapshot,
                          ledger.GENESIS, 0, 0))
    except BaseException:
        # Only the file just created by this invocation may be removed.
        # The caller must use a trusted directory not subject to races.
        p.unlink(missing_ok=True)
        raise
    return audit._seal(BATCH_SCHEMA, {
        "protocol_sha256": expected_protocol, "previous_head_sha256": ledger.GENESIS,
        "head_sha256": ledger.GENESIS, "event_count": 0, "added_events": [],
        "external_checkpoint_updated": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def _schema(conn):
    objects = conn.execute(
        "SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
    audit._require(set(objects) == {("table", name) for name in TABLES},
                   "unexpected journal schema object")
    for table, expected in {
        "shadow_meta": ("singleton", "schema_version", "protocol_sha256", "snapshot_sha256",
                        "head_sha256", "event_count", "total_bytes"),
        "shadow_events": ("sequence", "event_sha256", "payload"),
    }.items():
        columns = tuple(row[1] for row in conn.execute("PRAGMA table_info(" + table + ")"))
        audit._require(columns == expected, "unexpected journal table schema")


def _load(conn, snapshot, expected_snapshot, locked, expected_protocol, expected_head):
    p = protocol.verify(snapshot, expected_snapshot, locked, expected_protocol)
    head = audit._digest(expected_head)
    _schema(conn)
    rows = conn.execute("SELECT singleton,schema_version,protocol_sha256,snapshot_sha256,"
                        "head_sha256,event_count,total_bytes FROM shadow_meta").fetchall()
    audit._require(len(rows) == 1, "invalid journal metadata inventory")
    one, version, protocol_sha, snapshot_sha, stored_head, count, byte_count = rows[0]
    audit._require(one == 1 and version == SCHEMA_VERSION and
                   protocol_sha == expected_protocol and snapshot_sha == expected_snapshot,
                   "journal belongs to another protocol or schema")
    audit._require(stored_head == head, "journal head differs from independent pin")
    audit._integer(count, 0, ledger.MAX_EVENTS)
    audit._integer(byte_count, 0, MAX_TOTAL_BYTES)
    state = ledger.State(p, expected_protocol)
    events = []
    observed_bytes = 0
    for sequence, digest, payload in conn.execute(
            "SELECT sequence,event_sha256,payload FROM shadow_events ORDER BY sequence"):
        audit._require(len(events) < ledger.MAX_EVENTS, "journal event limit exceeded")
        event = _decode(payload)
        audit._require(sequence == len(events) + 1 and isinstance(event, dict) and
                       event.get("sha256") == digest and _encoded(event) == payload,
                       "journal event index or canonical payload mismatch")
        observed_bytes += len(payload)
        audit._require(observed_bytes <= MAX_TOTAL_BYTES, "journal storage limit exceeded")
        state.apply(event)
        events.append(event)
    audit._require(state.head == head and state.count == count and
                   observed_bytes == byte_count, "journal metadata differs from replay")
    return state, events, byte_count


def append_batch(path, snapshot, expected_snapshot, locked, expected_protocol,
                 expected_head, raw_events, *, timeout=5):
    """Validate and atomically append a nonempty batch under an exact head pin.

    A second writer using a stale independently retained head is rejected
    after obtaining the write transaction. Validation of the entire batch
    precedes insertion. An invalid final event does not commit its valid
    predecessors. There is no automatic external pin advance; the caller
    must persist the resulting head independently and reconcile ambiguous
    commit outcomes under an approved recovery protocol.
    """
    raw_events = audit._array(raw_events, MAX_BATCH, 1)
    with _connect(path, write=True, timeout=timeout) as conn:
        state, _, byte_count = _load(conn, snapshot, expected_snapshot, locked,
                                     expected_protocol, expected_head)
        audit._require(state.count + len(raw_events) <= ledger.MAX_EVENTS,
                       "journal event limit exceeded")
        added = []
        encoded = []
        for raw in raw_events:
            event = ledger._event(state.count + 1, state.head, expected_protocol, raw)
            state.apply(event)
            payload = _encoded(event)
            byte_count += len(payload)
            audit._require(byte_count <= MAX_TOTAL_BYTES, "journal storage limit exceeded")
            encoded.append((state.count, event["sha256"], payload))
            added.append(event)
        conn.executemany("INSERT INTO shadow_events VALUES(?,?,?)", encoded)
        cursor = conn.execute("UPDATE shadow_meta SET head_sha256=?,event_count=?,total_bytes=? "
                              "WHERE singleton=1 AND head_sha256=?",
                              (state.head, state.count, byte_count, expected_head))
        audit._require(cursor.rowcount == 1, "journal head update conflict")
        result = audit._seal(BATCH_SCHEMA, {
            "protocol_sha256": expected_protocol,
            "previous_head_sha256": expected_head, "head_sha256": state.head,
            "event_count": state.count, "added_events": added,
            "external_checkpoint_updated": False, "decision_grade": False,
            "deployment_authorized": False,
        })
    return result


def export(path, snapshot, expected_snapshot, locked, expected_protocol,
           expected_head, *, timeout=5):
    """Export a replay-verified restricted journal, not a publication report."""
    with _connect(path, timeout=timeout) as conn:
        state, events, _ = _load(conn, snapshot, expected_snapshot, locked,
                                 expected_protocol, expected_head)
        return audit._seal(EXPORT_SCHEMA, {
            "protocol_sha256": expected_protocol, "snapshot_sha256": expected_snapshot,
            "head_sha256": expected_head, "checkpoint": state.checkpoint(),
            "events": events, "restricted_custodian_only": True, "publication_safe": False,
            "clinical_validation": False, "decision_grade": False,
            "deployment_authorized": False,
        })


def verify_export(snapshot, expected_snapshot, locked, expected_protocol,
                  expected_head, package, expected_package):
    p = audit._open(package, EXPORT_SCHEMA, expected_package)
    audit._require(isinstance(p, dict) and "events" in p, "invalid journal export")
    state = ledger.replay(snapshot, expected_snapshot, locked, expected_protocol,
                          p["events"], expected_head)
    total = sum(len(_encoded(e)) for e in p["events"])
    audit._require(total <= MAX_TOTAL_BYTES, "export storage limit exceeded")
    rebuilt = audit._seal(EXPORT_SCHEMA, {
        "protocol_sha256": expected_protocol, "snapshot_sha256": expected_snapshot,
        "head_sha256": expected_head, "checkpoint": state.checkpoint(),
        "events": p["events"], "restricted_custodian_only": True, "publication_safe": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })
    audit._require(audit._canonical(rebuilt) == audit._canonical(package),
                   "journal export does not replay")
    return True


def restore_new(path, snapshot, expected_snapshot, locked, expected_protocol,
                expected_head, package, expected_package):
    """Restore a verified export to a NEW journal, never silently overwrite.

    Source and destination head pins are identical; an operator must
    separately control the new location and ensure that two writable
    copies cannot diverge under the same authoritative identity.
    """
    verify_export(snapshot, expected_snapshot, locked, expected_protocol,
                  expected_head, package, expected_package)
    p = _path(path, create=True)
    try:
        with _connect(p, write=True) as conn:
            _create_schema(conn)
            events = package["payload"]["events"]
            encoded = [(i + 1, event["sha256"], _encoded(event))
                       for i, event in enumerate(events)]
            conn.execute("INSERT INTO shadow_meta VALUES(1,?,?,?,?,?,?)",
                         (SCHEMA_VERSION, expected_protocol, expected_snapshot,
                          expected_head, len(events), sum(len(r[2]) for r in encoded)))
            conn.executemany("INSERT INTO shadow_events VALUES(?,?,?)", encoded)
            _load(conn, snapshot, expected_snapshot, locked, expected_protocol, expected_head)
    except BaseException:
        p.unlink(missing_ok=True)
        raise
    return export(p, snapshot, expected_snapshot, locked, expected_protocol, expected_head)
