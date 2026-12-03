"""Two-stage operator bundle must replay the original retained evidence engines."""
import copy
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_cohort_handoff as handoff
from caeval import citation_retained_source_lineage as lineage
from caeval import citation_retained_group_routing as routing
from caeval import citation_retained_group_integrity as integrity
from caeval import citation_retained_reference_revision as revision
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup
from tests_unit.test_citation_retained_cohort_handoff import spec as handoff_spec


def spec(selected=None, required=None):
    return {"handoff_spec":handoff_spec(required),
            "selected_components":list(bundle.COMPONENTS if selected is None else selected),
            "research_only":True}


def fixture(scope="matched", collision=False):
    if scope=="protected":
        common,plans,attempts,evidence,audit=protected_setup(collision=collision)
        names=("cohort_design","inventory","split","evaluator_design","policy_design","retained_design","design")
        access,attestations,as_of,separation,sep_pin=audit
        refs={"evidence":evidence,"access":access,"attestations":attestations,
              "as_of":as_of,"separation_receipt":separation}
    else:
        common,plans,evidence=setup()
        attempts=[attempt_set(common,plans[0],omit=(0,))]
        names=("cohort_design","inventory","evaluator_design","design")
        refs={"evidence":evidence}
        sep_pin=None
    inputs={name:common[2*i] for i,name in enumerate(names)}
    pins={name:common[2*i+1] for i,name in enumerate(names)}
    inputs.update(plans=plans,attempt_sets=attempts)
    return inputs,pins,refs,sep_pin,(*common,plans,attempts)


def prepare(scope="matched", selected=None, required=None, collision=False):
    inputs,pins,refs,sep_pin,original=fixture(scope,collision)
    manifest=bundle.freeze(scope,spec(selected,required),inputs,pins)
    stage=bundle.prepare(inputs,manifest,manifest["sha256"])
    common=(inputs,manifest,manifest["sha256"],stage,stage["sha256"])
    return common,refs,sep_pin,original


def analyze(common,refs,sep_pin):
    _,_,_,stage,sp=common
    attachment=bundle.freeze_attachment(stage,sp,refs,sep_pin)
    args=(*common,refs,attachment,attachment["sha256"])
    receipt=bundle.report(*args)
    assert bundle.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt,attachment


def snapshot(common,refs,sep_pin):
    receipt,attachment=analyze(common,refs,sep_pin)
    return {"reference_inputs":refs,"attachment":attachment,"attachment_sha256":attachment["sha256"],
            "result":receipt,"result_sha256":receipt["sha256"]}


@pytest.mark.parametrize("scope",["matched","protected"])
def test_prepare_matches_original_lock_handoff_design_and_source_lineage(scope):
    common,refs,sep_pin,original=prepare(scope)
    inputs,manifest,mp,stage,sp=common
    assert bundle.verify_prepared(*common)==stage
    p=stage["payload"]
    base=protected if scope=="protected" else retained
    lock=base.lock(*original)
    assert p["lock_receipt"]==lock
    if scope=="matched":
        hd=handoff.freeze(*original[:2],*original[4:8],handoff_spec())
        source=lineage.report(*original,lock,lock["sha256"])
    else:
        hd=handoff.freeze_protected(*original[:2],*original[4:14],handoff_spec())
        source=lineage.protected_report(*original,lock,lock["sha256"])
    assert p["handoff_design"]==hd
    assert p["source_lineage"]==source
    assert p["input_manifest_sha256"]==mp
    assert not p["reference_labels_consumed"]
    assert not p["actual_provider_execution_verified"]
    assert not p["prospective_registration_verified"]
    assert not p["clinical_validation"]
    assert not p["deployment_authorized"]
    for row in manifest["payload"]["entries"]:
        value=inputs[row["role"]]
        assert row["canonical_bytes"]==len(qual.canonical(value))
        assert row["role_bound_sha256"]==qual.hash_value(bundle.INPUT_DIGEST,[row["role"],value])
    assert manifest["payload"]["aggregate_canonical_input_bytes"]==sum(
        len(qual.canonical(value)) for value in inputs.values())
    assert b"Synthetic action" not in qual.canonical(stage)


@pytest.mark.parametrize("scope",["matched","protected"])
def test_full_bundle_matches_every_original_individual_report(scope):
    common,refs,sep_pin,original=prepare(scope)
    result,attachment=analyze(common,refs,sep_pin)
    p=result["payload"]
    lock=common[3]["payload"]["lock_receipt"]
    args=(*original,lock,lock["sha256"],refs["evidence"])
    if scope=="protected":
        args=(*args,refs["access"],refs["attestations"],refs["as_of"],refs["separation_receipt"],sep_pin)
        base=protected.report(*args)
        g=routing.protected_report(*args,base,base["sha256"])
        i=integrity.protected_report(*args,base,base["sha256"])
        h=handoff.protected_report
    else:
        base=retained.report(*args)
        g=routing.report(*args,base,base["sha256"])
        i=integrity.report(*args,base,base["sha256"])
        h=handoff.report
    assert p["original_report"]==base
    assert p["supplements"]["group_routing"]["receipt"]==g
    assert p["supplements"]["group_integrity"]["receipt"]==i
    assert p["supplements"]["source_lineage"]["receipt"]==common[3]["payload"]["source_lineage"]
    hd=common[3]["payload"]["handoff_design"]
    assert p["handoff"]==h(*args,base,base["sha256"],hd,hd["sha256"],p["supplements"])
    assert p["all_required_components_replayed"]
    assert p["reference_attachment_sha256"]==attachment["sha256"]
    assert not p["clinical_validation"]
    assert not p["decision_grade"]
    assert not p["deployment_authorized"]
    assert not p["previous_reference_superseded"]


@pytest.mark.parametrize("mask",range(8))
def test_prespecified_selection_does_not_silently_fill_omitted_components(mask):
    selected=[name for i,name in enumerate(bundle.COMPONENTS) if mask&(1<<i)]
    common,refs,sep_pin,_=prepare(selected=selected)
    p=analyze(common,refs,sep_pin)[0]["payload"]
    assert set(p["supplements"])==set(selected)
    assert (common[3]["payload"]["source_lineage"] is not None)==("source_lineage" in selected)
    assert set(p["handoff"]["payload"]["missing_required_components"])==set(bundle.COMPONENTS)-set(selected)
    assert p["all_required_components_replayed"]==(mask==7)


def test_empty_selection_and_empty_requirements_not_all_supported():
    common,refs,sep_pin,_=prepare(selected=[],required=[])
    p=analyze(common,refs,sep_pin)[0]["payload"]
    assert p["all_required_components_replayed"]
    assert not p["handoff"]["payload"]["all_supported_components_replayed"]
    assert p["supplements"]=={}
    assert not p["clinical_validation"]


def test_preparation_does_not_accept_reference_or_separation_inputs():
    inputs,pins,refs,_,_=fixture()
    inputs["evidence"]=refs["evidence"]
    with pytest.raises(ValueError):
        bundle.freeze("matched",spec(),inputs,pins)
    inputs.pop("evidence")
    inputs["access"]=[]
    with pytest.raises(ValueError):
        bundle.freeze("matched",spec(),inputs,pins)


@pytest.mark.parametrize("name",["cohort_design","inventory","evaluator_design","design"])
def test_native_pins_are_independent_inputs_not_replaced_by_envelope_hash(name):
    inputs,pins,_,_,_=fixture()
    pins[name]=d("wrong native pin")
    with pytest.raises(ValueError):
        bundle.freeze("matched",spec(),inputs,pins)


def test_input_manifest_role_binding_is_not_a_bare_content_digest():
    value=[]
    a=bundle._entry("plans",value,None,None)
    b=bundle._entry("attempt_sets",value,None,None)
    assert a["canonical_bytes"]==b["canonical_bytes"]
    assert a["role_bound_sha256"]!=b["role_bound_sha256"]


def test_extra_native_pin_or_missing_input_refused():
    inputs,pins,_,_,_=fixture()
    pins["plans"]=d("extra")
    with pytest.raises(ValueError):
        bundle.freeze("matched",spec(),inputs,pins)
    del pins["plans"]
    inputs.pop("attempt_sets")
    with pytest.raises(ValueError):
        bundle.freeze("matched",spec(),inputs,pins)


@pytest.mark.parametrize("selected",[["unknown"],["source_lineage","source_lineage"],[{}],None])
def test_invalid_selected_component_roster_refused(selected):
    inputs,pins,_,_,_=fixture()
    value=spec()
    value["selected_components"]=selected
    with pytest.raises(ValueError):
        bundle.freeze("matched",value,inputs,pins)


def test_wrong_scope_cannot_reinterpret_original_pins():
    inputs,pins,_,_,_=fixture()
    with pytest.raises(ValueError):
        bundle.freeze("protected",spec(),inputs,pins)


def test_manifest_commits_exact_input_array_order():
    common,_,_,_=prepare()
    inputs,manifest,mp,stage,sp=common
    changed=copy.deepcopy(inputs)
    changed["plans"].reverse()
    with pytest.raises(ValueError,match="manifest does not replay"):
        bundle.prepare(changed,manifest,mp)


def test_reference_attachment_is_bound_to_exact_prepared_stage():
    common,refs,sep_pin,_=prepare()
    result,attachment=analyze(common,refs,sep_pin)
    alternative,_,_,_=prepare(selected=["source_lineage"])
    with pytest.raises(ValueError,match="attachment does not replay"):
        bundle.report(*alternative,refs,attachment,attachment["sha256"])


def test_attachment_rejects_mutated_reference_roster_even_if_valid():
    common,refs,sep_pin,_=prepare()
    result,attachment=analyze(common,refs,sep_pin)
    changed=copy.deepcopy(refs)
    changed["evidence"].pop()
    with pytest.raises(ValueError,match="attachment does not replay"):
        bundle.report(*common,changed,attachment,attachment["sha256"])


def test_forged_prepared_stage_even_with_resealed_hash_is_refused():
    common,refs,sep_pin,_=prepare()
    p=copy.deepcopy(common[3]["payload"])
    p["prospective_registration_verified"]=True
    changed=qual.seal(bundle.PREPARED,p)
    with pytest.raises(ValueError,match="prepared study does not replay"):
        bundle.verify_prepared(*common[:3],changed,changed["sha256"])


def test_forged_result_cannot_promote_handoff_to_clinical_use():
    common,refs,sep_pin,_=prepare()
    result,attachment=analyze(common,refs,sep_pin)
    p=copy.deepcopy(result["payload"])
    p["deployment_authorized"]=True
    changed=qual.seal(bundle.RESULT,p)
    with pytest.raises(ValueError,match="study result does not replay"):
        bundle.verify(*common,refs,attachment,attachment["sha256"],changed,changed["sha256"])


def test_preparation_refuses_changed_lock_artifacts():
    common,_,_,_=prepare()
    inputs=copy.deepcopy(common[0])
    inputs["attempt_sets"]=[]
    with pytest.raises(ValueError,match="manifest does not replay"):
        bundle.verify_prepared(inputs,*common[1:])


def test_missing_reference_is_an_explicit_snapshot_not_a_negative_label():
    common,refs,sep_pin,_=prepare()
    empty={"evidence":[]}
    result,_=analyze(common,empty,sep_pin)
    p=result["payload"]["original_report"]["payload"]
    assert p["overall"]["reference_status_counts"]["reference_not_supplied"]==5
    assert p["overall"]["reference_status_counts"]["task_roster_unknown"]==1
    assert p["overall"]["planned_task_counts_on_known_rosters"]=={"coverage":15,"source":10}


def test_compare_reference_snapshots_matches_original_revision():
    common,refs,sep_pin,original=prepare(selected=[])
    old=snapshot(common,{"evidence":[]},sep_pin)
    new=snapshot(common,refs,sep_pin)
    change=bundle.compare_references(*common,old,new)
    assert bundle.verify_change(*common,old,new,change,change["sha256"])==change
    lock=common[3]["payload"]["lock_receipt"]
    def unwrap(s):
        receipt=s["result"]["payload"]["original_report"]
        return {"evidence":s["reference_inputs"]["evidence"],"receipt":receipt,"receipt_sha256":receipt["sha256"]}
    expected=revision.report(*original,lock,lock["sha256"],unwrap(old),unwrap(new))
    assert change["payload"]["revision_report"]==expected
    assert not change["payload"]["previous_reference_superseded"]
    assert not change["payload"]["current_reference_selected_as_truth"]


def test_protected_reference_snapshot_comparison_keeps_partitions_separate():
    common,refs,sep_pin,_=prepare("protected",selected=[])
    old=copy.deepcopy(refs)
    old["evidence"]=[]
    a=snapshot(common,old,sep_pin)
    b=snapshot(common,refs,sep_pin)
    receipt=bundle.compare_references(*common,a,b)
    q=receipt["payload"]["revision_report"]["payload"]
    assert not q["qualification_and_external_pooled"]
    assert q["nonprotected_cells_excluded"]=={"development":4}
    parts={v["partition"]:v for v in q["by_partition"]}
    assert parts["qualification"]["overall"]["planned_response_count"]==2
    assert parts["external"]["overall"]["planned_response_count"]==0


def test_protected_separation_pin_required_and_matched_scope_rejects_it():
    common,refs,sep_pin,_=prepare("protected",selected=[])
    with pytest.raises(ValueError):
        bundle.freeze_attachment(common[3],common[4],refs,None)
    with pytest.raises(ValueError):
        bundle.freeze_attachment(common[3],common[4],refs,d("wrong separation"))
    other,refs,_,_=prepare(selected=[])
    with pytest.raises(ValueError,match="matched study cannot contain"):
        bundle.freeze_attachment(other[3],other[4],refs,sep_pin)


def test_protected_collision_remains_diagnostic_in_consolidated_bundle():
    common,refs,sep_pin,_=prepare("protected",collision=True)
    p=analyze(common,refs,sep_pin)[0]["payload"]
    assert p["all_required_components_replayed"]
    assert not p["handoff"]["payload"]["declared_split_metadata_checks_clear"]
    assert not p["clinical_validation"]


def test_input_and_publication_budget_fail_closed(monkeypatch):
    inputs,pins,_,_,_=fixture()
    n=sum(len(qual.canonical(value)) for value in inputs.values())
    monkeypatch.setattr(bundle,"MAX_INPUT_BYTES",n)
    manifest=bundle.freeze("matched",spec(),inputs,pins)
    assert manifest["payload"]["aggregate_canonical_input_bytes"]==n
    monkeypatch.setattr(bundle,"MAX_INPUT_BYTES",n-1)
    with pytest.raises(ValueError,match="input budget"):
        bundle.freeze("matched",spec(),inputs,pins)
    monkeypatch.setattr(bundle,"MAX_INPUT_BYTES",n)
    monkeypatch.setattr(bundle,"MAX_BUNDLE_BYTES",1)
    with pytest.raises(ValueError,match="publication budget"):
        bundle.freeze("matched",spec(),inputs,pins)


def test_resealed_manifest_cannot_change_independent_input_digest():
    common,_,_,_=prepare()
    p=copy.deepcopy(common[1]["payload"])
    p["entries"][0]["role_bound_sha256"]=d("other content")
    forged=qual.seal(bundle.MANIFEST,p)
    with pytest.raises(ValueError,match="manifest does not replay"):
        bundle.prepare(common[0],forged,forged["sha256"])


def test_snapshot_wrong_result_pin_refused_before_revision():
    common,refs,sep_pin,_=prepare(selected=[])
    a=snapshot(common,{"evidence":[]},sep_pin)
    b=snapshot(common,refs,sep_pin)
    b["result_sha256"]=a["result_sha256"]
    with pytest.raises(ValueError):
        bundle.compare_references(*common,a,b)
