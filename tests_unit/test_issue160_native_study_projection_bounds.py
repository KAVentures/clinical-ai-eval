"""Bounded study binding and index enumeration for native audit custody.

These tests use SQLite and opaque fictional metadata. No authenticated
clinical reviewer, patient data or production institution is involved.
"""
from contextlib import closing
import sqlite3

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_native_audit as native
from caeval import oversight_study_ledger as ledger
from tests_unit.test_oversight_native_audit import d


@pytest.fixture
def database():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.row_factory = sqlite3.Row
        # This isolated schema fixture has no institution account tables.
        conn.execute("PRAGMA foreign_keys=OFF")
        native._schema(conn)
        rows = [
            (d("study-a"), "owner", d("plan-a"), b"binding-a", d("binding-a"),
             d("head-a"), 1, 10, "frozen"),
            (d("study-b"), "other", d("plan-b"), b"binding-b", d("binding-b"),
             d("head-b"), 2, 20, "review"),
        ]
        conn.executemany("INSERT INTO protected_native_audit_studies VALUES(?,?,?,?,?,?,?,?,?)", rows)
        conn.executemany("INSERT INTO protected_native_audit_reviewers VALUES(?,?,?)",
                         [(rows[0][0], "reviewer-a", "primary"),
                          (rows[1][0], "reviewer-a", "primary"),
                          (rows[1][0], "reviewer-b", "adjudicator")])
        yield conn, rows


def test_native_projection_preserves_every_original_column_and_filter(database):
    conn, rows = database
    for raw in rows:
        result = native._row(conn, raw[0])
        assert tuple(result) == raw
        assert tuple(result.keys()) == (
            "id", "owner", "plan_sha256", "binding", "binding_sha256", "head",
            "event_count", "event_bytes", "phase",
        )
    ids = sorted(row[0] for row in rows)
    assert native._study_ids(conn) == ids
    assert native._study_ids(conn, owner="owner") == [rows[0][0]]
    assert native._study_ids(conn, owner="other") == [rows[1][0]]
    assert native._study_ids(conn, reviewer="reviewer-a") == ids
    assert native._study_ids(conn, reviewer="reviewer-b") == [rows[1][0]]
    assert native._study_ids(conn, reviewer="unassigned") == []
    with pytest.raises(audit.AuditError):
        native._study_ids(conn, owner="owner", reviewer="reviewer-a")
    with pytest.raises(audit.AuditError):
        native._study_ids(conn, owner="malformed account")


@pytest.mark.parametrize("column,value", [
    ("binding", b""),
    ("binding", "not-a-blob"),
    ("binding", b"x" * 100),
    ("owner", "x" * 97),
    ("owner", "owner\x00" + "x" * 100),
    ("owner", b"owner"),
    ("plan_sha256", "a" * 64 + "\x00" + "x" * 100),
    ("binding_sha256", "a" * 65),
    ("head", "\u00e9" * 64),
    ("head", b"a" * 64),
    ("event_count", "not-an-integer"),
    ("event_bytes", "not-an-integer"),
    ("phase", "x" * 17),
])
def test_corrupt_storage_class_or_oversized_value_is_not_returned(database, monkeypatch, column, value):
    conn, rows = database
    ident = rows[0][0]
    monkeypatch.setattr(native, "MAX_EVENT_BYTES", 32)
    # Column names are from the fixed test table above, never user input.
    conn.execute("UPDATE protected_native_audit_studies SET " + column + "=? WHERE id=?",
                 (value, ident))
    result = native._row(conn, ident)
    assert result[column] is None
    assert result["id"] == ident
    assert native._row(conn, rows[1][0])["binding"] == rows[1][3]


def test_inventory_materializes_only_ids_and_refuses_excess_rows(database, monkeypatch):
    conn, rows = database
    queries = []
    conn.set_trace_callback(queries.append)
    assert len(native._study_ids(conn)) == 2
    assert len(native._study_ids(conn, reviewer="reviewer-a")) == 2
    assert len(native._study_ids(conn, owner="owner")) == 1
    conn.set_trace_callback(None)
    assert len(queries) == 3
    assert all("s.binding" not in q and "SELECT *" not in q for q in queries)
    monkeypatch.setattr(native, "MAX_STUDIES", 1)
    with pytest.raises(audit.AuditError, match="inventory exceeds limit"):
        native._study_ids(conn)
    with pytest.raises(audit.AuditError, match="inventory exceeds limit"):
        native._study_ids(conn, reviewer="reviewer-a")
    assert native._study_ids(conn, owner="owner") == [rows[0][0]]


def test_malformed_identifier_cannot_escape_through_inventory(database):
    conn, rows = database
    raw = list(rows[0])
    raw[0] = "a" * 64 + "\x00" + "x" * 1000
    raw[2] = d("different-plan")
    raw[4] = d("different-binding")
    conn.execute("INSERT INTO protected_native_audit_studies VALUES(?,?,?,?,?,?,?,?,?)", raw)
    # No unbounded or invalid identifier is emitted as a navigation row.
    with pytest.raises(audit.AuditError):
        native._study_ids(conn)
    with pytest.raises(audit.AuditError):
        native._study_ids(conn, owner="owner")
    assert native._study_ids(conn, owner="other") == [rows[1][0]]
    assert native._study_ids(conn, reviewer="reviewer-a") == sorted(r[0] for r in rows)


def test_native_id_filter_does_not_accept_sql_like_input(database):
    conn, rows = database
    with pytest.raises(audit.AuditError):
        native._study_ids(conn, owner="owner' OR 1=1 --")
    with pytest.raises(audit.AuditError):
        native._row(conn, "x' OR 1=1 --")
    assert native._study_ids(conn) == sorted(r[0] for r in rows)


def make_roster(database):
    conn, rows = database
    ident = rows[1][0]
    conn.execute("INSERT INTO protected_native_audit_reviewers VALUES(?,?,?)",
                 (ident, "reviewer-c", "primary"))
    return conn, ident


def test_native_roster_preserves_exact_three_role_rows(database):
    conn, ident = make_roster(database)
    assert native._reviewer_roster(conn, ident) == [
        {"reviewer_id": "reviewer-a", "role": "primary"},
        {"reviewer_id": "reviewer-b", "role": "adjudicator"},
        {"reviewer_id": "reviewer-c", "role": "primary"},
    ]


@pytest.mark.parametrize("fault", ["missing", "extra", "role", "blob-role",
                                  "long-reviewer", "nul-reviewer", "blob-reviewer"])
def test_roster_reads_fail_closed_on_corrupt_metadata(database, fault):
    conn, ident = make_roster(database)
    if fault == "missing":
        conn.execute("DELETE FROM protected_native_audit_reviewers WHERE study=? AND reviewer='reviewer-c'", (ident,))
    elif fault == "extra":
        conn.execute("INSERT INTO protected_native_audit_reviewers VALUES(?,?,?)",
                     (ident, "reviewer-d", "primary"))
    elif fault in ("role", "blob-role"):
        conn.execute("UPDATE protected_native_audit_reviewers SET role=? WHERE study=? AND reviewer='reviewer-c'",
                     ("x" * 1000 if fault == "role" else b"primary", ident))
    else:
        replacement = {"long-reviewer": "x" * 1000,
                       "nul-reviewer": "a" * 96 + "\x00" + "b" * 1000,
                       "blob-reviewer": b"reviewer-c"}[fault]
        conn.execute("UPDATE protected_native_audit_reviewers SET reviewer=?"
                     " WHERE study=? AND reviewer='reviewer-c'", (replacement, ident))
    with pytest.raises(audit.AuditError):
        native._reviewer_roster(conn, ident)


def test_native_audit_actor_projection_and_count_boundary(database, monkeypatch):
    conn, rows = database
    ident = rows[0][0]
    conn.execute("CREATE TABLE audit(seq INTEGER PRIMARY KEY,actor TEXT,action TEXT,object_id TEXT,outcome TEXT)")
    entries = [
        ("owner", native.AUDIT_PREFIX + "freeze", ident, "ok"),
        ("owner", native.AUDIT_PREFIX + "draw", ident, "ok"),
        ("reviewer-a", native.AUDIT_PREFIX + "reviews", ident, "ok"),
        ("owner", native.AUDIT_PREFIX + "manager-viewed", ident, "ok"),
        ("reviewer-b", native.AUDIT_PREFIX + "reviews", ident, "denied"),
        ("owner", native.AUDIT_PREFIX + "freeze", rows[1][0], "ok"),
    ]
    conn.executemany("INSERT INTO audit(actor,action,object_id,outcome) VALUES(?,?,?,?)", entries)
    assert native._audit_rows(conn, ident) == [(actor, action) for actor, action, _, _ in entries[:3]]
    monkeypatch.setattr(ledger, "MAX_EVENTS", 2)
    with pytest.raises(audit.AuditError, match="audit exceeds event limit"):
        native._audit_rows(conn, ident)
    monkeypatch.setattr(ledger, "MAX_EVENTS", 3)
    for value in ("x" * 1000, "a" * 96 + "\x00" + "b" * 1000, b"owner", "invalid actor"):
        conn.execute("UPDATE audit SET actor=? WHERE seq=1", (value,))
        with pytest.raises(audit.AuditError):
            native._audit_rows(conn, ident)
    conn.execute("UPDATE audit SET actor='owner' WHERE seq=1")
    assert len(native._audit_rows(conn, ident)) == 3


@pytest.mark.parametrize("column,raw", [
    ("owner", b"owner\xff"),
    ("owner", b"owner\x00"),
    ("owner", b"-invalid"),
    ("owner", b"invalid actor"),
    ("plan_sha256", b"a" * 63 + b"\xff"),
    ("plan_sha256", b"a" * 63 + b"\x00"),
    ("binding_sha256", b"A" * 64),
    ("head", b"a" * 63 + b"\xff"),
    ("phase", b"review\xff"),
])
def test_corrupt_text_is_rejected_before_driver_decodes_it(database, column, raw):
    conn, rows = database
    ident = rows[0][0]
    conn.execute("UPDATE protected_native_audit_studies SET " + column +
                 "=CAST(? AS TEXT) WHERE id=?", (raw, ident))
    assert native._row(conn, ident)[column] is None
    assert tuple(native._row(conn, rows[1][0])) == rows[1]


def test_inventory_rejects_non_utf8_study_identifier(database):
    conn, rows = database
    raw = list(rows[0])
    raw[0] = b"a" * 63 + b"\xff"
    raw[2] = d("invalid-text-plan")
    raw[4] = d("invalid-text-binding")
    conn.execute("INSERT INTO protected_native_audit_studies VALUES"
                 "(CAST(? AS TEXT),?,?,?,?,?,?,?,?)", raw)
    with pytest.raises(audit.AuditError):
        native._study_ids(conn)
    assert native._study_ids(conn, owner="other") == [rows[1][0]]


def test_roster_and_audit_refuse_non_utf8_identity(database):
    conn, ident = make_roster(database)
    conn.execute("UPDATE protected_native_audit_reviewers SET reviewer=CAST(? AS TEXT)"
                 " WHERE study=? AND reviewer='reviewer-c'", (b"reviewer-\xff", ident))
    with pytest.raises(audit.AuditError):
        native._reviewer_roster(conn, ident)
    conn.execute("CREATE TABLE audit(seq INTEGER PRIMARY KEY,actor TEXT,action TEXT,"
                 "object_id TEXT,outcome TEXT)")
    conn.execute("INSERT INTO audit(actor,action,object_id,outcome)"
                 " VALUES(CAST(? AS TEXT),?,?,'ok')",
                 (b"owner\xff", native.AUDIT_PREFIX + "freeze", ident))
    with pytest.raises(audit.AuditError):
        native._audit_rows(conn, ident)
