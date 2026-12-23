"""Integer transportation constraints for detached reference revisions.

The preceding marginal engine computes each scalar range separately.
This module checks whether their disclosed cell ranges admit a common
integer transportation table, tightens ranges with necessary event
constraints, and optionally enumerates small feasible tables exactly.

A feasible aggregate table is not an observed task assignment.
Overlapping evaluator/policy strata and undisclosed patient identities
are not jointly reconstructed. No statistical confidence or clinical
claim is made. All computations are deterministic, integer-only, and
bounded independently of any external provider.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import citation_applicability as qual
from . import citation_retained_detached_revision_bounds as base

L = base.LABELS
CELLS = base.PAIRS
EVENTS = base.EVENTS
COORDINATES = tuple(("cell", a, b) for a, b in CELLS) + tuple(("event", k) for k in EVENTS)
MAX_FLOW_STEPS = 100_000
MAX_PROPAGATION_ROUNDS = 8
MAX_ENUMERATION_NODES = 100_000
DEFAULT_ENUMERATION_NODES = 10_000


def _integer(value, high):
    return qual.integer(value, 0, high)


def _interval(value, n):
    qual.fields(value, ("lower", "upper"), "invalid detached transportation interval fields")
    lo = _integer(value["lower"], n)
    hi = _integer(value["upper"], n)
    qual.require(lo <= hi, "reversed detached transportation interval")
    return lo, hi


def parse_projection(value, n):
    """Parse a canonical rectangular range projection, refusing extra rows."""
    qual.fields(value, ("transition_cell_count_ranges", "event_count_ranges"),
                "invalid detached transportation projection fields")
    rows = qual.array(value["transition_cell_count_ranges"], len(CELLS), len(CELLS))
    result = {}
    for (a, b), row in zip(CELLS, rows):
        qual.fields(row, ("previous", "current", "lower", "upper"),
                    "invalid detached transportation cell fields")
        qual.require(row["previous"] == a and row["current"] == b,
                     "detached transportation cell order differs")
        result["cell", a, b] = _interval(
            {"lower": row["lower"], "upper": row["upper"]}, n)
    event = qual.fields(value["event_count_ranges"], EVENTS, "detached transportation event roster differs")
    for name in EVENTS:
        result["event", name] = _interval(event[name], n)
    return result


def _coordinates(value, n):
    qual.require(isinstance(value, dict) and set(value) == set(COORDINATES),
                 "detached transportation coordinate roster differs")
    out = {}
    for key in COORDINATES:
        interval = value[key]
        qual.require(isinstance(interval, (tuple, list)) and len(interval) == 2,
                     "invalid detached transportation interval")
        out[key] = _interval({"lower": interval[0], "upper": interval[1]}, n)
    return out


def _margins(previous, current):
    left, right = base._margins(previous), base._margins(current)
    n = sum(left.values())
    qual.require(n == sum(right.values()), "detached transportation margins differ")
    return left, right, n


def _constraints(left, right, coordinates):
    for a in L:
        yield tuple((a, b) for b in L), (left[a], left[a])
    for b in L:
        yield tuple((a, b) for a in L), (right[b], right[b])
    for name, members in EVENTS.items():
        yield tuple(cell for cell in CELLS if cell in members), coordinates["event", name]


def _event_range(box, members):
    return sum(box[cell][0] for cell in members), sum(box[cell][1] for cell in members)


def _propagate(box, members, target):
    """Necessary interval propagation for one sum, using exact integers."""
    lo, hi = _event_range(box, members)
    want_lo, want_hi = target
    qual.require(lo <= want_hi and want_lo <= hi, "detached transportation sum constraints conflict")
    changed = False
    # Recompute after each update to exploit information monotonically.
    for cell in members:
        lower, upper = box[cell]
        other_low = sum(box[c][0] for c in members if c != cell)
        other_high = sum(box[c][1] for c in members if c != cell)
        new = max(lower, want_lo - other_high), min(upper, want_hi - other_low)
        qual.require(new[0] <= new[1], "detached transportation cell constraints conflict")
        if new != (lower, upper):
            box[cell] = new
            changed = True
    return changed


def _propagate_all(left, right, coordinates, box):
    for _ in range(MAX_PROPAGATION_ROUNDS):
        changed = False
        for members, interval in _constraints(left, right, coordinates):
            if _propagate(box, members, interval):
                changed = True
        if not changed:
            return True
    # A finite iteration budget is not an inconsistency proof.
    return False


@dataclass
class _Edge:
    to: int
    reverse: int
    capacity: int
    cost: int


def _edge(graph, a, b, capacity, cost):
    forward = _Edge(b, len(graph[b]), capacity, cost)
    reverse = _Edge(a, len(graph[a]), 0, -cost)
    graph[a].append(forward)
    graph[b].append(reverse)
    return forward


def _shortest(graph, source):
    """Bellman-Ford on the small integer residual graph.

    A successive shortest path augmentation preserves absence of
    reachable negative-cost cycles. Detect an unexpected cycle rather
    than silently returning a nonoptimal answer.
    """
    distance = [None] * len(graph)
    previous = [None] * len(graph)
    distance[source] = 0
    for _ in range(len(graph) - 1):
        changed = False
        for node, edges in enumerate(graph):
            if distance[node] is None:
                continue
            for index, edge in enumerate(edges):
                if not edge.capacity:
                    continue
                candidate = distance[node] + edge.cost
                if distance[edge.to] is None or candidate < distance[edge.to]:
                    distance[edge.to] = candidate
                    previous[edge.to] = node, index
                    changed = True
        if not changed:
            break
    for node, edges in enumerate(graph):
        if distance[node] is None:
            continue
        for edge in edges:
            if edge.capacity:
                qual.require(distance[edge.to] is not None and
                             distance[edge.to] <= distance[node] + edge.cost,
                             "detached transportation residual negative cycle")
    return distance, previous


def _residual_margins(left, right, box):
    supply = {a: left[a] - sum(box[a, b][0] for b in L) for a in L}
    demand = {b: right[b] - sum(box[a, b][0] for a in L) for b in L}
    qual.require(all(v >= 0 for v in (*supply.values(), *demand.values())),
                 "detached transportation lower bounds exceed margins")
    qual.require(sum(supply.values()) == sum(demand.values()),
                 "detached transportation residual margins differ")
    return supply, demand


def _objective(table, event):
    return sum(table[cell] for cell in event)


def _check_table(table, left, right, box):
    qual.require(set(table) == set(CELLS), "detached transportation witness roster differs")
    for cell, value in table.items():
        lo, hi = box[cell]
        qual.require(type(value) is int and lo <= value <= hi,
                     "detached transportation witness outside cell interval")
    for a in L:
        qual.require(sum(table[a, b] for b in L) == left[a],
                     "detached transportation witness row differs")
    for b in L:
        qual.require(sum(table[a, b] for a in L) == right[b],
                     "detached transportation witness column differs")


def _optimize(left, right, box, event, maximize):
    """Exact integral optimum over the cell-bounded transportation box.

    Remove cell lower bounds, then send all remaining supply through
    row-to-column edges. Unit event costs are 0/1 (or 0/-1). The
    integrality theorem and shortest residual augmentations give an
    exact integer optimum. No witness is included in public receipts.
    """
    supply, demand = _residual_margins(left, right, box)
    source, sink = 0, 2 * len(L) + 1
    graph = [[] for _ in range(sink + 1)]
    rows = {a: i + 1 for i, a in enumerate(L)}
    columns = {b: i + 1 + len(L) for i, b in enumerate(L)}
    for a in L:
        _edge(graph, source, rows[a], supply[a], 0)
    for b in L:
        _edge(graph, columns[b], sink, demand[b], 0)
    pointers = {}
    for a, b in CELLS:
        lo, hi = box[a, b]
        cost = (-1 if maximize else 1) if (a, b) in event else 0
        pointers[a, b] = _edge(graph, rows[a], columns[b], hi - lo, cost)

    remaining = sum(supply.values())
    steps = 0
    while remaining:
        steps += 1
        qual.require(steps <= MAX_FLOW_STEPS, "detached transportation flow step budget exceeded")
        distance, previous = _shortest(graph, source)
        qual.require(distance[sink] is not None, "detached transportation cell box is infeasible")
        path = []
        seen = set()
        node = sink
        amount = remaining
        while node != source:
            qual.require(node not in seen and previous[node] is not None,
                         "invalid detached transportation augmenting path")
            seen.add(node)
            parent, index = previous[node]
            edge = graph[parent][index]
            amount = min(amount, edge.capacity)
            path.append((parent, index))
            node = parent
        qual.require(amount > 0, "empty detached transportation augmentation")
        for parent, index in path:
            edge = graph[parent][index]
            edge.capacity -= amount
            graph[edge.to][edge.reverse].capacity += amount
        remaining -= amount

    table = {cell: box[cell][1] - edge.capacity for cell, edge in pointers.items()}
    _check_table(table, left, right, box)
    return _objective(table, event)


def _event_optima(left, right, box, event):
    return (_optimize(left, right, box, event, False),
            _optimize(left, right, box, event, True))


def _event_for(key):
    if key[0] == "cell":
        return frozenset({(key[1], key[2])})
    return EVENTS[key[1]]


def _intersect(a, b):
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    qual.require(lo <= hi, "detached transportation event constraints conflict")
    return lo, hi


def _flow_ranges(left, right, coordinates, box):
    result = {}
    # Checking each coordinate separately is exact for the cell box,
    # but does not enforce all event inequalities simultaneously.
    for key in COORDINATES:
        interval = _event_optima(left, right, box, _event_for(key))
        result[key] = _intersect(coordinates[key], interval)
    return result


class _EnumerationBudget(Exception):
    pass


def _enumerate(left, right, box, coordinates, budget):
    """Enumerate aggregate matrices only, with a deterministic node cap.

    Each recursion chooses one cell; row/column residual capacities and
    event sum intervals prune impossible branches. A completed search
    produces exact extrema over all disclosed aggregate constraints.
    If interrupted by the budget, all partial extrema are discarded.
    """
    table = {}
    rows, columns = dict(left), dict(right)
    minima = {}
    maxima = {}
    feasible = 0
    nodes = 0
    # Fix the last row/column whenever possible by using residual bounds.
    cells = tuple(CELLS)

    def spend():
        nonlocal nodes
        nodes += 1
        if nodes > budget:
            raise _EnumerationBudget()

    def visit(i):
        nonlocal feasible
        spend()
        if i == len(cells):
            if any(rows.values()) or any(columns.values()):
                return
            values = {key: _objective(table, _event_for(key)) for key in COORDINATES}
            if any(not coordinates[k][0] <= v <= coordinates[k][1] for k, v in values.items()):
                return
            feasible += 1
            for key, value in values.items():
                minima[key] = min(minima.get(key, value), value)
                maxima[key] = max(maxima.get(key, value), value)
            return
        a, b = cells[i]
        lower, upper = box[a, b]
        later = cells[i + 1:]
        row_other = [c for c in later if c[0] == a]
        col_other = [c for c in later if c[1] == b]
        lo = max(lower, rows[a] - sum(box[c][1] for c in row_other),
                 columns[b] - sum(box[c][1] for c in col_other))
        hi = min(upper, rows[a] - sum(box[c][0] for c in row_other),
                 columns[b] - sum(box[c][0] for c in col_other))
        for value in range(lo, hi + 1):
            # Count rejected candidates as well as recursive visits.
            spend()
            table[a, b] = value
            rows[a] -= value
            columns[b] -= value
            possible = True
            for name, event in EVENTS.items():
                fixed = sum(table[c] for c in event if c in table)
                pending = [c for c in later if c in event]
                event_lo, event_hi = _event_range(box, pending)
                want_lo, want_hi = coordinates["event", name]
                if fixed + event_hi < want_lo or fixed + event_lo > want_hi:
                    possible = False
                    break
            if possible:
                visit(i + 1)
            rows[a] += value
            columns[b] += value
            del table[a, b]

    try:
        visit(0)
    except _EnumerationBudget:
        return {"status": "node_budget_exhausted", "nodes_visited": budget,
                "feasible_table_count": None, "ranges": None}
    qual.require(feasible > 0, "detached transportation joint aggregate constraints are infeasible")
    return {"status": "completed", "nodes_visited": nodes,
            "feasible_table_count": feasible,
            "ranges": {k: (minima[k], maxima[k]) for k in COORDINATES}}


def analyze(previous, current, projection, *, enumeration_nodes=DEFAULT_ENUMERATION_NODES):
    """Check and tighten disclosed scalar constraints; fail closed on conflict.

    The exact bounded enumeration is optional. A budget of zero requests
    only flow-based necessary bounds. Neither feasible nor exhausted
    search establishes a task-level assignment or cross-model agreement.
    """
    left, right, n = _margins(previous, current)
    budget = qual.integer(enumeration_nodes, 0, MAX_ENUMERATION_NODES)
    supplied = parse_projection(projection, n)
    original = base.intervals(base.bounds(left, right))
    coordinates = {key: _intersect(supplied[key], original[key]) for key in COORDINATES}
    box = {(a, b): coordinates["cell", a, b] for a, b in CELLS}
    stabilized = _propagate_all(left, right, coordinates, box)
    ranges = _flow_ranges(left, right, coordinates, box)
    enumeration = {"status": "not_requested", "nodes_visited": 0,
                   "feasible_table_count": None, "ranges": None}
    if budget:
        tight_box = {(a, b): ranges["cell", a, b] for a, b in CELLS}
        enumeration = _enumerate(left, right, tight_box, ranges, budget)
    exact = enumeration["ranges"]
    return {
        "planned_task_count": n,
        "previous_reference_counts": left,
        "current_reference_counts": right,
        "supplied_count_ranges": base.projection(supplied),
        "cell_box_feasible": True,
        "propagation_stabilized_within_budget": stabilized,
        "flow_necessary_outer_count_ranges": base.projection(ranges),
        "enumeration": {
            "status": enumeration["status"],
            "node_budget": budget,
            "nodes_visited": enumeration["nodes_visited"],
            "feasible_aggregate_table_count": enumeration["feasible_table_count"],
            "exact_scalar_count_ranges": None if exact is None else base.projection(exact),
        },
        "all_disclosed_aggregate_constraints_jointly_feasible": True if exact is not None else None,
        "individual_task_assignments_reconstructed": False,
        "overlapping_outcome_strata_jointly_reconstructed": False,
        "statistical_confidence_intervals_computed": False,
    }
