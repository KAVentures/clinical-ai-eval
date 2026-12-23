"""Exact marginal-only reference transition count bounds.

Unknown is an observed reference category, not a secretly binary label.
Given old/new counts on the same fixed tasks, all possible pairings
form an integer transportation polytope. Maximize a binary transition
event by a bipartite min cut; minimize via its complement. For three
native labels there are only eight possible subsets of old labels.
No task assignments, clinical truth, confidence intervals, or
probability of a future event are inferred.
"""
from __future__ import annotations

from itertools import product

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev

LABELS = ev.REFERENCES
PAIRS = tuple(product(LABELS, repeat=2))
ALL = frozenset(PAIRS)
DETERMINATE = frozenset(("adverse", "nonadverse"))
EVENTS = {
    "any_label_changed": frozenset((a, b) for a, b in PAIRS if a != b),
    "determinate_label_reversed": frozenset((a, b) for a, b in PAIRS
                                          if a != b and a in DETERMINATE and b in DETERMINATE),
    "unknown_to_determinate": frozenset(("unknown", b) for b in DETERMINATE),
    "determinate_to_unknown": frozenset((a, "unknown") for a in DETERMINATE),
    "new_adverse_label": frozenset((a, "adverse") for a in LABELS if a != "adverse"),
    "lost_adverse_label": frozenset(("adverse", b) for b in LABELS if b != "adverse"),
    "unchanged_adverse": frozenset({("adverse", "adverse")}),
    "unchanged_unknown": frozenset({("unknown", "unknown")}),
    "unchanged_nonadverse": frozenset({("nonadverse", "nonadverse")}),
}


def _margins(value):
    qual.fields(value, LABELS, "invalid reference marginal labels")
    return {label: qual.integer(value[label], 0, ev.MAX_TASKS) for label in LABELS}


def _event(value):
    qual.require(isinstance(value, (set, frozenset, tuple, list)),
                 "invalid reference transition event")
    result = set()
    for item in value:
        qual.require(isinstance(item, (list, tuple)) and len(item) == 2,
                     "invalid reference transition event cell")
        a, b = item
        qual.require(a in LABELS and b in LABELS, "invalid reference transition label")
        result.add((a, b))
    return frozenset(result)


def _maximum(left, right, event):
    """Maximum number of matched old/new items using permitted edges.

    For a subset S of old labels kept on the source side, every new
    label adjacent to S must also stay on the source side to avoid an
    effectively infinite edge capacity. Finite cut capacity is the sum
    of old counts outside S and new counts in its neighbor set.
    The minimum of these cuts equals integral maximum bipartite flow.
    Unused old/new counts can always be paired in the full rectangle.
    """
    n = sum(left.values())
    best = n
    for mask in range(1 << len(LABELS)):
        selected = {label for i, label in enumerate(LABELS) if mask & (1 << i)}
        neighbors = {b for a, b in event if a in selected}
        cut = sum(left[a] for a in LABELS if a not in selected) + sum(right[b] for b in neighbors)
        best = min(best, cut)
    return best


def _bound(left, right, event):
    n = sum(left.values())
    qual.require(n == sum(right.values()), "reference revision margins have different task counts")
    return n - _maximum(left, right, ALL - event), _maximum(left, right, event)


def event_bounds(previous, current, event):
    left, right = _margins(previous), _margins(current)
    return _bound(left, right, _event(event))


def bounds(previous, current, *, identical_reference_commitment=False):
    """Sharp scalar ranges conditional on only these two marginal tables.

    If the exact same reference commitment is independently established,
    the assignments are fixed and every off-diagonal count is zero.
    The caller must not infer that flag from equal marginal counts.
    """
    left, right = _margins(previous), _margins(current)
    qual.require(sum(left.values()) == sum(right.values()),
                 "reference revision margins have different task counts")
    qual.require(type(identical_reference_commitment) is bool,
                 "invalid reference commitment equality flag")
    if identical_reference_commitment:
        qual.require(left == right, "identical reference commitment has different label counts")

    def interval(event):
        if identical_reference_commitment:
            exact = sum(left[a] for a in LABELS if (a, a) in event)
            return exact, exact
        return _bound(left, right, event)

    return {
        "planned_task_count": sum(left.values()),
        "previous_reference_counts": left,
        "current_reference_counts": right,
        "transition_cell_count_ranges": [
            {"previous": a, "current": b, **as_json(interval(frozenset({(a, b)})))}
            for a, b in PAIRS
        ],
        "event_count_ranges": {name: as_json(interval(event)) for name, event in EVENTS.items()},
        "identical_reference_commitment": identical_reference_commitment,
        "individual_transitions_reconstructed": False,
    }


def as_json(interval):
    return {"lower": interval[0], "upper": interval[1]}


def intervals(record):
    """Return all scalar range coordinates of a single bound projection."""
    result = {("cell", row["previous"], row["current"]): (row["lower"], row["upper"])
              for row in record["transition_cell_count_ranges"]}
    result.update({("event", name): (row["lower"], row["upper"])
                   for name, row in record["event_count_ranges"].items()})
    return result


def summed(records):
    """Add independent disjoint roster bounds, not overlapping views."""
    result = {("cell", a, b): [0, 0] for a, b in PAIRS}
    result.update({("event", name): [0, 0] for name in EVENTS})
    for record in records:
        current = intervals(record)
        qual.require(set(current) == set(result), "reference interval coordinate roster differs")
        for key, (lo, hi) in current.items():
            result[key][0] += lo
            result[key][1] += hi
    return {key: tuple(value) for key, value in result.items()}


def intersect(candidates, n):
    """Intersect necessary scalar intervals from overlapping constraints.

    These ranges are conservative and need not be jointly attainable.
    An empty intersection refutes the disclosed necessary constraints;
    a nonempty one does not prove a joint task-level pairing exists.
    """
    qual.require(bool(candidates), "missing reference range constraints")
    coordinates = set(candidates[0])
    result = {}
    for other in candidates:
        qual.require(set(other) == coordinates, "reference range coordinate roster differs")
    for key in coordinates:
        low = max(c[key][0] for c in candidates)
        high = min(c[key][1] for c in candidates)
        qual.require(0 <= low <= high <= n,
                     "detached reference revision marginal constraints conflict")
        result[key] = low, high
    return result


def projection(coordinates):
    return {
        "transition_cell_count_ranges": [
            {"previous": a, "current": b, **as_json(coordinates["cell", a, b])}
            for a, b in PAIRS
        ],
        "event_count_ranges": {name: as_json(coordinates["event", name]) for name in EVENTS},
    }
