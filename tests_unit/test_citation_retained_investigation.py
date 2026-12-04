"""Canonical investigation inventory acceptance and adversarial coverage."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_investigation as investigation
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set, raw_attempt
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup
from tests_unit.test_citation_retained_reference_revision import changed_evidence


def snapshot(common,evidence,scoped=False,audit=()):
    base=protected.report(*common,evidence,*audit) if scoped else retained.report(*common,evidence)
    args=(*common,evidence,*audit,base,base["sha256"])
    receipt=(investigation.protected_report if scoped else investigation.report)(*args)
    verify=investigation.verify_protected if scoped else investigation.verify
    assert verify(*args,receipt=receipt,receipt_pin=receipt["sha256"])==receipt
    return {"evidence":evidence,"base_report":base,"base_report_sha256":base["sha256"],
            "inventory":receipt,"inventory_sha256":receipt["sha256"]}


def fixture(*,missing_plan=False,malformed=False,timeout=False):
    common,plans,evidence=setup()
    if missing_plan:
        removed=plans.pop(0)
        evidence=[r for r in evidence if (r["unit_id"],r["arm_id"])!=
                  (removed["unit_id"],removed["arm_id"])]
    attempts=[attempt_set(common,plans[0],omit=() if malformed else (0,),malformed=malformed)]
    if timeout:
        row=attempts[0]["evaluators"][1]
        task=row["attempts"][0]["task"]
        row["attempts"][0]=raw_attempt(task,row["packet_sha256"],"timeout")
    lock=retained.lock(*common,plans,attempts)
    return (*common,plans,attempts,lock,lock["sha256"]),evidence


def protected_fixture(collision=False):
    common,plans,attempts,evidence,audit=protected_setup(collision=collision)
    lock=protected.lock(*common,plans,attempts)
    return (*common,plans,attempts,lock,lock["sha256"]),evidence,audit


def kind(view,name):
    return next(row for row in view["overall"]["by_kind"] if row["kind"]==name)


def findings(view,name):
    return [row for row in view["findings"] if row["kind"]==name]


def test_full_reference_inventory_counts_distinct_artifact_and_citation_gaps():
    common,evidence=fixture()
    q=snapshot(common,evidence)["inventory"]["payload"]
    assert q["overall"]["planned_response_count"]==6
    assert q["overall"]["planned_declared_group_count"]==2
    assert kind(q,"response_unavailable")["finding_count"]==1
    assert kind(q,"response_plan_not_supplied")["finding_count"]==0
    assert kind(q,"evaluator_inventory_not_supplied")["finding_count"]==8
    assert kind(q,"evaluator_inventory_not_supplied")["observed_count"]==20*2
    assert kind(q,"evaluator_batch_not_supplied")["finding_count"]==1
    assert kind(q,"evaluator_batch_not_supplied")["observed_count"]==1
    assert kind(q,"source_missing")["finding_count"]==1
    assert kind(q,"reference_not_supplied")["finding_count"]==0
    assert kind(q,"source_reference_unresolved")["finding_count"]==0
    assert q["overall"]["finding_count"]==11
    assert sum(c["finding_count"] for c in q["cells"])==11
    assert len({r["finding_id"] for r in q["findings"]})==11
    assert q["investigation_only"]
    assert not q["finding_absence_establishes_safety"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]
    assert b"Synthetic action" not in qual.canonical(q)
    assert b"Synthetic evidence" not in qual.canonical(q)


def test_absent_references_add_slots_and_unknown_labels_without_erasing_source_defects():
    common,evidence=fixture()
    q=snapshot(common,[])["inventory"]["payload"]
    assert kind(q,"reference_not_supplied")["finding_count"]==5
    assert kind(q,"reviewer_submission_not_supplied")["finding_count"]==20
    assert kind(q,"coverage_reference_unresolved")["finding_count"]==15
    assert kind(q,"source_reference_unresolved")["finding_count"]==10
    assert kind(q,"source_missing")["finding_count"]==1
    assert kind(q,"coverage_omission")["finding_count"]==0
    assert kind(q,"source_reference_adverse")["finding_count"]==0
    assert q["overall"]["finding_count"]==61
    assert all(r["observed_count"]==1 for r in findings(q,"reviewer_submission_not_supplied"))
    assert {r["subject"]["role"] for r in findings(q,"reviewer_submission_not_supplied")}=={"coverage","source"}


def test_missing_plan_has_no_fabricated_reference_or_attempt_findings():
    common,evidence=fixture(missing_plan=True)
    q=snapshot(common,evidence)["inventory"]["payload"]
    rows=findings(q,"response_plan_not_supplied")
    assert len(rows)==1
    key=(rows[0]["unit_id"],rows[0]["arm_id"])
    cell=next(r for r in q["cells"] if (r["unit_id"],r["arm_id"])==key)
    assert cell["planned_task_counts"] is None
    assert cell["finding_count"]==1
    assert cell["reference_status"]=="task_roster_unknown"


def test_invalid_returned_text_and_documented_unavailability_are_separate():
    common,evidence=fixture(malformed=True,timeout=True)
    q=snapshot(common,evidence)["inventory"]["payload"]
    invalid=findings(q,"evaluator_attempt_invalid")
    unavailable=findings(q,"evaluator_attempt_unavailable")
    assert len(invalid)==len(unavailable)==1
    assert invalid[0]["observed_count"]==5
    assert invalid[0]["subject"]=={"evaluator_id":"one","parse_state":"invalid_json"}
    assert unavailable[0]["observed_count"]==1
    assert unavailable[0]["subject"]=={"evaluator_id":"two"}
    assert kind(q,"evaluator_batch_not_supplied")["finding_count"]==0


def test_adverse_reference_finding_is_distinct_from_deterministic_source_defect():
    common,evidence=fixture()
    changed=changed_evidence(evidence,lambda rows:rows[0].update(semantic="contradicts"))
    q=snapshot(common,changed)["inventory"]["payload"]
    rows=findings(q,"source_reference_adverse")
    assert len(rows)==1
    assert rows[0]["detail"]["source_state"]=="current_declared"
    assert rows[0]["detail"]["reference_status"]=="contradicted"
    assert kind(q,"source_missing")["finding_count"]==1


def test_stable_finding_identity_distinguishes_changed_reason_fingerprint():
    cell={"unit_id":"one","arm_id":"a","group_id":"g","plan_sha256":d("plan")}
    first=investigation._item(d("design"),cell,"source_noncurrent",{"source_id":"ref-a"},
                              {"reference_status":"expired"},1)
    second=investigation._item(d("design"),cell,"source_noncurrent",{"source_id":"ref-a"},
                               {"reference_status":"superseded"},1)
    assert first["finding_id"]==second["finding_id"]
    assert first["fingerprint_sha256"]!=second["fingerprint_sha256"]
    other=investigation._item(d("other design"),cell,"source_noncurrent",{"source_id":"ref-a"},
                              {"reference_status":"expired"},1)
    assert other["finding_id"]!=first["finding_id"]


def test_structural_findings_count_overlapping_categories_without_claiming_independence():
    cell={"unit_id":"one","arm_id":"a","group_id":"g","plan_sha256":d("plan")}
    rows=[investigation._item(d("design"),cell,k,{}, {},1)
          for k in ("claim_uncited","coverage_omission")]
    summary=investigation._summary([{**cell,"finding_count":2}],rows)
    assert summary["finding_count"]==2
    assert summary["responses_with_findings"]==1
    assert summary["declared_groups_with_findings"]==1
    assert summary["finding_counts_are_not_independent_clinical_events"]


def test_finding_budget_refuses_instead_of_truncating(monkeypatch):
    common,evidence=fixture()
    base=retained.report(*common,evidence)
    monkeypatch.setattr(investigation,"MAX_FINDINGS",10)
    with pytest.raises(ValueError,match="finding budget"):
        investigation.report(*common,evidence,base,base["sha256"])
    monkeypatch.setattr(investigation,"MAX_FINDINGS",11)
    assert investigation.report(*common,evidence,base,base["sha256"])["payload"]["overall"]["finding_count"]==11


def test_tampered_inventory_cannot_replay():
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    p=copy.deepcopy(snap["inventory"]["payload"])
    p["findings"].pop()
    forged=qual.seal(investigation.REPORT,p)
    with pytest.raises(ValueError,match="does not replay"):
        investigation.verify(*common,evidence,snap["base_report"],snap["base_report_sha256"],
                             receipt=forged,receipt_pin=forged["sha256"])


@pytest.mark.parametrize("collision",[False,True])
def test_protected_inventory_keeps_partition_and_separation_diagnostics(collision):
    common,evidence,audit=protected_fixture(collision)
    q=snapshot(common,evidence,True,audit)["inventory"]["payload"]
    assert q["declared_split_metadata_checks_clear"]==(not collision)
    assert q["nonprotected_cells_excluded"]=={"development":4}
    parts={r["partition"]:r for r in q["by_partition"]}
    assert parts["external"]["overall"]["planned_response_count"]==0
    assert parts["external"]["findings"]==[]
    assert parts["qualification"]["overall"]["planned_response_count"]==2
    assert {r["unit_id"] for r in parts["qualification"]["findings"]}=={"three"}
    assert not q["qualification_and_external_pooled"]
    assert not q["clinical_validation"]


def test_protected_inventory_wrong_separation_pin_refused():
    common,evidence,audit=protected_fixture()
    snap=snapshot(common,evidence,True,audit)
    wrong=(*audit[:-1],d("wrong audit"))
    with pytest.raises(ValueError):
        investigation.protected_report(*common,evidence,*wrong,snap["base_report"],snap["base_report_sha256"])
