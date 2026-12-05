"""Exact local queue transitions at the worker's execution boundary.

The caller holds the write transaction and owns commit/rollback. Refusing
unexpected SQLite writes is defense in depth, not isolation from hostile
database or operating system administrators.
"""
from . import buyer_agent as buyer

_CONTRACTS={
    "evaluation":("jobs","status","result"),
    "collection":("collections","state","receipt"),
}


def check_running(conn,kind,identifier,claimed_row):
    """Check the exact committed claim, without spanning network I/O."""
    if kind not in _CONTRACTS:
        raise buyer.BuyerError("unknown worker queue")
    table,state,_=_CONTRACTS[kind]
    current=conn.execute("SELECT * FROM "+table+" WHERE id=?",(identifier,)).fetchone()
    if current is None or current[state]!="running" or dict(current)!=claimed_row:
        raise buyer.BuyerError("running queue claim or binding changed")
    return current


def transition(conn,kind,identifier,previous,next_state,*,serialized=None,claimed_row=None):
    if kind not in _CONTRACTS or not conn.in_transaction:
        raise buyer.BuyerError("queue transition requires an explicit transaction")
    table,state,payload=_CONTRACTS[kind]
    before=(check_running(conn,kind,identifier,claimed_row) if claimed_row is not None
            else conn.execute("SELECT * FROM "+table+" WHERE id=?",(identifier,)).fetchone())
    if before is None or before[state]!=previous:
        raise buyer.BuyerError("queue state changed before transition")
    if previous=="queued" and next_state=="running" and serialized is None:
        sql="UPDATE "+table+" SET "+state+"=?,started_at=CURRENT_TIMESTAMP WHERE id=? AND "+state+"=?"
        args=(next_state,identifier,previous)
        mutable={state,"started_at"}
        stamp="started_at"
    elif previous=="running" and next_state in (("completed","failed") if kind=="evaluation" else
                                                   ("complete_unscored","incomplete","failed")) and isinstance(serialized,str):
        sql="UPDATE "+table+" SET "+state+"=?,"+payload+"=?,finished_at=CURRENT_TIMESTAMP WHERE id=? AND "+state+"=?"
        args=(next_state,serialized,identifier,previous)
        mutable={state,payload,"finished_at"}
        stamp="finished_at"
    else:
        raise buyer.BuyerError("unsupported worker queue transition")
    initial=conn.total_changes
    if conn.execute(sql,args).rowcount!=1:
        raise buyer.BuyerError("queue transition was not applied exactly once")
    after=conn.execute("SELECT * FROM "+table+" WHERE id=?",(identifier,)).fetchone()
    if (after is None or after[state]!=next_state or not isinstance(after[stamp],str)
            or not after[stamp] or (serialized is not None and after[payload]!=serialized)
            or any(after[k]!=before[k] for k in before.keys() if k not in mutable)
            or conn.total_changes-initial!=1):
        raise buyer.BuyerError("queue transition changed unexpected records or bindings")
    return dict(after)
