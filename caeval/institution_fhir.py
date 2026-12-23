"""Institutional synthetic interoperability ledger, restricted to saved plans."""
from . import (buyer_plan, buyer_manual as manual, institution_access as access,
               institution_setup as setup, research_buyer_coverage as bridge,
               fhir_readiness as fhir)
from . import institution_synthetic_storage as storage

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


def _check_inventory(conn):
    from . import institution_retention as retention
    return storage.check_inventory(conn,"fhir",MAX_RECORDS,deleted_reader=retention.tombstones)


def _check_inventory_snapshot(conn,retention):
    return storage.check_snapshot(conn,"fhir",MAX_RECORDS,deleted_reader=retention.tombstones)


def _row(conn,identifier):
    return storage.row(conn,"fhir",identifier,MAX_STORED_BYTES)


def _rows(conn,*,audit_order=False):
    yield from storage.rows(conn,"fhir",MAX_STORED_BYTES,MAX_RECORDS,audit_order=audit_order)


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
    return storage.read(directory,conn,"fhir",row,MAX_STORED_BYTES,fhir.verify)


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
