"""Exact agreement, missingness bounds, and no inferred clinical truth."""
import copy
from fractions import Fraction
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_reviewer_agreement as agree
from tests_unit.test_citation_applicability import plan, spec, submit, all_submissions


def fraction(value):
    return None if value is None else Fraction(value["numerator"],value["denominator"])


def test_unanimity_is_not_qualification():
    p=plan()
    reviews=all_submissions(p)
    result=agree.report(p,p["sha256"],reviews)
    q=result["payload"]
    assert fraction(q["semantic"]["observed_pair_agreement"])==1
    assert q["semantic"]["cohen_kappa_on_paired_tasks"] is None
    assert fraction(q["coverage"]["cohen_kappa_on_paired_tasks"])==1
    assert q["source_tasks_with_missing_review"]==0
    assert q["source_tasks_with_disagreement"]==0
    assert q["source_review_roster"]["planned_label_count"]==4
    for field in ("observed_review_time_measured","clinical_reference_qualified",
                  "clinical_validation","decision_grade","deployment_authorized",
                  "independence_verified","population_inference"):
        assert not q[field]
    assert agree.verify(p,p["sha256"],reviews,result,result["sha256"])==result


@pytest.mark.parametrize("mask",range(16))
def test_every_missing_reviewer_pattern(mask):
    p=plan()
    roster=("c-one","c-two","s-one","s-two")
    included=[r for i,r in enumerate(roster) if mask & (1<<i)]
    q=agree.report(p,p["sha256"],[submit(p,r) for r in included])["payload"]
    coverage_count=sum(r.startswith("c") for r in included)
    source_count=sum(r.startswith("s") for r in included)
    assert q["coverage"]["paired_task_count"]==(3 if coverage_count==2 else 0)
    assert q["semantic"]["paired_task_count"]==(2 if source_count==2 else 0)
    assert q["source_tasks_with_missing_review"]==(0 if source_count==2 else 2)
    assert q["coverage_review_roster"]["submitted_label_count"]==3*coverage_count
    assert q["source_review_roster"]["submitted_label_count"]==2*source_count
    for view in (q["coverage"],q["semantic"],*q["applicability_axes"].values()):
        assert sum((view["paired_task_count"],view["left_only_count"],
                    view["right_only_count"],view["neither_count"]))==view["planned_task_count"]


@pytest.mark.parametrize("axis",qual.AXES)
def test_disagreement_and_indeterminacy_not_hidden(axis):
    p=plan()
    reviews=all_submissions(p)
    def first(rows):
        rows[0]["axes"][axis]["verdict"]="inapplicable"
        rows[1]["axes"][axis]["verdict"]="indeterminate"
    def second(rows):
        rows[1]["axes"][axis]["verdict"]="indeterminate"
    reviews[2]=submit(p,"s-one",first)
    reviews[3]=submit(p,"s-two",second)
    q=agree.report(p,p["sha256"],reviews)["payload"]
    assert q["applicability_axes"][axis]["disagree_count"]==1
    assert q["applicability_axes"][axis]["agree_count"]==1
    assert q["source_task_diagnostics"][0]["disagreement_dimensions"]==[axis]
    assert q["source_task_diagnostics"][1]["agreed_indeterminate_dimensions"]==[axis]
    assert q["source_tasks_with_disagreement"]==1
    assert q["source_tasks_with_agreed_indeterminate_axis"]==1


def test_noncurrent_sources_not_in_review_denominator():
    s=spec()
    s["pack"]["sources"][0]["status"]="superseded"
    p=qual.freeze(s)
    q=agree.report(p,p["sha256"],all_submissions(p))["payload"]
    assert q["deterministically_noncurrent_or_missing_pair_count"]==1
    assert q["semantic"]["planned_task_count"]==1
    assert q["source_review_roster"]["planned_label_count"]==2


def test_empty_source_task_roster_does_not_report_perfect_agreement():
    s=spec()
    s["pack"]["sources"]=[]
    s["source_metadata"]=[]
    p=qual.freeze(s)
    q=agree.report(p,p["sha256"],all_submissions(p))["payload"]
    assert q["semantic"]["planned_task_count"]==0
    assert q["semantic"]["observed_pair_agreement"] is None
    assert q["semantic"]["cohen_kappa_on_paired_tasks"] is None
    assert q["semantic"]["full_roster_agreement_logical_range"]=={"lower":None,"upper":None}
    assert q["deterministically_noncurrent_or_missing_pair_count"]==2


def test_negative_kappa_and_asymmetric_marginals():
    tasks=[0,1,2,3]
    left={0:"yes",1:"yes",2:"no",3:"no"}
    right={0:"no",1:"no",2:"yes",3:"yes"}
    q=agree._matrix(tasks,left,right,("yes","no"))
    assert fraction(q["cohen_kappa_on_paired_tasks"])==-1
    assert fraction(q["observed_pair_agreement"])==0
    right[0]="yes"
    q=agree._matrix(tasks,left,right,("yes","no"))
    assert fraction(q["cohen_kappa_on_paired_tasks"])==Fraction(-1,2)
    assert fraction(q["observed_pair_agreement"])==Fraction(1,4)


def test_exhaustive_small_roster_completion_bounds():
    labels=("A","B")
    states=(None,*labels)
    tasks=list(range(3))
    for raw in product(states,repeat=6):
        a,b=raw[:3],raw[3:]
        left={i:x for i,x in enumerate(a) if x is not None}
        right={i:x for i,x in enumerate(b) if x is not None}
        q=agree._matrix(tasks,left,right,labels)
        completions=[]
        for x in product(*[(v,) if v is not None else labels for v in a]):
            for y in product(*[(v,) if v is not None else labels for v in b]):
                completions.append(Fraction(sum(i==j for i,j in zip(x,y)),3))
        bounds=q["full_roster_agreement_logical_range"]
        assert fraction(bounds["lower"])==min(completions)
        assert fraction(bounds["upper"])==max(completions)
        assert sum(row["count"] for row in q["paired_confusion_matrix"])==q["paired_task_count"]


def test_resealed_report_cannot_add_clinical_authority():
    p=plan()
    reviews=all_submissions(p)
    receipt=agree.report(p,p["sha256"],reviews)
    payload=copy.deepcopy(receipt["payload"])
    payload["clinical_reference_qualified"]=True
    forged=qual.seal(agree.SCHEMA,payload)
    with pytest.raises(ValueError,match="does not replay"):
        agree.verify(p,p["sha256"],reviews,forged,forged["sha256"])
