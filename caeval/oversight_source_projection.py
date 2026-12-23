"""Restricted reviewer-facing source projections for protected holdout studies.

This extends the existing native dataset-integrity bridge. It is not a
second dataset partitioning engine, clinical record system, or unrestricted
DirectoryVault reader. Only exact, independently governed case-as-shown
and candidate-response text is permitted. The native content_sha256 must
have committed to the canonical projection bytes before the holdout
receipt was frozen. No native record identifiers, labels, strata, model
scores or hidden rubric fields appear in the reviewer projection.

Structural validation does not detect PHI, hidden labels embedded in
text, invalid clinical facts or unobserved linkage. An institution must
independently approve the actual data, content, blinding and custody.
"""
import hashlib
import os
from pathlib import Path
import stat

from . import oversight_audit as audit
from . import oversight_audit_cli as native_io
from . import oversight_holdout_bridge as bridge

SCHEMA = "protected-source-projection-roster/1"
SOURCE_SCHEMA = "protected-reviewer-source/1"
MAX_FRAME = 2000
MAX_ITEM_BYTES = 128 * 1024
MAX_TEXT = 48_000
MAX_TOTAL_BYTES = 64 * 1024 * 1024


def _text(value):
    audit._require(isinstance(value, str) and 1 <= len(value) <= MAX_TEXT
                   and bool(value.strip()), "invalid reviewer source text")
    audit._require(all(ord(c) >= 32 or c in "\n\t\r" for c in value)
                   and not any(0xD800 <= ord(c) <= 0xDFFF for c in value),
                   "unsupported reviewer source character")
    return value


def projection(value):
    audit._fields(value, ("schema", "case_as_shown", "candidate_response"),
                  "exact reviewer-facing source fields required")
    audit._require(value["schema"] == SOURCE_SCHEMA, "unsupported reviewer source schema")
    clean = {"schema": SOURCE_SCHEMA, "case_as_shown": _text(value["case_as_shown"]),
             "candidate_response": _text(value["candidate_response"])}
    raw = audit._canonical(clean)
    audit._require(len(raw) <= MAX_ITEM_BYTES, "reviewer source exceeds byte limit")
    return clean


def content_digest(value):
    """Native dataset content_sha256 for this exact reviewer projection."""
    return hashlib.sha256(audit._canonical(projection(value))).hexdigest()


def prepare(manifest, receipt, native_key, opaque_key, metadata, settings,
            holdout_binding, expected_binding, *, governance_basis_sha256):
    """Replay the original keyed holdout bridge and produce a full roster.

    Input keys and native IDs stay in this restricted local process.
    The roster contains only opaque commitments and the content digests
    of the exact permitted reviewer projections. It does not contain
    text. Actual source bytes must be independently checked in custody.
    """
    bridge.verify(manifest, receipt, native_key, opaque_key, metadata, settings,
                  holdout_binding, expected_binding)
    plan = holdout_binding["payload"]["audit_plan"]
    spec = audit.verify_plan(plan, plan["sha256"])
    holdout = bridge._verified_rows(manifest, receipt, native_key)
    audit._require(len(holdout) <= MAX_FRAME, "native source roster exceeds supported frame")
    rows = []
    for row in holdout:
        unit, source = bridge._opaque(opaque_key, receipt["receipt_mac"], row)
        rows.append({"unit_id": unit, "source_sha256": source,
                     "projection_sha256": audit._digest(row["content_sha256"])})
    envelope = audit._seal(SCHEMA, {
        "plan_sha256": plan["sha256"], "scope_sha256": spec["scope_sha256"],
        "holdout_binding_sha256": audit._digest(expected_binding),
        "governance_basis_sha256": audit._digest(governance_basis_sha256),
        "units": sorted(rows, key=lambda x:x["unit_id"]),
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })
    verify(plan, plan["sha256"], envelope, envelope["sha256"])
    return envelope


def verify(plan, expected_plan, roster, expected_roster):
    """Verify exact plan/frame binding and strict roster shape.

    This verifies the structural relationship of a separately pinned
    roster to the plan. It does not independently replay the keyed
    holdout source without the original restricted native manifest and
    keys. Use prepare for that replay. Never trust a self-supplied pin.
    """
    spec = audit.verify_plan(plan, expected_plan)
    p = audit._open(roster, SCHEMA, expected_roster)
    audit._fields(p, ("plan_sha256", "scope_sha256", "holdout_binding_sha256",
                      "governance_basis_sha256", "units", "clinical_validation",
                      "decision_grade", "deployment_authorized"), "invalid source roster")
    audit._require(p["plan_sha256"] == expected_plan and
                   p["scope_sha256"] == spec["scope_sha256"],
                   "source roster does not bind the exact plan")
    audit._digest(p["holdout_binding_sha256"])
    audit._digest(p["governance_basis_sha256"])
    for key in ("clinical_validation", "decision_grade", "deployment_authorized"):
        audit._require(p[key] is False, "source roster cannot establish clinical authority")
    frame = {r["unit_id"]:r["source_sha256"] for r in spec["frame"]}
    audit._require(len(frame) <= MAX_FRAME, "source roster frame limit")
    rows = audit._array(p["units"], len(frame), len(frame))
    indexed = {}
    seen_content = set()
    for row in rows:
        audit._fields(row, ("unit_id", "source_sha256", "projection_sha256"),
                      "invalid source roster row")
        key = audit._token(row["unit_id"])
        source = audit._digest(row["source_sha256"])
        digest = audit._digest(row["projection_sha256"])
        audit._require(key in frame and frame[key] == source and key not in indexed,
                       "source roster differs from exact protected frame")
        audit._require(digest not in seen_content, "repeated reviewer projection content")
        indexed[key] = dict(row)
        seen_content.add(digest)
    audit._require(list(indexed) == sorted(frame), "source roster must be complete and ordered")
    return indexed


def private_root(workspace, value):
    """Require a separately provisioned owner-only POSIX custody root.

    The institution's service account must own the root and all objects.
    The administrator, not an HTTP request, supplies the configured root.
    No symlink in the absolute root path is accepted. OS administrators
    are trusted; this does not implement encryption or protection against
    a malicious service account with access to the private directory.
    """
    audit._require(os.name == "posix" and hasattr(os, "O_NOFOLLOW")
                   and os.open in os.supports_dir_fd,
                   "protected browser source custody requires POSIX directory handles")
    root = Path(value)
    audit._require(root.is_absolute() and ".." not in root.parts and root.is_dir(),
                   "absolute private custody directory required")
    for entry in (root, *root.parents):
        audit._require(not entry.is_symlink(), "linked source custody directory refused")
    actual = root.resolve()
    work = Path(workspace).resolve()
    audit._require(actual != work and actual not in work.parents and work not in actual.parents,
                   "source custody must be separate from native workspace")
    info = actual.stat()
    audit._require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                   and not info.st_mode & 0o077, "source custody must be owner-only")
    return actual


def _read_at(root_fd, digest):
    import json
    name = audit._digest(digest) + ".json"
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os,"O_NONBLOCK",0),
                 dir_fd=root_fd)
    with os.fdopen(fd,"rb") as stream:
        before = os.fstat(stream.fileno())
        audit._require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                       and before.st_uid == os.getuid() and not before.st_mode & 0o077
                       and 1 <= before.st_size <= MAX_ITEM_BYTES+1,
                       "invalid private source object")
        raw = stream.read(MAX_ITEM_BYTES+2)
        after = os.fstat(stream.fileno())
        audit._require(len(raw) == before.st_size and
                       (before.st_size,before.st_mtime_ns,before.st_ctime_ns) ==
                       (after.st_size,after.st_mtime_ns,after.st_ctime_ns),
                       "private source changed during read")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=native_io._unique,
                           parse_constant=native_io._constant)
    except (ValueError,UnicodeError,RecursionError):
        raise audit.AuditError("invalid private source object encoding") from None
    clean = projection(value)
    canonical = audit._canonical(clean)
    audit._require(raw in (canonical, canonical+b"\n") and content_digest(clean) == digest,
                   "private source differs from committed projection")
    return clean, len(raw)


def _open_root(root):
    fd = os.open(root, os.O_RDONLY | os.O_NOFOLLOW | getattr(os,"O_DIRECTORY",0))
    try:
        info = os.fstat(fd)
        audit._require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                       and not info.st_mode & 0o077, "invalid private source directory handle")
    except BaseException:
        os.close(fd)
        raise
    return fd


def load(workspace, root, digest):
    root = private_root(workspace,root)
    fd = _open_root(root)
    try:
        return _read_at(fd,digest)[0]
    finally:
        os.close(fd)


def check_all(workspace, root, plan, expected_plan, roster, expected_roster):
    """Read and verify every committed source, including unsampled units."""
    indexed = verify(plan, expected_plan, roster, expected_roster)
    root = private_root(workspace,root)
    fd = _open_root(root)
    total = 0
    try:
        for unit in sorted(indexed):
            _, size = _read_at(fd,indexed[unit]["projection_sha256"])
            total += size
            audit._require(total <= MAX_TOTAL_BYTES,"source custody byte budget exceeded")
    finally:
        os.close(fd)
    return {"verified_objects":len(indexed),"verified_bytes":total,
            "roster_sha256":expected_roster,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False}
