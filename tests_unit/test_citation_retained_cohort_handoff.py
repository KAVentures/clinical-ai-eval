"""Acceptance tests for consolidated, pinned retained research handoffs."""
import copy
from itertools import combinations

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_group_routing as routing
from caeval import citation_retained_group_integrity as integrity
from caeval import citation_retained_source_lineage as lineage
from caeval import citation_retained_cohort_handoff as handoff
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup


def spec(required=None):
    return {"handoff_id":"synthetic-handoff","protocol_sha256":d("handoff protocol"),
            "required_components":list(handoff.COMPONENTS if required is None else required),
            "research_only":True}


def proof(receipt):
    return {"receipt":receipt,"receipt_sha256":receipt["sha256"]}


def fixture(required=None, references=True, missing_plan=False):
    common,plans,evidence=setup()
    if missing_plan:
        p=plans.pop(0)
        evidence=[r for r in evidence if (r["unit_id"],r["arm_id"])!=(p["unit_id"],p["arm_id"])]
    attempts=[attempt_set(common,plans[0],omit=(0,))]
    lock=retained.lock(*common,plans,attempts)
    locked=(*common,plans,attempts,lock,lock["sha256"])
    refs=(*locked,evidence if references else [])
    base=retained.report(*refs)
    base_args=(*refs,base,base["sha256"])
    cd,cp,inv,ip,ed,ep,rd,rp=common
    design=handoff.freeze(cd,cp,ed,ep,rd,rp,spec(required))
    receipts={"group_routing":proof(routing.report(*base_args)),
              "group_integrity":proof(integrity.report(*base_args)),
              "source_lineage":proof(lineage.report(*locked))}
    return (*base_args,design,design["sha256"],receipts)


def protected_fixture(required=None, collision=False, references=True):
    common,plans,attempts,evidence,audit=protected_setup(collision=collision)
    lock=protected.lock(*common,plans,attempts)
    locked=(*common,plans,attempts,lock,lock["sha256"])
    refs=(*locked,evidence if references else [],*audit)
    base=protected.report(*refs)
    base_args=(*refs,base,base["sha256"])
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=common
    hd=handoff.freeze_protected(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,spec(required))
    receipts={"group_routing":proof(routing.protected_report(*base_args)),
              "group_integrity":proof(integrity.protected_report(*base_args)),
              "source_lineage":proof(lineage.protected_report(*locked))}
    return (*base_args,hd,hd["sha256"],receipts)


def run(args,scoped=False):
    fn=handoff.protected_report if scoped else handoff.report
    verify=handoff.verify_protected if scoped else handoff.verify
    result=fn(*args)
    assert verify(*args,receipt=result,receipt_pin=result["sha256"])==result
    return result["payload"]


def test_complete_matched_handoff_reconciles_every_denominator():
    q=run(fixture())
    assert q["scope"]=="matched"
    assert q["all_required_components_replayed"]
    assert q["all_supported_components_replayed"]
    assert q["missing_required_components"]==[]
    assert all(r["required"] and r["status"]=="replayed" for r in q["components"])
    assert q["declared_split_metadata_checks_clear"] is None
    assert q["separation_report_sha256"] is None
    assert q["nonprotected_cells_excluded"] is None
    assert len(q["views"])==1
    row=q["views"][0]
    assert row["partition"] is None
    assert row["planned_response_count"]==6
    assert row["known_task_roster_response_count"]==5
    assert row["known_task_counts"]=={"coverage":15,"source":10}
    assert row["integrity_cell_checks"]==6
    assert row["lineage_cell_counts"]=={"planned_cells":6,"known_cells":5,"citation_pairs":11,
                                       "catalog_occurrences":10,"missing_pairs":1}
    assert row["cross_component_group_denominators_checked"]
    assert row["cross_component_citation_denominators_checked"]
    assert all(v["routing_policy_domain_checks"]>0 for v in row["by_arm"])
    assert all(v["integrity_evaluator_domain_checks"]==4 for v in row["by_arm"])
    for field in ("clinical_validation","decision_grade","deployment_authorized",
                  "actual_provider_execution_verified","prospective_registration_verified",
                  "target_arms_pooled","qualification_and_external_pooled"):
        assert not q[field]
    assert b"Synthetic action" not in qual.canonical(q)
    assert b"Synthetic evidence" not in qual.canonical(q)


@pytest.mark.parametrize("mask",range(8))
def test_every_component_presence_mask_is_explicit(mask):
    args=list(fixture())
    supplied={name:row for i,(name,row) in enumerate(args[-1].items()) if mask&(1<<i)}
    args[-1]=supplied
    q=handoff.report(*args)["payload"]
    expected=set(handoff.COMPONENTS)-set(supplied)
    assert set(q["missing_required_components"])==expected
    assert q["all_required_components_replayed"]==(mask==7)
    assert q["all_supported_components_replayed"]==(mask==7)
    for row in q["components"]:
        assert (row["status"]=="not_supplied")==(row["component"] in expected)
        assert (row["receipt_sha256"] is None)==(row["component"] in expected)
    view=q["views"][0]
    assert (view["integrity_cell_checks"] is None)==("group_integrity" in expected)
    assert (view["lineage_cell_counts"] is None)==("source_lineage" in expected)
    assert view["cross_component_group_denominators_checked"]==(
        {"group_routing","group_integrity"}<=set(supplied))
    assert view["cross_component_citation_denominators_checked"]==(
        {"source_lineage","group_integrity"}<=set(supplied))
    assert all((v["routing_policy_domain_checks"] is None)==("group_routing" in expected)
               for v in view["by_arm"])


def test_optional_components_do_not_imply_all_supported_components_replayed():
    args=list(fixture(required=["source_lineage"]))
    args[-1]={"source_lineage":args[-1]["source_lineage"]}
    q=run(args)
    assert q["all_required_components_replayed"]
    assert not q["all_supported_components_replayed"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]


def test_all_references_missing_still_replays_components_without_claiming_safety():
    q=run(fixture(references=False))
    assert q["all_required_components_replayed"]
    view=q["views"][0]
    assert view["reference_status_counts"]["reference_not_supplied"]==5
    assert view["reference_status_counts"]["task_roster_unknown"]==1
    assert view["lineage_cell_counts"]["missing_pairs"]==1
    assert not q["clinical_validation"]


def test_missing_plan_is_visible_and_not_zero_defect_evidence():
    q=run(fixture(missing_plan=True))
    view=q["views"][0]
    assert view["reference_status_counts"]["task_roster_unknown"]==2
    assert view["known_task_roster_response_count"]==4
    assert view["lineage_cell_counts"]["known_cells"]==4
    assert view["lineage_cell_counts"]["planned_cells"]==6
    assert view["integrity_cell_checks"]==6


@pytest.mark.parametrize("component",handoff.COMPONENTS)
def test_wrong_supplement_pin_refused(component):
    args=list(fixture())
    args[-1][component]["receipt_sha256"]=d("other receipt")
    with pytest.raises(ValueError):
        handoff.report(*args)


@pytest.mark.parametrize("component",handoff.COMPONENTS)
def test_resealed_supplement_with_claimed_authority_refused(component):
    args=list(fixture())
    receipt=args[-1][component]["receipt"]
    p=copy.deepcopy(receipt["payload"])
    p["clinical_validation"]=True
    args[-1][component]=proof(qual.seal(receipt["schema"],p))
    with pytest.raises(ValueError):
        handoff.report(*args)


def test_reference_free_lineage_can_replay_after_reference_attachment():
    absent=list(fixture(references=False))
    complete=list(fixture(references=True))
    assert absent[11]==complete[11]
    assert absent[-1]["source_lineage"]==complete[-1]["source_lineage"]
    q=run(complete)
    assert q["all_required_components_replayed"]
    complete[-1]["group_integrity"]=absent[-1]["group_integrity"]
    with pytest.raises(ValueError):
        handoff.report(*complete)


def test_unknown_component_and_null_supplied_proof_refused():
    args=list(fixture())
    args[-1]["unknown"]=args[-1]["source_lineage"]
    with pytest.raises(ValueError,match="unknown handoff supplement"):
        handoff.report(*args)
    args=list(fixture())
    args[-1]["source_lineage"]=None
    with pytest.raises(ValueError):
        handoff.report(*args)


@pytest.mark.parametrize("required",[["bad"],["source_lineage","source_lineage"],[{}],None])
def test_invalid_requirement_roster(required):
    common,_,_=setup()
    cd,cp,inv,ip,ed,ep,rd,rp=common
    p=spec()
    p["required_components"]=required
    with pytest.raises(ValueError):
        handoff.freeze(cd,cp,ed,ep,rd,rp,p)


def test_wrong_design_scope_refused():
    args=list(fixture())
    p=copy.deepcopy(args[-3]["payload"])
    p["scope"]="protected"
    hd=qual.seal(handoff.DESIGN,p)
    args[-3:-1]=[hd,hd["sha256"]]
    with pytest.raises(ValueError,match="scope differs"):
        handoff.report(*args)


@pytest.mark.parametrize("collision",[False,True])
def test_protected_handoff_keeps_qualification_external_and_audit_separate(collision):
    q=run(protected_fixture(collision=collision),scoped=True)
    assert q["scope"]=="protected"
    assert q["all_required_components_replayed"]
    assert q["declared_split_metadata_checks_clear"]==(not collision)
    assert q["nonprotected_cells_excluded"]=={"development":4}
    parts={v["partition"]:v for v in q["views"]}
    assert parts["qualification"]["planned_response_count"]==2
    assert parts["qualification"]["known_task_roster_response_count"]==1
    assert parts["external"]["planned_response_count"]==0
    assert parts["external"]["lineage_cell_counts"]["planned_cells"]==0
    assert not q["qualification_and_external_pooled"]
    assert not q["clinical_validation"]


def test_resealed_handoff_cannot_promote_to_clinical_authority():
    args=fixture()
    receipt=handoff.report(*args)
    p=copy.deepcopy(receipt["payload"])
    p["deployment_authorized"]=True
    forged=qual.seal(handoff.REPORT,p)
    with pytest.raises(ValueError,match="does not replay"):
        handoff.verify(*args,receipt=forged,receipt_pin=forged["sha256"])


def test_cross_component_checks_reject_independent_count_drift():
    args=fixture()
    base=args[13]["payload"]
    g=copy.deepcopy(args[-1]["group_routing"]["receipt"]["payload"])
    i=copy.deepcopy(args[-1]["group_integrity"]["receipt"]["payload"])
    s=copy.deepcopy(args[-1]["source_lineage"]["receipt"]["payload"])
    g["by_target_arm"][0]["domains"]["source"]["known_task_count"]+=1
    with pytest.raises(ValueError,match="task denominator"):
        handoff._scope_view(None,base,g,i,s)
    g=args[-1]["group_routing"]["receipt"]["payload"]
    i["cells"][0]["reference_status"]="task_roster_unknown"
    with pytest.raises(ValueError,match="cell association"):
        handoff._scope_view(None,base,g,i,s)
    i=args[-1]["group_integrity"]["receipt"]["payload"]
    s["cells"][0]["citation_pair_count"]+=1
    with pytest.raises(ValueError,match="citation denominator"):
        handoff._scope_view(None,base,g,i,s)


def test_protected_handoff_with_both_partitions_populated():
    from tests_unit.test_citation_retained_source_lineage import protected_two_partitions
    args,evidence,audit=protected_two_partitions()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=args[:14]
    base=protected.report(*args,evidence,*audit)
    refs=(*args,evidence,*audit,base,base["sha256"])
    hd=handoff.freeze_protected(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,spec())
    supplements={"group_routing":proof(routing.protected_report(*refs)),
                 "group_integrity":proof(integrity.protected_report(*refs)),
                 "source_lineage":proof(lineage.protected_report(*args))}
    result=run((*refs,hd,hd["sha256"],supplements),scoped=True)
    views={v["partition"]:v for v in result["views"]}
    assert views["qualification"]["planned_response_count"]==2
    assert views["external"]["planned_response_count"]==4
    assert views["qualification"]["known_task_roster_response_count"]==1
    assert views["external"]["known_task_roster_response_count"]==4
    assert views["qualification"]["lineage_cell_counts"]["catalog_occurrences"]==2
    assert views["external"]["lineage_cell_counts"]["catalog_occurrences"]==8
    assert result["nonprotected_cells_excluded"]=={"development":2}
    assert all(v["cross_component_citation_denominators_checked"] for v in views.values())
    assert result["all_required_components_replayed"]
    assert not result["qualification_and_external_pooled"]


def test_identical_source_receipt_cannot_be_substituted_across_study_designs():
    a=list(fixture())
    b=list(fixture(missing_plan=True))
    a[-1]["source_lineage"]=b[-1]["source_lineage"]
    with pytest.raises(ValueError):
        handoff.report(*a)


def test_handoff_design_pin_independent_from_base_report_pin():
    args=list(fixture())
    args[-2]=args[14]
    with pytest.raises(ValueError):
        handoff.report(*args)


def test_group_and_integrity_group_denominator_disagreement_refused():
    args=fixture()
    base=args[13]["payload"]
    group=copy.deepcopy(args[-1]["group_routing"]["receipt"]["payload"])
    integ=args[-1]["group_integrity"]["receipt"]["payload"]
    source=args[-1]["source_lineage"]["receipt"]["payload"]
    group["by_target_arm"][0]["planned_declared_group_count"]+=1
    with pytest.raises(ValueError,match="group denominators differ"):
        handoff._scope_view(None,base,group,integ,source)


def test_unknown_response_cell_must_not_claim_lineage_counts():
    args=fixture()
    base=args[13]["payload"]
    source=copy.deepcopy(args[-1]["source_lineage"]["receipt"]["payload"])
    row=next(r for r in source["cells"] if r["response_plan_status"]!="response_plan_replayed")
    row["catalog_occurrence_count"]=0
    with pytest.raises(ValueError,match="fabricated lineage counts"):
        handoff._scope_view(None,base,None,None,source)


def test_binary_reference_marginals_reconciled_independently():
    args=fixture()
    base=args[13]["payload"]
    integ=copy.deepcopy(args[-1]["group_integrity"]["receipt"]["payload"])
    counts=integ["by_target_arm"][0]["counts_on_known_response_plans"]["binary_reference_counts"]["source"]
    counts["nonadverse"]-=1
    counts["adverse"]+=1
    with pytest.raises(ValueError,match="binary reference counts"):
        handoff._scope_view(None,base,None,integ,None)
