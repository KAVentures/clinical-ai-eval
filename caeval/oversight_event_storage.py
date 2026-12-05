"""Shared bounded SQLite reader for protected audit event histories.

The standalone and institution-native ledgers store the same canonical
event bytes in two fixed table layouts. A physical row's index, affinity
and claimed size are not trusted. This module never executes user-supplied
SQL, interprets a clinical result, authenticates an actor or authorizes a
write. Callers retain transaction and external checkpoint authority.
"""
from . import oversight_audit as audit

SOURCES = {
    "standalone": ("events", False),
    "native": ("protected_native_audit_events", True),
}


def _scope(source, study):
    audit._require(isinstance(source, str) and source in SOURCES,
                   "unsupported protected event storage source")
    table, scoped = SOURCES[source]
    if scoped:
        # The real native caller already verifies its study identifier.
        # This reader also serves synthetic/isolated storage tests; the
        # exact opaque token is always passed as a bound SQL parameter.
        return table, " WHERE study=?", (audit._token(study),)
    audit._require(study is None, "standalone event storage cannot select a study")
    return table, "", ()


def read(conn, source, *, study=None, expected_count=None, expected_bytes=None,
         max_events, max_event_bytes, max_history_bytes, decode, require=audit._require):
    """Read only a bounded canonical history, never an unbounded BLOB roster.

    First inspect storage classes, byte lengths and cardinality without
    returning private event data. Then stream SQL-capped payloads and
    recheck their sequence, sizes, digest and total before decoding. The
    second pass also protects a read-only offline caller whose database
    changes between queries; it is not a substitute for a transaction
    or an independently pinned replay of the resulting history.

    The two table names and query shapes are fixed in this module.
    Limits and the canonical decoder are trusted application parameters.
    """
    table, where, params = _scope(source, study)
    native = source == "native"
    count_message = ("native protected audit event count mismatch" if native
                     else "invalid ledger history size")
    record_message = ("invalid native study event record" if native
                      else "invalid ledger event record")
    bytes_message = ("native study event byte limit exceeded" if native
                     else "invalid ledger history size")
    total_message = ("native study event byte count mismatch" if native
                     else "ledger event byte count changed")
    digest_message = ("native event digest index mismatch" if native
                      else "database digest differs from event")
    for limit in (max_events, max_event_bytes, max_history_bytes):
        require(type(limit) is int and limit > 0, "invalid trusted event storage limit")
    if expected_count is not None:
        require(type(expected_count) is int and 1 <= expected_count <= max_events,
                count_message)
    if expected_bytes is not None:
        require(type(expected_bytes) is int and 1 <= expected_bytes <= max_history_bytes,
                bytes_message)

    metadata = conn.execute(
        "SELECT CASE WHEN typeof(seq)='integer' THEN seq END AS seq,"
        " typeof(digest) AS digest_type,length(CAST(digest AS BLOB)) AS digest_length,"
        " typeof(event) AS event_type,length(event) AS event_length"
        " FROM " + table + where + " ORDER BY seq LIMIT ?",
        (*params, max_events + 1)).fetchall()
    count = len(metadata)
    require(1 <= count <= max_events and (expected_count is None or count == expected_count),
            count_message)
    total = 0
    lengths = []
    for sequence, item in enumerate(metadata, 1):
        seq, digest_type, digest_length, event_type, size = item
        require(seq == sequence, record_message if native else "database sequence gap")
        require(digest_type == "text" and digest_length == 64
                and event_type == "blob" and type(size) is int
                and 1 <= size <= max_event_bytes, record_message)
        total += size
        require(total <= max_history_bytes, bytes_message)
        lengths.append(size)
    require(expected_bytes is None or total == expected_bytes, total_message)

    # Guard the SQL result itself, including text containing NULs, even
    # if rows change after metadata inspection. An SQL LIMIT alone
    # would not bound the number of bytes returned by one record.
    rows = conn.execute(
        "SELECT CASE WHEN typeof(seq)='integer' THEN seq END AS seq,"
        " CASE WHEN typeof(digest)='text' AND length(CAST(digest AS BLOB))=64"
        " THEN CAST(digest AS BLOB) END AS digest,"
        " CASE WHEN typeof(event)='blob' AND length(event) BETWEEN 1 AND ?"
        " THEN event END AS event"
        " FROM " + table + where + " ORDER BY seq LIMIT ?",
        (max_event_bytes, *params, max_events + 1))
    events = []
    actual_bytes = 0
    for sequence, item in enumerate(rows, 1):
        seq, digest_bytes, content = item
        require(sequence <= count and seq == sequence
                and isinstance(content, bytes)
                and len(content) == lengths[sequence - 1], record_message)
        # SQLite TEXT may contain malformed UTF-8. Retrieve bounded bytes\n        # instead of letting the driver decode untrusted text (and expose\n        # the offending value in an OperationalError). Non-ASCII replacement\n        # characters cannot satisfy the canonical lowercase hex pattern.\n        digest = (digest_bytes.decode("ascii", errors="replace")\n                  if isinstance(digest_bytes, bytes) else None)\n        require(isinstance(digest, str) and audit.HEX.fullmatch(digest) is not None,
                digest_message)
        actual_bytes += len(content)
        require(actual_bytes <= total and actual_bytes <= max_history_bytes, bytes_message)
        event = decode(content)
        require(isinstance(event, dict) and event.get("sha256") == digest, digest_message)
        events.append(event)
    require(len(events) == count, count_message)
    require(actual_bytes == total, total_message)
    return events
