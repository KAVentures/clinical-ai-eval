"""Cross-workflow parity and resource-boundary regression tests."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_artifacts as artifacts
from caeval import citation_evaluator_batches as batch
from caeval import citation_evaluator_cohort as original
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_policy_cohort as original_protected
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_evaluator_cohort_retained import (
    setup, spec, attempt_set, run_lock, run_report,
)
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup
from tests_unit.test_citation_protected_retained_cohort import lock as protected_lock, run as protected_run


def decode(common, proof, rows):
    """Independently use original decoder interfaces rather than the new lock."""
    p=proof["plan"]
    child=retained.child_design(*common,proof["unit_id"],proof["arm_id"],p)
    comparison=child["comparison"]
    args=(p,p["sha256"],comparison,comparison["sha256"])
    outputs=[]
    for row in rows["evaluators"]:
        if "manifest" in row:
            result=batch.replay(*args,row["manifest"],row["manifest_sha256"],row["batch_attempts"])
        else:
            result=artifacts.replay(*args,row["evaluator_id"],row["packet_sha256"],row["attempts"])
        output=result["output"]
        outputs.append({"output":output,"output_sha256":output["sha256"]})
    return {"unit_id":proof["unit_id"],"arm_id":proof["arm_id"],"outputs":outputs}


def test_complete_reference_join_has_original_cohort_metric_parity():
    common,plans,evidence=setup()
    attempts=[attempt_set(common,p,omit=(0,) if i%2 else ()) for i,p in enumerate(plans)]
    outputs=[decode(common,p,a) for p,a in zip(plans,attempts)]
    lock=run_lock(common,plans,attempts)
    result=run_report(common,plans,attempts,lock,evidence)
    base=original.report(*common[:6],evidence,outputs)["payload"]
    assert result["overall"]["evaluator_results_on_known_task_rosters"]==(
        base["pooled_evaluator_results_on_replayable_responses_only"])
    assert result["canonical_cohort_report_sha256"]==base["cohort_report_sha256"]
    by_arm={r["arm_id"]:r for r in result["by_arm"]}
    for row in base["by_target_arm"]:
        assert by_arm[row["arm_id"]]["evaluator_results_on_known_task_rosters"]==(
            row["evaluator_results_on_replayable_responses_only"])


def test_protected_reference_join_has_original_routing_metric_parity():
    common,plans,attempts,evidence,audit=protected_setup()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,_,_=common
    original_common=(cd,cp,inv,ip,ed,ep,rd,rp)
    outputs=[decode(original_common,p,a) for p,a in zip(plans,attempts)]
    original_result=original_protected.report(*common[:10],evidence,outputs,*audit)["payload"]
    receipt=protected_lock(common,plans,attempts)
    result=protected_run(common,plans,attempts,receipt,evidence,audit)
    partitions={r["partition"]:r for r in result["by_partition"]}
    for row in original_result["by_partition_and_target_arm"]:
        actual=next(r for r in partitions[row["partition"]]["by_arm"] if r["arm_id"]==row["arm_id"])
        assert actual["policy_results_on_known_task_rosters"]==(
            row["policy_results_on_replayable_responses_only"])


def test_retained_raw_budget_counts_all_cells_and_evaluators(monkeypatch):
    common,plans,_=setup()
    cd,cp,inv,ip,ed,ep,rd,rp=common
    attempts=[attempt_set(common,p) for p in plans[:2]]
    # Every individual raw response fits the canonical decoder; the
    # aggregate budget, rather than a per-row bound, must reject.
    used=sum(len(row["raw_response"].encode("utf-8"))
             for cell in attempts for evaluator in cell["evaluators"]
             for rows in ([x["attempts"] for x in evaluator["batch_attempts"]]
                          if "batch_attempts" in evaluator else [evaluator["attempts"]])
             for row in rows if row["raw_response"] is not None)
    monkeypatch.setattr(retained,"MAX_RAW_BYTES",used)
    rd=retained.freeze(cd,cp,ed,ep,spec())
    current=(*common[:6],rd,rd["sha256"])
    result=run_lock(current,plans,attempts)
    assert result["payload"]["retained_raw_bytes_replayed"]==used
    monkeypatch.setattr(retained,"MAX_RAW_BYTES",used-1)
    rd=retained.freeze(cd,cp,ed,ep,spec())
    with pytest.raises(ValueError,match="raw artifact budget exceeded"):
        run_lock((*common[:6],rd,rd["sha256"]),plans,attempts)


def test_pooled_task_limit_is_frozen_and_enforced(monkeypatch):
    common,plans,_=setup()
    cd,cp,inv,ip,ed,ep,rd,rp=common
    monkeypatch.setattr(original,"MAX_POOLED_TASKS_PER_DOMAIN",4)
    ed=original.freeze(cd,cp,ed["payload"]["evaluator_spec"])
    rd=retained.freeze(cd,cp,ed,ed["sha256"],spec())
    changed=(cd,cp,inv,ip,ed,ed["sha256"],rd,rd["sha256"])
    with pytest.raises(ValueError,match="pooled task limit"):
        run_lock(changed,plans,[])


@pytest.mark.parametrize("mutate",[
    lambda r:r.update(research_only=False),
    lambda r:r.update(protocol_sha256="bad"),
    lambda r:r["presentation"].pop(),
    lambda r:r["policy_spec"]["policies"].pop(0),
])
def test_design_commitment_or_policy_change_cannot_replay_original(mutate):
    common,plans,_=setup()
    cd,cp,inv,ip,ed,ep,rd,rp=common
    value=copy.deepcopy(rd["payload"])
    mutate(value["spec"])
    changed=qual.seal(retained.DESIGN,value)
    with pytest.raises(ValueError):
        retained.lock(cd,cp,inv,ip,ed,ep,changed,rp,plans,[])
