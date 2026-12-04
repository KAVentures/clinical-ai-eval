"""Independent custody attestation, key concern and native withdrawal acceptance."""
import copy
import itertools
import json

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_federation_custody_review as review
from caeval import oversight_federation_custody_review_cli as cli
from caeval import oversight_federation_replay_bridge as bridge
from caeval import oversight_shadow_federation_signatures as signing
from caeval import oversight_shadow_federation_signed_store as signed_store
from caeval import oversight_native_federation_custody as native_custody
from caeval import oversight_native_custody_registry as registry
from caeval import oversight_agent_metadata as agent
from caeval import oversight_native_federation_custody_cli as native_cli
from caeval import oversight_institution_store as store
from caeval import oversight_institution_inventory as inventory
from caeval import oversight_committee_release as committee
from caeval import oversight_replay_io as io
from caeval import institution_access as access
from tests_unit.test_oversight_federation_replay_bridge import (
    completed, locked, native, workspace, signed_study, study, FROZEN, d,
)
from tests_unit.test_oversight_institution_handoff import PASSWORD

AT="2026-01-03T03:00:00Z"
REVIEW_AS_OF="2026-01-04T00:00:00Z"
SOURCE,KEY=review.ROLES


def materials(completed):
    native,study,scope,target,args,final=completed
    lock,pin,recovery,recovery_pin,head,site_pins=args
    _,sites,original_seeds,_=study
    seeds={site:{role:d("independent-review:"+site+":"+role) for role in review.ROLES}
           for site in sites}
    roster={site:{role:{"public_key_hex":signing.public_key(seed),
                       "role_basis_sha256":d("role-basis:"+site+":"+role)}
                 for role,seed in roles.items()} for site,roles in seeds.items()}
    spec={"frozen_at":FROZEN,"review_as_of":REVIEW_AS_OF,
          "review_governance_sha256":d("review-governance"),"reviewer_roster":roster}
    plan=review.freeze(lock,pin,spec)
    context=(lock,pin,plan,plan["sha256"],recovery,recovery_pin,head,site_pins)
    return context,seeds,spec


@pytest.fixture
def reviewed(completed):
    context,seeds,spec=materials(completed)
    native,study,scope,target,args,final=completed
    _,sites,original_seeds,_=study
    root,actors,_=native
    registry.register(root,actors["admin"],*context[:4],d("independent registration"),confirmed=True)
    statements={site:dict.fromkeys(review.ROLES) for site in sites}
    a=sites["alpha"]
    statements["alpha"][SOURCE]=review.prepare_local_replay(*context,"alpha",AT,d("replay"),
        *a["context"],a["package"],a["package"]["sha256"],a["head"],a["key"],
        seeds["alpha"][SOURCE],confirmed=True)
    statements["alpha"][KEY]=review.prepare_finding(*context,"alpha",KEY,"no_known_key_concern",
        AT,d("key-review"),seeds["alpha"][KEY],confirmed=True)
    statements["gamma"][KEY]=review.prepare_finding(*context,"gamma",KEY,"key_revoked",
        AT,d("revocation"),seeds["gamma"][KEY],confirmed=True)
    pins={site:{role:r["sha256"] if r is not None else None for role,r in roles.items()}
          for site,roles in statements.items()}
    report=review.analyze(*context,statements,pins)
    return completed,context,seeds,spec,statements,pins,report


def test_independent_signed_review_replays_original_and_retains_adverse_and_missing(reviewed):
    completed,context,seeds,spec,statements,pins,report=reviewed
    p=report["payload"]
    assert review.verify_report(*context,statements,pins,report,report["sha256"])
    assert p["site_review_state_counts"]=={
        "site_receipt_not_received":1,"review_missing":0,
        "adverse_or_unresolved_review":1,"two_favorable_attestations":1}
    assert p["planned_sites"]==3 and p["received_sites"]==2
    assert p["signed_statement_count"]==3 and p["requires_governance_review"]
    assert not p["all_planned_sites_have_two_favorable_attestations"]
    assert p["terminal_signed_report_sha256"]==completed[-1]["payload"]["report"]["sha256"]
    assert p["original_study_rewritten"] is False
    assert not p["actual_key_noncompromise_verified"]
    assert not p["actual_reviewer_independence_verified"]
    assert p["pooled_risk_estimate"] is None
    assert p["clinical_validation"] is False
    gamma=next(r for r in p["site_reviews"] if r["federation_site"]=="gamma")
    assert gamma["roles"][0]["finding"] is None
    assert gamma["roles"][1]["finding"]=="key_revoked"
    for secret in [v for roles in seeds.values() for v in roles.values()]:
        assert secret not in json.dumps(statements)
    for token in ("registered_episodes","known_reference_events","patient_group_key","unit-0",
                  "private_key_hex","signature_hex","public_key_hex"):
        assert token not in json.dumps(report)
    redacted=review.restricted_summary(report,report["sha256"])
    assert "alpha" not in json.dumps(redacted) and "gamma" not in json.dumps(redacted)
    assert "site_reviews" not in json.dumps(redacted)
    assert redacted["payload"]["site_review_state_counts"]==p["site_review_state_counts"]


@pytest.mark.parametrize("kind",["same_role_key","cross_site_key","site_signing_key","missing_site",
                                "missing_role","late_freeze","early_freeze","cutoff_at_original",
                                "cutoff_far_future","invalid_key","extra_authority"])
def test_prospective_reviewer_roster_strict(completed,kind):
    ctx,seeds,spec=materials(completed)
    raw=copy.deepcopy(spec)
    rows=raw["reviewer_roster"]
    if kind=="same_role_key":
        rows["alpha"][KEY]["public_key_hex"]=rows["alpha"][SOURCE]["public_key_hex"]
    elif kind=="cross_site_key":
        rows["beta"][KEY]["public_key_hex"]=rows["alpha"][SOURCE]["public_key_hex"]
    elif kind=="site_signing_key":
        rows["alpha"][SOURCE]["public_key_hex"]=signing.public_key(completed[1][2]["alpha"])
    elif kind=="missing_site":
        del rows["beta"]
    elif kind=="missing_role":
        del rows["beta"][KEY]
    elif kind=="late_freeze":
        raw["frozen_at"]="2026-01-02T00:00:01Z"
    elif kind=="early_freeze":
        raw["frozen_at"]="2026-01-01T11:59:59Z"
    elif kind=="cutoff_at_original":
        raw["review_as_of"]=ctx[0]["payload"]["as_of"]
    elif kind=="cutoff_far_future":
        raw["review_as_of"]="2028-01-01T00:00:00Z"
    elif kind=="invalid_key":
        rows["alpha"][KEY]["public_key_hex"]="bad"
    else:
        raw["clinical_validation"]=True
    with pytest.raises(audit.AuditError):
        review.freeze(*ctx[:2],raw)


def test_positive_local_replay_not_available_through_generic_signer(completed):
    ctx,seeds,spec=materials(completed)
    with pytest.raises(audit.AuditError,match="requires exact local replay"):
        review.prepare_finding(*ctx,"alpha",SOURCE,"exact_local_replay_checked",AT,d("basis"),
                               seeds["alpha"][SOURCE],confirmed=True)
    a=completed[1][1]["alpha"]
    source=(a["context"][0],a["context"][1],a["context"][2],a["context"][3],
            a["package"],a["package"]["sha256"],a["head"],a["key"],seeds["alpha"][SOURCE])
    for index,value in ((1,d("wrong snapshot")),(3,d("wrong protocol")),
                        (5,d("wrong export")),(6,d("wrong head")),
                        (7,d("wrong MAC")),(8,seeds["alpha"][KEY])):
        altered=list(source)
        altered[index]=value
        with pytest.raises(audit.AuditError):
            review.prepare_local_replay(*ctx,"alpha",AT,d("basis"),*altered,confirmed=True)
    with pytest.raises(audit.AuditError):
        review.prepare_local_replay(*ctx,"alpha",AT,d("basis"),*source)


@pytest.mark.parametrize("site,role,finding,at",[
    ("beta",KEY,"key_revoked",AT),("unknown",KEY,"key_revoked",AT),
    ("alpha",KEY,"local_source_unavailable",AT),("alpha",SOURCE,"key_revoked",AT),
    ("alpha","unknown","key_revoked",AT),("alpha",KEY,"key_revoked","2026-01-03T01:59:59Z"),
    ("alpha",KEY,"key_revoked","2026-01-04T00:00:01Z"),
])
def test_statement_rejects_bad_site_role_chronology(completed,site,role,finding,at):
    ctx,seeds,spec=materials(completed)
    with pytest.raises(audit.AuditError):
        review.prepare_finding(*ctx,site,role,finding,at,d("basis"),
                               seeds["alpha"][KEY],confirmed=True)


@pytest.mark.parametrize("kind",["bad_signature","changed_finding","changed_key","changed_role",
    "changed_site","changed_original_receipt","changed_terminal_report","changed_cutoff",
    "added_authority","wrong_pin","missing_role","extra_site","null_mismatch","cross_role",
    "cross_site","unexpected_review_for_absent_site"])
def test_review_signatures_and_complete_pin_inventory_fail_closed(reviewed,kind):
    _,ctx,seeds,spec,original_statements,original_pins,_=reviewed
    statements=copy.deepcopy(original_statements)
    pins=copy.deepcopy(original_pins)
    if kind in ("wrong_pin","missing_role","extra_site","null_mismatch","cross_role","cross_site",
                "unexpected_review_for_absent_site"):
        if kind=="wrong_pin":
            pins["alpha"][KEY]=d("wrong")
        elif kind=="missing_role":
            del pins["alpha"][SOURCE]
        elif kind=="extra_site":
            pins["extra"]=dict.fromkeys(review.ROLES)
            statements["extra"]=dict.fromkeys(review.ROLES)
        elif kind=="null_mismatch":
            statements["alpha"][KEY]=None
        elif kind=="cross_role":
            statements["alpha"][KEY]=statements["alpha"][SOURCE]
            pins["alpha"][KEY]=pins["alpha"][SOURCE]
        elif kind=="cross_site":
            statements["alpha"][KEY]=statements["gamma"][KEY]
            pins["alpha"][KEY]=pins["gamma"][KEY]
        else:
            statements["beta"][KEY]=statements["alpha"][KEY]
            pins["beta"][KEY]=pins["alpha"][KEY]
    else:
        env=statements["alpha"][KEY]["payload"]
        b=env["body"]
        if kind=="bad_signature":
            sig=env["signature_hex"]
            env["signature_hex"]=("1" if sig[0]=="0" else "0")+sig[1:]
        elif kind=="changed_finding":
            b["finding"]="key_revoked"
        elif kind=="changed_key":
            b["reviewer_key_id"]=d("other key")
        elif kind=="changed_role":
            b["review_role"]=SOURCE
        elif kind=="changed_site":
            b["federation_site"]="gamma"
        elif kind=="changed_original_receipt":
            b["signed_site_receipt_sha256"]=d("wrong")
        elif kind=="changed_terminal_report":
            b["terminal_signed_report_sha256"]=d("wrong")
        elif kind=="changed_cutoff":
            b["observed_at"]="2026-01-04T00:00:01Z"
        else:
            b["deployment_authorized"]=True
        forged=audit._seal(review.STATEMENT,env)
        statements["alpha"][KEY]=forged
        pins["alpha"][KEY]=forged["sha256"]
    with pytest.raises(audit.AuditError):
        review.analyze(*ctx,statements,pins)


def test_all_missing_explicit_and_no_vacuous_favorable_result(completed):
    ctx,seeds,spec=materials(completed)
    empty={site:dict.fromkeys(review.ROLES) for site in seeds}
    result=review.analyze(*ctx,empty,empty)["payload"]
    assert result["site_review_state_counts"]["review_missing"]==2
    assert result["site_review_state_counts"]["site_receipt_not_received"]==1
    assert result["signed_statement_count"]==0 and result["requires_governance_review"]


def test_all_role_combinations_for_one_received_site(reviewed):
    _,ctx,seeds,_,statements,pins,_=reviewed
    # All source findings and all key statuses including explicit absence.
    for source,key in itertools.product((None,*review.SOURCE_FINDINGS),(None,*review.KEY_FINDINGS)):
        s=copy.deepcopy(statements)
        for role,finding in ((SOURCE,source),(KEY,key)):
            if finding is None:
                s["alpha"][role]=None
            elif role==SOURCE and finding=="exact_local_replay_checked":
                s["alpha"][role]=statements["alpha"][SOURCE]
            else:
                s["alpha"][role]=review.prepare_finding(*ctx,"alpha",role,finding,AT,
                    d("independent finding"),seeds["alpha"][role],confirmed=True)
        p={site:{role:r["sha256"] if r is not None else None for role,r in roles.items()}
           for site,roles in s.items()}
        result=review.analyze(*ctx,s,p)["payload"]
        alpha=next(row for row in result["site_reviews"] if row["federation_site"]=="alpha")
        if source not in (None,review.FAVORABLE[SOURCE]) or key not in (None,review.FAVORABLE[KEY]):
            expect="adverse_or_unresolved_review"
        elif source is None or key is None:
            expect="review_missing"
        else:
            expect="two_favorable_attestations"
        assert alpha["review_state"]==expect
        assert result["requires_governance_review"]


def attach(completed):
    native,study,scope,target,args,final=completed
    root,actors,plan_id=native
    package=bridge.build(*args)
    result=store.attach(root,actors["owner"],plan_id,target,package,package["sha256"],
                        bridge.mapping(*args[:2]),d("custody"),confirmed=True)
    return root,actors,plan_id,package,result["association_sha256"]


def test_native_custody_withdrawal_exact_report_and_committee_retraction(reviewed):
    completed,ctx,_,_,statements,pins,report=reviewed
    root,actors,plan_id,package,association=attach(completed)
    acknowledgement=store.acknowledge(root,actors["admin"],association,store.ZERO,
        package,package["sha256"],d("reviewed"),confirmed=True)
    head=acknowledgement["event_head_sha256"]
    published=committee.publish(root,actors["admin"],plan_id,association,head,d("sharing"),confirmed=True)
    arguments=(*ctx,statements,pins,report,report["sha256"])
    with pytest.raises(audit.AuditError,match="admitted custody report"):
        native_custody.withdraw(root,actors["admin2"],association,head,*arguments,d("decision"),confirmed=True)
    admission=registry.admit(root,actors["admin"],association,head,*arguments,d("admission"),confirmed=True)
    assert registry.get_report(root,actors["owner"],association,head,ctx[1])==admission
    before=store.overview(root,actors["owner"],plan_id)["payload"]
    assert before["associations"][0]["federation_custody_reviews"][0]["state"]=="unresolved_custody_review"
    assert not any(row["supplementary_research_jobs"] for row in before["native_suites"])
    assert agent.aggregate(root,"owner")["current_acknowledged_jobs"]==0
    with access.db(root) as conn:
        item=next(r for r in committee.committee_inventory(root,conn,{"fixture"}) if r["release_sha256"]==published["release_sha256"])
        assert item["state"]=="unavailable" and item["projection"] is None
    with pytest.raises(audit.AuditError,match="distinct from owner and report admitter"):
        native_custody.withdraw(root,actors["admin"],association,head,*arguments,d("decision"),confirmed=True)
    for actor in ("owner","other","reader","observer"):
        with pytest.raises((access.AccessDenied,audit.AuditError)):
            native_custody.withdraw(root,actors[actor],association,head,*arguments,
                                    d("decision"),confirmed=True)
    with pytest.raises(access.AccessDenied):
        native_custody.withdraw(root,actors["admin"],association,head,*arguments,d("decision"))
    with pytest.raises(audit.AuditError):
        native_custody.withdraw(root,actors["admin"],association,store.ZERO,*arguments,
                                d("decision"),confirmed=True)
    bad=list(arguments)
    bad[-1]=d("other report")
    with pytest.raises(audit.AuditError):
        native_custody.withdraw(root,actors["admin"],association,head,*bad,d("decision"),confirmed=True)
    assert store.overview(root,actors["owner"],plan_id)["payload"]["associations"][0][
        "association_status"]=="acknowledged_metadata_only"
    result=native_custody.withdraw(root,actors["admin2"],association,head,*arguments,
                                   d("decision"),confirmed=True)
    new=result["payload"]["native_result"]["event_head_sha256"]
    assert registry.recover(root,actors["owner"],association,new)==result
    assert result["payload"]["custody_report_recomputed"]
    assert not result["payload"]["clinical_control_changed"]
    history=store.history(root,actors["owner"],association,new)
    terminal=history["payload"]["events"][-1]["payload"]
    assert terminal["basis_sha256"]==result["payload"]["withdrawal_basis_sha256"]
    assert terminal["reason"]==native_custody.REASON
    assert terminal["actor_id"]=="admin2"
    assert native_custody.verify_withdrawal(root,actors["owner"],association,new,
        result,result["sha256"],*arguments)["payload"]["exact_withdrawal_reproduced"]
    with access.db(root) as conn:
        rows=committee.committee_inventory(root,conn,{"fixture"})
        item=next(r for r in rows if r["release_sha256"]==published["release_sha256"])
        assert item["state"]=="association_withdrawn" and item["projection"] is None
        assert inventory.inspect_connection(conn)["payload"]["association_count"]>=1
    with pytest.raises(audit.AuditError):
        native_custody.withdraw(root,actors["admin"],association,new,*arguments,d("decision"),confirmed=True)


def test_custody_review_does_not_match_another_native_association(reviewed):
    completed,ctx,_,_,statements,pins,report=reviewed
    root,actors,plan_id,package,association=attach(completed)
    with access.db(root) as conn:
        original=store._read_receipt(store._stored(conn,association))
    for field in ("buyer_lock_sha256","buyer_scope_sha256","buyer_plan_id","federation_plan_sha256",
                  "signing_plan_sha256","terminal_recovery_sha256","terminal_head_sha256",
                  "terminal_signed_report_sha256"):
        altered=dict(report["payload"],**{field:d("other")})
        with pytest.raises(audit.AuditError):
            native_custody._match(original,altered)


def test_cli_analysis_and_summary_do_not_require_private_site_keys(reviewed,tmp_path):
    _,ctx,seeds,spec,statements,pins,report=reviewed
    lock,lock_pin,plan,plan_pin,recovery,recovery_pin,head,site_pins=ctx
    folder=tmp_path/"custody-review-cli"
    folder.mkdir(mode=0o700)
    for name,value in (("lock",lock),("review",plan),("recovery",recovery),("site-pins",site_pins),
                       ("statements",statements),("review-pins",pins)):
        io.write(folder/(name+".json"),value)
    p=[]
    for name,pin in (("lock",lock_pin),("review",plan_pin),("recovery",recovery_pin)):
        p.extend(("--"+name,str(folder/(name+".json")),"--"+name+"-sha256",pin))
    for name in ("site-pins","statements","review-pins"):
        p.extend(("--"+name,str(folder/(name+".json"))))
    p.extend(("--expected-head",head))
    out=folder/"report.json"
    assert cli.main(["analyze",*p,"--output",str(out)])==0
    assert io.read(out)==report
    summary=folder/"summary.json"
    assert cli.main(["summary",*p,"--report",str(out),"--report-sha256",report["sha256"],
                     "--output",str(summary)])==0
    assert io.read(summary)==review.restricted_summary(report,report["sha256"])


def test_native_cli_withdrawal_and_owner_reverification(reviewed,tmp_path,monkeypatch):
    completed,ctx,seeds,spec,statements,pins,report=reviewed
    root,actors,plan_id,package,association=attach(completed)
    lock,lock_pin,plan,plan_pin,recovery,recovery_pin,head,site_pins=ctx
    folder=tmp_path/"native-custody-cli"
    folder.mkdir(mode=0o700)
    for name,value in (("lock",lock),("review",plan),("recovery",recovery),("site-pins",site_pins),
                       ("statements",statements),("review-pins",pins),("report",report)):
        io.write(folder/(name+".json"),value)
    p=["--association",association,"--terminal-head",head]
    for name,pin in (("lock",lock_pin),("review",plan_pin),("recovery",recovery_pin),
                     ("report",report["sha256"])):
        p.extend(("--"+name,str(folder/(name+".json")),"--"+name+"-sha256",pin))
    for name in ("site-pins","statements","review-pins"):
        p.extend(("--"+name,str(folder/(name+".json"))))
    from caeval import oversight_institution_cli
    monkeypatch.setattr(oversight_institution_cli,"_password",lambda:PASSWORD)
    admitted=folder/"admitted.json"
    assert native_cli.main(["--workspace",str(root),"--user","admin","admit",*p,
        "--expected-head",store.ZERO,"--admission-basis-sha256",d("admission"),
        "--confirm","--output",str(admitted)])==0
    result=folder/"withdrawal.json"
    assert native_cli.main(["--workspace",str(root),"--user","admin2","withdraw",*p,
        "--expected-head",store.ZERO,"--decision-basis-sha256",d("decision"),
        "--confirm","--output",str(result)])==0
    env=io.read(result)
    final=env["payload"]["native_result"]["event_head_sha256"]
    verified=folder/"verified.json"
    assert native_cli.main(["--workspace",str(root),"--user","owner","verify-withdrawal",*p,
        "--expected-head",final,"--withdrawal",str(result),"--withdrawal-sha256",env["sha256"],
        "--output",str(verified)])==0
    assert io.read(verified)["payload"]["exact_withdrawal_reproduced"]
    recovered=folder/"recovered.json"
    assert native_cli.main(["--workspace",str(root),"--user","owner","recover-withdrawal",
        "--association",association,"--expected-head",final,"--output",str(recovered)])==0
    assert io.read(recovered)==env


def test_registration_order_and_distinct_native_administrator(completed):
    ctx,seeds,spec=materials(completed)
    native,_,_,_,_,_=completed
    root,actors,plan_id=native
    for name in ("owner","other","reader","observer","disabled"):
        with pytest.raises(access.AccessDenied):
            registry.register(root,actors[name],*ctx[:4],d("basis"),confirmed=True)
    with pytest.raises(access.AccessDenied):
        registry.register(root,actors["admin"],*ctx[:4],d("basis"))
    wrong=list(ctx[:4])
    wrong[3]=d("wrong review")
    with pytest.raises(audit.AuditError):
        registry.register(root,actors["admin"],*wrong,d("basis"),confirmed=True)
    result=registry.register(root,actors["admin"],*ctx[:4],d("basis"),confirmed=True)
    assert result["payload"]["registered_before_native_attachment"]
    assert not result["payload"]["external_preregistration_verified"]
    assert not result["payload"]["trusted_timestamp_verified"]
    assert registry.get_registration(root,actors["owner"],ctx[1])==result
    with pytest.raises(access.AccessDenied):
        registry.get_registration(root,actors["other"],ctx[1])
    with pytest.raises(audit.AuditError):
        registry.register(root,actors["admin2"],*ctx[:4],d("other basis"),confirmed=True)


def test_late_registration_is_rejected_and_emergency_withdrawal_stays_available(completed):
    ctx,seeds,spec=materials(completed)
    root,actors,plan_id,package,association=attach(completed)
    with pytest.raises(audit.AuditError,match="precede native attachment"):
        registry.register(root,actors["admin"],*ctx[:4],d("late"),confirmed=True)
    view=store.overview(root,actors["owner"],plan_id)["payload"]["associations"][0]
    assert view["federation_custody_reviews"][0]["state"]=="review_not_registered"
    result=store.withdraw(root,actors["admin"],association,store.ZERO,
        "source_custody_uncertain",d("urgent external concern"),confirmed=True)
    assert result["association_status"]=="withdrawn"
    with pytest.raises(audit.AuditError):
        registry.recover(root,actors["owner"],association,result["event_head_sha256"])


def test_admission_one_exact_report_and_stale_or_wrong_pins_rejected(reviewed):
    completed,ctx,_,_,statements,pins,report=reviewed
    root,actors,plan_id,package,association=attach(completed)
    material=(*ctx,statements,pins,report,report["sha256"])
    before=registry.get_registration(root,actors["owner"],ctx[1])
    with access.db(root) as conn:
        initial=registry.inspect_connection(conn)
    for name in ("owner","other","reader","observer","disabled"):
        with pytest.raises(access.AccessDenied):
            registry.admit(root,actors[name],association,store.ZERO,*material,d("basis"),confirmed=True)
    with pytest.raises(access.AccessDenied):
        registry.admit(root,actors["admin"],association,store.ZERO,*material,d("basis"))
    for head,bad in ((d("wrong head"),material),(store.ZERO,(*material[:-1],d("wrong report")))):
        with pytest.raises(audit.AuditError):
            registry.admit(root,actors["admin"],association,head,*bad,d("basis"),confirmed=True)
    with access.db(root) as conn:
        assert registry.inspect_connection(conn)==initial
    result=registry.admit(root,actors["admin"],association,store.ZERO,*material,d("basis"),confirmed=True)
    p=result["payload"]
    assert p["review_registration_sha256"]==before["sha256"]
    assert p["admitted_at_association_head_sha256"]==store.ZERO
    assert p["summary"]["payload"]["requires_governance_review"]
    for token in ("site_reviews","signature_hex","public_key_hex","alpha","gamma","registered_episodes"):
        assert token not in json.dumps(result)
    with pytest.raises(audit.AuditError,match="already admitted"):
        registry.admit(root,actors["admin2"],association,store.ZERO,*material,d("other"),confirmed=True)
    with pytest.raises(access.AccessDenied):
        registry.get_report(root,actors["other"],association,store.ZERO,ctx[1])
    ack=store.acknowledge(root,actors["admin2"],association,store.ZERO,package,
                          package["sha256"],d("replay"),confirmed=True)
    head=ack["event_head_sha256"]
    assert registry.get_report(root,actors["owner"],association,head,ctx[1])==result
    with pytest.raises(audit.AuditError,match="unresolved custody review"):
        committee.publish(root,actors["admin2"],plan_id,association,head,d("share"),confirmed=True)
    with access.db(root) as conn:
        checkpoint=registry.inspect_connection(conn)
        assert checkpoint["payload"]["registration_count"]==1
        assert checkpoint["payload"]["report_count"]==1
        assert checkpoint["payload"]["withdrawal_count"]==0
        assert registry.check_checkpoint(conn,checkpoint,checkpoint["sha256"])==checkpoint
        with pytest.raises(audit.AuditError):
            registry.check_checkpoint(conn,initial,initial["sha256"])


@pytest.mark.parametrize("kind",[
    "registration_payload","registration_pin","registration_index",
    "admission_payload","admission_pin","admission_index","admission_order",
    "withdrawal_payload","withdrawal_pin","withdrawal_index","withdrawal_order",
])
def test_native_registry_tamper_fails_closed(reviewed,kind):
    completed,ctx,_,_,statements,pins,report=reviewed
    root,actors,plan_id,package,association=attach(completed)
    material=(*ctx,statements,pins,report,report["sha256"])
    admission=registry.admit(root,actors["admin"],association,store.ZERO,*material,d("basis"),confirmed=True)
    result=native_custody.withdraw(root,actors["admin2"],association,store.ZERO,*material,
                                  d("decision"),confirmed=True)
    head=result["payload"]["native_result"]["event_head_sha256"]
    reg=registry.get_registration(root,actors["admin"],ctx[1])
    with access.db(root) as conn:
        before=registry.inspect_connection(conn)
        conn.execute("SAVEPOINT tamper")
        if kind.endswith("_payload"):
            table,column,key={
                "registration_payload":(registry.TABLES[0],"lock_digest",ctx[1]),
                "admission_payload":(registry.TABLES[1],"lock_digest",ctx[1]),
                "withdrawal_payload":(registry.TABLES[2],"association",association),
            }[kind]
            conn.execute("UPDATE "+table+" SET payload='{}' WHERE "+column+"=?",(key,))
        elif kind.endswith("_pin"):
            action,pin={
                "registration_pin":(registry.REGISTER_PIN,reg["sha256"]),
                "admission_pin":(registry.ADMIT_PIN,admission["sha256"]),
                "withdrawal_pin":(registry.WITHDRAW_PIN,result["sha256"]),
            }[kind]
            conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(action,pin))
        elif kind.endswith("_index"):
            action,index={
                "registration_index":(registry.REGISTER_ACTION,ctx[1]),
                "admission_index":(registry.ADMIT_ACTION,ctx[1]),
                "withdrawal_index":(registry.WITHDRAW_ACTION,association),
            }[kind]
            conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(action,index))
        else:
            action,pin,actor=(registry.ADMIT_PIN,admission["sha256"],"admin") if kind=="admission_order" else (
                registry.WITHDRAW_PIN,result["sha256"],"admin2")
            conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(action,pin))
            conn.execute("INSERT INTO audit(seq,at,actor,action,object_id,outcome) VALUES(?,?,?,?,?,?)",
                         (-1,0,actor,action,pin,"ok"))
        try:
            with pytest.raises(audit.AuditError):
                registry.inspect_connection(conn)
            with pytest.raises(audit.AuditError):
                inventory.inspect_connection(conn)
        finally:
            conn.execute("ROLLBACK TO tamper")
            conn.execute("RELEASE tamper")
        assert registry.inspect_connection(conn)==before
    assert registry.recover(root,actors["owner"],association,head)==result


def test_registration_cli_recovery_and_inventory(completed,tmp_path,monkeypatch):
    ctx,seeds,spec=materials(completed)
    native,_,_,_,_,_=completed
    root,actors,plan_id=native
    folder=tmp_path/"registry-cli"
    folder.mkdir(mode=0o700)
    lock,pin,plan,plan_pin=ctx[:4]
    io.write(folder/"lock.json",lock)
    io.write(folder/"plan.json",plan)
    from caeval import oversight_institution_cli
    monkeypatch.setattr(oversight_institution_cli,"_password",lambda:PASSWORD)
    command=["--workspace",str(root),"--user","admin"]
    out=folder/"registered.json"
    assert native_cli.main([*command,"register","--lock",str(folder/"lock.json"),"--lock-sha256",pin,
        "--review",str(folder/"plan.json"),"--review-sha256",plan_pin,
        "--registration-basis-sha256",d("basis"),"--confirm","--output",str(out)])==0
    recovered=folder/"registration.json"
    assert native_cli.main(["--workspace",str(root),"--user","owner","registration",
        "--lock-sha256",pin,"--output",str(recovered)])==0
    assert io.read(out)==io.read(recovered)
    inv=folder/"inventory.json"
    assert native_cli.main([*command,"inventory","--output",str(inv)])==0
    check=folder/"check.json"
    assert native_cli.main([*command,"check-checkpoint","--checkpoint",str(inv),
        "--checkpoint-sha256",io.read(inv)["sha256"],"--output",str(check)])==0
    assert io.read(check)==io.read(inv)


def test_retention_preview_binds_exact_custody_review_inventory(reviewed):
    from caeval import institution_retention as retention
    completed,ctx,_,_,statements,pins,report=reviewed
    root,actors,plan_id,package,association=attach(completed)
    policy={"expired_session_grace_days":0,"failure_retention_days":1,
            "synthetic_fhir_retention_days":None,"hold_all":True,
            "synthetic_holds":[],"rationale":"Synthetic custody metadata must remain protected"}
    retention.approve(root,actors["admin"],policy,None,confirmed=True)
    before=retention.preview(root,services_stopped=True)
    assert before["protected_custody_review_registrations_retained"]==1
    assert before["protected_custody_review_reports_retained"]==0
    material=(*ctx,statements,pins,report,report["sha256"])
    registry.admit(root,actors["admin"],association,store.ZERO,*material,d("basis"),confirmed=True)
    after=retention.preview(root,services_stopped=True,as_of=before["as_of"])
    assert after["protected_custody_review_reports_retained"]==1
    assert before["protected_custody_review_inventory_sha256"]!=after["protected_custody_review_inventory_sha256"]
    assert before["digest"]!=after["digest"]
    with pytest.raises((ValueError,RuntimeError)):
        retention.apply(root,before["as_of"],before["digest"],services_stopped=True,confirmed=True)
    result=native_custody.withdraw(root,actors["admin2"],association,store.ZERO,*material,
                                  d("decision"),confirmed=True)
    final=retention.preview(root,services_stopped=True,as_of=before["as_of"])
    assert final["protected_custody_review_withdrawals_retained"]==1
    assert final["protected_custody_review_inventory_sha256"]!=after["protected_custody_review_inventory_sha256"]
    view=retention.view(root,actors["admin"])["protected_custody_review_metadata"]
    assert view=={"registration_count":1,"report_count":1,"withdrawal_count":1,
                  "eligible_for_automated_deletion":0,"external_source_packages_included":False}
    assert registry.recover(root,actors["owner"],association,
        result["payload"]["native_result"]["event_head_sha256"])==result
