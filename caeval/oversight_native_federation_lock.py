"""Authenticated native custody registration for a signed federation lock.

Only immutable, bounded commitments are recorded. The prospective lock,
site roster, public keys, signatures and original recovery package remain
in approved external local custody. Native access audit order establishes
that a recorded registration preceded native attachment, not that it
preceded clinical accrual or that an external clock is trustworthy.

Registration and association are separate operations. Each registered
lock may be consumed only once; withdrawal does not permit reuse. The
existing native association and acknowledgement services remain canonical.
"""
import sqlite3

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_institution_handoff as handoff
from . import oversight_institution_store as store
from . import oversight_federation_replay_bridge as bridge

REGISTRATION="protected-native-federation-lock-registration/1"
LINK="protected-native-federation-lock-association/1"
INVENTORY="protected-native-federation-lock-inventory/1"
REGISTER_ACTION="protected-federation-lock-registered"
LINK_ACTION="protected-federation-lock-associated"
TABLES=("protected_federation_buyer_locks","protected_federation_buyer_links")
MAX_LOCKS=store.MAX_ASSOCIATIONS
MAX_BYTES=65536
DIGESTS=("lock_sha256","buyer_scope_sha256","buyer_plan_id","target_identity_sha256",
         "federation_plan_sha256","signing_plan_sha256","purpose_sha256",
         "association_basis_sha256","programme_protocol_sha256","runtime_basis_sha256",
         "source_custody_basis_sha256","scope_relationship_basis_sha256",
         "external_preregistration_basis_sha256")
DENIED=("external_preregistration_verified","trusted_timestamp_verified",
        "site_key_ownership_independently_verified","clinical_scope_equivalence_verified",
        "clinical_validation","decision_grade","deployment_authorized")
FIELDS=(*DIGESTS,"custodian_id","job_id","related_suites","declared_frozen_at",
        "as_of","planned_sites","source_mode",*DENIED)


def _tables(conn):
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?)",TABLES)}


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_federation_buyer_locks(
        lock_digest TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE,
        buyer_plan_id TEXT NOT NULL, owner TEXT NOT NULL REFERENCES users(id),
        federation_plan TEXT NOT NULL, signing_plan TEXT NOT NULL, payload TEXT NOT NULL,
        UNIQUE(buyer_plan_id,federation_plan,signing_plan))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_federation_buyer_links(
        lock_digest TEXT PRIMARY KEY REFERENCES protected_federation_buyer_locks(lock_digest),
        association TEXT NOT NULL REFERENCES protected_replay_associations(digest),
        digest TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS protected_federation_links_association
        ON protected_federation_buyer_links(association)""")


def _record(p,expected_lock,owner,basis):
    scope=p["scope"]["payload"]
    result={k:p[k] for k in ("federation_plan_sha256","signing_plan_sha256",
         "purpose_sha256","association_basis_sha256","programme_protocol_sha256",
         "runtime_basis_sha256","source_custody_basis_sha256","scope_relationship_basis_sha256",
         "job_id","related_suites","as_of","planned_sites","source_mode")}
    result.update(lock_sha256=expected_lock,buyer_scope_sha256=p["scope_sha256"],
                  buyer_plan_id=scope["buyer_plan_id"],target_identity_sha256=scope["target_identity_sha256"],
                  custodian_id=owner,declared_frozen_at=p["frozen_at"],
                  external_preregistration_basis_sha256=basis,**{k:False for k in DENIED})
    _validate(result)
    return audit._seal(REGISTRATION,result)


def _validate(p):
    audit._fields(p,FIELDS,"invalid native federation lock registration")
    for k in DIGESTS:
        audit._digest(p[k])
    audit._token(p["custodian_id"])
    audit._token(p["job_id"])
    suites=[audit._token(k) for k in audit._array(p["related_suites"],handoff.MAX_SUITES)]
    audit._require(suites==sorted(set(suites)),"invalid registered federation suite roster")
    audit._require(identity.timestamp(p["declared_frozen_at"])<identity.timestamp(p["as_of"]),
                   "invalid declared federation chronology")
    audit._integer(p["planned_sites"],2,bridge.fed.MAX_SITES)
    audit._require(p["source_mode"] in bridge.fed.shadow.MODES,"unknown registered federation mode")
    for k in DENIED:
        audit._require(p[k] is False,"federation registration cannot assert unsupported authority")
    return p


def _read(raw):
    audit._require(isinstance(raw,str) and len(raw)<=MAX_BYTES,"invalid native federation record bytes")
    return store._json(raw)


def _logs(conn,action,object_id):
    return conn.execute("SELECT seq,actor FROM audit WHERE action=? AND object_id=? "
                        "AND outcome='ok' ORDER BY seq LIMIT 2",(action,object_id)).fetchall()


def _registration(conn,row):
    env=_read(row["payload"])
    p=_validate(audit._open(env,REGISTRATION,row["digest"]))
    audit._require(p["lock_sha256"]==row["lock_digest"] and
                   p["buyer_plan_id"]==row["buyer_plan_id"] and p["custodian_id"]==row["owner"] and
                   p["federation_plan_sha256"]==row["federation_plan"] and
                   p["signing_plan_sha256"]==row["signing_plan"],
                   "native federation registration differs from indexed scope")
    records=_logs(conn,REGISTER_ACTION,row["digest"])
    audit._require(len(records)==1 and records[0]["actor"]==row["owner"],
                   "native federation registration audit mismatch")
    return env,records[0]["seq"]


def _registered(conn,lock):
    if _tables(conn)!=set(TABLES):
        raise audit.AuditError("native federation lock registration unavailable")
    row=conn.execute("SELECT * FROM protected_federation_buyer_locks WHERE lock_digest=?",
                     (audit._digest(lock),)).fetchone()
    audit._require(row is not None,"independent native federation lock registration required")
    return _registration(conn,row)


def register(directory,actor,lock,expected_lock,external_preregistration_basis_sha256,*,confirmed=False):
    """Record an independently retained lock before native attachment.

    This requires explicit local custodian authorization. It is not a
    signed clinical preregistration or a trusted external timestamp.
    The separate external basis documents the actual preregistration.
    """
    if confirmed is not True:
        raise access.AccessDenied("explicit federation lock registration required")
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin","operator")
    p=bridge.verify_lock(lock,expected_lock)
    result=_record(p,expected_lock,actor["user_id"],external_preregistration_basis_sha256)
    content=audit._canonical(result).decode("ascii")
    audit._require(len(content)<=MAX_BYTES,"native federation lock metadata exceeds limit")
    q=result["payload"]
    with access.db(directory) as conn:
        store._schema(conn)
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin","operator")
        inspect_connection(conn)
        native=store._plan(directory,q["buyer_plan_id"])
        audit._require(handoff.scope(native,q["target_identity_sha256"])==p["scope"],
                       "registered federation native buyer scope is not current")
        audit._require(conn.execute("SELECT count(*) FROM protected_federation_buyer_locks").fetchone()[0]
                       < MAX_LOCKS,"native federation registration limit reached")
        duplicate=conn.execute("SELECT 1 FROM protected_federation_buyer_locks WHERE lock_digest=? "
            "OR (buyer_plan_id=? AND federation_plan=? AND signing_plan=?)",
            (expected_lock,q["buyer_plan_id"],q["federation_plan_sha256"],q["signing_plan_sha256"])).fetchone()
        audit._require(not duplicate,"federation lock or buyer federation already registered")
        conn.execute("INSERT INTO protected_federation_buyer_locks VALUES(?,?,?,?,?,?,?)",(
            expected_lock,result["sha256"],q["buyer_plan_id"],q["custodian_id"],
            q["federation_plan_sha256"],q["signing_plan_sha256"],content))
        access._audit(conn,actor["user_id"],REGISTER_ACTION,result["sha256"])
        audit._require(_registered(conn,expected_lock)[0]==result,
                       "native federation registration did not reconcile")
    return result


def _federations(metadata):
    env=metadata.get("signed_federation_replay_provenance")
    if env is None:
        return []
    p=audit._open(env,bridge.INDEX,env["sha256"])
    audit._require(p["buyer_scope_sha256"]==metadata["scope_binding"]["sha256"] and
                   p["package_sha256"]==metadata["package_sha256"],
                   "native federation provenance differs from association")
    rows=audit._array(p["federations"],handoff.MAX_JOBS,1)
    ids=[audit._digest(r["lock_sha256"]) for r in rows]
    audit._require(len(ids)==len(set(ids)),"duplicate federation lock in association")
    return rows


def _match(reg,metadata,evidence,owner):
    q=reg["payload"]
    bound=metadata["scope_binding"]
    s=bound["payload"]
    audit._require(q["custodian_id"]==owner and q["buyer_scope_sha256"]==bound["sha256"] and
                   q["buyer_plan_id"]==metadata["buyer_plan_id"] and
                   q["target_identity_sha256"]==s["target_identity_sha256"] and
                   q["source_custody_basis_sha256"]==metadata["custody_basis_sha256"],
                   "native federation registration differs from association scope or custodian")
    for field in ("job_id","lock_sha256","federation_plan_sha256","signing_plan_sha256","as_of",
                  "source_mode","planned_sites","scope_relationship_basis_sha256"):
        audit._require(q[field]==evidence[field],"native federation registration differs from replay")
    jobs=[j for j in metadata["job_associations"] if j["job_id"]==q["job_id"]]
    audit._require(len(jobs)==1 and jobs[0]["method_id"]==bridge.METHOD and
                   jobs[0]["computation_status"]=="recomputed",
                   "native federation registration job unavailable")
    for field in ("purpose_sha256","association_basis_sha256","related_suites"):
        audit._require(q[field]==jobs[0][field],"native federation registration differs from mapped job")


def _link(reg,association,evidence,owner):
    return audit._seal(LINK,{"lock_sha256":reg["payload"]["lock_sha256"],
        "registration_sha256":reg["sha256"],"association_sha256":audit._digest(association),
        "custodian_id":audit._token(owner),"terminal_signed_report_sha256":audit._digest(
            evidence["terminal_signed_report_sha256"]),
        "final_head_sha256":audit._digest(evidence["final_head_sha256"]),
        "registered_before_native_attachment":True,"external_preregistration_verified":False,
        "trusted_timestamp_verified":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False})


def bind(conn,receipt):
    """Consume each registered lock within the original attach transaction."""
    p=receipt["payload"]
    metadata=p["handoff"]["payload"]
    evidence=_federations(metadata)
    if not evidence:
        return
    for row in evidence:
        lock=row["lock_sha256"]
        reg,_=_registered(conn,lock)
        _match(reg,metadata,row,p["owner"])
        audit._require(not conn.execute("SELECT 1 FROM protected_federation_buyer_links WHERE lock_digest=?",
                                       (lock,)).fetchone(),"native federation lock already consumed")
        result=_link(reg,receipt["sha256"],row,p["owner"])
        conn.execute("INSERT INTO protected_federation_buyer_links VALUES(?,?,?,?)",(
            lock,receipt["sha256"],result["sha256"],audit._canonical(result).decode("ascii")))
        access._audit(conn,p["owner"],LINK_ACTION,result["sha256"])
    verify_association(conn,receipt)


def verify_association(conn,receipt):
    """Check exact native links and their audit order without external source I/O."""
    p=receipt["payload"]
    metadata=p["handoff"]["payload"]
    evidence=_federations(metadata)
    tables=_tables(conn)
    if not tables:
        audit._require(not evidence,"native federation lock association unavailable")
        return
    audit._require(tables==set(TABLES),"partial native federation lock schema")
    records=conn.execute("SELECT * FROM protected_federation_buyer_links WHERE association=? "
                         "ORDER BY lock_digest LIMIT ?",(receipt["sha256"],handoff.MAX_JOBS+1)).fetchall()
    expected={row["lock_sha256"]:row for row in evidence}
    audit._require(len(records)==len(expected) and {r["lock_digest"] for r in records}==set(expected),
                   "native federation lock association inventory mismatch")
    if not records:
        return
    attach=_logs(conn,"protected-replay-associated",receipt["sha256"])
    audit._require(len(attach)==1 and attach[0]["actor"]==p["owner"],
                   "native federation association audit unavailable")
    for row in records:
        source=expected[row["lock_digest"]]
        reg,registered=_registered(conn,row["lock_digest"])
        _match(reg,metadata,source,p["owner"])
        env=_read(row["payload"])
        audit._open(env,LINK,row["digest"])
        audit._require(audit._canonical(env)==audit._canonical(
            _link(reg,receipt["sha256"],source,p["owner"])),
            "native federation link differs from registered terminal study")
        log=_logs(conn,LINK_ACTION,row["digest"])
        audit._require(len(log)==1 and log[0]["actor"]==p["owner"] and
                       registered<attach[0]["seq"]<log[0]["seq"],
                       "native federation link audit chronology mismatch")
        later=conn.execute("SELECT seq FROM audit WHERE outcome='ok' AND object_id=? "
            "AND action IN ('protected-replay-acknowledge','protected-replay-withdraw') "
            "ORDER BY seq LIMIT 1",(receipt["sha256"],)).fetchone()
        audit._require(later is None or log[0]["seq"]<later["seq"],
                       "native federation link follows association review")


def status(directory,actor,lock_sha256):
    """Recover a restricted registration receipt without mutating its state."""
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin","operator")
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin","operator")
        env,_=_registered(conn,lock_sha256)
        if actor["role"]!="admin" and env["payload"]["custodian_id"]!=actor["user_id"]:
            raise access.AccessDenied("native federation registration unavailable")
        access._audit(conn,actor["user_id"],"protected-federation-lock-viewed",env["sha256"])
        return env


def _audit_inventory(conn,action):
    rows=conn.execute("SELECT object_id FROM audit WHERE outcome='ok' AND action=? "
                      "ORDER BY seq LIMIT ?",(action,MAX_LOCKS+1)).fetchall()
    audit._require(len(rows)<=MAX_LOCKS and len({r[0] for r in rows})==len(rows),
                   "native federation audit inventory invalid")
    return {audit._digest(r[0]) for r in rows}


def inspect_connection(conn):
    """Verify all registered locks, consumed links and matching native audit."""
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        registered=_audit_inventory(conn,REGISTER_ACTION)
        linked=_audit_inventory(conn,LINK_ACTION)
        tables=_tables(conn)
        if not tables:
            audit._require(not registered and not linked,"native federation audit exists without tables")
            rows=[]
            links=[]
        else:
            audit._require(tables==set(TABLES),"partial native federation lock schema")
            rows=conn.execute("SELECT * FROM protected_federation_buyer_locks ORDER BY lock_digest "
                              "LIMIT ?",(MAX_LOCKS+1,)).fetchall()
            links=conn.execute("SELECT * FROM protected_federation_buyer_links ORDER BY lock_digest "
                               "LIMIT ?",(MAX_LOCKS+1,)).fetchall()
            audit._require(len(rows)<=MAX_LOCKS and len(links)<=MAX_LOCKS and
                           {r["digest"] for r in rows}==registered and
                           {r["digest"] for r in links}==linked,
                           "native federation lock inventory differs from audit")
            for table in TABLES:
                audit._require(not conn.execute("PRAGMA foreign_key_check("+table+")").fetchone(),
                               "native federation lock foreign key integrity failure")
        by_lock={r["lock_digest"]:r for r in links}
        heads=[]
        for row in rows:
            env,_=_registration(conn,row)
            link=by_lock.get(row["lock_digest"])
            heads.append({"lock_sha256":row["lock_digest"],"registration_sha256":env["sha256"],
                          "association_sha256":link["association"] if link else None,
                          "link_sha256":link["digest"] if link else None})
        # Inspect the original association inventory, including rows that
        # have lost their link. Do not rely solely on the link table.
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND "
                        "name='protected_replay_associations'").fetchone():
            associations=conn.execute("SELECT * FROM protected_replay_associations ORDER BY digest "
                                      "LIMIT ?",(store.MAX_ASSOCIATIONS+1,)).fetchall()
            audit._require(len(associations)<=store.MAX_ASSOCIATIONS,"native association limit exceeded")
            for row in associations:
                verify_association(conn,store._read_receipt(row))
        # Check the independent review inventory as part of the existing
        # backup and retention validation, without changing old lock digests.
        from . import oversight_native_custody_registry as custody_registry
        custody_registry.inspect_connection(conn)
        return audit._seal(INVENTORY,{"registration_count":len(rows),"consumed_count":len(links),
            "registrations":heads,"eligible_for_automated_deletion":0,
            "external_locks_included":False,"source_packages_included":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    except (sqlite3.Error,KeyError,TypeError,IndexError,AttributeError) as exc:
        raise audit.AuditError("native federation registration inventory unavailable") from exc
    finally:
        conn.row_factory=previous


def check_checkpoint(conn,previous,expected_previous):
    audit._open(previous,INVENTORY,expected_previous)
    current=inspect_connection(conn)
    audit._require(audit._canonical(current)==audit._canonical(previous),
                   "native federation lock inventory differs from independent checkpoint")
    return current
