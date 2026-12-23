"""Independent enumeration oracle for constrained integer transportation.

The oracle enumerates label permutations for small artificial rosters.
It does not use residual flow, interval propagation or recursive matrix
pruning. Multiple permutations of the same matrix are deduplicated.
"""
from collections import Counter
from itertools import permutations, product
import random

import pytest

from caeval import citation_retained_detached_revision_bounds as b
from caeval import citation_retained_detached_transport_constraints as t

L = b.LABELS


def margins(values):
    return {label: values.count(label) for label in L}


def counts(*values):
    return dict(zip(L, values))


def expand(m):
    return tuple(label for label in L for _ in range(m[label]))


def compositions(n):
    for a in range(n + 1):
        for c in range(n - a + 1):
            yield counts(a, c, n - a - c)


def tables(left, right):
    assert sum(left.values()) == sum(right.values())
    a = expand(left)
    vectors = set()
    for c in set(permutations(expand(right))):
        count = Counter(zip(a, c))
        vectors.add(tuple(count[cell] for cell in b.PAIRS))
    return [dict(zip(b.PAIRS, row)) for row in sorted(vectors)]


def values(table):
    result = {("cell", a, c): table[a, c] for a, c in b.PAIRS}
    result.update({("event", k): sum(table[cell] for cell in event)
                   for k, event in b.EVENTS.items()})
    return result


def filtered(left, right, intervals):
    return [row for row in tables(left, right)
            if all(lo <= values(row)[key] <= hi for key, (lo, hi) in intervals.items())]


def extrema(rows):
    assert rows
    records = [values(row) for row in rows]
    return {key: (min(x[key] for x in records), max(x[key] for x in records))
            for key in t.COORDINATES}


def run(left, right, intervals, budget=t.MAX_ENUMERATION_NODES):
    return t.analyze(left, right, b.projection(intervals), enumeration_nodes=budget)


def base(left, right):
    return b.intervals(b.bounds(left, right))


@pytest.mark.parametrize("n", range(5))
def test_flow_and_exact_search_match_every_small_unrestricted_transportation_table(n):
    for left in compositions(n):
        for right in compositions(n):
            intervals = base(left, right)
            rows = filtered(left, right, intervals)
            result = run(left, right, intervals)
            expected = extrema(rows)
            assert result["enumeration"]["status"] == "completed"
            assert result["enumeration"]["feasible_aggregate_table_count"] == len(rows)
            assert b.intervals(result["enumeration"]["exact_scalar_count_ranges"]) == expected
            assert b.intervals(result["flow_necessary_outer_count_ranges"]) == expected
            assert result["all_disclosed_aggregate_constraints_jointly_feasible"] is True


def random_constraints(rng, intervals, row, count):
    selected = rng.sample(list(intervals), count)
    actual = values(row)
    result = dict(intervals)
    for key in selected:
        lo, hi = intervals[key]
        pivot = actual[key]
        result[key] = rng.randint(lo, pivot), rng.randint(pivot, hi)
    return result


@pytest.mark.parametrize("seed", range(20))
def test_constrained_boxes_and_event_ranges_match_independent_oracle(seed):
    rng = random.Random(seed)
    for n in range(1, 7):
        left = margins(tuple(rng.choice(L) for _ in range(n)))
        right = margins(tuple(rng.choice(L) for _ in range(n)))
        known = rng.choice(tables(left, right))
        intervals = random_constraints(rng, base(left, right), known,
                                       rng.randint(1, len(t.COORDINATES)))
        expected = filtered(left, right, intervals)
        actual = run(left, right, intervals)
        assert actual["enumeration"]["status"] == "completed"
        assert actual["enumeration"]["feasible_aggregate_table_count"] == len(expected)
        exact = b.intervals(actual["enumeration"]["exact_scalar_count_ranges"])
        flow = b.intervals(actual["flow_necessary_outer_count_ranges"])
        assert exact == extrema(expected)
        for key, (lo, hi) in exact.items():
            assert intervals[key][0] <= flow[key][0] <= lo <= hi <= flow[key][1] <= intervals[key][1]


@pytest.mark.parametrize("seed", range(12))
def test_arbitrary_cell_boxes_flow_optima_match_independent_oracle(seed):
    rng = random.Random(seed)
    n = 5
    for _ in range(8):
        left = margins(tuple(rng.choice(L) for _ in range(n)))
        right = margins(tuple(rng.choice(L) for _ in range(n)))
        roster = tables(left, right)
        intervals = base(left, right)
        source = rng.choice(roster)
        constrained = random_constraints(rng, intervals, source, len(t.COORDINATES))
        box = {cell: constrained[("cell", *cell)] for cell in b.PAIRS}
        possible = [row for row in roster if all(lo <= row[cell] <= hi for cell, (lo, hi) in box.items())]
        expected = extrema(possible)
        for key in t.COORDINATES:
            assert t._event_optima(left, right, box, t._event_for(key)) == expected[key]


def test_cell_box_can_be_infeasible_even_when_all_scalar_marginal_ranges_are_nonempty():
    left = right = counts(2, 2, 2)
    intervals = base(left, right)
    # Both first rows are forced entirely into the first column, whose
    # total capacity is only two. Every individual cell interval is
    # otherwise compatible with its independent marginal bound.
    for a in L[:2]:
        for c in L[1:]:
            intervals["cell", a, c] = (0, 0)
    assert not filtered(left, right, intervals)
    with pytest.raises(ValueError, match="conflict|infeasible"):
        run(left, right, intervals)


def test_event_intervals_can_conflict_even_with_feasible_cell_box():
    left = right = counts(1, 1, 1)
    intervals = base(left, right)
    intervals["event", "any_label_changed"] = (0, 0)
    intervals["event", "determinate_label_reversed"] = (2, 2)
    assert not filtered(left, right, intervals)
    with pytest.raises(ValueError, match="conflict|infeasible"):
        run(left, right, intervals)


def test_exact_search_checks_nonlocal_event_constraints():
    left = right = counts(2, 2, 2)
    intervals = base(left, right)
    intervals["event", "any_label_changed"] = (2, 4)
    intervals["event", "determinate_label_reversed"] = (1, 2)
    intervals["event", "new_adverse_label"] = (1, 1)
    possible = filtered(left, right, intervals)
    assert possible
    actual = run(left, right, intervals)
    assert actual["enumeration"]["feasible_aggregate_table_count"] == len(possible)
    assert b.intervals(actual["enumeration"]["exact_scalar_count_ranges"]) == extrema(possible)


def test_equal_margins_and_zero_change_force_diagonal():
    left = right = counts(4, 3, 2)
    intervals = base(left, right)
    intervals["event", "any_label_changed"] = (0, 0)
    result = run(left, right, intervals)
    assert result["enumeration"]["feasible_aggregate_table_count"] == 1
    exact = b.intervals(result["enumeration"]["exact_scalar_count_ranges"])
    for a, c in b.PAIRS:
        count = left[a] if a == c else 0
        assert exact["cell", a, c] == (count, count)


def test_unknown_reference_remains_explicit_category():
    left, right = counts(0, 0, 5), counts(2, 2, 1)
    result = run(left, right, base(left, right))
    exact = b.intervals(result["enumeration"]["exact_scalar_count_ranges"])
    assert exact["event", "unknown_to_determinate"] == (4, 4)
    assert exact["event", "determinate_label_reversed"] == (0, 0)
    assert result["enumeration"]["feasible_aggregate_table_count"] == 1


def test_budget_exhaustion_discards_partial_exact_results():
    left = right = counts(2, 2, 2)
    result = run(left, right, base(left, right), budget=1)
    assert result["cell_box_feasible"]
    assert result["enumeration"] == {
        "status": "node_budget_exhausted", "node_budget": 1, "nodes_visited": 1,
        "feasible_aggregate_table_count": None, "exact_scalar_count_ranges": None,
    }
    assert result["all_disclosed_aggregate_constraints_jointly_feasible"] is None
    assert not result["individual_task_assignments_reconstructed"]


def test_zero_budget_is_bounds_only_not_exhaustion():
    left = right = counts(1, 2, 3)
    result = run(left, right, base(left, right), budget=0)
    assert result["enumeration"]["status"] == "not_requested"
    assert result["enumeration"]["nodes_visited"] == 0
    assert result["enumeration"]["feasible_aggregate_table_count"] is None
    assert result["all_disclosed_aggregate_constraints_jointly_feasible"] is None


def test_enumeration_budget_also_counts_candidates_rejected_before_recursive_visit():
    left = right = counts(1, 1, 1)
    intervals = base(left, right)
    intervals["event", "any_label_changed"] = (0, 0)
    box = {cell: intervals[("cell", *cell)] for cell in b.PAIRS}
    result = t._enumerate(left, right, box, intervals, 2)
    assert result["status"] == "node_budget_exhausted"
    assert result["nodes_visited"] == 2


def test_empty_roster_is_one_aggregate_matrix_not_one_patient():
    left = right = counts(0, 0, 0)
    result = run(left, right, base(left, right))
    assert result["planned_task_count"] == 0
    assert result["enumeration"]["feasible_aggregate_table_count"] == 1
    assert not result["statistical_confidence_intervals_computed"]


def test_large_counts_flow_without_per_task_expansion():
    left, right = counts(1000, 1200, 1300), counts(1300, 1200, 1000)
    result = run(left, right, base(left, right), budget=0)
    assert b.intervals(result["flow_necessary_outer_count_ranges"]) == base(left, right)


@pytest.mark.parametrize("bad", [True, -1, 1.0, None, t.MAX_ENUMERATION_NODES + 1])
def test_enumeration_budget_must_be_bounded_integer(bad):
    left = right = counts(1, 0, 0)
    with pytest.raises(ValueError):
        run(left, right, base(left, right), budget=bad)


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(extra=True),
    lambda p: p["transition_cell_count_ranges"].pop(),
    lambda p: p["transition_cell_count_ranges"].reverse(),
    lambda p: p["transition_cell_count_ranges"][0].update(lower=True),
    lambda p: p["transition_cell_count_ranges"][0].update(upper=-1),
    lambda p: p["transition_cell_count_ranges"][0].update(lower=2, upper=1),
    lambda p: p["transition_cell_count_ranges"][0].update(upper=4),
    lambda p: p["event_count_ranges"].pop("any_label_changed"),
    lambda p: p["event_count_ranges"].update(extra={"lower": 0, "upper": 0}),
    lambda p: p["event_count_ranges"]["any_label_changed"].update(upper=1.0),
])
def test_projection_parser_requires_canonical_roster_and_integer_ranges(mutate):
    left = right = counts(1, 1, 1)
    projection = b.projection(base(left, right))
    mutate(projection)
    with pytest.raises(ValueError):
        t.analyze(left, right, projection)


def test_impossible_lower_bounds_refused_by_flow_even_without_propagation():
    left = right = counts(1, 1, 1)
    box = {cell: (0, 1) for cell in b.PAIRS}
    box[L[0], L[0]] = (1, 1)
    box[L[0], L[1]] = (1, 1)
    with pytest.raises(ValueError, match="lower bounds"):
        t._optimize(left, right, box, b.EVENTS["any_label_changed"], False)


def test_flow_infeasibility_detected_without_propagation():
    left = right = counts(1, 1, 1)
    box = {cell: (0, 1) for cell in b.PAIRS}
    for a in L[:2]:
        for c in L[1:]:
            box[a, c] = (0, 0)
    with pytest.raises(ValueError, match="box is infeasible"):
        t._optimize(left, right, box, b.EVENTS["any_label_changed"], False)


def test_flow_step_budget_fails_closed(monkeypatch):
    left = right = counts(1, 1, 1)
    monkeypatch.setattr(t, "MAX_FLOW_STEPS", 0)
    with pytest.raises(ValueError, match="step budget"):
        run(left, right, base(left, right), budget=0)


def test_propagation_budget_is_not_a_scientific_failure(monkeypatch):
    left = right = counts(2, 2, 2)
    monkeypatch.setattr(t, "MAX_PROPAGATION_ROUNDS", 0)
    result = run(left, right, base(left, right))
    assert result["propagation_stabilized_within_budget"] is False
    assert result["enumeration"]["status"] == "completed"


def test_reversal_transposes_cell_ranges():
    left, right = counts(2, 3, 1), counts(3, 1, 2)
    forward = run(left, right, base(left, right))
    backward = run(right, left, base(right, left))
    a = b.intervals(forward["enumeration"]["exact_scalar_count_ranges"])
    c = b.intervals(backward["enumeration"]["exact_scalar_count_ranges"])
    for x, y in b.PAIRS:
        assert a["cell", x, y] == c["cell", y, x]
    assert a["event", "unknown_to_determinate"] == c["event", "determinate_to_unknown"]


def test_flow_and_exact_result_determinism():
    left, right = counts(2, 1, 3), counts(3, 2, 1)
    intervals = base(left, right)
    assert run(left, right, intervals) == run(left, right, dict(reversed(list(intervals.items()))))
