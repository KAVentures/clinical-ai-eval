"""Single stopped-workspace checkpoint of canonical protected native metadata.

This is an allowlisted collection of existing inventory commitments, not
another ledger. No source package, case text, actor identity, signing
key, outcome, review statement or clinical finding is returned. The
checkpoint is not a trusted external attestation; retain the expected
digest independently. The operator must stop all services and workers.
"""
import argparse
from pathlib import Path
import sqlite3
import sys

from . import oversight_audit as audit
from .oversight_inventory_snapshot import read_snapshot

SCHEMA="protected-native-combined-inventory-checkpoint/1"
MAX_BYTES=16384
MAX_COUNT=2**63-1
FLAGS=("clinical_validation","decision_grade","deployment_authorized")

# Fixed count fields are intentionally not generalized to arbitrary
# payload keys. Individual inventory digests bind the full canonical
# native metadata, which remains in the workspace.
GROUPS=(
    ("replay_associations",("protected_replay_associations","protected_replay_association_events"),
     "protected-native-replay-inventory/1",("association_count","event_count")),
    ("physician_studies",("protected_native_audit_studies","protected_native_audit_events","protected_native_audit_reviewers"),
     "protected-native-audit-inventory/1",("study_count","event_count","event_bytes")),
    ("source_delivery",("protected_native_source_rosters","protected_native_source_deliveries"),
     "protected-native-source-inventory/1",("study_count","first_delivery_count")),
    ("study_registration",("protected_native_study_replay_locks",),
     "protected-native-study-replay-registration-inventory/1",("registration_count",)),
    ("committee_release",("protected_committee_releases","protected_committee_retractions"),
     "protected-committee-release-inventory/1",("release_count","retraction_count")),
    ("federation_registration",("protected_federation_buyer_locks","protected_federation_buyer_links"),
     "protected-native-federation-lock-inventory/1",("registration_count","consumed_count")),
    ("custody_review",("protected_custody_review_plans","protected_custody_review_reports","protected_custody_review_withdrawals"),
     "protected-native-custody-review-inventory/1",("registration_count","report_count","withdrawal_count")),
    ("custody_holds",("protected_custody_hold_events",),
     "protected-native-custody-hold-inventory/1",("association_count","event_count","active_hold_count")),
)


def _inspectors():
    from . import oversight_institution_inventory as replay
    from . import oversight_native_audit_inventory as physician
    from . import oversight_native_source as source
    from . import oversight_native_study_lock as study
    from . import oversight_committee_release as committee
    from . import oversight_native_federation_lock as federation
    from . import oversight_native_custody_registry as custody
    from . import oversight_native_custody_holds as holds
    return (replay.inspect_connection,physician.inspect_connection,source.inspect_connection,
            study.inspect_connection,committee.inspect_connection,federation.inspect_connection,
            custody.inspect_connection,holds.inspect_connection)


def _row(name,tables,schema,count_fields,existing,envelope):
    p=audit._open(envelope,schema,envelope["sha256"])
    audit._require(all(p[k] is False for k in FLAGS),"unsupported protected inventory authority")
    present=set(tables)&existing
    audit._require(not present or present==set(tables),"partial protected inventory schema")
    counts={key:audit._integer(p[key],0,MAX_COUNT) for key in count_fields}
    audit._require(bool(present) or not any(counts.values()),"uninitialized inventory has retained records")
    return {"ledger":name,"state":"inventory_verified" if present else "not_initialized",
            "inventory_sha256":envelope["sha256"],"counts":counts}


def validate(checkpoint,expected):
    """Validate the restricted checkpoint shape and its independently pinned digest."""
    p=audit._open(checkpoint,SCHEMA,expected)
    audit._fields(p,("ledgers","native_metadata_integrity_checked",
                     "external_source_payloads_replayed","historical_identity_authenticated",*FLAGS),
                  "invalid combined native checkpoint")
    audit._require(p["native_metadata_integrity_checked"] is True and
        all(p[k] is False for k in ("external_source_payloads_replayed","historical_identity_authenticated",*FLAGS)),
        "unsupported combined checkpoint authority")
    rows=audit._array(p["ledgers"],len(GROUPS),len(GROUPS))
    for row,(name,_,schema,count_fields) in zip(rows,GROUPS):
        audit._fields(row,("ledger","state","inventory_sha256","counts"),"invalid combined checkpoint ledger")
        audit._require(row["ledger"]==name and row["state"] in ("inventory_verified","not_initialized"),
                       "combined checkpoint ledger roster differs")
        audit._digest(row["inventory_sha256"])
        counts=audit._fields(row["counts"],count_fields,"invalid combined checkpoint counts")
        for value in counts.values():
            audit._integer(value,0,MAX_COUNT)
        audit._require(row["state"]!="not_initialized" or not any(counts.values()),
                       "uninitialized combined checkpoint ledger has records")
    audit._require(len(audit._canonical(checkpoint))<=MAX_BYTES,"combined checkpoint exceeds size limit")
    return p


def inspect_connection(conn):
    """Read-only canonical verification in one consistent DB snapshot.

    Reuse a caller-owned transaction or establish a temporary read
    snapshot. An empty/legacy workspace still invokes every canonical
    verifier, so missing tables cannot conceal orphan successful audit
    entries. Stopped-service backup remains a separate requirement.
    No schema is initialized here.
    """
    try:
        with read_snapshot(conn):
            return _inspect_snapshot(conn)
    except sqlite3.Error as exc:
        raise audit.AuditError("combined protected metadata inventory unavailable") from exc


def _inspect_snapshot(conn):
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        # Only known inventory table names are relevant to this projection.
        # Avoid materializing unrelated schema names or arbitrary SQL text.
        expected = sorted({"users", "audit", "sessions"} |
                          {table for _, tables, _, _ in GROUPS for table in tables})
        placeholders = ",".join("?" for _ in expected)
        existing = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN (" +
            placeholders + ")", expected)}
        audit._require({"users","audit","sessions"}<=existing,"native access schema incomplete")
        inspectors=_inspectors()
        audit._require(len(inspectors)==len(GROUPS),"incomplete protected inventory verifier roster")
        rows=[_row(*group,existing,verify(conn)) for group,verify in zip(GROUPS,inspectors)]
        result=audit._seal(SCHEMA,{"ledgers":rows,"native_metadata_integrity_checked":True,
            "external_source_payloads_replayed":False,"historical_identity_authenticated":False,
            **{k:False for k in FLAGS}})
        validate(result,result["sha256"])
        return result
    except (sqlite3.Error,KeyError,TypeError,IndexError,AttributeError,RecursionError) as exc:
        raise audit.AuditError("combined protected metadata inventory unavailable") from exc
    finally:
        conn.row_factory=previous


def check_connection(conn,previous,expected_previous):
    validate(previous,expected_previous)
    current=inspect_connection(conn)
    audit._require(audit._canonical(current)==audit._canonical(previous),
                   "combined native protected checkpoint differs from independent pin")
    return current


def capture(directory,*,services_stopped=False):
    """Use the existing native stopped-service backup integrity boundary."""
    from . import institution_backup as backup, buyer_agent as buyer
    if services_stopped is not True:
        raise audit.AuditError("explicit stopped-service confirmation required")
    root=backup._path(directory)
    buyer.load(root)
    before=backup._inventory(root)
    checkpoint=backup._sqlite_check(root)
    audit._require(checkpoint is not None,"native access database required")
    audit._require(backup._inventory(root)==before,"workspace inventory changed during checkpoint")
    return checkpoint


def verify(directory,previous,expected_previous,*,services_stopped=False):
    validate(previous,expected_previous)
    current=capture(directory,services_stopped=services_stopped)
    audit._require(audit._canonical(current)==audit._canonical(previous),
                   "combined native protected checkpoint differs from independent pin")
    return current


def main(argv=None):
    from . import oversight_replay_io as io
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--confirm-services-stopped",action="store_true",required=True)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("capture","verify"):
        cmd=sub.add_parser(name)
        cmd.add_argument("--output",type=Path,required=True)
        if name=="verify":
            cmd.add_argument("--checkpoint",type=Path,required=True)
            cmd.add_argument("--checkpoint-sha256",required=True)
    a=p.parse_args(argv)
    try:
        # Receipt output must be outside the workspace: neither capture
        # nor verification changes its native file inventory.
        root=a.workspace.resolve(strict=True)
        target=a.output.resolve()
        audit._require(root not in target.parents and target!=root,
                       "checkpoint output must be outside native workspace")
        audit._require(not a.output.exists() and not a.output.is_symlink(),"new checkpoint output required")
        if a.command=="capture":
            result=capture(root,services_stopped=a.confirm_services_stopped)
        else:
            result=verify(root,io.read(a.checkpoint,MAX_BYTES),a.checkpoint_sha256,
                          services_stopped=a.confirm_services_stopped)
        io.write(a.output,result)
        print(result["sha256"])
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError,RecursionError):
        print("Protected inventory checkpoint unavailable or differs; no clinical conclusion.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
