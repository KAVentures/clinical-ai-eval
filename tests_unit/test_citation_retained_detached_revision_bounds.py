"""Exhaustive integer-oracle tests for detached marginal bounds."""
from collections import Counter
from itertools import product, permutations

import pytest

from caeval import citation_retained_detached_revision_bounds as b

L = b.LABELS


def margins(labels):
    return {k: labels.count(k) for k in L}


def counts(*values):
    return dict(zip(L, values))


def composition(n):
    for a in range(n + 1):
        for c in range(n - a + 1):
            yield counts(a, c, n - a - c)


def expanded(m):
    return tuple(label for label in L for _ in range(m[label]))


def oracle(old, new):
    # Enumerate assignments, not flow cuts. Deduplicate permutations.
    left = expanded(old)
    return [Counter(zip(left, right)) for right in set(permutations(expanded(new)))]


def oracle_interval(tables, event):
    values = [sum(t[cell] for cell in event) for t in tables]
    return min(values), max(values)


@pytest.mark.parametrize("n", range(6))
def test_every_reported_event_and_cell_matches_exhaustive_pairing(n):
    for old in composition(n):
        for new in composition(n):
            tables = oracle(old, new)
            actual = b.intervals(b.bounds(old, new))
            for a, c in b.PAIRS:
                assert actual["cell", a, c] == oracle_interval(tables, {(a, c)})
            for name, event in b.EVENTS.items():
                assert actual["event", name] == oracle_interval(tables, event)


@pytest.mark.parametrize("n", range(3))
def test_every_possible_transition_event_matches_independent_oracle(n):
    for old in composition(n):
        for new in composition(n):
            tables = oracle(old, new)
            for mask in range(1 << len(b.PAIRS)):
                event = {cell for i, cell in enumerate(b.PAIRS) if mask & (1 << i)}
                assert b.event_bounds(old, new, event) == oracle_interval(tables, event)


@pytest.mark.parametrize("n", range(5))
def test_identical_commitment_forces_diagonal_not_just_equal_margins(n):
    for old in composition(n):
        record = b.bounds(old, old, identical_reference_commitment=True)
        for a, c in b.PAIRS:
            expected = old[a] if a == c else 0
            assert b.intervals(record)["cell", a, c] == (expected, expected)
        for name, event in b.EVENTS.items():
            expected = sum(old[a] for a in L if (a, a) in event)
            assert b.intervals(record)["event", name] == (expected, expected)


def test_equal_margins_do_not_prove_equal_labels():
    old = counts(2, 2, 0)
    ranges = b.intervals(b.bounds(old, old))
    assert ranges["event", "any_label_changed"] == (0, 4)
    assert ranges["event", "determinate_label_reversed"] == (0, 4)
    assert ranges["event", "unchanged_adverse"] == (0, 2)


def test_unknown_is_an_explicit_category_not_imputed_binary():
    old = counts(0, 0, 4)
    new = counts(1, 2, 1)
    ranges = b.intervals(b.bounds(old, new))
    assert ranges["event", "unknown_to_determinate"] == (3, 3)
    assert ranges["event", "determinate_label_reversed"] == (0, 0)
    assert ranges["event", "new_adverse_label"] == (1, 1)
    assert ranges["cell", "unknown", "unknown"] == (1, 1)


def test_exact_disjoint_stratum_sum_is_tighter_than_pooled_margin():
    left = b.bounds(counts(1, 0, 0), counts(0, 1, 0))
    right = b.bounds(counts(0, 1, 0), counts(1, 0, 0))
    combined = b.summed([left, right])
    pooled = b.intervals(b.bounds(counts(1, 1, 0), counts(1, 1, 0)))
    assert combined["event", "any_label_changed"] == (2, 2)
    assert pooled["event", "any_label_changed"] == (0, 2)
    assert b.intersect([combined, pooled], 2) == combined


def test_overlapping_constraint_conflict_is_refused():
    diagonal = b.intervals(b.bounds(counts(1, 1, 0), counts(1, 1, 0),
                                   identical_reference_commitment=True))
    reversed_pair = b.summed([
        b.bounds(counts(1, 0, 0), counts(0, 1, 0)),
        b.bounds(counts(0, 1, 0), counts(1, 0, 0)),
    ])
    with pytest.raises(ValueError, match="constraints conflict"):
        b.intersect([diagonal, reversed_pair], 2)


def test_coordinate_intersection_is_not_a_joint_assignment():
    old = counts(1, 1, 1)
    result = b.intervals(b.bounds(old, old))
    # Each diagonal cell can individually be zero or one; all upper
    # bounds together would sum to more than the entire three tasks.
    assert sum(result["cell", a, c][1] for a, c in b.PAIRS) == 9
    assert b.projection(result)["event_count_ranges"]["any_label_changed"] == {"lower": 0, "upper": 3}


@pytest.mark.parametrize("old,new", [
    (counts(1, 0, 0), counts(2, 0, 0)),
    (counts(-1, 2, 0), counts(1, 0, 0)),
    (counts(True, 0, 0), counts(1, 0, 0)),
    (counts(1.0, 0, 0), counts(1, 0, 0)),
    ({"adverse": 1, "unknown": 0}, counts(1, 0, 0)),
    (dict(counts(1, 0, 0), other=0), counts(1, 0, 0)),
])
def test_malformed_margins_are_not_coerced(old, new):
    with pytest.raises(ValueError):
        b.bounds(old, new)


@pytest.mark.parametrize("event", [None, "adverse", [("bad", "unknown")],
                                   [("adverse",)], [("unknown", "unknown", "adverse")]])
def test_invalid_event_coordinates_are_refused(event):
    with pytest.raises(ValueError):
        b.event_bounds(counts(1, 0, 0), counts(1, 0, 0), event)


def test_equal_commitment_requires_exact_equal_margins():
    with pytest.raises(ValueError, match="different label counts"):
        b.bounds(counts(1, 0, 0), counts(0, 1, 0), identical_reference_commitment=True)


@pytest.mark.parametrize("flag", [0, 1, "true", None])
def test_equality_flag_must_be_boolean(flag):
    with pytest.raises(ValueError):
        b.bounds(counts(1, 0, 0), counts(1, 0, 0), identical_reference_commitment=flag)


def test_all_events_are_integer_and_zero_on_empty_roster():
    record = b.bounds(counts(0, 0, 0), counts(0, 0, 0))
    assert record["planned_task_count"] == 0
    assert all(lo == hi == 0 for lo, hi in b.intervals(record).values())
    assert b.summed([]) == b.intervals(record)


def test_empty_and_full_event_complements():
    old, new = counts(2, 3, 4), counts(4, 3, 2)
    assert b.event_bounds(old, new, []) == (0, 0)
    assert b.event_bounds(old, new, b.ALL) == (9, 9)


@pytest.mark.parametrize("event", list(b.EVENTS.values()))
def test_event_and_complement_bounds_sum_to_denominator(event):
    old, new = counts(17, 7, 11), counts(9, 15, 11)
    lo, hi = b.event_bounds(old, new, event)
    other_lo, other_hi = b.event_bounds(old, new, b.ALL - event)
    assert lo + other_hi == hi + other_lo == 35


def test_direction_swap_transposes_transition_coordinates():
    old, new = counts(4, 2, 1), counts(1, 4, 2)
    forward = b.intervals(b.bounds(old, new))
    backward = b.intervals(b.bounds(new, old))
    for a, c in b.PAIRS:
        assert forward["cell", a, c] == backward["cell", c, a]
    assert forward["event", "unknown_to_determinate"] == backward["event", "determinate_to_unknown"]
    assert forward["event", "new_adverse_label"] == backward["event", "lost_adverse_label"]


def test_intersection_rejects_mismatched_coordinate_rosters():
    good = b.intervals(b.bounds(counts(1, 0, 0), counts(1, 0, 0)))
    bad = dict(good)
    del bad["cell", "adverse", "unknown"]
    with pytest.raises(ValueError, match="coordinate roster"):
        b.intersect([good, bad], 1)


def test_integer_cut_is_independent_of_task_count_magnitude():
    n = 1000
    lo, hi = b.event_bounds(counts(n, n, 0), counts(n, n, 0),
                           b.EVENTS["determinate_label_reversed"])
    assert (lo, hi) == (0, 2*n)
