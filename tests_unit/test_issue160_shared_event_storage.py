"""Shared bounded SQLite reader parity and standalone adversarial storage.

The same canonical event bytes are read by both supported table layouts.
The tests deliberately alter storage classes while leaving the native
table DDL intact. No clinical data or external identity is involved.
"""
from contextlib import closing
import sqlite3

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_event_storage as storage
from caeval import oversight_study_ledger as ledger
from tests_unit.test_oversight_study_ledger import OWNER, SEED, head, start


def canonical_events():
    return [audit._seal(ledger.EVENT_SCHEMA, {"fixture": i}) for i in range(3)]


@pytest.fixture
def layouts():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute(ledger.EVENTS_DDL)
        conn.execute("CREATE TABLE protected_native_audit_events("
                     "study TEXT,seq INTEGER,digest TEXT,event BLOB,PRIMARY KEY(study,seq))")
        events = canonical_events()
        raws = [audit._canonical(event) for event in events]
        for i, (event, raw) in enumerate(zip(events, raws), 1):
            conn.execute("INSERT INTO events VALUES(?,?,?)", (i, event["sha256"], raw))
            conn.execute("INSERT INTO protected_native_audit_events VALUES(?,?,?,?)",
                         ("fixture-study", i, event["sha256"], raw))
        yield conn, events, sum(map(len, raws))


def read(conn, source, *, expected_count=None, expected_bytes=None, limit=1024, history=4096):
    return storage.read(
        conn, source, study="fixture-study" if source == "native" else None,
        expected_count=expected_count, expected_bytes=expected_bytes,
        max_events=3, max_event_bytes=limit, max_history_bytes=history,
        decode=ledger._load, require=ledger.require)


@pytest.mark.parametrize("row_factory", [None, sqlite3.Row])
def test_both_layouts_replay_identical_bytes_and_row_factories(layouts, row_factory):
    conn, events, total = layouts
    conn.row_factory = row_factory
    assert read(conn, "standalone") == events
    assert read(conn, "native", expected_count=3, expected_bytes=total) == events
    assert read(conn, "standalone", expected_count=3, expected_bytes=total) == events
    # Another study is excluded; its row cannot alter this history.
    conn.execute("INSERT INTO protected_native_audit_events VALUES(?,?,?,?)",
                 ("other-study", 1, "f" * 64, b"opaque"))
    assert read(conn, "native", expected_count=3, expected_bytes=total) == events


@pytest.mark.parametrize("source", ["standalone", "native"])
@pytest.mark.parametrize("fault", ["gap", "oversize", "text-nul", "long-digest",
                                  "nul-digest", "empty", "wrong-bytes", "too-many"])
def test_shared_reader_both_layouts_refuse_invalid_metadata_before_decode(
        layouts, source, fault, monkeypatch):
    conn, events, total = layouts
    table = "events" if source == "standalone" else "protected_native_audit_events"
    tail = " WHERE seq=3" if source == "standalone" else " WHERE study='fixture-study' AND seq=3"
    expected_bytes = total
    if fault == "gap":
        conn.execute("UPDATE " + table + " SET seq=4" + tail)
    elif fault == "oversize":
        conn.execute("UPDATE " + table + " SET event=zeroblob(1025)" + tail)
    elif fault == "text-nul":
        conn.execute("UPDATE " + table + " SET event=?" + tail, ("a\x00" + "x" * 10000,))
    elif fault == "long-digest":
        conn.execute("UPDATE " + table + " SET digest=?" + tail, ("x" * 65,))
    elif fault == "nul-digest":
        conn.execute("UPDATE " + table + " SET digest=?" + tail, ("a" * 64 + "\x00" + "x" * 10000,))
    elif fault == "empty":
        conn.execute("UPDATE " + table + " SET event=zeroblob(0)" + tail)
    elif fault == "wrong-bytes":
        expected_bytes -= 1
    else:
        raw = audit._canonical(events[0])
        if source == "standalone":
            # Use a distinct digest because the native version-1 table has
            # a unique digest index; metadata count is the actual fault.
            conn.execute("INSERT INTO events VALUES(?,?,?)", (4, "f" * 64, raw))
        else:
            conn.execute("INSERT INTO protected_native_audit_events VALUES(?,?,?,?)",
                         ("fixture-study", 4, "f" * 64, raw))
    calls = []

    def never(value):
        calls.append(value)
        raise AssertionError("decode attempted before metadata preflight")

    monkeypatch.setattr(ledger, "_load", never)
    with pytest.raises(ledger.LedgerError):
        read(conn, source, expected_bytes=expected_bytes)
    assert calls == []


@pytest.mark.parametrize("source,study", [
    ("events;DROP TABLE events", None),
    ("standalone", "some-study"),
    ("native", None),
    ("native", "x' OR 1=1 --"),
])
def test_storage_selector_cannot_become_user_sql(layouts, source, study):
    conn, events, total = layouts
    with pytest.raises(audit.AuditError):
        storage.read(conn, source, study=study, max_events=3, max_event_bytes=1024,
                     max_history_bytes=4096, decode=ledger._load)
    assert read(conn, "standalone") == events


@pytest.mark.parametrize("fault", ["text-event", "nul-digest", "oversized-event", "empty-event"])
def test_standalone_native_ddl_with_corrupt_storage_is_refused_before_replay(tmp_path, monkeypatch, fault):
    path, plan, current = start(tmp_path)
    with sqlite3.connect(path) as conn:
        event = conn.execute("SELECT event FROM events WHERE seq=1").fetchone()[0]
        if fault == "text-event":
            conn.execute("UPDATE events SET event=?", ("a\x00" + "x" * 10000,))
        elif fault == "nul-digest":
            conn.execute("UPDATE events SET digest=?", ("a" * 64 + "\x00" + "x" * 10000,))
        elif fault == "oversized-event":
            maximum = len(event) + 10
            monkeypatch.setattr(ledger, "MAX_EVENT_BYTES", maximum)
            conn.execute("UPDATE events SET event=zeroblob(?)", (maximum + 1,))
        else:
            conn.execute("UPDATE events SET event=zeroblob(0)")
    calls = []
    actual = ledger._load

    def blocked(raw):
        calls.append(raw)
        raise AssertionError("corrupt event entered canonical decoder")

    monkeypatch.setattr(ledger, "_load", blocked)
    with pytest.raises(ledger.LedgerError):
        ledger.inspect(path, current)
    with pytest.raises(ledger.LedgerError):
        ledger.open_draw(path, current, OWNER, SEED)
    assert calls == []
    # Restore the exact authentic row; the original external head remains
    # the only valid authority and a fresh mutation can proceed.
    monkeypatch.setattr(ledger, "_load", actual)
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE events SET event=?,digest=?", (event, current))
    if fault == "oversized-event":
        monkeypatch.setattr(ledger, "MAX_EVENT_BYTES", 16 * 1024 * 1024)
    assert ledger.inspect(path, current)["phase"] == "frozen"
    opened = head(ledger.open_draw(path, current, OWNER, SEED))
    assert ledger.inspect(path, opened)["phase"] == "review"


@pytest.mark.parametrize("source", ["standalone", "native"])
@pytest.mark.parametrize("raw", [
    b"\xff" * 64,
    b"a" * 63 + b"\x80",
    b"\xc3\xa9" * 32,
    b"a" * 63 + b"\x00",
    b"A" * 64,
    b"g" * 64,
])
def test_malformed_digest_text_is_rejected_without_sqlite_decode_error(
        layouts, source, raw, monkeypatch):
    """Exactly 64 storage bytes are not sufficient for a canonical digest."""
    conn, events, total = layouts
    table = "events" if source == "standalone" else "protected_native_audit_events"
    tail = (" WHERE seq=1" if source == "standalone"
            else " WHERE study='fixture-study' AND seq=1")
    conn.execute("UPDATE " + table + " SET digest=CAST(? AS TEXT)" + tail, (raw,))
    assert conn.execute(
        "SELECT typeof(digest),length(CAST(digest AS BLOB)) FROM "
        + table + tail).fetchone() == ("text", 64)

    def never(value):
        raise AssertionError("invalid digest reached event decoder")

    actual = ledger._load
    monkeypatch.setattr(ledger, "_load", never)
    with pytest.raises(ledger.LedgerError) as exc:
        read(conn, source, expected_count=3, expected_bytes=total)
    assert str(exc.value) == ("native event digest index mismatch" if source == "native"
                             else "database digest differs from event")
    monkeypatch.setattr(ledger, "_load", actual)
    conn.execute("UPDATE " + table + " SET digest=?" + tail, (events[0]["sha256"],))
    assert read(conn, source, expected_count=3, expected_bytes=total) == events
