"""Protected policy cohorts exclude development and preserve missing responses."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_cohort as evaluator_cohort
from caeval import citation_research_separation as separation
from caeval import citation_protected_policy_cohort as study
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_applicability_cohort import fixture as cohort_fixture
from tests_unit.test_citation_evaluator_comparison import design as evaluator_design, output
from tests_unit.test_citation_research_separation import fixture as split_fixture, attest, CUTOFF
from tests_unit.test_citation_screening_policy import spec as policy_spec


def fixture(*, collision=False, missing_attestation=False):
    cohort,inventory,evidence=cohort_fixture()
    split_cohort,split_spec,access=split_fixture()
    assert split_cohort==cohort
    if collision:
        split_spec["units"][2]["lineage"]["patient"]["commitments"]=list(
            split_spec["units"][0]["lineage"]["patient"]["commitments"])
    split=separation.freeze(cohort,cohort["sha256"],split_spec)
    attestations=attest(split_spec,access)
    if missing_attestation:
        attestations.pop()
    audit=separation.report(cohort,cohort["sha256"],split,split["sha256"],
                            access,attestations,CUTOFF)
    spec=evaluator_design(evidence[0]["plan"])["payload"]["spec"]
    evaluators=evaluator_cohort.freeze(cohort,cohort["sha256"],spec)
    design=study.freeze(cohort,cohort["sha256"],split,split["sha256"],
                        evaluators,evaluators["sha256"],policy_spec())
    proof=next(row for row in evidence if row["unit_id"]=="three" and row["arm_id"]=="a")
    plan=proof["plan"]
    child=study.child_design(cohort,cohort["sha256"],split,split["sha256"],
                              evaluators,evaluators["sha256"],design,design["sha256"],
                              inventory,inventory["sha256"],"three","a",plan)
    outputs=[{"unit_id":"three","arm_id":"a",
              "outputs":[output(plan,child["comparison"],"one")]}]
    return (cohort,cohort["sha256"],inventory,inventory["sha256"],split,split["sha256"],
            evaluators,evaluators["sha256"],design,design["sha256"],evidence,outputs,
            access,attestations,CUTOFF,audit,audit["sha256"])


def run(args):
    receipt=study.report(*args)
    assert study.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def view(report,partition,arm):
    return next(row for row in report["by_partition_and_target_arm"]
                if row["partition"]==partition and row["arm_id"]==arm)


def test_protected_only_metrics_and_unknown_task_denominator():
    q=run(fixture())
    assert q["declared_split_metadata_checks_clear"]
    assert q["nonprotected_response_cells_excluded"]=={"development":4}
    assert q["protected_planned_response_cell_count"]==2
    assert q["protected_replayed_response_cell_count"]==1
    assert q["protected_unknown_task_roster_response_cell_count"]==1
    assert {row["unit_id"] for row in q["children"]}=={"three"}
    a=view(q,"qualification","a")
    b=view(q,"qualification","b")
    assert a["replayed_response_cell_count"]==1
    assert b["unknown_task_roster_response_cell_count"]==1
    assert view(q,"external","a")["planned_response_cell_count"]==0
    policies={row["policy_id"]:row["domains"]["source"]
              for row in a["policy_results_on_replayable_responses_only"]}
    assert policies["all"]["route_counts"]["review"]==2
    assert policies["single"]["route_counts"]["no_review"]==2
    assert policies["any"]["route_counts"]["review"]==2
    for row in b["policy_results_on_replayable_responses_only"]:
        assert row["domains"]["source"]["planned_task_count"]==0
        assert row["domains"]["source"]["review_task_fraction"] is None
    for field in ("policy_selected","actual_review_effectiveness_measured",
                  "actual_clinician_time_measured","provider_training_contamination_excluded",
                  "reviewer_blinding_verified","population_inference","clinical_validation",
                  "decision_grade","deployment_authorized"):
        assert not q[field]


@pytest.mark.parametrize("kwargs",[{"collision":True},{"missing_attestation":True}])
def test_bad_split_is_diagnostic_not_qualification(kwargs):
    q=run(fixture(**kwargs))
    assert not q["declared_split_metadata_checks_clear"]
    assert q["diagnostic_only_due_to_detected_or_unknown_split_metadata"]
    assert not q["clinical_validation"]
    assert q["protected_planned_response_cell_count"]==2


def test_nonprotected_output_rejected():
    args=list(fixture())
    args[11].append({"unit_id":"one","arm_id":"a","outputs":[]})
    with pytest.raises(ValueError,match="nonprotected outputs"):
        run(args)


def test_output_without_child_proof_rejected():
    args=list(fixture())
    args[10]=[row for row in args[10] if not (row["unit_id"]=="three" and row["arm_id"]=="a")]
    with pytest.raises(ValueError,match="no replayable child"):
        run(args)


def test_missing_child_proof_without_output_retains_unknown_roster():
    args=list(fixture())
    args[10]=[]
    args[11]=[]
    q=run(args)
    assert q["protected_unknown_task_roster_response_cell_count"]==2
    assert q["protected_replayed_response_cell_count"]==0


def test_child_design_refuses_development_cell():
    args=fixture()
    cohort,cohort_pin,inventory,inventory_pin,split,split_pin,evaluators,evaluator_pin,design,design_pin=args[:10]
    proof=next(row for row in args[10] if row["unit_id"]=="one" and row["arm_id"]=="a")
    with pytest.raises(ValueError,match="not in a protected partition"):
        study.child_design(cohort,cohort_pin,split,split_pin,evaluators,evaluator_pin,
                           design,design_pin,inventory,inventory_pin,"one","a",proof["plan"])


def test_separation_receipt_must_replay():
    args=list(fixture())
    payload=copy.deepcopy(args[15]["payload"])
    payload["declared_metadata_checks_clear"]=False
    args[15]=qual.seal(separation.REPORT,payload)
    args[16]=args[15]["sha256"]
    with pytest.raises(ValueError,match="does not replay"):
        run(args)


def test_resealed_report_cannot_add_clinical_authority():
    args=fixture()
    r=study.report(*args)
    payload=copy.deepcopy(r["payload"])
    payload["clinical_validation"]=True
    changed=qual.seal(study.REPORT,payload)
    with pytest.raises(ValueError):
        study.verify(*args,changed,changed["sha256"])
