"""Necessary detached reference and evaluator availability constraints.

The transport discloses fixed task counts per cell and, in matched studies,
the total decoded attempts per evaluator and cell. It does not disclose
individual predictions or labels. These constraints check consistency of
those margins without reconstructing the underlying assignments.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_aggregates as aggregates

DOMAINS = aggregates.ev.DOMAINS
ABSENT = "reference_not_supplied"


def _sum_domains(rows):
    out = Counter()
    for row in rows:
        counts = row["planned_task_counts"]
        if counts is not None:
            out.update(counts)
    return out


def _reference_capacity(rows):
    """Tasks without a supplied reference must remain unknown.

    Full reviewer rosters may still yield indeterminate or contested
    labels. No minimum number of known labels is implied by a supplied
    reference. Unknown task rosters contribute no known task counts.
    """
    absent = [row for row in rows if row["reference_status"] == ABSENT]
    supplied = [row for row in rows if row["reference_status"] != ABSENT]
    return _sum_domains(absent), _sum_domains(supplied)


def _availability_interval(task_counts, decoded, domain):
    """Sharp count bounds for distributing decoded tasks across domains."""
    n = task_counts[domain]
    other = sum(task_counts.values()) - n
    qual.require(type(decoded) is int and 0 <= decoded <= n + other,
                 "detached decoded attempts exceed cell task count")
    return max(0, decoded-other), min(n, decoded)


def _availability_capacity(rows, locked, ident):
    """Sum per-cell intervals, separated by the reference supply status.

    All cells in the matched lock have already passed the native lock
    roster and parse count checks. A missing inventory has zero decoded
    attempts. A decoded abstention is available, not an unavailable task.
    """
    result = {}
    for absent in (False, True):
        total = 0
        low, high = Counter(), Counter()
        for row in rows:
            counts = row["planned_task_counts"]
            if counts is None or (row["reference_status"] == ABSENT) != absent:
                continue
            key = row["unit_id"], row["arm_id"]
            inventory = {entry["evaluator_id"]: entry for entry in locked[key]["evaluators"]}
            item = inventory[ident]
            parse = item["parse_state_counts"]
            decoded = 0 if parse is None else parse["decoded"]
            total += decoded
            for domain in DOMAINS:
                lo, hi = _availability_interval(counts, decoded, domain)
                low[domain] += lo
                high[domain] += hi
        result[absent] = (total, low, high)
    return result


def _split_feasible(absent_tasks, supplied_tasks, absent_capacity, supplied_capacity, tables):
    """Exact feasibility for these disclosed two-domain availability margins.

    Let x_d be decoded tasks from absent-reference cells in domain d.
    The absent cells can contribute only unknown-reference rows.
    Each x_d is constrained by its own per-cell bounds, the supplied
    cells' decoded capacity, and the unknown/available table margins.
    The two x_d must sum to the fixed absent-cell decoded total.

    This is a count-level feasibility check. It ignores which available
    predictions are flag, clear or abstain and cannot verify individual
    output assignments. Protected locks omit the necessary per-cell
    attempt counts, so the matched check must not be used there.
    """
    atotal, alo, ahi = absent_capacity
    stotal, slo, shi = supplied_capacity
    minimum, maximum = 0, 0
    decoded_total = 0
    for domain in DOMAINS:
        table = tables[domain]
        absent = absent_tasks[domain]
        supplied = supplied_tasks[domain]
        unknown_available = sum(table["unknown", pred] for pred in aggregates.ev.PREDICTIONS
                                if pred != "unavailable")
        unknown_unavailable = table["unknown", "unavailable"]
        all_available = sum(table[ref, pred] for ref in aggregates.ev.REFERENCES
                            for pred in aggregates.ev.PREDICTIONS if pred != "unavailable")
        decoded_total += all_available
        low = max(0, alo[domain], all_available-shi[domain], absent-unknown_unavailable,
                  all_available-supplied)
        high = min(absent, ahi[domain], all_available-slo[domain], unknown_available, all_available)
        if low > high:
            return False
        minimum += low
        maximum += high
    return decoded_total == atotal+stotal and minimum <= atotal <= maximum


def check_summary(rows, summary, locked=None):
    """Check one overall/arm scope; never pool protected partitions."""
    absent, supplied = _reference_capacity(rows)
    checked = aggregates._summary(summary)
    for domain in DOMAINS:
        refs = checked["references"][domain]
        qual.require(refs["unknown"] >= absent[domain] and
                     refs["adverse"] + refs["nonadverse"] <= supplied[domain],
                     "detached reference labels exceed supplied reference capacity")
    if locked is None:
        return
    for ident in checked["models"]:
        capacity = _availability_capacity(rows, locked, ident)
        tables = {domain: checked["model_cells"][ident, domain] for domain in DOMAINS}
        qual.require(_split_feasible(absent, supplied, capacity[True], capacity[False], tables),
                     "detached reference and evaluator availability margins are incompatible")


def check(scope, lock, report):
    """Apply identical necessary constraints to each original native view."""
    qual.require(scope in ("matched", "protected"), "unknown detached reference scope")
    locked = None
    if scope == "matched":
        locked = {(row["unit_id"], row["arm_id"]): row for row in lock["cells"]}
    views = [report] if scope == "matched" else report["by_partition"]
    for view in views:
        cells = view["children"]
        check_summary(cells, view["overall"], locked)
        for arm in view["by_arm"]:
            check_summary([row for row in cells if row["arm_id"] == arm["arm_id"]], arm, locked)
