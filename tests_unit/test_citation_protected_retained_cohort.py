"""Protected retained cohort tests reuse native separation fixtures."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cohort as cohort
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_research_separation as separation
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_protected_policy_cohort import fixture as original_fixture
from tests_unit.test_citation_evaluator_cohort_retained import spec,attempt_set


def setup(*,collision=False,missing_attestation=False):
    old=original_fixture(collision=collision,missing_attestation=missing_attestation)
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp=old[:10]
    rd=retained.freeze(cd,cp,ed,ep,spec())
    rp=rd["sha256"]
    design=protected.freeze(cd,cp,split,sp,ed,ep,pd,pp,rd,rp)
    common=(*old[:10],rd,rp,design,design["sha256"])
    refs=[row for row in old[10] if row["unit_id"]=="three"]
    plans=[{k:row[k] for k in ("unit_id","arm_id","plan")} for row in refs]
    attempt_common=(cd,cp,inv,ip,ed,ep,rd,rp)
    attempts=[attempt_set(attempt_common,p,omit=(0,)) for p in plans]
    audit=old[12:]
    return common,plans,attempts,refs,audit


def lock(common,plans,attempts):
    receipt=protected.lock(*common,plans,attempts)
    assert protected.verify_lock(*common,plans,attempts,receipt,receipt["sha256"])==receipt
    return receipt


def run(common,plans,attempts,receipt,evidence,audit):
    args=(*common,plans,attempts,receipt,receipt["sha256"],evidence,*audit)
    result=protected.report(*args)
    assert protected.verify(*args,result,result["sha256"])==result
    return result["payload"]


def partition(result,name):
    return next(row for row in result["by_partition"] if row["partition"]==name)


def test_protected_lock_excludes_development_and_retains_failed_cell():
    common,plans,attempts,refs,audit=setup()
    receipt=lock(common,plans,attempts)
    q=receipt["payload"]
    assert q["protected_planned_cell_count"]==2
    assert q["nonprotected_cells_excluded"]=={"development":4}
    assert {row["unit_id"] for row in q["cells"]}=={"three"}
    assert q["by_partition"]==[
        {"partition":"external","response_plan_status_counts":{
            "response_unavailable":0,"response_plan_not_supplied":0,"response_plan_replayed":0}},
        {"partition":"qualification","response_plan_status_counts":{
            "response_unavailable":1,"response_plan_not_supplied":0,"response_plan_replayed":1}},
    ]
    assert not q["reference_labels_consumed"]
    assert not q["output_frozen_before_reference_access_verified"]
    assert not q["provider_training_contamination_excluded"]


def test_protected_report_can_attach_reference_later():
    common,plans,attempts,refs,audit=setup()
    receipt=lock(common,plans,attempts)
    empty=run(common,plans,attempts,receipt,[],audit)
    full=run(common,plans,attempts,receipt,refs,audit)
    assert full["declared_split_metadata_checks_clear"]
    assert full["pre_reference_artifact_lock_sha256"]==empty["pre_reference_artifact_lock_sha256"]
    v=partition(full,"qualification")
    assert v["overall"]["reference_status_counts"]=={
        "task_roster_unknown":1,"reference_not_supplied":0,
        "reference_partial":0,"reference_full_roster":1}
    assert partition(empty,"qualification")["overall"]["reference_status_counts"]["reference_not_supplied"]==1
    assert v["overall"]["planned_task_counts_on_known_rosters"]=={"coverage":3,"source":2}
    assert partition(full,"external")["overall"]["planned_response_count"]==0
    assert not full["qualification_and_external_pooled"]
    assert not full["clinical_validation"]
    assert not full["deployment_authorized"]
    for row in v["overall"]["artifact_inventory_by_evaluator"]:
        assert row["missing_attempt_tasks"]==(1 if row["evaluator_id"]=="one" else 0)


@pytest.mark.parametrize("kwargs",[{"collision":True},{"missing_attestation":True}])
def test_bad_separation_remains_diagnostic(kwargs):
    common,plans,attempts,refs,audit=setup(**kwargs)
    result=run(common,plans,attempts,lock(common,plans,attempts),refs,audit)
    assert not result["declared_split_metadata_checks_clear"]
    assert result["diagnostic_only_due_to_detected_or_unknown_split_metadata"]
    assert result["protected_planned_cell_count"]==2
    assert not result["clinical_validation"]


@pytest.mark.parametrize("which",["plans","attempts","reference"])
def test_nonprotected_artifact_refused_before_replay(which):
    common,plans,attempts,refs,audit=setup()
    if which=="plans":
        plans.append({"unit_id":"one","arm_id":"a","plan":None})
        with pytest.raises(ValueError,match="nonprotected or unknown"):
            lock(common,plans,attempts)
    elif which=="attempts":
        attempts.append({"unit_id":"one","arm_id":"a","evaluators":None})
        with pytest.raises(ValueError,match="nonprotected or unknown"):
            lock(common,plans,attempts)
    else:
        receipt=lock(common,plans,attempts)
        refs.append({"unit_id":"one","arm_id":"a"})
        with pytest.raises(ValueError,match="nonprotected or unknown"):
            run(common,plans,attempts,receipt,refs,audit)


def test_original_policy_protocol_must_match():
    common,plans,attempts,refs,audit=setup()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,_,_=common
    changed=copy.deepcopy(rd["payload"]["spec"])
    # Change only a declared policy basis/protocol digest, preserving a
    # syntactically valid policy candidate roster.
    changed["policy_spec"]["protocol_sha256"]=d("different protocol")
    rd=retained.freeze(cd,cp,ed,ep,changed)
    with pytest.raises(ValueError,match="differs from protected policy"):
        protected.freeze(cd,cp,split,sp,ed,ep,pd,pp,rd,rd["sha256"])


def test_child_design_only_protected_and_exact():
    common,plans,attempts,refs,audit=setup()
    p=plans[0]["plan"]
    result=protected.child_design(*common,"three","a",p)
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,_,_=common
    assert result==retained.child_design(cd,cp,inv,ip,ed,ep,rd,rp,"three","a",p)
    with pytest.raises(ValueError,match="nonprotected"):
        protected.child_design(*common,"one","a",p)


def test_unavailable_protected_plan_cannot_receive_attempts():
    common,plans,attempts,refs,audit=setup()
    attempts[0]["arm_id"]="b"
    with pytest.raises(ValueError,match="no retained response plan"):
        lock(common,plans,attempts)


def test_reference_cannot_introduce_a_plan_after_lock():
    common,plans,attempts,refs,audit=setup()
    receipt=lock(common,[],[])
    with pytest.raises(ValueError,match="no pre-reference retained plan"):
        run(common,[],[],receipt,refs,audit)


def test_audit_pin_mismatch_refused():
    common,plans,attempts,refs,audit=setup()
    receipt=lock(common,plans,attempts)
    changed=list(audit)
    changed[-1]=d("wrong audit")
    with pytest.raises(ValueError):
        run(common,plans,attempts,receipt,refs,changed)


def test_resealed_protected_lock_and_report_refused():
    common,plans,attempts,refs,audit=setup()
    receipt=lock(common,plans,attempts)
    p=copy.deepcopy(receipt["payload"])
    p["reference_labels_consumed"]=True
    changed=qual.seal(protected.STAGE,p)
    with pytest.raises(ValueError,match="lock does not replay"):
        protected.verify_lock(*common,plans,attempts,changed,changed["sha256"])
    args=(*common,plans,attempts,receipt,receipt["sha256"],refs,*audit)
    result=protected.report(*args)
    p=copy.deepcopy(result["payload"])
    p["clinical_validation"]=True
    changed=qual.seal(protected.REPORT,p)
    with pytest.raises(ValueError,match="report does not replay"):
        protected.verify(*args,changed,changed["sha256"])
