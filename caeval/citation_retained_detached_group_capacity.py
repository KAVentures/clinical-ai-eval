"""Necessary group capacity checks on detached routing projections.

Group membership and planned task counts are disclosed in the retained
report. Routes and reference labels are disclosed only as pooled tables.
This module checks group occupancy bounds derived from those margins,
not the original group/task assignments or clinical outcome risk.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from itertools import accumulate

from . import citation_applicability as qual
from . import citation_retained_group_routing as native
from . import citation_screening_policy as routing
from . import citation_evaluator_comparison as ev


class Capacity:
    """A fixed group task-capacity profile, with prefix-sum occupancy bounds."""

    def __init__(self, counts):
        values = list(counts)
        qual.require(all(type(value) is int and value >= 0 for value in values),
                     "invalid detached group task capacity")
        self.counts = tuple(sorted((value for value in values if value), reverse=True))
        self.prefix = (0, *accumulate(self.counts))
        self.total = self.prefix[-1]
        self.nonempty = len(self.counts)

    def range(self, tasks):
        """Minimum and maximum groups occupied by any subset of these tasks."""
        qual.require(type(tasks) is int and 0 <= tasks <= self.total,
                     "detached task count exceeds group capacity")
        # Filling the largest groups minimizes the number needed.
        return bisect_left(self.prefix, tasks), min(tasks, self.nonempty)

    def check(self, tasks, groups):
        low, high = self.range(tasks)
        qual.require(type(groups) is int and low <= groups <= high,
                     "detached routing group occupancy outside task capacity")

    def occupancy_limit(self, categories):
        """One group can occupy at most one slot per category per task."""
        return sum(min(value, categories) for value in self.counts)


def _profiles(cells):
    """Known reference capacity excludes cells with no supplied reference.

    A supplied reference is not proof of any resolved label; all its
    tasks are only an upper capacity for known adverse/nonadverse counts.
    Missing plans contribute zero *known* task capacity, not an assertion
    that the actual response contained no tasks.
    """
    all_tasks = {domain: Counter() for domain in native.DOMAINS}
    supplied = {domain: Counter() for domain in native.DOMAINS}
    absent = {domain: Counter() for domain in native.DOMAINS}
    for row in cells:
        counts = row["planned_task_counts"]
        if counts is None:
            continue
        group = row["group_id"]
        full = {**counts, "combined": sum(counts.values())}
        selected = absent if row["reference_status"] == "reference_not_supplied" else supplied
        for domain, n in full.items():
            all_tasks[domain][group] += n
            selected[domain][group] += n
    return {
        domain: (Capacity(all_tasks[domain].values()), Capacity(supplied[domain].values()),
                 Capacity(absent[domain].values()))
        for domain in native.DOMAINS
    }


def _category_counts(table):
    return {route: sum(table[ref, route] for ref in ev.REFERENCES)
            for route in routing.ROUTES}


def check_policy(row, table, profiles):
    """Reconcile a policy's known group route counts with fixed capacities."""
    all_tasks, supplied, absent = profiles
    routes = _category_counts(table)
    groups = row["groups_with_at_least_one_known_task_routed"]
    qual.fields(groups, routing.ROUTES)
    qual.require(sum(routes.values()) == all_tasks.total,
                 "detached policy table task capacity denominator differs")
    for route, n in routes.items():
        all_tasks.check(n, groups[route])
    # Each nonempty known group has at least one route, and each
    # group can occupy no more route categories than it has tasks.
    occupancy = sum(groups.values())
    qual.require(all_tasks.nonempty <= occupancy <= all_tasks.occupancy_limit(len(routing.ROUTES)),
                 "detached routing total category occupancy outside group capacity")
    for event in row["events"]:
        ref, route = native._event(event["event"])
        positives = table[ref, route]
        possible = positives + table["unknown", route]
        bounds = event["known_task_roster_logical_range"]
        lower, upper = bounds["lower_count"], bounds["upper_count"]
        supplied.check(positives, lower)
        all_tasks.check(possible, upper)
        qual.require(lower <= upper <= groups[route],
                     "detached event occupancy exceeds route group occupancy")
        # The route count outside the possible event set is its
        # opposite known label. Every route group not in the possible
        # event set requires at least one such task.
        qual.require(groups[route]-upper <= routes[route]-possible,
                     "detached route groups exceed possible-event complement capacity")
        # Absent reference cells contain only unknown labels, so the
        # entire known-reference margin must fit the supplied cells.
        # This is checked globally as well, but retaining the local
        # guard keeps this helper independently auditable.
        qual.require(sum(table["unknown", route] for route in routing.ROUTES) >= absent.total,
                     "detached routing unknown reference capacity differs")


def check_arm(view, cells, tables):
    profiles = _profiles(cells)
    for domain, value in view["domains"].items():
        for row in value["policy_results"]:
            ident = row["policy_id"]
            check_policy(row, tables[ident][domain], profiles[domain])
