"""Combined-domain bounds on detached group-routing histograms.

Native OR convolution is the oracle for valid group allocations. Marginal
feasibility checks are necessary, not a reconstruction of omitted groups.
"""
from collections import Counter
import copy
from itertools import combinations_with_replacement, permutations, product
import random

import pytest

from caeval import citation_retained_detached_routing as check
from caeval import citation_retained_group_routing as native
from tests_unit.test_citation_retained_detached_routing import actual, views


def test_empty_domain_rosters_have_empty_combined_roster():
    check._combine_distributions(Counter(), Counter(), Counter())


@pytest.mark.parametrize("a,b", list(product(range(1,16), repeat=2)))
def test_one_group_combined_mask_is_exact_native_convolution(a,b):
    expected = native._combine(a,b)
    check._combine_distributions(Counter({a:1}), Counter({b:1}), Counter({expected:1}))
    wrong = 1 if expected != 1 else 2
    with pytest.raises(ValueError):
        check._combine_distributions(Counter({a:1}), Counter({b:1}), Counter({wrong:1}))


def test_valid_allocations_for_small_rosters_are_never_rejected():
    # Keep this deterministic and bounded; the full matrix already
    # contains many replay-heavy tests.
    masks = (1,2,4,8,15)
    for a in combinations_with_replacement(masks,2):
        for b in combinations_with_replacement(masks,2):
            for order in set(permutations(b)):
                c = Counter(native._combine(x,y) for x,y in zip(a,order))
                check._combine_distributions(Counter(a), Counter(b), c)


@pytest.mark.parametrize("seed", range(20))
def test_larger_native_allocations_pass_necessary_marginal_checks(seed):
    rng = random.Random(seed)
    left = [rng.randrange(1,16) for _ in range(25)]
    right = [rng.randrange(1,16) for _ in left]
    combined = Counter(native._combine(a,b) for a,b in zip(left,right))
    check._combine_distributions(Counter(left), Counter(right), combined)


def test_separate_mask_bounds_can_pass_when_pairwise_support_is_impossible():
    left, right, combined = Counter([1,2]), Counter([1,4]), Counter([1,2])
    supports, low, high = check._supports(left,right,combined)
    assert all(low[m] <= combined[m] <= high[m] for m in range(1,16))
    assert not check._transport_possible(left,right,supports[0])
    with pytest.raises(ValueError, match="incompatible pairwise margins"):
        check._combine_distributions(left,right,combined)


def test_unequal_total_group_denominators_refused():
    with pytest.raises(ValueError, match="denominator"):
        check._combine_distributions(Counter({1:2}), Counter({1:1}), Counter({1:2}))


def test_transport_reassigns_earlier_flow_when_greedy_path_is_blocked():
    assert check._transport_possible(Counter({1:1,2:1}), Counter({3:1,4:1}),
                                    {(1,3),(1,4),(2,3)})
    assert not check._transport_possible(Counter({1:1,2:1}), Counter({3:1,4:1}),
                                        {(1,3),(2,3)})


def test_transport_capacity_is_not_expanded_into_one_node_per_group():
    assert check._transport_possible(Counter({1:5000,2:2000}), Counter({3:2000,4:5000}),
                                    {(1,3),(1,4),(2,3)})


def test_transport_against_exact_small_bipartite_assignment_oracle():
    a,b = (1,2,3),(4,5,6)
    edges = list(product(a,b))
    for mask in range(1<<len(edges)):
        allowed = {edge for i,edge in enumerate(edges) if mask & (1<<i)}
        expected = any(all((x,y) in allowed for x,y in zip(a,p)) for p in permutations(b))
        assert check._transport_possible(Counter(a),Counter(b),allowed) == expected


def test_transport_respects_repeated_capacity():
    a,b = (1,1,2),(3,4,4)
    for mask in range(16):
        edges = list(product((1,2),(3,4)))
        allowed = {edge for i,edge in enumerate(edges) if mask & (1<<i)}
        expected = any(all((x,y) in allowed for x,y in zip(a,p)) for p in set(permutations(b)))
        assert check._transport_possible(Counter(a),Counter(b),allowed) == expected


def test_union_counts_are_valid_for_every_small_set_pair():
    universe = set(range(4))
    sets = [{i for i in universe if mask & (1<<i)} for mask in range(16)]
    for a,b in product(sets,repeat=2):
        for minimum in range(len(a & b)+1):
            check._union_count(len(a),len(b),len(a | b),4,minimum)


@pytest.mark.parametrize("values", [(2,3,1,4,0),(2,3,6,6,0),(2,3,5,5,1),(3,3,5,5,2)])
def test_impossible_union_count_refused(values):
    with pytest.raises(ValueError, match="union denominator"):
        check._union_count(*values)


def test_missing_roster_groups_are_shared_by_both_outer_upper_event_sets():
    check._union_count(3,3,4,5,2)
    with pytest.raises(ValueError):
        check._union_count(3,3,5,5,2)


def test_native_fixture_combined_domains_reconcile(actual):
    routing, base = views(actual)
    check.check(routing,base)


def test_combined_group_route_count_must_not_omit_any_component_domain(actual):
    routing,base = views(actual)
    changed = copy.deepcopy(routing)
    arm = next((v for v in changed["by_target_arm"] if v["domains"]["combined"]["known_task_count"]),None)
    if arm is None:
        pytest.skip("fixture has no known tasks in selected view")
    domains = arm["domains"]
    rows = [domains[d]["policy_results"][0] for d in native.DOMAINS]
    route = next((r for r,n in rows[0]["groups_with_at_least_one_known_task_routed"].items() if n),None)
    if route is None:
        pytest.skip("fixture has no first-domain routes")
    rows[2]["groups_with_at_least_one_known_task_routed"][route] = 0
    with pytest.raises(ValueError, match="combined routing union"):
        check._arm_domain_union(arm,arm["planned_declared_group_count"],
                                arm["planned_declared_group_count"]-arm["groups_with_complete_response_task_rosters"])
