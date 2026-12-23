"""Historical reference revisions preserve fixed evaluator and routing outcomes."""
import copy
from collections import Counter
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_reference_revision as revision
from caeval import citation_evaluator_comparison as ev
from caeval import citation_screening_policy as routing
from tests_unit.test_citation_applicability import d, submit
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup


def snapshot(common,evidence,scoped=False,audit=()):
    receipt=protected.report(*common,evidence,*audit) if scoped else retained.report(*common,evidence)
    return {"evidence":evidence,"receipt":receipt,"receipt_sha256":receipt["sha256"]}


def fixture():
    common,plans,evidence=setup()
    attempts=[attempt_set(common,p,omit=(0,) if i%2 else ()) for i,p in enumerate(plans)]
    lock=retained.lock(*common,plans,attempts)
    return (*common,plans,attempts,lock,lock["sha256"]),evidence


def run(common,previous,current):
    args=(*common,previous,current)
    result=revision.report(*args)
    assert revision.verify(*args,receipt=result,receipt_pin=result["sha256"])==result
    return result["payload"]


def changed_evidence(evidence,mutate,index=0):
    rows=copy.deepcopy(evidence)
    proof=rows[index]
    p=proof["plan"]
    reviews=[submit(p,r,mutate if r.startswith("s") else None)
             for r in ("c-one","c-two","s-one","s-two")]
    receipt=qual.report(p,p["sha256"],reviews)
    proof.update(submissions=reviews,report=receipt,report_sha256=receipt["sha256"])
    return rows


def by_id(rows,field,value):
    return next(row for row in rows if row[field]==value)


def test_empty_to_complete_reference_preserves_task_and_outcome_rosters():
    common,evidence=fixture()
    old=snapshot(common,[])
    new=snapshot(common,evidence)
    q=run(common,old,new)
    assert q["same_pre_reference_artifact_lock_required"]
    assert q["evaluator_predictions_held_fixed"]
    assert q["policy_routes_held_fixed"]
    assert not q["previous_reference_superseded"]
    assert not q["current_reference_selected_as_truth"]
    assert not q["chronological_order_independently_verified"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]
    overall=q["overall"]
    assert overall["planned_response_count"]==6
    assert overall["known_task_roster_response_count"]==5
    assert overall["reference_report_change_counts"]["newly_supplied"]==5
    assert overall["reference_report_change_counts"]["neither_supplied"]==1
    assert overall["both_canonical_metric_marginals_reconciled"]
    for domain,n in (("coverage",15),("source",10)):
        view=overall["domains"][domain]
        assert view["planned_task_count"]==n
        assert view["previous_reference_counts"]["unknown"]==n
        assert view["current_reference_counts"]["nonadverse"]==n
        assert view["reference_change_counts"]["newly_resolved_nonadverse"]==n
        assert view["changed_binary_label_count"]==n
        assert view["reversed_determinate_label_count"]==0
        for model in view["by_fixed_evaluator_prediction"]:
            assert sum(r["planned_task_count"] for r in model["predictions"])==n
            assert sum(r["reference_change_counts"]["newly_resolved_nonadverse"]
                       for r in model["predictions"])==n
        for policy in view["by_fixed_policy_route"]:
            assert sum(r["planned_task_count"] for r in policy["routes"])==n
    assert b"Synthetic action" not in qual.canonical(q)
    assert b"Synthetic evidence" not in qual.canonical(q)


def test_unchanged_snapshot_has_only_diagonal_transitions():
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    q=run(common,snap,snap)
    assert q["same_report"]
    for view in q["overall"]["domains"].values():
        assert view["changed_binary_label_count"]==0
        assert view["reversed_determinate_label_count"]==0
        assert all(r["count"]==0 for r in view["reference_transition_counts"]
                   if r["previous"]!=r["current"])


def test_withdrawn_references_are_not_negative_labels():
    common,evidence=fixture()
    q=run(common,snapshot(common,evidence),snapshot(common,[]))
    for view in q["overall"]["domains"].values():
        assert view["reference_change_counts"]["lost_nonadverse_label"]==view["planned_task_count"]
        assert view["current_reference_counts"]["unknown"]==view["planned_task_count"]
        assert view["current_reference_counts"]["adverse"]==0
    assert q["overall"]["reference_report_change_counts"]["no_longer_supplied"]==5


def test_reversed_reference_label_is_visible_with_fixed_predictions():
    common,evidence=fixture()
    def contradict(rows):
        rows[0]["semantic"]="contradicts"
    changed=changed_evidence(evidence,contradict)
    q=run(common,snapshot(common,evidence),snapshot(common,changed))
    v=q["overall"]["domains"]["source"]
    assert v["reference_change_counts"]["nonadverse_to_adverse"]==1
    assert v["reversed_determinate_label_count"]==1
    assert v["changed_binary_label_count"]==1
    model=by_id(v["by_fixed_evaluator_prediction"],"evaluator_id","two")
    flag=by_id(model["predictions"],"fixed_outcome","flag")
    assert flag["reference_change_counts"]["nonadverse_to_adverse"]==1
    policy=by_id(v["by_fixed_policy_route"],"policy_id","all")
    review=by_id(policy["routes"],"fixed_outcome","review")
    assert review["reference_change_counts"]["nonadverse_to_adverse"]==1
    reverse=run(common,snapshot(common,changed),snapshot(common,evidence))
    assert reverse["overall"]["domains"]["source"]["reference_change_counts"]["adverse_to_nonadverse"]==1


def test_same_binary_labels_can_have_different_review_commitments():
    common,evidence=fixture()
    def change_basis(rows):
        rows[0]["semantic_basis_sha256"]=d("different review basis")
    changed=changed_evidence(evidence,change_basis)
    q=run(common,snapshot(common,evidence),snapshot(common,changed))
    assert not q["same_report"]
    assert q["overall"]["reference_report_change_counts"]["changed"]==1
    assert q["overall"]["review_submission_roster_change_counts"]["changed"]==1
    assert q["overall"]["domains"]["source"]["changed_binary_label_count"]==0


def test_reference_report_with_missing_reviewer_has_distinct_attachment_state():
    common,evidence=fixture()
    changed=copy.deepcopy(evidence)
    p=changed[0]["plan"]
    changed[0]["submissions"].pop()
    r=qual.report(p,p["sha256"],changed[0]["submissions"])
    changed[0].update(report=r,report_sha256=r["sha256"])
    q=run(common,snapshot(common,evidence),snapshot(common,changed))
    child=next(row for row in q["children"]
               if row["unit_id"]==changed[0]["unit_id"] and row["arm_id"]==changed[0]["arm_id"])
    assert child["previous_reference_status"]=="reference_full_roster"
    assert child["current_reference_status"]=="reference_partial"
    assert child["previous_submission_count"]==4
    assert child["current_submission_count"]==3
    assert child["domains"]["source"]["reference_change_counts"]["lost_nonadverse_label"]==2


def test_reference_revision_never_invents_unknown_task_denominator():
    common,evidence=fixture()
    q=run(common,snapshot(common,[]),snapshot(common,evidence))
    absent=next(row for row in q["children"] if row["previous_reference_status"]=="task_roster_unknown")
    assert absent["current_reference_status"]=="task_roster_unknown"
    assert absent["planned_task_counts"] is None
    assert absent["domains"] is None
    assert absent["previous_reference_report_sha256"] is None
    assert absent["current_reference_report_sha256"] is None


@pytest.mark.parametrize("a,b",list(product(ev.REFERENCES,repeat=2)))
def test_every_reference_transition_class_is_distinct(a,b):
    counts=Counter({(a,b):3})
    result=revision._transitions(counts,3)
    assert result["reference_change_counts"][revision._change(a,b)]==3
    assert sum(result["reference_change_counts"].values())==3
    assert result["changed_binary_label_count"]==(3 if a!=b else 0)
    assert result["reversed_determinate_label_count"]==(3 if a!=b and "unknown" not in (a,b) else 0)


def test_conditioned_marginals_match_independent_enumeration():
    for outcomes in (ev.PREDICTIONS,routing.ROUTES):
        for a,b,c in product(ev.REFERENCES,ev.REFERENCES,outcomes):
            counts=Counter({(a,b,c):2})
            expected=Counter({(a,b):2})
            rows=revision._conditioned(counts,expected,outcomes,2)
            assert sum(r["planned_task_count"] for r in rows)==2
            assert by_id(rows,"fixed_outcome",c)["reference_change_counts"][revision._change(a,b)]==2
            assert revision._marginal(counts,outcomes,0)[a,c]==2
            assert revision._marginal(counts,outcomes,1)[b,c]==2


def test_conditioned_counts_cannot_change_reference_transition_denominator():
    counts=Counter({("unknown","adverse","clear"):1})
    with pytest.raises(ValueError,match="transition denominator"):
        revision._conditioned(counts,Counter({("unknown","nonadverse"):1}),ev.PREDICTIONS,1)


def test_changed_artifacts_cannot_replay_original_snapshot():
    common,evidence=fixture()
    first=snapshot(common,evidence)
    args=list(common)
    attempts=copy.deepcopy(args[9])
    attempts.pop()
    args[9]=attempts
    with pytest.raises(ValueError):
        revision.report(*args,first,first)


def test_resealed_revision_cannot_replace_reference():
    common,evidence=fixture()
    first=snapshot(common,[])
    second=snapshot(common,evidence)
    receipt=revision.report(*common,first,second)
    p=copy.deepcopy(receipt["payload"])
    p["previous_reference_superseded"]=True
    changed=qual.seal(revision.REPORT,p)
    with pytest.raises(ValueError,match="does not replay"):
        revision.verify(*common,first,second,receipt=changed,receipt_pin=changed["sha256"])


@pytest.mark.parametrize("collision",[False,True])
def test_protected_revision_preserves_separation_and_empty_external_partition(collision):
    common,plans,attempts,evidence,audit=protected_setup(collision=collision)
    lock=protected.lock(*common,plans,attempts)
    locked=(*common,plans,attempts,lock,lock["sha256"])
    old=snapshot(locked,[],True,audit)
    new=snapshot(locked,evidence,True,audit)
    args=(*locked,*audit,old,new)
    receipt=revision.protected_report(*args)
    assert revision.verify_protected(*args,receipt=receipt,receipt_pin=receipt["sha256"])==receipt
    q=receipt["payload"]
    assert q["declared_split_metadata_checks_clear"]==(not collision)
    assert q["nonprotected_cells_excluded"]=={"development":4}
    parts={v["partition"]:v for v in q["by_partition"]}
    assert parts["external"]["overall"]["planned_response_count"]==0
    assert parts["qualification"]["overall"]["planned_response_count"]==2
    assert parts["qualification"]["overall"]["domains"]["source"]["reference_change_counts"]["newly_resolved_nonadverse"]==2
    assert not q["qualification_and_external_pooled"]
    assert not q["previous_reference_superseded"]
    assert not q["clinical_validation"]


def group_event(view,domain,name):
    return next(row for row in view["domains"][domain]["events"] if row["event"]==name)


def test_group_revision_keeps_declared_groups_distinct_from_repeated_tasks():
    common,evidence=fixture()
    q=run(common,snapshot(common,[]),snapshot(common,evidence))
    a,b=q["group_revision_by_target_arm"]
    assert a["arm_id"]=="a" and b["arm_id"]=="b"
    assert a["planned_declared_group_count"]==b["planned_declared_group_count"]==2
    assert a["planned_response_count"]==b["planned_response_count"]==3
    assert a["groups_with_complete_plan_rosters"]==2
    assert b["groups_with_complete_plan_rosters"]==1
    assert b["groups_with_no_known_plan"]==1
    x=group_event(a,"combined","any_newly_resolved_label")
    assert x["observed_task_event_count"]==15
    assert x["groups_with_observed_event"]==2
    y=group_event(b,"combined","any_newly_resolved_label")
    assert y["observed_task_event_count"]==10
    assert y["groups_with_observed_event"]==1
    assert y["all_planned_groups_conservative_outer_range"]["upper_count"]==2
    assert not q["group_target_arms_pooled"]
    assert not a["group_independence_verified"]


def test_identical_snapshots_do_not_create_group_events_from_missing_plans():
    common,evidence=fixture()
    snap=snapshot(common,evidence)
    q=run(common,snap,snap)
    a,b=q["group_revision_by_target_arm"]
    for row in (a,b):
        for domain in revision.GROUP_DOMAINS:
            for event in row["domains"][domain]["events"]:
                assert event["observed_task_event_count"]==0
                assert event["groups_with_observed_event"]==0
                assert event["all_planned_groups_conservative_outer_range"]["lower_count"]==0
    assert group_event(a,"source","any_determinate_label_reversal")["all_planned_groups_conservative_outer_range"]["upper_count"]==0
    assert group_event(b,"source","any_determinate_label_reversal")["all_planned_groups_conservative_outer_range"]["upper_count"]==1


def test_changed_commitments_with_unchanged_labels_have_separate_group_count():
    common,evidence=fixture()
    changed=changed_evidence(evidence,lambda rows:rows[0].update(semantic_basis_sha256=d("new basis")))
    q=run(common,snapshot(common,evidence),snapshot(common,changed))
    a,b=q["group_revision_by_target_arm"]
    assert a["groups_with_changed_reference_report_commitment"]==1
    assert b["groups_with_changed_reference_report_commitment"]==0
    assert group_event(a,"combined","any_binary_label_change")["groups_with_observed_event"]==0


def test_group_revision_union_not_sum_of_domain_group_counts():
    common,evidence=fixture()
    q=run(common,snapshot(common,[]),snapshot(common,evidence))
    a=q["group_revision_by_target_arm"][0]
    coverage=group_event(a,"coverage","any_newly_resolved_label")
    source=group_event(a,"source","any_newly_resolved_label")
    combined=group_event(a,"combined","any_newly_resolved_label")
    assert coverage["groups_with_observed_event"]==source["groups_with_observed_event"]==2
    assert combined["groups_with_observed_event"]==2
    assert combined["observed_task_event_count"]==coverage["observed_task_event_count"]+source["observed_task_event_count"]


def test_group_aggregation_counts_multiple_rows_within_one_group_once():
    counts=Counter({("unknown","adverse"):2})
    view=revision._transitions(counts,2)
    rows=[{"group_id":"same","reference_report_change":"changed","domains":{"coverage":view,"source":view}},
          {"group_id":"same","reference_report_change":"changed","domains":{"coverage":view,"source":view}},
          {"group_id":"other","reference_report_change":"neither_supplied","domains":None}]
    aggregate={"planned_response_count":3,"known_task_roster_response_count":2,
               "domains":{d:revision._transitions(Counter({("unknown","adverse"):4}),4) for d in ev.DOMAINS}}
    q=revision._group_summary(rows,aggregate)
    e=group_event(q,"combined","any_newly_resolved_label")
    assert q["planned_declared_group_count"]==2
    assert q["groups_with_complete_plan_rosters"]==1
    assert q["groups_with_no_known_plan"]==1
    assert e["observed_task_event_count"]==8
    assert e["groups_with_observed_event"]==1
    assert e["all_planned_groups_conservative_outer_range"]["upper_count"]==2


def test_group_aggregation_rejects_mismatched_canonical_denominator():
    view=revision._transitions(Counter({("unknown","adverse"):1}),1)
    rows=[{"group_id":"one","reference_report_change":"changed","domains":{"coverage":view,"source":view}}]
    aggregate={"planned_response_count":1,"known_task_roster_response_count":1,
               "domains":{"coverage":view,"source":revision._transitions(Counter(),0)}}
    with pytest.raises(ValueError,match="task denominator"):
        revision._group_summary(rows,aggregate)


def test_protected_group_revision_views_remain_separate():
    common,plans,attempts,evidence,audit=protected_setup()
    lock=protected.lock(*common,plans,attempts)
    locked=(*common,plans,attempts,lock,lock["sha256"])
    old=snapshot(locked,[],True,audit)
    new=snapshot(locked,evidence,True,audit)
    q=revision.protected_report(*locked,*audit,old,new)["payload"]
    p={v["partition"]:v for v in q["by_partition"]}
    assert all(v["planned_declared_group_count"]==0 for v in p["external"]["group_revision_by_target_arm"])
    assert all(v["planned_declared_group_count"]==1 for v in p["qualification"]["group_revision_by_target_arm"])
    assert not q["qualification_and_external_pooled"]
