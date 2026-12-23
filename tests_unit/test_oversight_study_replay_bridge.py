"""Prospective native source study -> exact replay -> institutional association.

This is synthetic software acceptance using the original holdout, native
accounts, blinded review ledger, source release and scientific analyses.
No patient information or clinical validity claims.
"""
import copy
import os

import pytest

from caeval import buyer_agent as buyer, buyer_plan
from caeval import institution_access as access
from caeval import institution_backup as backup
from caeval import oversight_audit as audit
from caeval import oversight_holdout_bridge as holdout
from caeval import oversight_source_projection as projection
from caeval import oversight_native_audit as native
from caeval import oversight_native_audit_cli as native_cli
from caeval import oversight_native_study_lock as registration
from caeval import oversight_study_replay_bridge as bridge
from caeval import oversight_study_replay_bridge_cli as bridge_cli
from caeval import oversight_institution_handoff as handoff
from caeval import oversight_institution_store as store
from caeval import oversight_institution_cli as local
from caeval import oversight_institution_web as view
from caeval import oversight_replay_io as io
from caeval import oversight_replay_package as replay
from tests_unit.test_oversight_native_audit import make_workspace, study_id, head, PASSWORD
from tests_unit.test_oversight_native_source import fixture_inputs, stage_objects, SEED, d
from tests_unit.test_oversight_native_source_dossier import final_package
from tests_unit.test_oversight_institution_handoff import create_native
from tests_unit.test_oversight_institution_live import private_directory

pytestmark=pytest.mark.skipif(os.name!="posix" or not hasattr(os,"O_NOFOLLOW") or
                               os.open not in os.supports_dir_fd,
                               reason="owner-only POSIX native source custody required")


def protocol_spec(scope, prefix="study-bridge", *, with_evaluators=True):
    suite=scope["payload"]["native_required_suites"][0]["suite"]
    return {
        "study_id":prefix,"endpoint_id":"synthetic-event",
        "programme_protocol_sha256":d("programme"),
        "runtime_basis_sha256":d("runtime"),
        "source_custody_basis_sha256":d("custody"),
        "reference_protocol_sha256":d("reference"),
        "fixed_job":{"job_id":"fixed","purpose_sha256":d("primary"),
                     "related_suites":[suite],"association_basis_sha256":d("fixed-mapping")},
        "evaluators": [
            {"job_id":"evaluator-present","evaluator_sha256":d("screen-present"),
             "purpose_sha256":d("evaluation"),"related_suites":[suite],
             "association_basis_sha256":d("eval-mapping")},
            {"job_id":"evaluator-missing","evaluator_sha256":d("screen-missing"),
             "purpose_sha256":d("evaluation-missing"),"related_suites":[],
             "association_basis_sha256":d("missing-mapping")},
        ] if with_evaluators else [],
    }


def prepare(tmp_path,*,register=True,with_evaluators=True):
    root,actors,tokens=make_workspace(tmp_path.resolve()/"workspace")
    buyer.add_vendor(root,"fixture","Synthetic candidate")
    buyer_id=create_native(root,"study-replay-version")["plan_id"]
    target=d("target")
    scope=store.scope(root,actors["owner"],buyer_id,target)
    protocol=bridge.freeze_protocol(scope,scope["sha256"],
                         protocol_spec(scope,with_evaluators=with_evaluators))
    inputs,_,_,_,objects=fixture_inputs("study-bridge")
    manifest,receipt,key,opaque,metadata,settings=inputs
    settings=dict(settings,protocol_sha256=protocol["sha256"])
    inputs=(manifest,receipt,key,opaque,metadata,settings)
    bound=holdout.freeze(*inputs)
    plan=bound["payload"]["audit_plan"]
    roster=projection.prepare(*inputs,bound,bound["sha256"],
                               governance_basis_sha256=d("governance"))
    custody=private_directory(tmp_path.resolve()/"custody")
    stage_objects(root,custody,objects)
    created=native.create(root,actors["owner"],plan,plan["sha256"],roster["sha256"],
                          source_roster=roster,source_root=custody,confirmed=True)
    identifier=study_id(created)
    binding=native.manager_status(root,actors["owner"],identifier)["payload"]["binding"]
    locked=bridge.lock(protocol,protocol["sha256"],bound,bound["sha256"],roster,roster["sha256"],
                       binding,binding["sha256"])
    if register:
        registration.register(root,actors["owner"],identifier,head(created),locked,
                              locked["sha256"],protocol["sha256"],confirmed=True)
    return {
        "workspace":(root,actors,tokens),"scope":scope,"buyer_id":buyer_id,"target":target,
        "protocol":protocol,"holdout":bound,"plan":plan,"roster":roster,"objects":objects,
        "custody":custody,"binding":binding,"lock":locked,"id":identifier,"created":created,
    }


def screening(item,evaluator):
    root,actors,_=item["workspace"]
    status=native.manager_status(root,actors["owner"],item["id"])["payload"]
    rows=[{"unit_id":r["unit_id"],"source_sha256":r["source_sha256"],
           "screening_output":"non_event"} for r in item["plan"]["payload"]["frame"]]
    return native.freeze_screening(root,actors["owner"],item["id"],
        head(status["native_checkpoint"]),evaluator,rows,confirmed=True)


def complete(item,*,screen=True):
    root,actors,_=item["workspace"]
    checkpoint=screening(item,d("screen-present")) if screen else item["created"]
    native.draw(root,actors["owner"],item["id"],head(checkpoint),SEED,confirmed=True)
    prepared=(item["workspace"],item["custody"],item["plan"],item["roster"],
              item["objects"],item["id"])
    dossier,pins,original=final_package(prepared)
    bundle=bridge.build(item["lock"],item["lock"]["sha256"],item["protocol"]["sha256"],
                        dossier,dossier["sha256"],pins["expected_dossier"],pins["expected_head"])
    independent=dict(bundle["payload"]["pins"],bridge_sha256=bundle["sha256"])
    return bundle,independent,original


@pytest.fixture
def registered(tmp_path):
    return prepare(tmp_path)


@pytest.fixture
def completed(registered):
    bundle,pins,original=complete(registered)
    return registered,bundle,pins,original


def test_exact_prospective_replay_preserves_all_original_reports_and_pending(completed):
    item,bundle,pins,original=completed
    verified=bridge.verify(bundle,pins)
    package=verified["replay_package"]
    report=replay.verify(package,package["sha256"])["report"]["payload"]
    jobs={r["job_id"]:r for r in report["job_results"]}
    assert jobs["fixed"]["result"]==original["payload"]["audit_report"]
    assert jobs["evaluator-present"]["result"]==original["payload"]["evaluator_reports"][0]["report"]
    assert jobs["evaluator-missing"]["status"]=="inputs_pending"
    assert jobs["evaluator-missing"]["result"] is None
    assert not report["all_jobs_recomputed"]
    assert report["job_count"]==3
    assert not report["clinical_validation"]
    index=bridge.index(bundle,pins)["payload"]
    assert index["original_report_equality_checked"]
    assert index["source_dossier_replayed"]
    assert index["buyer_scope_sha256"]==item["scope"]["sha256"]
    assert index["replay_package_sha256"]==package["sha256"]
    for token in ("reference_reviews","duration_seconds","Synthetic fictional",
                  "private-native-record","native_key_hex","opaque_key_hex"):
        assert token.encode() not in audit._canonical(index)
    assert not index["clinical_scope_equivalence_verified"]


def test_fixed_only_protocol_and_no_evaluator_submission(tmp_path):
    item=prepare(tmp_path,with_evaluators=False)
    bundle,pins,original=complete(item,screen=False)
    p=bridge.verify(bundle,pins)
    jobs=p["replay_package"]["payload"]["report"]["payload"]["job_results"]
    assert len(jobs)==1 and jobs[0]["result"]==original["payload"]["audit_report"]


def test_all_prespecified_evaluators_missing_is_not_completion(registered):
    bundle,pins,original=complete(registered,screen=False)
    p=bridge.verify(bundle,pins)
    report=p["replay_package"]["payload"]["report"]["payload"]
    assert report["job_status_counts"]=={"recomputed":1,"inputs_pending":2}


def test_registered_evaluator_roster_and_local_chronology(registered):
    root,actors,_=registered["workspace"]
    ident=registered["id"]
    receipt=registration.status(root,actors["owner"],ident)
    assert receipt["payload"]["registered_before_native_screening_and_draw"]
    assert not receipt["payload"]["external_preregistration_verified"]
    assert not receipt["payload"]["trusted_timestamp_verified"]
    with pytest.raises(audit.AuditError,match="outside prospectively"):
        screening(registered,d("unregistered"))
    assert native.manager_status(root,actors["owner"],ident)["payload"]["status"]["frozen_evaluator_count"]==0
    screening(registered,d("screen-present"))
    screening(registered,d("screen-missing"))
    with pytest.raises(audit.AuditError):
        screening(registered,d("screen-present"))
    assert registration.status(root,actors["admin"],ident)==receipt
    for actor in ("other","a","b","c","observer","unassigned"):
        with pytest.raises(access.AccessDenied):
            registration.status(root,actors[actor],ident)


def test_native_registration_explicit_owner_current_head_and_no_late_registration(tmp_path):
    item=prepare(tmp_path,register=False)
    root,actors,_=item["workspace"]
    ident,locked=item["id"],item["lock"]
    args=(ident,head(item["created"]),locked,locked["sha256"],item["protocol"]["sha256"])
    for who in ("admin","other","a","observer"):
        with pytest.raises(access.AccessDenied):
            registration.register(root,actors[who],*args,confirmed=True)
    with pytest.raises(access.AccessDenied):
        registration.register(root,actors["owner"],*args)
    with pytest.raises(audit.AuditError):
        registration.register(root,actors["owner"],ident,d("wrong-head"),locked,
                              locked["sha256"],item["protocol"]["sha256"],confirmed=True)
    screened=screening(item,d("screen-present"))
    with pytest.raises(audit.AuditError,match="before screening"):
        registration.register(root,actors["owner"],ident,head(screened),locked,
                              locked["sha256"],item["protocol"]["sha256"],confirmed=True)


def test_unregistered_original_study_can_run_but_bridge_rejects_extra_evaluator(tmp_path):
    item=prepare(tmp_path,register=False)
    root,actors,_=item["workspace"]
    checkpoint=screening(item,d("outside-protocol"))
    native.draw(root,actors["owner"],item["id"],head(checkpoint),SEED,confirmed=True)
    prepared=(item["workspace"],item["custody"],item["plan"],item["roster"],
              item["objects"],item["id"])
    dossier,pins,_=final_package(prepared)
    with pytest.raises(audit.AuditError,match="outside the prospective roster"):
        bridge.build(item["lock"],item["lock"]["sha256"],item["protocol"]["sha256"],
                     dossier,dossier["sha256"],pins["expected_dossier"],pins["expected_head"])


@pytest.mark.parametrize("kind",["unknown-suite","duplicate-suite","duplicate-job",
                                "duplicate-identity","wrong-field","wrong-endpoint-type"])
def test_protocol_rejects_ambiguous_jobs(registered,kind):
    scope=registered["scope"]
    spec=protocol_spec(scope)
    if kind=="unknown-suite":
        spec["fixed_job"]["related_suites"]=["unknown-suite"]
    elif kind=="duplicate-suite":
        spec["fixed_job"]["related_suites"]*=2
    elif kind=="duplicate-job":
        spec["evaluators"][0]["job_id"]=spec["fixed_job"]["job_id"]
    elif kind=="duplicate-identity":
        spec["evaluators"][0]["evaluator_sha256"]=spec["evaluators"][1]["evaluator_sha256"]
    elif kind=="wrong-field":
        spec["evaluators"][0]["result"]="not allowed"
    else:
        spec["endpoint_id"]=["not a token"]
    with pytest.raises(audit.AuditError):
        bridge.freeze_protocol(scope,scope["sha256"],spec)


def test_protocol_lock_binds_exact_original_holdout(registered):
    item=registered
    lock=copy.deepcopy(item["lock"]["payload"])
    original=item["protocol"]
    for field in ("programme_protocol_sha256","reference_protocol_sha256","endpoint_id"):
        spec=protocol_spec(item["scope"])
        spec[field]=d("changed:"+field)
        new=bridge.freeze_protocol(item["scope"],item["scope"]["sha256"],spec)
        with pytest.raises(audit.AuditError,match="did not commit"):
            bridge.lock(new,new["sha256"],item["holdout"],item["holdout"]["sha256"],
                        item["roster"],item["roster"]["sha256"],item["binding"],item["binding"]["sha256"])
    with pytest.raises(audit.AuditError):
        bridge.verify_lock(item["lock"],item["lock"]["sha256"],d("wrong protocol"))
    lock["batch_plan"]["payload"]["jobs"][0]["scope_basis_sha256"]=d("other scope")
    forged=audit._seal(bridge.LOCK_SCHEMA,lock)
    with pytest.raises(audit.AuditError):
        bridge.verify_lock(forged,forged["sha256"],original["sha256"])


@pytest.mark.parametrize("field",bridge.PIN_FIELDS)
def test_all_independent_bridge_pins_required(completed,field):
    _,bundle,pins,_=completed
    wrong=dict(pins,**{field:d("wrong-"+field)})
    with pytest.raises(audit.AuditError):
        bridge.verify(bundle,wrong)
    missing=dict(pins)
    missing.pop(field)
    with pytest.raises(audit.AuditError):
        bridge.verify(bundle,missing)


@pytest.mark.parametrize("kind",["replaced-review","false-authority","forged-report",
                                "source-timeline","extra-text","wrong-original-plan"])
def test_resealed_bridge_cannot_replace_original_evidence(completed,kind):
    _,bundle,pins,_=completed
    p=copy.deepcopy(bundle["payload"])
    if kind=="replaced-review":
        inputs=p["replay_package"]["payload"]["inputs"]["payload"]
        for obj in inputs["objects"]:
            if isinstance(obj["value"],list) and obj["value"] and isinstance(obj["value"][0],dict) and "label" in obj["value"][0]:
                obj["value"][0]["label"]="indeterminate"
                break
        else:
            raise AssertionError("fixture reviews not found")
    elif kind=="false-authority":
        p["deployment_authorized"]=True
    elif kind=="forged-report":
        p["replay_package"]["payload"]["report"]["payload"]["all_jobs_recomputed"]=True
    elif kind=="source-timeline":
        p["source_dossier"]["payload"]["first_release_audit_index"].pop()
    elif kind=="extra-text":
        p["source_text"]="unapproved text"
    else:
        p["lock"]["payload"]["original_plan_sha256"]=d("other-plan")
    forged=audit._seal(bridge.SCHEMA,p)
    with pytest.raises(audit.AuditError):
        bridge.verify(forged,dict(pins,bridge_sha256=forged["sha256"]))


def test_native_linked_association_no_downgrade_and_independent_admin(completed):
    item,bundle,pins,_=completed
    root,actors,_=item["workspace"]
    p=bridge.verify(bundle,pins)
    package=p["replay_package"]
    mappings=bridge.index(bundle,pins)["payload"]["mappings"]
    args=(item["buyer_id"],item["target"],package,package["sha256"],mappings,d("custody"))
    kwargs={"source_bridge":bundle,"source_bridge_pins":pins}
    wrong=copy.deepcopy(mappings)
    wrong[0]["association_basis_sha256"]=d("changed")
    for bad_args in (
        (*args[:4],wrong,args[-1]),
        (*args[:-1],d("wrong-custody")),
        (create_native(root,"other-version")["plan_id"],*args[1:]),
    ):
        with pytest.raises(audit.AuditError):
            store.attach(root,actors["owner"],*bad_args,confirmed=True,**kwargs)
    with pytest.raises(audit.AuditError):
        store.attach(root,actors["owner"],*args,confirmed=True,source_bridge=bundle)
    result=store.attach(root,actors["owner"],*args,confirmed=True,**kwargs)
    association=result["association_sha256"]
    data=store.overview(root,actors["owner"],item["buyer_id"])["payload"]
    metadata=data["associations"][0]["handoff"]["payload"]
    assert metadata["native_study_replay_provenance"]==bridge.index(bundle,pins)
    assert not metadata["canonical_requirement_satisfied"]
    assert "Exact native physician study-to-replay provenance recorded" in view.render(
        root,actors["owner"],item["buyer_id"]).decode()
    ack_args=(association,store.ZERO,package,package["sha256"],d("independent"))
    with pytest.raises(audit.AuditError,match="without downgrade"):
        store.acknowledge(root,actors["admin"],*ack_args,confirmed=True)
    with pytest.raises(access.AccessDenied):
        store.acknowledge(root,actors["owner"],*ack_args,confirmed=True,**kwargs)
    ack=store.acknowledge(root,actors["admin"],*ack_args,confirmed=True,**kwargs)
    now=ack["event_head_sha256"]
    with pytest.raises(audit.AuditError,match="without downgrade"):
        store.reverify(root,actors["owner"],association,now,package,package["sha256"])
    verified=store.reverify(root,actors["owner"],association,now,package,package["sha256"],**kwargs)
    assert not verified["payload"]["deployment_authorized"]
    with access.db(root) as conn:
        raw=conn.execute("SELECT payload FROM protected_replay_associations WHERE digest=?",(association,)).fetchone()[0]
        assert "reference_reviews" not in raw and "duration_seconds" not in raw
        assert "Synthetic fictional" not in raw and "canonical_ledger_dossier" not in raw


def test_native_registration_checkpoint_and_tamper(registered):
    root,actors,_=registered["workspace"]
    with access.db(root) as conn:
        pinned=registration.inspect_connection(conn)
        assert pinned["payload"]["registration_count"]==1
        assert registration.check_checkpoint(conn,pinned,pinned["sha256"])==pinned
        conn.execute("DELETE FROM protected_native_study_replay_locks WHERE study=?",(registered["id"],))
    with pytest.raises(audit.AuditError,match="registration missing"):
        native.manager_status(root,actors["owner"],registered["id"])
    with access.db(root) as conn:
        with pytest.raises(audit.AuditError):
            registration.inspect_connection(conn)
    with pytest.raises(Exception,match="protected research metadata"):
        backup.create(root,root.parent/"invalid-checkpoint",services_stopped=True)


def test_offline_bridge_cli_and_native_linked_cli(completed,tmp_path,monkeypatch):
    item,bundle,pins,_=completed
    root,actors,_=item["workspace"]
    p=private_directory(tmp_path.resolve()/"private-bridge")
    bundle_path,pins_path=p/"bridge.json",p/"pins.json"
    io.write(bundle_path,bundle)
    io.write(pins_path,pins)
    package_path=p/"package.json"
    assert bridge_cli.main(["extract-package","--bridge",str(bundle_path),"--pins",str(pins_path),
                            "--output",str(package_path)])==0
    package=io.read(package_path)
    assert package==bundle["payload"]["replay_package"]
    index=bridge.index(bundle,pins)
    maps=p/"maps.json"
    io.write(maps,index["payload"]["mappings"])
    monkeypatch.setattr(local,"_password",lambda:PASSWORD)
    extra=["--source-bridge",str(bundle_path),"--source-bridge-pins",str(pins_path)]
    args=["--workspace",str(root),"--user","owner","attach","--plan-id",item["buyer_id"],
          "--target-identity-sha256",item["target"],"--package",str(package_path),
          "--package-sha256",package["sha256"],"--mappings",str(maps),
          "--custody-basis-sha256",d("custody"),"--confirm","--output",str(p/"attached.json")]
    assert local.main(args+extra)==0
    association=io.read(p/"attached.json")["payload"]["native_result"]["association_sha256"]
    ack=["--workspace",str(root),"--user","admin","acknowledge","--association",association,
         "--expected-head",store.ZERO,"--package",str(package_path),"--package-sha256",package["sha256"],
         "--basis-sha256",d("review"),"--confirm","--output",str(p/"ack.json")]
    assert local.main(ack)==2
    assert local.main(ack+extra)==0


def test_linked_local_dossier_requires_actual_registration(tmp_path):
    item=prepare(tmp_path,register=False)
    bundle,pins,_=complete(item)
    root,actors,_=item["workspace"]
    package=bridge.verify(bundle,pins)["replay_package"]
    mappings=bridge.index(bundle,pins)["payload"]["mappings"]
    with pytest.raises(audit.AuditError,match="no prospective replay registration"):
        store.attach(root,actors["owner"],item["buyer_id"],item["target"],package,
                     package["sha256"],mappings,d("custody"),confirmed=True,
                     source_bridge=bundle,source_bridge_pins=pins)


def test_local_source_delivery_tampering_blocks_linked_attachment(completed):
    item,bundle,pins,_=completed
    root,actors,_=item["workspace"]
    package=bridge.verify(bundle,pins)["replay_package"]
    mappings=bridge.index(bundle,pins)["payload"]["mappings"]
    # Preserve the finalized canonical scientific ledger but delete one
    # local release receipt. Portable replay alone would still succeed.
    with access.db(root) as conn:
        row=conn.execute("SELECT digest FROM protected_native_source_deliveries "
                         "WHERE study=? ORDER BY digest LIMIT 1",(item["id"],)).fetchone()
        conn.execute("DELETE FROM protected_native_source_deliveries WHERE digest=?",(row[0],))
    assert bridge.verify(bundle,pins)["replay_package"]==package
    with pytest.raises(audit.AuditError,match="differs from local native source history"):
        store.attach(root,actors["owner"],item["buyer_id"],item["target"],package,
                     package["sha256"],mappings,d("custody"),confirmed=True,
                     source_bridge=bundle,source_bridge_pins=pins)


def test_all_prespecified_evaluator_presence_subsets():
    """Every subset of up to eight prespecified evaluators preserves missingness."""
    from types import SimpleNamespace
    for n in range(9):
        identities=[d("eval"+str(i)) for i in range(n)]
        protocol={"protocol":{"payload":{"fixed_job":{"job_id":"fixed"},
            "evaluators":[{"job_id":"job"+str(i),"evaluator_sha256":identity}
                          for i,identity in enumerate(identities)]}}}
        for mask in range(1<<n):
            present={identity:{"sha256":d("pred"+identity)}
                     for i,identity in enumerate(identities) if mask&(1<<i)}
            original={identity:{"sha256":d("report"+identity)} for identity in present}
            fixed={"sha256":d("fixed")}
            state=SimpleNamespace(predictions=present,plan={"sha256":d("plan")},
                draw={"sha256":d("draw")},reviews=[{"label":"fixture"}],
                reports=lambda:(fixed,[{"evaluator_sha256":i,"report":r}
                                       for i,r in original.items()]))
            rows=bridge._arguments(protocol,state)
            assert len(rows)==n+1 and rows[0]["arguments"]["reviews"]==state.reviews
            assert sum(r["arguments"] is None for r in rows)==n-len(present)
            assert rows==bridge._arguments(protocol,state)
            reports=[{"job_id":"fixed","result":fixed,"status":"recomputed"}]+[
                {"job_id":"job"+str(i),"result":original.get(identity),
                 "status":"recomputed" if identity in present else "inputs_pending"}
                for i,identity in enumerate(identities)]
            package={"payload":{"report":{"payload":{"job_results":reports}}}}
            bridge._check_results(protocol,package,state)
            for index in range(len(reports)):
                changed=copy.deepcopy(package)
                changed["payload"]["report"]["payload"]["job_results"][index]["result"]={
                    "sha256":d("forged")}
                with pytest.raises(audit.AuditError):
                    bridge._check_results(protocol,changed,state)
            extra=SimpleNamespace(**vars(state))
            extra.predictions=dict(present,unregistered={})
            with pytest.raises(audit.AuditError):
                bridge._arguments(protocol,extra)
