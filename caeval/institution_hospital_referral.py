"""Audited hospital gate-review lifecycle, separate from clinical authorization."""
import json
from . import institution_governance_storage as store
from . import hospital_referral as h, diagnostic_imaging as d
from . import institution_access as access, unified_assessment as u

POLICY="hospital-referral-policy-frozen"
SNAPSHOT="hospital-referral-snapshot-frozen"
RATING="hospital-referral-gate-locked"
DECISION="hospital-referral-disposition-locked"
MAX_POLICIES=60


def _schema(conn):
    u._schema(conn)
    conn.execute("""CREATE TABLE IF NOT EXISTS hospital_referral_policies(
        id TEXT PRIMARY KEY,programme TEXT NOT NULL,vendor TEXT NOT NULL,payload TEXT NOT NULL,
        digest TEXT NOT NULL,actor TEXT NOT NULL,audit_seq INTEGER NOT NULL UNIQUE,UNIQUE(programme,vendor))""")
    for table in ("hospital_referral_snapshots","hospital_referral_decisions"):
        conn.execute("CREATE TABLE IF NOT EXISTS "+table+"""(
            policy TEXT PRIMARY KEY REFERENCES hospital_referral_policies(id),
            payload TEXT NOT NULL,digest TEXT NOT NULL,actor TEXT NOT NULL,audit_seq INTEGER NOT NULL UNIQUE)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS hospital_referral_ratings(
        policy TEXT NOT NULL REFERENCES hospital_referral_policies(id),gate TEXT NOT NULL,
        payload TEXT NOT NULL,digest TEXT NOT NULL,actor TEXT NOT NULL,audit_seq INTEGER NOT NULL UNIQUE,
        PRIMARY KEY(policy,gate))""")


def _inventory(conn):
    u._inventory(conn)
    for table,event,keys,maximum in (
        ("hospital_referral_policies",POLICY,("id","digest"),MAX_POLICIES),
        ("hospital_referral_snapshots",SNAPSHOT,("policy","digest"),MAX_POLICIES),
        ("hospital_referral_ratings",RATING,("policy","gate","digest"),MAX_POLICIES*h.MAX_GATES),
        ("hospital_referral_decisions",DECISION,("policy","digest"),MAX_POLICIES)):
        store.inventory(conn,table,event,keys,maximum)


def _policy_preview(directory,conn,spec):
    programme,seq=u._read(conn,spec["programme_id"])
    if not u._current(directory,programme):
        raise access.AccessDenied("current programme required")
    p=h.policy(programme,spec)
    for gate in p["spec"]["gates"]:
        u._actor(conn,{"user_id":gate["reviewer"],"role":"reviewer"},"reviewer")
    if conn.execute("SELECT 1 FROM hospital_referral_policies WHERE id=? OR (programme=? AND vendor=?)",
                    (spec["policy_id"],spec["programme_id"],spec["vendor_id"])).fetchone():
        raise access.AccessDenied("policy ID or vendor programme already registered")
    # No target-vendor association before initial registration. A later
    # protocol needs a new programme; do not retrospectively select gates.
    for req in p["requirements"]:
        if u._link(conn,programme,seq,req["id"]):
            raise access.AccessDenied("register policy before vendor source association")
    return p


def preview(directory,actor,spec):
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        return _policy_preview(directory,conn,spec)


def freeze(directory,actor,spec,approval,*,confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit hospital policy approval required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        p=_policy_preview(directory,conn,spec)
        if p["digest"]!=approval:
            raise access.AccessDenied("policy differs from approved preview")
        if conn.execute("SELECT count(*) FROM hospital_referral_policies").fetchone()[0]>=MAX_POLICIES:
            raise access.AccessDenied("policy limit reached")
        ident=spec["policy_id"]
        seq=store.audit(conn,actor,POLICY,ident+":"+approval)
        store.insert(conn,"hospital_referral_policies",(ident,spec["programme_id"],spec["vendor_id"],json.dumps(p),approval,actor["user_id"],seq))
        return ident


def _get(conn,ident):
    d._require(d._token(ident),"invalid policy ID")
    row=store.single(conn,"hospital_referral_policies",ident)
    if not row:
        raise access.AccessDenied("unknown policy")
    p=store.payload(row["payload"])
    programme,pseq=u._read(conn,row["programme"])
    if (d._digest(h.policy(programme,p["spec"]))!=d._digest(p) or p["digest"]!=row["digest"]
            or p["spec"]["policy_id"]!=ident or p["spec"]["vendor_id"]!=row["vendor"]
            or row["audit_seq"]<=pseq):
        raise access.AccessDenied("hospital policy binding mismatch")
    for req in p["requirements"]:
        linked=conn.execute("SELECT audit_seq FROM unified_assessment_links WHERE programme=? AND requirement=?",
                            (row["programme"],req["id"])).fetchone()
        if linked and linked["audit_seq"]<=row["audit_seq"]:
            raise access.AccessDenied("policy registered after source association")
    snaprow=store.single(conn,"hospital_referral_snapshots",ident)
    ratings=[]
    decision=None
    if not snaprow:
        if conn.execute("SELECT 1 FROM hospital_referral_ratings WHERE policy=?",(ident,)).fetchone() or conn.execute(
                "SELECT 1 FROM hospital_referral_decisions WHERE policy=?",(ident,)).fetchone():
            raise access.AccessDenied("review without snapshot")
        return p,None,None,ratings,decision
    payload=store.payload(snaprow["payload"])
    d._keys(payload,"coverage snapshot")
    coverage,snap=payload["coverage"],payload["snapshot"]
    u.verify_export(u._package(coverage))
    if (d._digest(coverage["programme"])!=d._digest(programme) or d._digest(h.snapshot(p,coverage))!=d._digest(snap)
            or snaprow["digest"]!=d._digest(payload) or snaprow["audit_seq"]<=row["audit_seq"]):
        raise access.AccessDenied("review snapshot integrity mismatch")
    last=snaprow["audit_seq"]
    for r in sorted(store.rows(conn,"hospital_referral_ratings",h.MAX_GATES,value=ident),key=lambda r:r["gate"]):
        doc=store.payload(r["payload"])
        if (d._digest(h.rating(p,snap,r["actor"],doc["rating"]))!=d._digest(doc) or doc["digest"]!=r["digest"]
                or doc["rating"]["gate_id"]!=r["gate"] or r["audit_seq"]<=snaprow["audit_seq"]):
            raise access.AccessDenied("gate review binding mismatch")
        ratings.append(doc)
        last=max(last,r["audit_seq"])
    dec=store.single(conn,"hospital_referral_decisions",ident)
    if dec:
        decision=store.payload(dec["payload"])
        if (d._digest(h.disposition(p,snap,ratings,decision["disposition"],decision["rationale"]))!=d._digest(decision)
                or decision["digest"]!=dec["digest"] or dec["audit_seq"]<=last):
            raise access.AccessDenied("hospital disposition integrity mismatch")
    return p,coverage,snap,ratings,decision


def _live(directory,conn,actor,p):
    return u._status(directory,conn,actor,p["spec"]["programme_id"])


def _snapshot_preview(directory,conn,actor,ident):
    p,_,snap,_,_=_get(conn,ident)
    if snap:
        raise access.AccessDenied("review snapshot already frozen")
    coverage=_live(directory,conn,actor,p)
    if coverage["state"]!="current":
        raise access.AccessDenied("current programme required")
    payload={"coverage":coverage,"snapshot":h.snapshot(p,coverage)}
    return {"payload":payload,"approval":d._digest(payload)}


def snapshot_preview(directory,actor,ident):
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        return _snapshot_preview(directory,conn,actor,ident)


def start_review(directory,actor,ident,approval,*,confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit exact review snapshot approval required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        p=_snapshot_preview(directory,conn,actor,ident)
        if p["approval"]!=approval:
            raise access.AccessDenied("review snapshot changed since preview")
        seq=store.audit(conn,actor,SNAPSHOT,ident+":"+approval)
        store.insert(conn,"hospital_referral_snapshots",(ident,json.dumps(p["payload"]),approval,actor["user_id"],seq))
        return approval


def assigned(directory,actor,ident):
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN")
        u._actor(conn,actor,"reviewer")
        _inventory(conn)
        p,_,snap,ratings,decision=_get(conn,ident)
        gates=[r for r in p["spec"]["gates"] if r["reviewer"]==actor["user_id"]]
        if not gates or not snap or decision:
            raise access.AccessDenied("active assigned gate review required")
        locked={r["rating"]["gate_id"] for r in ratings}
        return {"policy_id":ident,"target":p["target"],"intended_use":p["spec"]["intended_use"],
                "snapshot":snap,"gates":[{**r,"locked":r["id"] in locked} for r in gates]}


def submit(directory,actor,ident,doc,*,confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit external evidence attestation required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        u._actor(conn,actor,"reviewer")
        _inventory(conn)
        p,_,snap,ratings,decision=_get(conn,ident)
        if not snap or decision:
            raise access.AccessDenied("active review snapshot required")
        r=h.rating(p,snap,actor["user_id"],doc)
        gate=doc["gate_id"]
        if any(x["rating"]["gate_id"]==gate for x in ratings):
            raise access.AccessDenied("gate rating already locked")
        seq=store.audit(conn,actor,RATING,ident+":"+gate+":"+r["digest"])
        store.insert(conn,"hospital_referral_ratings",(ident,gate,json.dumps(r),r["digest"],actor["user_id"],seq))
        return r["digest"]


def _current(directory,conn,actor,p,snap):
    return bool(snap and d._digest(h.snapshot(p,_live(directory,conn,actor,p)))==d._digest(snap))


def _coverage(directory,conn,actor,p,snap,ratings,decision):
    result=h.evaluate(p,snap,ratings) if snap else None
    current=_current(directory,conn,actor,p,snap)
    return {"id":p["spec"]["policy_id"],"programme_id":p["spec"]["programme_id"],
            "vendor_id":p["spec"]["vendor_id"],"target":p["target"],"policy_digest":p["digest"],
            "state":"decided" if decision else "reviewing" if snap else "registered",
            "snapshot_current":current,"n_gates":len(p["spec"]["gates"]),"n_reviewed":len(ratings),
            "referral_conditions_met":bool(current and result and result["referral_conditions_met"]),
            "disposition":decision["disposition"] if decision else None,
            "disposition_digest":decision["digest"] if decision else None,
            "decision_grade":False,"deployment_authorized":False}


def overview(directory,actor):
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN")
        u._actor(conn,actor,"admin","operator","observer","reviewer")
        _inventory(conn)
        out=[]
        for row in conn.execute("SELECT id FROM hospital_referral_policies ORDER BY audit_seq").fetchall():
            p,_,snap,ratings,decision=_get(conn,row["id"])
            if actor["role"]=="reviewer":
                gates=[r for r in p["spec"]["gates"] if r["reviewer"]==actor["user_id"]]
                if gates and snap and not decision:
                    out.append({"id":row["id"],"state":"assigned"})
            else:
                out.append(_coverage(directory,conn,actor,p,snap,ratings,decision))
        return out


def detail(directory,actor,ident):
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        p,_,snap,ratings,decision=_get(conn,ident)
        return {"coverage":_coverage(directory,conn,actor,p,snap,ratings,decision),
                "policy":p,"snapshot":snap,"ratings":ratings,"decision":decision,
                "evaluation":h.evaluate(p,snap,ratings) if snap else None}


def _decision_preview(directory,conn,actor,ident,kind,rationale):
    p,_,snap,ratings,prior=_get(conn,ident)
    if not snap or prior:
        raise access.AccessDenied("active undecided review required")
    if kind=="refer_external_assessment":
        if not _current(directory,conn,actor,p,snap):
            raise access.AccessDenied("stale review cannot be referred")
        for gate in p["spec"]["gates"]:
            u._actor(conn,{"user_id":gate["reviewer"],"role":"reviewer"},"reviewer")
    # A stop/hold may still be recorded on stale or incomplete evidence.
    return h.disposition(p,snap,ratings,kind,rationale)


def decision_preview(directory,actor,ident,kind,rationale):
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        return _decision_preview(directory,conn,actor,ident,kind,rationale)


def decide(directory,actor,ident,kind,rationale,approval,*,confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit committee disposition required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        doc=_decision_preview(directory,conn,actor,ident,kind,rationale)
        if doc["digest"]!=approval:
            raise access.AccessDenied("review or disposition changed since approval")
        seq=store.audit(conn,actor,DECISION,ident+":"+approval)
        store.insert(conn,"hospital_referral_decisions",(ident,json.dumps(doc),approval,actor["user_id"],seq))
        return approval


def export(directory,actor,ident,approval,*,confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("explicit restricted policy export required")
    with access.db(directory) as conn:
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        u._actor(conn,actor,"admin")
        _inventory(conn)
        p,coverage,snap,ratings,decision=_get(conn,ident)
        if not decision or decision["digest"]!=approval:
            raise access.AccessDenied("exact locked disposition required")
        doc=h.package(coverage["programme"],coverage,p,snap,ratings,decision)
        store.audit(conn,actor,"hospital-referral-evidence-exported",ident+":"+doc["digest"])
        return doc
