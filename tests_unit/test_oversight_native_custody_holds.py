"""Post-review native custody holds and independent administrative dismissal."""
import copy
import itertools
import json
import sqlite3

import pytest

from caeval import institution_access as access
from caeval import institution_backup as backup
from caeval import institution_retention as retention
from caeval import oversight_agent_metadata as agent
from caeval import oversight_audit as audit
from caeval import oversight_committee_release as committee
from caeval import oversight_institution_inventory as inventory
from caeval import oversight_institution_store as store
from caeval import oversight_institution_web as web
from caeval import oversight_native_custody_holds as holds
from caeval import oversight_native_custody_registry as registry
from caeval import oversight_native_federation_custody_cli as cli
from caeval import oversight_replay_io as io
from tests_unit.test_oversight_federation_custody_review import (
    attach, completed, reviewed, locked, native, workspace, signed_study, study, d,
)
from tests_unit.test_oversight_institution_handoff import PASSWORD


@pytest.fixture
def attached(completed):
    root,actors,plan_id,package,association=attach(completed)
    lock=completed[4][1]
    return root,actors,plan_id,package,association,lock


def _raise(attached,head,hold_head,*,actor="owner",reason="suspected_key_compromise",basis="first"):
    root,actors,_,_,association,lock=attached
    return holds.raise_hold(root,actors[actor],association,head,hold_head,lock,reason,d(basis),confirmed=True)


def _dismiss(attached,head,hold_head,hold,*,actor="admin2",basis="independent finding"):
    root,actors,_,_,association,lock=attached
    return holds.dismiss_hold(root,actors[actor],association,head,hold_head,lock,hold,d(basis),confirmed=True)


def _ack(attached):
    root,actors,_,package,association,_=attached
    return store.acknowledge(root,actors["admin"],association,store.ZERO,
        package,package["sha256"],d("replay"),confirmed=True)["event_head_sha256"]


def _view(attached):
    root,actors,plan_id,_,_,_=attached
    return store.overview(root,actors["owner"],plan_id)["payload"]


def _committee(attached,release):
    root=attached[0]
    with access.db(root) as conn:
        return next(row for row in committee.committee_inventory(root,conn,{"fixture"})
                    if row["release_sha256"]==release)


def test_multiple_holds_suppress_existing_sharing_until_each_independently_dismissed(attached):
    root,actors,plan_id,_,association,lock=attached
    head=_ack(attached)
    published=committee.publish(root,actors["admin"],plan_id,association,head,d("share"),confirmed=True)
    release=published["release_sha256"]
    original=_committee(attached,release)
    before=_view(attached)
    assert original["state"]=="current"
    assert any(r["supplementary_research_jobs"] for r in before["native_suites"])
    assert agent.aggregate(root,"owner")["current_acknowledged_jobs"]==1
    first=_raise(attached,head,holds.ZERO)
    h1=first["payload"]["hold_head_sha256"]
    assert first["payload"]["active_hold_sha256"]==[h1]
    assert first["payload"]["recorded_association_status"]=="acknowledged_metadata_only"
    assert not first["payload"]["clinical_validation"]
    second=_raise(attached,head,h1,actor="admin",reason="source_unavailable",basis="second")
    h2=second["payload"]["hold_head_sha256"]
    assert set(second["payload"]["active_hold_sha256"])=={h1,h2}
    current=_view(attached)
    row=current["associations"][0]
    status=row["federation_custody_reviews"][0]
    assert status["active_hold_count"]==2
    assert status["active_hold_reason_counts"]=={"suspected_key_compromise":1,"source_unavailable":1}
    assert status["historical_hold_count"]==2
    assert row["event_head_sha256"]==head
    assert row["recorded_association_status"]=="acknowledged_metadata_only"
    assert current["native_required_but_not_run"]==before["native_required_but_not_run"]
    assert not any(r["supplementary_research_jobs"] for r in current["native_suites"])
    assert agent.aggregate(root,"owner")["current_acknowledged_jobs"]==0
    assert _committee(attached,release)=={"release_sha256":release,"state":"unavailable","projection":None}
    assert original["state"]=="current" and original["projection"] is not None
    rendered=web.render(root,actors["owner"],plan_id).decode("utf-8")
    assert "Active post-review evidence hold" in rendered
    assert "source unavailable" in rendered
    assert d("first") not in rendered and d("second") not in rendered
    dismissed=_dismiss(attached,head,h2,h1)
    h3=dismissed["payload"]["hold_head_sha256"]
    assert dismissed["payload"]["active_hold_sha256"]==[h2]
    assert dismissed["payload"]["dismissed_hold_sha256"]==[h1]
    assert agent.aggregate(root,"owner")["current_acknowledged_jobs"]==0
    assert _committee(attached,release)["state"]=="unavailable"
    final=_dismiss(attached,head,h3,h2,basis="separate second inquiry")
    assert final["payload"]["active_hold_sha256"]==[]
    assert set(final["payload"]["dismissed_hold_sha256"])=={h1,h2}
    assert not final["payload"]["current_supplementary_sharing_held"]
    assert _committee(attached,release)==original
    assert agent.aggregate(root,"owner")["current_acknowledged_jobs"]==1
    after=_view(attached)["associations"][0]["federation_custody_reviews"][0]
    assert after["active_hold_count"]==0 and after["historical_hold_count"]==2
    assert holds.history(root,actors["owner"],association,head)==final
    assert len(store.history(root,actors["owner"],association,head)["payload"]["events"])==1
    assert store.history(root,actors["owner"],association,head)["payload"]["association"]["payload"][
        "package_sha256"]==attached[3]["sha256"]


def test_pending_hold_blocks_new_committee_publication_even_after_acknowledgement(attached):
    root,actors,plan_id,_,association,_=attached
    first=_raise(attached,store.ZERO,holds.ZERO)
    hold=first["payload"]["hold_head_sha256"]
    head=_ack(attached)
    with pytest.raises(audit.AuditError,match="active hold"):
        committee.publish(root,actors["admin"],plan_id,association,head,d("share"),confirmed=True)
    with pytest.raises(audit.AuditError,match="association head"):
        _dismiss(attached,store.ZERO,hold,hold)
    assert holds.history(root,actors["owner"],association,head,hold)["payload"]["active_hold_sha256"]==[hold]
    _dismiss(attached,head,hold,hold)
    release=committee.publish(root,actors["admin"],plan_id,association,head,d("share"),confirmed=True)
    assert _committee(attached,release["release_sha256"])["state"]=="current"


def test_original_unresolved_report_is_not_cleared_by_later_dismissal(reviewed):
    completed,ctx,_,_,statements,pins,report=reviewed
    root,actors,plan_id,package,association=attach(completed)
    attached=(root,actors,plan_id,package,association,ctx[1])
    head=_ack(attached)
    release=committee.publish(root,actors["admin"],plan_id,association,head,d("share"),confirmed=True)["release_sha256"]
    registry.admit(root,actors["admin"],association,head,*ctx,statements,pins,report,report["sha256"],
                   d("admission"),confirmed=True)
    first=_raise(attached,head,holds.ZERO)
    pin=first["payload"]["hold_head_sha256"]
    _dismiss(attached,head,pin,pin)
    current=_view(attached)
    row=current["associations"][0]["federation_custody_reviews"][0]
    assert row["active_hold_count"]==0 and row["state"]=="unresolved_custody_review"
    assert holds.blocks_sharing([row])
    assert not any(r["supplementary_research_jobs"] for r in current["native_suites"])
    assert _committee(attached,release)["state"]=="unavailable"
    assert agent.aggregate(root,"owner")["current_acknowledged_jobs"]==0


def test_authorization_and_independent_heads_fail_closed(attached):
    root,actors,_,_,association,lock=attached
    head=_ack(attached)
    for name in ("other","reader","observer","disabled"):
        with pytest.raises(access.AccessDenied):
            _raise(attached,head,holds.ZERO,actor=name)
    with pytest.raises(access.AccessDenied):
        holds.raise_hold(root,actors["owner"],association,head,holds.ZERO,lock,
                         "source_unavailable",d("basis"))
    with pytest.raises(audit.AuditError):
        holds.raise_hold(root,actors["owner"],association,head,holds.ZERO,d("other lock"),
                         "source_unavailable",d("basis"),confirmed=True)
    with pytest.raises(audit.AuditError):
        _raise(attached,head,holds.ZERO,reason="unrestricted text")
    with pytest.raises(audit.AuditError):
        _raise(attached,store.ZERO,holds.ZERO)
    first=_raise(attached,head,holds.ZERO,actor="admin")
    hold=first["payload"]["hold_head_sha256"]
    for name in ("owner","other","reader","observer","disabled"):
        with pytest.raises(access.AccessDenied):
            _dismiss(attached,head,hold,hold,actor=name)
    with pytest.raises(audit.AuditError,match="distinct administrator"):
        _dismiss(attached,head,hold,hold,actor="admin")
    with pytest.raises(audit.AuditError,match="independent dismissal basis"):
        _dismiss(attached,head,hold,hold,basis="first")
    with pytest.raises(audit.AuditError,match="stale custody hold head"):
        _raise(attached,head,holds.ZERO)
    with pytest.raises(audit.AuditError,match="duplicate open custody concern"):
        _raise(attached,head,hold,actor="admin")
    with pytest.raises(audit.AuditError):
        _dismiss(attached,head,hold,d("unknown hold"))
    assert holds.history(root,actors["owner"],association,head,hold)==first
    with pytest.raises(access.AccessDenied):
        holds.history(root,actors["other"],association,head)
    final=_dismiss(attached,head,hold,hold)
    current=final["payload"]["hold_head_sha256"]
    with pytest.raises(audit.AuditError,match="already dismissed"):
        _dismiss(attached,head,current,hold)
    # A new independently reported concern can be raised after dismissal.
    again=_raise(attached,head,current,actor="admin")
    assert again["payload"]["active_hold_sha256"]==[again["payload"]["hold_head_sha256"]]


def test_emergency_withdrawal_remains_available_and_historical_hold_is_retained(attached):
    root,actors,plan_id,_,association,_=attached
    head=_ack(attached)
    first=_raise(attached,head,holds.ZERO)
    hold=first["payload"]["hold_head_sha256"]
    withdrawn=store.withdraw(root,actors["admin"],association,head,"source_custody_uncertain",
                             d("terminal decision"),confirmed=True)
    end=withdrawn["event_head_sha256"]
    record=holds.history(root,actors["owner"],association,end,hold)
    assert record["payload"]["recorded_association_status"]=="withdrawn"
    assert record["payload"]["active_hold_sha256"]==[hold]
    assert not record["payload"]["current_supplementary_sharing_held"]
    assert _view(attached)["associations"][0]["association_status"]=="withdrawn"
    with pytest.raises(audit.AuditError):
        _dismiss(attached,end,hold,hold)
    with pytest.raises(audit.AuditError):
        _raise(attached,end,hold,basis="after withdrawal")


@pytest.mark.parametrize("kind",[
    "missing_event","missing_audit","duplicate_audit","wrong_actor",
    "wrong_row_actor","reversed_audit","wrong_payload","noncanonical_payload",
    "wrong_association_head","missing_table","orphan_audit","wrong_audit_key",
])
def test_hold_history_and_checkpoint_detect_tampering(attached,kind):
    root,actors,_,_,association,_=attached
    first=_raise(attached,store.ZERO,holds.ZERO)
    h1=first["payload"]["hold_head_sha256"]
    head=_ack(attached)
    second=_dismiss(attached,head,h1,h1)
    h2=second["payload"]["hold_head_sha256"]
    key1=holds._key(association,h1)
    key2=holds._key(association,h2)
    with access.db(root) as conn:
        expected=registry.inspect_connection(conn)
        conn.execute("SAVEPOINT corrupt")
        try:
            if kind=="missing_event":
                conn.execute("DELETE FROM protected_custody_hold_events WHERE digest=?",(h1,))
            elif kind=="missing_audit":
                conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(holds.ACTION,key1))
            elif kind=="duplicate_audit":
                access._audit(conn,"owner",holds.ACTION,key1)
            elif kind=="wrong_actor":
                conn.execute("UPDATE audit SET actor='other' WHERE action=? AND object_id=?",(holds.ACTION,key2))
            elif kind=="wrong_row_actor":
                conn.execute("UPDATE protected_custody_hold_events SET actor='other' WHERE digest=?",(h2,))
            elif kind=="reversed_audit":
                conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(holds.ACTION,key1))
                access._audit(conn,"owner",holds.ACTION,key1)
            elif kind=="wrong_payload":
                conn.execute("UPDATE protected_custody_hold_events SET payload='{}' WHERE digest=?",(h2,))
            elif kind=="noncanonical_payload":
                conn.execute("UPDATE protected_custody_hold_events SET payload=payload||' ' WHERE digest=?",(h2,))
            elif kind=="wrong_association_head":
                original=copy.deepcopy(second["payload"]["events"][-1]["payload"])
                original["association_event_head_sha256"]=store.ZERO
                forged=audit._seal(holds.EVENT,original)
                conn.execute("UPDATE protected_custody_hold_events SET payload=?,digest=? WHERE digest=?",
                             (audit._canonical(forged).decode("ascii"),forged["sha256"],h2))
                conn.execute("UPDATE audit SET object_id=? WHERE action=? AND object_id=?",
                             (holds._key(association,forged["sha256"]),holds.ACTION,key2))
            elif kind=="missing_table":
                conn.execute("DROP TABLE protected_custody_hold_events")
            elif kind=="orphan_audit":
                access._audit(conn,"owner",holds.ACTION,holds._key(d("orphan"),d("event")))
            else:
                conn.execute("UPDATE audit SET object_id='malformed' WHERE action=? AND object_id=?",(holds.ACTION,key2))
            with pytest.raises(audit.AuditError):
                registry.inspect_connection(conn)
        finally:
            conn.execute("ROLLBACK TO corrupt")
            conn.execute("RELEASE corrupt")
        assert registry.check_checkpoint(conn,expected,expected["sha256"])==expected


def test_history_limit_reserves_final_concern_slot(attached,monkeypatch):
    root,actors,_,_,association,_=attached
    monkeypatch.setattr(holds,"MAX_EVENTS",4)
    h1=_raise(attached,store.ZERO,holds.ZERO)["payload"]["hold_head_sha256"]
    h2=_dismiss(attached,store.ZERO,h1,h1)["payload"]["hold_head_sha256"]
    h3=_raise(attached,store.ZERO,h2,basis="third")["payload"]["hold_head_sha256"]
    with pytest.raises(audit.AuditError,match="limit"):
        _dismiss(attached,store.ZERO,h3,h3)
    h4=_raise(attached,store.ZERO,h3,basis="fourth")["payload"]["hold_head_sha256"]
    assert set(holds.history(root,actors["owner"],association,store.ZERO,h4)["payload"]["active_hold_sha256"])=={h3,h4}
    with pytest.raises(audit.AuditError,match="limit"):
        _raise(attached,store.ZERO,h4,basis="overflow")
    # Terminal withdrawal is never blocked by a full concern journal.
    assert store.withdraw(root,actors["admin"],association,store.ZERO,"source_custody_uncertain",
                          d("decision"),confirmed=True)["association_status"]=="withdrawn"


def test_retention_and_stopped_workspace_restore_bind_hold_inventory(attached,tmp_path):
    root,actors,_,_,association,_=attached
    head=_ack(attached)
    policy={"expired_session_grace_days":0,"failure_retention_days":1,
            "synthetic_fhir_retention_days":None,"hold_all":True,"synthetic_holds":[],
            "rationale":"Synthetic custody hold preservation"}
    retention.approve(root,actors["admin"],policy,None,confirmed=True)
    before=retention.preview(root,services_stopped=True)
    first=_raise(attached,head,holds.ZERO)
    pin=first["payload"]["hold_head_sha256"]
    after=retention.preview(root,services_stopped=True,as_of=before["as_of"])
    assert before["protected_custody_hold_events_retained"]==0
    assert after["protected_custody_hold_events_retained"]==1
    assert before["protected_custody_review_inventory_sha256"]!=after["protected_custody_review_inventory_sha256"]
    with pytest.raises((ValueError,RuntimeError)):
        retention.apply(root,before["as_of"],before["digest"],services_stopped=True,confirmed=True)
    with access.db(root) as conn:
        checkpoint=registry.inspect_connection(conn)
    assert checkpoint["payload"]["hold_inventory"]["payload"]["active_hold_count"]==1
    backup_dir=tmp_path/"hold-backup"
    restored=tmp_path/"hold-restored"
    backup.create(root,backup_dir,services_stopped=True)
    backup.restore(backup_dir,restored,services_stopped=True)
    actor=access.session(restored,access.login(restored,"owner",PASSWORD))
    assert holds.history(restored,actor,association,head,pin)==first
    with access.db(restored) as conn:
        assert registry.check_checkpoint(conn,checkpoint,checkpoint["sha256"])==checkpoint


def test_cli_hold_receipt_recovery_and_stale_retry(attached,tmp_path,monkeypatch):
    root,actors,_,_,association,lock=attached
    from caeval import oversight_institution_cli
    monkeypatch.setattr(oversight_institution_cli,"_password",lambda:PASSWORD)
    directory=tmp_path/"hold-cli"
    directory.mkdir(mode=0o700)
    owner=["--workspace",str(root),"--user","owner"]
    admin=["--workspace",str(root),"--user","admin"]
    context=["--association",association,"--expected-head",store.ZERO]
    new=directory/"raised.json"
    assert cli.main([*owner,"raise-hold",*context,"--hold-head",holds.ZERO,"--lock-sha256",lock,
                     "--reason","source_integrity_concern","--basis-sha256",d("basis"),
                     "--confirm","--output",str(new)])==0
    raised=io.read(new)
    pin=raised["payload"]["hold_head_sha256"]
    recovery=directory/"recovered.json"
    assert cli.main([*owner,"hold-history",*context,"--output",str(recovery)])==0
    assert io.read(recovery)==raised
    stale=directory/"stale.json"
    assert cli.main([*owner,"raise-hold",*context,"--hold-head",holds.ZERO,"--lock-sha256",lock,
                     "--reason","source_unavailable","--basis-sha256",d("other"),
                     "--confirm","--output",str(stale)])==2
    assert not stale.exists()
    dismissed=directory/"dismissed.json"
    assert cli.main([*admin,"dismiss-hold",*context,"--hold-head",pin,"--lock-sha256",lock,
                     "--hold-sha256",pin,"--basis-sha256",d("investigation"),
                     "--confirm","--output",str(dismissed)])==0
    assert io.read(dismissed)["payload"]["active_hold_sha256"]==[]
