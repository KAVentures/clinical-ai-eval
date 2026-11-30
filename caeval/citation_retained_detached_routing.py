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
    _equal(row["groups_with_unknown_response_task_roster"], missing, "detached routing event missing group count differs")
    qual.require(established == known[0] and uncertain == known[1]-known[0] and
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


def _policy_tables(base):
    summary = aggregates._summary(base)
    return {ident: {**{domain: summary["policy_cells"][ident, domain] for domain in ev.DOMAINS},
                    "combined": aggregates._sum_counters(summary["policy_cells"][ident, d] for d in ev.DOMAINS)}
            for ident in summary["policies"]}


def _union_count(first, second, combined, n):
    """Bound a union of two disclosed group-count margins.

    Group identifiers are not present in the routing projection. The
    combined count cannot identify the intersection, but it must lie
    between the largest marginal and their sum capped by the roster.
    """
    for count in (first, second, combined):
        qual.integer(count, 0, n)
    qual.require(max(first, second) <= combined <= min(n, first+second),
                 "detached routing combined domain group union differs")


def _combined_groups(n, policies, route_groups, bounds):
    """Reconcile coverage/source group existence with the combined view.

    For a fixed policy and route, a group has a routed task in the
    combined domain iff at least one original domain has that route.
    The same union relationship holds for established or possible
    event existence, separately on known and conservative outer
    rosters. We compare only cardinalities: no hidden group assignments
    or reference-label intersections are reconstructed.
    """
    for ident in policies:
        for route in routing.ROUTES:
            _union_count(route_groups["coverage",ident][route],
                         route_groups["source",ident][route],
                         route_groups["combined",ident][route], n)
        for event in native.EVENTS:
            a = bounds["coverage",ident,event]
            b = bounds["source",ident,event]
            c = bounds["combined",ident,event]
            for roster in range(2):
                for endpoint in range(2):
                    _union_count(a[roster][endpoint], b[roster][endpoint],
                                 c[roster][endpoint], n)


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
    route_groups = {}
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
            _equal(value["known_task_count"], sum(total.values()), "detached routing task denominator differs")
            _equal(row["known_task_route_counts"], dict(total), "detached routing route counts differ")
            _equal(row["groups_with_unknown_response_task_roster"], missing, "detached routing missing group count differs")
            qual.require(row["actual_clinician_minutes_measured"] is False,
                         "detached routing group missingness or authority differs")
            counts = aggregates._counts(row["groups_with_at_least_one_known_task_routed"], routing.ROUTES, n)
            route_groups[domain,ident] = counts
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
    _combined_groups(n, tables, route_groups, bounds)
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
        _equal(row["planned_matched_group_count"], n, "detached routing matched group count differs")
        qual.require(row["causal_comparison_established"] is False,
                     "detached matched-arm comparison denominator or authority differs")
        qual.fields(row["domains"], native.DOMAINS)
        for domain, records in row["domains"].items():
            policies = _index(records, ("policy_id",), routing.MAX_POLICIES)
            qual.require(set(policies) == {(ident,) for ident in xp}, "detached matched-arm policy roster differs")
            for (ident,), record in policies.items():
                events = _index(record["events"], ("event",), len(native.EVENTS))
                qual.require(set(events) == {(e,) for e in native.EVENTS}, "detached matched-arm event roster differs")
                for (event,), item in events.items():
                    _equal({key: item[key] for key in ("planned_matched_group_count",
                                                       "matched_groups_with_complete_both_arm_task_rosters",
                                                       "matched_groups_with_no_known_task_roster_in_either_arm")},
                           {"planned_matched_group_count": n,
                            "matched_groups_with_complete_both_arm_task_rosters": complete,
                            "matched_groups_with_no_known_task_roster_in_either_arm": empty},
                           "detached matched-arm event group counts differ")
                    qual.require(item["shared_reference_labels_assumed_across_arms"] is False and
                                 item["direction_is_not_model_ranking"] is True,
                                 "detached matched-arm event denominator or authority differs")
                    _paired(item,n,xb[domain,ident,event],yb[domain,ident,event],cartesian=True)
