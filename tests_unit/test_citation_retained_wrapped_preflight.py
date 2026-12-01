"""The same native metadata gate protects all full-study command adapters.

No test assigns clinical labels. Mutations are made to native synthetic
receipts, with the enclosing pins recomputed to exercise structural and
arithmetic refusal rather than mere hash mismatch.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_export as export
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_bundle_investigation_cli as inv
from caeval import citation_retained_bundle_lifecycle_cli as mon
from tests_unit.test_citation_retained_study_bundle import prepare, analyze
from tests_unit.test_citation_retained_study_bundle_cli import Workspace
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module", params=["matched", "protected"])
def native(request):
    common, refs, pin, _ = prepare(request.param, selected=[])
    result, attachment = analyze(common, refs, pin)
    return common[1], common[3], attachment, result


def pins(values):
    return tuple(item for value in values for item in (value, value["sha256"]))


def check(values):
    return export.check_wrapped_projection(*pins(values))


def reseal(value, mutate):
    p = copy.deepcopy(value["payload"])
    mutate(p)
    return qual.seal(value["schema"], p)


def rebuild(values, *, manifest=None, prepared=None, attachment=None, result=None):
    """Rebind only declared wrapper dependencies, never fabricate raw inputs."""
    m, p, a, r = values
    m = m if manifest is None else manifest
    p = p if prepared is None else prepared
    a = a if attachment is None else attachment
    r = r if result is None else result
    if p["payload"]["input_manifest_sha256"] != m["sha256"]:
        p = reseal(p, lambda body: body.update(input_manifest_sha256=m["sha256"]))
    if a["payload"]["prepared_sha256"] != p["sha256"]:
        a = reseal(a, lambda body: body.update(prepared_sha256=p["sha256"]))
    r = reseal(r, lambda body: body.update(input_manifest_sha256=m["sha256"],
                                            prepared_sha256=p["sha256"],
                                            reference_attachment_sha256=a["sha256"]))
    return m, p, a, r


def with_report(values, mutate):
    r = values[-1]
    changed = reseal(r["payload"]["original_report"], mutate)
    handoff = reseal(r["payload"]["handoff"],
                     lambda p: p.update(base_report_sha256=changed["sha256"]))
    updated = reseal(r, lambda p:p.update(original_report=changed, handoff=handoff))
    return rebuild(values, result=updated)


def with_handoff(values, mutate):
    r = values[-1]
    changed = reseal(r["payload"]["handoff"], mutate)
    return rebuild(values, result=reseal(r,lambda p:p.update(handoff=changed)))


def with_lock(values, mutate):
    m,p,a,r = values
    changed = reseal(p["payload"]["lock_receipt"], mutate)
    prepared = reseal(p,lambda b:b.update(lock_receipt=changed))
    base = reseal(r["payload"]["original_report"],
                  lambda b:b.update(pre_reference_artifact_lock_sha256=changed["sha256"]))
    handoff = reseal(r["payload"]["handoff"],
                     lambda b:b.update(base_report_sha256=base["sha256"],
                                       pre_reference_artifact_lock_sha256=changed["sha256"]))
    result = reseal(r,lambda b:b.update(original_report=base,handoff=handoff))
    return rebuild(values,prepared=prepared,result=result)


def view(p):
    return p if "children" in p else next(row for row in p["by_partition"] if row["children"])


def test_native_wrappers_pass_without_export_or_scientific_replay(native, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected scientific replay or export creation")
    monkeypatch.setattr(bundle, "report", forbidden)
    monkeypatch.setattr(bundle, "prepare", forbidden)
    monkeypatch.setattr(export, "_index", forbidden)
    monkeypatch.setattr(export, "export", forbidden)
    monkeypatch.setattr(export, "inspect", forbidden)
    assert check(native) is None


@pytest.mark.parametrize("index",range(4))
def test_every_wrapper_has_independent_pin(native,index):
    args=list(pins(native))
    args[2*index+1]="0"*64
    with pytest.raises(ValueError):
        export.check_wrapped_projection(*args)


@pytest.mark.parametrize("index",range(4))
def test_wrong_wrapper_scope_refused_even_when_outer_pins_rebound(native,index):
    m,p,a,r=native
    previous=native[index]
    changed=reseal(previous,lambda b:b.update(scope="unrecognized"))
    values=rebuild(native,**{("manifest","prepared","attachment","result")[index]:changed})
    with pytest.raises(ValueError):
        check(values)


@pytest.mark.parametrize("field",[
    "clinical_validation","decision_grade","deployment_authorized",
    "actual_provider_execution_verified","prospective_registration_verified",
])
def test_prepared_and_final_wrapper_authority_cannot_be_elevated(native,field):
    for index,name in ((1,"prepared"),(3,"result")):
        changed=reseal(native[index],lambda p:p.update({field:True}))
        with pytest.raises(ValueError,match="authority"):
            check(rebuild(native,**{name:changed}))


@pytest.mark.parametrize("field,value",[
    ("actual_provider_execution_verified",None),
    ("prospective_registration_verified",0),
    ("decision_grade","false"),
    ("clinical_validation",1),
])
def test_false_authority_flags_require_exact_booleans(native,field,value):
    updated=reseal(native[-1],lambda p:p.update({field:value}))
    with pytest.raises(ValueError,match="authority"):
        check(rebuild(native,result=updated))


def test_wrapper_cannot_omit_fixed_negative_authority_flag(native):
    changed=reseal(native[-1],lambda p:p.pop("deployment_authorized"))
    with pytest.raises(ValueError,match="reconstructed study result pin"):
        check(rebuild(native,result=changed))


def test_wrapper_cannot_claim_extra_unmodeled_field(native):
    changed=reseal(native[1],lambda p:p.update(other_metadata=True))
    with pytest.raises(ValueError,match="reconstructed prepared pin"):
        check(rebuild(native,prepared=changed))


def test_result_handoff_completeness_flag_cannot_disagree(native):
    changed=reseal(native[-1],lambda p:p.update(all_required_components_replayed=True))
    with pytest.raises(ValueError,match="reconstructed study result pin"):
        check(rebuild(native,result=changed))


@pytest.mark.parametrize("field",["cohort_design_sha256","cohort_inventory_sha256","evaluator_design_sha256"])
def test_native_report_pin_cannot_be_rebound_to_different_study(native,field):
    values=with_report(native,lambda p:p.update({field:d("other design")}))
    with pytest.raises(ValueError):
        check(values)


def test_resealed_report_task_denominator_cannot_disagree_with_native_lock(native):
    values=with_report(native,lambda p:view(p)["overall"]["planned_task_counts_on_known_rosters"].update(coverage=9999))
    with pytest.raises(ValueError,match="task denominator"):
        check(values)


def test_resealed_report_reference_denominator_cannot_drop_responses(native):
    def mutate(p):
        view(p)["children"].pop()
    values=with_report(native,mutate)
    with pytest.raises(ValueError,match="response cell roster"):
        check(values)


def test_resealed_report_native_metric_cannot_claim_extra_true_positive(native):
    def mutate(p):
        row=view(p)["overall"]["evaluator_results_on_known_task_rosters"][0]["domains"]["coverage"]
        row["known_adverse_clear_count"]+=1
    values=with_report(native,mutate)
    with pytest.raises(ValueError,match="native count table"):
        check(values)


def test_resealed_report_routing_metric_cannot_claim_unmeasured_review_effectiveness(native):
    def mutate(p):
        row=view(p)["overall"]["policy_results_on_known_task_rosters"][0]["domains"]["coverage"]
        row["review_effectiveness_measured"]=True
    with pytest.raises(ValueError,match="native count table"):
        check(with_report(native,mutate))


def test_resealed_lock_cannot_remove_an_arm_cell(native):
    values=with_lock(native,lambda p:p["cells"].pop(0))
    with pytest.raises(ValueError):
        check(values)


def test_resealed_handoff_cannot_claim_omitted_component_replayed(native):
    def mutate(p):
        p["components"][0].update(status="replayed",receipt_sha256=d("invented"))
    with pytest.raises(ValueError,match="omitted component status"):
        check(with_handoff(native,mutate))


def test_resealed_handoff_cannot_claim_required_components_are_complete(native):
    changed=with_handoff(native,lambda p:p.update(all_required_components_replayed=True))
    r=reseal(changed[-1],lambda p:p.update(all_required_components_replayed=True))
    with pytest.raises(ValueError,match="handoff completeness"):
        check(rebuild(changed,result=r))


def arguments(ws, values):
    m,p,a,r=values
    common=["--input-dir","unused","--manifest",ws.put("manifest",m),"--manifest-pin",m["sha256"],
            "--prepared",ws.put("prepared",p),"--prepared-pin",p["sha256"]]
    flags=["--reference-dir","unused","--attachment",ws.put("attachment",a),"--attachment-pin",a["sha256"]]
    result=["--result",ws.put("result",r),"--result-pin",r["sha256"]]
    return common,flags,result


@pytest.mark.parametrize("module,action",[(cli,"verify"),(inv,"inventory"),(mon,"freeze")])
def test_adapters_refuse_inconsistent_native_result_before_original_inputs(native,module,action,tmp_path,monkeypatch,capsys):
    ws=Workspace(tmp_path)
    values=with_report(native,lambda p:view(p)["overall"].update(known_task_roster_response_count=999))
    common,flags,result=arguments(ws,values)
    if module is cli:
        result=["--receipt",result[1],"--receipt-pin",result[3]]
    elif module is mon:
        result.extend(("--spec","unused"))
        if native[0]["payload"]["scope"]=="protected":
            result.extend(("--partition","qualification"))
    def refuse_read(*args,**kwargs):
        pytest.fail("original inputs opened before result preflight")
    monkeypatch.setattr(cli,"_pre_inputs",refuse_read)
    monkeypatch.setattr(cli,"_reference_inputs",refuse_read)
    target=tmp_path/"refused.json"
    assert module.main([action,*common,*flags,*result,"--out",str(target)])==2
    assert not target.exists()
    output=capsys.readouterr()
    assert not output.out
    assert str(tmp_path) not in output.err


@pytest.mark.parametrize("module,action",[(cli,"verify"),(inv,"inventory"),(mon,"freeze")])
def test_adapters_run_shared_gate_on_valid_wrapped_metadata(native,module,action,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    common,flags,result=arguments(ws,native)
    if module is cli:
        result=["--receipt",result[1],"--receipt-pin",result[3]]
    elif module is mon:
        result.extend(("--spec",ws.put("spec",{})))
        if native[0]["payload"]["scope"]=="protected":
            result.extend(("--partition","qualification"))
    visited=[]
    original=export.check_wrapped_projection
    def track(*args):
        visited.append(True)
        return original(*args)
    def stop(*args,**kwargs):
        assert visited==[True]
        raise ValueError("synthetic stop before raw inputs")
    monkeypatch.setattr(export,"check_wrapped_projection",track)
    monkeypatch.setattr(cli,"_pre_inputs",stop)
    target=tmp_path/"refused.json"
    assert module.main([action,*common,*flags,*result,"--out",str(target)])==2
    assert visited==[True]
    assert not target.exists()


@pytest.mark.parametrize("module,action",[(cli,"verify-prepared"),(mon,"roster")])
def test_prepared_lock_roster_checked_before_any_original_input_read(native,module,action,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    values=with_lock(native,lambda p:p["cells"].pop(0))
    common,_,_=arguments(ws,values)
    if module is mon and native[0]["payload"]["scope"]=="protected":
        common.extend(("--partition","qualification"))
    monkeypatch.setattr(cli,"_pre_inputs",lambda *a,**k:pytest.fail("unexpected pre-input access"))
    target=tmp_path/"refused.json"
    assert module.main([action,*common,"--out",str(target)])==2
    assert not target.exists()
