"""Shared fixed-contract storage for institutional native evidence ledgers.

Callers choose a code-defined table roster, maximum row count, and event
contract; no SQL identifiers are obtained from user-supplied payloads.
These checks detect storage failures and inconsistent audit linkage,
not clinical truth or compromise by a hostile database administrator.
"""
from types import MappingProxyType
from . import diagnostic_imaging as d, institution_access as access
from . import institution_worker_write as writes

MAX_METADATA_BYTES=1024
MAX_SNAPSHOT_BYTES=64*1024*1024
_ALL=object()
_PAYLOAD="""CASE WHEN typeof(payload)='text'
    AND length(CAST(payload AS BLOB)) BETWEEN 1 AND ?
    THEN CAST(payload AS BLOB) END AS payload"""


def unified_audit(conn,actor,action,obj):
    from . import unified_assessment as u
    return writes.audit(conn,actor["user_id"],action,obj,
                        append=lambda:u._audit(conn,actor,action,obj))


def _text_projection(col):
    return ("CASE WHEN typeof("+col+")='text' AND length(CAST("+col+
            " AS BLOB)) BETWEEN 1 AND "+str(MAX_METADATA_BYTES)+
            " THEN CAST("+col+" AS BLOB) END AS "+col)


def _metadata(row,fields,label):
    result={}
    for col in fields:
        value=row[col]
        if col in ("audit_seq","seq"):
            if type(value) is not int or value<=0:
                raise access.AccessDenied(label+" invalid audit sequence")
        elif col!="payload":
            try:
                value=value.decode("utf-8")
            except (AttributeError,UnicodeError) as exc:
                raise access.AccessDenied(label+" invalid bounded metadata") from exc
        result[col]=value
    return result


class Ledger:
    def __init__(self,tables,label):
        self.tables=MappingProxyType({name:tuple(cols) for name,cols in tables.items()})
        self.label=label

    def _columns(self,table):
        try:
            return self.tables[table]
        except KeyError as exc:
            raise access.AccessDenied(self.label+" unknown storage table") from exc

    def insert(self,conn,table,values):
        cols=self._columns(table)
        expected=tuple(values)
        if len(cols)!=len(expected):
            raise access.AccessDenied(self.label+" invalid record fields")
        for col,value in zip(cols,expected):
            if col=="audit_seq":
                valid=type(value) is int and value>0
            else:
                limit=d.MAX_FILE if col=="payload" else MAX_METADATA_BYTES
                valid=isinstance(value,str) and 1<=len(value.encode("utf-8"))<=limit
            if not valid:
                raise access.AccessDenied(self.label+" record exceeds storage bounds")
        def verify():
            row=conn.execute("SELECT "+",".join(cols)+" FROM "+table+" WHERE audit_seq=?",
                             (expected[-1],)).fetchone()
            return row is not None and all(type(a) is type(b) and a==b for a,b in zip(row,expected))
        writes.one(conn,"INSERT INTO "+table+"("+",".join(cols)+") VALUES("+",".join("?" for _ in cols)+")",
                   expected,verify,label=self.label+" record "+table)

    def rows(self,conn,table,maximum,*,value=_ALL,secondary=None):
        cols=self._columns(table)
        if "payload" not in cols or type(maximum) is not int or maximum<1:
            raise access.AccessDenied(self.label+" invalid storage projection")
        projection=",".join(_PAYLOAD if col=="payload" else col if col=="audit_seq"
                            else _text_projection(col) for col in cols)
        query="SELECT "+projection+" FROM "+table
        args=(d.MAX_FILE,)
        if value is not _ALL:
            if not isinstance(value,str) or not 1<=len(value.encode("utf-8"))<=MAX_METADATA_BYTES:
                raise access.AccessDenied(self.label+" invalid record lookup")
            query+=" WHERE "+cols[0]+"=?"
            args+=(value,)
        if secondary is not None:
            if value is _ALL or not isinstance(secondary,tuple) or len(secondary)!=2:
                raise access.AccessDenied(self.label+" invalid secondary lookup")
            key,selected=secondary
            if (not isinstance(key,str) or key not in cols[1:] or key in ("payload","audit_seq")
                    or not isinstance(selected,str) or not 1<=len(selected.encode("utf-8"))<=MAX_METADATA_BYTES):
                raise access.AccessDenied(self.label+" invalid secondary lookup")
            query+=" AND "+key+"=?"
            args+=(selected,)
        result=[]
        total=0
        for row in conn.execute(query+" ORDER BY audit_seq LIMIT ?",args+(maximum+1,)):
            if len(result)>=maximum:
                raise access.AccessDenied(self.label+" record inventory exceeds limit")
            raw=row["payload"]
            if isinstance(raw,bytes):
                total+=len(raw)
            if total>MAX_SNAPSHOT_BYTES:
                raise access.AccessDenied(self.label+" aggregate payload exceeds limit")
            result.append(_metadata(row,cols,self.label))
        return result

    def single(self,conn,table,value,*,secondary=None):
        rows=self.rows(conn,table,1,value=value,secondary=secondary)
        return rows[0] if rows else None

    def payload(self,raw):
        try:
            value=d._decode(raw)
            if not isinstance(value,dict):
                raise ValueError("invalid native payload")
            return value
        except (ValueError,TypeError,RecursionError) as exc:
            raise access.AccessDenied("invalid or oversized "+self.label+" payload") from exc

    def inventory(self,conn,table,event,keys,maximum):
        cols=self._columns(table)
        if any(key not in cols or key=="payload" for key in keys) or type(maximum) is not int or maximum<1:
            raise access.AccessDenied(self.label+" invalid audit projection")
        fields=tuple(dict.fromkeys(("audit_seq","actor",*keys)))
        projection=",".join(k if k=="audit_seq" else _text_projection(k) for k in fields)
        records=conn.execute("SELECT "+projection+" FROM "+table+" LIMIT ?",(maximum+1,)).fetchall()
        event_fields=("seq","actor","object_id")
        event_projection=",".join(k if k=="seq" else _text_projection(k) for k in event_fields)
        events=conn.execute("SELECT "+event_projection+" FROM audit WHERE action=? AND outcome='ok' LIMIT ?",
                            (event,maximum+1)).fetchall()
        if len(records)>maximum or len(events)>maximum:
            raise access.AccessDenied(self.label+" audit inventory exceeds limit")
        expected=set()
        actual=set()
        for row in records:
            r=_metadata(row,fields,self.label)
            expected.add((r["audit_seq"],r["actor"],":".join(r[k] for k in keys)))
        for row in events:
            r=_metadata(row,event_fields,self.label)
            actual.add((r["seq"],r["actor"],r["object_id"]))
        if len(expected)!=len(records) or len(actual)!=len(events) or expected!=actual:
            raise access.AccessDenied(self.label+" audit inventory mismatch")
