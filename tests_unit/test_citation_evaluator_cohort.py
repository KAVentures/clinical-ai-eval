"""Matched cohort evaluator replay preserves cell and task denominators."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cohort as cohort
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_cohort as study
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_applicability_cohort import fixture as cohort_fixture
from tests_unit.test_citation_evaluator_comparison import design as child_spec,output


def fixture():
    design,inventory,evidence=cohort_fixture()
    spec=child_spec(evidence[0]["plan"])["payload"]["spec"]
    frozen=study.freeze(design,design["sha256"],spec)
    outputs=[]
    for proof in evidence:
        if proof["arm_id"]!="a":
            continue
        p=proof["plan"]
        child=study.child_design(design,design["sha256"],frozen,frozen["sha256"],
                                inventory,inventory["sha256"],
                                proof["unit_id"],proof["arm_id"],p)
        outputs.append({"unit_id":proof["unit_id"],"arm_id":proof["arm_id"],
                        "outputs":[output(p,child,"one")]})
    return design,inventory,frozen,evidence,outputs


def run(design,inventory,frozen,evidence,outputs):
    args=(design,design["sha256"],inventory,inventory["sha256"],
          frozen,frozen["sha256"],evidence,outputs)
    report=study.report(*args)
    assert study.verify(*args,report,report["sha256"])==report
    return report["payload"]


def test_partial_evaluator_output_roster_and_unavailable_response():
    design,inventory,frozen,evidence,outputs=fixture()
    q=run(design,inventory,frozen,evidence,outputs)
    assert q["planned_response_cell_count"]==6
    assert q["replayed_response_cell_count"]==5
    assert q["unknown_task_roster_response_cell_count"]==1
    assert not q["all_planned_response_task_denominators_known"]
    a,b=q["by_target_arm"]
    assert a["unknown_task_roster_response_cell_count"]==0
    assert b["unknown_task_roster_response_cell_count"]==1
    first,second=q["pooled_evaluator_results_on_replayable_responses_only"]
    source=first["domains"]["source"]
    assert source["planned_task_count"]==10
    assert source["prediction_counts"]["clear"]==6
    assert source["prediction_counts"]["unavailable"]==4
    assert second["domains"]["source"]["prediction_counts"]["unavailable"]==10
    assert first["domains"]["coverage"]["planned_task_count"]==15
    assert first["domains"]["coverage"]["prediction_counts"]["clear"]==9
    assert q["declared_group_count"]==2
    for field in ("actual_input_verified","source_policy_execution_verified",
                  "output_frozen_before_reference_access_verified","reference_qualification_established",
                  "independence_verified","population_inference","clinical_validation","decision_grade",
                  "deployment_authorized"):
        assert not q[field]


def test_missing_child_proof_does_not_invent_task_count():
    design,inventory,frozen,evidence,outputs=fixture()
    proof=evidence.pop(0)
    outputs=[x for x in outputs if (x["unit_id"],x["arm_id"])!=(proof["unit_id"],proof["arm_id"])]
    q=run(design,inventory,frozen,evidence,outputs)
    assert q["planned_response_cell_count"]==6
    assert q["replayed_response_cell_count"]==4
    assert q["unknown_task_roster_response_cell_count"]==2
    assert q["pooled_evaluator_results_on_replayable_responses_only"][0][
        "domains"]["source"]["planned_task_count"]==8
    for row in q["children"]:
        if row["status"]=="child_task_roster_unknown":
            assert row["planned_task_counts"] is None
            assert row["supplied_evaluator_output_count"] is None


def test_no_child_evidence_is_not_a_zero_risk_study():
    design,inventory,frozen,_,_=fixture()
    q=run(design,inventory,frozen,[],[])
    assert q["unknown_task_roster_response_cell_count"]==6
    assert q["replayed_response_cell_count"]==0
    for evaluator in q["pooled_evaluator_results_on_replayable_responses_only"]:
        for domain in ev.DOMAINS:
            view=evaluator["domains"][domain]
            assert view["planned_task_count"]==0
            assert view["known_reference_metrics"]["flag_sensitivity_all_adverse"] is None
            assert view["all_reference_completion_ranges"]["adverse_fraction_all_tasks"]["lower"] is None


def test_evaluator_output_cannot_exist_for_missing_child_proof():
    design,inventory,frozen,evidence,outputs=fixture()
    evidence.pop(0)
    with pytest.raises(ValueError):
        run(design,inventory,frozen,evidence,outputs)


def test_wrong_child_output_bound_to_different_response_rejected():
    design,inventory,frozen,evidence,outputs=fixture()
    outputs[0]["outputs"]=outputs[1]["outputs"]
    with pytest.raises(ValueError):
        run(design,inventory,frozen,evidence,outputs)


def test_child_design_refuses_unavailable_and_wrong_arm():
    design,inventory,frozen,evidence,_=fixture()
    p=evidence[0]["plan"]
    for unit,arm in (("three","b"),("missing","a"),("one","b")):
        with pytest.raises(ValueError):
            study.child_design(design,design["sha256"],frozen,frozen["sha256"],inventory,
                               inventory["sha256"],unit,arm,p)


def test_duplicate_cell_output_rejected():
    design,inventory,frozen,evidence,outputs=fixture()
    outputs.append(copy.deepcopy(outputs[0]))
    with pytest.raises(ValueError):
        run(design,inventory,frozen,evidence,outputs)


def test_pooled_limit_fails_closed(monkeypatch):
    design,inventory,frozen,evidence,outputs=fixture()
    monkeypatch.setattr(study,"MAX_POOLED_TASKS_PER_DOMAIN",4)
    # Freeze under the changed bound; old designs cannot silently change.
    new=study.freeze(design,design["sha256"],frozen["payload"]["evaluator_spec"])
    with pytest.raises(ValueError,match="pooled task limit"):
        run(design,inventory,new,evidence,outputs)


def test_resealed_cohort_report_cannot_add_authority():
    design,inventory,frozen,evidence,outputs=fixture()
    args=(design,design["sha256"],inventory,inventory["sha256"],frozen,frozen["sha256"],
          evidence,outputs)
    report=study.report(*args)
    p=copy.deepcopy(report["payload"])
    p["clinical_validation"]=True
    forged=qual.seal(study.REPORT,p)
    with pytest.raises(ValueError):
        study.verify(*args,forged,forged["sha256"])
