"""Detached metric arithmetic and roster consistency, independent of IO.

Synthetic summaries are built with the existing native report kernels,
not hand-written metric approximations. The checks here deliberately do
not determine individual clinical labels or the truth of a report.
"""
from collections import Counter
import copy
from itertools import product

import pytest

from caeval import citation_retained_detached_aggregates as check
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_artifacts as artifacts
from caeval import citation_screening_policy as routing
from caeval import citation_research_separation as separation
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_study_export import fixture


MODELS = {"first":{"identity_sha256":d("first")}, "second":{"identity_sha256":d("second")}}
POLICIES = {"all":{"rule":"review_all"}, "single":{"rule":"single_evaluator"}}


def synthetic_bucket(seed=0, empty=False, status="complete"):
    """Build a legitimate native accumulator with a shared reference margin."""
    b=retained._bucket(MODELS,POLICIES)
    if empty:
        return b
    b["reference_states"]["reference_full_roster"]=1
    total=0
    decoded=Counter()
    for di,domain in enumerate(ev.DOMAINS):
        n=1+(seed+di)%5
        b["task_counts"][domain]=n
        total+=n
        for i in range(n):
            ref=ev.REFERENCES[(seed+i)%len(ev.REFERENCES)]
            for mi,ident in enumerate(MODELS):
                pred="unavailable" if status=="not_supplied" else ev.PREDICTIONS[(seed+i+mi)%len(ev.PREDICTIONS)]
                b["evaluators"][ident][domain][ref,pred]+=1
                decoded[ident]+=int(pred!="unavailable")
            b["policies"]["all"][domain][ref,"review"]+=1
            b["policies"]["single"][domain][ref,routing.ROUTES[(seed+i)%len(routing.ROUTES)]]+=1
    for ident in MODELS:
        inv=b["inventories"][ident]
        inv[status]=1
        unavailable=total-decoded[ident]
        missing=total if status=="not_supplied" else min(unavailable,1) if status=="partial_batch" else 0
        inv["missing_attempt_tasks"]=missing
        b["parse"][ident]["decoded"]=decoded[ident]
        b["parse"][ident]["unavailable"]=unavailable-missing
    return b


def pool(*buckets):
    b=retained._bucket(MODELS,POLICIES)
    for x in buckets:
        for field in ("reference_states","task_counts"):
            b[field].update(x[field])
        for field in ("evaluators","policies"):
            for ident in b[field]:
                for domain in ev.DOMAINS:
                    b[field][ident][domain].update(x[field][ident][domain])
        for field in ("inventories","parse"):
            for ident in b[field]:
                b[field][ident].update(x[field][ident])
    return b


def summary(bucket):
    return retained._summary(bucket,MODELS,POLICIES)


def view(buckets):
    return {"overall":summary(pool(*buckets)),
            "by_arm":[{"arm_id":"arm"+str(i),**summary(b)} for i,b in enumerate(buckets)]}


def row(s, ident="first", field="evaluator_results_on_known_task_rosters"):
    key="evaluator_id" if field.startswith("evaluator") or field.startswith("artifact") else "policy_id"
    return next(r for r in s[field] if r[key]==ident)


def metric(s, domain="coverage", ident="first"):
    return row(s,ident)["domains"][domain]


def replace_predictions(s, ident, domain, counter):
    row(s,ident)["domains"][domain]=ev._metrics_counts(counter,sum(counter.values()))


def replace_routes(s, ident, domain, counter):
    row(s,ident,"policy_results_on_known_task_rosters")["domains"][domain]=routing._metric_counts(counter,sum(counter.values()))


def table(s, domain="coverage", ident="first"):
    return Counter({(c["reference"],c["prediction"]):c["count"] for c in metric(s,domain,ident)["reference_prediction_cells"]})


def route_table(s, domain="coverage", ident="single"):
    rows=row(s,ident,"policy_results_on_known_task_rosters")["domains"][domain]["reference_route_cells"]
    return Counter({(c["reference"],c["route"]):c["count"] for c in rows})


def test_native_summary_zero_roster_is_not_missing_reference():
    s=summary(synthetic_bucket(empty=True))
    result=check._summary(s)
    assert result["known"]==0
    assert dict(result["tasks"])=={"coverage":0,"source":0}
    assert set(result["models"])==set(MODELS)
    assert set(result["policies"])==set(POLICIES)


@pytest.mark.parametrize("seed",range(12))
@pytest.mark.parametrize("status",["complete","partial_batch","not_supplied"])
def test_legitimate_native_count_tables_are_accepted(seed,status):
    s=summary(synthetic_bucket(seed,status=status))
    result=check._summary(s)
    assert result["known"]==1
    assert sum(result["tasks"].values())==sum(s["planned_task_counts_on_known_rosters"].values())
    for domain in ev.DOMAINS:
        assert sum(result["references"][domain].values())==result["tasks"][domain]


@pytest.mark.parametrize("seeds",[(0,1),(3,4),(1,3,5),(2,2,2),(4,0,1,3)])
def test_overall_native_metrics_match_exact_arm_sums(seeds):
    v=view([synthetic_bucket(n) for n in seeds])
    overall,arms=check._view(v)
    assert len(arms)==len(seeds)
    assert overall["known"]==len(seeds)


def test_empty_arm_is_kept_in_the_fixed_roster():
    v=view([synthetic_bucket(2),synthetic_bucket(empty=True)])
    overall,arms=check._view(v)
    assert arms=={"arm0","arm1"}
    assert overall["known"]==1


@pytest.mark.parametrize("mutate",[
    lambda v:v.update(planned_task_count=999),
    lambda v:v.update(known_adverse_count=999),
    lambda v:v.update(known_nonadverse_count=True),
    lambda v:v.update(reference_coverage=None),
    lambda v:v["prediction_counts"].update(clear=999),
    lambda v:v["known_reference_metrics"].update(flag_precision=None),
    lambda v:v["all_reference_completion_ranges"].update(flag_precision=None),
    lambda v:v.update(reference_is_not_clinical_ground_truth=False),
    lambda v:v.update(unexpected_field=True),
])
def test_evaluator_metrics_are_recomputed_from_exact_native_cells(mutate):
    s=summary(synthetic_bucket(3))
    mutate(metric(s))
    with pytest.raises(ValueError):
        check._summary(s)


@pytest.mark.parametrize("mutate",[
    lambda v:v["reference_prediction_cells"].pop(),
    lambda v:v["reference_prediction_cells"].append(copy.deepcopy(v["reference_prediction_cells"][0])),
    lambda v:v["reference_prediction_cells"][0].update(reference="unrecognized"),
    lambda v:v["reference_prediction_cells"][0].update(prediction="unrecognized"),
    lambda v:v["reference_prediction_cells"][0].update(reference=[]),
    lambda v:v["reference_prediction_cells"][0].update(count=True),
    lambda v:v["reference_prediction_cells"][0].update(count=-1),
    lambda v:v["reference_prediction_cells"][0].update(count=9999),
    lambda v:v["reference_prediction_cells"][0].update(extra=True),
    lambda v:v["reference_prediction_cells"].reverse(),
])
def test_evaluator_rectangular_table_is_exact_and_canonical(mutate):
    s=summary(synthetic_bucket(3))
    mutate(metric(s))
    with pytest.raises(ValueError):
        check._summary(s)


@pytest.mark.parametrize("mutate",[
    lambda v:v.update(planned_task_count=999),
    lambda v:v["reference_route_cells"].pop(),
    lambda v:v["reference_route_cells"][0].update(route="skip"),
    lambda v:v["reference_route_cells"][0].update(count=False),
    lambda v:v["reference_route_cells"][0].update(count=-1),
    lambda v:v["route_counts"].update(no_review=999),
    lambda v:v["reference_counts"].update(adverse=999),
    lambda v:v.update(review_effectiveness_measured=True),
    lambda v:v.update(actual_clinician_time_measured=True),
    lambda v:v.update(adverse_no_review_count_logical_range={"lower":0,"upper":999}),
])
def test_routing_metrics_recompute_exact_native_table(mutate):
    s=summary(synthetic_bucket(3))
    v=row(s,"single","policy_results_on_known_task_rosters")["domains"]["coverage"]
    mutate(v)
    with pytest.raises(ValueError):
        check._summary(s)


def test_rehashed_native_metric_table_cannot_change_shared_reference_margin():
    s=summary(synthetic_bucket(3))
    c=table(s)
    ref,pred=next(key for key,n in c.items() if n)
    other=next(r for r in ev.REFERENCES if r!=ref)
    c[ref,pred]-=1
    c[other,pred]+=1
    replace_predictions(s,"first","coverage",c)
    with pytest.raises(ValueError,match="reference margins"):
        check._summary(s)


def test_policy_reference_margin_cannot_disagree_with_evaluators():
    s=summary(synthetic_bucket(3))
    c=route_table(s)
    ref,route=next(key for key,n in c.items() if n)
    other=next(r for r in ev.REFERENCES if r!=ref)
    c[ref,route]-=1
    c[other,route]+=1
    replace_routes(s,"single","coverage",c)
    with pytest.raises(ValueError,match="reference margins"):
        check._summary(s)


def test_review_all_rule_cannot_bypass_review_even_with_correct_arithmetic():
    s=summary(synthetic_bucket(3))
    c=route_table(s,ident="all")
    ref,route=next(key for key,n in c.items() if n)
    c[ref,route]-=1
    c[ref,"no_review"]+=1
    replace_routes(s,"all","coverage",c)
    with pytest.raises(ValueError,match="review-all policy bypasses"):
        check._summary(s)


def test_available_prediction_count_cannot_drift_from_decoded_attempts():
    s=summary(synthetic_bucket(2))
    c=table(s)
    ref,pred=next(key for key,n in c.items() if n and key[1]!="unavailable")
    c[ref,pred]-=1
    c[ref,"unavailable"]+=1
    replace_predictions(s,"first","coverage",c)
    with pytest.raises(ValueError,match="decoded and available"):
        check._summary(s)


@pytest.mark.parametrize("mutate",[
    lambda r:r.update(complete_inventories=True),
    lambda r:r.update(complete_inventories=0),
    lambda r:r.update(partial_batch_inventories=1),
    lambda r:r.update(missing_attempt_tasks=999),
    lambda r:r["retained_parse_state_counts"].update(decoded=999),
    lambda r:r["retained_parse_state_counts"].update(unrecognized=1),
    lambda r:r["retained_parse_state_counts"].pop("decoded"),
    lambda r:r["retained_parse_state_counts"].update(unavailable=-1),
])
def test_inventory_counts_reconcile_response_and_task_denominators(mutate):
    s=summary(synthetic_bucket(3))
    mutate(row(s,field="artifact_inventory_by_evaluator"))
    with pytest.raises(ValueError):
        check._summary(s)


@pytest.mark.parametrize("field,key",[
    ("evaluator_results_on_known_task_rosters","evaluator_id"),
    ("policy_results_on_known_task_rosters","policy_id"),
    ("artifact_inventory_by_evaluator","evaluator_id"),
])
def test_duplicate_aggregate_identities_refused(field,key):
    s=summary(synthetic_bucket(2))
    s[field].append(copy.deepcopy(s[field][0]))
    with pytest.raises(ValueError,match="duplicate"):
        check._summary(s)


def test_empty_evaluator_or_policy_roster_refused():
    for field in ("evaluator_results_on_known_task_rosters","policy_results_on_known_task_rosters",
                  "artifact_inventory_by_evaluator"):
        s=summary(synthetic_bucket(2))
        s[field]=[]
        with pytest.raises(ValueError):
            check._summary(s)


def test_duplicate_evaluator_identity_commitment_refused():
    s=summary(synthetic_bucket(2))
    rows=s["evaluator_results_on_known_task_rosters"]
    rows[1]["identity_sha256"]=rows[0]["identity_sha256"]
    with pytest.raises(ValueError,match="duplicate detached evaluator identity"):
        check._summary(s)


def test_arm_metric_can_be_internally_consistent_but_not_add_to_overall():
    v=view([synthetic_bucket(3),synthetic_bucket(2)])
    arm=v["by_arm"][0]
    c=table(arm)
    ref,pred=next(key for key,n in c.items() if n and key[1]!="unavailable")
    other=next(p for p in ev.PREDICTIONS if p not in (pred,"unavailable"))
    c[ref,pred]-=1
    c[ref,other]+=1
    replace_predictions(arm,"first","coverage",c)
    check._summary(arm)
    with pytest.raises(ValueError,match="arm contingency sum"):
        check._view(v)


def test_policy_arm_can_be_internally_consistent_but_not_add_to_overall():
    v=view([synthetic_bucket(3),synthetic_bucket(2)])
    arm=v["by_arm"][0]
    c=route_table(arm)
    ref,route=next(key for key,n in c.items() if n)
    other=next(r for r in routing.ROUTES if r!=route)
    c[ref,route]-=1
    c[ref,other]+=1
    replace_routes(arm,"single","coverage",c)
    check._summary(arm)
    with pytest.raises(ValueError,match="arm contingency sum"):
        check._view(v)


def test_arm_identity_must_match_overall_even_if_metrics_match():
    v=view([synthetic_bucket(3),synthetic_bucket(2)])
    row(v["by_arm"][0])["identity_sha256"]=d("other identity")
    with pytest.raises(ValueError,match="identity roster"):
        check._view(v)


def test_arm_policy_rule_must_match_overall_even_if_metrics_match():
    v=view([synthetic_bucket(3),synthetic_bucket(2)])
    row(v["by_arm"][0],"single","policy_results_on_known_task_rosters")["rule"]="any_flag"
    with pytest.raises(ValueError,match="policy rule roster"):
        check._view(v)


def test_protected_partition_rosters_are_kept_separate():
    a=view([synthetic_bucket(2),synthetic_bucket(3)])
    b=view([synthetic_bucket(empty=True),synthetic_bucket(empty=True)])
    report={"by_partition":[{"partition":"qualification",**a},{"partition":"external",**b}]}
    check.check("protected",{},report)
    for s in [b["overall"],*b["by_arm"]]:
        row(s)["identity_sha256"]=d("unrelated external evaluator")
    with pytest.raises(ValueError,match="identity roster"):
        check.check("protected",{},report)


def test_counter_compatibility_missing_keys_equal_explicit_zeros():
    assert check._same_counts(Counter(a=1,b=0),Counter(a=1))
    assert not check._same_counts(Counter(a=1,b=0),Counter(a=1,b=1))


@pytest.fixture(scope="module",params=["matched","protected"])
def actual(request):
    _,package=fixture(request.param,selected=[])
    f=package["files"]
    return request.param,f["pre_reference_lock"]["payload"],f["original_report"]["payload"]


def test_actual_native_report_fixture_passes_aggregate_check(actual):
    scope,lock,report=actual
    check.check(scope,lock,report)


def test_actual_native_report_fixture_rejects_changed_derived_metrics(actual):
    scope,lock,report=actual
    changed=copy.deepcopy(report)
    v=changed if scope=="matched" else next(x for x in changed["by_partition"] if x["children"])
    r=v["overall"]["evaluator_results_on_known_task_rosters"][0]["domains"]["coverage"]
    r["known_adverse_clear_count"]+=1
    with pytest.raises(ValueError,match="native count table"):
        check.check(scope,lock,changed)


def test_actual_matched_lock_refuses_unknown_inventory_status(actual):
    scope,lock,report=actual
    if scope!="matched":
        pytest.skip("protected lock intentionally has no evaluator-level inventory")
    changed=copy.deepcopy(lock)
    first=next(r for r in changed["cells"] if r["evaluators"])
    first["evaluators"][0]["attempt_inventory_status"]="invented"
    with pytest.raises(ValueError,match="unknown detached lock inventory"):
        check.check(scope,changed,report)


def test_actual_matched_lock_refuses_unrelated_artifact_counter(actual):
    scope,lock,report=actual
    if scope!="matched":
        pytest.skip("protected lock intentionally has no evaluator-level inventory")
    changed=copy.deepcopy(lock)
    supplied=next(e for r in changed["cells"] if r["evaluators"] for e in r["evaluators"]
                  if e["parse_state_counts"] and e["parse_state_counts"]["decoded"]>0)
    supplied["parse_state_counts"]["decoded"]-=1
    supplied["parse_state_counts"]["invalid_json"]+=1
    with pytest.raises(ValueError,match="artifact counts differ from matched lock"):
        check.check(scope,changed,report)
