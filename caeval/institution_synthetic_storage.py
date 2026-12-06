"""Bounded native storage and exact replay for synthetic interoperability evidence.

The three modality services retain their original clinical-fixture engines,
schemas, permissions, and public outputs. This shared storage boundary only
validates native identities, canonical bytes, saved plan bindings and audit
associations; it does not establish clinical validity or authorize deployment.
"""
import json

from . import (buyer_plan, buyer_manual as manual, institution_access as access,
               research_buyer_coverage as bridge)
from .oversight_inventory_snapshot import read_snapshot

CONTRACTS={
    "fhir":("synthetic_fhir_reports","synthetic-fhir-assessment-recorded",
            "institution-synthetic-fhir/1"),
    "hl7":("synthetic_hl7_reports","synthetic-hl7-assessment-recorded",
           "institution-synthetic-hl7/1"),
    "image_text":("synthetic_image_text_reports","synthetic-image-text-assessment-recorded",
                  "institution-synthetic-image-text/1"),
}


def _contract(kind):
    if not isinstance(kind,str) or kind not in CONTRACTS:
        raise access.AccessDenied("unknown native synthetic evidence ledger")
    return CONTRACTS[kind]


def _digest_projection(name):
    if name not in ("id","plan_id","object_id"):
        raise access.AccessDenied("unknown synthetic identity projection")
    return ("CASE WHEN typeof("+name+")='text' AND length(CAST("+name+" AS BLOB))=64"
            " THEN CAST("+name+" AS BLOB) END AS "+name)


def _identity(raw):
    try:
        if isinstance(raw,bytes):
            raw=raw.decode("ascii")
        return manual._identifier(raw,digest=True)
    except (ValueError,TypeError) as exc:
        raise access.AccessDenied("invalid synthetic assessment identity") from exc


def check_inventory(conn,kind,max_records,*,deleted_reader=None):
    """Check one stable native snapshot; FHIR alone supports retained deletions."""
    with read_snapshot(conn):
        return check_snapshot(conn,kind,max_records,deleted_reader=deleted_reader)


def check_snapshot(conn,kind,max_records,*,deleted_reader=None):
    table,event,_=_contract(kind)
    if deleted_reader is not None and kind!="fhir":
        raise access.AccessDenied("synthetic deletion history is not supported for this ledger")
    rows=conn.execute("SELECT "+_digest_projection("id")+
        ", CASE WHEN typeof(audit_seq)='integer' THEN audit_seq END AS audit_seq"
        " FROM "+table+" LIMIT ?",(max_records+1,)).fetchall()
    if len(rows)>max_records:
        raise access.AccessDenied("synthetic assessment record limit")
    live={_identity(r["id"]):r["audit_seq"] for r in rows}
    deleted=deleted_reader(conn) if deleted_reader is not None else []
    gone={_identity(r["id"]) for r in deleted}
    by_id={}
    for e in conn.execute("SELECT "+_digest_projection("object_id")+
                          ",seq FROM audit WHERE action=? AND outcome='ok'",(event,)):
        ident=_identity(e["object_id"])
        if ident in by_id or len(by_id)>=len(live)+len(gone):
            raise access.AccessDenied("synthetic assessment inventory differs from audit history")
        by_id[ident]=e["seq"]
    if (len(live)!=len(rows) or len(gone)!=len(deleted)
            or set(live)&gone or set(live)|gone!=set(by_id)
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


def row(conn,kind,identifier,max_bytes):
    table,_,_=_contract(kind)
    ident=manual._identifier(identifier,digest=True)
    return _normalized(conn.execute("SELECT "+_projection()+
        " FROM "+table+" WHERE id=?",(max_bytes,ident)).fetchone())


def rows(conn,kind,max_bytes,max_records,*,audit_order=False):
    """Stream one bounded payload, with fixed table and ordering identifiers."""
    table,_,_=_contract(kind)
    ordering="audit_seq" if audit_order else "id"
    query="SELECT "+_projection()+" FROM "+table+" ORDER BY "+ordering+" LIMIT ?"
    for index,item in enumerate(conn.execute(query,(max_bytes,max_records+1)),1):
        if index>max_records:
            raise access.AccessDenied("synthetic assessment record limit")
        yield _normalized(item)


def read(directory,conn,kind,row,max_bytes,verify):
    """Verify exact native bytes and use only the modality's canonical verifier."""
    _,event,schema=_contract(kind)
    try:
        raw=row["payload"]
        # Accept the previous private helper's TEXT input as well as the
        # SQL-bounded byte projection. Existing v1 writers are canonical.
        if isinstance(raw,str):
            raw=raw.encode("utf-8")
        if not isinstance(raw,bytes) or not 1<=len(raw)<=max_bytes:
            raise ValueError("invalid bounded payload")
        doc=json.loads(raw.decode("utf-8"))
        ident,plan_id=_identity(row["id"]),_identity(row["plan_id"])
        if (not isinstance(doc,dict) or buyer_plan._canonical(doc)!=raw
                or set(doc)!={"schema","plan_id","vendor_id","submitted_by","package","decision_grade"}
                or doc["schema"]!=schema or doc["decision_grade"] is not False
                or buyer_plan._digest(doc)!=ident or doc["plan_id"]!=plan_id):
            raise ValueError("noncanonical or mismatched payload")
    except (ValueError,TypeError,KeyError,RecursionError) as exc:
        raise access.AccessDenied("synthetic report integrity mismatch") from exc
    audit=conn.execute("SELECT seq, CASE WHEN typeof(actor)='text' AND length(CAST(actor AS BLOB)) BETWEEN 1 AND 64"
                      " THEN CAST(actor AS BLOB) END AS actor FROM audit"
                      " WHERE action=? AND object_id=? AND outcome='ok' LIMIT 2",
                      (event,ident)).fetchall()
    try:
        actor=manual._identifier(doc["submitted_by"])
    except (ValueError,TypeError) as exc:
        raise access.AccessDenied("synthetic report audit mismatch") from exc
    if (len(audit)!=1 or type(row["audit_seq"]) is not int
            or audit[0]["seq"]!=row["audit_seq"] or audit[0]["actor"]!=actor.encode("ascii")):
        raise access.AccessDenied("synthetic report audit mismatch")
    p=buyer_plan.load(directory,plan_id,include_freshness=False)
    try:
        if (p["vendor_id"]!=doc["vendor_id"]
                or {k:p["plan"]["target"][k] for k in ("name","version")}!=doc["package"]["plan"]["target"]):
            raise access.AccessDenied("saved buyer plan mismatch")
        verify(doc["package"])
    except (KeyError,TypeError,AttributeError,RecursionError) as exc:
        raise access.AccessDenied("synthetic evidence package malformed") from exc
    try:
        bridge._buyer_plan(directory,plan_id)
        current=True
    except (ValueError,RuntimeError,OSError,KeyError,TypeError):
        current=False
    return {**doc,"id":ident,"scope_current":current}
