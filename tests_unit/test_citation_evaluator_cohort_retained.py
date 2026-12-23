"""Reference-free cohort lock and later reference analysis."""
import copy
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cohort as cohort
from caeval import citation_evaluator_cohort as original
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_artifacts as artifacts
from caeval import citation_evaluator_batches as batch
from caeval import citation_evaluator_cohort_retained as retained
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_applicability_cohort import fixture as cohort_fixture
from tests_unit.test_citation_evaluator_comparison import design as evaluator_design
from tests_unit.test_citation_screening_policy import spec as policy_spec


def formats():
    return [
        {"evaluator_id":"one","mode":"batched","max_tasks":1,"max_bytes":4096,
         "presentation_basis_sha256":d("batched format")},
        {"evaluator_id":"two","mode":"full","max_tasks":None,"max_bytes":None,
         "presentation_basis_sha256":d("full format")},
    ]


def spec():
    return {"protocol_sha256":d("retained protocol"),"presentation":formats(),
            "policy_spec":policy_spec(),"research_only":True}


def setup():
    cd,inventory,evidence=cohort_fixture()
    ed=original.freeze(cd,cd["sha256"],evaluator_design(evidence[0]["plan"])["payload"]["spec"])
    rd=retained.freeze(cd,cd["sha256"],ed,ed["sha256"],spec())
    common=(cd,cd["sha256"],inventory,inventory["sha256"],ed,ed["sha256"],rd,rd["sha256"])
    plans=[{k:row[k] for k in ("unit_id","arm_id","plan")} for row in evidence]
    return common,plans,evidence


def raw_attempt(task,pin,prediction):
    if prediction=="timeout":
        raw=None
    elif prediction=="malformed":
        raw="not JSON"
    else:
        raw=json.dumps({"schema":artifacts.OUTPUT_SCHEMA,"packet_sha256":pin,
                        "task":task,"prediction":prediction})
    return {"task":task,"attempt_status":"returned" if raw is not None else "unavailable",
            "raw_response":raw,"failure_reason":"timeout" if raw is None else None,
            "execution_basis_sha256":d(str(task))}


def attempt_set(common,proof,*,omit=(),max_tasks=1,malformed=False,only=None):
    p=proof["plan"]
    child=retained.child_design(*common,proof["unit_id"],proof["arm_id"],p)
    cd=child["comparison"]
    args=(p,p["sha256"],cd,cd["sha256"])
    manifest=batch.freeze(*args,"one",max_tasks,4096)
    batch_rows=[]
    for row in manifest["payload"]["batches"]:
        index=row["batch_index"]
        if index in omit:
            continue
        physical=batch.packet(*args,manifest,manifest["sha256"],index)
        tasks=[item["task"] for item in physical["payload"]["tasks"]]
        batch_rows.append({"batch_index":index,"batch_packet_sha256":physical["sha256"],
                           "attempts":[raw_attempt(t,physical["sha256"],
                                                   "malformed" if malformed else "clear") for t in tasks]})
    packet=ev.evaluator_packet(*args,"two")
    full={"evaluator_id":"two","packet_sha256":packet["sha256"],
          "attempts":[raw_attempt(t,packet["sha256"],"flag") for t in packet["payload"]["tasks"]]}
    batched={"evaluator_id":"one","manifest":manifest,"manifest_sha256":manifest["sha256"],
             "batch_attempts":batch_rows}
    rows=[batched,full]
    if only is not None:
        rows=[row for row in rows if row["evaluator_id"]==only]
    return {"unit_id":proof["unit_id"],"arm_id":proof["arm_id"],"evaluators":rows}


def run_lock(common,plans,attempts):
    lock=retained.lock(*common,plans,attempts)
    assert retained.verify_lock(*common,plans,attempts,lock,lock["sha256"])==lock
    return lock


def run_report(common,plans,attempts,lock,evidence):
    args=(*common,plans,attempts,lock,lock["sha256"],evidence)
    receipt=retained.report(*args)
    assert retained.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def model(view,ident,domain):
    return next(row for row in view["evaluator_results_on_known_task_rosters"]
                if row["evaluator_id"]==ident)["domains"][domain]


def inventory(view,ident):
    return next(row for row in view["artifact_inventory_by_evaluator"] if row["evaluator_id"]==ident)


def test_reference_free_lock_preserves_every_original_cell():
    common,plans,evidence=setup()
    attempts=[attempt_set(common,plans[0],omit=(0,))]
    lock=run_lock(common,plans,attempts)
    p=lock["payload"]
    assert p["planned_cell_count"]==6
    assert p["response_plan_status_counts"]=={
        "response_unavailable":1,"response_plan_not_supplied":0,"response_plan_replayed":5}
    assert p["planned_task_counts_on_retained_plans"]=={"coverage":15,"source":10}
    assert not p["reference_labels_consumed"]
    assert not p["output_frozen_before_reference_access_verified"]
    assert b"Synthetic action" not in qual.canonical(lock)
    assert b'"raw_response":' not in qual.canonical(lock)
    first=p["cells"][0]
    assert first["evaluators"][0]["attempt_inventory_status"]=="partial_batch"
    assert first["evaluators"][0]["missing_attempt_task_count"]==1
    assert first["evaluators"][1]["attempt_inventory_status"]=="complete"
    unavailable=next(row for row in p["cells"] if row["status"]=="response_unavailable")
    assert unavailable["planned_task_counts"] is None
    assert unavailable["evaluators"] is None


def test_known_roster_without_reference_does_not_disappear():
    common,plans,evidence=setup()
    attempts=[attempt_set(common,plans[0],omit=(0,))]
    lock=run_lock(common,plans,attempts)
    result=run_report(common,plans,attempts,lock,[])
    view=result["overall"]
    assert view["reference_status_counts"]=={
        "task_roster_unknown":1,"reference_not_supplied":5,
        "reference_partial":0,"reference_full_roster":0}
    assert view["planned_task_counts_on_known_rosters"]=={"coverage":15,"source":10}
    assert model(view,"one","source")["unknown_reference_count"]==10
    assert model(view,"one","source")["known_nonadverse_count"]==0
    assert model(view,"one","source")["prediction_counts"]["clear"]==2
    assert model(view,"two","source")["prediction_counts"]["flag"]==2
    assert inventory(view,"one")["partial_batch_inventories"]==1
    assert inventory(view,"one")["missing_inventories"]==4
    assert inventory(view,"one")["missing_attempt_tasks"]==21
    assert inventory(view,"two")["missing_attempt_tasks"]==20
    assert not result["output_frozen_before_reference_access_verified"]
    assert not result["clinical_validation"]
    assert not result["deployment_authorized"]


def test_later_reference_attachment_keeps_identical_locked_predictions():
    common,plans,evidence=setup()
    attempts=[attempt_set(common,p) for p in plans]
    lock=run_lock(common,plans,attempts)
    empty=run_report(common,plans,attempts,lock,[])
    full=run_report(common,plans,attempts,lock,evidence)
    assert full["pre_reference_artifact_lock_sha256"]==empty["pre_reference_artifact_lock_sha256"]
    assert full["overall"]["reference_status_counts"]["reference_full_roster"]==5
    for ident in ("one","two"):
        for domain in ev.DOMAINS:
            first=model(empty["overall"],ident,domain)
            second=model(full["overall"],ident,domain)
            assert first["prediction_counts"]==second["prediction_counts"]
            assert first["planned_task_count"]==second["planned_task_count"]
            assert second["unknown_reference_count"]==0


def test_partial_reference_is_distinct_from_missing_reference():
    common,plans,evidence=setup()
    lock=run_lock(common,plans,[])
    proof=evidence[0]
    proof["submissions"].pop()
    report=qual.report(proof["plan"],proof["plan"]["sha256"],proof["submissions"])
    proof.update(report=report,report_sha256=report["sha256"])
    result=run_report(common,plans,[],lock,[proof])
    counts=result["overall"]["reference_status_counts"]
    assert counts=={"task_roster_unknown":1,"reference_not_supplied":4,
                    "reference_partial":1,"reference_full_roster":0}


def test_missing_plan_is_unknown_denominator_not_missing_reference():
    common,plans,evidence=setup()
    plans.pop(0)
    lock=run_lock(common,plans,[])
    result=run_report(common,plans,[],lock,evidence[1:])
    assert result["overall"]["reference_status_counts"]["task_roster_unknown"]==2
    assert result["overall"]["planned_task_counts_on_known_rosters"]=={"coverage":12,"source":8}
    with pytest.raises(ValueError,match="no pre-reference retained plan"):
        run_report(common,plans,[],lock,evidence)


def test_retained_attempts_do_not_implicitly_introduce_plan():
    common,plans,evidence=setup()
    attempt=attempt_set(common,plans[0])
    with pytest.raises(ValueError,match="no retained response plan"):
        run_lock(common,plans[1:],[attempt])


@pytest.mark.parametrize("change",["duplicate","unexpected","unavailable","wrong_plan"])
def test_invalid_plan_inventory_refused(change):
    common,plans,_=setup()
    if change=="duplicate":
        plans.append(copy.deepcopy(plans[0]))
    elif change=="unexpected":
        plans[0]["unit_id"]="unknown"
    elif change=="unavailable":
        plans[0].update(unit_id="three",arm_id="b")
    else:
        plans[0]["plan"]=plans[1]["plan"]
    with pytest.raises(ValueError):
        run_lock(common,plans,[])


def test_alternate_manifest_cannot_enter_pre_reference_lock():
    common,plans,_=setup()
    attempt=attempt_set(common,plans[0],max_tasks=2)
    with pytest.raises(ValueError,match="manifest differs from locked"):
        run_lock(common,plans,[attempt])


def test_raw_attempt_edit_cannot_replay_original_lock():
    common,plans,evidence=setup()
    attempts=[attempt_set(common,plans[0])]
    lock=run_lock(common,plans,attempts)
    attempts[0]["evaluators"][1]["attempts"][0]["raw_response"]+=" "
    with pytest.raises(ValueError,match="lock does not replay"):
        retained.verify_lock(*common,plans,attempts,lock,lock["sha256"])
    with pytest.raises(ValueError,match="lock does not replay"):
        run_report(common,plans,attempts,lock,evidence)


def test_adding_attempt_inventory_after_lock_requires_new_commitment():
    common,plans,evidence=setup()
    lock=run_lock(common,plans,[])
    attempts=[attempt_set(common,plans[0])]
    with pytest.raises(ValueError,match="lock does not replay"):
        run_report(common,plans,attempts,lock,evidence)


def test_failed_and_malformed_returned_attempts_remain_distinct():
    common,plans,evidence=setup()
    attempt=attempt_set(common,plans[0],malformed=True)
    full=attempt["evaluators"][1]
    full["attempts"][0]=raw_attempt(full["attempts"][0]["task"],full["packet_sha256"],"timeout")
    lock=run_lock(common,plans,[attempt])
    result=run_report(common,plans,[attempt],lock,evidence)
    one=inventory(result["overall"],"one")
    two=inventory(result["overall"],"two")
    assert one["retained_parse_state_counts"]["invalid_json"]==5
    assert two["retained_parse_state_counts"]["unavailable"]==1
    assert one["complete_inventories"]==two["complete_inventories"]==1
    assert one["missing_attempt_tasks"]==two["missing_attempt_tasks"]==20


def test_inventory_order_is_reproducible():
    common,plans,evidence=setup()
    attempts=[attempt_set(common,p) for p in plans[:2]]
    lock=run_lock(common,plans,attempts)
    first=run_report(common,plans,attempts,lock,evidence)
    plans.reverse()
    attempts.reverse()
    evidence.reverse()
    for cell in attempts:
        cell["evaluators"].reverse()
        for row in cell["evaluators"]:
            if "batch_attempts" in row:
                row["batch_attempts"].reverse()
            else:
                row["attempts"].reverse()
    assert run_lock(common,plans,attempts)==lock
    assert run_report(common,plans,attempts,lock,evidence)==first


def test_all_missing_plans_do_not_create_task_denominator():
    common,_,_=setup()
    lock=run_lock(common,[],[])
    result=run_report(common,[],[],lock,[])
    assert result["overall"]["reference_status_counts"]["task_roster_unknown"]==6
    assert result["overall"]["planned_task_counts_on_known_rosters"]=={"coverage":0,"source":0}
    assert model(result["overall"],"one","source")["known_reference_metrics"]["flag_sensitivity_all_adverse"] is None


def test_tampered_lock_and_report_authority_refused():
    common,plans,evidence=setup()
    lock=run_lock(common,plans,[])
    value=copy.deepcopy(lock["payload"])
    value["output_frozen_before_reference_access_verified"]=True
    changed=qual.seal(retained.STAGE,value)
    with pytest.raises(ValueError,match="lock does not replay"):
        retained.verify_lock(*common,plans,[],changed,changed["sha256"])
    receipt=retained.report(*common,plans,[],lock,lock["sha256"],evidence)
    value=copy.deepcopy(receipt["payload"])
    value["clinical_validation"]=True
    changed=qual.seal(retained.REPORT,value)
    with pytest.raises(ValueError,match="report does not replay"):
        retained.verify(*common,plans,[],lock,lock["sha256"],evidence,changed,changed["sha256"])


def test_exact_plan_budget_enforced(monkeypatch):
    common,plans,_=setup()
    monkeypatch.setattr(retained,"MAX_PLAN_BYTES",1)
    cd,cp,inv,ip,ed,ep,_,_=common
    rd=retained.freeze(cd,cp,ed,ep,spec())
    with pytest.raises(ValueError,match="plan byte budget"):
        run_lock((cd,cp,inv,ip,ed,ep,rd,rd["sha256"]),plans,[])
