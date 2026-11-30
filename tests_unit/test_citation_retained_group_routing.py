"""Exact group event completion, canonical retained report replay and partition safety."""
import copy
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_comparison as ev
from caeval import citation_screening_policy as routing
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_group_routing as grouped
from tests_unit.test_citation_evaluator_cohort_retained import setup, attempt_set, run_lock
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup


@pytest.mark.parametrize("event,target,route",[
    ("adverse_no_review","adverse","no_review"),
    ("adverse_defer","adverse","defer"),
    ("nonadverse_review","nonadverse","review"),
])
def test_exact_shared_label_or_states_against_exhaustive_oracle(event,target,route):
    other=next(x for x in routing.ROUTES if x!=route)
    types=list(product(ev.REFERENCES,(route,other),(route,other)))
    for n in range(5):
        for roster in product(types,repeat=n):
            mask=grouped.INITIAL
            for reference,a,b in roster:
                mask=grouped._advance(mask,reference,a,b,event)
            expected=set()
            for labels in product(*(
                    ("adverse","nonadverse") if row[0]=="unknown" else (row[0],)
                    for row in roster)):
                a=any(label==target and row[1]==route for label,row in zip(labels,roster))
                b=any(label==target and row[2]==route for label,row in zip(labels,roster))
                expected.add(int(a)+2*int(b))
            assert set(grouped._states(mask))==expected
            diff=[int(s in (2,3))-int(s in (1,3)) for s in expected]
            assert grouped._contrast_bounds(mask)==(min(diff),max(diff))
            assert grouped._outer(mask,False)==mask
            assert set(grouped._states(grouped._outer(mask,True)))=={
                a|b for a in expected for b in range(4)}


def test_or_convolution_all_state_sets():
    for a,b in product(range(1,16),repeat=2):
        expected={i|j for i in range(4) for j in range(4)
                  if a&(1<<i) and b&(1<<j)}
        assert set(grouped._states(grouped._combine(a,b)))==expected


def test_common_unknown_adverse_label_cancels_for_identical_routes():
    mask=grouped._advance(grouped.INITIAL,"unknown","no_review","no_review","adverse_no_review")
    assert set(grouped._states(mask))=={0,3}
    assert grouped._event_bounds(mask,1)==(0,1)
    assert grouped._contrast_bounds(mask)==(0,0)


def test_confirmed_group_event_is_not_erased_by_missing_roster():
    mask=grouped._advance(grouped.INITIAL,"adverse","no_review","review","adverse_no_review")
    assert set(grouped._states(mask))=={1}
    assert set(grouped._states(grouped._outer(mask,True)))=={1,3}
    assert grouped._event_bounds(grouped._outer(mask,True),1)==(1,1)
    assert grouped._contrast_bounds(grouped._outer(mask,True))==(-1,0)


def test_unknown_roster_cannot_be_fabricated_as_zero():
    assert grouped._contrast_bounds(grouped.INITIAL)==(0,0)
    assert grouped._contrast_bounds(grouped._outer(grouped.INITIAL,True))==(-1,1)
    assert grouped._event_bounds(grouped._outer(grouped.INITIAL,True),1)==(0,1)


def test_repeated_known_adverse_tasks_count_as_one_group_event():
    mask=grouped.INITIAL
    for _ in range(100):
        mask=grouped._advance(mask,"adverse","no_review","review","adverse_no_review")
    assert grouped._event_bounds(mask,1)==(1,1)
    assert grouped._contrast_bounds(mask)==(-1,-1)


def setup_report(*,references=True,plans_missing=False):
    common,plans,evidence=setup()
    if plans_missing:
        key=plans[0]["unit_id"],plans[0]["arm_id"]
        plans=plans[1:]
        evidence=[r for r in evidence if (r["unit_id"],r["arm_id"])!=key]
    attempts=[attempt_set(common,p,omit=(0,) if i%2 else ()) for i,p in enumerate(plans)]
    lock=run_lock(common,plans,attempts)
    args=(*common,plans,attempts,lock,lock["sha256"],evidence if references else [])
    report=retained.report(*args)
    return (*args,report,report["sha256"])


def run(args):
    receipt=grouped.report(*args)
    assert grouped.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def arm(q,name):
    return next(row for row in q["by_target_arm"] if row["arm_id"]==name)


def policy(view,domain,ident):
    return next(r for r in view["domains"][domain]["policy_results"] if r["policy_id"]==ident)


def event(view,name):
    return next(row for row in view["events"] if row["event"]==name)


def contrast(view,domain,first,second,name):
    row=next(r for r in view["domains"][domain]["paired_policy_results"]
             if (r["first_policy"],r["second_policy"])==(first,second))
    return event(row,name)


def test_matched_group_denominators_and_task_metric_parity():
    args=setup_report()
    q=run(args)
    assert q["declared_group_count"]==2
    assert not q["target_arms_pooled"]
    a,b=arm(q,"a"),arm(q,"b")
    assert a["planned_declared_group_count"]==b["planned_declared_group_count"]==2
    assert a["planned_response_cell_count"]==b["planned_response_cell_count"]==3
    assert a["response_cells_with_known_task_roster"]==3
    assert b["response_cells_with_known_task_roster"]==2
    assert a["groups_with_complete_response_task_rosters"]==2
    assert b["groups_with_complete_response_task_rosters"]==1
    original={r["arm_id"]:r for r in args[-2]["payload"]["by_arm"]}
    for v in (a,b):
        for domain in ev.DOMAINS:
            prior={r["policy_id"]:r["domains"][domain]
                   for r in original[v["arm_id"]]["policy_results_on_known_task_rosters"]}
            for row in v["domains"][domain]["policy_results"]:
                assert row["known_task_route_counts"]==prior[row["policy_id"]]["route_counts"]
        assert v["domains"]["combined"]["known_task_count"]==sum(
            v["domains"][domain]["known_task_count"] for domain in ev.DOMAINS)
    assert not q["group_independence_verified"]
    assert not q["population_inference"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]


def test_missing_references_on_known_tasks_keep_logical_uncertainty():
    q=run(setup_report(references=False))
    a=arm(q,"a")
    all_review=policy(a,"source","all")
    review=event(all_review,"nonadverse_review")
    assert review["known_task_roster_logical_range"]["lower_count"]==0
    assert review["known_task_roster_logical_range"]["upper_count"]==2
    assert review["groups_with_uncertain_event_on_known_tasks"]==2
    bypass=event(all_review,"adverse_no_review")
    assert bypass["known_task_roster_logical_range"]["upper_count"]==0
    assert bypass["groups_with_event_excluded_on_complete_task_rosters"]==2
    b=arm(q,"b")
    bypass=event(policy(b,"source","all"),"adverse_no_review")
    assert bypass["known_task_roster_logical_range"]["upper_count"]==0
    assert bypass["all_planned_group_conservative_outer_range"]["upper_count"]==1


def test_missing_plan_is_visible_in_group_and_pair_outer_bounds():
    q=run(setup_report(plans_missing=True,references=False))
    a=arm(q,"a")
    assert a["planned_response_cell_count"]==3
    assert a["response_cells_with_known_task_roster"]==2
    assert a["groups_with_complete_response_task_rosters"]==1
    for row in a["domains"]["source"]["paired_policy_results"]:
        for endpoint in row["events"]:
            prior=endpoint["known_task_roster_second_minus_first"]
            outer=endpoint["all_planned_group_second_minus_first_outer_range"]
            assert outer["lower_count"]<=prior["lower_count"]<=prior["upper_count"]<=outer["upper_count"]
            assert sum(x["group_count"] for x in endpoint["known_task_roster_state_distribution"])==2


def test_group_report_replays_exact_original_report_and_pin():
    args=list(setup_report())
    q=grouped.report(*args)
    args[-1]="0"*64
    with pytest.raises(ValueError):
        grouped.report(*args)
    args=list(setup_report())
    p=copy.deepcopy(q["payload"])
    p["group_independence_verified"]=True
    changed=qual.seal(grouped.REPORT,p)
    with pytest.raises(ValueError,match="do not replay"):
        grouped.verify(*args,changed,changed["sha256"])


@pytest.mark.parametrize("collision",[False,True])
def test_protected_group_report_preserves_original_partition_audit(collision):
    common,plans,attempts,evidence,audit=protected_setup(collision=collision)
    lock=protected.lock(*common,plans,attempts)
    args=(*common,plans,attempts,lock,lock["sha256"],evidence,*audit)
    original=protected.report(*args)
    scoped=(*args,original,original["sha256"])
    receipt=grouped.protected_report(*scoped)
    assert grouped.verify_protected(*scoped,receipt,receipt["sha256"])==receipt
    q=receipt["payload"]
    assert q["declared_split_metadata_checks_clear"]==(not collision)
    assert q["diagnostic_only_due_to_detected_or_unknown_split_metadata"]==collision
    assert q["nonprotected_cells_excluded"]=={"development":4}
    p={row["partition"]:row for row in q["by_partition"]}
    assert all(v["planned_declared_group_count"]==0 for v in p["external"]["by_target_arm"])
    assert all(v["planned_declared_group_count"]==1 for v in p["qualification"]["by_target_arm"])
    assert not q["qualification_and_external_pooled"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]


def test_distinct_arm_unknown_labels_do_not_cancel_as_shared_labels():
    first,second=grouped._group(),grouped._group()
    for g in (first,second):
        g.update(planned_cells=1,known_cells=1)
        g["single"]["source","policy","adverse_no_review"]=grouped._advance(
            grouped.INITIAL,"unknown","no_review","no_review","adverse_no_review")
    mask=grouped._matched_arm_mask(first,second,"source","policy","adverse_no_review",False)
    assert set(grouped._states(mask))=={0,1,2,3}
    assert grouped._contrast_bounds(mask)==(-1,1)


def test_matched_arm_keeps_missing_group_and_distinct_arm_references():
    q=run(setup_report(references=False))
    result=q["matched_target_arm_diagnostics"]
    assert len(result)==1
    pair=result[0]
    assert (pair["first_arm"],pair["second_arm"])==("a","b")
    assert pair["planned_matched_group_count"]==2
    assert not pair["causal_comparison_established"]
    row=next(x for x in pair["domains"]["source"] if x["policy_id"]=="all")
    endpoint=event(row,"nonadverse_review")
    assert endpoint["matched_groups_with_complete_both_arm_task_rosters"]==1
    assert endpoint["matched_groups_with_no_known_task_roster_in_either_arm"]==0
    assert endpoint["known_task_roster_second_minus_first"]["lower_count"]==-2
    assert endpoint["known_task_roster_second_minus_first"]["upper_count"]==1
    assert endpoint["all_planned_group_second_minus_first_outer_range"]["upper_count"]==2
    assert not endpoint["shared_reference_labels_assumed_across_arms"]


def test_matched_arm_rosters_must_be_exact():
    a,b=grouped._group(),grouped._group()
    a["planned_cells"]=1
    with pytest.raises(ValueError,match="group rosters differ"):
        grouped._matched_arm_event({"g":a},{"other":b},"source","all","adverse_defer")
    with pytest.raises(ValueError,match="response rosters differ"):
        grouped._matched_arm_event({"g":a},{"g":b},"source","all","adverse_defer")


def test_protected_group_cli_roundtrip(tmp_path):
    from caeval import citation_evaluator_cohort_retained_cli as cli
    from tests_unit.test_citation_retained_cohort_cli import PrivateFiles
    fs=PrivateFiles(tmp_path)
    common,plans,attempts,evidence,audit=protected_setup()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=common
    access,attestations,as_of,separation,sep_pin=audit
    locked=protected.lock(*common,plans,attempts)
    original=protected.report(*common,plans,attempts,locked,locked["sha256"],evidence,*audit)
    args=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("inventory",inv),
          *fs.pin("split",split),*fs.pin("evaluator-design",ed,"evaluator-pin"),
          *fs.pin("policy-design",pd,"policy-pin"),*fs.pin("retained-design",rd,"retained-pin"),
          *fs.pin("design",design),"--plans",fs.put("plans",plans),
          "--attempt-sets",fs.put("attempts",attempts),
          *fs.pin("lock-receipt",locked,"lock-pin"),"--evidence",fs.put("evidence",evidence),
          "--access",fs.put("access",access),"--attestations",fs.put("attestations",attestations),
          "--as-of",as_of,*fs.pin("separation-receipt",separation,"separation-pin"),
          *fs.pin("base-report",original)]
    path,result=fs.run("protected-group-report",args)
    assert result==grouped.protected_report(*common,plans,attempts,locked,locked["sha256"],
                                            evidence,*audit,original,original["sha256"])
    _,verified=fs.run("protected-group-verify",[*args,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result
    assert cli.main(["protected-group-report",*args,"--out",path])==2
