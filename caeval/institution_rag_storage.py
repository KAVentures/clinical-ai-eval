"""Fixed native storage boundary for synthetic RAG and grounding research.

The checks establish transactional consistency and bounded replay, not
independent model execution, clinical validation, or administrator isolation.
"""
from . import diagnostic_imaging as d, institution_access as access
from . import institution_worker_write as writes

TABLES={
    "institution_rag_studies":("id","plan_id","payload","actor","audit_seq"),
    "institution_rag_reports":("study","digest","payload","actor","audit_seq"),
    "rag_grounding_studies":("id","payload","digest","actor","audit_seq"),
    "rag_grounding_traces":("study","item","payload","digest","actor","audit_seq"),
    "rag_grounding_reviews":("study","item","payload","digest","actor","audit_seq"),
    "rag_grounding_seals":("study","digest","actor","audit_seq"),
    "rag_grounding_collection_receipts":("study","item","payload","digest","actor","audit_seq"),
    "rag_paired_analysis_plans":("study","payload","digest","actor","audit_seq"),
}
_PAYLOAD="""CASE WHEN typeof(payload)='text'
    AND length(CAST(payload AS BLOB)) BETWEEN 1 AND ?
    THEN CAST(payload AS BLOB) END AS payload"""


def audit(conn,actor,action,obj):
    # Preserve the unified service's audit callback contract.
    from . import unified_assessment as u
    return writes.audit(conn,actor["user_id"],action,obj,
                        append=lambda:u._audit(conn,actor,action,obj))


def insert(conn,table,values):
    cols=TABLES[table]
    expected=tuple(values)
    if len(cols)!=len(expected):
        raise access.AccessDenied("invalid RAG record fields")
    if "payload" in cols:
        raw=expected[cols.index("payload")]
        if not isinstance(raw,str) or not 1<=len(raw.encode("utf-8"))<=d.MAX_FILE:
            raise access.AccessDenied("RAG payload exceeds storage limit")
    def verify():
        row=conn.execute("SELECT "+",".join(cols)+" FROM "+table+" WHERE audit_seq=?",
                         (expected[-1],)).fetchone()
        return row is not None and tuple(row)==expected
    writes.one(conn,"INSERT INTO "+table+"("+",".join(cols)+") VALUES("+",".join("?" for _ in cols)+")",
               expected,verify,label="RAG record "+table)


def rows(conn,table,value,maximum):
    cols=TABLES[table]
    if "payload" not in cols:
        raise access.AccessDenied("invalid RAG payload projection")
    projection=",".join(_PAYLOAD if col=="payload" else col for col in cols)
    items=conn.execute("SELECT "+projection+" FROM "+table+" WHERE "+cols[0]+"=? ORDER BY audit_seq LIMIT ?",
                       (d.MAX_FILE,value,maximum+1)).fetchall()
    if len(items)>maximum:
        raise access.AccessDenied("RAG record inventory exceeds limit")
    return items


def payload(raw):
    try:
        value=d._decode(raw)
        if not isinstance(value,dict):
            raise ValueError("invalid native RAG payload")
        return value
    except (ValueError,TypeError,RecursionError) as exc:
        raise access.AccessDenied("invalid or oversized RAG payload") from exc


def inventory(conn,table,event,keys,maximum):
    if any(key not in TABLES[table] for key in keys):
        raise access.AccessDenied("invalid RAG audit projection")
    fields=",".join(dict.fromkeys(("audit_seq","actor",*keys)))
    records=conn.execute("SELECT "+fields+" FROM "+table+" LIMIT ?",(maximum+1,)).fetchall()
    events=conn.execute("SELECT seq,actor,object_id FROM audit WHERE action=? AND outcome='ok' LIMIT ?",
                        (event,maximum+1)).fetchall()
    if len(records)>maximum or len(events)>maximum:
        raise access.AccessDenied("RAG audit inventory exceeds limit")
    if any(type(r["audit_seq"]) is not int or r["audit_seq"]<=0 or not isinstance(r["actor"],str)
           or any(not isinstance(r[k],str) for k in keys) for r in records):
        raise access.AccessDenied("invalid RAG audit fields")
    expected={(r["audit_seq"],r["actor"],":".join(r[k] for k in keys)) for r in records}
    actual={(r["seq"],r["actor"],r["object_id"]) for r in events}
    if len(expected)!=len(records) or len(actual)!=len(events) or expected!=actual:
        raise access.AccessDenied("RAG audit inventory mismatch")
