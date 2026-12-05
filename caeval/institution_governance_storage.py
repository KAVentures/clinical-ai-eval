"""Fixed-schema native research ledger helpers for governance and longitudinal records.

All table and column identifiers are selected from this code-defined roster.
The checks detect persistence faults, ambiguous stored material and inconsistent
audit linkage; they do not prove clinical validity or defeat a hostile admin.
"""
from . import diagnostic_imaging as d, institution_access as access
from . import institution_worker_write as writes

TABLES={
    "matched_version_regressions":("id","kind","baseline","successor","payload","actor","audit_seq"),
    "hospital_referral_policies":("id","programme","vendor","payload","digest","actor","audit_seq"),
    "hospital_referral_snapshots":("policy","payload","digest","actor","audit_seq"),
    "hospital_referral_ratings":("policy","gate","payload","digest","actor","audit_seq"),
    "hospital_referral_decisions":("policy","payload","digest","actor","audit_seq"),
}
_PAYLOAD="""CASE WHEN typeof(payload)='text'
    AND length(CAST(payload AS BLOB)) BETWEEN 1 AND ?
    THEN CAST(payload AS BLOB) END AS payload"""


def audit(conn,actor,action,obj):
    from . import unified_assessment as u
    return writes.audit(conn,actor["user_id"],action,obj,
                        append=lambda:u._audit(conn,actor,action,obj))


def insert(conn,table,values):
    cols=TABLES[table]
    expected=tuple(values)
    if len(cols)!=len(expected):
        raise access.AccessDenied("invalid governance record fields")
    raw=expected[cols.index("payload")]
    if not isinstance(raw,str) or not 1<=len(raw.encode("utf-8"))<=d.MAX_FILE:
        raise access.AccessDenied("governance payload exceeds storage limit")
    def verify():
        row=conn.execute("SELECT "+",".join(cols)+" FROM "+table+" WHERE audit_seq=?",
                         (expected[-1],)).fetchone()
        return row is not None and tuple(row)==expected
    writes.one(conn,"INSERT INTO "+table+"("+",".join(cols)+") VALUES("+",".join("?" for _ in cols)+")",
               expected,verify,label="governance record "+table)


def rows(conn,table,maximum,*,value=None):
    cols=TABLES[table]
    projection=",".join(_PAYLOAD if col=="payload" else col for col in cols)
    query="SELECT "+projection+" FROM "+table
    args=(d.MAX_FILE,)
    if value is not None:
        query+=" WHERE "+cols[0]+"=?"
        args+=(value,)
    items=conn.execute(query+" ORDER BY audit_seq LIMIT ?",args+(maximum+1,)).fetchall()
    if len(items)>maximum:
        raise access.AccessDenied("governance record inventory exceeds limit")
    return items


def single(conn,table,value):
    items=rows(conn,table,1,value=value)
    return items[0] if items else None


def payload(raw):
    try:
        value=d._decode(raw)
        if not isinstance(value,dict):
            raise ValueError("invalid native governance payload")
        return value
    except (ValueError,TypeError,RecursionError) as exc:
        raise access.AccessDenied("invalid or oversized governance payload") from exc


def inventory(conn,table,event,keys,maximum):
    if any(key not in TABLES[table] for key in keys):
        raise access.AccessDenied("invalid governance audit projection")
    fields=",".join(dict.fromkeys(("audit_seq","actor",*keys)))
    records=conn.execute("SELECT "+fields+" FROM "+table+" LIMIT ?",(maximum+1,)).fetchall()
    events=conn.execute("SELECT seq,actor,object_id FROM audit WHERE action=? AND outcome='ok' LIMIT ?",
                        (event,maximum+1)).fetchall()
    if len(records)>maximum or len(events)>maximum:
        raise access.AccessDenied("governance audit inventory exceeds limit")
    if any(type(r["audit_seq"]) is not int or r["audit_seq"]<=0 or not isinstance(r["actor"],str)
           or any(not isinstance(r[k],str) for k in keys) for r in records):
        raise access.AccessDenied("invalid governance audit fields")
    expected={(r["audit_seq"],r["actor"],":".join(r[k] for k in keys)) for r in records}
    actual={(r["seq"],r["actor"],r["object_id"]) for r in events}
    if len(expected)!=len(records) or len(actual)!=len(events) or expected!=actual:
        raise access.AccessDenied("governance audit inventory mismatch")
