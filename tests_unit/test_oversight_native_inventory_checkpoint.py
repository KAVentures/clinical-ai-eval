"""Read-only combined protected metadata checkpoint and backup integration."""
import copy
import hashlib
import json
import sqlite3

import pytest

from caeval import buyer_agent as buyer
from caeval import institution_access as access
from caeval import institution_backup as backup
from caeval import institution_lifecycle_preflight as preflight
from caeval import oversight_audit as audit
from caeval import oversight_native_inventory_checkpoint as checkpoint
from caeval import oversight_native_audit as native_audit
from caeval import oversight_native_source as source
from caeval import oversight_native_study_lock as study_lock
from caeval import oversight_committee_release as committee
from caeval import oversight_native_federation_lock as federation
from caeval import oversight_native_custody_registry as custody
from caeval import oversight_native_custody_holds as holds
from caeval import oversight_institution_store as store
from caeval import oversight_replay_io as io
from tests_unit.test_oversight_federation_custody_review import (
    attach, completed, locked, native, workspace, signed_study, study, d,
)
from tests_unit.test_oversight_institution_handoff import PASSWORD


@pytest.fixture
def empty(tmp_path):
    root=tmp_path/"empty-workspace"
    buyer.init(root,"Synthetic checkpoint","Decision support","ED","SE")
    access.provision(root,"admin","admin",PASSWORD)
    return root


def _rows(result):
    return {row["ledger"]:row for row in result["payload"]["ledgers"]}


def _db_hash(root):
    return hashlib.sha256((root/"institution"/"access.sqlite3").read_bytes()).hexdigest()


def test_legacy_empty_workspace_checkpoint_is_read_only(empty,tmp_path):
    before=_db_hash(empty)
    files=backup._inventory(empty)
    result=checkpoint.capture(empty,services_stopped=True)
    assert len(result["payload"]["ledgers"])==8
    assert all(row["state"]=="not_initialized" for row in _rows(result).values())
    assert all(not any(row["counts"].values()) for row in _rows(result).values())
    assert all(result["payload"][k] is False for k in checkpoint.FLAGS)
    assert not result["payload"]["external_source_payloads_replayed"]
    assert checkpoint.verify(empty,result,result["sha256"],services_stopped=True)==result
    checked=preflight.check(empty,services_stopped=True)
    assert checked["protected_metadata_checkpoint"]==result
    assert checked["ok"]
    assert before==_db_hash(empty) and files==backup._inventory(empty)
    assert "admin" not in json.dumps(result)
    with pytest.raises(audit.AuditError):
        checkpoint.capture(empty)
    with pytest.raises(audit.AuditError):
        checkpoint.verify(empty,result,result["sha256"])
    with pytest.raises(audit.AuditError):
        checkpoint.verify(empty,result,"0"*64,services_stopped=True)


@pytest.mark.parametrize("action,key",[
    ("protected-replay-associated",d("orphan-association")),
    (native_audit.AUDIT_PREFIX+native_audit.KINDS[0],d("orphan-study")),
    (source.ROSTER_ACTION,d("orphan-source")),
    (study_lock.ACTION,d("orphan-registration")),
    (committee.RELEASE_ACTION,d("orphan-publication")),
    (federation.REGISTER_ACTION,d("orphan-federation")),
    (custody.REGISTER_ACTION,d("orphan-custody")),
    (holds.ACTION,holds._key(d("orphan-association"),d("orphan-hold"))),
])
def test_orphan_successful_audit_cannot_be_hidden_by_absent_tables(empty,action,key):
    with access.db(empty) as conn:
        access._audit(conn,"admin",action,key)
    with pytest.raises(buyer.BuyerError,match="protected research metadata integrity failure"):
        checkpoint.capture(empty,services_stopped=True)
    with pytest.raises(buyer.BuyerError):
        preflight.check(empty,services_stopped=True)


def test_partial_table_is_not_an_empty_legacy_workspace(empty):
    with access.db(empty) as conn:
        conn.execute("CREATE TABLE protected_custody_review_plans(digest TEXT)")
    with pytest.raises(buyer.BuyerError):
        checkpoint.capture(empty,services_stopped=True)


@pytest.mark.parametrize("kind",[
    "missing_row","duplicate_row","wrong_order","unknown_ledger","wrong_state",
    "wrong_digest","wrong_count","negative_count","bool_count","wrong_authority",
    "external_source_claim","identity_claim","extra_row_field","extra_count_field",
])
def test_resealed_invalid_checkpoint_structure_is_rejected(empty,kind):
    original=checkpoint.capture(empty,services_stopped=True)
    p=copy.deepcopy(original["payload"])
    rows=p["ledgers"]
    row=rows[0]
    if kind=="missing_row":
        rows.pop()
    elif kind=="duplicate_row":
        rows[-1]=copy.deepcopy(row)
    elif kind=="wrong_order":
        rows.reverse()
    elif kind=="unknown_ledger":
        row["ledger"]="private"
    elif kind=="wrong_state":
        row["state"]="clinically_qualified"
    elif kind=="wrong_digest":
        row["inventory_sha256"]="not-a-digest"
    elif kind=="wrong_count":
        row["counts"]["association_count"]=1
    elif kind=="negative_count":
        row["counts"]["event_count"]=-1
    elif kind=="bool_count":
        row["counts"]["event_count"]=False
    elif kind=="wrong_authority":
        p["clinical_validation"]=True
    elif kind=="external_source_claim":
        p["external_source_payloads_replayed"]=True
    elif kind=="identity_claim":
        p["historical_identity_authenticated"]=True
    elif kind=="extra_row_field":
        row["actor"]="PRIVATE"
    else:
        row["counts"]["patient_count"]=0
    forged=audit._seal(checkpoint.SCHEMA,p)
    with pytest.raises(audit.AuditError):
        checkpoint.validate(forged,forged["sha256"])


def test_valid_shape_with_forged_digest_does_not_match_native_workspace(empty):
    original=checkpoint.capture(empty,services_stopped=True)
    p=copy.deepcopy(original["payload"])
    p["ledgers"][0]["inventory_sha256"]=d("fabricated inventory")
    forged=audit._seal(checkpoint.SCHEMA,p)
    # This structurally valid but false record must not be accepted as
    # native evidence merely because its new digest is internally valid.
    checkpoint.validate(forged,forged["sha256"])
    with pytest.raises(audit.AuditError,match="differs from independent pin"):
        checkpoint.verify(empty,forged,forged["sha256"],services_stopped=True)


def test_read_only_transaction_keeps_row_factory_and_tables(empty):
    path=empty/"institution"/"access.sqlite3"
    conn=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        before=conn.execute("SELECT name FROM sqlite_master ORDER BY name").fetchall()
        result=checkpoint.inspect_connection(conn)
        assert conn.row_factory is None
        assert conn.in_transaction
        assert conn.execute("SELECT name FROM sqlite_master ORDER BY name").fetchall()==before
        assert checkpoint.check_connection(conn,result,result["sha256"])==result
        conn.rollback()
    finally:
        conn.close()


def test_complete_native_checkpoint_changes_on_hold_and_survives_restore(completed,tmp_path):
    root,actors,plan_id,package,association=attach(completed)
    lock=completed[4][1]
    before=checkpoint.capture(root,services_stopped=True)
    assert _rows(before)["replay_associations"]["counts"]["association_count"]>=1
    assert _rows(before)["federation_registration"]["counts"]["consumed_count"]>=1
    raised=holds.raise_hold(root,actors["owner"],association,store.ZERO,holds.ZERO,
        lock,"source_unavailable",d("new independent concern"),confirmed=True)
    after=checkpoint.capture(root,services_stopped=True)
    b,a=_rows(before),_rows(after)
    assert a["custody_holds"]["counts"]["event_count"]==b["custody_holds"]["counts"]["event_count"]+1
    assert a["custody_holds"]["counts"]["active_hold_count"]==b["custody_holds"]["counts"]["active_hold_count"]+1
    assert a["custody_holds"]["inventory_sha256"]!=b["custody_holds"]["inventory_sha256"]
    assert a["custody_review"]["inventory_sha256"]!=b["custody_review"]["inventory_sha256"]
    # The original association is not rewritten by a separate hold event.
    assert a["replay_associations"]==b["replay_associations"]
    with pytest.raises(audit.AuditError):
        checkpoint.verify(root,before,before["sha256"],services_stopped=True)
    assert checkpoint.verify(root,after,after["sha256"],services_stopped=True)==after
    assert preflight.check(root,services_stopped=True)["protected_metadata_checkpoint"]==after
    dest=tmp_path/"backup"
    restored=tmp_path/"restored"
    backup.create(root,dest,services_stopped=True)
    backup.restore(dest,restored,services_stopped=True)
    assert checkpoint.verify(restored,after,after["sha256"],services_stopped=True)==after
    report=preflight.check(restored,services_stopped=True,expect_restored=True)
    assert report["ok"] and report["protected_metadata_checkpoint"]==after
    admin=access.session(restored,access.login(restored,"admin",PASSWORD))
    assert holds.history(restored,admin,association,store.ZERO)==raised
    # A legitimate further event must invalidate the old checkpoint,
    # even if the historical active-hold count later returns to zero.
    hold=raised["payload"]["hold_head_sha256"]
    holds.dismiss_hold(restored,admin,association,store.ZERO,hold,lock,hold,
                       d("independent dismissal"),confirmed=True)
    final=checkpoint.capture(restored,services_stopped=True)
    assert final!=after
    assert checkpoint.capture(root,services_stopped=True)==after


def test_private_cli_capture_and_verify_are_exclusive_and_outside_workspace(empty,tmp_path,capsys):
    output=tmp_path/"private"
    output.mkdir(mode=0o700)
    original=output/"checkpoint.json"
    verified=output/"verified.json"
    args=["--workspace",str(empty),"--confirm-services-stopped"]
    command=[*args,"capture","--output",str(original)]
    assert checkpoint.main(command)==0
    result=io.read(original,checkpoint.MAX_BYTES)
    assert capsys.readouterr().out.strip()==result["sha256"]
    assert checkpoint.main(command)==2
    assert io.read(original,checkpoint.MAX_BYTES)==result
    assert checkpoint.main([*args,"verify","--checkpoint",str(original),
        "--checkpoint-sha256",result["sha256"],"--output",str(verified)])==0
    assert io.read(verified,checkpoint.MAX_BYTES)==result
    inside=empty/"forbidden.json"
    assert checkpoint.main([*args,"capture","--output",str(inside)])==2
    assert not inside.exists()
    bad=output/"wrong.json"
    assert checkpoint.main([*args,"verify","--checkpoint",str(original),
        "--checkpoint-sha256","0"*64,"--output",str(bad)])==2
    assert not bad.exists()
