"""Metadata-only, replayable custody for citation applicability qualification.

The ledger tracks declared local actors and independently retained pins, not
institutional authentication. Raw response/source/reviewer artifacts stay in
an external approved vault. Finalization always replays the original evidence.
SQLite and a hash chain do not defend against an administrator rewriting all
records and external pins. The caller must enforce trusted custody and time.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from pathlib import Path
import os
import sqlite3

from . import citation_applicability as qual

SCHEMA = "citation-review-custody/1"
EVENT = "citation-review-custody-event/1"
CHECKPOINT = "citation-review-custody-checkpoint/1"
ZERO = "0"*64
MAX_EVENTS = 128
MAX_EVENT_BYTES = 16_384
KINDS = frozenset(("issue", "register", "issue_batch", "register_batch",
                   "withdraw", "finalize", "invalidate"))
REASONS = frozenset(("incorrect_artifact", "reviewer_withdrawal", "scope_changed",
                     "source_changed", "custody_failure", "other_documented"))


def _utc(value):
    qual.require(isinstance(value, str) and len(value) == 20 and value.endswith("Z"),
                 "UTC time required")
    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise qual.QualificationError("invalid UTC time") from exc
    qual.require(dt.strftime("%Y-%m-%dT%H:%M:%SZ") == value, "noncanonical UTC time")
    return dt.replace(tzinfo=timezone.utc)


def _reviewers(p):
    return p["roles"]["coverage"] + p["roles"]["source"]


def _initial(plan, plan_pin):
    p = qual._plan(plan, plan_pin)
    return {
        "plan_sha256": plan_pin,
        "coordinator": p["roles"]["coordinator"],
        "reviews": {r: {"role": role, "issued": None, "submission": None,
                        "withdrawn": False, "manifest": None, "assembly_receipt": None}
                    for role in ("coverage", "source") for r in p["roles"][role]},
        "final_report_sha256": None, "final_submission_sha256s": [],
        "invalidated": False, "last_time": None, "event_count": 0, "head": ZERO,
    }


def _event_fields(value):
    qual.fields(value, ("plan_sha256", "seq", "previous", "at", "kind", "actor", "data"))
    qual.digest(value["plan_sha256"])
    qual.integer(value["seq"], 1, MAX_EVENTS)
    qual.digest(value["previous"])
    _utc(value["at"])
    qual.require(value["kind"] in KINDS, "unknown custody event")
    qual.token(value["actor"])
    qual.require(len(qual.canonical(value)) <= MAX_EVENT_BYTES, "custody event too large")


def _role(state, reviewer):
    reviewer = qual.token(reviewer)
    qual.require(reviewer in state["reviews"], "unknown reviewer")
    return state["reviews"][reviewer]


def _coordinator(state, actor):
    qual.require(actor == state["coordinator"], "coordinator required")


def _reason(data):
    qual.require(data["reason"] in REASONS, "invalid custody reason")
    qual.digest(data["basis_sha256"])


def _advance(state, event):
    value = qual.open_envelope(event, EVENT, event["sha256"])
    _event_fields(value)
    qual.require(value["plan_sha256"] == state["plan_sha256"], "custody plan mismatch")
    qual.require(value["seq"] == state["event_count"] + 1 and
                 value["previous"] == state["head"], "custody sequence or head mismatch")
    qual.require(state["last_time"] is None or value["at"] >= state["last_time"],
                 "custody chronology reversed")
    qual.require(not state["invalidated"], "custody already invalidated")
    kind, actor, data = value["kind"], value["actor"], value["data"]
    if state["final_report_sha256"] is not None:
        qual.require(kind == "invalidate", "finalized custody is immutable")
    if kind in ("issue", "issue_batch"):
        _coordinator(state, actor)
        names = ("reviewer", "packet_sha256")
        if kind == "issue_batch":
            names += ("manifest_sha256", "max_tasks", "max_bytes")
        qual.fields(data, names)
        row = _role(state, data["reviewer"])
        qual.require(row["issued"] is None and not row["withdrawn"], "packet already issued or withdrawn")
        row["issued"] = qual.digest(data["packet_sha256"])
        if kind == "issue_batch":
            from . import citation_review_batches as batches
            batches._limits(data["max_tasks"], data["max_bytes"])
            row["manifest"] = qual.digest(data["manifest_sha256"])
    elif kind in ("register", "register_batch"):
        names = ("reviewer", "packet_sha256", "submission_sha256")
        if kind == "register_batch":
            names += ("manifest_sha256", "assembly_receipt_sha256")
        qual.fields(data, names)
        qual.require(actor == data["reviewer"], "reviewer must register own submission")
        row = _role(state, actor)
        qual.require(row["issued"] is not None and row["issued"] == data["packet_sha256"],
                     "submission does not match issued packet")
        qual.require(row["submission"] is None and not row["withdrawn"],
                     "submission already registered or withdrawn")
        if kind == "register_batch":
            qual.require(row["manifest"] is not None and
                         qual.digest(data["manifest_sha256"]) == row["manifest"],
                         "batch registration differs from issued manifest")
            row["assembly_receipt"] = qual.digest(data["assembly_receipt_sha256"])
        else:
            qual.require(row["manifest"] is None, "batched issue requires batched registration")
        row["submission"] = qual.digest(data["submission_sha256"])
    elif kind == "withdraw":
        qual.fields(data, ("reviewer", "reason", "basis_sha256"))
        qual.require(actor in (state["coordinator"], data["reviewer"]),
                     "withdrawal requires reviewer or coordinator")
        row = _role(state, data["reviewer"])
        qual.require(row["issued"] is not None and not row["withdrawn"],
                     "no active packet to withdraw")
        _reason(data)
        row["withdrawn"] = True
    elif kind == "finalize":
        _coordinator(state, actor)
        qual.fields(data, ("report_sha256", "submission_sha256s"))
        expected = sorted(row["submission"] for row in state["reviews"].values()
                          if row["submission"] is not None and not row["withdrawn"])
        pins = qual.array(data["submission_sha256s"], 4)
        for pin in pins:
            qual.digest(pin)
        qual.require(pins == expected, "finalization omits or adds registered evidence")
        state["final_report_sha256"] = qual.digest(data["report_sha256"])
        state["final_submission_sha256s"] = list(pins)
    else:
        _coordinator(state, actor)
        qual.fields(data, ("reason", "basis_sha256"))
        _reason(data)
        state["invalidated"] = True
    state["last_time"] = value["at"]
    state["event_count"] = value["seq"]
    state["head"] = event["sha256"]
    return state


def replay(plan, plan_pin, events, expected_head):
    state = _initial(plan, plan_pin)
    for event in qual.array(events, MAX_EVENTS):
        _advance(state, event)
        kind = event["payload"]["kind"]
        if kind == "issue":
            data = event["payload"]["data"]
            packet_pin = qual._packet_pin(qual._packet_payload(plan, plan_pin, data["reviewer"]))
            qual.require(packet_pin == data["packet_sha256"],
                         "issued packet does not replay")
        elif kind == "issue_batch":
            from . import citation_review_batches as batches
            data = event["payload"]["data"]
            manifest = batches.freeze(plan, plan_pin, data["reviewer"],
                                      data["max_tasks"], data["max_bytes"])
            qual.require(manifest["sha256"] == data["manifest_sha256"] and
                         manifest["payload"]["canonical_packet_sha256"] == data["packet_sha256"],
                         "issued batch manifest does not replay")
    qual.require(state["head"] == qual.digest(expected_head), "custody differs from retained head")
    return state


def checkpoint(plan, plan_pin, events, expected_head):
    state = replay(plan, plan_pin, events, expected_head)
    rows = list(state["reviews"].values())
    return qual.seal(CHECKPOINT, {
        "plan_sha256": plan_pin, "event_head_sha256": state["head"],
        "event_count": state["event_count"],
        "issued_count": sum(r["issued"] is not None for r in rows),
        "registered_count": sum(r["submission"] is not None for r in rows),
        "withdrawn_count": sum(r["withdrawn"] for r in rows),
        "active_submission_count": sum(r["submission"] is not None and not r["withdrawn"] for r in rows),
        "historical_final_report_sha256": state["final_report_sha256"],
        "current_final_report_sha256": None if state["invalidated"] else state["final_report_sha256"],
        "invalidated": state["invalidated"], "reviewer_identity_authenticated": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _verified_submissions(plan, pin, state, submissions):
    reviewed = qual._submissions(plan, pin, submissions)
    expected = {r: row["submission"] for r, row in state["reviews"].items()
                if row["submission"] is not None and not row["withdrawn"]}
    actual = {envelope["payload"]["reviewer"]: envelope["sha256"] for envelope in submissions}
    qual.require(set(reviewed) == set(expected) and actual == expected,
                 "external review artifacts differ from active registered roster")


def verify_final(plan, pin, events, head, submissions, report, report_pin):
    """Verify historical final evidence and current status independently."""
    state = replay(plan, pin, events, head)
    qual.require(state["final_report_sha256"] == qual.digest(report_pin),
                 "no matching final report in custody")
    _verified_submissions(plan, pin, state, submissions)
    qual.verify(plan, pin, submissions, report, report_pin)
    return checkpoint(plan, pin, events, head)


def verify_batch_registration(plan, pin, events, head, manifest, manifest_pin, items):
    """Replay retained batch evidence against its exact historical registration.

    Final report verification replays canonical submissions; this extra
    check independently verifies batch-level provenance. An invalidated or
    withdrawn registration remains historical evidence, not current approval.
    """
    from . import citation_review_batches as batches
    state = replay(plan, pin, events, head)
    assembled = batches.assemble(plan, pin, manifest, manifest_pin, items)
    submission = assembled["submission"]
    qual.require(submission is not None, "incomplete review batches cannot be verified")
    reviewer = submission["payload"]["reviewer"]
    row = _role(state, reviewer)
    qual.require(row["manifest"] == manifest_pin and
                 row["assembly_receipt"] == assembled["receipt"]["sha256"] and
                 row["submission"] == submission["sha256"],
                 "batch assembly differs from historical custody registration")
    return qual.seal("citation-review-batch-custody-verification/1", {
        "plan_sha256": pin, "event_head_sha256": head, "manifest_sha256": manifest_pin,
        "assembly_receipt_sha256": assembled["receipt"]["sha256"],
        "submission_sha256": submission["sha256"],
        "historical_registration_replayed": True,
        "registration_withdrawn": row["withdrawn"],
        "custody_invalidated": state["invalidated"],
        "reviewer_identity_authenticated": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def _new_event(state, actor, at, kind, data):
    value = {
        "plan_sha256": state["plan_sha256"], "seq": state["event_count"] + 1,
        "previous": state["head"], "actor": actor, "at": at, "kind": kind, "data": data,
    }
    _event_fields(value)
    event = qual.seal(EVENT, value)
    _advance(copy.deepcopy(state), event)
    return event


def _db_path(path):
    p = Path(path)
    qual.require(not p.is_symlink() and p.is_file(), "regular custody database required")
    return p


def _connect(path, write):
    p = _db_path(path)
    uri = p.absolute().as_uri() + ("?mode=rw" if write else "?mode=ro")
    conn = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        if not write:
            conn.execute("PRAGMA query_only=ON")
    except BaseException:
        conn.close()
        raise
    return conn


def create(path, plan, plan_pin):
    """Create exclusive local metadata database; no raw artifact persistence."""
    _initial(plan, plan_pin)
    p = Path(path)
    qual.require(p.parent.is_dir() and not p.parent.is_symlink(), "private directory required")
    if os.name == "posix":
        qual.require(not p.parent.stat().st_mode & 0o077, "private directory permissions required")
    fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                 getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.close(fd)
    conn = None
    try:
        conn = _connect(p, True)
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE meta (id INTEGER PRIMARY KEY CHECK(id=1), "
                     "schema TEXT NOT NULL, plan_sha256 TEXT NOT NULL)")
        conn.execute("CREATE TABLE events (seq INTEGER PRIMARY KEY, digest TEXT NOT NULL UNIQUE, "
                     "body BLOB NOT NULL)")
        conn.execute("INSERT INTO meta VALUES (1,?,?)", (SCHEMA, plan_pin))
        conn.execute("COMMIT")
    except BaseException:
        if conn is not None:
            conn.close()
            conn = None
        p.unlink(missing_ok=True)
        raise
    finally:
        if conn is not None:
            conn.close()
    return checkpoint(plan, plan_pin, [], ZERO)


def _read(conn, plan_pin):
    import json
    from . import citation_applicability_cli as io
    rows = conn.execute("SELECT id,schema,plan_sha256 FROM meta LIMIT 2").fetchall()
    qual.require(rows == [(1, SCHEMA, plan_pin)], "custody database plan/schema mismatch")
    entries = conn.execute("SELECT seq,digest,length(body) FROM events ORDER BY seq LIMIT ?",
                           (MAX_EVENTS+1,)).fetchall()
    qual.require(len(entries) <= MAX_EVENTS, "too many custody events")
    events = []
    for expected_seq, (seq, digest, length) in enumerate(entries, 1):
        qual.require(seq == expected_seq and type(length) is int and
                     0 < length <= MAX_EVENT_BYTES*2, "invalid stored event inventory")
        body = conn.execute("SELECT body FROM events WHERE seq=?", (seq,)).fetchone()[0]
        try:
            event = json.loads(body.decode("ascii"), object_pairs_hook=io._unique,
                               parse_constant=io._constant)
        except (ValueError, UnicodeError, AttributeError, RecursionError) as exc:
            raise qual.QualificationError("invalid stored custody event") from exc
        qual.require(qual.canonical(event) == body and event["sha256"] == digest,
                     "custody event bytes or digest changed")
        events.append(event)
    return events


def export(path, plan, pin, head):
    """Read one consistent snapshot, requiring the independently retained head."""
    conn = _connect(path, False)
    try:
        conn.execute("BEGIN")
        events = _read(conn, pin)
        state = checkpoint(plan, pin, events, head)
        return {"events": events, "checkpoint": state}
    finally:
        conn.close()


def _append(path, plan, pin, head, build):
    conn = _connect(path, True)
    try:
        conn.execute("BEGIN IMMEDIATE")
        events = _read(conn, pin)
        state = replay(plan, pin, events, head)
        event = build(state)
        # Revalidate full chain including deterministic packet replay before commit.
        next_events = events + [event]
        out = checkpoint(plan, pin, next_events, event["sha256"])
        conn.execute("INSERT INTO events VALUES (?,?,?)",
                     (event["payload"]["seq"], event["sha256"], qual.canonical(event)))
        conn.execute("COMMIT")
        return {"event": event, "checkpoint": out}
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def issue(path, plan, pin, head, actor, reviewer, at):
    packet = qual.packet(plan, pin, reviewer)
    result = _append(path, plan, pin, head, lambda state: _new_event(
        state, actor, at, "issue", {"reviewer": reviewer, "packet_sha256": packet["sha256"]}))
    return dict(result, packet=packet)


def issue_batches(path, plan, pin, head, actor, reviewer, at,
                  max_tasks=64, max_bytes=8*1024*1024):
    """Issue a logical canonical packet commitment via bounded batch manifest.

    The ledger commits both canonical packet and exact batch manifest pins.
    Retain raw batch packets and submission receipts outside the ledger.
    Existing direct issue/register events remain replayable.
    """
    from . import citation_review_batches as batches
    manifest = batches.freeze(plan, pin, reviewer, max_tasks, max_bytes)
    packet_pin = manifest["payload"]["canonical_packet_sha256"]
    result = _append(path, plan, pin, head, lambda state: _new_event(
        state, actor, at, "issue_batch", {"reviewer": reviewer, "packet_sha256": packet_pin,
                                         "manifest_sha256": manifest["sha256"],
                                         "max_tasks": max_tasks, "max_bytes": max_bytes}))
    return dict(result, manifest=manifest)


def register(path, plan, pin, head, actor, at, submission):
    verified = qual._submissions(plan, pin, [submission])
    qual.require(set(verified) == {actor}, "submission does not belong to actor")
    data = {"reviewer": actor, "packet_sha256": submission["payload"]["packet_sha256"],
            "submission_sha256": submission["sha256"]}
    return _append(path, plan, pin, head, lambda state: _new_event(
        state, actor, at, "register", data))


def register_batches(path, plan, pin, head, actor, at, manifest, manifest_pin, items):
    """Replay complete batch submissions before canonical custody registration."""
    from . import citation_review_batches as batches
    assembled = batches.assemble(plan, pin, manifest, manifest_pin, items)
    submission = assembled["submission"]
    qual.require(submission is not None, "incomplete review batches cannot be registered")
    receipt = assembled["receipt"]
    data = {"reviewer": submission["payload"]["reviewer"],
            "packet_sha256": submission["payload"]["packet_sha256"],
            "submission_sha256": submission["sha256"], "manifest_sha256": manifest_pin,
            "assembly_receipt_sha256": receipt["sha256"]}
    result = _append(path, plan, pin, head, lambda state: _new_event(
        state, actor, at, "register_batch", data))
    return dict(result, assembly_receipt=receipt, submission=submission)


def withdraw(path, plan, pin, head, actor, reviewer, at, reason, basis_sha256):
    return _append(path, plan, pin, head, lambda state: _new_event(
        state, actor, at, "withdraw", {"reviewer": reviewer, "reason": reason,
                                      "basis_sha256": basis_sha256}))


def finalize(path, plan, pin, head, actor, at, submissions):
    report = qual.report(plan, pin, submissions)
    def build(state):
        _verified_submissions(plan, pin, state, submissions)
        return _new_event(state, actor, at, "finalize", {
            "report_sha256": report["sha256"],
            "submission_sha256s": sorted(e["sha256"] for e in submissions)})
    result = _append(path, plan, pin, head, build)
    return dict(result, report=report)


def invalidate(path, plan, pin, head, actor, at, reason, basis_sha256):
    return _append(path, plan, pin, head, lambda state: _new_event(
        state, actor, at, "invalidate", {"reason": reason, "basis_sha256": basis_sha256}))


def restore(path, plan, pin, events, head):
    """Recreate a new metadata database from exact independently pinned events.

    This does not restore source material or authorize continued review.
    """
    state = checkpoint(plan, pin, events, head)
    create(path, plan, pin)
    conn = None
    try:
        conn = _connect(path, True)
        conn.execute("BEGIN IMMEDIATE")
        qual.require(not _read(conn, pin), "restore destination not empty")
        for event in events:
            conn.execute("INSERT INTO events VALUES (?,?,?)",
                         (event["payload"]["seq"], event["sha256"], qual.canonical(event)))
        qual.require(checkpoint(plan, pin, _read(conn, pin), head) == state,
                     "restored custody checkpoint differs")
        conn.execute("COMMIT")
    except BaseException:
        if conn is not None:
            conn.close()
            conn = None
        Path(path).unlink(missing_ok=True)
        raise
    finally:
        if conn is not None:
            conn.close()
    return state
