"""SQLite snapshot scope for read-only protected metadata inspections.

This is not a database authorization boundary or a live-workspace backup
protocol. It only prevents one logical inventory from mixing SQLite read
snapshots, while respecting an existing caller-owned transaction.
"""
from contextlib import contextmanager


@contextmanager
def read_snapshot(conn):
    """Reuse the caller's transaction or own a temporary read transaction.

    A deferred BEGIN acquires a consistent read snapshot at the first
    database read. End only a transaction opened here, including on an
    exception. Explicit SQL ROLLBACK also works with Python 3.12's
    autocommit=True connections. Inventory callers must not perform
    writes or end the transaction inside this scope.
    """
    owns_transaction = not conn.in_transaction
    if owns_transaction:
        conn.execute("BEGIN")
    try:
        yield
    finally:
        if owns_transaction:
            conn.execute("ROLLBACK")
