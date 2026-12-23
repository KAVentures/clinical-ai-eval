"""Restricted, append-only post-review evidence holds for native federations.

A hold records an independently governed integrity concern, not a clinical
incident diagnosis or an assertion that a site key is compromised. It
suppresses current supplementary sharing and computation projections;
it does not alter the original signed study, deployment state, historical
committee snapshots or canonical clinical requirements.

Only a distinct administrator may dismiss an open concern as not
substantiated, with an explicit external investigation basis. Confirmed
or unresolved concerns remain held; use the existing terminal native
withdrawal for evidence that should no longer be relied upon. The
software does not independently investigate external evidence.
"""
import sqlite3

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_institution_store as store
from . import oversight_native_federation_lock as locks

EVENT="protected-native-custody-hold-event/1"
VIEW="protected-native-custody-hold-history/1"
INVENTORY="protected-native-custody-hold-inventory/1"
TABLE="protected_custody_hold_events"
ACTION="protected-custody-hold-event"
MAX_EVENTS=32
MAX_TOTAL=store.MAX_ASSOCIATIONS*MAX_EVENTS
MAX_BYTES=16384
REASONS=("suspected_key_compromise","source_integrity_concern",
         "source_unavailable","reviewer_independence_concern",
         "external_custody_uncertain","other_integrity_concern")
DISMISS_REASON="concern_not_substantiated"
ZERO=store.ZERO


def _exists(conn):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (TABLE,)).fetchone() is not None


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_custody_hold_events(
        association TEXT NOT NULL REFERENCES protected_replay_associations(digest),
        seq INTEGER NOT NULL CHECK(seq BETWEEN 1 AND 32),
        digest TEXT NOT NULL UNIQUE,
        actor TEXT NOT NULL REFERENCES users(id),
        payload TEXT NOT NULL, PRIMARY KEY(association,seq))""")


def _key(association,event):
    return audit._digest(association)+":"+audit._digest(event)


def _parse_key(value):
    audit._require(isinstance(value,str) and len(value)==129 and value[64]==":",
                   "invalid custody hold audit key")
    return audit._digest(value[:64]),audit._digest(value[65:])


def _logs(conn,association=None):
    if association is None:
        query="SELECT seq,actor,object_id FROM audit WHERE action=? AND outcome='ok' ORDER BY seq LIMIT ?"
        args=(ACTION,MAX_TOTAL+1)
        limit=MAX_TOTAL
    else:
        query=("SELECT seq,actor,object_id FROM audit WHERE action=? AND outcome='ok' "
               "AND substr(object_id,1,65)=? ORDER BY seq LIMIT ?")
        args=(ACTION,audit._digest(association)+":",MAX_EVENTS+1)
        limit=MAX_EVENTS
    rows=conn.execute(query,args).fetchall()
    audit._require(len(rows)<=limit,"custody hold audit limit exceeded")
    seen=set()
    out=[]
    for row in rows:
        key=_parse_key(row["object_id"])
        audit._require(key not in seen,"duplicate custody hold audit event")
        seen.add(key)
        audit._integer(row["seq"],1,2**63-1)
        audit._token(row["actor"])
        out.append((key,row))
    return out


def _evidence(receipt):
    rows=locks._federations(receipt["payload"]["handoff"]["payload"])
    out={}
    for row in rows:
        lock=audit._digest(row["lock_sha256"])
        audit._require(lock not in out,"duplicate native custody lock")
        out[lock]=audit._digest(row["terminal_signed_report_sha256"])
    return out


def _event(association,sequence,previous,association_head,lock,terminal,actor,role,
           kind,reason,basis,hold):
    audit._require(kind in ("raise","dismiss") and role in ("admin","operator"),
                   "unsupported custody hold event or actor role")
    if kind=="raise":
        audit._require(reason in REASONS and hold is None,"invalid new custody hold")
    else:
        audit._require(role=="admin" and reason==DISMISS_REASON,
                       "only an administrator may dismiss an independently unsubstantiated concern")
        audit._digest(hold)
    return audit._seal(EVENT,{
        "association_sha256":audit._digest(association),
        "sequence":audit._integer(sequence,1,MAX_EVENTS),
        "previous_event_sha256":audit._digest(previous),
        "association_event_head_sha256":audit._digest(association_head),
        "buyer_lock_sha256":audit._digest(lock),
        "terminal_signed_report_sha256":audit._digest(terminal),
        "actor_id":audit._token(actor),"recorded_actor_role":role,"kind":kind,"reason":reason,
        "external_basis_sha256":audit._digest(basis),"hold_sha256":hold,
        "external_investigation_verified_by_software":False,
        "clinical_control_changed":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False})


def _decode(raw):
    audit._require(isinstance(raw,str) and len(raw)<=MAX_BYTES,"custody hold record exceeds size limit")
    obj=store._json(raw)
    audit._require(audit._canonical(obj).decode("ascii")==raw,"noncanonical custody hold record")
    return obj


def _audit_one(conn,action,association,actor):
    logs=locks._logs(conn,action,association)
    audit._require(len(logs)==1 and logs[0]["actor"]==actor,
                   "native association audit history unavailable for custody hold")
    return audit._integer(logs[0]["seq"],1,2**63-1)


def _association_timeline(conn,receipt,events):
    association=receipt["sha256"]
    owner=receipt["payload"]["owner"]
    attached=_audit_one(conn,"protected-replay-associated",association,owner)
    timeline=[(attached,ZERO,False)]
    for event in events:
        p=event["payload"]
        seq=_audit_one(conn,"protected-replay-"+p["kind"],association,p["actor_id"])
        audit._require(seq>timeline[-1][0],"native association audit order mismatch")
        timeline.append((seq,event["sha256"],p["kind"]=="withdraw"))
    return timeline


def _head_at(timeline,seq):
    earlier=[row for row in timeline if row[0]<seq]
    audit._require(bool(earlier),"custody hold precedes native association")
    audit._require(not earlier[-1][2],"custody hold event recorded after terminal withdrawal")
    return earlier[-1][1]


class History:
    """Strict in-memory reducer; independently checked native audit order."""
    def __init__(self,receipt):
        self.association=receipt["sha256"]
        self.owner=receipt["payload"]["owner"]
        self.evidence=_evidence(receipt)
        self.head=ZERO
        self.events=[]
        self.active={}
        self.dismissed={}
        self.last_audit_seq=0

    def apply(self,event,expected,actor,seq,association_head):
        p=audit._open(event,EVENT,expected)
        audit._require(p["association_sha256"]==self.association and
                       p["sequence"]==len(self.events)+1 and
                       p["previous_event_sha256"]==self.head and
                       p["association_event_head_sha256"]==association_head and
                       p["actor_id"]==actor and seq>self.last_audit_seq,
                       "custody hold chain or native audit binding mismatch")
        lock=p["buyer_lock_sha256"]
        audit._require(lock in self.evidence and
                       p["terminal_signed_report_sha256"]==self.evidence[lock],
                       "custody hold belongs to different terminal evidence")
        rebuilt=_event(self.association,len(self.events)+1,self.head,association_head,
                       lock,self.evidence[lock],actor,p["recorded_actor_role"],p["kind"],p["reason"],
                       p["external_basis_sha256"],p["hold_sha256"])
        audit._require(audit._canonical(rebuilt)==audit._canonical(event),
                       "custody hold event does not reproduce")
        if p["kind"]=="raise":
            audit._require(p["recorded_actor_role"]=="admin" or actor==self.owner,
                           "custody hold reporter must own the association or be an administrator")
            # Never silently collapse two independent concerns. Only an
            # identical still-open finding from the same actor is refused.
            audit._require(not any(
                old["payload"]["buyer_lock_sha256"]==lock and
                old["payload"]["actor_id"]==actor and old["payload"]["reason"]==p["reason"] and
                old["payload"]["external_basis_sha256"]==p["external_basis_sha256"]
                for old in self.active.values()),"duplicate open custody concern")
            self.active[expected]=event
        else:
            audit._require(len(self.events)<MAX_EVENTS-1,"final custody hold slot reserved for a concern")
            hold=p["hold_sha256"]
            audit._require(hold in self.active,"unknown or already dismissed custody concern")
            original=self.active[hold]["payload"]
            audit._require(original["buyer_lock_sha256"]==lock and
                           actor not in (original["actor_id"],self.owner) and
                           p["external_basis_sha256"]!=original["external_basis_sha256"],
                           "distinct administrator and independent dismissal basis required")
            del self.active[hold]
            self.dismissed[hold]=expected
        self.events.append(event)
        self.head=expected
        self.last_audit_seq=seq

    def projection(self,lock):
        active=[e for e in self.active.values() if e["payload"]["buyer_lock_sha256"]==lock]
        total=sum(e["payload"]["kind"]=="raise" and
                  e["payload"]["buyer_lock_sha256"]==lock for e in self.events)
        return {"active_hold_count":len(active),"historical_hold_count":total,
                "hold_head_sha256":self.head,
                "active_hold_reason_counts":{r:sum(e["payload"]["reason"]==r for e in active)
                                             for r in REASONS if any(e["payload"]["reason"]==r for e in active)}}


def replay(conn,receipt,events):
    """Read-only replay of one association; no external source access."""
    try:
        association=receipt["sha256"]
        state=History(receipt)
        logs=_logs(conn,association)
        if not _exists(conn):
            audit._require(not logs,"custody hold audit exists without event table")
            return state
        records=conn.execute("SELECT * FROM protected_custody_hold_events WHERE association=? "
                             "ORDER BY seq LIMIT ?",(association,MAX_EVENTS+1)).fetchall()
        audit._require(len(records)<=MAX_EVENTS and len(records)==len(logs),
                       "custody hold records differ from native audit inventory")
        if not records:
            return state
        timeline=_association_timeline(conn,receipt,events)
        for i,(record,(key,log)) in enumerate(zip(records,logs),1):
            audit._require(record["seq"]==i and key==(association,record["digest"]) and
                           record["actor"]==log["actor"],"custody hold row differs from audit index")
            event=_decode(record["payload"])
            state.apply(event,record["digest"],record["actor"],log["seq"],_head_at(timeline,log["seq"]))
        return state
    except (sqlite3.Error,KeyError,TypeError,IndexError,AttributeError) as exc:
        raise audit.AuditError("native custody hold history unavailable") from exc


def overlay(conn,receipt,events,rows):
    """Attach status metadata to existing restricted federation views."""
    state=replay(conn,receipt,events)
    if state.events:
        return [{**row,**state.projection(row["buyer_lock_sha256"])} for row in rows]
    return rows


def blocks_sharing(rows):
    """Original unresolved reviews and later active holds are independent blockers."""
    return any(row["state"]=="unresolved_custody_review" or row.get("active_hold_count",0)>0
               for row in rows)


def _history_envelope(receipt,association_head,status,state):
    return audit._seal(VIEW,{
        "association_sha256":receipt["sha256"],"association_event_head_sha256":association_head,
        "recorded_association_status":status,"hold_head_sha256":state.head,
        "events":state.events,"active_hold_sha256":sorted(state.active),
        "dismissed_hold_sha256":sorted(state.dismissed),
        "current_supplementary_sharing_held":bool(state.active) and status!="withdrawn",
        "external_investigation_verified_by_software":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def _mutate(directory,actor,association,expected_association_head,expected_hold_head,
            lock,kind,reason,basis,hold,*,confirmed):
    if confirmed is not True:
        raise access.AccessDenied("explicit custody concern operation required")
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row=store._stored(conn,association)
        store._owner_or_admin(conn,actor,row)
        if kind=="dismiss":
            store._actor(conn,actor,"admin")
        receipt,status,head,events=store._history(conn,row)
        audit._require(status!="withdrawn" and head==audit._digest(expected_association_head),
                       "current nonwithdrawn association head required")
        state=replay(conn,receipt,events)
        audit._require(state.head==audit._digest(expected_hold_head),"stale custody hold head")
        limit=MAX_EVENTS-1 if kind=="dismiss" else MAX_EVENTS
        audit._require(len(state.events)<limit,"custody hold history limit reached; consider withdrawal")
        lock=audit._digest(lock)
        audit._require(lock in state.evidence,"custody concern requires exact attached federation")
        _schema(conn)
        audit._require(conn.execute("SELECT count(*) FROM protected_custody_hold_events").fetchone()[0]<
                       MAX_TOTAL,"native custody hold inventory limit reached")
        event=_event(association,len(state.events)+1,state.head,head,lock,state.evidence[lock],
                     actor["user_id"],actor["role"],kind,reason,basis,hold)
        # Revalidate the actual persisted event, role and canonical native
        # chronology before the write transaction can commit.
        encoded=audit._canonical(event).decode("ascii")
        audit._require(len(encoded)<=MAX_BYTES,"custody hold event size limit")
        conn.execute("INSERT INTO protected_custody_hold_events VALUES(?,?,?,?,?)",
                     (association,len(state.events)+1,event["sha256"],actor["user_id"],encoded))
        access._audit(conn,actor["user_id"],ACTION,_key(association,event["sha256"]))
        updated=replay(conn,receipt,events)
        audit._require(updated.head==event["sha256"],"custody hold event not durably reproduced")
        return _history_envelope(receipt,head,status,updated)


def raise_hold(directory,actor,association,expected_association_head,expected_hold_head,
               lock,reason,basis,*,confirmed=False):
    """Owner or administrator explicitly records an external concern."""
    return _mutate(directory,actor,association,expected_association_head,expected_hold_head,
                   lock,"raise",reason,basis,None,confirmed=confirmed)


def dismiss_hold(directory,actor,association,expected_association_head,expected_hold_head,
                 lock,hold,basis,*,confirmed=False):
    """Independent administrator explicitly dismisses an unsubstantiated concern.

    This does not requalify any originally unresolved report, and cannot
    restore a withdrawn association. Real remediation or confirmed
    compromise must be handled under separate governance and new evidence.
    """
    return _mutate(directory,actor,association,expected_association_head,expected_hold_head,
                   lock,"dismiss",DISMISS_REASON,basis,hold,confirmed=confirmed)


def history(directory,actor,association,expected_association_head,expected_hold_head=None):
    """Restricted exact current history; omit hold head only to recover a lost receipt."""
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row=store._stored(conn,association)
        store._owner_or_admin(conn,actor,row)
        receipt,status,head,events=store._history(conn,row)
        audit._require(head==audit._digest(expected_association_head),"stale native association head")
        state=replay(conn,receipt,events)
        if expected_hold_head is not None:
            audit._require(state.head==audit._digest(expected_hold_head),"stale custody hold head")
        result=_history_envelope(receipt,head,status,state)
        access._audit(conn,actor["user_id"],"protected-custody-hold-history-viewed",association)
        return result


def inspect_connection(conn):
    """Complete independent checkpoint, including orphan and deleted audit detection."""
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        logs=_logs(conn)
        rows=[]
        if not _exists(conn):
            audit._require(not logs,"custody hold audit exists without event table")
        else:
            entries=conn.execute("SELECT association,digest FROM protected_custody_hold_events "
                                 "ORDER BY association,seq LIMIT ?",(MAX_TOTAL+1,)).fetchall()
            audit._require(len(entries)<=MAX_TOTAL and len(entries)==len(logs) and
                           {(row["association"],row["digest"]) for row in entries}=={k for k,_ in logs},
                           "custody hold inventory differs from native audit")
            audit._require(not conn.execute("PRAGMA foreign_key_check(protected_custody_hold_events)").fetchone(),
                           "custody hold foreign key integrity failure")
            for association in sorted({row["association"] for row in entries}):
                row=store._stored(conn,association)
                receipt,status,head,events=store._history(conn,row)
                state=replay(conn,receipt,events)
                rows.append({"association_sha256":association,"association_event_head_sha256":head,
                    "hold_head_sha256":state.head,"event_count":len(state.events),
                    "active_hold_count":len(state.active),"recorded_association_status":status})
        return audit._seal(INVENTORY,{"association_count":len(rows),
            "event_count":sum(row["event_count"] for row in rows),
            "active_hold_count":sum(row["active_hold_count"] for row in rows),
            "associations":rows,"eligible_for_automated_deletion":0,
            "external_investigation_material_included":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    except (sqlite3.Error,KeyError,TypeError,IndexError,AttributeError) as exc:
        raise audit.AuditError("native custody hold inventory unavailable") from exc
    finally:
        conn.row_factory=previous
