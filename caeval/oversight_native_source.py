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


def verify_timeline(study, expected_head, indexed, reviewers, events, mutations, deliveries):
    """Replay the original ledger and exact ordered source-release receipts.

    This is the single chronology checker used by native inventory and
    portable evidence replay. Mutation and release audit sequences are
    supplied by the native access database or independently pinned
    portable package. They are integrity commitments, not trusted
    timestamps or historical signatures. No source bytes are opened.
    """
    from . import oversight_native_audit as native
    study=audit._digest(study)
    expected_head=audit._digest(expected_head)
    audit._require(isinstance(indexed,dict) and 1<=len(indexed)<=projection.MAX_FRAME,
                   "invalid protected source timeline roster")
    audit._require(isinstance(reviewers,set) and len(reviewers)==3,
                   "three distinct native reference reviewers required")
    for reviewer in reviewers:
        audit._token(reviewer)
    events=audit._array(events,ledger.MAX_EVENTS,1)
    mutations=audit._array(mutations,len(events),len(events))
    deliveries=audit._array(deliveries,3*len(indexed))
    used_sequences=set()
    last=0
    mutation_seqs=[]
    for event,item in zip(events,mutations):
        audit._fields(item,("audit_seq","event_sha256","actor_id","action"),
                      "invalid native mutation timeline row")
        seq=audit._integer(item["audit_seq"],1,2**63-1)
        audit._require(seq>last and seq not in used_sequences,
                       "native mutation audit sequence must increase")
        last=seq
        used_sequences.add(seq)
        body=event["payload"]
        audit._require(item["event_sha256"]==event["sha256"]
                       and item["actor_id"]==body["actor_id"]
                       and item["action"]==native.AUDIT_PREFIX+body["kind"],
                       "native mutation timeline differs from canonical ledger")
        mutation_seqs.append(seq)
    pending=[]
    all_keys=set()
    all_digests=set()
    last=0
    for item in deliveries:
        audit._fields(item,("audit_seq","receipt"),"invalid source timeline delivery row")
        seq=audit._integer(item["audit_seq"],1,2**63-1)
        audit._require(seq>last and seq not in used_sequences,
                       "source delivery audit sequence must be unique and increasing")
        last=seq
        used_sequences.add(seq)
        receipt=item["receipt"]
        p=audit._open(receipt,SCHEMA,receipt["sha256"])
        reviewer=audit._token(p["reviewer_id"])
        unit=audit._token(p["unit_id"])
        key=(reviewer,unit)
        audit._require(reviewer in reviewers and unit in indexed
                       and key not in all_keys and receipt["sha256"] not in all_digests,
                       "source delivery outside roster or duplicate first release")
        row=indexed[unit]
        expected=_receipt(study,reviewer,unit,row["source_sha256"],
                          row["projection_sha256"],p["packet_sha256"])
        audit._require(expected==receipt,"source timeline receipt differs from frozen roster")
        all_keys.add(key)
        all_digests.add(receipt["sha256"])
        pending.append((seq,key,p["packet_sha256"]))
    replay=ledger._State()
    delivered=set()
    submitted=set()
    cursor=0

    def before(sequence):
        nonlocal cursor
        packets={}
        while cursor<len(pending) and (sequence is None or pending[cursor][0]<sequence):
            _,key,digest=pending[cursor]
            reviewer,unit=key
            audit._require(replay.phase=="review","source receipt outside the historical assigned review interval")
            if reviewer not in packets:
                packet=replay.packet(reviewer)
                packets[reviewer]=(packet["sha256"],
                                   {u["unit_id"] for u in packet["payload"]["assignments"]})
            current,assigned=packets[reviewer]
            audit._require(unit in assigned and digest==current,
                           "source receipt does not bind the historical own packet at release")
            delivered.add(key)
            cursor+=1

    for event,seq in zip(events,mutation_seqs):
        before(seq)
        body=event["payload"]
        if body["kind"]=="reviews":
            for verdict in body["payload"]["rows"]:
                key=(verdict["reviewer_id"],verdict["unit_id"])
                audit._require(key in delivered,"native source receipt missing before historical reference")
                audit._require(key not in submitted,"duplicate native historical reference")
                submitted.add(key)
        replay.apply(event)
    before(None)
    audit._require(replay.head==expected_head and delivered==all_keys and cursor==len(pending),
                   "native source timeline differs from pinned ledger or delivery roster")
    audit._require(set(replay.spec["primary_reviewers"])|{replay.spec["adjudicator"]}==reviewers,
                   "native source timeline reviewer roster mismatch")
    frame={row["unit_id"]:row["source_sha256"] for row in replay.spec["frame"]}
    audit._require(frame=={key:row["source_sha256"] for key,row in indexed.items()},
                   "native source timeline frame mismatch")
    return {"first_delivery_count":len(delivered),
            "submitted_reference_count":len(submitted),
            "released_not_submitted_count":len(delivered-submitted),
            "delivery_inventory_sha256":audit._hash("protected-native-source-delivery-index/1",
                                                    sorted(all_digests)),
            "ledger_head_sha256":replay.head,
            "historical_account_authenticity_verified":False,
            "trusted_timestamp_verified":False,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False}


def _timeline_rows(conn,row,indexed,events,delivery_sequences=None):
    """Build the exact native mutation and first-release evidence rows."""
    from . import oversight_native_audit as native
    actions=tuple(native.AUDIT_PREFIX+k for k in native.KINDS)
    marks=",".join("?" for _ in actions)
    native_events=conn.execute(
        "SELECT seq,actor,action FROM audit WHERE object_id=? AND outcome='ok' AND action IN ("+
        marks+") ORDER BY seq LIMIT ?",(row["id"],*actions,ledger.MAX_EVENTS+1)).fetchall()
    audit._require(len(native_events)==len(events),"native study mutation sequence mismatch")
    mutations=[{"audit_seq":item["seq"],"event_sha256":event["sha256"],
                "actor_id":item["actor"],"action":item["action"]}
               for item,event in zip(native_events,events)]
    items=conn.execute("SELECT * FROM protected_native_source_deliveries WHERE study=? "
                       "ORDER BY reviewer,unit LIMIT ?",(row["id"],3*len(indexed)+1)).fetchall()
    audit._require(len(items)<=3*len(indexed),"source delivery study limit")
    deliveries=[]
    for item in items:
        receipt=_check_delivery(conn,item,row,indexed)
        if delivery_sequences is None:
            rows=conn.execute("SELECT seq FROM audit WHERE action=? AND object_id=? AND outcome='ok' "
                              "ORDER BY seq LIMIT 2",(DELIVERY_ACTION,item["digest"])).fetchall()
            audit._require(len(rows)==1,"source delivery audit sequence unavailable")
            seq=rows[0]["seq"]
        else:
            audit._require(item["digest"] in delivery_sequences,"delivery access audit missing")
            seq=delivery_sequences[item["digest"]]
        deliveries.append({"audit_seq":seq,"receipt":receipt})
    return mutations,sorted(deliveries,key=lambda x:x["audit_seq"])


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
            reviewers={r["reviewer_id"] for r in binding["payload"]["reviewer_roster"]}
            mutations,deliveries=_timeline_rows(conn,row,indexed,events,delivery_sequences)
            report=verify_timeline(row["id"],state.head,indexed,reviewers,events,mutations,deliveries)
            for item in deliveries:
                digest=item["receipt"]["sha256"]
                audit._require(digest not in receipts,"duplicate native source delivery")
                receipts.add(digest)
            heads.append({"study_sha256":row["id"],"roster_sha256":binding["payload"]["source_delivery_basis_sha256"],
                          "first_delivery_count":report["first_delivery_count"],
                          "delivery_inventory_sha256":report["delivery_inventory_sha256"]})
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
