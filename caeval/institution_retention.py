"""Governed retention policy and offline, explicitly approved maintenance.

Only expired authentication artifacts and unreferenced, unexported synthetic
FHIR rehearsals are eligible for deletion. No clinical raw evidence, physician
records, vendor evidence, committee snapshots, audit, or backups are removed.
"""
import json
import time
from bisect import bisect_left
from . import (buyer_agent as buyer, buyer_plan, buyer_manual as manual,
               institution_access as access, institution_backup as backup,
               institution_fhir as fhir, institution_committee as committee)

SCHEMA="institution-retention-policy/1"
EVENT="retention-policy-approved"
MAX_POLICIES=200
MAX_HOLDS=200
MAX_POLICY_BYTES=32768
LIMITATIONS=[
    "Clinical evidence, vendor records, clinical review, committee snapshots and audit are protected from automated deletion.",
    "Only expired authentication records and eligible synthetic rehearsals can be removed by this maintenance tool.",
    "Historical backups, exports, filesystem remnants and copies are not erased by database row deletion.",
    "Institutional legal obligations, hold decisions, data-subject requests and secure erasure require separate governance.",
    "Trusted IT must stop the browser, workers and all CLI writers before maintenance.",
]


def _fail(message):
    raise access.AccessDenied(message)


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS retention_policies(
      id TEXT PRIMARY KEY,payload TEXT NOT NULL,audit_seq INTEGER NOT NULL UNIQUE)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS synthetic_fhir_retention_tombstones(
      id TEXT PRIMARY KEY,policy_id TEXT NOT NULL,plan_id TEXT NOT NULL,
      report_digest TEXT NOT NULL,deleted_at INTEGER NOT NULL,audit_seq INTEGER NOT NULL UNIQUE)""")
    fhir._schema(conn)
    committee._schema(conn)


def _admin(conn,actor):
    committee._actor(conn,actor,True)
    access.require(actor,"admin")


def _days(value,minimum,optional=False):
    if optional and value is None:
        return None
    if type(value) is not int or not minimum<=value<=36500:
        _fail("retention days outside supported range")
    return value


def _material(spec,actor,previous):
    if not isinstance(spec,dict) or set(spec)!={"expired_session_grace_days","failure_retention_days",
            "synthetic_fhir_retention_days","hold_all","synthetic_holds","rationale"}:
        _fail("complete explicit retention policy required")
    if type(spec["hold_all"]) is not bool or not isinstance(spec["synthetic_holds"],list) or len(spec["synthetic_holds"])>MAX_HOLDS:
        _fail("explicit bounded legal hold configuration required")
    holds=[manual._identifier(x,digest=True) for x in spec["synthetic_holds"]]
    if len(holds)!=len(set(holds)):
        _fail("duplicate legal hold")
    note=spec["rationale"]
    if not isinstance(note,str) or not note.strip() or len(note)>2000:
        _fail("document the local governance rationale")
    return {"schema":SCHEMA,"previous":previous,"approved_by":actor,
        "expired_session_grace_days":_days(spec["expired_session_grace_days"],0),
        "failure_retention_days":_days(spec["failure_retention_days"],1),
        "synthetic_fhir_retention_days":_days(spec["synthetic_fhir_retention_days"],1,True),
        "hold_all":spec["hold_all"],"synthetic_holds":sorted(holds),"rationale":note.strip(),
        "limitations":LIMITATIONS[:]}


def _policy_record(raw):
    """Decode only bounded canonical policy bytes; reject ambiguous history."""
    if not isinstance(raw,bytes) or not 1<=len(raw)<=MAX_POLICY_BYTES:
        _fail("invalid retention policy storage")
    try:
        # All existing version-1 policy writers use buyer_plan._canonical.
        # An exact re-encoding check rejects duplicate fields, alternate
        # representations, nonfinite values and malformed Unicode.
        doc=json.loads(raw.decode("utf-8"))
        if not isinstance(doc,dict) or buyer_plan._canonical(doc)!=raw:
            _fail("noncanonical retention policy storage")
        return doc
    except (ValueError,TypeError,RecursionError) as exc:
        raise access.AccessDenied("invalid retention policy storage") from exc


def _policy_identifier(raw,*,digest=False):
    if not isinstance(raw,bytes):
        _fail("invalid retention policy identity storage")
    try:
        return manual._identifier(raw.decode("ascii"),digest=digest)
    except (ValueError,TypeError) as exc:
        raise access.AccessDenied("invalid retention policy identity storage") from exc


def _policies(conn):
    # Bound SQL projection before crossing the driver boundary, including
    # corrupt TEXT affinity values and invalid UTF-8. Never fetch an entire
    # surplus policy/audit history just to discover that it exceeds its cap.
    rows=conn.execute(
        "SELECT CASE WHEN typeof(id)='text' AND length(CAST(id AS BLOB))=64"
        " THEN CAST(id AS BLOB) END AS id,"
        " CASE WHEN typeof(payload)='text' AND length(CAST(payload AS BLOB)) BETWEEN 1 AND ?"
        " THEN CAST(payload AS BLOB) END AS payload,"
        " CASE WHEN typeof(audit_seq)='integer' THEN audit_seq END AS audit_seq"
        " FROM retention_policies ORDER BY audit_seq LIMIT ?",
        (MAX_POLICY_BYTES,MAX_POLICIES+1)).fetchall()
    audits=conn.execute(
        "SELECT seq,"
        " CASE WHEN typeof(actor)='text' AND length(CAST(actor AS BLOB)) BETWEEN 1 AND 64"
        " THEN CAST(actor AS BLOB) END AS actor,"
        " CASE WHEN typeof(object_id)='text' AND length(CAST(object_id AS BLOB))=64"
        " THEN CAST(object_id AS BLOB) END AS object_id"
        " FROM audit WHERE action=? AND outcome='ok' ORDER BY seq LIMIT ?",
        (EVENT,MAX_POLICIES+1)).fetchall()
    if len(rows)!=len(audits) or len(rows)>MAX_POLICIES:
        _fail("retention policy inventory differs from audit")
    previous=None
    result=[]
    for row,ev in zip(rows,audits):
        ident=_policy_identifier(row["id"],digest=True)
        actor=_policy_identifier(ev["actor"])
        object_id=_policy_identifier(ev["object_id"],digest=True)
        doc=_policy_record(row["payload"])
        try:
            spec={k:doc[k] for k in ("expired_session_grace_days","failure_retention_days",
                    "synthetic_fhir_retention_days","hold_all","synthetic_holds","rationale")}
            if (doc!=_material(spec,actor,previous) or
                    buyer_plan._digest(doc)!=ident or ev["seq"]!=row["audit_seq"] or
                    object_id!=ident):
                _fail("retention policy history integrity mismatch")
        except (ValueError,TypeError,KeyError,RecursionError) as exc:
            raise access.AccessDenied("retention policy history integrity mismatch") from exc
        result.append({"id":ident,"policy":doc})
        previous=ident
    return result


def approve(directory,actor,spec,previous,*,confirmed=False):
    if confirmed is not True:
        _fail("explicit governance approval required")
    with access.db(directory) as conn:
        _admin(conn,actor)
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        history=_policies(conn)
        actual=history[-1]["id"] if history else None
        if (previous or None)!=actual or len(history)>=MAX_POLICIES:
            _fail("retention policy changed or limit reached")
        doc=_material(spec,actor["user_id"],actual)
        for ident in doc["synthetic_holds"]:
            if not conn.execute("SELECT 1 FROM synthetic_fhir_reports WHERE id=?",(ident,)).fetchone():
                _fail("hold must name an existing synthetic rehearsal")
        encoded=buyer_plan._canonical(doc)
        if len(encoded)>MAX_POLICY_BYTES:
            _fail("retention policy exceeds storage limit")
        ident=buyer_plan._digest(doc)
        access._audit(conn,actor["user_id"],EVENT,ident)
        seq=conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO retention_policies VALUES(?,?,?)",
            (ident,encoded.decode("utf-8"),seq))
        return ident


def _protected_replay_inventory(conn):
    from . import oversight_institution_inventory as protected_replay
    try:
        return protected_replay.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("protected research metadata integrity failure; refuse maintenance") from exc


def _protected_audit_inventory(conn):
    from . import oversight_native_audit_inventory as protected_audit
    try:
        return protected_audit.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("protected audit study integrity failure; refuse maintenance") from exc


def _protected_source_inventory(conn):
    from . import oversight_native_source
    try:
        return oversight_native_source.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("protected source metadata integrity failure; refuse maintenance") from exc


def _registration_inventory(conn):
    from . import oversight_native_study_lock
    try:
        return oversight_native_study_lock.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("native prospective registration integrity failure; refuse maintenance") from exc


def _committee_release_inventory(conn):
    from . import oversight_committee_release
    try:
        return oversight_committee_release.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("committee release integrity failure; refuse maintenance") from exc


def _federation_lock_inventory(conn):
    from . import oversight_native_federation_lock
    try:
        return oversight_native_federation_lock.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("native federation lock integrity failure; refuse maintenance") from exc


def _custody_review_inventory(conn):
    from . import oversight_native_custody_registry
    try:
        return oversight_native_custody_registry.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("native custody review integrity failure; refuse maintenance") from exc


def view(directory,actor):
    with access.db(directory) as conn:
        _admin(conn,actor)
        _schema(conn)
        if not conn.in_transaction:
            conn.execute("BEGIN")
        _admin(conn,actor)
        history=_policies(conn)
        inventory=_protected_replay_inventory(conn)["payload"]
        audit_inventory=_protected_audit_inventory(conn)["payload"]
        source_inventory=_protected_source_inventory(conn)["payload"]
        registration=_registration_inventory(conn)["payload"]
        releases=_committee_release_inventory(conn)["payload"]
        federations=_federation_lock_inventory(conn)["payload"]
        custody=_custody_review_inventory(conn)["payload"]
        hold_counts=custody.get("hold_inventory",{}).get("payload",{})
        return {"current":history[-1] if history else None,"history":history,
            "protected_custody_review_metadata":{"registration_count":custody["registration_count"],
                "report_count":custody["report_count"],"withdrawal_count":custody["withdrawal_count"],
                "eligible_for_automated_deletion":0,"external_source_packages_included":False},
            "protected_custody_hold_metadata":{"event_count":hold_counts.get("event_count",0),
                "active_hold_count":hold_counts.get("active_hold_count",0),
                "eligible_for_automated_deletion":0},
            "protected_federation_lock_metadata":{"registration_count":federations["registration_count"],
                "consumed_count":federations["consumed_count"],"eligible_for_automated_deletion":0},
            "protected_committee_release_metadata":{"release_count":releases["release_count"],
                "retraction_count":releases["retraction_count"],"eligible_for_automated_deletion":0},
            "protected_registration_metadata":{"registration_count":registration["registration_count"],
                "eligible_for_automated_deletion":0,"portable_locks_included":False},
            "protected_source_metadata":{"study_count":source_inventory["study_count"],
                "first_delivery_count":source_inventory["first_delivery_count"],"eligible_for_automated_deletion":0,
                "external_source_bytes_checked":False},
            "protected_audit_metadata":{"study_count":audit_inventory["study_count"],
                "event_count":audit_inventory["event_count"],"eligible_for_automated_deletion":0,
                "external_source_cases_included":False},
            "protected_replay_metadata":{"association_count":inventory["association_count"],
                "event_count":inventory["event_count"],"eligible_for_automated_deletion":0,
                "external_source_packages_included":False},
            "synthetic_reports":[{"id":r["id"],"plan_id":r["plan_id"]} for r in conn.execute(
                "SELECT id,plan_id FROM synthetic_fhir_reports ORDER BY id")],
            "limitations":LIMITATIONS[:]}


def _protected(conn):
    refs=set()
    rows=conn.execute("SELECT id,payload FROM committee_snapshots").fetchall()
    frozen={r[0] for r in conn.execute("SELECT object_id FROM audit WHERE action='committee-snapshot-frozen' AND outcome='ok'")}
    if {r["id"] for r in rows}!=frozen:
        _fail("committee snapshot inventory differs from audit; refuse deletion")
    for row in rows:
        payload=json.loads(row["payload"])
        if buyer_plan._digest(payload)!=row["id"]:
            _fail("committee snapshot integrity mismatch; refuse deletion")
        for item in payload.get("lifecycle_inventory",{}).get("synthetic_fhir_assessments",[]):
            refs.add(manual._identifier(item["id"],digest=True))
    # Exported evidence may have circulated outside the workspace. Do not
    # silently erase the local original, even without a committee snapshot.
    refs.update(r[0] for r in conn.execute("SELECT object_id FROM audit WHERE action='synthetic-fhir-evidence-exported' AND outcome='ok'"))
    from . import unified_assessment
    refs.update(unified_assessment.protected_fhir(conn))
    return refs


def _preview(directory,conn,as_of):
    fhir._check_inventory(conn)
    history=_policies(conn)
    if not history:
        _fail("approve a retention policy before maintenance")
    current=history[-1]
    policy=current["policy"]
    if type(as_of) is not int or as_of<0 or as_of>int(time.time()) or int(time.time())-as_of>86400:
        _fail("preview timestamp must be within the preceding 24 hours")
    sessions=[]; failures=[]; eligible=[]; protected=[]; held=[]
    if not policy["hold_all"]:
        sessions=[r[0] for r in conn.execute("SELECT digest FROM sessions WHERE expires<=? ORDER BY digest",
            (as_of-policy["expired_session_grace_days"]*86400,))]
        failures=[list(r) for r in conn.execute("SELECT rowid,user_key,at FROM failures WHERE at<? ORDER BY rowid",
            (as_of-max(access.WINDOW_SECONDS,policy["failure_retention_days"]*86400),))]
    refs=_protected(conn)
    replay_inventory=_protected_replay_inventory(conn)
    audit_inventory=_protected_audit_inventory(conn)
    source_inventory=_protected_source_inventory(conn)
    registration=_registration_inventory(conn)
    releases=_committee_release_inventory(conn)
    federations=_federation_lock_inventory(conn)
    custody=_custody_review_inventory(conn)
    for row in fhir._rows(conn):
        doc=fhir._read(directory,conn,row)
        at=conn.execute("SELECT at FROM audit WHERE seq=?",(row["audit_seq"],)).fetchone()[0]
        ident=row["id"]
        if policy["hold_all"] or ident in policy["synthetic_holds"]:
            held.append(ident)
        elif ident in refs:
            protected.append(ident)
        elif policy["synthetic_fhir_retention_days"] is not None and at<=as_of-policy["synthetic_fhir_retention_days"]*86400:
            eligible.append({"id":ident,"plan_id":row["plan_id"],"report_digest":doc["package"]["report"]["digest"]})
    material={"schema":"retention-maintenance-preview/1","as_of":as_of,"policy_id":current["id"],
        "expired_sessions":len(sessions),"obsolete_login_failures":len(failures),
        "authentication_inventory_digest":buyer_plan._digest([sessions,failures]),
        "synthetic_rehearsals_to_delete":eligible,"protected_rehearsals":protected,
        "protected_custody_review_inventory_sha256":custody["sha256"],
        "protected_custody_review_registrations_retained":custody["payload"]["registration_count"],
        "protected_custody_review_reports_retained":custody["payload"]["report_count"],
        "protected_custody_review_withdrawals_retained":custody["payload"]["withdrawal_count"],
        "protected_custody_hold_events_retained":custody["payload"].get("hold_inventory",{}).get("payload",{}).get("event_count",0),
        "protected_federation_lock_inventory_sha256":federations["sha256"],
        "protected_federation_locks_retained":federations["payload"]["registration_count"],
        "protected_committee_release_inventory_sha256":releases["sha256"],
        "protected_committee_releases_retained":releases["payload"]["release_count"],
        "protected_registration_inventory_sha256":registration["sha256"],
        "protected_registrations_retained":registration["payload"]["registration_count"],
        "protected_source_inventory_sha256":source_inventory["sha256"],
        "protected_source_studies_retained":source_inventory["payload"]["study_count"],
        "protected_audit_inventory_sha256":audit_inventory["sha256"],
        "protected_audit_studies_retained":audit_inventory["payload"]["study_count"],
        "protected_replay_inventory_sha256":replay_inventory["sha256"],
        "protected_replay_associations_retained":replay_inventory["payload"]["association_count"],
        "held_rehearsals":held,"hold_all":policy["hold_all"],"limitations":LIMITATIONS[:]}
    return {**material,"digest":buyer_plan._digest(material)},sessions,failures


def _maintenance_protected_checkpoint(conn):
    """Reuse the canonical native verifier; never infer clinical authority."""
    from . import oversight_native_inventory_checkpoint as native
    try:
        return native.inspect_connection(conn)
    except ValueError as exc:
        raise access.AccessDenied("protected metadata integrity failure; refuse maintenance") from exc


def _maintenance_state(directory,conn):
    """Capture validated evidence that maintenance is not permitted to change.

    The native checkpoint binds protected ledgers. Committee/export/unified
    FHIR references, complete policy history and every retained synthetic
    report are separately checked because they are not all native ledgers.
    """
    refs=_protected(conn)
    history=_policies(conn)
    reports={}
    for row in fhir._rows(conn):
        fhir._read(directory,conn,row)
        reports[row["id"]]=buyer_plan._digest([row["id"],row["plan_id"],
                                               row["payload"].decode("utf-8"),row["audit_seq"]])
    return {"native":_maintenance_protected_checkpoint(conn),
            "references":refs,"policies":history,"reports":reports,
            "tombstones":{row[0]:row for row in _tombstone_rows(conn)}}


def _verify_maintenance_state(directory,conn,before,deleted):
    after=_maintenance_state(directory,conn)
    expected_reports={key:value for key,value in before["reports"].items()
                      if key not in deleted}
    expected_tombstones={**before["tombstones"],**deleted}
    if (after["native"]!=before["native"]
            or after["references"]!=before["references"]
            or after["policies"]!=before["policies"]
            or after["reports"]!=expected_reports
            or after["tombstones"]!=expected_tombstones):
        _fail("protected evidence changed during maintenance; transaction refused")


def _offline(directory,services_stopped):
    if services_stopped is not True:
        _fail("explicit confirmation that all services, workers and CLI writers are stopped required")
    root=buyer._root(directory)
    backup._inventory(root)
    backup._sqlite_check(root)


def preview(directory,*,services_stopped=False,as_of=None):
    _offline(directory,services_stopped)
    with access.db(directory) as conn:
        _schema(conn)
        if not conn.in_transaction:
            conn.execute("BEGIN")
        return _preview(directory,conn,int(time.time()) if as_of is None else as_of)[0]


def _maintenance_expected_writes(conn,sessions,failures,synthetic_count):
    """Count only explicitly approved writes and native session cascades.

    SQLite total_changes includes trigger writes and foreign-key cascades.
    No extra writes (including otherwise invisible trigger side effects)
    are expected in this maintenance transaction. Do not fetch bearer or
    account data: only the count of cascading federated-session records.
    """
    cascades=0
    for digest in sessions:
        cascades+=conn.execute(
            "SELECT count(*) FROM federated_sessions WHERE digest=?",(digest,)).fetchone()[0]
    # One row per session/failure; each synthetic deletion appends an
    # audit row, inserts a tombstone and removes the rehearsal. One
    # final maintenance audit entry is also required, even for a no-op.
    return len(sessions)+cascades+len(failures)+3*synthetic_count+1


def _maintenance_audit(conn,action,object_id):
    """Require the intended audit entry, not merely a successful INSERT call."""
    previous=conn.execute("SELECT coalesce(max(seq),0) FROM audit").fetchone()[0]
    access._audit(conn,"local-admin",action,object_id)
    row=conn.execute("SELECT seq,actor,action,object_id,outcome FROM audit"
                     " WHERE seq=last_insert_rowid()").fetchone()
    if (row is None or row["seq"]<=previous
            or tuple(row)[1:]!=("local-admin",action,object_id,"ok")):
        _fail("maintenance audit append differs from approved operation")
    return row["seq"]


def apply(directory,as_of,approved_digest,*,services_stopped=False,confirmed=False):
    if confirmed is not True:
        _fail("explicit deletion approval required")
    _offline(directory,services_stopped)
    manual._identifier(approved_digest,digest=True)
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        doc,sessions,failures=_preview(directory,conn,as_of)
        if doc["digest"]!=approved_digest:
            _fail("maintenance inventory or policy changed; create a new preview")
        before=_maintenance_state(directory,conn)
        conn.execute("PRAGMA secure_delete=ON")
        expected_writes=_maintenance_expected_writes(
            conn,sessions,failures,len(doc["synthetic_rehearsals_to_delete"]))
        initial_changes=conn.total_changes
        for digest in sessions:
            if conn.execute("DELETE FROM sessions WHERE digest=?",(digest,)).rowcount!=1:
                _fail("expired session changed during maintenance")
        for rowid,_,_ in failures:
            if conn.execute("DELETE FROM failures WHERE rowid=?",(rowid,)).rowcount!=1:
                _fail("obsolete login failure changed during maintenance")
        deleted={}
        for row in doc["synthetic_rehearsals_to_delete"]:
            ident=row["id"]
            seq=_maintenance_audit(conn,"synthetic-fhir-retention-deleted",ident)
            record=(ident,doc["policy_id"],row["plan_id"],row["report_digest"],
                    int(time.time()),seq)
            conn.execute("INSERT INTO synthetic_fhir_retention_tombstones VALUES(?,?,?,?,?,?)",record)
            deleted[ident]=record
            if conn.execute("DELETE FROM synthetic_fhir_reports WHERE id=?",(ident,)).rowcount!=1:
                _fail("synthetic record changed during maintenance")
        fhir._check_inventory(conn)
        _maintenance_audit(conn,"retention-maintenance-applied",doc["digest"])
        _verify_maintenance_state(directory,conn,before,deleted)
        if conn.total_changes-initial_changes!=expected_writes:
            _fail("unexpected database writes during maintenance; transaction refused")
        return {"status":"maintenance_applied","preview_digest":doc["digest"],
            "expired_sessions_removed":len(sessions),"obsolete_login_failures_removed":len(failures),
            "synthetic_rehearsals_removed":[r["id"] for r in doc["synthetic_rehearsals_to_delete"]],
            "limitations":LIMITATIONS[:]}


def _tombstone_rows(conn):
    """Validate retained deletion provenance against the native v1 audit.

    Historical audit events identify the deleted record, not its complete
    former contents. Consequently the plan/report digests are validated
    as identifiers, not independently authenticated historical bytes.
    New maintenance compares exact before/after rows in its transaction.
    """
    action="synthetic-fhir-retention-deleted"
    table="synthetic_fhir_retention_tombstones"
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
        if conn.execute("SELECT 1 FROM audit WHERE action=? AND outcome='ok' LIMIT 1",(action,)).fetchone():
            _fail("synthetic deletion ledger missing")
        return []

    # Bound each projected field at SQL ingress without introducing a new
    # lifetime limit on historical deletions. Legacy history can outlive
    # many rotations of the bounded live synthetic assessment roster.
    fields=("id","policy_id","plan_id","report_digest")
    projection=",".join(
        "CASE WHEN typeof("+name+")='text' AND length(CAST("+name+" AS BLOB))=64"
        " THEN CAST("+name+" AS BLOB) END AS "+name for name in fields)
    rows=conn.execute(
        "SELECT "+projection+","
        " CASE WHEN typeof(deleted_at)='integer' THEN deleted_at END AS deleted_at,"
        " CASE WHEN typeof(audit_seq)='integer' THEN audit_seq END AS audit_seq"
        " FROM synthetic_fhir_retention_tombstones ORDER BY id").fetchall()
    events=conn.execute(
        "SELECT seq,actor='local-admin' AS local_actor,"
        " CASE WHEN typeof(object_id)='text' AND length(CAST(object_id AS BLOB))=64"
        " THEN CAST(object_id AS BLOB) END AS object_id"
        " FROM audit WHERE action=? AND outcome='ok' ORDER BY seq",(action,)).fetchall()
    if len(rows)!=len(events):
        _fail("synthetic deletion ledger integrity mismatch")
    if not rows:
        return []
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='retention_policies'").fetchone():
        _fail("synthetic deletion policy history missing")
    policies=_policies(conn)
    policy_seq=[r[0] for r in conn.execute("SELECT audit_seq FROM retention_policies ORDER BY audit_seq")]
    if len(policies)!=len(policy_seq) or any(type(seq) is not int or seq<=0 for seq in policy_seq):
        _fail("synthetic deletion policy history invalid")
    by_seq={}
    seen=set()
    for ev in events:
        ident=_policy_identifier(ev["object_id"],digest=True)
        if ev["local_actor"]!=1 or ev["seq"] in by_seq or ident in seen:
            _fail("synthetic deletion ledger integrity mismatch")
        by_seq[ev["seq"]]=ident
        seen.add(ident)

    result=[]
    matched=set()
    for row in rows:
        ident,policy_id,plan_id,report_digest=(
            _policy_identifier(row[k],digest=True) for k in fields)
        at,seq=row["deleted_at"],row["audit_seq"]
        if (type(at) is not int or at<0 or type(seq) is not int
                or seq<=0 or by_seq.get(seq)!=ident or seq in matched):
            _fail("synthetic deletion ledger integrity mismatch")
        matched.add(seq)
        # Policy authority is evaluated at the deletion event, not at the
        # present day. Later hold or policy amendments remain independent.
        index=bisect_left(policy_seq,seq)-1
        if index<0 or policies[index]["id"]!=policy_id:
            _fail("synthetic deletion policy does not match historical approval")
        policy=policies[index]["policy"]
        if (policy["hold_all"] or ident in policy["synthetic_holds"]
                or policy["synthetic_fhir_retention_days"] is None):
            _fail("synthetic deletion was not permitted by historical policy")
        originals=conn.execute(
            "SELECT seq FROM audit WHERE action=? AND outcome='ok' AND object_id=? LIMIT 2",
            (fhir.EVENT,ident)).fetchall()
        if len(originals)!=1 or originals[0]["seq"]>=seq:
            _fail("synthetic deletion lacks a preceding original assessment")
        result.append((ident,policy_id,plan_id,report_digest,at,seq))
    return result


def tombstones(conn):
    """Restricted metadata preserves explicit deletion history, not raw evidence."""
    return [{"id":row[0],"plan_id":row[2],"report_digest":row[3],
             "state":"deleted_under_retention_policy","synthetic":True,"decision_grade":False}
            for row in _tombstone_rows(conn)]
