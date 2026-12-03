"""Synthetic signed federation -> canonical replay -> native buyer evidence."""
import copy
import inspect
import itertools
import json

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_federation_replay_bridge as bridge
from caeval import oversight_federation_replay_bridge_cli as cli
from caeval import oversight_shadow_federation as fed
from caeval import oversight_shadow_federation_signatures as signing
from caeval import oversight_shadow_federation_signed_store as signed_store
from caeval import oversight_replay_registry as registry
from caeval import oversight_replay_batch as batch
from caeval import oversight_replay_package as replay
from caeval import oversight_replay_rehearsal as rehearsal
from caeval import oversight_replay_io as io
from caeval import oversight_institution_handoff as handoff
from caeval import oversight_institution_store as store
from caeval import oversight_institution_inventory as inventory
from caeval import oversight_native_federation_lock as registration
from caeval import oversight_institution_cli as native_cli
from tests_unit.test_oversight_institution_handoff import PASSWORD
from caeval import oversight_institution_web as web
from caeval import oversight_committee_release as committee
from caeval import institution_access as access
from caeval import research_buyer_coverage as coverage
from tests_unit.test_oversight_institution_handoff import workspace, native, create_native
from tests_unit.test_oversight_shadow_federation import study, FROZEN, d
from tests_unit.test_oversight_shadow_federation_signatures import signed_study, signed_data
from tests_unit.test_oversight_shadow_federation_signed_store import setup, admit


def spec(scope):
    return {"frozen_at":FROZEN,"job_id":"signed-federation",
            "purpose_sha256":d("purpose"),"association_basis_sha256":d("association"),
            "programme_protocol_sha256":d("programme"),"runtime_basis_sha256":d("runtime"),
            "source_custody_basis_sha256":d("custody"),"scope_relationship_basis_sha256":d("scope-review"),
            "related_suites":[scope["payload"]["native_required_suites"][0]["suite"]]}


@pytest.fixture
def locked(native,signed_study):
    root,actors,plan_id=native
    target=d("native-target:"+plan_id)
    scope=store.scope(root,actors["owner"],plan_id,target)
    federation,sites,seeds,roster=signed_study
    lock=bridge.freeze(scope,scope["sha256"],federation,federation["sha256"],
                       roster,roster["sha256"],spec(scope))
    return native,signed_study,scope,target,lock


def complete(locked,tmp_path,*,register=True):
    native,signed_study,scope,target,lock=locked
    if register:
        root,actors,_=native
        registration.register(root,actors["owner"],lock,lock["sha256"],
                              d("independent-preregistration-basis"),confirmed=True)
    journal,context,receipts,pins,head=setup(signed_study,tmp_path)
    for site in ("alpha","gamma"):
        head=admit(journal,context,head,site,receipts,pins)["payload"]["head_sha256"]
    pins=dict(pins,beta=None)
    final=signed_store.finalize(journal,*context,head,pins,confirmed=True)
    head=final["payload"]["checkpoint"]["payload"]["head_sha256"]
    recovery=signed_store.backup(journal,*context,head,pins)
    args=(lock,lock["sha256"],recovery,recovery["sha256"],head,pins)
    return native,signed_study,scope,target,args,final


@pytest.fixture
def completed(locked,tmp_path):
    return complete(locked,tmp_path)


def test_registry_v1_inventory_and_batch_remain_default():
    """The old registry retains the exact original format and method roster."""
    old=registry.inventory()
    assert old["schema"]=="protected-replay-registry/1"
    assert len(old["payload"]["methods"])==21
    assert bridge.METHOD not in registry.REGISTRY
    assert old["payload"]["methods"]==[registry.REGISTRY[k].descriptor() for k in sorted(registry.REGISTRY)]
    new=registry.inventory(registry.VERSION_2)
    assert new["schema"]=="protected-replay-registry/2"
    assert new["sha256"]!=old["sha256"]
    assert [r for r in new["payload"]["methods"] if r["method_id"]!=bridge.METHOD]==old["payload"]["methods"]
    method=registry.get(bridge.METHOD)
    assert tuple(inspect.signature(bridge.analyze).parameters)==method.arguments
    assert method.schema==bridge.REPORT_SCHEMA
    plan,inputs=rehearsal.fixture(complete=True)
    assert plan["payload"]["registry_sha256"]==old["sha256"]
    package=replay.build(plan,plan["sha256"],inputs,inputs["sha256"])
    assert replay.verify(package,package["sha256"])["plan"]==plan


def test_federation_result_exact_replay_and_missing_site_visibility(completed):
    native,signed_study,scope,target,args,final=completed
    direct=bridge.analyze(*args)
    assert bridge.verify_report(*args,direct,direct["sha256"])
    p=direct["payload"]
    signed_report=final["payload"]["report"]
    assert p["terminal_signed_report_sha256"]==signed_report["sha256"]
    assert p["site_state_counts"]==signed_report["payload"]["aggregate"]["payload"]["site_state_counts"]
    assert p["site_state_counts"]=={"not_received":1,"released_registered_frame":1,
        "suppressed_small_cells":0,"withheld_unreconciled_frame":1}
    assert p["planned_sites"]==3 and p["received_sites"]==2
    assert p["buyer_scope_sha256"]==scope["sha256"] and p["target_identity_sha256"]==target
    assert p["source_mode"]=="synthetic_rehearsal"
    assert p["pooled_risk_estimate"] is None and p["pooled_patient_or_episode_denominator"] is None
    assert not p["original_local_site_data_independently_replayed"]
    assert not p["clinical_scope_equivalence_verified"]
    assert not p["deployment_authorized"]
    for token in ("alpha","gamma","registered_episodes","known_reference_events",
                  "patient_group_key","public_key_hex","signature_hex","site_receipt"):
        assert token not in json.dumps(direct)
    package=bridge.build(*args)
    p2=replay.verify(package,package["sha256"])
    assert p2["plan"]["payload"]["registry_sha256"]==registry.inventory(registry.VERSION_2)["sha256"]
    assert p2["report"]["payload"]["job_results"][0]["result"]==direct
    assert p2["report"]["payload"]["all_jobs_recomputed"]
    idx=replay.index(package,package["sha256"])["payload"]
    assert idx["job_index"][0]["method_id"]==bridge.METHOD
    assert idx["job_index"][0]["result_sha256"]==direct["sha256"]
    assert "site_state_counts" not in json.dumps(idx)
    assert not idx["scientific_success_inferred"]


@pytest.mark.parametrize("kind",["wrong_scope","wrong_federation","wrong_roster",
                                 "late","early","unknown_suite","duplicate_suite","raw_text"])
def test_prospective_lock_rejects_bad_inputs(locked,kind):
    native,signed_study,scope,target,lock=locked
    federation,sites,seeds,roster=signed_study
    raw=spec(scope)
    inputs=[scope,scope["sha256"],federation,federation["sha256"],
            roster,roster["sha256"],raw]
    if kind=="wrong_scope":
        inputs[1]=d("wrong")
    elif kind=="wrong_federation":
        inputs[3]=d("wrong")
    elif kind=="wrong_roster":
        inputs[5]=d("wrong")
    elif kind=="late":
        raw["frozen_at"]="2026-01-02T00:00:01Z"
    elif kind=="early":
        raw["frozen_at"]="2026-01-01T11:59:59Z"
    elif kind=="unknown_suite":
        raw["related_suites"]=["not-required"]
    elif kind=="duplicate_suite":
        raw["related_suites"]*=2
    else:
        raw["clinical_text"]="PRIVATE"
    with pytest.raises(audit.AuditError):
        bridge.freeze(*inputs)


@pytest.mark.parametrize("idx",[1,3,4])
def test_independent_pins_required(completed,idx):
    _,_,_,_,args,_=completed
    changed=list(args)
    changed[idx]=d("other-independent-pin")
    with pytest.raises(audit.AuditError):
        bridge.analyze(*changed)


def test_wrong_site_pin_or_resealed_recovery_cannot_recompute(completed):
    _,_,_,_,args,_=completed
    changed=list(args)
    changed[-1]=copy.deepcopy(args[-1])
    changed[-1]["alpha"]["signed_sha256"]=d("wrong")
    with pytest.raises(audit.AuditError):
        bridge.analyze(*changed)
    for change in ("authority","report","checkpoint","signature"):
        raw=copy.deepcopy(args[2]["payload"])
        if change=="authority":
            raw["clinical_validation"]=True
        elif change=="report":
            raw["events"][-1]["payload"]["data"]["report_sha256"]=d("wrong")
        elif change=="checkpoint":
            raw["checkpoint"]["payload"]["admitted_site_count"]=3
        else:
            raw["events"][0]["payload"]["data"]["signed_receipt"]["payload"]["signature_hex"]="00"*64
        forged=audit._seal(signed_store.BACKUP,raw)
        altered=list(args)
        altered[2:4]=forged,forged["sha256"]
        with pytest.raises(audit.AuditError):
            bridge.analyze(*altered)


def test_native_exact_scope_attachment_independent_acknowledgement_and_release(completed):
    native,signed_study,scope,target,args,final=completed
    root,actors,plan_id=native
    package=bridge.build(*args)
    mappings=bridge.mapping(*args[:2])
    pin=package["sha256"]
    before=store.overview(root,actors["owner"],plan_id)["payload"]
    linked=store.attach(root,actors["owner"],plan_id,target,package,pin,mappings,d("custody"),confirmed=True)
    ident=linked["association_sha256"]
    first=store.overview(root,actors["owner"],plan_id)["payload"]
    metadata=first["associations"][0]["handoff"]["payload"]
    index=metadata["signed_federation_replay_provenance"]["payload"]
    assert index["buyer_scope_sha256"]==scope["sha256"]
    assert index["package_sha256"]==pin
    assert index["federations"][0]["site_state_counts"]["not_received"]==1
    assert not index["site_outcome_counts_stored"] and not index["site_identities_stored"]
    assert not metadata["canonical_requirement_satisfied"]
    assert not any(s["supplementary_research_jobs"] for s in first["native_suites"])
    assert "Signed terminal multisite shadow replay recorded" in web.render(root,actors["owner"],plan_id).decode()
    for bad_role in ("reader","observer","other","owner"):
        with pytest.raises((access.AccessDenied,audit.AuditError)):
            store.acknowledge(root,actors[bad_role],ident,store.ZERO,package,pin,d("review"),confirmed=True)
    ack=store.acknowledge(root,actors["admin"],ident,store.ZERO,package,pin,d("review"),confirmed=True)
    head=ack["event_head_sha256"]
    current=store.overview(root,actors["owner"],plan_id)["payload"]
    assert current["native_required_but_not_run"]==before["native_required_but_not_run"]
    assert not any(s["canonical_requirement_satisfied"] for s in current["native_suites"])
    verified=store.reverify(root,actors["owner"],ident,head,package,pin)
    assert verified["payload"]["package_recomputed"]
    published=committee.publish(root,actors["admin"],plan_id,ident,head,d("sharing"),confirmed=True)
    with access.db(root) as conn:
        rows=committee.committee_inventory(root,conn,{"fixture"})
        projected=next(r for r in rows if r["release_sha256"]==published["release_sha256"])
        assert projected["projection"]["provenance"]=="signed_shadow_federation_replay"
        assert projected["projection"]["job_count"]==1
        assert "site_state_counts" not in json.dumps(projected)
        assert "signature_hex" not in json.dumps(projected)
        assert "federation_plan_sha256" not in json.dumps(projected)
        assert not projected["projection"]["clinical_validation"]
        persisted=conn.execute("SELECT payload FROM protected_replay_associations WHERE digest=?",(ident,)).fetchone()[0]
        for token in ("registered_episodes","known_reference_events","site_receipt",
                      "public_key_hex","signature_hex","unit-0","patient_group_key"):
            assert token not in persisted
        assert inventory.inspect_connection(conn)["payload"]["association_count"]>=1
    withdrawn=store.withdraw(root,actors["admin"],ident,head,"institutional_withdrawal",
                             d("withdrawal"),confirmed=True)
    with access.db(root) as conn:
        rows=committee.committee_inventory(root,conn,{"fixture"})
        after=next(r for r in rows if r["release_sha256"]==published["release_sha256"])
        assert after["state"]=="association_withdrawn" and after["projection"] is None


def test_native_rejects_mapping_scope_and_custody_substitution(completed):
    native,_,scope,target,args,_=completed
    root,actors,plan_id=native
    package=bridge.build(*args)
    mappings=bridge.mapping(*args[:2])
    for key,value in (("association_basis_sha256",d("wrong")),("related_suites",[])):
        changed=copy.deepcopy(mappings)
        changed[0][key]=value
        with pytest.raises(audit.AuditError):
            store.attach(root,actors["owner"],plan_id,target,package,package["sha256"],
                         changed,d("custody"),confirmed=True)
    for altered_plan,altered_target,altered_custody in (
        (plan_id,d("wrong-target"),d("custody")),
        (create_native(root,"other-federation-scope")["plan_id"],target,d("custody")),
        (plan_id,target,d("wrong-custody")),
    ):
        with pytest.raises(audit.AuditError):
            store.attach(root,actors["owner"],altered_plan,altered_target,package,package["sha256"],
                         mappings,altered_custody,confirmed=True)


def test_pending_and_rejected_jobs_remain_in_batch_but_cannot_claim_native_provenance(completed):
    native,_,scope,target,args,_=completed
    root,actors,plan_id=native
    p=bridge.freeze_batch(*args[:2])
    job=p["payload"]["jobs"][0]["job_id"]
    pending=batch.prepare_inputs(p,p["sha256"],[{"job_id":job,"arguments":None,
                                                 "pending_reason_sha256":d("not-ready")}])
    a=dict(zip(registry.get(bridge.METHOD).arguments,args))
    a["expected_head"]=d("wrong")
    bad=batch.prepare_inputs(p,p["sha256"],[{"job_id":job,"arguments":a,"pending_reason_sha256":None}])
    for i,status in ((pending,"inputs_pending"),(bad,"input_or_computation_rejected")):
        pack=replay.build(p,p["sha256"],i,i["sha256"])
        assert pack["payload"]["report"]["payload"]["job_results"][0]["status"]==status
        with pytest.raises(audit.AuditError,match="verified terminal federation"):
            store.attach(root,actors["owner"],plan_id,target,pack,pack["sha256"],
                         bridge.mapping(*args[:2]),d("custody"),confirmed=True)


def test_batch_basis_and_job_substitution_cannot_promote_verified_federation(completed):
    native,_,scope,target,args,_=completed
    root,actors,plan_id=native
    original=bridge.freeze_batch(*args[:2])
    fields=("batch_id","programme_protocol_sha256","runtime_basis_sha256",
            "source_custody_basis_sha256","jobs","research_only")
    for field in ("programme_protocol_sha256","runtime_basis_sha256","source_custody_basis_sha256",
                  "purpose_sha256","job_id"):
        raw={k:copy.deepcopy(original["payload"][k]) for k in fields}
        if field in ("purpose_sha256","job_id"):
            raw["jobs"][0][field]=d("wrong") if field=="purpose_sha256" else "wrong-job"
        else:
            raw[field]=d("wrong")
        plan=batch.freeze(raw)
        job=raw["jobs"][0]["job_id"]
        a=dict(zip(registry.get(bridge.METHOD).arguments,args))
        bound=batch.prepare_inputs(plan,plan["sha256"],[{"job_id":job,"arguments":a,"pending_reason_sha256":None}])
        package=replay.build(plan,plan["sha256"],bound,bound["sha256"])
        assert package["payload"]["report"]["payload"]["all_jobs_recomputed"]
        mappings=bridge.mapping(*args[:2])
        mappings[0]["job_id"]=job
        with pytest.raises(audit.AuditError):
            store.attach(root,actors["owner"],plan_id,target,package,package["sha256"],
                         mappings,d("custody"),confirmed=True)


def test_exhaustive_site_state_partitions_and_authority_fields():
    base={"as_of":"2026-01-03T02:00:00Z","source_mode":"synthetic_rehearsal",
          "terminal_history_recomputed":True,"received_site_signatures_reverified":True,
          "pooled_patient_or_episode_denominator":None,"pooled_risk_estimate":None}
    for k in (*bridge.AUTHORITY,"canonical_requirement_satisfied","site_outcome_counts_included",
              "site_identities_included","original_local_site_data_independently_replayed",
              "site_key_ownership_independently_verified","clinical_scope_equivalence_verified",
              "trusted_preregistration_time_verified"):
        base[k]=False
    keys=("not_received",*fed.RELEASE_STATES)
    for counts in itertools.product(range(6),repeat=4):
        n=sum(counts)
        if n<2:
            continue
        p=dict(base,planned_sites=n,received_sites=n-counts[0],site_state_counts=dict(zip(keys,counts)))
        assert bridge._validate_metadata(p)==p
        for changes in ({"planned_sites":n+1},{"received_sites":n-counts[0]+1},
                        {"clinical_validation":True},{"clinical_validation":0},
                        {"pooled_risk_estimate":0},{"site_identities_included":True}):
            with pytest.raises(audit.AuditError):
                bridge._validate_metadata(dict(p,**changes))


def test_cli_build_and_index_without_site_keys(completed,tmp_path):
    _,_,_,_,args,_=completed
    lock,lock_pin,recovery,recovery_pin,head,pins=args
    folder=tmp_path/"federation-replay-cli"
    folder.mkdir(mode=0o700)
    for name,value in (("lock",lock),("recovery",recovery),("pins",pins)):
        io.write(folder/(name+".json"),value)
    p=["--lock",str(folder/"lock.json"),"--lock-sha256",lock_pin,
       "--recovery",str(folder/"recovery.json"),"--recovery-sha256",recovery_pin,
       "--expected-head",head,"--pins",str(folder/"pins.json")]
    output=folder/"package.json"
    assert cli.main(["build",*p,"--output",str(output)])==0
    package=io.read(output)
    assert package==bridge.build(*args)
    index=folder/"index.json"
    assert cli.main(["verify-package","--package",str(output),"--package-sha256",package["sha256"],
                     "--output",str(index)])==0
    assert io.read(index)==replay.index(package,package["sha256"])


def test_registration_requires_independent_pin_and_same_native_scope(locked):
    native,_,scope,target,lock=locked
    root,actors,plan_id=native
    for role in ("reader","observer","disabled"):
        with pytest.raises(access.AccessDenied):
            registration.register(root,actors[role],lock,lock["sha256"],d("basis"),confirmed=True)
    with pytest.raises(access.AccessDenied):
        registration.register(root,actors["owner"],lock,lock["sha256"],d("basis"))
    with pytest.raises(audit.AuditError):
        registration.register(root,actors["owner"],lock,d("wrong"),d("basis"),confirmed=True)
    reg=registration.register(root,actors["owner"],lock,lock["sha256"],d("basis"),confirmed=True)
    assert reg["payload"]["buyer_scope_sha256"]==scope["sha256"]
    assert reg["payload"]["custodian_id"]=="owner"
    assert reg["payload"]["external_preregistration_basis_sha256"]==d("basis")
    assert not reg["payload"]["external_preregistration_verified"]
    assert not reg["payload"]["trusted_timestamp_verified"]
    assert registration.status(root,actors["owner"],lock["sha256"])==reg
    assert registration.status(root,actors["admin"],lock["sha256"])==reg
    with pytest.raises(access.AccessDenied):
        registration.status(root,actors["other"],lock["sha256"])
    with pytest.raises(audit.AuditError):
        registration.register(root,actors["admin"],lock,lock["sha256"],d("basis"),confirmed=True)
    p=bridge.verify_lock(lock,lock["sha256"])
    changed=spec(scope)
    changed["association_basis_sha256"]=d("other mapping")
    new_lock=bridge.freeze(scope,scope["sha256"],p["federation_plan"],p["federation_plan_sha256"],
                           p["signing_plan"],p["signing_plan_sha256"],changed)
    with pytest.raises(audit.AuditError,match="already registered"):
        registration.register(root,actors["owner"],new_lock,new_lock["sha256"],d("basis"),confirmed=True)


def test_attachment_requires_registration_and_rollback_on_missing_lock(locked,tmp_path):
    native,_,scope,target,args,_=complete(locked,tmp_path,register=False)
    root,actors,plan_id=native
    package=bridge.build(*args)
    mapping=bridge.mapping(*args[:2])
    with access.db(root) as conn:
        old=inventory.inspect_connection(conn)
    with pytest.raises(audit.AuditError,match="registration"):
        store.attach(root,actors["owner"],plan_id,target,package,package["sha256"],
                     mapping,d("custody"),confirmed=True)
    with access.db(root) as conn:
        assert inventory.inspect_connection(conn)==old
    reg=registration.register(root,actors["owner"],args[0],args[1],d("basis"),confirmed=True)
    with pytest.raises(audit.AuditError,match="custodian"):
        store.attach(root,actors["other"],plan_id,target,package,package["sha256"],
                     mapping,d("custody"),confirmed=True)
    with access.db(root) as conn:
        assert inventory.inspect_connection(conn)==old
    linked=store.attach(root,actors["owner"],plan_id,target,package,package["sha256"],
                        mapping,d("custody"),confirmed=True)
    with access.db(root) as conn:
        snapshot=registration.inspect_connection(conn)
        row=next(r for r in snapshot["payload"]["registrations"] if r["lock_sha256"]==args[1])
        assert row["registration_sha256"]==reg["sha256"]
        assert row["association_sha256"]==linked["association_sha256"]
        assert registration.check_checkpoint(conn,snapshot,snapshot["sha256"])==snapshot


def test_consumed_lock_cannot_reappear_under_another_package_or_after_withdrawal(completed):
    native,_,scope,target,args,_=completed
    root,actors,plan_id=native
    package=bridge.build(*args)
    mappings=bridge.mapping(*args[:2])
    first=store.attach(root,actors["owner"],plan_id,target,package,package["sha256"],
                       mappings,d("custody"),confirmed=True)
    plan=bridge.freeze_batch(*args[:2])
    fields=("batch_id","programme_protocol_sha256","runtime_basis_sha256",
            "source_custody_basis_sha256","jobs","research_only")
    raw={k:copy.deepcopy(plan["payload"][k]) for k in fields}
    raw["batch_id"]="another-package"
    modified=batch.freeze(raw)
    material=dict(zip(registry.get(bridge.METHOD).arguments,args))
    inputs=batch.prepare_inputs(modified,modified["sha256"],[
        {"job_id":raw["jobs"][0]["job_id"],"arguments":material,"pending_reason_sha256":None}])
    alternative=replay.build(modified,modified["sha256"],inputs,inputs["sha256"])
    assert alternative["sha256"]!=package["sha256"]
    for phase in ("before","after"):
        if phase=="after":
            store.withdraw(root,actors["admin"],first["association_sha256"],store.ZERO,
                           "institutional_withdrawal",d("withdraw"),confirmed=True)
        with pytest.raises(audit.AuditError,match="already consumed"):
            store.attach(root,actors["owner"],plan_id,target,alternative,alternative["sha256"],
                         mappings,d("custody"),confirmed=True)


@pytest.mark.parametrize("kind",["registration_payload","link_payload","registration_log",
                                "link_log","link_deleted","registration_order","link_order"])
def test_native_lock_integrity_blocks_metadata_and_maintenance(completed,kind):
    native,_,scope,target,args,_=completed
    root,actors,plan_id=native
    package=bridge.build(*args)
    mappings=bridge.mapping(*args[:2])
    linked=store.attach(root,actors["owner"],plan_id,target,package,package["sha256"],
                        mappings,d("custody"),confirmed=True)
    association=linked["association_sha256"]
    with access.db(root) as conn:
        before=registration.inspect_connection(conn)
        conn.execute("SAVEPOINT tamper")
        lock_row=conn.execute("SELECT digest FROM protected_federation_buyer_locks WHERE lock_digest=?",
                              (args[1],)).fetchone()
        link_row=conn.execute("SELECT digest FROM protected_federation_buyer_links WHERE lock_digest=?",
                              (args[1],)).fetchone()
        if kind=="registration_payload":
            conn.execute("UPDATE protected_federation_buyer_locks SET payload='{}' WHERE lock_digest=?",(args[1],))
        elif kind=="link_payload":
            conn.execute("UPDATE protected_federation_buyer_links SET payload='{}' WHERE lock_digest=?",(args[1],))
        elif kind=="registration_log":
            conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",
                         (registration.REGISTER_ACTION,lock_row["digest"]))
        elif kind=="link_log":
            conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",
                         (registration.LINK_ACTION,link_row["digest"]))
        elif kind=="link_deleted":
            conn.execute("DELETE FROM protected_federation_buyer_links WHERE lock_digest=?",(args[1],))
        else:
            action,digest=(registration.REGISTER_ACTION,lock_row["digest"]) if kind=="registration_order" else (
                           registration.LINK_ACTION,link_row["digest"])
            conn.execute("DELETE FROM audit WHERE action=? AND object_id=?",(action,digest))
            if kind=="registration_order":
                access._audit(conn,"owner",action,digest)
            else:
                conn.execute("INSERT INTO audit(seq,at,actor,action,object_id,outcome) VALUES(?,?,?,?,?,?)",
                             (-1,0,"owner",action,digest,"ok"))
        try:
            with pytest.raises(audit.AuditError):
                registration.inspect_connection(conn)
            with pytest.raises(audit.AuditError):
                inventory.inspect_connection(conn)
        finally:
            conn.execute("ROLLBACK TO tamper")
            conn.execute("RELEASE tamper")
        assert registration.inspect_connection(conn)==before
        assert inventory.inspect_connection(conn)["payload"]["association_count"]>=1


def test_authenticated_local_lock_cli_and_independent_inventory(locked,tmp_path,monkeypatch):
    native,_,scope,target,lock=locked
    root,actors,plan_id=native
    folder=tmp_path/"lock-private"
    folder.mkdir(mode=0o700)
    lock_file=folder/"lock.json"
    io.write(lock_file,lock)
    monkeypatch.setattr(native_cli,"_password",lambda:PASSWORD)
    base=["--workspace",str(root),"--user","owner"]
    receipt=folder/"registered.json"
    assert native_cli.main([*base,"register-federation-lock","--lock",str(lock_file),
        "--lock-sha256",lock["sha256"],"--external-preregistration-basis-sha256",d("basis"),
        "--confirm","--output",str(receipt)])==0
    recovered=folder/"recovered.json"
    assert native_cli.main([*base,"federation-lock","--lock-sha256",lock["sha256"],
                            "--output",str(recovered)])==0
    assert io.read(receipt)==io.read(recovered)
    inv=folder/"inventory.json"
    admin=["--workspace",str(root),"--user","admin"]
    assert native_cli.main([*admin,"federation-lock-inventory","--output",str(inv)])==0
    result=io.read(inv)
    verified=folder/"verified.json"
    assert native_cli.main([*admin,"check-federation-lock-checkpoint","--checkpoint",str(inv),
        "--checkpoint-sha256",result["sha256"],"--output",str(verified)])==0
    assert io.read(verified)==result
