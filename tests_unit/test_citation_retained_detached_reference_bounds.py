"""Detached reference capacity constraints, using native metric tables.

The small exhaustive oracle enumerates actual assignments to fixed
task rosters. It does not interpret physician agreement as truth or
assert that the detached transport exposes individual predictions.
"""
from collections import Counter
import copy
from itertools import product

import pytest

from caeval import citation_retained_detached_reference_bounds as bounds
from caeval import citation_evaluator_comparison as ev
from caeval import citation_screening_policy as routing
from caeval import citation_retained_detached_aggregates as aggregates
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_retained_study_export import fixture
from tests_unit.test_citation_retained_detached_aggregates import (
    synthetic_bucket, summary, table, route_table, replace_predictions,
    replace_routes, MODELS, POLICIES,
)


D = ev.DOMAINS
CATEGORIES = (("unknown", "flag"), ("unknown", "unavailable"),
              ("adverse", "flag"), ("adverse", "unavailable"))


def domains(a,b):
    return dict(zip(D,(a,b)))


def capacity(counts,decoded):
    lows,highs=zip(*(bounds._availability_interval(counts,decoded,d) for d in D))
    return decoded,dict(zip(D,lows)),dict(zip(D,highs))


def contingency(rows):
    return {d:Counter(dict(zip(CATEGORIES,row))) for d,row in zip(D,rows)}


def possible_rows(n):
    for ua in range(n+1):
        for uu in range(n-ua+1):
            for ka in range(n-ua-uu+1):
                yield (ua,uu,ka,n-ua-uu-ka)


def oracle(a,s,da,ds):
    """Enumerate per-domain decoded totals and labels of supplied cells."""
    out=set()
    for x in range(a[0]+1):
        ax=(x,da-x)
        if not 0<=ax[1]<=a[1]:
            continue
        for y in range(s[0]+1):
            sy=(y,ds-y)
            if not 0<=sy[1]<=s[1]:
                continue
            for ua in product(*(range(v+1) for v in sy)):
                for uu in product(*(range(s[i]-sy[i]+1) for i in range(2))):
                    out.add(tuple((ax[i]+ua[i],a[i]-ax[i]+uu[i],sy[i]-ua[i],
                                   s[i]-sy[i]-uu[i]) for i in range(2)))
    return out


@pytest.mark.parametrize("a",list(product(range(2),repeat=2)))
@pytest.mark.parametrize("s",list(product(range(2),repeat=2)))
def test_exact_small_capacity_feasibility_matches_assignment_oracle(a,s):
    ac,sc=domains(*a),domains(*s)
    for da in range(sum(a)+1):
        for ds in range(sum(s)+1):
            expected=oracle(a,s,da,ds)
            for rows in product(*(possible_rows(a[i]+s[i]) for i in range(2))):
                assert bounds._split_feasible(ac,sc,capacity(ac,da),capacity(sc,ds),
                                              contingency(rows)) == (rows in expected)


@pytest.mark.parametrize("counts",list(product(range(5),repeat=2)))
def test_availability_interval_is_sharp_for_every_small_cell(counts):
    tasks=domains(*counts)
    for decoded in range(sum(counts)+1):
        assignments=[(x,decoded-x) for x in range(counts[0]+1) if 0<=decoded-x<=counts[1]]
        for i,domain in enumerate(D):
            values={row[i] for row in assignments}
            low,high=bounds._availability_interval(tasks,decoded,domain)
            assert values==set(range(low,high+1))


@pytest.mark.parametrize("decoded",[-1,True,3,1.0,None])
def test_invalid_decoded_attempt_count_is_refused(decoded):
    with pytest.raises(ValueError):
        bounds._availability_interval(domains(1,1),decoded,D[0])


def test_absent_decoded_cannot_be_reassigned_to_known_reference_row():
    a,s=domains(1,0),domains(1,0)
    # Aggregate decoded count is correct, and one unknown label exists.
    # But only the absent-reference cell decoded a prediction; placing
    # the sole decoded prediction on a known reference is impossible.
    tables=contingency(((0,1,1,0),(0,0,0,0)))
    assert not bounds._split_feasible(a,s,capacity(a,1),capacity(s,0),tables)
    assert bounds._split_feasible(a,s,capacity(a,0),capacity(s,1),tables)


def test_absent_unavailable_cannot_be_reassigned_to_known_reference_row():
    a,s=domains(1,0),domains(1,0)
    tables=contingency(((1,0,0,1),(0,0,0,0)))
    assert not bounds._split_feasible(a,s,capacity(a,0),capacity(s,1),tables)
    assert bounds._split_feasible(a,s,capacity(a,1),capacity(s,0),tables)


def test_domain_capacity_prevents_cross_domain_substitution():
    a,s=domains(1,0),domains(0,1)
    tables=contingency(((0,1,0,0),(1,0,0,0)))
    assert not bounds._split_feasible(a,s,capacity(a,1),capacity(s,0),tables)
    assert bounds._split_feasible(a,s,capacity(a,0),capacity(s,1),tables)


def test_both_domain_local_intervals_can_be_nonempty_but_joint_total_impossible():
    a,s=domains(1,1),domains(1,1)
    # Both domains require an absent decoded task, while the locked
    # absent cell has only one decoded task in total.
    tables=contingency(((1,0,0,1),(1,0,0,1)))
    assert not bounds._split_feasible(a,s,capacity(a,1),capacity(s,1),tables)
    assert bounds._split_feasible(a,s,capacity(a,2),capacity(s,0),tables)


def test_available_abstentions_are_not_missing_outputs():
    a,s=domains(1,0),domains(0,0)
    for pred in ("flag","clear","abstain"):
        tables={D[0]:Counter({("unknown",pred):1}),D[1]:Counter()}
        assert bounds._split_feasible(a,s,capacity(a,1),capacity(s,0),tables)
        assert not bounds._split_feasible(a,s,capacity(a,0),capacity(s,0),tables)


def cell(unit,reference,counts,arm="a"):
    return {"unit_id":unit,"arm_id":arm,"group_id":unit,"reference_status":reference,
            "planned_task_counts":counts}


def locked_row(row,decoded):
    parse=None if decoded is None else {"decoded":decoded}
    return {"unit_id":row["unit_id"],"arm_id":row["arm_id"],"evaluators":[
        {"evaluator_id":"first","parse_state_counts":parse}]}


def test_missing_plan_is_not_counted_as_an_empty_reference_cell():
    rows=[cell("u1","reference_not_supplied",domains(1,2)),
          cell("u2","reference_partial",domains(3,4)),
          cell("u3","task_roster_unknown",None),
          cell("u4","reference_full_roster",domains(0,1))]
    a,s=bounds._reference_capacity(rows)
    assert a==Counter(domains(1,2))
    assert s==Counter(domains(3,5))


def test_capacity_uses_per_cell_bounds_not_only_pooled_task_counts():
    # The absent cell that contains coverage tasks has no decoded output.
    # A different absent cell contains only source tasks and has all its
    # output. A pooled two-domain count would lose that constraint.
    rows=[cell("u1","reference_not_supplied",domains(2,0)),
          cell("u2","reference_not_supplied",domains(0,2)),
          cell("u3","reference_full_roster",domains(1,1))]
    locks={(row["unit_id"],row["arm_id"]):locked_row(row,decoded)
           for row,decoded in zip(rows,(None,2,1))}
    actual=bounds._availability_capacity(rows,locks,"first")
    assert actual[True]==(2,Counter(domains(0,2)),Counter(domains(0,2)))
    assert actual[False]==(1,Counter(domains(0,0)),Counter(domains(1,1)))


def test_all_unknown_labels_possible_even_with_full_reference_roster():
    s=summary(synthetic_bucket(1))
    for domain in D:
        for ident in MODELS:
            prev=table(s,domain,ident)
            new=Counter()
            for (_,pred),n in prev.items():
                new["unknown",pred]+=n
            replace_predictions(s,ident,domain,new)
        for ident in POLICIES:
            prev=route_table(s,domain,ident)
            new=Counter()
            for (_,route),n in prev.items():
                new["unknown",route]+=n
            replace_routes(s,ident,domain,new)
    rows=[cell("u","reference_full_roster",s["planned_task_counts_on_known_rosters"])]
    bounds.check_summary(rows,s)


def test_native_consistent_metric_table_cannot_claim_labels_without_reference():
    s=summary(synthetic_bucket(2))
    aggregates._summary(s)
    rows=[cell("u","reference_not_supplied",s["planned_task_counts_on_known_rosters"])]
    with pytest.raises(ValueError,match="supplied reference capacity"):
        bounds.check_summary(rows,s)


def test_protected_scope_does_not_invent_cell_attempt_metadata(monkeypatch):
    s=summary(synthetic_bucket(3))
    rows=[cell("u","reference_full_roster",s["planned_task_counts_on_known_rosters"])]
    monkeypatch.setattr(bounds,"_availability_capacity",
                        lambda *a:pytest.fail("protected lock does not disclose evaluator inventory"))
    bounds.check_summary(rows,s)


@pytest.fixture(scope="module",params=["matched","protected"])
def actual(request):
    _,package=fixture(request.param,selected=[])
    return request.param,package


def test_native_export_passes_reference_capacity_checks(actual):
    scope,package=actual
    files=package["files"]
    bounds.check(scope,files["pre_reference_lock"]["payload"],files["original_report"]["payload"])
    assert export.inspect(package["index"],package["index"]["sha256"],files)["detached_integrity_verified"]


def test_capacity_check_is_called_for_each_partition_and_arm(actual,monkeypatch):
    scope,package=actual
    files=package["files"]
    base=files["original_report"]["payload"]
    seen=[]
    original=bounds.check_summary
    def track(rows,summary,locked=None):
        seen.append((len(rows),locked is None))
        return original(rows,summary,locked)
    monkeypatch.setattr(bounds,"check_summary",track)
    bounds.check(scope,files["pre_reference_lock"]["payload"],base)
    views=[base] if scope=="matched" else base["by_partition"]
    assert len(seen)==sum(1+len(view["by_arm"]) for view in views)
    assert all(protected==(scope=="protected") for _,protected in seen)


def test_in_memory_inspection_uses_reference_capacity_check(actual,monkeypatch):
    scope,package=actual
    called=[]
    original=bounds.check
    def track(scope,lock,report):
        called.append(scope)
        return original(scope,lock,report)
    monkeypatch.setattr(bounds,"check",track)
    export.inspect(package["index"],package["index"]["sha256"],package["files"])
    assert called==[scope]


def multi_cell_capacity(cells):
    total=0
    low,high=Counter(),Counter()
    for counts,decoded in cells:
        n,l,h=capacity(domains(*counts),decoded)
        total+=n
        low.update(l)
        high.update(h)
    return total,low,high


def summed_counts(cells):
    return domains(*(sum(c[i] for c,_ in cells) for i in range(2)))


def decoded_rosters(cells):
    choices=[]
    for counts,decoded in cells:
        choices.append([(x,decoded-x) for x in range(counts[0]+1)
                        if 0<=decoded-x<=counts[1]])
    return {tuple(sum(row[i] for row in selected) for i in range(2))
            for selected in product(*choices)}


def multi_cell_oracle(absent,supplied):
    at=summed_counts(absent)
    st=summed_counts(supplied)
    results=set()
    for a in decoded_rosters(absent):
        for s in decoded_rosters(supplied):
            for ua in product(*(range(v+1) for v in s)):
                for uu in product(*(range(st[d]-s[i]+1) for i,d in enumerate(D))):
                    results.add(tuple((a[i]+ua[i],at[d]-a[i]+uu[i],s[i]-ua[i],
                                       st[d]-s[i]-uu[i]) for i,d in enumerate(D)))
    return results


@pytest.mark.parametrize("absent,supplied",[
    ([((1,0),0),((0,1),1)],[((1,1),1)]),
    ([((1,1),1),((1,1),1)],[((1,0),1),((0,1),0)]),
    ([((2,0),1),((0,2),1)],[((1,1),2)]),
    ([((0,0),0),((1,1),0)],[((2,0),1),((0,1),1)]),
    ([],[((1,1),2),((1,0),0)]),
    ([((1,1),1),((1,0),0)],[]),
    ([((0,0),0)],[((0,0),0)]),
])
def test_multicell_interval_feasibility_matches_explicit_per_cell_oracle(absent,supplied):
    at,st=summed_counts(absent),summed_counts(supplied)
    ac,sc=multi_cell_capacity(absent),multi_cell_capacity(supplied)
    expected=multi_cell_oracle(absent,supplied)
    for rows in product(*(possible_rows(at[d]+st[d]) for d in D)):
        assert bounds._split_feasible(at,st,ac,sc,contingency(rows))==(rows in expected)


def test_empty_available_cell_is_distinct_from_unknown_task_roster():
    rows=[cell("u1","reference_not_supplied",domains(0,0)),
          cell("u2","task_roster_unknown",None)]
    locks={("u1","a"):locked_row(rows[0],0)}
    result=bounds._availability_capacity(rows,locks,"first")
    assert result[True][0]==0
    assert result[False][0]==0
    assert sum(result[True][1].values())==0


def test_capacity_does_not_read_unknown_roster_evaluator_metadata():
    rows=[cell("u","task_roster_unknown",None)]
    assert bounds._availability_capacity(rows,{},"first")=={
        False:(0,Counter(),Counter()), True:(0,Counter(),Counter())}


def test_per_cell_decoded_capacity_is_evaluator_specific():
    row=cell("u","reference_not_supplied",domains(2,1))
    first=locked_row(row,1)
    first["evaluators"].append({"evaluator_id":"second","parse_state_counts":{"decoded":3}})
    locks={("u","a"):first}
    a=bounds._availability_capacity([row],locks,"first")[True]
    b=bounds._availability_capacity([row],locks,"second")[True]
    assert a[0]==1 and b[0]==3
    assert a[1]==Counter(domains(0,0))
    assert b[1]==Counter(domains(2,1))


def test_absent_reference_capacity_can_differ_between_arms():
    a=cell("u","reference_not_supplied",domains(2,1),arm="a")
    b=cell("u","reference_full_roster",domains(2,1),arm="b")
    first=bounds._reference_capacity([a])
    second=bounds._reference_capacity([b])
    assert first[0]==second[1]==Counter(domains(2,1))
    assert sum(first[1].values())==sum(second[0].values())==0


def test_all_missing_attempts_remain_unknown_reference_unavailable():
    a,s=domains(3,2),domains(0,0)
    tables=contingency(((0,3,0,0),(0,2,0,0)))
    assert bounds._split_feasible(a,s,capacity(a,0),capacity(s,0),tables)
    assert not bounds._split_feasible(a,s,capacity(a,1),capacity(s,0),tables)
