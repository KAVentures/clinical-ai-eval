"""Detached group routing arithmetic checks using native state masks.

Group-level state distributions do not reveal the underlying group IDs.
Only disclosed marginal counts, logical ranges, and fixed group roster
denominators are checked. Actual attainable states must still be replayed
from the original task-level inputs before scientific use.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev
from . import citation_screening_policy as routing
from . import citation_retained_group_routing as native
from . import citation_retained_detached_aggregates as aggregates
from . import citation_retained_detached_group_capacity as group_capacity


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _index(rows, fields, limit):
    result = {}
    for row in qual.array(rows, limit):
        key = tuple(qual.token(row[field]) for field in fields)
        qual.require(key not in result, "duplicate detached routing row")
        result[key] = row
    return result


def _group_roster(cells):
    groups = {}
    for row in cells:
        groups.setdefault(row["group_id"], []).append(row)
    return {ident: (len(rows), sum(row["planned_task_counts"] is not None for row in rows))
            for ident, rows in groups.items()}


def _range(value, n, nonnegative=False):
    low = qual.integer(value["lower_count"], 0 if nonnegative else -n, n)
    high = qual.integer(value["upper_count"], low, n)
    _equal(value, native._range(low, high, n), "detached routing range fraction differs")
    return low, high


def _state_mask(rows):
    mask = 0
    for row in qual.array(rows, 4, 1):
        qual.fields(row, ("first", "second"))
        a, b = row["first"], row["second"]
        qual.require(type(a) is bool and type(b) is bool, "detached routing state is not boolean")
        bit = 1 << (int(a) | (int(b) << 1))
        qual.require(not (mask & bit), "duplicate detached routing event pair")
        mask |= bit
    return mask


def _distribution(rows, n, *, cartesian=False):
    counts = Counter()
    for row in qual.array(rows, native.ALL_STATES):
        qual.fields(row, ("attainable_event_pairs", "group_count"))
        mask = _state_mask(row["attainable_event_pairs"])
        qual.require(mask not in counts, "duplicate detached routing state mask")
        count = qual.integer(row["group_count"], 1, n)
        if cartesian:
            states = native._states(mask)
            a = {s & 1 for s in states}
            b = {s & 2 for s in states}
            qual.require(len(states) == len(a) * len(b), "detached matched-arm mask is not Cartesian")
        counts[mask] = count
    qual.require(sum(counts.values()) == n, "detached routing state distribution denominator differs")
    _equal(rows, native._distribution(counts), "detached routing state distribution order differs")
    return counts


def _bounds(counts, function):
    low = high = 0
    for mask, count in counts.items():
        a, b = function(mask)
        low += a * count
        high += b * count
    return low, high


def _outer_distribution(known, outer, missing):
    """Check that some missing-group allocation can generate the disclosed outer masks.

    Native outer closure is idempotent. Nonfixed masks can only lose
    groups; every lost group moves to its unique fixed closure. The
    remainder of missing groups may already have fixed masks. This
    checks aggregate feasibility, not the actual allocation by group.
    """
    moves = Counter()
    changed = fixed = 0
    for mask in range(1, native.ALL_STATES + 1):
        closure = native._outer(mask, True)
        if closure == mask:
            fixed += known[mask]
        else:
            amount = known[mask] - outer[mask]
            qual.require(amount >= 0, "detached outer distribution invents nonfixed masks")
            moves[closure] += amount
            changed += amount
    for mask in range(1, native.ALL_STATES + 1):
        if native._outer(mask, True) == mask:
            qual.require(outer[mask] == known[mask] + moves[mask],
                         "detached outer distribution closure count differs")
    qual.require(changed <= missing <= changed + fixed,
                 "detached outer distribution incompatible with missing group count")


def _event(row, n, missing, table):
    name = row["event"]
    ref, route = native._event(name)
    positive = table[ref, route]
    possible = positive + table["unknown", route]
    known = _range(row["known_task_roster_logical_range"], n, True)
    outer = _range(row["all_planned_group_conservative_outer_range"], n, True)
    established = qual.integer(row["groups_with_event_established_on_known_tasks"], 0, n)
    excluded = qual.integer(row["groups_with_event_excluded_on_complete_task_rosters"], 0, n)
    uncertain = qual.integer(row["groups_with_uncertain_event_on_known_tasks"], 0, n)
    qual.require(row["groups_with_unknown_response_task_roster"] == missing and
                 established == known[0] and uncertain == known[1]-known[0] and
                 outer[0] == known[0] and outer[1] == n-excluded and
                 known[1] <= outer[1] <= min(n, known[1]+missing),
                 "detached routing event group denominator differs")
    qual.require(known[0] <= positive and known[1] <= possible and
                 bool(known[0]) == bool(positive) and bool(known[1]) == bool(possible),
                 "detached routing event bounds disagree with task counts")
    return known, outer


def _paired(row, n, first, second, *, missing=None, cartesian=False):
    known = _distribution(row["known_task_roster_state_distribution"], n, cartesian=cartesian)
    outer = _distribution(row["all_planned_group_outer_state_distribution"], n, cartesian=cartesian)
    for counts, field in ((known, "known_task_roster_second_minus_first"),
                          (outer, "all_planned_group_second_minus_first_outer_range")):
        _equal(row[field], native._range(*_bounds(counts, native._contrast_bounds), n),
               "detached routing paired contrast differs from disclosed masks")
    for bit, expected in ((1, first), (2, second)):
        qual.require(_bounds(known, lambda mask: native._event_bounds(mask, bit)) == expected[0] and
                     _bounds(outer, lambda mask: native._event_bounds(mask, bit)) == expected[1],
                     "detached routing paired marginal event bounds differ")
    if missing is not None:
        _outer_distribution(known, outer, missing)


def _union_count(first, second, combined, n, shared_min=0):
    """Necessary cardinality bounds for the union of two group subsets."""
    qual.require(max(first, second) <= combined <= min(n, first+second-shared_min),
                 "detached combined routing union denominator differs")


def _supports(left, right, merged):
    """Build allowed pairwise supports of the native OR convolution."""
    supports = (set(), set(), set())
    low, high = Counter(), Counter()
    n = sum(left.values())
    for a, x in left.items():
        for b, y in right.items():
            c = native._combine(a, b)
            low[c] += max(0, x+y-n)
            high[c] += min(x, y)
            if merged[c] > 0:
                supports[0].add((a,b))
                supports[1].add((a,c))
                supports[2].add((b,c))
    return supports, low, high


def _transport_possible(left, right, edges):
    """Check integral bipartite marginal feasibility via augmenting paths.

    At most fifteen masks per side are possible. Capacities count groups,
    not individual records, so running time does not scale with the
    number of underlying group occurrences. This is a necessary
    pairwise projection test, not a three-way assignment solver.
    """
    from collections import deque

    left = {key: value for key, value in left.items() if value > 0}
    right = {key: value for key, value in right.items() if value > 0}
    n = sum(left.values())
    qual.require(n == sum(right.values()), "detached mask transport denominator differs")
    if n == 0:
        return True
    source, sink = ("source", 0), ("sink", 0)
    capacity = {}
    neighbors = {}

    def add(a, b, amount):
        capacity[a,b] = amount
        capacity[b,a] = 0
        neighbors.setdefault(a, []).append(b)
        neighbors.setdefault(b, []).append(a)

    for a, value in sorted(left.items()):
        add(source, ("left", a), value)
    for a,b in sorted(edges):
        if a in left and b in right:
            add(("left",a), ("right",b), n)
    for b,value in sorted(right.items()):
        add(("right",b), sink, value)
    total = 0
    while total < n:
        parent = {source: None}
        queue = deque([source])
        while queue and sink not in parent:
            a = queue.popleft()
            for b in neighbors.get(a, ()):
                if b not in parent and capacity[a,b] > 0:
                    parent[b] = a
                    queue.append(b)
        if sink not in parent:
            return False
        amount = n-total
        b = sink
        while b != source:
            a = parent[b]
            amount = min(amount, capacity[a,b])
            b = a
        b = sink
        while b != source:
            a = parent[b]
            capacity[a,b] -= amount
            capacity[b,a] += amount
            b = a
        total += amount
    return True


def _combine_distributions(left, right, combined):
    """Check necessary constraints from separate domain mask histograms.

    The native combined mask is the OR convolution of the two domains
    for each group. Detached histograms hide the coupling. Bounds on
    each combined mask and feasible pairwise projections must hold;
    they do not prove a joint three-way allocation is attainable.
    """
    n = sum(left.values())
    qual.require(n == sum(right.values()) == sum(combined.values()),
                 "detached combined routing mask denominator differs")
    supports, low, high = _supports(left, right, combined)
    for mask in range(1, native.ALL_STATES+1):
        qual.require(low[mask] <= combined[mask] <= high[mask],
                     "detached combined routing mask count outside domain bounds")
    for a,b,edges in ((left,right,supports[0]), (left,combined,supports[1]),
                      (right,combined,supports[2])):
        qual.require(_transport_possible(a,b,edges),
                     "detached combined routing masks have incompatible pairwise margins")


def _distribution_triplet(rows, n, *, cartesian=False):
    for field in ("known_task_roster_state_distribution", "all_planned_group_outer_state_distribution"):
        a,b,c = [_distribution(row[field], n, cartesian=cartesian) for row in rows]
        _combine_distributions(a,b,c)


def _domain_rows(view):
    """Index the existing three domain tables for consistency checks."""
    result = {}
    for domain in native.DOMAINS:
        value = view["domains"][domain]
        policies = {(r["policy_id"],):r for r in value["policy_results"]}
        pairs = {(r["first_policy"],r["second_policy"]):r for r in value["paired_policy_results"]}
        result[domain] = policies,pairs
    return result


def _events(row):
    return {entry["event"]:entry for entry in row["events"]}


def _single_domain_union(first, second, combined, n, missing):
    for route in routing.ROUTES:
        values = [r["groups_with_at_least_one_known_task_routed"][route] for r in (first,second,combined)]
        _union_count(*values, n)
    event_maps = [_events(row) for row in (first,second,combined)]
    for name in native.EVENTS:
        rows = [events[name] for events in event_maps]
        for field in ("known_task_roster_logical_range", "all_planned_group_conservative_outer_range"):
            for endpoint in ("lower_count", "upper_count"):
                values = [row[field][endpoint] for row in rows]
                # All missing-roster groups belong to the outer upper
                # event set in both domains, even with no known tasks.
                shared = missing if field == "all_planned_group_conservative_outer_range" and endpoint == "upper_count" else 0
                _union_count(*values, n, shared)


def _arm_domain_union(view, n, missing):
    data = _domain_rows(view)
    domains = [data[domain] for domain in native.DOMAINS]
    for key in domains[0][0]:
        rows = [d[0][key] for d in domains]
        _single_domain_union(*rows, n, missing)
    for key in domains[0][1]:
        event_maps = [_events(d[1][key]) for d in domains]
        for name in native.EVENTS:
            _distribution_triplet([events[name] for events in event_maps], n)


def _matched_domain_union(view, n):
    domains = [{r["policy_id"]:r for r in view["domains"][domain]} for domain in native.DOMAINS]
    for ident in domains[0]:
        event_maps = [_events(rows[ident]) for rows in domains]
        for name in native.EVENTS:
            # Cartesian arm-specific unknown-label completions remain
            # independent across task domains. The same native OR
            # convolution therefore applies to the matched arm masks.
            _distribution_triplet([events[name] for events in event_maps], n, cartesian=True)


def _policy_tables(base):
    summary = aggregates._summary(base)
    return {ident: {**{domain: summary["policy_cells"][ident, domain] for domain in ev.DOMAINS},
                    "combined": aggregates._sum_counters(summary["policy_cells"][ident, d] for d in ev.DOMAINS)}
            for ident in summary["policies"]}


def _arm(view, base, cells):
    groups = _group_roster(cells)
    n = len(groups)
    missing = sum(a != b for a,b in groups.values())
    _equal({k: view[k] for k in ("planned_declared_group_count", "planned_response_cell_count",
                                "response_cells_with_known_task_roster", "groups_with_complete_response_task_rosters",
                                "groups_with_no_known_response_task_roster")},
           {"planned_declared_group_count": n, "planned_response_cell_count": len(cells),
            "response_cells_with_known_task_roster": sum(b for _,b in groups.values()),
            "groups_with_complete_response_task_rosters": n-missing,
            "groups_with_no_known_response_task_roster": sum(b == 0 for _,b in groups.values())},
           "detached routing group roster denominator differs")
    tables = _policy_tables(base)
    expected_ids = {(ident,) for ident in tables}
    expected_pairs = set(combinations(sorted(tables), 2))
    bounds = {}
    qual.fields(view["domains"], native.DOMAINS)
    for domain in native.DOMAINS:
        value = view["domains"][domain]
        qual.fields(value, ("known_task_count", "policy_results", "paired_policy_results"))
        rows = _index(value["policy_results"], ("policy_id",), routing.MAX_POLICIES)
        pairs = _index(value["paired_policy_results"], ("first_policy", "second_policy"), len(expected_pairs))
        qual.require(set(rows) == expected_ids and set(pairs) == expected_pairs, "detached routing policy roster differs")
        for (ident,), row in rows.items():
            table = tables[ident][domain]
            total = aggregates._outcomes(table, routing.ROUTES)
            qual.require(value["known_task_count"] == sum(total.values()), "detached routing task denominator differs")
            _equal(row["known_task_route_counts"], dict(total), "detached routing route counts differ")
            qual.require(row["groups_with_unknown_response_task_roster"] == missing and
                         row["actual_clinician_minutes_measured"] is False,
                         "detached routing group missingness or authority differs")
            counts = aggregates._counts(row["groups_with_at_least_one_known_task_routed"], routing.ROUTES, n)
            for route in routing.ROUTES:
                qual.require(counts[route] <= total[route] and bool(counts[route]) == bool(total[route]),
                             "detached routing group route count differs")
            events = _index(row["events"], ("event",), len(native.EVENTS))
            qual.require(set(events) == {(e,) for e in native.EVENTS}, "detached routing event roster differs")
            for (event,), record in events.items():
                bounds[domain, ident, event] = _event(record, n, missing, table)
        for (a,b), row in pairs.items():
            events = _index(row["events"], ("event",), len(native.EVENTS))
            qual.require(set(events) == {(e,) for e in native.EVENTS}, "detached paired policy event roster differs")
            for (event,), record in events.items():
                qual.require(record["direction_is_not_policy_ranking"] is True, "detached routing claims policy ranking")
                _paired(record, n, bounds[domain,a,event], bounds[domain,b,event], missing=missing)
    _arm_domain_union(view, n, missing)
    group_capacity.check_arm(view, cells, tables)
    return groups, bounds, set(tables)


def check(view, base):
    arms = _index(view["by_target_arm"], ("arm_id",), aggregates.retained.cohort.MAX_ARMS)
    original = _index(base["by_arm"], ("arm_id",), aggregates.retained.cohort.MAX_ARMS)
    qual.require(set(arms) == set(original), "detached routing target arm roster differs")
    data = {}
    for key, row in arms.items():
        data[key[0]] = _arm(row, original[key], [c for c in base["children"] if c["arm_id"] == key[0]])
    expected = set(combinations(sorted(data), 2))
    pairs = _index(view["matched_target_arm_diagnostics"], ("first_arm", "second_arm"), len(expected))
    qual.require(set(pairs) == expected, "detached routing matched arm roster differs")
    for (a,b), row in pairs.items():
        x, xb, xp = data[a]
        y, yb, yp = data[b]
        qual.require(set(x) == set(y) and xp == yp, "detached matched-arm group or policy roster differs")
        qual.require(all(x[g][0] == y[g][0] for g in x), "detached matched-arm cell roster differs")
        n = len(x)
        complete = sum(x[g][0] == x[g][1] and y[g][0] == y[g][1] for g in x)
        empty = sum(x[g][1] == y[g][1] == 0 for g in x)
        qual.require(row["planned_matched_group_count"] == n and row["causal_comparison_established"] is False,
                     "detached matched-arm comparison denominator or authority differs")
        qual.fields(row["domains"], native.DOMAINS)
        for domain, records in row["domains"].items():
            policies = _index(records, ("policy_id",), routing.MAX_POLICIES)
            qual.require(set(policies) == {(ident,) for ident in xp}, "detached matched-arm policy roster differs")
            for (ident,), record in policies.items():
                events = _index(record["events"], ("event",), len(native.EVENTS))
                qual.require(set(events) == {(e,) for e in native.EVENTS}, "detached matched-arm event roster differs")
                for (event,), item in events.items():
                    qual.require(item["planned_matched_group_count"] == n and
                                 item["matched_groups_with_complete_both_arm_task_rosters"] == complete and
                                 item["matched_groups_with_no_known_task_roster_in_either_arm"] == empty and
                                 item["shared_reference_labels_assumed_across_arms"] is False and
                                 item["direction_is_not_model_ranking"] is True,
                                 "detached matched-arm event denominator or authority differs")
                    _paired(item,n,xb[domain,ident,event],yb[domain,ident,event],cartesian=True)

        _matched_domain_union(row, n)
