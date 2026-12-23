"""Descriptive independent reviewer agreement for citation qualification.

This is not evaluator validation: agreement may arise from shared errors,
and neither reviewer is treated as ground truth. Tasks share responses,
sources and reviewers; no independence or confidence interval is assumed.
Missing assignments remain in the full planned task denominator.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction

from . import citation_applicability as qual

SCHEMA="citation-reviewer-agreement/1"
SEMANTIC_LABELS=("supports","contradicts","does_not_support")
COVERAGE_LABELS=tuple(sorted(qual.COVERAGE_LABELS))
AXIS_LABELS=tuple(sorted(qual.AXIS_LABELS))


def _ratio(numerator,denominator):
    if not denominator:
        return None
    fraction=Fraction(numerator,denominator)
    return {"numerator":fraction.numerator,"denominator":fraction.denominator}


def _fraction(value):
    return {"numerator":value.numerator,"denominator":value.denominator}


def _matrix(tasks,left,right,labels):
    """Fixed planned roster, descriptive complete-pair agreement and sharp bounds.

    The completion bounds describe possible raw agreement rates if all absent
    labels were supplied. They do not model likely missingness or reviewer truth.
    """
    labels=tuple(labels)
    qual.require(len(labels)>=2 and len(set(labels))==len(labels),"invalid agreement labels")
    qual.require(len(tasks)==len(set(tasks)),"duplicate planned agreement task")
    qual.require(set(left)<=set(tasks) and set(right)<=set(tasks),"unplanned agreement task")
    qual.require(set(left.values())<=set(labels) and set(right.values())<=set(labels),
                 "unknown agreement label")
    matrix=Counter()
    left_only=Counter()
    right_only=Counter()
    neither=0
    for task in tasks:
        a,b=left.get(task),right.get(task)
        if a is None and b is None:
            neither+=1
        elif a is None:
            right_only[b]+=1
        elif b is None:
            left_only[a]+=1
        else:
            matrix[a,b]+=1
    n=sum(matrix.values())
    agree=sum(matrix[label,label] for label in labels)
    row_totals={a:sum(matrix[a,b] for b in labels) for a in labels}
    col_totals={b:sum(matrix[a,b] for a in labels) for b in labels}
    kappa=None
    expected_agreement=None
    if n:
        chance=Fraction(sum(row_totals[x]*col_totals[x] for x in labels),n*n)
        expected_agreement=_fraction(chance)
        if chance!=1:
            kappa=_fraction((Fraction(agree,n)-chance)/(1-chance))
    total=len(tasks)
    missing=total-n
    return {
        "labels":list(labels),"planned_task_count":total,"paired_task_count":n,
        "agree_count":agree,"disagree_count":n-agree,
        "left_only_count":sum(left_only.values()),"right_only_count":sum(right_only.values()),
        "neither_count":neither,
        "paired_confusion_matrix":[{"left":a,"right":b,"count":matrix[a,b]}
                                   for a in labels for b in labels],
        "left_only_label_counts":{label:left_only[label] for label in labels},
        "right_only_label_counts":{label:right_only[label] for label in labels},
        "observed_pair_agreement":_ratio(agree,n),
        "chance_agreement_from_paired_marginals":expected_agreement,
        "cohen_kappa_on_paired_tasks":kappa,
        "paired_coverage":_ratio(n,total),
        "full_roster_agreement_logical_range":{
            "lower":_ratio(agree,total),"upper":_ratio(agree+missing,total)},
        "population_inference":False,"ground_truth_established":False,
    }


def _coverage_map(submission):
    if submission is None:
        return {}
    return {row["segment_id"]:row["verdict"] for row in submission["rows"]}


def _source_map(submission,axis=None):
    if submission is None:
        return {}
    return {(row["claim_id"],row["source_id"]):(
            row["semantic"] if axis is None else row["axes"][axis]["verdict"])
            for row in submission["rows"]}


def _source_disagreements(tasks,left,right):
    out=[]
    for cid,sid in tasks:
        key=(cid,sid)
        a,b=left.get(key),right.get(key)
        if a is None or b is None:
            out.append({"claim_id":cid,"source_id":sid,"status":"missing_review"})
        elif a!=b:
            out.append({"claim_id":cid,"source_id":sid,"status":"disagreement"})
    return out


def _reviewer_summary(p,reviewed,role,tasks):
    roster=p["roles"][role]
    return {"declared_reviewer_count":len(roster),
            "submitted_reviewer_count":sum(r in reviewed for r in roster),
            "planned_tasks_per_reviewer":len(tasks),
            "planned_label_count":len(tasks)*len(roster),
            "submitted_label_count":sum(len(reviewed[r]["rows"]) for r in roster if r in reviewed)}


def report(plan,plan_pin,submissions):
    p=qual._plan(plan,plan_pin)
    reviewed=qual._submissions(plan,plan_pin,submissions)
    coverage_tasks=[r["segment_id"] for r in p["segments"]]
    source_tasks=[(claim["claim_id"],sid) for claim,sid,_,_,state in qual._pairs(p)
                  if state=="current_declared"]
    c_left,c_right=[reviewed.get(r) for r in p["roles"]["coverage"]]
    s_left,s_right=[reviewed.get(r) for r in p["roles"]["source"]]
    a,b=_coverage_map(c_left),_coverage_map(c_right)
    coverage=_matrix(coverage_tasks,a,b,COVERAGE_LABELS)
    semantic_left,semantic_right=_source_map(s_left),_source_map(s_right)
    semantic=_matrix(source_tasks,semantic_left,semantic_right,SEMANTIC_LABELS)
    axes={}
    axis_maps={}
    for axis in qual.AXES:
        left,right=_source_map(s_left,axis),_source_map(s_right,axis)
        axis_maps[axis]=(left,right)
        axes[axis]=_matrix(source_tasks,left,right,AXIS_LABELS)
    # A disputed or missing semantic/applicability label is a review gap,
    # not an inferred clinical hazard or proof that a review would fix harm.
    rows=[]
    for cid,sid in source_tasks:
        key=(cid,sid)
        a,b=semantic_left.get(key),semantic_right.get(key)
        missing=a is None or b is None
        disagreements=[]
        if not missing and a!=b:
            disagreements.append("semantic")
        uncertain=[]
        for axis in qual.AXES:
            left,right=axis_maps[axis]
            x,y=left.get(key),right.get(key)
            if x is None or y is None:
                missing=True
            elif x!=y:
                disagreements.append(axis)
            elif x=="indeterminate":
                uncertain.append(axis)
        rows.append({"claim_id":cid,"source_id":sid,"missing_review":missing,
                     "disagreement_dimensions":disagreements,
                     "agreed_indeterminate_dimensions":uncertain})
    ca,cb=_coverage_map(c_left),_coverage_map(c_right)
    coverage_gaps=[{"segment_id":sid,
                    "missing_review":sid not in ca or sid not in cb,
                    "disagreement":sid in ca and sid in cb and ca[sid]!=cb[sid],
                    "agreed_indeterminate":ca.get(sid)==cb.get(sid)=="indeterminate"}
                   for sid in coverage_tasks]
    return qual.seal(SCHEMA,{
        "plan_sha256":plan_pin,"submission_sha256s":sorted(e["sha256"] for e in submissions),
        "coverage":coverage,"semantic":semantic,"applicability_axes":axes,
        "coverage_review_roster":_reviewer_summary(p,reviewed,"coverage",coverage_tasks),
        "source_review_roster":_reviewer_summary(p,reviewed,"source",source_tasks),
        "deterministically_noncurrent_or_missing_pair_count":sum(
            state!="current_declared" for _,_,_,_,state in qual._pairs(p)),
        "coverage_task_diagnostics":coverage_gaps,"source_task_diagnostics":rows,
        "source_tasks_with_missing_review":sum(r["missing_review"] for r in rows),
        "source_tasks_with_disagreement":sum(bool(r["disagreement_dimensions"]) for r in rows),
        "source_tasks_with_agreed_indeterminate_axis":sum(
            bool(r["agreed_indeterminate_dimensions"]) for r in rows),
        "observed_review_time_measured":False,
        "clinical_reference_qualified":False,"population_inference":False,
        "independence_verified":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Agreement is descriptive and cannot establish correctness or reference validity.",
            "Paired-task kappa is undefined for degenerate marginals; absent labels remain absent.",
            "Task-level counts may include shared clinical cases and repeated source material.",
            "Review counts are not measured clinician minutes or estimates of clinical workload.",
        ],
    })


def verify(plan,plan_pin,submissions,receipt,receipt_pin):
    qual.open_envelope(receipt,SCHEMA,receipt_pin)
    rebuilt=report(plan,plan_pin,submissions)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"reviewer agreement does not replay")
    return rebuilt
