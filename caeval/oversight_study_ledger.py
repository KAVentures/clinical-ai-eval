"""Replayable local research ledger for protected physician audits.

This is a trusted-operator SQLite workbench, not an institutional identity,
authorization or clinical records system. A separately retained checkpoint
is mandatory for every read or mutation. All event hashes are unkeyed; they
detect changes relative to a trusted checkpoint, not actor authenticity.
The complete ledger is restricted research material and must not be sent to
blinded reviewers. Only the existing audit packet projection is for exchange.
"""
import json
import os
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_evaluator_qualification as qualification

SCHEMA = "protected-oversight-ledger/1"
EVENT_SCHEMA = "protected-oversight-ledger-event/1"
RECEIPT_SCHEMA = "protected-oversight-ledger-checkpoint/1"
DOSSIER_SCHEMA = "protected-oversight-ledger-dossier/1"
GENESIS = "0" * 64
MAX_EVENTS = 256
MAX_EVALUATORS = 8
MAX_EVENT_BYTES = 16 * 1024 * 1024
MAX_LEDGER_BYTES = 64 * 1024 * 1024
APPLICATION_ID = 0x43414556
DB_VERSION = 1
EVENTS_DDL = (
    "CREATE TABLE events(seq INTEGER PRIMARY KEY, digest TEXT NOT NULL"
    " UNIQUE, event BLOB NOT NULL)"
)

KINDS = frozenset(("freeze", "screening", "draw", "reviews", "finalize"))


class LedgerError(audit.AuditError):
    """Invalid study history, stale checkpoint or unsupported transition."""


def require(condition, message):
    if not condition:
        raise LedgerError(message)


def _bytes(value):
    raw = audit._canonical(value)
    require(len(raw) <= MAX_EVENT_BYTES, "event exceeds supported size")
    return raw


def _load(raw):
    require(isinstance(raw, bytes) and len(raw) <= MAX_EVENT_BYTES,
            "invalid ledger event bytes")
    from .oversight_audit_cli import _unique, _constant
    try:
        value = json.loads(raw.decode("ascii"), object_pairs_hook=_unique,
                           parse_constant=_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise LedgerError("invalid ledger event encoding") from None
    require(_bytes(value) == raw, "noncanonical ledger event")
    return value


def _event(index, parent, kind, actor, payload):
    audit._integer(index, 1, MAX_EVENTS)
    audit._digest(parent)
    require(isinstance(kind, str) and kind in KINDS, "unknown event kind")
    audit._token(actor)
    body = {"schema": EVENT_SCHEMA, "index": index,
            "parent_sha256": parent, "kind": kind, "actor_id": actor,
            "payload": payload}
    # Detach caller-owned objects and prohibit non-JSON values.
    return audit._seal(EVENT_SCHEMA, _load(_bytes(body)))


def _verify_event(event, index, parent):
    audit._fields(event, ("schema", "payload", "sha256"), "invalid ledger event")
    body = audit._open(event, EVENT_SCHEMA, event["sha256"])
    audit._fields(body, ("schema", "index", "parent_sha256", "kind", "actor_id",
                         "payload"), "invalid ledger event body")
    require(body["schema"] == EVENT_SCHEMA and type(body["index"]) is int and
            body["index"] == index and body["parent_sha256"] == parent,
            "invalid event sequence or parent")
    rebuilt = _event(index, parent, body["kind"], body["actor_id"],
                     body["payload"])
    require(_bytes(rebuilt) == _bytes(event), "event does not replay")
    return body


class _State:
    """Private replay projection; event history is the sole source of truth."""

    def __init__(self):
        self.plan = None
        self.draw = None
        self.spec = None
        self.draw_payload = None
        self.predictions = {}
        self.reviews = []
        self.index = {}
        self.final = None
        self.custodian = None
        self.head = GENESIS
        self.event_count = 0
        self.total_event_bytes = 0

    @property
    def phase(self):
        if self.final is not None:
            return "finalized"
        if self.draw is not None:
            return "review"
        if self.plan is not None:
            return "frozen"
        return "empty"

    def _plan_args(self):
        return self.plan, self.plan["sha256"]

    def _draw_args(self):
        return (*self._plan_args(), self.draw, self.draw["sha256"])

    def _operator(self, actor):
        require(actor == self.custodian,
                "transition requires designated research custodian identity")

    def _freeze(self, actor, payload):
        require(self.phase == "empty", "study already frozen")
        audit._fields(payload, ("plan",), "invalid freeze event")
        plan = payload["plan"]
        require(isinstance(plan, dict) and "sha256" in plan, "invalid audit plan")
        spec = audit.verify_plan(plan, plan["sha256"])
        require(actor not in set(spec["primary_reviewers"]) | {spec["adjudicator"]},
                "custodian and review identities must differ")
        self.plan = plan
        self.spec = spec
        self.custodian = actor

    def _screening(self, actor, payload):
        self._operator(actor)
        require(self.phase == "frozen", "screening must precede seed reveal")
        audit._fields(payload, ("predictions",), "invalid screening event")
        pred = payload["predictions"]
        require(isinstance(pred, dict) and "sha256" in pred,
                "invalid screening envelope")
        checked = qualification._verify_predictions(
            *self._plan_args(), pred, pred["sha256"])
        identity = checked["evaluator_sha256"]
        require(identity not in self.predictions,
                "evaluator version already frozen")
        require(len(self.predictions) < MAX_EVALUATORS,
                "evaluator roster exceeds supported limit")
        self.predictions[identity] = pred

    def _draw(self, actor, payload):
        self._operator(actor)
        require(self.phase == "frozen", "draw already performed or study not frozen")
        audit._fields(payload, ("draw",), "invalid draw event")
        draw = payload["draw"]
        require(isinstance(draw, dict) and "sha256" in draw, "invalid draw receipt")
        spec, body = audit.verify_draw(*self._plan_args(), draw, draw["sha256"])
        self.draw = draw
        self.spec = spec
        self.draw_payload = body

    def _reviews(self, actor, payload):
        require(self.phase == "review", "review phase is not open")
        allowed = set(self.spec["primary_reviewers"]) | {self.spec["adjudicator"]}
        require(actor in allowed, "review actor is not in locked roster")
        audit._fields(payload, ("rows", "packet_sha256"), "invalid review event")
        rows = audit._array(payload["rows"], audit.MAX_UNITS, 1)
        # Bind submission to the current assignment; another reviewer's
        # concurrent valid work can change the external ledger head but
        # does not necessarily invalidate this reviewer's packet.
        current = audit.review_packet(*self._draw_args(), actor, self.reviews)
        require(current["sha256"] == audit._digest(payload["packet_sha256"]),
                "review packet is stale or does not match assignment")
        assigned = {r["unit_id"] for r in current["payload"]["assignments"]}
        for row in rows:
            require(isinstance(row, dict) and row.get("reviewer_id") == actor,
                    "review batch cannot impersonate another reviewer")
            unit = row.get("unit_id")
            require(isinstance(unit, str) and unit in assigned,
                    "review outside current packet")
        candidate = self.reviews + rows
        checked = audit._index_reviews(
            self.spec, self.draw_payload, self.draw["sha256"], candidate)
        self.reviews = [checked[key] for key in sorted(checked)]
        self.index = checked

    def _finalize(self, actor, payload):
        self._operator(actor)
        require(self.phase == "review", "study cannot be finalized in this phase")
        audit._fields(payload, ("expected_review_sha256", "confirm_fixed_end"),
                      "invalid finalize event")
        require(payload["confirm_fixed_end"] is True,
                "explicit fixed-study-end confirmation required")
        expected = audit._hash("protected-audit-reviews/1", self.reviews)
        require(audit._digest(payload["expected_review_sha256"]) == expected,
                "finalization uses stale review roster")
        result = audit.analyze(*self._draw_args(), self.reviews)
        evaluated = []
        for identity, pred in sorted(self.predictions.items()):
            report = qualification.analyze(*self._draw_args(), pred,
                                            pred["sha256"], self.reviews)
            evaluated.append({"evaluator_sha256": identity,
                              "report_sha256": report["sha256"]})
        # The final event binds report digests through deterministic replay.
        # Missing references are retained; they never become successful labels.
        self.final = {"audit_report_sha256": result["sha256"],
                      "evaluator_reports": evaluated,
                      "review_records_sha256": expected,
                      "clinical_validation": False,
                      "deployment_authorized": False}

    def apply(self, event):
        raw = _bytes(event)
        require(self.total_event_bytes + len(raw) <= MAX_LEDGER_BYTES,
                "study history exceeds supported size")
        body = _verify_event(event, self.event_count + 1, self.head)
        kind, actor, payload = body["kind"], body["actor_id"], body["payload"]
        handlers = {"freeze": self._freeze, "screening": self._screening,
                    "draw": self._draw, "reviews": self._reviews,
                    "finalize": self._finalize}
        handlers[kind](actor, payload)
        self.head = event["sha256"]
        self.event_count += 1
        self.total_event_bytes += len(raw)

    def checkpoint(self):
        require(self.plan is not None, "empty study history")
        return audit._seal(RECEIPT_SCHEMA, {
            "ledger_schema": SCHEMA,
            "study_id": self.spec["study_id"],
            "plan_sha256": self.plan["sha256"],
            "head_sha256": self.head,
            "event_count": self.event_count,
            "phase": self.phase,
            "actor_authenticity_verified": False,
            "clinical_validation": False,
        })

    def status(self):
        counts = None
        if self.draw is not None:
            a, d = audit._selection(self.draw_payload)
            primary_required = 2 * len(a | d)
            primary_received = sum(
                reviewer in self.spec["primary_reviewers"]
                for _, reviewer in self.index)
            adjudication_pending = 0
            unresolved = 0
            for unit in a | d:
                label, state = audit._resolve(self.spec, self.index, unit)
                unresolved += label == "indeterminate"
                adjudication_pending += state == "awaiting_adjudication"
            counts = {"probability_units": len(a), "discovery_units": len(d),
                      "primary_submissions_required": primary_required,
                      "primary_submissions_received": primary_received,
                      "adjudication_pending": adjudication_pending,
                      "unresolved_selected_units": unresolved,
                      "review_records_sha256": audit._hash(
                          "protected-audit-reviews/1", self.reviews)}
        return {"schema": SCHEMA, "checkpoint": self.checkpoint(),
                "phase": self.phase,
                "frozen_evaluator_count": len(self.predictions),
                "review_progress": counts, "final": self.final,
                "restricted_operator_only": True, "decision_grade": False}

    def packet(self, reviewer):
        require(self.phase == "review", "review phase is not open")
        return audit.review_packet(*self._draw_args(), reviewer, self.reviews)

    def reports(self):
        require(self.phase == "finalized", "study is not finalized")
        result = audit.analyze(*self._draw_args(), self.reviews)
        evaluated = []
        for identity, pred in sorted(self.predictions.items()):
            report = qualification.analyze(*self._draw_args(), pred,
                                            pred["sha256"], self.reviews)
            evaluated.append({"evaluator_sha256": identity, "report": report})
        require(result["sha256"] == self.final["audit_report_sha256"],
                "final audit report differs from replay")
        require([{"evaluator_sha256": row["evaluator_sha256"],
                  "report_sha256": row["report"]["sha256"]}
                 for row in evaluated] == self.final["evaluator_reports"],
                "final evaluator report differs from replay")
        return result, evaluated


def replay(events, expected_head):
    """Replay restricted portable event history against an external head pin."""
    audit._digest(expected_head)
    state = _State()
    for event in audit._array(events, MAX_EVENTS, 1):
        state.apply(event)
    require(state.head == expected_head, "ledger head differs from external pin")
    return state


def _safe_path(path, *, existing):
    path = Path(path).absolute()
    # This is not a filesystem sandbox. A trusted private directory and
    # no hostile concurrent filesystem writer are required.
    require(path.parent.is_dir() and not path.parent.is_symlink(),
            "private local study directory required")
    if existing:
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                "study database must be a regular single-link file")
        if os.name == "posix":
            require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                    "study database must have private owner permissions")
        require(info.st_size <= 2 * MAX_LEDGER_BYTES,
                "study database exceeds supported size")
    else:
        require(not path.exists() and not path.is_symlink(),
                "study database already exists")
    return path


def _validate_schema(conn):
    """Refuse an altered version-1 event table before reading or writing it.

    Native version-1 databases have one application table and its implicit
    unique index. SQLite-owned objects (including ANALYZE statistics) may
    exist. Filter the exact reserved prefix, not a LIKE pattern in which
    the underscore accidentally matches arbitrary application identifiers.
    An externally pinned event chain establishes logical history, not the
    safety of an arbitrarily altered physical database schema.
    """
    schema = conn.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master"
        " WHERE substr(lower(name),1,7) <> 'sqlite_' ORDER BY type,name"
    ).fetchall()
    require([(r[0], r[1]) for r in schema] == [("table", "events")],
            "unexpected study database schema objects")
    # The version is deliberately coupled to the native DDL. Other SQL
    # layouts, including lookalike tables with authentic copied rows, are
    # not a native version-1 database and must not accept further writes.
    require(schema[0][2:] == ("events", EVENTS_DDL),
            "unsupported study database event table definition")
    columns = conn.execute("PRAGMA table_xinfo(events)").fetchall()
    require(columns == [
        (0, "seq", "INTEGER", 0, None, 1, 0),
        (1, "digest", "TEXT", 1, None, 0, 0),
        (2, "event", "BLOB", 1, None, 0, 0),
    ], "unsupported study database event table columns")
    indexes = conn.execute("PRAGMA index_list(events)").fetchall()
    require(indexes == [(0, "sqlite_autoindex_events_1", 1, "u", 0)],
            "unsupported study database event table indexes")
    indexed = conn.execute(
        "PRAGMA index_xinfo(sqlite_autoindex_events_1)").fetchall()
    require(indexed == [(0, 1, "digest", 0, "BINARY", 1),
                        (1, -1, None, 0, "BINARY", 0)],
            "unsupported study database event table index definition")
    require(not conn.execute("PRAGMA foreign_key_list(events)").fetchall(),
            "unsupported study database event table foreign keys")


@contextmanager
def _connect(path, *, write=False, initializing=False):
    path = _safe_path(path, existing=True)
    mode = "rw" if write else "ro"
    conn = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True,
                           isolation_level=None, timeout=5.0)
    try:
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA foreign_keys=ON")
        if not write:
            conn.execute("PRAGMA query_only=ON")
        # Validate and consume the same physical schema in one SQLite
        # snapshot. A write transaction takes its reservation before any
        # schema or history check. This does not sandbox a hostile file
        # system or authenticate a caller.
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if not initializing:
            require(conn.execute("PRAGMA application_id").fetchone()[0] ==
                    APPLICATION_ID, "wrong study database application")
            require(conn.execute("PRAGMA user_version").fetchone()[0] ==
                    DB_VERSION, "unsupported study database version")
            _validate_schema(conn)
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def _events(conn):
    sizes = conn.execute(
        "SELECT count(*), coalesce(sum(length(event)),0) FROM events").fetchone()
    require(1 <= sizes[0] <= MAX_EVENTS and sizes[1] <= MAX_LEDGER_BYTES,
            "invalid ledger history size")
    rows = conn.execute(
        "SELECT seq, digest, event FROM events ORDER BY seq").fetchall()
    result = []
    for index, (seq, digest, raw) in enumerate(rows, 1):
        require(seq == index, "database sequence gap")
        event = _load(raw)
        require(isinstance(event, dict) and event.get("sha256") == digest,
                "database digest differs from event")
        result.append(event)
    return result


def _insert(conn, event):
    raw = _bytes(event)
    conn.execute("INSERT INTO events(seq,digest,event) VALUES(?,?,?)",
                 (event["payload"]["index"], event["sha256"], raw))


def initialize(path, plan, expected_plan, custodian):
    """Create new study database exclusively, with one validated freeze event."""
    audit.verify_plan(plan, expected_plan)
    event = _event(1, GENESIS, "freeze", custodian, {"plan": plan})
    state = replay([event], event["sha256"])
    path = _safe_path(path, existing=False)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    os.close(fd)
    try:
        with _connect(path, write=True, initializing=True) as conn:
            conn.execute("PRAGMA application_id=" + str(APPLICATION_ID))
            conn.execute("PRAGMA user_version=" + str(DB_VERSION))
            conn.execute(EVENTS_DDL)
            _validate_schema(conn)
            _insert(conn, event)
    except BaseException:
        # Keep a failed/partial initialization visibly unusable. Never
        # delete an existing path or retry by overwriting evidence.
        raise
    return state.checkpoint()


def _mutate(path, expected_head, actor, kind, make_payload):
    with _connect(path, write=True) as conn:
        state = replay(_events(conn), expected_head)
        payload = make_payload(state)
        event = _event(state.event_count + 1, state.head, kind, actor, payload)
        state.apply(event)
        _insert(conn, event)
        result = state.checkpoint()
    return result


def add_screening(path, expected_head, custodian, evaluator_sha256, rows):
    def payload(state):
        require(state.phase == "frozen", "screening phase is closed")
        return {"predictions": qualification.freeze_predictions(
            *state._plan_args(), evaluator_sha256, rows)}
    return _mutate(path, expected_head, custodian, "screening", payload)


def open_draw(path, expected_head, custodian, seed_hex):
    def payload(state):
        require(state.phase == "frozen", "study is not awaiting draw")
        return {"draw": audit.draw(*state._plan_args(), seed_hex)}
    return _mutate(path, expected_head, custodian, "draw", payload)


def submit_reviews(path, expected_head, reviewer, packet_sha256, rows):
    return _mutate(path, expected_head, reviewer, "reviews",
                   lambda state: {"rows": rows, "packet_sha256": packet_sha256})


def finalize(path, expected_head, custodian, expected_review_sha256,
             *, confirm_fixed_end=False):
    return _mutate(path, expected_head, custodian, "finalize",
                   lambda state: {
                       "expected_review_sha256": expected_review_sha256,
                       "confirm_fixed_end": confirm_fixed_end})


def inspect(path, expected_head):
    with _connect(path) as conn:
        return replay(_events(conn), expected_head).status()


def packet(path, expected_head, reviewer):
    """Export the current route-blinded packet, not any private study history."""
    with _connect(path) as conn:
        return replay(_events(conn), expected_head).packet(reviewer)


def restricted_dossier(path, expected_head):
    """Export final reports plus exact private event history for independent replay."""
    with _connect(path) as conn:
        events = _events(conn)
        state = replay(events, expected_head)
        result, evaluators = state.reports()
        return audit._seal(DOSSIER_SCHEMA, {
            "checkpoint": state.checkpoint(),
            "events": events,
            "audit_report": result,
            "evaluator_reports": evaluators,
            "restricted_operator_only": True,
            "actor_authenticity_verified": False,
            "decision_grade": False,
            "deployment_authorized": False,
        })


def verify_dossier(dossier, expected_dossier, expected_head):
    payload = audit._open(dossier, DOSSIER_SCHEMA, expected_dossier)
    audit._fields(payload, ("checkpoint", "events", "audit_report",
                            "evaluator_reports", "restricted_operator_only",
                            "actor_authenticity_verified", "decision_grade",
                            "deployment_authorized"), "invalid dossier")
    state = replay(payload["events"], expected_head)
    result, evaluators = state.reports()
    rebuilt = audit._seal(DOSSIER_SCHEMA, {
        "checkpoint": state.checkpoint(),
        "events": payload["events"],
        "audit_report": result,
        "evaluator_reports": evaluators,
        "restricted_operator_only": True,
        "actor_authenticity_verified": False,
        "decision_grade": False,
        "deployment_authorized": False,
    })
    require(audit._canonical(rebuilt) == audit._canonical(dossier),
            "restricted dossier does not replay")
    return True
