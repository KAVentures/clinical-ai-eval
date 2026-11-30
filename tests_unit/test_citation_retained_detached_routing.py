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


def test_export_inspection_dispatches_routing_checker_for_every_partition(actual, monkeypatch):
    from caeval import citation_retained_detached_supplements as supplements

    scope, files, index = actual
    seen = []
    original = supplements.routing.check

    def track(view, base):
        seen.append((view.get("partition"), base.get("partition")))
        return original(view, base)

    monkeypatch.setattr(supplements.routing, "check", track)
    result = export.inspect(index, index["sha256"], files)
    assert result["detached_integrity_verified"]
    expected = [(None, None)] if scope == "matched" else [
        (row["partition"], row["partition"])
        for row in files["original_report"]["payload"]["by_partition"]
    ]
    assert sorted(seen) == sorted(expected)


def test_routing_only_supplement_cannot_bypass_native_arithmetic_check(actual):
    from caeval import citation_retained_detached_supplements as supplements

    scope, files, _ = actual
    changed = copy.deepcopy(files["group_routing"])
    payload = changed["payload"]
    view = payload if scope == "matched" else next(
        v for v in payload["by_partition"] if v["by_target_arm"])
    view["by_target_arm"][0]["planned_declared_group_count"] += 1
    with pytest.raises(ValueError, match="group roster denominator"):
        supplements.check(scope, files["pre_reference_lock"]["payload"],
                          files["original_report"]["payload"], {"group_routing": changed})


def test_omitted_routing_supplement_never_manufactured(actual, monkeypatch):
    from caeval import citation_retained_detached_supplements as supplements

    scope, files, _ = actual
    monkeypatch.setattr(supplements.routing, "check",
                        lambda *a: pytest.fail("omitted routing component inspected"))
    supplements.check(scope, files["pre_reference_lock"]["payload"],
                      files["original_report"]["payload"], {})
