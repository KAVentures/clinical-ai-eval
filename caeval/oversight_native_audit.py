"""Account-bound native protected probability-audit review workflow.

The native access database is the transactional authority for this
institutional workflow. The existing protected study ledger's event
format, state machine, sampling, review packets and inference are reused
without a second statistical or clinical claim engine. The standalone
ledger remains the independent offline replay implementation.

Only opaque source commitments and reference labels enter this service.
Actual source case delivery must be separately authorized and blinded;
the native browser does not open arbitrary source paths or ingest PHI.
The service assumes actors came from the existing authenticated native
session boundary. Never derive them from user form fields or agent text.
"""
import sqlite3

from . import institution_access as access
from . import institution_research as studio
from . import oversight_audit as audit
from . import oversight_evaluator_qualification as qualification
from . import oversight_study_ledger as ledger

SCHEMA = "protected-native-audit-checkpoint/1"
BINDING_SCHEMA = "protected-native-audit-binding/1"
INDEX_SCHEMA = "protected-native-audit-manager-index/1"
REVIEWER_SCHEMA = "protected-native-audit-reviewer-index/1"
MAX_STUDIES = 24
MAX_FRAME = 2000
MAX_SELECTED = 1000
MAX_SUBMISSION = 50
MAX_EVENT_BYTES = 8 * 1024 * 1024
MAX_STUDY_BYTES = 16 * 1024 * 1024
MAX_WORKSPACE_BYTES = 128 * 1024 * 1024
AUDIT_PREFIX = "protected-native-audit-"
KINDS = tuple(sorted(ledger.KINDS))


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_native_audit_studies(
        id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id),
        plan_sha256 TEXT NOT NULL UNIQUE, binding BLOB NOT NULL,
        binding_sha256 TEXT NOT NULL UNIQUE,
        head TEXT NOT NULL, event_count INTEGER NOT NULL,
        event_bytes INTEGER NOT NULL, phase TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_native_audit_events(
        study TEXT NOT NULL REFERENCES protected_native_audit_studies(id),
        seq INTEGER NOT NULL, digest TEXT NOT NULL, event BLOB NOT NULL,
        PRIMARY KEY(study,seq), UNIQUE(study,digest))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_native_audit_reviewers(
        study TEXT NOT NULL REFERENCES protected_native_audit_studies(id),
        reviewer TEXT NOT NULL REFERENCES users(id), role TEXT NOT NULL,
        PRIMARY KEY(study,reviewer))""")
    conn.execute("""CREATE INDEX IF NOT EXISTS protected_native_audit_review_index
        ON protected_native_audit_reviewers(reviewer,study)""")


def _actor(conn, actor, *roles):
    studio._actor(conn, actor, *roles)


def _active_reviewer(conn, key):
    row = conn.execute("SELECT role,enabled FROM users WHERE id=?", (key,)).fetchone()
    audit._require(row is not None and row["enabled"] and row["role"] == "reviewer",
                   "frozen reviewer must have an active native reviewer account")


def _binding(plan, expected_plan, owner, source_basis_sha256, source_mode="external_governed"):
    spec = audit.verify_plan(plan, expected_plan)
    audit._require(len(spec["frame"]) <= MAX_FRAME and
                   sum(r["sample_size"] for r in spec["strata"]) +
                   spec["discovery_budget"] <= MAX_SELECTED,
                   "study exceeds native browser review limits")
    audit._require(owner not in set(spec["primary_reviewers"]) | {spec["adjudicator"]},
                   "custodian and reviewer identities must differ")
    audit._require(source_mode in ("external_governed","native_verified_projection"), "unsupported source delivery mode")
    body = {
        "plan_sha256": expected_plan, "custodian_id": audit._token(owner),
        "source_delivery_basis_sha256": audit._digest(source_basis_sha256),
        "reviewer_roster": sorted(
            [{"reviewer_id": r, "role": "primary"} for r in spec["primary_reviewers"]] +
            [{"reviewer_id": spec["adjudicator"], "role": "adjudicator"}],
            key=lambda r:r["reviewer_id"]),
        "scope_sha256": spec["scope_sha256"], "endpoint_id": spec["endpoint_id"],
        "external_case_delivery_blinding_verified": False,
        "clinical_credentials_verified": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    }
    if source_mode != "external_governed":
        body["source_delivery_mode"] = source_mode
    return audit._seal(BINDING_SCHEMA,body)


def _id(binding):
    return audit._hash("protected-native-audit-id/1", {
        "binding_sha256": binding["sha256"],
        "plan_sha256": binding["payload"]["plan_sha256"],
    })


# SQL projections are constant, never derived from user input. Do not fetch
# unbounded text or BLOBs even when an offline database is corrupt.
_STUDY_ID_COLUMN = (
    "CASE WHEN typeof(s.id)='text' AND length(CAST(s.id AS BLOB))=64"
    " THEN s.id END AS id"
)
_STUDY_COLUMNS = (
    _STUDY_ID_COLUMN + ","
    " CASE WHEN typeof(s.owner)='text' AND length(CAST(s.owner AS BLOB)) BETWEEN 1 AND 96"
    " THEN s.owner END AS owner,"
    " CASE WHEN typeof(s.plan_sha256)='text' AND length(CAST(s.plan_sha256 AS BLOB))=64"
    " THEN s.plan_sha256 END AS plan_sha256,"
    " CASE WHEN typeof(s.binding)='blob' AND length(s.binding) BETWEEN 1 AND ?"
    " THEN s.binding END AS binding,"
    " CASE WHEN typeof(s.binding_sha256)='text' AND length(CAST(s.binding_sha256 AS BLOB))=64"
    " THEN s.binding_sha256 END AS binding_sha256,"
    " CASE WHEN typeof(s.head)='text' AND length(CAST(s.head AS BLOB))=64"
    " THEN s.head END AS head,"
    " CASE WHEN typeof(s.event_count)='integer' THEN s.event_count END AS event_count,"
    " CASE WHEN typeof(s.event_bytes)='integer' THEN s.event_bytes END AS event_bytes,"
    " CASE WHEN typeof(s.phase)='text' AND length(CAST(s.phase AS BLOB)) BETWEEN 1 AND 16"
    " THEN s.phase END AS phase"
)


def _row(conn, identifier):
    row = conn.execute(
        "SELECT " + _STUDY_COLUMNS + " FROM protected_native_audit_studies s WHERE s.id=?",
        (MAX_EVENT_BYTES, audit._digest(identifier))).fetchone()
    if row is None:
        raise access.AccessDenied("protected audit study unavailable")
    return row


def _study_ids(conn, *, owner=None, reviewer=None):
    """Enumerate only bounded IDs before loading a single private binding."""
    audit._require(owner is None or reviewer is None, "invalid native study inventory filter")
    sql = "SELECT " + _STUDY_ID_COLUMN + " FROM protected_native_audit_studies s"
    params = ()
    if owner is not None:
        sql += " WHERE s.owner=?"
        params = (audit._token(owner),)
    elif reviewer is not None:
        sql += (" JOIN protected_native_audit_reviewers r ON s.id=r.study"
                " WHERE r.reviewer=?")
        params = (audit._token(reviewer),)
    stored = conn.execute(sql + " ORDER BY s.id LIMIT ?", (*params, MAX_STUDIES + 1)).fetchall()
    audit._require(len(stored) <= MAX_STUDIES, "native study inventory exceeds limit")
    ids = [audit._digest(row["id"]) for row in stored]
    audit._require(len(ids) == len(set(ids)), "duplicate native study inventory identity")
    return ids


def _manager(conn, actor, row, *, mutate=False):
    _actor(conn, actor, "admin", "operator")
    if row["owner"] != actor["user_id"] and (mutate or actor["role"] != "admin"):
        raise access.AccessDenied("protected audit study unavailable")


def _assigned(conn, actor, row):
    _actor(conn, actor, "reviewer")
    assigned = conn.execute(
        "SELECT CASE WHEN role IN ('primary','adjudicator') THEN role END AS role"
        " FROM protected_native_audit_reviewers WHERE study=? AND reviewer=?",
        (row["id"], actor["user_id"])).fetchone()
    if assigned is None or assigned["role"] is None:
        raise access.AccessDenied("protected audit study unavailable")
    return assigned["role"]


def _encode(value, limit=MAX_EVENT_BYTES):
    raw = audit._canonical(value)
    audit._require(len(raw) <= limit, "native protected audit document exceeds limit")
    return raw


def _audit_rows(conn, identifier):
    actions = [AUDIT_PREFIX + k for k in KINDS]
    placeholders = ",".join("?" for _ in actions)
    rows = conn.execute(
        "SELECT CASE WHEN typeof(actor)='text' AND length(CAST(actor AS BLOB)) BETWEEN 1 AND 96"
        " THEN actor END AS actor,action FROM audit WHERE object_id=? AND outcome='ok' "
        "AND action IN ("+placeholders+") ORDER BY seq LIMIT ?",
        (identifier,*actions,ledger.MAX_EVENTS+1)).fetchall()
    audit._require(len(rows) <= ledger.MAX_EVENTS, "native study audit exceeds event limit")
    return [(audit._token(r["actor"]), r["action"]) for r in rows]


def _reviewer_roster(conn, identifier):
    """The protected study protocol has exactly two primaries and one adjudicator."""
    rows = conn.execute(
        "SELECT CASE WHEN typeof(reviewer)='text' AND length(CAST(reviewer AS BLOB)) BETWEEN 1 AND 96"
        " THEN reviewer END AS reviewer,"
        " CASE WHEN role IN ('primary','adjudicator') THEN role END AS role"
        " FROM protected_native_audit_reviewers WHERE study=? ORDER BY reviewer LIMIT 4",
        (identifier,)).fetchall()
    audit._require(len(rows) == 3, "native assignment differs from frozen roster")
    result = []
    for row in rows:
        audit._require(row["role"] in ("primary", "adjudicator"),
                       "native assignment differs from frozen roster")
        result.append({"reviewer_id": audit._token(row["reviewer"]), "role": row["role"]})
    return result


def _read_event_history(conn, identifier, count, claimed_bytes):
    """Bound database reads before materializing private event payloads.

    A corrupted event index cannot be trusted to describe the actual
    event count, size or storage class. First inspect only bounded
    metadata. Then stream individually capped BLOBs, checking the byte
    denominator again before decoding each event. This second check also
    protects callers that inspect an offline database without an active
    snapshot. Native service mutations already hold their transaction.
    """
    audit._integer(count, 1, ledger.MAX_EVENTS)
    audit._integer(claimed_bytes, 1, MAX_STUDY_BYTES)
    metadata = conn.execute(
        "SELECT CASE WHEN typeof(seq)='integer' THEN seq END AS seq,"
        " typeof(digest) AS digest_type,length(CAST(digest AS BLOB)) AS digest_length,"
        " typeof(event) AS event_type,length(event) AS event_length"
        " FROM protected_native_audit_events WHERE study=?"
        " ORDER BY seq LIMIT ?",
        (identifier, ledger.MAX_EVENTS + 1)).fetchall()
    audit._require(len(metadata) == count,
                   "native protected audit event count mismatch")
    total = 0
    lengths = []
    for sequence, item in enumerate(metadata, 1):
        size = item["event_length"]
        audit._require(item["seq"] == sequence
                       and item["digest_type"] == "text"
                       and item["digest_length"] == 64
                       and item["event_type"] == "blob"
                       and type(size) is int and 1 <= size <= MAX_EVENT_BYTES,
                       "invalid native study event record")
        total += size
        audit._require(total <= MAX_STUDY_BYTES,
                       "native study event byte limit exceeded")
        lengths.append(size)
    audit._require(total == claimed_bytes, "native study event byte count mismatch")

    # SQL CASE guards the actual result even if the table has changed
    # after metadata inspection. Stream instead of fetchall: memory is
    # bounded by one raw event plus the already checked decoded history.
    rows = conn.execute(
        "SELECT CASE WHEN typeof(seq)='integer' THEN seq END AS seq,"
        " CASE WHEN typeof(digest)='text' AND length(CAST(digest AS BLOB))=64"
        " THEN digest END AS digest,"
        " CASE WHEN typeof(event)='blob' AND length(event) BETWEEN 1 AND ?"
        " THEN event END AS event"
        " FROM protected_native_audit_events WHERE study=?"
        " ORDER BY seq LIMIT ?",
        (MAX_EVENT_BYTES, identifier, ledger.MAX_EVENTS + 1))
    events = []
    actual_bytes = 0
    for sequence, item in enumerate(rows, 1):
        content = item["event"]
        audit._require(sequence <= count and item["seq"] == sequence
                       and isinstance(content, bytes)
                       and len(content) == lengths[sequence - 1],
                       "invalid native study event record")
        digest = audit._digest(item["digest"])
        actual_bytes += len(content)
        audit._require(actual_bytes <= claimed_bytes
                       and actual_bytes <= MAX_STUDY_BYTES,
                       "native study event byte limit exceeded")
        event = ledger._load(content)
        audit._require(isinstance(event, dict) and event.get("sha256") == digest,
                       "native event digest index mismatch")
        events.append(event)
    audit._require(len(events) == count,
                   "native protected audit event count mismatch")
    audit._require(actual_bytes == claimed_bytes,
                   "native study event byte count mismatch")
    return events


def _load(conn, row):
    """Replay exact canonical ledger, check native table and audit bindings."""
    count = audit._integer(row["event_count"],1,ledger.MAX_EVENTS)
    claimed_bytes = audit._integer(row["event_bytes"],1,MAX_STUDY_BYTES)
    binding_raw = row["binding"]
    audit._require(isinstance(binding_raw,bytes) and len(binding_raw) <= MAX_EVENT_BYTES,
                   "invalid native study binding")
    binding = ledger._load(binding_raw)
    p = audit._open(binding,BINDING_SCHEMA,row["binding_sha256"])
    audit._require(p["custodian_id"] == row["owner"] and
                   p["plan_sha256"] == row["plan_sha256"] and _id(binding) == row["id"],
                   "native study binding differs from index")
    events = _read_event_history(conn, row["id"], count, claimed_bytes)
    state = ledger.replay(events,row["head"])
    audit._require(state.plan["sha256"] == row["plan_sha256"] and
                   state.custodian == row["owner"] and state.phase == row["phase"],
                   "native study state differs from replay")
    rebuilt = _binding(state.plan,row["plan_sha256"],row["owner"],p["source_delivery_basis_sha256"],
                       p.get("source_delivery_mode","external_governed"))
    audit._require(rebuilt == binding, "native study binding does not replay")
    roster = _reviewer_roster(conn, row["id"])
    audit._require(roster == p["reviewer_roster"], "native assignment differs from frozen roster")
    expected = [(e["payload"]["actor_id"],AUDIT_PREFIX+e["payload"]["kind"]) for e in events]
    audit._require(_audit_rows(conn,row["id"]) == expected,
                   "native protected audit history differs from access audit")
    from . import oversight_native_source as source
    source.roster_for(conn,row,state,binding)
    from . import oversight_native_study_lock as prospective
    prospective.read(conn,row,binding,state,events)
    return binding, state, events


def _checkpoint(row, state):
    return audit._seal(SCHEMA,{
        "native_study_id": row["id"], "binding_sha256": row["binding_sha256"],
        "canonical_ledger_checkpoint": state.checkpoint(),
        "native_account_roles_checked_for_current_operation": True,
        "historical_clinician_credentials_independently_verified": False,
        "external_source_blinding_independently_verified": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def _insert(conn, identifier, event):
    raw = _encode(event)
    conn.execute("INSERT INTO protected_native_audit_events VALUES(?,?,?,?)",
                 (identifier,event["payload"]["index"],event["sha256"],raw))
    access._audit(conn,event["payload"]["actor_id"],AUDIT_PREFIX+event["payload"]["kind"],identifier)
    return len(raw)


def _workspace_capacity(conn, extra):
    used = conn.execute("SELECT coalesce(sum(event_bytes),0) FROM protected_native_audit_studies").fetchone()[0]
    audit._require(type(used) is int and 0 <= used <= MAX_WORKSPACE_BYTES-extra,
                   "native protected audit workspace capacity exceeded")


def create(directory, actor, plan, expected_plan, source_delivery_basis_sha256,
           *, confirmed=False, source_roster=None, source_root=None):
    """Freeze one exact native study and active reviewer roster atomically."""
    if confirmed is not True:
        raise access.AccessDenied("explicit protected audit protocol approval required")
    from . import oversight_native_source as source
    from . import oversight_source_projection as projection
    audit._require((source_roster is None) == (source_root is None),
                   "native source roster and private root must be supplied together")
    mode = "external_governed" if source_roster is None else source.MODE
    if source_roster is not None:
        with access.db(directory) as conn:
            _actor(conn,actor,"admin","operator")
        projection.check_all(directory,source_root,plan,expected_plan,
                             source_roster,source_delivery_basis_sha256)
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn,actor,"admin","operator")
        binding = _binding(plan,expected_plan,actor["user_id"],source_delivery_basis_sha256,mode)
        p = binding["payload"]
        for reviewer in p["reviewer_roster"]:
            _active_reviewer(conn,reviewer["reviewer_id"])
        identifier = _id(binding)
        audit._require(conn.execute("SELECT count(*) FROM protected_native_audit_studies").fetchone()[0] < MAX_STUDIES,
                       "native protected audit study limit reached")
        audit._require(not conn.execute("SELECT id FROM protected_native_audit_studies WHERE plan_sha256=?",
                                        (expected_plan,)).fetchone(),
                       "native protected audit plan already registered")
        event = ledger._event(1,ledger.GENESIS,"freeze",actor["user_id"],{"plan":plan})
        state = ledger.replay([event],event["sha256"])
        size = len(_encode(event))
        _workspace_capacity(conn,size)
        conn.execute("INSERT INTO protected_native_audit_studies VALUES(?,?,?,?,?,?,?,?,?)",
                     (identifier,actor["user_id"],expected_plan,_encode(binding),binding["sha256"],
                      state.head,1,size,state.phase))
        for reviewer in p["reviewer_roster"]:
            conn.execute("INSERT INTO protected_native_audit_reviewers VALUES(?,?,?)",
                         (identifier,reviewer["reviewer_id"],reviewer["role"]))
        _insert(conn,identifier,event)
        if source_roster is not None:
            source.bind(conn,identifier,actor,plan,expected_plan,source_roster,source_delivery_basis_sha256)
        return _checkpoint(_row(conn,identifier),state)


def _advance(conn, row, state, actor, kind, payload):
    """Apply the original ledger event before storing it under the native lock."""
    previous = state.head
    event = ledger._event(state.event_count+1,previous,kind,actor["user_id"],payload)
    raw = _encode(event)
    size = len(raw)
    audit._require(row["event_bytes"]+size <= MAX_STUDY_BYTES,"native study capacity exceeded")
    _workspace_capacity(conn,size)
    state.apply(event)
    _insert(conn,row["id"],event)
    updated = conn.execute("UPDATE protected_native_audit_studies "
                           "SET head=?,event_count=?,event_bytes=?,phase=? "
                           "WHERE id=? AND head=? AND event_count=?",
                           (state.head,state.event_count,row["event_bytes"]+size,state.phase,
                            row["id"],previous,row["event_count"]))
    audit._require(updated.rowcount == 1,"native audit checkpoint changed")
    return _checkpoint(_row(conn,row["id"]),state)


def _mutate(directory, actor, identifier, expected_head, kind, make_payload):
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = _row(conn,identifier)
        _manager(conn,actor,row,mutate=True)
        binding,state,_ = _load(conn,row)
        audit._require(state.head == audit._digest(expected_head),"stale native study head")
        payload=make_payload(state)
        if kind=="screening":
            from . import oversight_native_study_lock as prospective
            prospective.require_screening(conn,row,payload["predictions"]["payload"]["evaluator_sha256"])
        return _advance(conn,row,state,actor,kind,payload)


def freeze_screening(directory, actor, identifier, expected_head, evaluator_sha256, rows,
                     *, confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit screening lock required")
    return _mutate(directory,actor,identifier,expected_head,"screening",
        lambda s:{"predictions":qualification.freeze_predictions(
            *s._plan_args(),evaluator_sha256,rows)})


def draw(directory, actor, identifier, expected_head, seed_hex, *, confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit protected draw confirmation required")
    return _mutate(directory,actor,identifier,expected_head,"draw",
                   lambda s:{"draw":audit.draw(*s._plan_args(),seed_hex)})


def finalize(directory, actor, identifier, expected_head, expected_review_sha256,
             *, confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit fixed-study-end confirmation required")
    return _mutate(directory,actor,identifier,expected_head,"finalize",
                   lambda s:{"expected_review_sha256":expected_review_sha256,
                             "confirm_fixed_end":True})


def manager_status(directory, actor, identifier):
    """Restricted manager progress, including missing reference denominator."""
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = _row(conn,identifier)
        _manager(conn,actor,row)
        binding,state,events = _load(conn,row)
        from . import oversight_native_study_lock as prospective
        registered=prospective.read(conn,row,binding,state,events)
        material={
            "native_study_id":identifier,"binding":binding,"status":state.status(),
            "native_checkpoint":_checkpoint(row,state),
            "restricted_manager_only":True,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False,
        }
        if registered is not None:
            material["native_study_replay_registration"]=registered
        result = audit._seal(INDEX_SCHEMA,material)
        access._audit(conn,actor["user_id"],AUDIT_PREFIX+"manager-viewed",identifier)
        return result


def manager_index(directory, actor):
    """No raw reviewer labels or model output payloads in the index."""
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn,actor,"admin","operator")
        identifiers = _study_ids(conn, owner=None if actor["role"] == "admin" else actor["user_id"])
        rows = []
        for identifier in identifiers:
            try:
                row = _row(conn, identifier)
                binding,state,_ = _load(conn,row)
                rows.append({"native_study_id":row["id"],"phase":state.phase,
                             "checkpoint_sha256":_checkpoint(row,state)["sha256"],
                             "head_sha256":state.head,"review_progress":state.status()["review_progress"],
                             "custodian_can_mutate":row["owner"] == actor["user_id"]})
            except (ValueError,TypeError,RuntimeError,KeyError,AttributeError,sqlite3.Error):
                rows.append({"native_study_id":identifier,"phase":"unavailable",
                             "checkpoint_sha256":None,"head_sha256":None,"review_progress":None,
                             "custodian_can_mutate":False})
        access._audit(conn,actor["user_id"],AUDIT_PREFIX+"manager-index-viewed")
        return audit._seal(INDEX_SCHEMA,{
            "studies":rows,"restricted_manager_only":True,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def reviewer_index(directory, actor):
    """Only the account's own studies, own assignment count and own role.

    Do not reveal study head, other reviewer identity, screening results,
    prior labels, stratum, probability/discovery route or total selected
    population. An adjudicator necessarily knows a referred unit needs
    adjudication, as in the original protected audit protocol.
    """
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        _actor(conn,actor,"reviewer")
        identifiers = _study_ids(conn, reviewer=actor["user_id"])
        rows = []
        for identifier in identifiers:
            try:
                row = _row(conn, identifier)
                role = _assigned(conn,actor,row)
                binding,state,_ = _load(conn,row)
                if state.phase == "review":
                    count = len(state.packet(actor["user_id"])["payload"]["assignments"])
                    status = "assignments_available" if count else "no_current_assignments"
                else:
                    count = 0
                    status = "not_open" if state.phase == "frozen" else "closed"
                rows.append({"native_study_id":row["id"],"own_role":role,
                             "own_available_assignments":count,"status":status})
            except (ValueError,TypeError,RuntimeError,KeyError,AttributeError,sqlite3.Error):
                rows.append({"native_study_id":identifier,"own_role":None,
                             "own_available_assignments":None,"status":"unavailable"})
        access._audit(conn,actor["user_id"],AUDIT_PREFIX+"reviewer-index-viewed")
        return audit._seal(REVIEWER_SCHEMA,{
            "own_assignments":rows,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False})


def reviewer_packet(directory, actor, identifier):
    """Return original canonical blinded packet only to its assigned account."""
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = _row(conn,identifier)
        _assigned(conn,actor,row)
        binding,state,_ = _load(conn,row)
        result = state.packet(actor["user_id"])
        access._audit(conn,actor["user_id"],AUDIT_PREFIX+"review-packet-opened",identifier)
        return result


def _review_rows(state, actor, expected_packet, rows):
    packet = state.packet(actor["user_id"])
    audit._require(packet["sha256"] == audit._digest(expected_packet),
                   "native review packet stale or unavailable")
    assigned = {r["unit_id"]:r for r in packet["payload"]["assignments"]}
    seen = set()
    normalized = []
    for raw in audit._array(rows,MAX_SUBMISSION,1):
        audit._fields(raw,("unit_id","label","duration_seconds"),"invalid native verdict row")
        key = audit._token(raw["unit_id"])
        audit._require(key in assigned and key not in seen,"verdict outside own current assignment")
        seen.add(key)
        audit._require(isinstance(raw["label"],str) and raw["label"] in audit.LABELS,
                       "unsupported native reference verdict")
        normalized.append({
            "reviewer_id":actor["user_id"],"unit_id":key,
            "source_sha256":assigned[key]["source_sha256"],
            "draw_sha256":packet["payload"]["draw_sha256"],"label":raw["label"],
            "duration_seconds":audit._integer(raw["duration_seconds"],1,audit.MAX_DURATION_SECONDS),
        })
    return normalized


def submit(directory, actor, identifier, expected_packet, rows, *, confirmed=False):
    """Identity-derived, source-bound submission under current native packet.

    A change by another primary need not invalidate this primary's packet.
    The adjudicator's packet may change as new disputes become available.
    The current canonical packet hash, not a reviewer-visible global head,
    prevents stale or duplicate submissions. No other review labels leave
    this boundary. Confirmation is an attestation, not proof of blinding.
    """
    if confirmed is not True:
        raise access.AccessDenied("explicit independent reference submission required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = _row(conn,identifier)
        _assigned(conn,actor,row)
        binding,state,_ = _load(conn,row)
        normalized = _review_rows(state,actor,expected_packet,rows)
        from . import oversight_native_source as source
        source.require_delivered(conn,row,state,binding,actor["user_id"],normalized)
        _advance(conn,row,state,actor,"reviews",{
            "rows":normalized,"packet_sha256":expected_packet})
        # Deliberately do not return the global ledger checkpoint or
        # any other reviewers' progress to this reviewer.
        return audit._seal("protected-native-audit-own-submission/1",{
            "native_study_id":identifier,"submitted_packet_sha256":expected_packet,
            "submitted_count":len(normalized),"own_reviewer_id":actor["user_id"],
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def dossier(directory, actor, identifier, expected_head):
    """Export exact canonical final ledger dossier to restricted manager only."""
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = _row(conn,identifier)
        _manager(conn,actor,row)
        binding,state,events = _load(conn,row)
        audit._require(state.head == audit._digest(expected_head),"stale native study head")
        report,evaluators = state.reports()
        result = audit._seal(ledger.DOSSIER_SCHEMA,{
            "checkpoint":state.checkpoint(),"events":events,"audit_report":report,
            "evaluator_reports":evaluators,"restricted_operator_only":True,
            "actor_authenticity_verified":False,"decision_grade":False,"deployment_authorized":False})
        # Native account checks are not a portable external signature;
        # preserve the canonical offline dossier format and verify it.
        ledger.verify_dossier(result,result["sha256"],expected_head)
        access._audit(conn,actor["user_id"],AUDIT_PREFIX+"dossier-exported",identifier)
        return result
