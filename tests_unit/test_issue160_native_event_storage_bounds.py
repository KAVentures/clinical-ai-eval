"""Bounded native study-event custody under corrupted physical storage.

The tests cover raw SQLite storage contracts and real native account
operations. All records and source commitments are fictional fixtures.
A physical bound is not a clinical or historical identity attestation.
"""
from contextlib import closing
import sqlite3

import pytest

from caeval import institution_access as access
from caeval import oversight_audit as audit
from caeval import oversight_native_audit as native
from caeval import oversight_native_audit_inventory as inventory
from caeval import oversight_study_ledger as ledger
from tests_unit.test_oversight_native_audit import (
    SEED, head, make_workspace, open_study, rows, study_id,
)

STUDY = "fixture-study"
TABLE = "protected_native_audit_events"


@pytest.fixture
def stored():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE protected_native_audit_events("
            "study TEXT,seq INTEGER,digest TEXT,event BLOB,PRIMARY KEY(study,seq))")
        events = [audit._seal(ledger.EVENT_SCHEMA, {"fixture": i}) for i in range(3)]
        data = [audit._canonical(event) for event in events]
        conn.executemany("INSERT INTO protected_native_audit_events VALUES(?,?,?,?)",
                         [(STUDY, i + 1, e["sha256"], raw)
                          for i, (e, raw) in enumerate(zip(events, data))])
        yield conn, events, sum(map(len, data))


def call(stored):
    conn, events, size = stored
    return native._read_event_history(conn, STUDY, len(events), size)


def test_native_bounded_history_is_exact_and_canonical(stored):
    assert call(stored) == stored[1]
    assert call(stored) == call(stored)


@pytest.mark.parametrize("fault", [
    "omitted", "extra", "gap", "noninteger_seq", "empty",
    "wrong_storage_class", "digest_storage", "digest_long", "digest_nul",
    "oversized", "aggregate", "count", "claimed_bytes",
])
def test_preflight_refuses_invalid_metadata_before_any_event_decode(stored, monkeypatch, fault):
    conn, events, size = stored
    count, claimed = len(events), size
    if fault == "omitted":
        conn.execute("DELETE FROM protected_native_audit_events WHERE study=? AND seq=3", (STUDY,))
    elif fault == "extra":
        conn.execute("INSERT INTO protected_native_audit_events VALUES(?,?,?,?)",
                     (STUDY, 4, events[0]["sha256"], audit._canonical(events[0])))
    elif fault == "gap":
        conn.execute("UPDATE protected_native_audit_events SET seq=4 WHERE study=? AND seq=3", (STUDY,))
    elif fault == "noninteger_seq":
        conn.execute("UPDATE protected_native_audit_events SET seq='not-an-integer' WHERE study=? AND seq=3", (STUDY,))
    elif fault == "empty":
        conn.execute("UPDATE protected_native_audit_events SET event=zeroblob(0) WHERE study=? AND seq=3", (STUDY,))
    elif fault == "wrong_storage_class":
        conn.execute("UPDATE protected_native_audit_events SET event='opaque-text' WHERE study=? AND seq=3", (STUDY,))
    elif fault == "digest_storage":
        conn.execute("UPDATE protected_native_audit_events SET digest=? WHERE study=? AND seq=3",
                     (b"a" * 64, STUDY))
    elif fault == "digest_long":
        conn.execute("UPDATE protected_native_audit_events SET digest=? WHERE study=? AND seq=3",
                     ("a" * 65, STUDY))
    elif fault == "digest_nul":
        conn.execute("UPDATE protected_native_audit_events SET digest=? WHERE study=? AND seq=3",
                     ("a" * 64 + "\x00" + "b" * 1000, STUDY))
        # SQLite's TEXT length stops at a NUL; byte length does not.
        row = conn.execute("SELECT length(digest),length(CAST(digest AS BLOB))"
                           " FROM protected_native_audit_events WHERE seq=3").fetchone()
        assert tuple(row) == (64, 1065)
    elif fault == "oversized":
        maximum = max(len(audit._canonical(e)) for e in events) + 10
        monkeypatch.setattr(native, "MAX_EVENT_BYTES", maximum)
        conn.execute("UPDATE protected_native_audit_events SET event=zeroblob(?) WHERE study=? AND seq=3",
                     (maximum + 1, STUDY))
    elif fault == "aggregate":
        monkeypatch.setattr(native, "MAX_STUDY_BYTES", size)
        conn.execute("UPDATE protected_native_audit_events SET event=zeroblob(?) WHERE study=? AND seq=3",
                     (len(audit._canonical(events[-1])) + 1, STUDY))
    elif fault == "count":
        count += 1
    else:
        claimed -= 1
    calls = []

    def never(value):
        calls.append(value)
        raise AssertionError("event decoded before metadata validation")

    monkeypatch.setattr(ledger, "_load", never)
    with pytest.raises(audit.AuditError):
        native._read_event_history(conn, STUDY, count, claimed)
    assert calls == []


@pytest.mark.parametrize("fault", ["wrong-pin", "nonhex", "noncanonical", "scalar"])
def test_streaming_decode_retains_digest_and_canonical_json_checks(stored, fault):
    conn, events, size = stored
    if fault in ("wrong-pin", "nonhex"):
        conn.execute("UPDATE protected_native_audit_events SET digest=? WHERE study=? AND seq=3",
                     (("f" if fault == "wrong-pin" else "g") * 64, STUDY))
    else:
        raw = b"null" if fault == "scalar" else b'{ "noncanonical": true }'
        conn.execute("UPDATE protected_native_audit_events SET event=? WHERE study=? AND seq=3", (raw, STUDY))
        size = size - len(audit._canonical(events[-1])) + len(raw)
    with pytest.raises(audit.AuditError):
        native._read_event_history(conn, STUDY, len(events), size)


class ChangeAfterPreflight:
    """Simulate a nontransactional offline reader's changed physical rows."""

    def __init__(self, conn, mutation):
        self.conn = conn
        self.mutation = mutation
        self.changed = False

    def execute(self, sql, args=()):
        if "THEN event END AS event" in sql:
            assert not self.changed
            self.changed = True
            self.mutation(self.conn)
        return self.conn.execute(sql, args)


@pytest.mark.parametrize("fault", ["oversized", "text", "nul-digest", "missing", "extra", "changed-size"])
def test_second_pass_is_bounded_even_if_offline_database_changes(stored, monkeypatch, fault):
    conn, events, size = stored
    maximum = max(len(audit._canonical(e)) for e in events) + 10
    monkeypatch.setattr(native, "MAX_EVENT_BYTES", maximum)

    def change(c):
        if fault == "oversized":
            c.execute("UPDATE protected_native_audit_events SET event=zeroblob(?) WHERE seq=1",
                      (maximum + 1,))
        elif fault == "text":
            c.execute("UPDATE protected_native_audit_events SET event='text' WHERE seq=1")
        elif fault == "nul-digest":
            c.execute("UPDATE protected_native_audit_events SET digest=? WHERE seq=1",
                      ("a" * 64 + "\x00" + "x" * 1000,))
        elif fault == "missing":
            c.execute("DELETE FROM protected_native_audit_events WHERE seq=3")
        elif fault == "extra":
            c.execute("INSERT INTO protected_native_audit_events VALUES(?,?,?,?)",
                      (STUDY, 4, events[0]["sha256"], audit._canonical(events[0])))
        else:
            c.execute("UPDATE protected_native_audit_events SET event=zeroblob(?) WHERE seq=1",
                      (len(audit._canonical(events[0])) - 1,))

    proxy = ChangeAfterPreflight(conn, change)
    actual = ledger._load
    decoded = []

    def bounded(raw):
        assert len(raw) <= maximum
        decoded.append(raw)
        return actual(raw)

    monkeypatch.setattr(ledger, "_load", bounded)
    with pytest.raises(audit.AuditError):
        native._read_event_history(proxy, STUDY, len(events), size)
    assert proxy.changed
    expected_count = {"missing": 2, "extra": 3}.get(fault, 0)
    assert len(decoded) == expected_count


def test_native_account_routes_fail_closed_and_recover_exact_history(tmp_path, monkeypatch):
    workspace = make_workspace(tmp_path / "workspace")
    root, actors, _ = workspace
    _, opened = open_study(workspace, "bounded-event-read")
    ident = study_id(opened)
    packet = native.reviewer_packet(root, actors["a"], ident)
    good = native.manager_status(root, actors["owner"], ident)
    with access.db(root) as conn:
        pinned = inventory.inspect_connection(conn)
        original = conn.execute("SELECT event FROM protected_native_audit_events"
                                " WHERE study=? AND seq=2", (ident,)).fetchone()[0]
        lengths = conn.execute("SELECT length(binding) FROM protected_native_audit_studies"
                               " WHERE id=?", (ident,)).fetchone()[0]
        maximum = max(lengths, len(original), conn.execute(
            "SELECT max(length(event)) FROM protected_native_audit_events"
            " WHERE study=?", (ident,)).fetchone()[0]) + 10
        monkeypatch.setattr(native, "MAX_EVENT_BYTES", maximum)
        conn.execute("UPDATE protected_native_audit_events SET event=zeroblob(?)"
                     " WHERE study=? AND seq=2", (maximum + 1, ident))
    with pytest.raises(audit.AuditError, match="event record"):
        native.manager_status(root, actors["owner"], ident)
    with pytest.raises(audit.AuditError):
        native.reviewer_packet(root, actors["a"], ident)
    with pytest.raises(audit.AuditError):
        native.submit(root, actors["a"], ident, packet["sha256"], rows(packet), confirmed=True)
    manager = native.manager_index(root, actors["owner"])["payload"]["studies"]
    assert next(r for r in manager if r["native_study_id"] == ident)["phase"] == "unavailable"
    reviewer = native.reviewer_index(root, actors["a"])["payload"]["own_assignments"]
    blocked = next(r for r in reviewer if r["native_study_id"] == ident)
    assert blocked["status"] == "unavailable"
    assert blocked["own_available_assignments"] is None
    with access.db(root) as conn:
        with pytest.raises(audit.AuditError):
            inventory.inspect_connection(conn)
        assert conn.execute("SELECT head FROM protected_native_audit_studies WHERE id=?",
                            (ident,)).fetchone()[0] == head(opened)
        conn.execute("UPDATE protected_native_audit_events SET event=? WHERE study=? AND seq=2",
                     (original, ident))
    assert native.manager_status(root, actors["owner"], ident) == good
    assert native.reviewer_packet(root, actors["a"], ident) == packet
    with access.db(root) as conn:
        assert inventory.check_checkpoint(conn, pinned, pinned["sha256"]) == pinned
    # Exercise the separate bounded study binding and ID-index path.
    with access.db(root) as conn:
        original_binding = conn.execute("SELECT binding FROM protected_native_audit_studies"
                                        " WHERE id=?", (ident,)).fetchone()[0]
        conn.execute("UPDATE protected_native_audit_studies SET binding=zeroblob(?) WHERE id=?",
                     (maximum + 1, ident))
        assert native._row(conn, ident)["binding"] is None
        with pytest.raises(audit.AuditError):
            inventory.inspect_connection(conn)
    with pytest.raises(audit.AuditError, match="binding"):
        native.manager_status(root, actors["owner"], ident)
    manager = native.manager_index(root, actors["owner"])["payload"]["studies"]
    assert next(r for r in manager if r["native_study_id"] == ident)["phase"] == "unavailable"
    reviewer = native.reviewer_index(root, actors["a"])["payload"]["own_assignments"]
    assert next(r for r in reviewer if r["native_study_id"] == ident)["status"] == "unavailable"
    with access.db(root) as conn:
        conn.execute("UPDATE protected_native_audit_studies SET binding=? WHERE id=?",
                     (original_binding, ident))
        assert inventory.check_checkpoint(conn, pinned, pinned["sha256"]) == pinned
    # Recovery preserves legitimate assignment and does not qualify it.
    received = native.submit(root, actors["a"], ident, packet["sha256"], rows(packet), confirmed=True)
    assert received["payload"]["submitted_count"] == len(rows(packet))
    assert received["payload"]["clinical_validation"] is False
    assert received["payload"]["decision_grade"] is False
    assert received["payload"]["deployment_authorized"] is False
