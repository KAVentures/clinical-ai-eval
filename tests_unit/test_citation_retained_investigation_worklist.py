"""Pinned investigation worklist and historical finding comparison tests."""
import copy
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_investigation as inv
from caeval import citation_retained_investigation_worklist as work
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_investigation import fixture, protected_fixture, snapshot
from tests_unit.test_citation_retained_reference_revision import changed_evidence


def spec(ids,partition=None,size=3):
    return {"worklist_id":"research-worklist","selection_basis_sha256":d("operator selection"),
            "partition":partition,"finding_ids":list(ids),"page_size":size,"research_only":True}


def finding_ids(snap,partition=None):
    p=snap["inventory"]["payload"]
    view=p if partition is None else next(r for r in p["by_partition"] if r["partition"]==partition)
    return [r["finding_id"] for r in view["findings"]]


def test_empty_to_full_reference_inventory_comparison_preserves_artifact_findings():
    common,evidence=fixture()
    old,new=snapshot(common,[]),snapshot(common,evidence)
    result=work.compare(common,old,new)
    assert work.verify_change(common,old,new,result,result["sha256"])==result
    view=result["payload"]["views"][0]
    assert view["previous_finding_count"]==61
    assert view["current_finding_count"]==11
    assert view["change_counts"]=={
        "unchanged":11,"changed":0,"newly_observed":0,"no_longer_observed":50}
    assert all(r["kind"] in {"reference_not_supplied","reviewer_submission_not_supplied",
                             "coverage_reference_unresolved","source_reference_unresolved"}
               for r in view["findings"] if r["state"]=="no_longer_observed")
    assert not result["payload"]["disappearance_establishes_remediation"]
    assert not result["payload"]["previous_inventory_superseded"]


def test_withdrawing_reference_can_remove_adverse_finding_without_remediation():
    common,evidence=fixture()
    changed=changed_evidence(evidence,lambda rows:rows[0].update(semantic="contradicts"))
    old,new=snapshot(common,changed),snapshot(common,[])
    result=work.compare(common,old,new)["payload"]
    adverse=next(r for r in result["views"][0]["findings"] if r["kind"]=="source_reference_adverse")
    assert adverse["state"]=="no_longer_observed"
    assert adverse["current_fingerprint_sha256"] is None
    assert not result["disappearance_establishes_remediation"]
    assert not result["clinical_validation"]


def test_identity_and_fingerprint_change_classification():
    cell={"unit_id":"one","arm_id":"a","group_id":"g","plan_sha256":d("plan")}
    a=inv._item(d("design"),cell,"source_noncurrent",{"source_id":"ref-a"},
                {"reference_status":"expired"},1)
    b=inv._item(d("design"),cell,"source_noncurrent",{"source_id":"ref-a"},
                {"reference_status":"superseded"},1)
    for x,y,state in ((a,a,"unchanged"),(a,b,"changed"),(None,b,"newly_observed"),
                      (a,None,"no_longer_observed")):
        row=work._change_row(a["finding_id"],x,y)
        assert row["state"]==state
        assert row["previous_observed_count"]==(None if x is None else 1)
        assert row["current_observed_count"]==(None if y is None else 1)
    wrong=copy.deepcopy(b)
    wrong["group_id"]="wrong"
    with pytest.raises(ValueError,match="identity association"):
        work._change_row(a["finding_id"],a,wrong)


def test_same_snapshot_comparison_all_unchanged():
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    q=work.compare(common,snap,snap)["payload"]["views"][0]
    assert q["change_counts"]=={"unchanged":11,"changed":0,"newly_observed":0,"no_longer_observed":0}


def test_wrong_snapshot_pin_refused():
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    wrong=dict(snap,inventory_sha256=d("different inventory"))
    with pytest.raises(ValueError):
        work.compare(common,snap,wrong)


def test_forged_change_receipt_cannot_claim_remediation():
    common,evidence=fixture()
    old,new=snapshot(common,[]),snapshot(common,evidence)
    receipt=work.compare(common,old,new)
    value=copy.deepcopy(receipt["payload"])
    value["disappearance_establishes_remediation"]=True
    changed=qual.seal(work.CHANGE,value)
    with pytest.raises(ValueError,match="does not replay"):
        work.verify_change(common,old,new,changed,changed["sha256"])


@pytest.mark.parametrize("size",[1,2,3,7,250])
def test_worklist_pages_exactly_cover_selected_findings(size):
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    ids=finding_ids(snap)[::2]
    receipt=work.worklist(common,snap,spec(reversed(ids),size=size))
    assert work.verify_worklist(common,snap,receipt,receipt["sha256"])==receipt
    p=receipt["payload"]
    assert p["selected_finding_count"]==len(ids)
    assert p["unselected_finding_count"]==11-len(ids)
    assert not p["selected_all_findings_in_partition"]
    assert [r["finding_id"] for r in p["selected_entries"]]==sorted(ids)
    collected=[]
    for page in p["pages"]:
        index=page["page_index"]
        result=work.page(common,snap,receipt,receipt["sha256"],index)
        assert work.verify_page(common,snap,receipt,receipt["sha256"],index,
                                result,result["sha256"])==result
        rows=result["payload"]["findings"]
        assert 0<len(rows)<=size
        collected.extend(r["finding_id"] for r in rows)
    assert collected==sorted(ids)
    assert p["operator_selection_is_not_clinical_priority"]
    assert not p["deployment_authorized"]


def test_empty_worklist_has_no_pages():
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    receipt=work.worklist(common,snap,spec([]))
    assert receipt["payload"]["pages"]==[]
    assert receipt["payload"]["unselected_finding_count"]==11
    with pytest.raises(ValueError,match="page does not exist"):
        work.page(common,snap,receipt,receipt["sha256"],0)


@pytest.mark.parametrize("mutate",[
    lambda s:s["finding_ids"].append(s["finding_ids"][0]),
    lambda s:s["finding_ids"].append(d("unknown finding")),
    lambda s:s.update(page_size=0),
    lambda s:s.update(page_size=True),
    lambda s:s.update(page_size=251),
    lambda s:s.update(partition="qualification"),
    lambda s:s.update(research_only=False),
    lambda s:s.update(selection_basis_sha256="bad"),
])
def test_invalid_worklist_selection_refused(mutate):
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    selection=spec(finding_ids(snap)[:1])
    mutate(selection)
    with pytest.raises(ValueError):
        work.worklist(common,snap,selection)


def test_worklist_cannot_be_replayed_against_later_reference_inventory():
    common,evidence=fixture()
    old,new=snapshot(common,[]),snapshot(common,evidence)
    selection=spec(finding_ids(new)[:1])
    receipt=work.worklist(common,old,selection)
    with pytest.raises(ValueError,match="does not replay"):
        work.verify_worklist(common,new,receipt,receipt["sha256"])


def test_resealed_page_and_manifest_refused():
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    receipt=work.worklist(common,snap,spec(finding_ids(snap),size=3))
    page=work.page(common,snap,receipt,receipt["sha256"],0)
    p=copy.deepcopy(page["payload"])
    p["findings"].pop()
    forged=qual.seal(work.PAGE,p)
    with pytest.raises(ValueError,match="does not replay"):
        work.verify_page(common,snap,receipt,receipt["sha256"],0,forged,forged["sha256"])
    p=copy.deepcopy(receipt["payload"])
    p["pages"][0]["stop"]=4
    forged=qual.seal(work.WORKLIST,p)
    with pytest.raises(ValueError,match="does not replay"):
        work.page(common,snap,forged,forged["sha256"],0)


@pytest.mark.parametrize("collision",[False,True])
def test_protected_comparison_keeps_partitions_separate(collision):
    common,evidence,audit=protected_fixture(collision)
    old=snapshot(common,[],True,audit)
    new=snapshot(common,evidence,True,audit)
    result=work.compare_protected(common,audit,old,new)
    assert work.verify_protected_change(common,audit,old,new,result,result["sha256"])==result
    q=result["payload"]
    p={r["partition"]:r for r in q["views"]}
    assert p["external"]["planned_response_count"]==0
    assert p["qualification"]["planned_response_count"]==2
    assert p["qualification"]["change_counts"]["no_longer_observed"]>0
    assert q["declared_split_metadata_checks_clear"]==(not collision)
    assert q["nonprotected_cells_excluded"]=={"development":4}
    assert not q["previous_inventory_superseded"]


def test_protected_worklist_refuses_cross_partition_selection():
    common,evidence,audit=protected_fixture()
    snap=snapshot(common,evidence,True,audit)
    ids=finding_ids(snap,"qualification")
    with pytest.raises(ValueError,match="not in pinned inventory partition"):
        work.protected_worklist(common,audit,snap,spec(ids,"external"))
    receipt=work.protected_worklist(common,audit,snap,spec(ids,"qualification",1))
    assert work.verify_protected_worklist(common,audit,snap,receipt,receipt["sha256"])==receipt
    assert receipt["payload"]["selected_all_findings_in_partition"]
    page=work.protected_page(common,audit,snap,receipt,receipt["sha256"],0)
    assert work.verify_protected_page(common,audit,snap,receipt,receipt["sha256"],0,
                                      page,page["sha256"])==page
    assert page["payload"]["partition"]=="qualification"
    assert all(r["unit_id"]=="three" for r in page["payload"]["findings"])
