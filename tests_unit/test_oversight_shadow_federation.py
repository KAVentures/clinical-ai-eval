"""Synthetic site-local shadow federation acceptance using native journals."""
import copy
import itertools
import json
import os
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_change_identity as identity
from caeval import oversight_shadow_protocol as shadow
from caeval import oversight_shadow_store as local_store
from caeval import oversight_shadow_federation as fed
from caeval import oversight_shadow_federation_cli as cli
from caeval import oversight_shadow_federation_store as coordinator
from caeval import oversight_shadow_federation_store_cli as store_cli
from caeval import oversight_replay_io as io
from tests_unit.test_oversight_shadow import (
    d, snapshot, spec, site, exposure, prediction, outcome, reference, feed,
    START, CUTOFF, LATE, head, append, context,
)

FROZEN="2026-01-01T12:00:00Z"


def make_context(label,labels,mutator=None):
    raw=snapshot()["payload"]
    fields=("snapshot_id","scope_sha256","observed_at","observer_id","components")
    b={k:copy.deepcopy(raw[k]) for k in fields}
    b.update(snapshot_id="target-"+label,scope_sha256=d("scope-"+label))
    base=identity.freeze(b)
    protocol=spec()
    protocol.update(study_id="study-"+label,scope_sha256=b["scope_sha256"],
                    sites=[site(quotas=(len(labels),))])
    if mutator:
        mutator(protocol)
    plan=shadow.freeze(base,base["sha256"],protocol)
    return base,base["sha256"],plan,plan["sha256"]


def inputs(root,label,labels,*,feed_state="complete_attested",feed_units=None,
           include_predictions=True):
    ctx=make_context(label,labels)
    journal=root/(label+".sqlite")
    checkpoint=local_store.initialize(journal,*ctx)
    units=["unit-"+str(i) for i in range(len(labels))]
    events=[]
    for unit in units:
        append(ctx,events,exposure(ctx,unit))
    if include_predictions:
        for unit in units:
            append(ctx,events,prediction(ctx,unit))
    sources={}
    for unit in units:
        sources[unit]=append(ctx,events,outcome(unit))
    for unit,label_value in zip(units,labels):
        if label_value is None:
            continue
        for role in ("primary_a","primary_b"):
            append(ctx,events,reference(unit,sources[unit],role,label=label_value))
    append(ctx,events,feed(ctx,units if feed_units is None else feed_units,state=feed_state))
    # Reuse the canonical transactional journal, not a bespoke export.
    raw=[{k:e["payload"][k] for k in ("kind","site_id","actor_id","recorded_at","data")}
         for e in events]
    committed=local_store.append_batch(journal,*ctx,checkpoint["payload"]["head_sha256"],raw)
    assert committed["payload"]["head_sha256"]==head(events)
    package=local_store.export(journal,*ctx,head(events))
    key=d("secret-"+label)
    enrolment=fed.enrol(*ctx,label,fed.key_commitment(key),d("scope-basis-"+label))
    return {"label":label,"context":ctx,"package":package,"head":head(events),
            "key":key,"enrolment":enrolment,"journal":journal}


def plan_spec(sites):
    return {"federation_id":"federation-test","frozen_at":FROZEN,"as_of":CUTOFF,
            "governance_basis_sha256":d("governance"),"release_basis_sha256":d("release"),
            "minimum_cell_count":2,"sites":[
                {"enrolment":s["enrolment"],"enrolment_sha256":s["enrolment"]["sha256"]}
                for s in sites]}


def args(plan,s):
    return (plan,plan["sha256"],s["label"],*s["context"],
            s["package"],s["package"]["sha256"],s["head"],s["key"])


def receipt(plan,s):
    return fed.prepare(*args(plan,s),confirmed=True)


@pytest.fixture
def study(tmp_path):
    a=inputs(tmp_path,"alpha",["event","event","non_event","non_event",None,None])
    b=inputs(tmp_path,"beta",["event","non_event","non_event","non_event"])
    c=inputs(tmp_path,"gamma",["event","event","non_event","non_event"],
             feed_units=["unit-0","unit-1","unit-2","other-unit"])
    plan=fed.freeze(plan_spec([c,a,b]))
    return plan,{s["label"]:s for s in (a,b,c)}


def all_data(plan,sites):
    receipts={name:receipt(plan,s) for name,s in sites.items()}
    pins={name:r["sha256"] for name,r in receipts.items()}
    keys={name:s["key"] for name,s in sites.items()}
    return receipts,pins,keys


def test_native_local_journal_replay_and_privacy_minimized_receipts(study):
    plan,sites=study
    receipts,pins,keys=all_data(plan,sites)
    for name,s in sites.items():
        r=receipts[name]
        assert fed.verify_local(*args(plan,s),r,r["sha256"])
        data=json.dumps(r)
        for secret in (s["key"],"unit-0","s1-primary_a","episode_key","patient_group_key",
                       "exposure_source_sha256","outcome_source_event_sha256","actors",
                       "restricted_episode_results","site_window_inventory"):
            assert secret not in data
        assert not r["payload"]["body"]["clinical_validation"]
    a=receipts["alpha"]["payload"]["body"]
    assert a["release_state"]=="released_registered_frame"
    assert a["registered_frame"]=={"registered_episodes":6,"known_reference_events":2,
                                   "known_reference_non_events":2,"unknown_reference_labels":2}
    assert a["logical_registered_event_rate_range"]==[
        {"numerator":1,"denominator":3},{"numerator":2,"denominator":3}]
    for name,state in (("beta","suppressed_small_cells"),("gamma","withheld_unreconciled_frame")):
        b=receipts[name]["payload"]["body"]
        assert b["release_state"]==state and b["registered_frame"] is None
        assert b["logical_registered_event_rate_range"] is None
    report=fed.aggregate(plan,plan["sha256"],receipts,pins,keys)
    assert fed.verify_report(plan,plan["sha256"],receipts,pins,keys,report,report["sha256"])
    p=report["payload"]
    assert p["planned_sites"]==3 and p["received_sites"]==3
    assert p["all_sites_received"] and not p["all_sites_released_counts"]
    assert p["pooled_risk_estimate"] is None and p["pooled_patient_or_episode_denominator"] is None
    assert not p["local_replays_independently_verified_by_coordinator"]
    assert not p["asymmetric_site_signatures_verified"]
    assert not p["differential_privacy"] and not p["public_release"]
    assert not p["cross_site_statistical_inference"]


def test_missing_sites_remain_in_locked_roster(study):
    plan,sites=study
    a=receipt(plan,sites["alpha"])
    report=fed.aggregate(plan,plan["sha256"],{"alpha":a},
                         {"alpha":a["sha256"],"beta":None,"gamma":None},
                         {"alpha":sites["alpha"]["key"]})["payload"]
    assert report["site_state_counts"]["not_received"]==2
    assert not report["all_sites_received"]
    assert [r["federation_site"] for r in report["site_results"]]==["alpha","beta","gamma"]
    assert all(r["registered_frame"] is None for r in report["site_results"][1:])
    zero=fed.aggregate(plan,plan["sha256"],{},dict.fromkeys(sites),{})["payload"]
    assert zero["received_sites"]==0 and zero["site_state_counts"]["not_received"]==3
    assert zero["pooled_risk_estimate"] is None


@pytest.mark.parametrize("mutate",[
    lambda s:s.update(minimum_cell_count=1),
    lambda s:s.update(minimum_cell_count=True),
    lambda s:s.update(minimum_cell_count=1001),
    lambda s:s.update(frozen_at="2025-12-31T12:00:00Z"),
    lambda s:s.update(frozen_at="2026-01-02T00:00:01Z"),
    lambda s:s.update(as_of="2026-01-03T01:59:59Z"),
    lambda s:s.update(sites=s["sites"][:1]),
    lambda s:s["sites"].append(copy.deepcopy(s["sites"][0])),
    lambda s:s["sites"][0].update(enrolment_sha256=d("wrong")),
])
def test_bad_prospective_plan_rejected(study,mutate):
    plan,sites=study
    raw=plan_spec(list(sites.values()))
    mutate(raw)
    with pytest.raises(audit.AuditError):
        fed.freeze(raw)


@pytest.mark.parametrize("field,value",[
    ("endpoint_id","different-endpoint"),("reference_protocol_sha256",d("different-reference")),
    ("independent_unit_protocol_sha256",d("different-unit")),
    ("outcome_horizon_seconds",7200),("mode","approved_shadow_research"),
])
def test_incomparable_declared_contract_rejected(study,field,value):
    _,sites=study
    a,b=sites["alpha"],sites["beta"]
    raw=copy.deepcopy(b["enrolment"]["payload"])
    raw[field]=value
    if field=="outcome_horizon_seconds":
        raw["earliest_final_cutoff"]="2026-01-03T03:00:00Z"
    altered=dict(b,enrolment=audit._seal(fed.ENROLMENT,raw))
    s=plan_spec([a,altered])
    s["as_of"]="2026-01-04T00:00:00Z"
    with pytest.raises(audit.AuditError,match="definition differs"):
        fed.freeze(s)


def test_same_site_key_and_duplicate_local_snapshot_rejected(study):
    _,sites=study
    for field in ("key_commitment_sha256","snapshot_sha256","protocol_sha256","federation_site"):
        a,b=sites["alpha"],sites["beta"]
        raw=copy.deepcopy(b["enrolment"]["payload"])
        raw[field]=a["enrolment"]["payload"][field]
        with pytest.raises(audit.AuditError,match="duplicate federation"):
            fed.freeze(plan_spec([a,dict(b,enrolment=audit._seal(fed.ENROLMENT,raw))]))


def test_prepare_refuses_wrong_scope_key_pin_and_confirmation(study):
    plan,sites=study
    a=sites["alpha"]
    local=list(args(plan,a))
    with pytest.raises(audit.AuditError,match="explicit"):
        fed.prepare(*local)
    for index,value in ((2,"beta"),(2,"unknown"),(4,d("bad-snapshot")),
                        (6,d("bad-protocol")),(8,d("bad-package")),(9,d("bad-head")),
                        (10,sites["beta"]["key"])):
        changed=list(local)
        changed[index]=value
        with pytest.raises(audit.AuditError):
            fed.prepare(*changed,confirmed=True)
    b=sites["beta"]
    changed=[plan,plan["sha256"],"alpha",*b["context"],b["package"],
             b["package"]["sha256"],b["head"],a["key"]]
    with pytest.raises(audit.AuditError,match="local protocol differs"):
        fed.prepare(*changed,confirmed=True)


def test_receipt_pin_key_roster_and_mac_are_independent(study):
    plan,sites=study
    receipts,pins,keys=all_data(plan,sites)
    for mutated in (
        (dict(receipts,unknown=receipts["alpha"]),pins,keys),
        (receipts,{k:v for k,v in pins.items() if k!="beta"},keys),
        (receipts,dict(pins,beta=None),keys),
        (receipts,dict(pins,alpha=d("wrong")),keys),
        (receipts,pins,dict(keys,alpha=keys["beta"])),
        (receipts,pins,dict(keys,extra=d("extra"))),
    ):
        with pytest.raises(audit.AuditError):
            fed.aggregate(plan,plan["sha256"],*mutated)
    r=copy.deepcopy(receipts["alpha"]["payload"])
    r["site_mac_sha256"]=d("invalid MAC")
    altered=audit._seal(fed.RECEIPT,r)
    with pytest.raises(audit.AuditError,match="MAC"):
        fed.aggregate(plan,plan["sha256"],dict(receipts,alpha=altered),
                      dict(pins,alpha=altered["sha256"]),keys)


@pytest.mark.parametrize("field,value",[
    ("federation_site","beta"),("as_of",LATE),("plan_sha256",d("other-plan")),
    ("clinical_validation",True),("decision_grade",0),("public_release",True),
    ("logical_registered_event_rate_range",None),("raw_episode","PRIVATE"),
    ("registered_frame",{"registered_episodes":4,"known_reference_events":1,
                         "known_reference_non_events":3,"unknown_reference_labels":0}),
    ("registered_frame",{"registered_episodes":4,"known_reference_events":4,
                         "known_reference_non_events":0,"unknown_reference_labels":0}),
])
def test_even_authenticated_receipt_must_obey_locked_contract(study,field,value):
    plan,sites=study
    receipts,pins,keys=all_data(plan,sites)
    body=copy.deepcopy(receipts["alpha"]["payload"]["body"])
    body[field]=value
    forged=audit._seal(fed.RECEIPT,{"body":body,"site_mac_sha256":fed._mac(keys["alpha"],body)})
    with pytest.raises(audit.AuditError):
        fed.aggregate(plan,plan["sha256"],dict(receipts,alpha=forged),
                      dict(pins,alpha=forged["sha256"]),keys)


def test_suppressed_receipt_cannot_smuggle_complementary_counts(study):
    plan,sites=study
    receipts,pins,keys=all_data(plan,sites)
    body=copy.deepcopy(receipts["beta"]["payload"]["body"])
    body["registered_frame"]={"registered_episodes":4,"known_reference_events":0,
        "known_reference_non_events":2,"unknown_reference_labels":2}
    forged=audit._seal(fed.RECEIPT,{"body":body,"site_mac_sha256":fed._mac(keys["beta"],body)})
    with pytest.raises(audit.AuditError,match="contains counts"):
        fed.aggregate(plan,plan["sha256"],dict(receipts,beta=forged),
                      dict(pins,beta=forged["sha256"]),keys)


def test_exhaustive_partition_suppression_and_exact_logical_bounds():
    for k in range(2,7):
        for event,non_event,unknown in itertools.product(range(9),repeat=3):
            values=(event,non_event,unknown)
            n=sum(values)
            c={"registered_episodes":n,"known_reference_events":event,
               "known_reference_non_events":non_event,"unknown_reference_labels":unknown}
            assert fed._counts(c)==c
            positive=sum(v>0 for v in values)
            expected=positive>=2 and not any(0<v<k for v in values)
            assert fed._disclosable(c,k)==expected
            if n:
                bounds=fed._ratio(c)
                actual=[Fraction(x["numerator"],x["denominator"]) for x in bounds]
                assert actual==[Fraction(event,n),Fraction(event+unknown,n)]
            else:
                assert fed._ratio(c) is None


def test_coordinator_terminal_finalization_and_recovery(study,tmp_path):
    plan,sites=study
    receipts,pins,keys=all_data(plan,sites)
    j=tmp_path/"federation.sqlite"
    created=coordinator.initialize(j,plan,plan["sha256"])
    h=created["payload"]["head_sha256"]
    assert h==coordinator.genesis(plan["sha256"])
    assert created["payload"]["phase"]=="collecting"
    with pytest.raises(FileExistsError):
        coordinator.initialize(j,plan,plan["sha256"])
    with pytest.raises(audit.AuditError):
        coordinator.export(j,plan,plan["sha256"],h,pins,keys)
    first=coordinator.admit(j,plan,plan["sha256"],h,"alpha",receipts["alpha"],
                            pins["alpha"],keys["alpha"],confirmed=True)
    h2=first["payload"]["head_sha256"]
    assert coordinator.status(j,plan,plan["sha256"],h2)==first
    with pytest.raises(audit.AuditError,match="head"):
        coordinator.status(j,plan,plan["sha256"],h)
    with pytest.raises(audit.AuditError):
        coordinator.admit(j,plan,plan["sha256"],h2,"alpha",receipts["alpha"],
                           pins["alpha"],keys["alpha"],confirmed=True)
    assert "registered_frame" not in json.dumps(first)
    with pytest.raises(audit.AuditError):
        coordinator.finalize(j,plan,plan["sha256"],h2,pins,keys,confirmed=True)
    assert coordinator.status(j,plan,plan["sha256"],h2)==first
    third=coordinator.admit(j,plan,plan["sha256"],h2,"gamma",receipts["gamma"],
                            pins["gamma"],keys["gamma"],confirmed=True)
    h3=third["payload"]["head_sha256"]
    final_pins=dict(pins,beta=None)
    final_keys={k:v for k,v in keys.items() if k!="beta"}
    final=coordinator.finalize(j,plan,plan["sha256"],h3,final_pins,final_keys,confirmed=True)
    checkpoint=final["payload"]["checkpoint"]["payload"]
    assert checkpoint["phase"]=="finalized"
    final_head=checkpoint["head_sha256"]
    assert final["payload"]["report"]==fed.aggregate(plan,plan["sha256"],
        {k:v for k,v in receipts.items() if k!="beta"},final_pins,final_keys)
    assert coordinator.export(j,plan,plan["sha256"],final_head,final_pins,final_keys)==final
    with pytest.raises(audit.AuditError,match="already finalized"):
        coordinator.finalize(j,plan,plan["sha256"],final_head,final_pins,final_keys,confirmed=True)
    with pytest.raises(audit.AuditError,match="already finalized"):
        coordinator.admit(j,plan,plan["sha256"],final_head,"beta",receipts["beta"],
                          pins["beta"],keys["beta"],confirmed=True)
    with pytest.raises(audit.AuditError):
        coordinator.export(j,plan,plan["sha256"],final_head,final_pins,dict(final_keys,alpha=keys["beta"]))
    backup=coordinator.backup(j,plan,plan["sha256"],final_head,final_pins,final_keys)
    restored=coordinator.restore_new(tmp_path/"restored.sqlite",plan,plan["sha256"],
        final_head,final_pins,final_keys,backup,backup["sha256"])
    assert restored==final
    for key in keys.values():
        assert key.encode() not in j.read_bytes() and key not in json.dumps(backup)
    with pytest.raises(audit.AuditError):
        coordinator.verify_backup(plan,plan["sha256"],h3,final_pins,final_keys,backup,backup["sha256"])


def test_concurrent_admission_uses_exact_external_head(study,tmp_path):
    plan,sites=study
    receipts,pins,keys=all_data(plan,sites)
    j=tmp_path/"concurrent.sqlite"
    h=coordinator.initialize(j,plan,plan["sha256"])["payload"]["head_sha256"]
    def admit(name):
        try:
            return coordinator.admit(j,plan,plan["sha256"],h,name,receipts[name],pins[name],
                                     keys[name],confirmed=True)
        except audit.AuditError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(admit,("alpha","beta")))
    winners=[r for r in results if r is not None]
    assert len(winners)==1
    assert winners[0]["payload"]["admitted_site_count"]==1


def test_coordinator_corruption_detected(study,tmp_path):
    import sqlite3
    plan,sites=study
    a=sites["alpha"]
    r=receipt(plan,a)
    j=tmp_path/"tamper.sqlite"
    h=coordinator.initialize(j,plan,plan["sha256"])["payload"]["head_sha256"]
    h=coordinator.admit(j,plan,plan["sha256"],h,"alpha",r,r["sha256"],a["key"],
                       confirmed=True)["payload"]["head_sha256"]
    with sqlite3.connect(j) as conn:
        conn.execute("UPDATE federation_events SET payload='{}' WHERE sequence=1")
    with pytest.raises(audit.AuditError):
        coordinator.status(j,plan,plan["sha256"],h)


def test_site_publication_deterministic_exclusive_path(study,tmp_path):
    plan,sites=study
    a=sites["alpha"]
    folder=tmp_path/"release"
    folder.mkdir(mode=0o700)
    result=coordinator.publish_site_once(folder,*args(plan,a),confirmed=True)
    file=folder/result["payload"]["receipt_filename"]
    assert io.read(file)==receipt(plan,a)
    with pytest.raises(FileExistsError):
        coordinator.publish_site_once(folder,*args(plan,a),confirmed=True)
    assert len(list(folder.iterdir()))==1
    if os.name=="posix":
        assert file.stat().st_mode & 0o077==0


def test_cli_aggregate_and_coordinator_status(study,tmp_path):
    plan,sites=study
    receipts,pins,keys=all_data(plan,sites)
    private=tmp_path/"cli"
    private.mkdir(mode=0o700)
    for name,value in (("plan",plan),("receipts",receipts),("pins",pins),("keys",keys)):
        io.write(private/(name+".json"),value)
    p=["--plan",str(private/"plan.json"),"--plan-sha256",plan["sha256"]]
    extra=[item for name in ("receipts","pins","keys")
           for item in ("--"+name,str(private/(name+".json")))]
    result=private/"aggregate.json"
    assert cli.main(["aggregate",*p,*extra,"--output",str(result)])==0
    assert io.read(result)==fed.aggregate(plan,plan["sha256"],receipts,pins,keys)
    j=private/"coordinator.sqlite"
    init=private/"init.json"
    assert store_cli.main(["initialize",*p,"--journal",str(j),"--output",str(init)])==0
    h=io.read(init)["payload"]["head_sha256"]
    status=private/"status.json"
    assert store_cli.main(["status",*p,"--journal",str(j),"--expected-head",h,
                           "--output",str(status)])==0
    assert io.read(status)==io.read(init)
    assert store_cli.main(["status",*p,"--journal",str(j),"--expected-head",h,
                           "--output",str(status)])==2
