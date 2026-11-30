"""Detached routing counts and mask distributions use the original kernels."""
import copy
from collections import Counter
from itertools import combinations, combinations_with_replacement

import pytest

from caeval import citation_retained_detached_routing as check
from caeval import citation_retained_group_routing as native
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_retained_study_export import fixture


def oracle(roster, missing):
    """Enumerate actual placements of missing groups, not closure counts."""
    return {tuple(sorted(native._outer(mask, i in selected) for i, mask in enumerate(roster)))
            for indices in combinations(range(len(roster)), missing) for selected in [set(indices)]}


def test_outer_distribution_matches_explicit_allocation_oracle():
    # Keep the repository suite bounded. Larger exhaustive enumerations
    # are useful separately, but should not repeatedly delay all of CI.
    for n in range(3):
        rosters=list(combinations_with_replacement(range(1,16),n))
        for roster in rosters:
            known=Counter(roster)
            for missing in range(n+1):
                expected=oracle(roster,missing)
                for candidate in rosters:
                    try:
                        check._outer_distribution(known,Counter(candidate),missing)
                        accepted=True
                    except ValueError:
                        accepted=False
                    assert accepted == (candidate in expected)


@pytest.mark.parametrize("mask",range(1,16))
def test_exact_native_distribution_roundtrip(mask):
    rows=native._distribution(Counter({mask:2}))
    assert check._distribution(rows,2)==Counter({mask:2})


@pytest.mark.parametrize("mask",range(1,16))
def test_matched_arm_masks_must_be_cartesian(mask):
    states=native._states(mask)
    expected={(a|b) for a in {s&1 for s in states} for b in {s&2 for s in states}}
    rows=native._distribution(Counter({mask:1}))
    if set(states)==expected:
        assert check._distribution(rows,1,cartesian=True)==Counter({mask:1})
    else:
        with pytest.raises(ValueError,match="not Cartesian"):
            check._distribution(rows,1,cartesian=True)


@pytest.mark.parametrize("mutate",[
    lambda r:r.append(copy.deepcopy(r[0])),
    lambda r:r.pop(),
    lambda r:r[0].update(group_count=True),
    lambda r:r[0].update(group_count=0),
    lambda r:r[0].update(group_count=9),
    lambda r:r[0]["attainable_event_pairs"].append(copy.deepcopy(r[0]["attainable_event_pairs"][0])),
    lambda r:r[0]["attainable_event_pairs"][0].update(first=1),
    lambda r:r[0]["attainable_event_pairs"].clear(),
    lambda r:r.reverse(),
])
def test_malformed_mask_distribution_refused(mutate):
    rows=native._distribution(Counter({1:1,15:1}))
    mutate(rows)
    with pytest.raises(ValueError):
        check._distribution(rows,2)


@pytest.fixture(scope="module",params=["matched","protected"])
def actual(request):
    _,package=fixture(request.param,selected=["group_routing"])
    files=package["files"]
    return request.param,files,package["index"]


def views(actual):
    scope,files,_=actual
    report=files["original_report"]["payload"]
    routing=files["group_routing"]["payload"]
    if scope=="matched":
        return routing,report
    base=next(row for row in report["by_partition"] if row["children"])
    return next(row for row in routing["by_partition"] if row["partition"]==base["partition"]),base


def arm(v):
    return v["by_target_arm"][0]


def policy(v):
    return arm(v)["domains"]["coverage"]["policy_results"][0]


def pair(v):
    return arm(v)["domains"]["coverage"]["paired_policy_results"][0]


def matched(v):
    return v["matched_target_arm_diagnostics"][0]


def test_real_native_group_routing_projection_is_accepted(actual):
    scope,files,index=actual
    v,b=views(actual)
    check.check(v,b)
    receipt=export.inspect(index,index["sha256"],files)
    assert receipt["detached_integrity_verified"]
    assert not receipt["original_bundle_independently_replayed"]


@pytest.mark.parametrize("mutate",[
    lambda v:v["by_target_arm"].pop(),
    lambda v:v["by_target_arm"].append(copy.deepcopy(v["by_target_arm"][0])),
    lambda v:arm(v).update(planned_declared_group_count=999),
    lambda v:arm(v).update(planned_response_cell_count=999),
    lambda v:arm(v).update(response_cells_with_known_task_roster=999),
    lambda v:arm(v).update(groups_with_complete_response_task_rosters=999),
    lambda v:arm(v).update(groups_with_no_known_response_task_roster=999),
    lambda v:arm(v)["domains"]["coverage"].update(known_task_count=999),
    lambda v:arm(v)["domains"]["coverage"]["policy_results"].pop(),
    lambda v:arm(v)["domains"]["coverage"]["paired_policy_results"].pop(),
    lambda v:policy(v)["known_task_route_counts"].update(review=999),
    lambda v:policy(v)["groups_with_at_least_one_known_task_routed"].update(review=999),
    lambda v:policy(v).update(actual_clinician_minutes_measured=True),
    lambda v:policy(v).update(groups_with_unknown_response_task_roster=999),
    lambda v:policy(v)["events"].pop(),
    lambda v:policy(v)["events"][0].update(groups_with_event_established_on_known_tasks=999),
    lambda v:policy(v)["events"][0].update(groups_with_uncertain_event_on_known_tasks=999),
    lambda v:policy(v)["events"][0].update(groups_with_event_excluded_on_complete_task_rosters=999),
    lambda v:policy(v)["events"][0]["known_task_roster_logical_range"].update(lower_count=-1),
    lambda v:policy(v)["events"][0]["all_planned_group_conservative_outer_range"].update(upper_count=999),
    lambda v:pair(v)["events"][0].update(direction_is_not_policy_ranking=False),
    lambda v:pair(v)["events"][0]["known_task_roster_state_distribution"].clear(),
    lambda v:pair(v)["events"][0]["all_planned_group_second_minus_first_outer_range"].update(upper_count=999),
    lambda v:v["matched_target_arm_diagnostics"].pop(),
    lambda v:matched(v).update(causal_comparison_established=True),
    lambda v:matched(v).update(planned_matched_group_count=999),
    lambda v:matched(v)["domains"]["coverage"][0]["events"][0].update(shared_reference_labels_assumed_across_arms=True),
    lambda v:matched(v)["domains"]["coverage"][0]["events"][0].update(direction_is_not_model_ranking=False),
    lambda v:matched(v)["domains"]["coverage"][0]["events"][0].update(matched_groups_with_complete_both_arm_task_rosters=999),
])
def test_detached_native_group_routing_projection_refuses_count_drift(actual,mutate):
    v,b=views(actual)
    changed=copy.deepcopy(v)
    mutate(changed)
    with pytest.raises(ValueError):
        check.check(changed,b)


def test_paired_contrast_recomputed_from_disclosed_masks():
    n=2
    counts=Counter({1:1,8:1})
    distribution=native._distribution(counts)
    row={"known_task_roster_state_distribution":distribution,
         "all_planned_group_outer_state_distribution":distribution,
         "known_task_roster_second_minus_first":native._range(0,0,n),
         "all_planned_group_second_minus_first_outer_range":native._range(0,0,n)}
    expected=((1,1),(1,1))
    check._paired(row,n,expected,expected,missing=0)
    changed=copy.deepcopy(row)
    changed["known_task_roster_second_minus_first"]=native._range(-1,1,n)
    with pytest.raises(ValueError,match="paired contrast"):
        check._paired(changed,n,expected,expected,missing=0)


def test_paired_margins_cannot_be_substituted_by_consistent_but_different_mask():
    n=1
    counts=Counter({8:1})
    row={"known_task_roster_state_distribution":native._distribution(counts),
         "all_planned_group_outer_state_distribution":native._distribution(counts),
         "known_task_roster_second_minus_first":native._range(0,0,n),
         "all_planned_group_second_minus_first_outer_range":native._range(0,0,n)}
    # Both-present and both-absent have the same contrast. The original
    # per-policy event margin is still required.
    with pytest.raises(ValueError,match="marginal event bounds"):
        check._paired(row,n,((0,0),(0,0)),((0,0),(0,0)),missing=0)


def test_union_count_matches_explicit_finite_set_oracle():
    # Exhaustive finite group rosters, including the zero denominator.
    # This verifies the arithmetic bound, not a clinical estimator.
    for n in range(6):
        masks=range(1<<n)
        attainable={}
        for a in masks:
            for b in masks:
                first=sum(bool(a & (1<<i)) for i in range(n))
                second=sum(bool(b & (1<<i)) for i in range(n))
                combined=sum(bool((a|b) & (1<<i)) for i in range(n))
                attainable.setdefault((first,second),set()).add(combined)
        for first in range(n+1):
            for second in range(n+1):
                for combined in range(n+1):
                    try:
                        check._union_count(first,second,combined,n)
                        accepted=True
                    except ValueError:
                        accepted=False
                    assert accepted == (combined in attainable[first,second])


@pytest.mark.parametrize("values",[
    (True,0,1,1),(0,True,1,1),(1,0,True,1),
    (-1,0,0,1),(0,-1,0,1),(0,0,-1,1),
    (2,0,1,1),(0,2,1,1),(1,1,2,1),
    (0,0,1,1),(1,0,0,1),
])
def test_union_count_refuses_invalid_or_incompatible_margins(values):
    with pytest.raises(ValueError):
        check._union_count(*values)


def combined_fixture():
    # Each domain has an explicitly constructed group membership set.
    # Only the cardinalities, not the sets, are supplied to the checker.
    groups=set(range(5))
    policy_ids=("first","second")
    route_groups={}
    bounds={}
    for i,ident in enumerate(policy_ids):
        for route_index,route in enumerate(check.routing.ROUTES):
            coverage={(i+route_index)%5,(i+route_index+1)%5}
            source={(i+route_index+1)%5,(i+route_index+3)%5}
            for domain,items in (("coverage",coverage),("source",source),
                                 ("combined",coverage|source)):
                route_groups.setdefault((domain,ident),{})[route]=len(items)
        for event_index,event in enumerate(native.EVENTS):
            coverage_low={(event_index+i)%5}
            source_low={(event_index+i+1)%5}
            coverage_high=coverage_low|{(event_index+i+2)%5}
            source_high=source_low|{(event_index+i+3)%5}
            # Missing roster closure only expands possible event sets.
            missing={4}
            for domain,lo,hi in (
                ("coverage",coverage_low,coverage_high),
                ("source",source_low,source_high),
                ("combined",coverage_low|source_low,coverage_high|source_high),
            ):
                bounds[domain,ident,event]=((len(lo),len(hi)),
                                             (len(lo),len(hi|missing)))
    return len(groups),policy_ids,route_groups,bounds


def test_combined_group_margins_accept_exact_set_construction():
    check._combined_groups(*combined_fixture())


@pytest.mark.parametrize("ident",["first","second"])
@pytest.mark.parametrize("route",check.routing.ROUTES)
@pytest.mark.parametrize("value",[1,5])
def test_combined_route_group_counts_refuse_impossible_overlap(ident,route,value):
    n,policies,groups,bounds=combined_fixture()
    groups["combined",ident][route]=value
    with pytest.raises(ValueError,match="combined domain group union"):
        check._combined_groups(n,policies,groups,bounds)


@pytest.mark.parametrize("event",native.EVENTS)
@pytest.mark.parametrize("roster",range(2))
def test_combined_event_established_count_cannot_drop_known_group(event,roster):
    n,policies,groups,bounds=combined_fixture()
    values=[list(row) for row in bounds["combined","first",event]]
    values[roster][0]=0
    bounds["combined","first",event]=tuple(tuple(row) for row in values)
    with pytest.raises(ValueError,match="combined domain group union"):
        check._combined_groups(n,policies,groups,bounds)


@pytest.mark.parametrize("event",native.EVENTS)
def test_combined_event_possible_count_cannot_invent_groups(event):
    n,policies,groups,bounds=combined_fixture()
    values=[list(row) for row in bounds["combined","first",event]]
    values[0][1]=5  # two original domains each permit only two groups
    bounds["combined","first",event]=tuple(tuple(row) for row in values)
    with pytest.raises(ValueError,match="combined domain group union"):
        check._combined_groups(n,policies,groups,bounds)


def test_combined_zero_known_domain_does_not_discard_outer_missing_roster():
    n=3
    policies=["first"]
    route_groups={}
    bounds={}
    for domain in native.DOMAINS:
        route_groups[domain,"first"]={route:0 for route in check.routing.ROUTES}
        for event in native.EVENTS:
            bounds[domain,"first",event]=((0,0),(0,2))
    check._combined_groups(n,policies,route_groups,bounds)
    for event in native.EVENTS:
        bounds["combined","first",event]=((0,0),(0,1))
    with pytest.raises(ValueError,match="combined domain group union"):
        check._combined_groups(n,policies,route_groups,bounds)


def test_combined_empty_group_roster_is_exact():
    policies=["first"]
    route_groups={(domain,"first"):{route:0 for route in check.routing.ROUTES}
                  for domain in native.DOMAINS}
    bounds={(domain,"first",event):((0,0),(0,0))
            for domain in native.DOMAINS for event in native.EVENTS}
    check._combined_groups(0,policies,route_groups,bounds)


@pytest.mark.parametrize("domain",native.DOMAINS)
def test_routing_task_denominator_rejects_boolean_even_when_equal(actual,domain):
    v,b=views(actual)
    changed=copy.deepcopy(v)
    # Locate a count that would otherwise compare equal to a boolean.
    target=next((row["domains"][domain] for row in changed["by_target_arm"]
                 if row["domains"][domain]["known_task_count"] in (0,1)),None)
    if target is None:
        pytest.skip("fixture has no zero/one task domain")
    target["known_task_count"]=bool(target["known_task_count"])
    with pytest.raises(ValueError,match="task denominator"):
        check.check(changed,b)
