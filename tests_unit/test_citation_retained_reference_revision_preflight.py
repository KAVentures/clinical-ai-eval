"""Historical metadata preflight uses original native count definitions."""
import copy
from collections import Counter
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_reference_revision as native
from caeval import citation_retained_reference_revision_preflight as check
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_detached_pair as pair
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot
from tests_unit.test_citation_retained_study_bundle_cli import Workspace
from tests_unit.test_citation_retained_reference_revision import changed_evidence
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module",params=["matched","protected"])
def historical(request):
    scope=request.param
    common,refs,pin,_=prepare(scope,selected=[])
    old=snapshot(common,dict(refs,evidence=[]),pin)
    new=snapshot(common,refs,pin)
    result=bundle.compare_references(*common,old,new)
    return scope,common,old,new,result


def native_receipt(data):
    return data[-1]["payload"]["revision_report"]


def view(payload):
    return payload if "children" in payload else next(v for v in payload["by_partition"] if v["children"])


def known(payload):
    return next(row for row in view(payload)["children"] if row["domains"] is not None)


def mutated(data,mutate):
    previous=native_receipt(data)
    p=copy.deepcopy(previous["payload"])
    mutate(p)
    return qual.seal(previous["schema"],p)


def run(data,receipt=None):
    scope,common,old,new,result=data
    return check.check(scope,old,new,native_receipt(data) if receipt is None else receipt)


def test_native_revision_metadata_matches_both_original_projections(historical):
    scope,common,old,new,_=historical
    check.check_pair(scope,common[1],common[3],old,new)
    assert run(historical) is None


def test_preflight_does_not_replay_original_study_or_publish_revision(historical,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("unexpected full study or revision replay")
    monkeypatch.setattr(bundle,"compare_references",forbidden)
    monkeypatch.setattr(bundle,"report",forbidden)
    monkeypatch.setattr(native,"report",forbidden)
    monkeypatch.setattr(native,"protected_report",forbidden)
    assert run(historical) is None


@pytest.mark.parametrize("a,b",list(product(native.ev.REFERENCES,repeat=2)))
@pytest.mark.parametrize("n",[0,1,7])
def test_exact_rectangular_native_transition_tables(a,b,n):
    table=Counter({(a,b):n})
    value=native._transitions(table,n)
    observed=check._transitions(value,n)
    assert all(observed[key]==table[key] for key in product(native.ev.REFERENCES,repeat=2))


@pytest.mark.parametrize("mutate",[
    lambda p:p["reference_transition_counts"].reverse(),
    lambda p:p["reference_transition_counts"].pop(),
    lambda p:p["reference_transition_counts"].append(copy.deepcopy(p["reference_transition_counts"][0])),
    lambda p:p["reference_transition_counts"][0].update(count=True),
    lambda p:p["reference_transition_counts"][0].update(count=-1),
    lambda p:p["reference_transition_counts"][0].update(count=9999),
    lambda p:p["reference_transition_counts"][0].update(previous="invented"),
    lambda p:p["reference_transition_counts"][0].update(current="invented"),
    lambda p:p["reference_transition_counts"][0].update(extra=True),
    lambda p:p.update(changed_binary_label_count=999),
    lambda p:p.update(reversed_determinate_label_count=True),
    lambda p:p["reference_change_counts"].update(unchanged_unknown=999),
    lambda p:p["previous_reference_counts"].update(unknown=999),
    lambda p:p["current_reference_counts"].update(nonadverse=999),
    lambda p:p.update(extra=True),
])
def test_rehashed_transition_metadata_cannot_bypass_native_arithmetic(mutate):
    value=native._transitions(Counter({("unknown","adverse"):2}),2)
    mutate(value)
    with pytest.raises(ValueError):
        check._transitions(value,2)


@pytest.mark.parametrize("outcomes",[native.ev.PREDICTIONS,native.routing.ROUTES])
def test_conditioned_tables_preserve_every_fixed_outcome(outcomes):
    counts=Counter({(a,b,c):i%3 for i,(a,b,c) in enumerate(product(native.ev.REFERENCES,native.ev.REFERENCES,outcomes))})
    refs=Counter()
    for (a,b,_),n in counts.items():
        refs[a,b]+=n
    n=sum(refs.values())
    rows=native._conditioned(counts,refs,outcomes,n)
    observed=check._conditioned(rows,outcomes,refs,n)
    assert observed==counts


@pytest.mark.parametrize("outcomes",[native.ev.PREDICTIONS,native.routing.ROUTES])
def test_conditioned_outcomes_cannot_invent_transition_count(outcomes):
    counts=Counter({("unknown","adverse",outcomes[0]):2})
    refs=Counter({("unknown","adverse"):2})
    rows=native._conditioned(counts,refs,outcomes,2)
    rows[0]={"fixed_outcome":outcomes[0],**native._transitions(Counter({("unknown","nonadverse"):2}),2)}
    with pytest.raises(ValueError,match="transition denominator"):
        check._conditioned(rows,outcomes,refs,2)


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(previous_reference_superseded=True),
    lambda p:p.update(current_reference_selected_as_truth=True),
    lambda p:p.update(chronological_order_independently_verified=True),
    lambda p:p.update(clinical_validation=True),
    lambda p:p.update(evaluator_predictions_held_fixed=False),
    lambda p:p.update(previous_report_sha256=d("different report")),
    lambda p:p.update(current_report_sha256=d("different report")),
    lambda p:p.update(same_report=True),
    lambda p:p.update(pre_reference_artifact_lock_sha256=d("different lock")),
    lambda p:view(p)["children"].pop(),
    lambda p:view(p)["children"].reverse(),
    lambda p:view(p)["children"].append(copy.deepcopy(view(p)["children"][0])),
    lambda p:view(p)["children"][0].update(unit_id="different"),
    lambda p:view(p)["children"][0].update(group_id="different"),
    lambda p:known(p).update(previous_reference_status="reference_full_roster"),
    lambda p:known(p).update(previous_reference_report_sha256=d("invented reference")),
    lambda p:known(p).update(current_comparison_report_sha256=d("different comparison")),
    lambda p:known(p).update(current_policy_report_sha256=d("different policy")),
    lambda p:known(p).update(previous_submission_count=0),
    lambda p:known(p).update(current_submission_count=True),
    lambda p:known(p).update(reference_report_change="unchanged"),
    lambda p:known(p).update(review_submission_roster_change="neither_supplied"),
    lambda p:known(p)["domains"]["coverage"].update(changed_binary_label_count=999),
    lambda p:view(p)["overall"].update(known_task_roster_response_count=999),
    lambda p:view(p)["overall"].update(both_canonical_metric_marginals_reconciled=False),
    lambda p:view(p)["overall"]["reference_attachment_transitions"].reverse(),
    lambda p:view(p)["overall"]["reference_report_change_counts"].update(changed=999),
    lambda p:view(p)["overall"]["review_submission_roster_change_counts"].update(changed=999),
    lambda p:view(p)["by_arm"].pop(),
    lambda p:view(p)["by_arm"].reverse(),
    lambda p:view(p)["group_revision_by_target_arm"].pop(),
    lambda p:view(p)["group_revision_by_target_arm"][0].update(planned_declared_group_count=999),
    lambda p:view(p)["group_revision_by_target_arm"][0].update(group_independence_verified=True),
    lambda p:view(p).update(group_target_arms_pooled=True),
])
def test_native_revision_rejects_resealed_metadata_drift(historical,mutate):
    with pytest.raises(ValueError):
        run(historical,mutated(historical,mutate))


def test_absent_previous_reference_cannot_invent_adverse_labels(historical):
    def mutate(p):
        child=known(p)
        n=child["planned_task_counts"]["coverage"]
        child["domains"]["coverage"]=native._transitions(Counter({("adverse","nonadverse"):n}),n)
    with pytest.raises(ValueError,match="absent previous reference"):
        run(historical,mutated(historical,mutate))


def test_valid_reverse_direction_does_not_infer_true_reference(historical):
    scope,common,old,new,_=historical
    reverse=bundle.compare_references(*common,new,old)
    assert check.check(scope,new,old,reverse["payload"]["revision_report"]) is None
    assert not reverse["payload"]["current_reference_selected_as_truth"]


def test_identical_snapshots_must_have_diagonal_cell_transitions(historical):
    scope,common,old,new,_=historical
    result=bundle.compare_references(*common,new,new)["payload"]["revision_report"]
    assert check.check(scope,new,new,result) is None
    p=copy.deepcopy(result["payload"])
    row=known(p)
    n=row["planned_task_counts"]["coverage"]
    row["domains"]["coverage"]=native._transitions(Counter({("nonadverse","adverse"):n}),n)
    changed=qual.seal(result["schema"],p)
    with pytest.raises(ValueError,match="identical reference report"):
        check.check(scope,new,new,changed)


def test_protected_partition_views_are_not_interchangeable(historical):
    if historical[0]!="protected":
        pytest.skip("protected study only")
    with pytest.raises(ValueError):
        run(historical,mutated(historical,lambda p:p["by_partition"].reverse()))


@pytest.fixture(scope="module",params=["matched","protected"])
def partial(request):
    common,refs,pin,_=prepare(request.param,selected=[])
    old=snapshot(common,refs,pin)
    revised=copy.deepcopy(refs)
    proof=revised["evidence"][0]
    proof["submissions"].pop()
    plan=proof["plan"]
    report=qual.report(plan,plan["sha256"],proof["submissions"])
    proof.update(report=report,report_sha256=report["sha256"])
    new=snapshot(common,revised,pin)
    result=bundle.compare_references(*common,old,new)
    return request.param,common,old,new,result


def test_partial_reviewer_revision_preserves_distinct_submission_count(partial):
    assert run(partial) is None
    rows=view(native_receipt(partial)["payload"])["children"]
    changed=next(r for r in rows if r["reference_report_change"]=="changed")
    assert changed["previous_submission_count"]==4
    assert changed["current_submission_count"]==3
    assert changed["review_submission_roster_change"]=="changed"


def test_partial_reference_cannot_claim_full_roster(partial):
    def mutate(p):
        row=next(r for r in view(p)["children"] if r["reference_report_change"]=="changed")
        row["current_submission_count"]=4
    with pytest.raises(ValueError,match="reviewer count"):
        run(partial,mutated(partial,mutate))


def test_different_submission_counts_cannot_claim_unchanged_roster(partial):
    def mutate(p):
        row=next(r for r in view(p)["children"] if r["reference_report_change"]=="changed")
        row["review_submission_roster_change"]="unchanged"
    with pytest.raises(ValueError,match="different submission counts"):
        run(partial,mutated(partial,mutate))


def test_resealed_conditioned_table_cannot_claim_different_task_transition(historical):
    def mutate(p):
        arm=view(p)["by_arm"][0]
        domain=arm["domains"]["coverage"]
        row=next(r for r in domain["by_fixed_evaluator_prediction"][0]["predictions"] if r["planned_task_count"])
        n=row["planned_task_count"]
        row.update(native._transitions(Counter({("adverse","adverse"):n}),n))
    with pytest.raises(ValueError):
        run(historical,mutated(historical,mutate))


def test_group_revision_summary_rebuilt_from_cell_roster(historical):
    def mutate(p):
        row=view(p)["group_revision_by_target_arm"][0]["domains"]["combined"]["events"][0]
        row["observed_task_event_count"]+=1
    with pytest.raises(ValueError,match="group ranges differ"):
        run(historical,mutated(historical,mutate))


def cli_flags(ws,data):
    scope,common,old,new,_=data
    flags=["--input-dir","unused","--manifest",ws.put("manifest",common[1]),"--manifest-pin",common[2],
           "--prepared",ws.put("prepared",common[3]),"--prepared-pin",common[4]]
    for name,snap in (("previous",old),("current",new)):
        flags.extend(("--"+name+"-reference-dir","unused",
                      "--"+name+"-attachment",ws.put(name+"-attachment",snap["attachment"]),
                      "--"+name+"-attachment-pin",snap["attachment_sha256"],
                      "--"+name+"-result",ws.put(name+"-result",snap["result"]),
                      "--"+name+"-result-pin",snap["result_sha256"]))
    return flags


def test_cli_refuses_rehashed_revision_before_loading_original_inputs(historical,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    flags=cli_flags(ws,historical)
    child=mutated(historical,lambda p:view(p)["overall"].update(planned_response_count=999))
    body=copy.deepcopy(historical[-1]["payload"])
    body["revision_report"]=child
    result=qual.seal(bundle.CHANGE,body)
    flags.extend(("--receipt",ws.put("change",result),"--receipt-pin",result["sha256"]))
    def forbidden(*args,**kwargs):
        pytest.fail("unexpected original study or reference access")
    monkeypatch.setattr(cli,"_pre_inputs",forbidden)
    monkeypatch.setattr(cli,"_reference_inputs",forbidden)
    ws.refuse("verify-change",flags)


@pytest.mark.parametrize("action",["compare-references","verify-change"])
def test_cli_valid_snapshots_reach_fixed_pair_gate_before_input_access(historical,tmp_path,monkeypatch,action):
    ws=Workspace(tmp_path)
    flags=cli_flags(ws,historical)
    if action=="verify-change":
        receipt=historical[-1]
        flags.extend(("--receipt",ws.put("change",receipt),"--receipt-pin",receipt["sha256"]))
    seen=[]
    def track(*args):
        seen.append(True)
        raise ValueError("synthetic stop at fixed pair gate")
    monkeypatch.setattr(check,"check_pair",track)
    monkeypatch.setattr(cli,"_pre_inputs",lambda *a,**k:pytest.fail("unexpected raw input"))
    ws.refuse(action,flags)
    assert seen==[True]
