"""Native authorization and immutable delivery receipts for source-bound studies.

Only the original protected audit packet decides whether a reviewer can
receive a source. The root is institution-configured; no request supplies
a filesystem path, native record ID, projection hash or reviewer ID.
Content stays in separately approved external custody. The native database
stores the frozen roster and bounded first-delivery receipts, not source
text. A successful delivery is evidence of server-side byte verification
and release to a native account, not proof of reading or clinical truth.
"""
import sqlite3

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_source_projection as projection
from . import oversight_study_ledger as ledger

MODE = "native_verified_projection"
ROSTER_TABLE = "protected_native_source_rosters"
DELIVERY_TABLE = "protected_native_source_deliveries"
ROSTER_ACTION = "protected-native-source-bound"
DELIVERY_ACTION = "protected-native-source-delivered"
REOPEN_ACTION = "protected-native-source-reopened"
SCHEMA = "protected-native-source-delivery/1"
INVENTORY_SCHEMA = "protected-native-source-inventory/1"
MAX_RECEIPTS = projection.MAX_FRAME * 3 * 24


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_native_source_rosters(
        study TEXT PRIMARY KEY REFERENCES protected_native_audit_studies(id),
        digest TEXT NOT NULL, payload BLOB NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_native_source_deliveries(
        study TEXT NOT NULL REFERENCES protected_native_source_rosters(study),
        reviewer TEXT NOT NULL REFERENCES users(id), unit TEXT NOT NULL,
        digest TEXT NOT NULL UNIQUE, payload BLOB NOT NULL,
        PRIMARY KEY(study,reviewer,unit),
        FOREIGN KEY(study,reviewer) REFERENCES protected_native_audit_reviewers(study,reviewer))""")


def _has_tables(conn):
    names = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?)",
        (ROSTER_TABLE,DELIVERY_TABLE))}
    audit._require(not names or names == {ROSTER_TABLE,DELIVERY_TABLE},
                   "partial protected native source inventory")
    return bool(names)


def bind(conn, study, actor, plan, expected_plan, roster, expected_roster):
    """Called only during native study creation, in its existing transaction."""
    projection.verify(plan,expected_plan,roster,expected_roster)
    _schema(conn)
    conn.execute("INSERT INTO protected_native_source_rosters VALUES(?,?,?)",
                 (study,expected_roster,audit._canonical(roster)))
    access._audit(conn,actor["user_id"],ROSTER_ACTION,study)


def roster_for(conn, row, state, binding):
    """Reconstruct exact native source mode; missing metadata fails closed."""
    mode = binding["payload"].get("source_delivery_mode","external_governed")
    audit._require(mode in ("external_governed",MODE), "unknown protected source delivery mode")
    raw = None
    if _has_tables(conn):
        raw = conn.execute("SELECT digest,payload FROM protected_native_source_rosters WHERE study=?",
                           (row["id"],)).fetchone()
    logs = conn.execute("SELECT actor FROM audit WHERE action=? AND object_id=? AND outcome='ok' "
                        "ORDER BY seq LIMIT 2",(ROSTER_ACTION,row["id"])).fetchall()
    if mode == "external_governed":
        audit._require(raw is None and not logs,"unexpected native source roster for external study")
        return None
    audit._require(raw is not None and len(logs)==1 and logs[0]["actor"]==row["owner"],
                   "native source roster missing or inconsistent with access audit")
    expected = binding["payload"]["source_delivery_basis_sha256"]
    audit._require(raw["digest"]==expected and isinstance(raw["payload"],bytes)
                   and len(raw["payload"])<=2*1024*1024,"native source roster index mismatch")
    roster = ledger._load(raw["payload"])
    return projection.verify(state.plan,row["plan_sha256"],roster,expected)


def _receipt(study, reviewer, unit, source, digest, packet):
    return audit._seal(SCHEMA,{
        "native_study_id":audit._digest(study),"reviewer_id":audit._token(reviewer),
        "unit_id":audit._token(unit),"source_sha256":audit._digest(source),
        "projection_sha256":audit._digest(digest),"packet_sha256":audit._digest(packet),
        "server_verified_source_bytes":True,"clinical_review_observed":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def _check_delivery(conn, item, row, indexed):
    unit, reviewer = item["unit"],item["reviewer"]
    audit._require(unit in indexed,"source delivery outside frozen roster")
    raw=item["payload"]
    audit._require(isinstance(raw,bytes) and len(raw)<=4096,"invalid source receipt bytes")
    receipt=ledger._load(raw)
    p=audit._open(receipt,SCHEMA,item["digest"])
    expected=_receipt(row["id"],reviewer,unit,indexed[unit]["source_sha256"],
                      indexed[unit]["projection_sha256"],p["packet_sha256"])
    audit._require(receipt==expected,"source delivery receipt differs from index")
    logs=conn.execute("SELECT actor FROM audit WHERE action=? AND object_id=? AND outcome='ok' "
                      "ORDER BY seq LIMIT 2",(DELIVERY_ACTION,item["digest"])).fetchall()
    audit._require(len(logs)==1 and logs[0]["actor"]==reviewer,
                   "source delivery receipt differs from native access audit")
    return receipt


def require_delivered(conn,row,state,binding,reviewer,rows):
    """All source-bound verdicts require an exact earlier verified release."""
    indexed=roster_for(conn,row,state,binding)
    if indexed is None:
        return
    for verdict in rows:
        item=conn.execute("SELECT * FROM protected_native_source_deliveries "
                          "WHERE study=? AND reviewer=? AND unit=?",
                          (row["id"],reviewer,verdict["unit_id"])).fetchone()
        audit._require(item is not None,"verified source delivery required before verdict submission")
        receipt=_check_delivery(conn,item,row,indexed)
        audit._require(receipt["payload"]["source_sha256"]==verdict["source_sha256"],
                       "source delivery differs from submitted source")


def reviewer_mode(directory,actor,identifier):
    """Return only the current assigned study's source delivery mode."""
    from . import oversight_native_audit as native
    with access.db(directory) as conn:
        native._schema(conn)
        conn.execute("BEGIN")
        row=native._row(conn,identifier)
        native._assigned(conn,actor,row)
        binding,state,_=native._load(conn,row)
        return MODE if roster_for(conn,row,state,binding) is not None else "external_governed"


def release(directory,actor,identifier,expected_packet,unit,root):
    """Verify and deliver one currently assigned source, with native audit.

    The caller must pass the trusted root configured by the server.
    This is called after native session, origin and CSRF checks. All
    content is returned only after the native transaction commits.
    Repeated opens are audited; first receipt remains immutable.
    """
    from . import oversight_native_audit as native
    audit._require(root is not None,"private source delivery is not configured")
    unit=audit._token(unit)
    expected_packet=audit._digest(expected_packet)
    with access.db(directory) as conn:
        native._schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row=native._row(conn,identifier)
        native._assigned(conn,actor,row)
        binding,state,_=native._load(conn,row)
        indexed=roster_for(conn,row,state,binding)
        audit._require(indexed is not None,"study uses external governed source delivery")
        packet=state.packet(actor["user_id"])
        audit._require(packet["sha256"]==expected_packet,"stale source assignment packet")
        assigned={r["unit_id"]:r for r in packet["payload"]["assignments"]}
        audit._require(unit in assigned and unit in indexed and
                       assigned[unit]["source_sha256"]==indexed[unit]["source_sha256"],
                       "source is outside current own assignment")
        digest=indexed[unit]["projection_sha256"]
        value=projection.load(directory,root,digest)
        previous=conn.execute("SELECT * FROM protected_native_source_deliveries "
                              "WHERE study=? AND reviewer=? AND unit=?",
                              (identifier,actor["user_id"],unit)).fetchone()
        if previous is None:
            receipt=_receipt(identifier,actor["user_id"],unit,indexed[unit]["source_sha256"],
                             digest,expected_packet)
            conn.execute("INSERT INTO protected_native_source_deliveries VALUES(?,?,?,?,?)",
                         (identifier,actor["user_id"],unit,receipt["sha256"],audit._canonical(receipt)))
            access._audit(conn,actor["user_id"],DELIVERY_ACTION,receipt["sha256"])
        else:
            _check_delivery(conn,previous,row,indexed)
            access._audit(conn,actor["user_id"],REOPEN_ACTION,previous["digest"])
        result={"unit_id":unit,"source_sha256":indexed[unit]["source_sha256"],
                "case_as_shown":value["case_as_shown"],"candidate_response":value["candidate_response"]}
    return result


def inspect_connection(conn):
    """Read-only roster, receipt and historical submission reconciliation.

    Does not open external sources. Every source-bound submitted reference
    must have a matching receipt. Checks first-delivery audit order and
    native account assignment, but does not authenticate past actors to
    an external verifier or prove the content was actually read.
    """
    from . import oversight_native_audit as native
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        has_tables=_has_tables(conn)
        studies=conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='protected_native_audit_studies'").fetchone()
        rows=[] if not studies else conn.execute(
            "SELECT * FROM protected_native_audit_studies ORDER BY id LIMIT ?",(native.MAX_STUDIES+1,)).fetchall()
        audit._require(len(rows)<=native.MAX_STUDIES,"source study inventory limit")
        logs=conn.execute("SELECT object_id FROM audit WHERE action=? AND outcome='ok' ORDER BY seq LIMIT ?",
                          (ROSTER_ACTION,native.MAX_STUDIES+1)).fetchall()
        delivery_logs=conn.execute("SELECT seq,object_id FROM audit WHERE action=? AND outcome='ok' ORDER BY seq LIMIT ?",
                                   (DELIVERY_ACTION,MAX_RECEIPTS+1)).fetchall()
        audit._require(len(logs)<=native.MAX_STUDIES and len(delivery_logs)<=MAX_RECEIPTS,
                       "native source access inventory limit")
        delivery_sequences={item["object_id"]:item["seq"] for item in delivery_logs}
        audit._require(len(delivery_sequences)==len(delivery_logs),"duplicate delivery access audit")
        roster_ids=set()
        receipts=set()
        heads=[]
        for row in rows:
            binding,state,events=native._load(conn,row)
            indexed=roster_for(conn,row,state,binding)
            if indexed is None:
                continue
            roster_ids.add(row["id"])
            items=conn.execute("SELECT * FROM protected_native_source_deliveries WHERE study=? "
                               "ORDER BY reviewer,unit LIMIT ?",(3*len(indexed)+1,row["id"])).fetchall()
            audit._require(len(items)<=3*len(indexed),"source delivery study limit")
            roster={r["reviewer_id"] for r in binding["payload"]["reviewer_roster"]}
            delivered=set()
            for item in items:
                audit._require(item["reviewer"] in roster,"delivery to nonassigned reviewer")
                receipt=_check_delivery(conn,item,row,indexed)
                key=(item["reviewer"],item["unit"])
                audit._require(key not in delivered and item["digest"] not in receipts,
                               "duplicate native source delivery")
                delivered.add(key)
                receipts.add(item["digest"])
            # Match the first delivery to the actual interval between
            # canonical native mutation audit records. A receipt added
            # after a verdict cannot retroactively establish delivery,
            # even if its packet digest happens to be historical.
            actions=tuple(native.AUDIT_PREFIX+k for k in native.KINDS)
            marks=",".join("?" for _ in actions)
            event_sequences=[r[0] for r in conn.execute(
                "SELECT seq FROM audit WHERE object_id=? AND outcome='ok' AND action IN ("+
                marks+") ORDER BY seq",(row["id"],*actions))]
            audit._require(len(event_sequences)==len(events),"native study mutation sequence mismatch")
            matched=set()
            pending={}
            for item in items:
                key=(item["reviewer"],item["unit"])
                audit._require(item["digest"] in delivery_sequences,"delivery access audit missing")
                pending[key]=(ledger._load(item["payload"])["payload"]["packet_sha256"],
                              delivery_sequences[item["digest"]])
            def match_interval(state, lower, upper):
                if state.phase!="review":
                    return
                active={}
                for key,(digest,seq) in pending.items():
                    if lower < seq and (upper is None or seq < upper):
                        active.setdefault(key[0],[]).append((key,digest))
                for reviewer,claims in active.items():
                    packet=state.packet(reviewer)
                    assigned={u["unit_id"] for u in packet["payload"]["assignments"]}
                    for key,digest in claims:
                        audit._require(key[1] in assigned and digest==packet["sha256"],
                                       "source receipt does not bind the historical own packet at release")
                        matched.add(key)
            replay=ledger._State()
            for i,event in enumerate(events):
                if i:
                    match_interval(replay,event_sequences[i-1],event_sequences[i])
                if event["payload"]["kind"]=="reviews":
                    for verdict in event["payload"]["payload"]["rows"]:
                        key=(verdict["reviewer_id"],verdict["unit_id"])
                        audit._require(key in matched,"native source receipt missing before historical reference")
                replay.apply(event)
            match_interval(replay,event_sequences[-1],None)
            audit._require(matched==delivered,"source receipt outside the historical assigned review interval")
            heads.append({"study_sha256":row["id"],"roster_sha256":binding["payload"]["source_delivery_basis_sha256"],
                          "first_delivery_count":len(items),
                          "delivery_inventory_sha256":audit._hash("protected-native-source-delivery-index/1",
                                                               sorted(i["digest"] for i in items))})
        audit._require(roster_ids=={r[0] for r in logs} and len(roster_ids)==len(logs)
                       and receipts==set(delivery_sequences) and len(receipts)==len(delivery_logs),
                       "native source roster or receipt inventory differs from audit")
        if has_tables:
            audit._require(len(roster_ids)==conn.execute("SELECT count(*) FROM "+ROSTER_TABLE).fetchone()[0]
                           and len(receipts)==conn.execute("SELECT count(*) FROM "+DELIVERY_TABLE).fetchone()[0],
                           "orphan or missing protected source records")
            for table in (ROSTER_TABLE,DELIVERY_TABLE):
                audit._require(not conn.execute("PRAGMA foreign_key_check("+table+")").fetchone(),
                               "protected native source foreign-key failure")
        return audit._seal(INVENTORY_SCHEMA,{"source_bound_studies":heads,
            "study_count":len(heads),"first_delivery_count":len(receipts),
            "eligible_for_automated_deletion":0,"external_source_bytes_checked":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    except (sqlite3.Error,TypeError,KeyError,AttributeError,IndexError) as exc:
        raise audit.AuditError("native source inventory unavailable") from exc
    finally:
        conn.row_factory=previous


def check_checkpoint(conn, previous, expected_previous):
    """Verify exact native delivery metadata against an independent pin."""
    audit._open(previous,INVENTORY_SCHEMA,expected_previous)
    current=inspect_connection(conn)
    audit._require(audit._canonical(current)==audit._canonical(previous),
                   "native source metadata differs from independently retained checkpoint")
    return current
