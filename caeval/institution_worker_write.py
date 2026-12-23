"""Verify the exact institutional write set before committing worker state.

Callers hold BEGIN IMMEDIATE and own rollback. These checks detect storage
faults and unexpected trigger side effects; they are not a security sandbox
against an administrator who can change the database or application.
"""
from . import institution_access as access


def one(conn,sql,params,verify,*,label):
    """Apply one fixed, caller-supplied SQL mutation and verify its postcondition."""
    if not conn.in_transaction:
        raise access.AccessDenied("institutional worker write requires a transaction")
    before=conn.total_changes
    if conn.execute(sql,params).rowcount!=1:
        raise access.AccessDenied(label+" was not applied exactly once")
    if not verify() or conn.total_changes-before!=1:
        raise access.AccessDenied(label+" changed unexpected records")


def audit(conn,actor,action,object_id,*,append=None,outcome="ok"):
    """Verify a single successful audit append, without trusting lastrowid alone."""
    if not conn.in_transaction:
        raise access.AccessDenied("institutional worker audit requires a transaction")
    previous=conn.execute("SELECT coalesce(max(seq),0) FROM audit").fetchone()[0]
    before=conn.total_changes
    if append is None:
        if outcome=="ok":
            access._audit(conn,actor,action,object_id)
        else:
            access._audit(conn,actor,action,object_id,outcome)
    else:
        append()
    row=conn.execute("SELECT seq,actor,action,object_id,outcome FROM audit"
                     " WHERE seq=last_insert_rowid()").fetchone()
    if (row is None or row[0]<=previous or tuple(row)[1:]!=(actor,action,object_id,outcome)
            or conn.total_changes-before!=1):
        raise access.AccessDenied("institutional worker audit append differs")
    return row[0]
