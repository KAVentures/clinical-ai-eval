"""Version-1 protected study ledger physical schema and recovery acceptance.

The database is an operator-controlled local file, not a filesystem sandbox.
A valid externally pinned logical history does not authenticate a changed
physical schema. Synthetic fixture records only; no patient data.
"""
import os
import sqlite3

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_study_ledger as ledger
from tests_unit.test_oversight_study_ledger import (
    OWNER, SEED, end, head, open_study, reviews, start, submission,
)


def snapshot(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT seq,digest,event FROM events ORDER BY seq").fetchall()


def check_read_write_rejection(path, current, match):
    before = snapshot(path)
    with pytest.raises(ledger.LedgerError, match=match):
        ledger.inspect(path, current)
    with pytest.raises(ledger.LedgerError, match=match):
        ledger.open_draw(path, current, OWNER, SEED)
    assert snapshot(path) == before


@pytest.mark.parametrize("ddl", [
    "CREATE TABLE sqliteXshadow(id INTEGER)",
    "CREATE INDEX sqliteXindex ON events(event)",
    "CREATE VIEW sqliteXview AS SELECT seq FROM events",
    "CREATE TRIGGER sqliteXtrigger AFTER INSERT ON events BEGIN SELECT 1; END",
    "CREATE TABLE sqlite9extra(id INTEGER)",
    'CREATE TABLE "sqlite-shadow"(id INTEGER)',
    "CREATE TABLE SQLITEXUpper(id INTEGER)",
])
def test_literal_reserved_prefix_not_sql_like_wildcard(tmp_path, ddl):
    path, _, current = start(tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute(ddl)
        # This documents the former bug: the LIKE wildcard incorrectly
        # hides each attacker-selected application name from the roster.
        old = conn.execute(
            "SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
            " ORDER BY type,name").fetchall()
        assert old == [("table", "events")]
        literal = conn.execute(
            "SELECT type,name FROM sqlite_master WHERE substr(lower(name),1,7) <> 'sqlite_'"
        ).fetchall()
        assert len(literal) == 2
    check_read_write_rejection(path, current, "schema objects")


SCHEMA_VARIANTS = [
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT NOT NULL,event BLOB NOT NULL)",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT UNIQUE,event BLOB NOT NULL)",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT NOT NULL UNIQUE,event BLOB)",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT NOT NULL UNIQUE,event TEXT NOT NULL)",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT COLLATE NOCASE NOT NULL UNIQUE,event BLOB NOT NULL)",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT NOT NULL UNIQUE,event BLOB NOT NULL CHECK(length(event)>0))",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT NOT NULL UNIQUE,event BLOB NOT NULL,extra TEXT)",
    "CREATE TABLE events(seq INTEGER PRIMARY KEY,digest TEXT NOT NULL UNIQUE,event BLOB NOT NULL) WITHOUT ROWID",
    "CREATE TABLE events(seq INTEGER NOT NULL,digest TEXT NOT NULL UNIQUE,event BLOB NOT NULL,PRIMARY KEY(seq,digest))",
]


@pytest.mark.parametrize("ddl", SCHEMA_VARIANTS)
def test_authentic_event_bytes_do_not_authorize_non_native_physical_schema(tmp_path, ddl):
    native, _, current = start(tmp_path)
    original = snapshot(native)
    other = tmp_path / "lookalike.db"
    with sqlite3.connect(other) as conn:
        conn.execute("PRAGMA application_id=" + str(ledger.APPLICATION_ID))
        conn.execute("PRAGMA user_version=" + str(ledger.DB_VERSION))
        conn.execute(ddl)
        conn.executemany("INSERT INTO events(seq,digest,event) VALUES(?,?,?)", original)
    other.chmod(0o600)
    assert snapshot(other) == original
    # The exact event pin still replays outside the altered database.
    with sqlite3.connect(other) as conn:
        events = [ledger._load(row[0]) for row in conn.execute(
            "SELECT event FROM events ORDER BY seq")]
    assert ledger.replay(events, current).head == current
    # Both reading and mutation must refuse the physical lookalike.
    check_read_write_rejection(other, current, "event table definition")
    assert ledger.inspect(native, current)["phase"] == "frozen"


def test_native_database_with_sqlite_owned_statistics_and_backup_replays(tmp_path):
    path, _, current = open_study(tmp_path)
    current = submission(path, current, "a")
    prior = ledger.inspect(path, current)
    events = snapshot(path)
    with sqlite3.connect(path) as conn:
        conn.execute("ANALYZE")
        stats = conn.execute("SELECT name FROM sqlite_master WHERE name='sqlite_stat1'").fetchall()
        assert stats == [("sqlite_stat1",)]
        conn.execute("VACUUM")
    assert snapshot(path) == events
    assert ledger.inspect(path, current) == prior
    backup = tmp_path / "backup.db"
    with sqlite3.connect(path) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    backup.chmod(0o600)
    assert snapshot(backup) == events
    assert ledger.inspect(backup, current) == prior
    # Mutating the restored independent copy cannot silently change the
    # original or transfer the original checkpoint to the new history.
    later = submission(backup, current, "b")
    assert ledger.inspect(path, current) == prior
    assert ledger.inspect(backup, later)["review_progress"]["primary_submissions_received"] == 8
    with pytest.raises(ledger.LedgerError, match="external pin"):
        ledger.inspect(backup, current)
    finalized = end(backup, later)
    dossier = ledger.restricted_dossier(backup, finalized)
    assert ledger.verify_dossier(dossier, dossier["sha256"], finalized)
    assert dossier["payload"]["decision_grade"] is False
    assert dossier["payload"]["deployment_authorized"] is False


def test_transaction_rolls_back_after_physical_insert_before_checkpoint(tmp_path, monkeypatch):
    path, _, current = open_study(tmp_path)
    before = ledger.inspect(path, current)
    raw = snapshot(path)
    packet = ledger.packet(path, current, "a")
    rows = reviews(packet)
    real_insert = ledger._insert

    def fail_after_insert(conn, event):
        real_insert(conn, event)
        assert conn.in_transaction
        raise RuntimeError("synthetic transaction interruption")

    monkeypatch.setattr(ledger, "_insert", fail_after_insert)
    with pytest.raises(RuntimeError, match="synthetic transaction interruption"):
        ledger.submit_reviews(path, current, "a", packet["sha256"], rows)
    # No extra persisted event, receipt, submission or assignment change.
    assert snapshot(path) == raw
    assert ledger.inspect(path, current) == before
    assert ledger.packet(path, current, "a") == packet

    monkeypatch.setattr(ledger, "_insert", real_insert)
    later = head(ledger.submit_reviews(path, current, "a", packet["sha256"], rows))
    assert len(snapshot(path)) == len(raw) + 1
    assert ledger.inspect(path, later)["review_progress"]["primary_submissions_received"] == len(rows)
    with pytest.raises(ledger.LedgerError, match="external pin"):
        ledger.inspect(path, current)


def test_partial_schema_validation_refuses_write_before_event_construction(tmp_path, monkeypatch):
    path, _, current = start(tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE sqliteXfake(id INTEGER)")
    calls = []

    def never(*args, **kwargs):
        calls.append(True)
        raise AssertionError("event constructed before physical schema acceptance")

    monkeypatch.setattr(ledger, "_events", never)
    monkeypatch.setattr(ledger, "_event", never)
    with pytest.raises(ledger.LedgerError, match="schema objects"):
        ledger.open_draw(path, current, OWNER, SEED)
    assert calls == []


@pytest.mark.skipif(os.name != "posix", reason="POSIX owner mode contract")
def test_restored_database_requires_private_single_link_file(tmp_path):
    path, _, current = start(tmp_path)
    path.chmod(0o644)
    with pytest.raises(ledger.LedgerError, match="private owner permissions"):
        ledger.inspect(path, current)
    path.chmod(0o600)
    alias = tmp_path / "alias.db"
    os.link(path, alias)
    with pytest.raises(ledger.LedgerError, match="single-link"):
        ledger.inspect(path, current)
    with pytest.raises(ledger.LedgerError, match="single-link"):
        ledger.inspect(alias, current)
    alias.unlink()
    assert ledger.inspect(path, current)["phase"] == "frozen"


@pytest.mark.parametrize("operation", ["read", "write"])
def test_schema_and_history_validation_share_transaction_snapshot(tmp_path, monkeypatch, operation):
    path, _, current = start(tmp_path)
    checked = []
    actual = ledger._validate_schema

    def inspect_inside_transaction(conn):
        assert conn.in_transaction
        actual(conn)
        # Native SQLite rollback-journal mode prevents another connection
        # from changing schema between validation and history consumption.
        outsider = sqlite3.connect(path, timeout=0, isolation_level=None)
        try:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                outsider.execute("CREATE TABLE sqliteXrace(id INTEGER)")
        finally:
            outsider.close()
        checked.append(True)

    monkeypatch.setattr(ledger, "_validate_schema", inspect_inside_transaction)
    if operation == "read":
        assert ledger.inspect(path, current)["phase"] == "frozen"
    else:
        current = head(ledger.open_draw(path, current, OWNER, SEED))
    assert checked == [True]
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='sqliteXrace'").fetchall() == []
    monkeypatch.setattr(ledger, "_validate_schema", actual)
    assert ledger.inspect(path, current)["phase"] == ("frozen" if operation == "read" else "review")


def test_foreign_schema_sql_is_never_materialized_during_validation(tmp_path):
    path, _, current = start(tmp_path)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE VIEW sqliteXlong AS SELECT '" + "x" * 1000000 + "'")
        observed = []

        class InspectProjection:
            def execute(self, query, parameters=()):
                cursor = conn.execute(query, parameters)
                if "FROM sqlite_master" in query:
                    rows = cursor.fetchall()
                    observed.append(rows)
                    assert len(rows) == 2
                    assert all(len(row) == 2 and
                               all(type(value) is int for value in row)
                               for row in rows)

                    class Result:
                        def fetchall(self):
                            return rows

                    return Result()
                return cursor

        with pytest.raises(ledger.LedgerError, match="schema objects"):
            ledger._validate_schema(InspectProjection())
        assert len(observed) == 1
        assert set(observed[0]) == {(1, 1), (0, 0)}
    check_read_write_rejection(path, current, "schema objects")
