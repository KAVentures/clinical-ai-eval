"""Real SQLite snapshot and transaction-ownership regression, synthetic data only."""
from contextlib import closing
import sqlite3

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_inventory_snapshot as snapshot
from caeval import oversight_native_audit as native
from caeval import oversight_native_audit_inventory as physician
from caeval import oversight_native_inventory_checkpoint as combined


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "synthetic.sqlite3"
    with closing(sqlite3.connect(path, isolation_level=None)) as reader:
        assert reader.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        reader.execute("CREATE TABLE audit(seq INTEGER PRIMARY KEY, object_id TEXT,"
                       " outcome TEXT, action TEXT)")
        reader.execute("CREATE TABLE users(id INTEGER PRIMARY KEY)")
        reader.execute("CREATE TABLE sessions(id INTEGER PRIMARY KEY)")
        reader.execute("CREATE TABLE observation(value INTEGER)")
        reader.execute("INSERT INTO observation VALUES(1)")
        with closing(sqlite3.connect(path, isolation_level=None)) as writer:
            yield path, reader, writer


def test_snapshot_reuses_existing_transaction_and_preserves_uncommitted_work(database):
    _, reader, writer = database
    reader.execute("BEGIN IMMEDIATE")
    reader.execute("UPDATE observation SET value=7")
    with snapshot.read_snapshot(reader):
        assert reader.in_transaction
        assert reader.execute("SELECT value FROM observation").fetchone() == (7,)
    assert reader.in_transaction
    assert writer.execute("SELECT value FROM observation").fetchone() == (1,)
    with pytest.raises(RuntimeError, match="synthetic"):
        with snapshot.read_snapshot(reader):
            raise RuntimeError("synthetic")
    assert reader.in_transaction
    assert reader.execute("SELECT value FROM observation").fetchone() == (7,)
    reader.execute("ROLLBACK")
    assert not reader.in_transaction
    assert reader.execute("SELECT value FROM observation").fetchone() == (1,)


def test_owned_snapshot_holds_real_wal_version_and_releases_on_error(database):
    _, reader, writer = database
    assert not reader.in_transaction
    with pytest.raises(RuntimeError, match="synthetic"):
        with snapshot.read_snapshot(reader):
            assert reader.in_transaction
            assert reader.execute("SELECT value FROM observation").fetchone() == (1,)
            writer.execute("UPDATE observation SET value=2")
            assert reader.execute("SELECT value FROM observation").fetchone() == (1,)
            raise RuntimeError("synthetic")
    assert not reader.in_transaction
    assert reader.execute("SELECT value FROM observation").fetchone() == (2,)


def test_physician_inventory_does_not_mix_pre_and_post_commit_rows(database):
    _, reader, writer = database
    original_factory = reader.row_factory
    observed = []

    def concurrent_commit(sql):
        if "FROM audit WHERE" in sql and not observed:
            observed.append(sql)
            writer.execute("INSERT INTO audit VALUES(?,?,?,?)",
                           (1, "a" * 64, "ok", native.AUDIT_PREFIX + "freeze"))

    reader.set_trace_callback(concurrent_commit)
    try:
        before = physician.inspect_connection(reader)
    finally:
        reader.set_trace_callback(None)
    assert len(observed) == 1
    assert before["payload"]["study_count"] == 0
    assert before["payload"]["event_count"] == 0
    assert before["payload"]["decision_grade"] is False
    assert reader.row_factory is original_factory
    assert not reader.in_transaction
    # The committed orphan is visible in the next snapshot, not ignored.
    assert reader.execute("SELECT count(*) FROM audit").fetchone() == (1,)
    with pytest.raises(audit.AuditError, match="without tables"):
        physician.inspect_connection(reader)
    assert not reader.in_transaction
    assert reader.row_factory is original_factory


def test_physician_inventory_does_not_rollback_caller_on_failure(database):
    _, reader, writer = database
    reader.execute("BEGIN IMMEDIATE")
    reader.execute("INSERT INTO audit VALUES(?,?,?,?)",
                   (1, "a" * 64, "ok", native.AUDIT_PREFIX + "freeze"))
    with pytest.raises(audit.AuditError, match="without tables"):
        physician.inspect_connection(reader)
    assert reader.in_transaction
    assert reader.execute("SELECT count(*) FROM audit").fetchone() == (1,)
    assert writer.execute("SELECT count(*) FROM audit").fetchone() == (0,)
    reader.execute("ROLLBACK")


def test_read_only_connection_uses_owned_snapshot(database):
    path, _, _ = database
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as reader:
        reader.execute("PRAGMA query_only=ON")
        receipt = physician.inspect_connection(reader)
        assert receipt["payload"]["event_count"] == 0
        assert not reader.in_transaction
        assert reader.execute("PRAGMA query_only").fetchone() == (1,)


def test_combined_inventory_uses_one_snapshot_across_all_canonical_inspectors(
        database, monkeypatch):
    # Instrument the component boundary with test-only inspectors. Each
    # reads actual WAL data, and the first commits a competing version.
    # This proves orchestration snapshot scope, not component semantics.
    _, reader, writer = database
    versions = []

    def factory(group, first):
        _, _, schema, fields = group

        def inspect(conn):
            assert conn.in_transaction
            versions.append(conn.execute("SELECT value FROM observation").fetchone()[0])
            if first:
                writer.execute("UPDATE observation SET value=2")
            return audit._seal(schema, {**{field: 0 for field in fields},
                                        **{flag: False for flag in combined.FLAGS}})
        return inspect

    monkeypatch.setattr(combined, "_inspectors",
                        lambda: tuple(factory(group, i == 0)
                                      for i, group in enumerate(combined.GROUPS)))
    result = combined.inspect_connection(reader)
    assert versions == [1] * len(combined.GROUPS)
    assert result["payload"]["decision_grade"] is False
    assert len(result["payload"]["ledgers"]) == len(combined.GROUPS)
    assert reader.row_factory is None
    assert not reader.in_transaction
    assert reader.execute("SELECT value FROM observation").fetchone() == (2,)


def test_combined_inventory_releases_owned_snapshot_after_component_failure(
        database, monkeypatch):
    _, reader, _ = database

    def fail(conn):
        assert conn.in_transaction
        raise audit.AuditError("synthetic component refusal")

    monkeypatch.setattr(combined, "_inspectors",
                        lambda: (fail,) * len(combined.GROUPS))
    with pytest.raises(audit.AuditError, match="synthetic component refusal"):
        combined.inspect_connection(reader)
    assert reader.row_factory is None
    assert not reader.in_transaction


def test_combined_catalog_projects_only_fixed_table_names(database, monkeypatch):
    _, reader, _ = database
    # Unrelated application tables are outside the inventory contract.
    # Their existence must not leak into the bounded table projection.
    for i in range(80):
        reader.execute("CREATE TABLE unrelated_" + str(i) + "(value TEXT)")
    statements = []
    observed_existing = []
    original_row = combined._row

    def observe(name, tables, schema, fields, existing, envelope):
        observed_existing.append(set(existing))
        return original_row(name, tables, schema, fields, existing, envelope)

    def fake(group):
        _, _, schema, fields = group
        return lambda conn: audit._seal(
            schema, {**{field: 0 for field in fields},
                     **{flag: False for flag in combined.FLAGS}})

    monkeypatch.setattr(combined, "_row", observe)
    monkeypatch.setattr(combined, "_inspectors",
                        lambda: tuple(fake(group) for group in combined.GROUPS))
    reader.set_trace_callback(statements.append)
    try:
        combined.inspect_connection(reader)
    finally:
        reader.set_trace_callback(None)
    assert observed_existing == [{"users", "audit", "sessions"}] * len(combined.GROUPS)
    catalog = [sql for sql in statements if "sqlite_master" in sql]
    assert len(catalog) == 1
    assert "name IN (" in catalog[0]
    assert "unrelated_" not in catalog[0]
    assert all(table in catalog[0] for _, tables, _, _ in combined.GROUPS for table in tables)


def test_combined_catalog_missing_native_access_table_refused_before_inspectors(
        database, monkeypatch):
    _, reader, _ = database
    reader.execute("DROP TABLE sessions")

    def forbidden():
        raise AssertionError("incomplete access schema reached component inspectors")

    monkeypatch.setattr(combined, "_inspectors", forbidden)
    with pytest.raises(audit.AuditError, match="native access schema incomplete"):
        combined.inspect_connection(reader)
    assert not reader.in_transaction
    assert reader.row_factory is None
