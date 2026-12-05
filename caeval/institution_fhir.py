"""Institutional synthetic interoperability ledger, restricted to saved plans."""
import json
from . import (buyer_plan, buyer_manual as manual, institution_access as access,
               institution_setup as setup, research_buyer_coverage as bridge,
               fhir_readiness as fhir)

EVENT="synthetic-fhir-assessment-recorded"
MAX_RECORDS=200
# Includes the native wrapper around a bounded portable evidence package.
MAX_STORED_BYTES=2*fhir.MAX_EVIDENCE_BYTES


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS synthetic_fhir_reports(
      id TEXT PRIMARY KEY,plan_id TEXT NOT NULL,payload TEXT NOT NULL,
      audit_seq INTEGER NOT NULL UNIQUE)""")


def prepare(directory,actor,plan_id):
    with access.db(directory) as conn:
        setup._actor(conn,actor)
        p=bridge._buyer_plan(directory,plan_id)
        target={k:p["plan"]["target"][k] for k in ("name","version")}
        plan=fhir.build(target)
        return {"plan":plan,"exchange":fhir.exchange(plan),"response_template":fhir.template(plan)}


def _digest_projection(name):
    # Only fixed internal column names are supplied to this helper.
    return ("CASE WHEN typeof("+name+")='text' AND length(CAST("+name+" AS BLOB))=64"
            " THEN CAST("+name+" AS BLOB) END AS "+name)


def _identity(raw):
    try:
        if isinstance(raw,bytes):
            raw=raw.decode("ascii")
        return manual._identifier(raw,digest=True)
    except (ValueError,TypeError) as exc:
        raise access.AccessDenied("invalid synthetic assessment identity") from exc


def _check_inventory(conn):
    from . import institution_retention as retention
    from .oversight_inventory_snapshot import read_snapshot
    with read_snapshot(conn):
        return _check_inventory_snapshot(conn,retention)


def _check_inventory_snapshot(conn,retention):
    rows=conn.execute("SELECT "+_digest_projection("id")+
        ", CASE WHEN typeof(audit_seq)='integer' THEN audit_seq END AS audit_seq"
        " FROM synthetic_fhir_reports LIMIT ?",(MAX_RECORDS+1,)).fetchall()
    if len(rows)>MAX_RECORDS:
        raise access.AccessDenied("synthetic assessment record limit")
    live={_identity(r["id"]):r["audit_seq"] for r in rows}
    deleted=retention.tombstones(conn)
    gone={r["id"] for r in deleted}
    by_id={}
    for e in conn.execute("SELECT "+_digest_projection("object_id")+
                          ",seq FROM audit WHERE action=? AND outcome='ok'",(EVENT,)):
        ident=_identity(e["object_id"])
        if ident in by_id or len(by_id)>=len(live)+len(gone):
            raise access.AccessDenied("synthetic assessment inventory differs from audit history")
        by_id[ident]=e["seq"]
    if (len(live)!=len(rows) or set(live)&gone or set(live)|gone!=set(by_id)
            or any(type(seq) is not int or seq!=by_id[ident] for ident,seq in live.items())):
        raise access.AccessDenied("synthetic assessment inventory differs from audit history")
    return deleted


def _projection():
    return (_digest_projection("id")+","+_digest_projection("plan_id")+
            ",CASE WHEN typeof(payload)='text' AND length(CAST(payload AS BLOB)) BETWEEN 1 AND ?"
            " THEN CAST(payload AS BLOB) END AS payload,"
            " CASE WHEN typeof(audit_seq)='integer' THEN audit_seq END AS audit_seq")


def _normalized(row):
    if row is None:
        return None
    return {"id":_identity(row["id"]),"plan_id":_identity(row["plan_id"]),
            "payload":row["payload"],"audit_seq":row["audit_seq"]}


def _row(conn,identifier):
    ident=manual._identifier(identifier,digest=True)
    return _normalized(conn.execute("SELECT "+_projection()+
        " FROM synthetic_fhir_reports WHERE id=?",(MAX_STORED_BYTES,ident)).fetchone())


def _rows(conn,*,audit_order=False):
    # Stream one bounded payload at a time; the live roster is separately
    # limited. Never materialize the full collection of private packages.
    ordering="audit_seq" if audit_order else "id"
    query="SELECT "+_projection()+" FROM synthetic_fhir_reports ORDER BY "+ordering+" LIMIT ?"
    for index,row in enumerate(conn.execute(query,(MAX_STORED_BYTES,MAX_RECORDS+1)),1):
        if index>MAX_RECORDS:
            raise access.AccessDenied("synthetic assessment record limit")
        yield _normalized(row)


def submit(directory,actor,plan_id,responses,*,confirmed=False):
    if confirmed is not True:
        raise access.AccessDenied("confirm synthetic input and no real patient data")
    with access.db(directory) as conn:
        setup._actor(conn,actor)
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        setup._actor(conn,actor)
        deleted=_check_inventory(conn)
        p=bridge._buyer_plan(directory,plan_id)
        plan=fhir.build({k:p["plan"]["target"][k] for k in ("name","version")})
        package=fhir.package(plan,responses)
        doc={"schema":"institution-synthetic-fhir/1","plan_id":plan_id,
             "vendor_id":p["vendor_id"],"submitted_by":actor["user_id"],
             "package":package,"decision_grade":False}
        encoded=buyer_plan._canonical(doc)
        if len(encoded)>MAX_STORED_BYTES:
            raise access.AccessDenied("synthetic assessment storage limit")
        ident=buyer_plan._digest(doc)
        if any(r["id"]==ident or (r["plan_id"]==plan_id and r["report_digest"]==package["report"]["digest"]) for r in deleted):
            raise access.AccessDenied("retention-deleted evidence cannot be silently restored")
        old=_row(conn,ident)
        if old:
            _read(directory,conn,old)
            return ident
        if conn.execute("SELECT count(*) FROM synthetic_fhir_reports").fetchone()[0]>=MAX_RECORDS:
            raise access.AccessDenied("synthetic assessment record limit")
        access._audit(conn,actor["user_id"],EVENT,ident)
        seq=conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute("INSERT INTO synthetic_fhir_reports VALUES(?,?,?,?)",
                     (ident,plan_id,encoded.decode("utf-8"),seq))
        return ident


def _read(directory,conn,row):
    try:
        raw=row["payload"]
        # Accept the previous private helper's TEXT input as well as the
        # new SQL-bounded byte projection. Existing v1 writers are canonical.
        if isinstance(raw,str):
            raw=raw.encode("utf-8")
        if not isinstance(raw,bytes) or not 1<=len(raw)<=MAX_STORED_BYTES:
            raise ValueError("invalid bounded payload")
        doc=json.loads(raw.decode("utf-8"))
        if (not isinstance(doc,dict) or buyer_plan._canonical(doc)!=raw
                or set(doc)!={"schema","plan_id","vendor_id","submitted_by","package","decision_grade"}
                or doc["schema"]!="institution-synthetic-fhir/1"
                or doc["decision_grade"] is not False
                or buyer_plan._digest(doc)!=_identity(row["id"])
                or doc["plan_id"]!=_identity(row["plan_id"])):
            raise ValueError("noncanonical or mismatched payload")
    except (ValueError,TypeError,KeyError,RecursionError) as exc:
        raise access.AccessDenied("synthetic report integrity mismatch") from exc
    audit=conn.execute("SELECT seq, CASE WHEN typeof(actor)='text' AND length(CAST(actor AS BLOB)) BETWEEN 1 AND 64"
                      " THEN CAST(actor AS BLOB) END AS actor FROM audit"
                      " WHERE action=? AND object_id=? AND outcome='ok' LIMIT 2",
                      (EVENT,row["id"])).fetchall()
    try:
        actor=manual._identifier(doc["submitted_by"])
    except (ValueError,TypeError) as exc:
        raise access.AccessDenied("synthetic report audit mismatch") from exc
    if len(audit)!=1 or audit[0]["seq"]!=row["audit_seq"] or audit[0]["actor"]!=actor.encode("ascii"):
        raise access.AccessDenied("synthetic report audit mismatch")
    p=buyer_plan.load(directory,row["plan_id"],include_freshness=False)
    if (p["vendor_id"]!=doc["vendor_id"] or {k:p["plan"]["target"][k] for k in ("name","version")}!=doc["package"]["plan"]["target"]):
        raise access.AccessDenied("saved buyer plan mismatch")
    fhir.verify(doc["package"])
    try:
        bridge._buyer_plan(directory,row["plan_id"])
        current=True
    except (ValueError,RuntimeError,OSError,KeyError,TypeError):
        current=False
    return {**doc,"id":row["id"],"scope_current":current}


def detail(directory,actor,identifier):
    with access.db(directory) as conn:
        setup._actor(conn,actor)
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        setup._actor(conn,actor)
        _check_inventory(conn)
        row=_row(conn,identifier)
        if not row:
            raise access.AccessDenied("unknown synthetic assessment")
        result=_read(directory,conn,row)
        access._audit(conn,actor["user_id"],"synthetic-fhir-assessment-opened",identifier)
        return result


def inventory(directory,actor):
    from . import institution_committee as committee
    with access.db(directory) as conn:
        committee._actor(conn,actor)
        _schema(conn)
        if not conn.in_transaction:
            conn.execute("BEGIN")
        committee._actor(conn,actor)
        deleted=_check_inventory(conn)
        result=[]
        for row in _rows(conn,audit_order=True):
            item={"id":row["id"],"state":"unavailable","synthetic":True,"decision_grade":False}
            try:
                d=_read(directory,conn,row)
                report=d["package"]["report"]
                item.update(state="current" if d["scope_current"] else "stale",vendor_id=d["vendor_id"],
                            plan_id=d["plan_id"],target_version=report["target"]["version"],summary=report["summary"],
                            report_digest=report["digest"])
            except (ValueError,RuntimeError,OSError,KeyError,TypeError,AttributeError):
                pass
            result.append(item)
        result.extend(deleted)
        return result
