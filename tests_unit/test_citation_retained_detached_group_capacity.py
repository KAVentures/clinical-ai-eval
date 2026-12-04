"""Group occupancy bounds checked against enumerated native allocations."""
from collections import Counter
import copy
from itertools import product
import random

import pytest

from caeval import citation_retained_detached_group_capacity as capacity
from caeval import citation_retained_group_routing as native
from caeval import citation_screening_policy as routing
from caeval import citation_evaluator_comparison as ev
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_retained_study_export import fixture


def test_exact_capacity_ranges_match_all_small_subsets():
    for counts in product(range(4),repeat=4):
        profile=capacity.Capacity(counts)
        seen={}
        for chosen in product(*(range(n+1) for n in counts)):
            seen.setdefault(sum(chosen),set()).add(sum(n>0 for n in chosen))
        for tasks,groups in seen.items():
            low,high=profile.range(tasks)
            assert groups==set(range(low,high+1))
            for n in range(len(counts)+1):
                if n in groups:
                    profile.check(tasks,n)
                else:
                    with pytest.raises(ValueError):
                        profile.check(tasks,n)


@pytest.mark.parametrize("counts",[(1,1,1),(3,2,1),(9,2,0),(0,0,0),()])
def test_zero_task_count_is_always_zero_known_occupied_groups(counts):
    profile=capacity.Capacity(counts)
    assert profile.range(0)==(0,0)
    assert profile.total==sum(counts)
    assert profile.nonempty==sum(n>0 for n in counts)


@pytest.mark.parametrize("counts",[[-1],[True],[1,False],[1.0],[None]])
def test_capacity_rejects_noncanonical_counts(counts):
    with pytest.raises(ValueError):
        capacity.Capacity(counts)


@pytest.mark.parametrize("tasks",[-1,True,10,None,1.0])
def test_capacity_rejects_invalid_requested_task_count(tasks):
    with pytest.raises(ValueError):
        capacity.Capacity([2,3]).range(tasks)


def test_capacity_prefix_preserves_exact_largest_group_bounds():
    profile=capacity.Capacity([1,0,4,2,5])
    assert profile.prefix==(0,5,9,11,12)
    assert profile.range(6)==(2,4)
    assert profile.range(11)==(3,4)
    assert profile.range(12)==(4,4)


def test_category_occupancy_limit_is_limited_by_both_tasks_and_route_taxonomy():
    profile=capacity.Capacity([0,1,1,2,5,9])
    assert profile.occupancy_limit(1)==5
    assert profile.occupancy_limit(2)==8
    assert profile.occupancy_limit(3)==10


def cell(unit,group,counts,reference="reference_full_roster"):
    return {"unit_id":unit,"group_id":group,"arm_id":"arm","reference_status":reference,
            "planned_task_counts":counts}


def test_group_profile_coalesces_multiple_cells_and_keeps_reference_capacity_separate():
    rows=[
        cell("u1","g1",{"coverage":2,"source":1}),
        cell("u2","g1",{"coverage":3,"source":0},"reference_not_supplied"),
        cell("u3","g2",None,"task_roster_unknown"),
        cell("u4","g3",{"coverage":0,"source":4},"reference_partial"),
        cell("u5","g4",{"coverage":0,"source":0},"reference_not_supplied"),
    ]
    profiles=capacity._profiles(rows)
    all_tasks,supplied,absent=profiles["coverage"]
    assert all_tasks.counts==(5,)
    assert supplied.counts==(2,)
    assert absent.counts==(3,)
    all_tasks,supplied,absent=profiles["source"]
    assert all_tasks.counts==(4,1)
    assert supplied.counts==(4,1)
    assert absent.counts==()
    all_tasks,supplied,absent=profiles["combined"]
    assert all_tasks.counts==(6,4)
    assert supplied.counts==(4,3)
    assert absent.counts==(3,)


def scenario(groups):
    """Build exact pooled counts and event group occupancy from task rows.

    Each task is (reference_label, route, has_supplied_reference).
    The artificial data represent only possible canonical counts.
    """
    table=Counter()
    all_counts=[]
    supplied_counts=[]
    absent_counts=[]
    route_groups=Counter()
    lower=Counter()
    upper=Counter()
    for tasks in groups:
        table.update((ref,route) for ref,route,_ in tasks)
        all_counts.append(len(tasks))
        supplied_counts.append(sum(has for _,_,has in tasks))
        absent_counts.append(sum(not has for _,_,has in tasks))
        for route in routing.ROUTES:
            route_groups[route]+=any(task[1]==route for task in tasks)
        for event in native.EVENTS:
            ref,route=native._event(event)
            lower[event]+=any(r==ref and t==route for r,t,_ in tasks)
            upper[event]+=any(r in (ref,"unknown") and t==route for r,t,_ in tasks)
    profiles=tuple(capacity.Capacity(v) for v in (all_counts,supplied_counts,absent_counts))
    row={"groups_with_at_least_one_known_task_routed":{r:route_groups[r] for r in routing.ROUTES},
         "events":[{"event":e,"known_task_roster_logical_range":{
             "lower_count":lower[e],"upper_count":upper[e]}} for e in native.EVENTS]}
    return row,table,profiles


@pytest.mark.parametrize("seed",range(30))
def test_realizable_randomized_route_allocations_always_pass(seed):
    rng=random.Random(seed)
    groups=[]
    for _ in range(rng.randrange(12)):
        tasks=[]
        for _ in range(rng.randrange(15)):
            supplied=bool(rng.randrange(2))
            ref=rng.choice(ev.REFERENCES) if supplied else "unknown"
            tasks.append((ref,rng.choice(routing.ROUTES),supplied))
        groups.append(tasks)
    row,table,profiles=scenario(groups)
    capacity.check_policy(row,table,profiles)


def test_route_group_count_cannot_exceed_nonempty_group_roster():
    groups=[[("unknown","review",False)]*3,[],[]]
    row,table,profiles=scenario(groups)
    row["groups_with_at_least_one_known_task_routed"]["review"]=2
    with pytest.raises(ValueError,match="occupancy outside task capacity"):
        capacity.check_policy(row,table,profiles)


def test_route_tasks_cannot_fit_into_too_few_groups():
    groups=[[("unknown","review",False)]*2 for _ in range(3)]
    row,table,profiles=scenario(groups)
    row["groups_with_at_least_one_known_task_routed"]["review"]=2
    with pytest.raises(ValueError,match="occupancy outside task capacity"):
        capacity.check_policy(row,table,profiles)


def test_route_category_occupancy_must_cover_all_nonempty_groups():
    groups=[
        [("unknown","review",False),("unknown","review",False)],
        [("unknown","defer",False),("unknown","defer",False)],
        [("unknown","no_review",False),("unknown","no_review",False)],
        [("unknown","no_review",False),("unknown","no_review",False)],
    ]
    row,table,profiles=scenario(groups)
    # Use three categories across too few groups: each individual route
    # could fit the proposed group count, but all four nonempty groups
    # must have at least one route.
    table=Counter({("unknown","review"):2,("unknown","defer"):2,
                   ("unknown","no_review"):4})
    # To force a sum below four, increase the capacity of one group so
    # each route can individually fit into one group.
    profiles=(capacity.Capacity([5,1,1,1]),capacity.Capacity([]),capacity.Capacity([5,1,1,1]))
    row["groups_with_at_least_one_known_task_routed"]={r:1 for r in routing.ROUTES}
    with pytest.raises(ValueError,match="total category occupancy"):
        capacity.check_policy(row,table,profiles)


def test_route_category_occupancy_cannot_exceed_available_task_slots():
    groups=[
        [("unknown","review",False)]*4,
        [("unknown","defer",False)],
        [("unknown","no_review",False)],
    ]
    row,table,profiles=scenario(groups)
    table=Counter({("unknown","review"):2,("unknown","defer"):2,
                   ("unknown","no_review"):2})
    # Six tasks can occupy at most five route/group slots (3+1+1).
    # All individual route counts of two groups are possible.
    row["groups_with_at_least_one_known_task_routed"]={r:2 for r in routing.ROUTES}
    with pytest.raises(ValueError,match="total category occupancy"):
        capacity.check_policy(row,table,profiles)


def test_established_event_requires_groups_with_supplied_reference_tasks():
    groups=[
        [("adverse","no_review",True)]*2,
        [("unknown","no_review",False)]*2,
    ]
    row,table,profiles=scenario(groups)
    item=next(v for v in row["events"] if v["event"]=="adverse_no_review")
    item["known_task_roster_logical_range"]["lower_count"]=2
    with pytest.raises(ValueError,match="occupancy outside task capacity"):
        capacity.check_policy(row,table,profiles)


def test_established_event_count_cannot_concentrate_more_tasks_than_group_capacity():
    groups=[[("adverse","no_review",True)] for _ in range(3)]
    row,table,profiles=scenario(groups)
    item=next(v for v in row["events"] if v["event"]=="adverse_no_review")
    item["known_task_roster_logical_range"]["lower_count"]=1
    with pytest.raises(ValueError,match="occupancy outside task capacity"):
        capacity.check_policy(row,table,profiles)


def test_possible_event_groups_cannot_exceed_route_groups():
    groups=[
        [("unknown","review",False),("unknown","review",False)],
        [("unknown","defer",False),("unknown","defer",False)],
    ]
    row,table,profiles=scenario(groups)
    item=next(v for v in row["events"] if v["event"]=="nonadverse_review")
    item["known_task_roster_logical_range"]["upper_count"]=2
    with pytest.raises(ValueError,match="event occupancy exceeds route"):
        capacity.check_policy(row,table,profiles)


def test_route_complement_requires_at_least_one_nonpossible_event_task():
    groups=[
        [("unknown","review",False)]*2 + [("unknown","defer",False)]*3,
        [("adverse","review",True)],
        [("unknown","review",False)],
        [("unknown","defer",False)],
    ]
    row,table,profiles=scenario(groups)
    capacity.check_policy(row,table,profiles)
    item=next(v for v in row["events"] if v["event"]=="nonadverse_review")
    assert item["known_task_roster_logical_range"]["upper_count"]==2
    # Three review-occupied groups, three possible tasks and one
    # opposite known task. All possible tasks could fit into one
    # large group in isolation, but the other two review groups would
    # need at least two opposite-label tasks, and only one exists.
    item["known_task_roster_logical_range"]["upper_count"]=1
    with pytest.raises(ValueError,match="complement capacity"):
        capacity.check_policy(row,table,profiles)


@pytest.fixture(scope="module",params=["matched","protected"])
def actual(request):
    _,package=fixture(request.param,selected=["group_routing"])
    return request.param,package


def test_native_detached_routing_views_pass_group_capacity_checks(actual,monkeypatch):
    scope,package=actual
    called=[]
    original=capacity.check_arm
    def track(view,cells,tables):
        called.append(view["arm_id"])
        return original(view,cells,tables)
    monkeypatch.setattr(capacity,"check_arm",track)
    export.inspect(package["index"],package["index"]["sha256"],package["files"])
    base=package["files"]["original_report"]["payload"]
    views=[base] if scope=="matched" else base["by_partition"]
    assert len(called)==sum(len(view["by_arm"]) for view in views)
