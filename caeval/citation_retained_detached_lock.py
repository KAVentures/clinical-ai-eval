"""Detached native lock roster checks using disclosed metadata only.

The original cohort inventory and raw plans are not part of this transport.
We can check necessary invariants of the native lock projection, but cannot
prove that the frozen cohort design or inventory was independently replayed.
Protected locks deliberately do not disclose the matched evaluator roster.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_batches as batches
from . import citation_research_separation as separation

MATCHED_FIELDS = (
    "unit_id", "arm_id", "group_id", "status", "inventory_reason", "plan_sha256",
    "comparison_design_sha256", "policy_design_sha256", "presentation_sha256",
    "planned_task_counts", "evaluators",
)
PROTECTED_FIELDS = (
    "unit_id", "arm_id", "partition", "response_plan_status", "plan_sha256",
    "presentation_sha256", "planned_task_counts",
)
EVALUATOR_FIELDS = (
    "evaluator_id", "mode", "packet_sha256", "manifest_sha256", "planned_batch_count",
    "attempt_inventory_status", "output_sha256", "artifact_receipt_sha256",
    "missing_attempt_task_count", "parse_state_counts", "missing_batch_indices",
)


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _tasks(value):
    qual.fields(value, ev.DOMAINS)
    result = {key: qual.integer(value[key], 0, ev.MAX_TASKS) for key in ev.DOMAINS}
    qual.require(sum(result.values()) <= ev.MAX_TASKS, "detached lock cell task budget exceeded")
    return result


def _presentation(row, task_count):
    qual.fields(row, EVALUATOR_FIELDS)
    ident = qual.token(row["evaluator_id"])
    mode = row["mode"]
    qual.require(mode in ("full", "batched"), "detached lock presentation mode differs")
    qual.digest(row["packet_sha256"])
    status = row["attempt_inventory_status"]
    qual.require(status in ("not_supplied", "complete", "partial_batch"), "unknown detached lock inventory status")
    if mode == "full":
        qual.require(row["manifest_sha256"] is None and row["planned_batch_count"] is None
                     and row["missing_batch_indices"] is None and status != "partial_batch",
                     "detached full presentation contains batch metadata")
    else:
        qual.digest(row["manifest_sha256"])
        n = qual.integer(row["planned_batch_count"], 1, batches.limits.MAX_BATCHES)
        qual.require(n <= max(task_count, 1), "detached batch count exceeds task roster")
        if status == "not_supplied":
            qual.require(row["missing_batch_indices"] is None, "absent detached inventory contains batch indices")
        else:
            missing = qual.array(row["missing_batch_indices"], n)
            for index in missing:
                qual.integer(index, 0, n-1)
            qual.require(missing == sorted(set(missing)), "detached batch index roster differs")
            qual.require(bool(missing) == (status == "partial_batch"), "detached batch completeness differs")
            missing_tasks = qual.integer(row["missing_attempt_task_count"], 0, task_count)
            if task_count:
                qual.require(len(missing) <= missing_tasks <= task_count - (n-len(missing)),
                             "detached missing task count incompatible with batch roster")
            else:
                qual.require(missing_tasks == 0, "empty detached presentation claims missing tasks")
    return ident, mode


def _cell(row, scope, plans):
    matched = scope == "matched"
    qual.fields(row, MATCHED_FIELDS if matched else PROTECTED_FIELDS)
    status = row["status"] if matched else row["response_plan_status"]
    qual.require(status in retained.STATES, "invalid detached locked response status")
    pin = row["plan_sha256"]
    if status == "response_unavailable":
        qual.require(pin is None, "unavailable detached response claims a plan")
        if matched:
            qual.require(isinstance(row["inventory_reason"], str) and row["inventory_reason"] in cohort.UNAVAILABLE,
                         "invalid detached unavailable response reason")
    else:
        pin = qual.digest(pin)
        qual.require(pin not in plans, "detached response plan reused across cells")
        plans.add(pin)
        if matched:
            qual.require(row["inventory_reason"] is None, "available detached response claims unavailable reason")
    if status != "response_plan_replayed":
        qual.require(row["presentation_sha256"] is None and row["planned_task_counts"] is None,
                     "unknown detached lock roster claims task or presentation metadata")
        if matched:
            qual.require(all(row[key] is None for key in ("comparison_design_sha256", "policy_design_sha256", "evaluators")),
                         "unknown detached lock roster claims evaluator metadata")
        return status, None, None
    qual.digest(row["presentation_sha256"])
    tasks = _tasks(row["planned_task_counts"])
    modes = None
    if matched:
        qual.digest(row["comparison_design_sha256"])
        qual.digest(row["policy_design_sha256"])
        modes = {}
        for evaluator in qual.array(row["evaluators"], ev.MAX_EVALUATORS, 1):
            ident, mode = _presentation(evaluator, sum(tasks.values()))
            qual.require(ident not in modes, "duplicate detached lock evaluator")
            modes[ident] = mode
        qual.require(list(modes) == sorted(modes), "detached lock evaluator order differs")
    return status, tasks, modes


def _rectangular(units, arms):
    qual.require(len(units) <= cohort.MAX_UNITS and len(arms) <= cohort.MAX_ARMS,
                 "detached lock unit or arm budget exceeded")
    for value in units.values():
        qual.require(value == arms, "detached lock unit-by-arm roster is incomplete")


def check_lock(scope, lock):
    """Check all disclosed original lock cells before reference-dependent IO."""
    qual.require(scope in ("matched", "protected"), "unknown detached lock scope")
    qual.require(lock["reference_labels_consumed"] is False, "detached lock claims reference access")
    qual.require(lock["output_frozen_before_reference_access_verified"] is False,
                 "detached lock claims verified chronology")
    matched = scope == "matched"
    if matched:
        qual.digest(lock["presentation_roster_sha256"])
        qual.integer(lock["retained_plan_bytes_replayed"], 0, retained.MAX_PLAN_BYTES)
        qual.integer(lock["retained_raw_bytes_replayed"], 0, retained.MAX_RAW_BYTES)
    else:
        qual.digest(lock["retained_artifact_lock_sha256"])
    plans = set()
    rows = {}
    groups = {}
    units = {}
    arms = set()
    states = Counter()
    task_counts = Counter()
    roster = None
    for row in qual.array(lock["cells"], retained.MAX_CELLS):
        qual.require(isinstance(row, dict), "detached lock cell must be an object")
        unit, arm = qual.token(row["unit_id"]), qual.token(row["arm_id"])
        key = unit, arm
        qual.require(key not in rows, "duplicate detached response cell")
        rows[key] = row
        arms.add(arm)
        units.setdefault(unit, set()).add(arm)
        if matched:
            label = qual.token(row["group_id"])
        else:
            label = row["partition"]
            qual.require(isinstance(label, str) and label in separation.PROTECTED,
                         "detached protected lock contains nonprotected cell")
        qual.require(unit not in groups or groups[unit] == label, "detached lock unit scope differs across arms")
        groups[unit] = label
        status, tasks, modes = _cell(row, scope, plans)
        states[None if matched else label, status] += 1
        if tasks is not None:
            task_counts.update(tasks)
        if modes is not None:
            qual.require(roster is None or modes == roster, "detached lock presentation roster differs across cells")
            roster = modes
    qual.require(list(rows) == sorted(rows), "detached lock cell order differs")
    _rectangular(units, arms)
    if matched or units:
        qual.require(bool(units) and len(arms) >= 2, "detached lock matched roster is incomplete")
    for count in task_counts.values():
        qual.integer(count, 0, ev.MAX_TASKS)
    if matched:
        qual.require(qual.integer(lock["planned_cell_count"], 0, retained.MAX_CELLS) == len(rows),
                     "detached lock response denominator differs")
        _equal(lock["response_plan_status_counts"], {s: states[None, s] for s in retained.STATES},
               "detached lock status denominator differs")
        _equal(lock["planned_task_counts_on_retained_plans"], {d: task_counts[d] for d in ev.DOMAINS},
               "detached lock task denominator differs")
        if roster is not None:
            # Reuse the canonical detached artifact-count checks even
            # before a reference-dependent member is opened.
            from . import citation_retained_detached_aggregates as aggregates
            aggregates._lock_inventory(lock["cells"], roster)
    else:
        qual.require(qual.integer(lock["protected_planned_cell_count"], 0, retained.MAX_CELLS) == len(rows),
                     "detached protected lock response denominator differs")
        _equal(lock["by_partition"], [
            {"partition": p, "response_plan_status_counts": {s: states[p, s] for s in retained.STATES}}
            for p in sorted(separation.PROTECTED)], "detached protected lock partition denominator differs")
        excluded = lock["nonprotected_cells_excluded"]
        qual.require(isinstance(excluded, dict) and set(excluded) <= set(separation.PARTITIONS)-separation.PROTECTED,
                     "detached excluded partition roster differs")
        total = len(rows)
        for count in excluded.values():
            total += qual.integer(count, 1, retained.MAX_CELLS)
            if arms:
                qual.require(count % len(arms) == 0, "detached excluded cell count is not a full arm roster")
        qual.integer(total, 0, retained.MAX_CELLS)
    return rows, arms, roster


def check_report(scope, lock, report):
    """Reconcile the disclosed arm and unit group roster with the native lock."""
    rows, arms, roster = check_lock(scope, lock)
    views = [report] if scope == "matched" else report["by_partition"]
    groups = {}
    expected_arms = None
    for view in views:
        current = [qual.token(row["arm_id"]) for row in qual.array(view["by_arm"], cohort.MAX_ARMS)]
        qual.require(len(current) >= 2 and current == sorted(set(current)), "detached report arm roster differs")
        if expected_arms is None:
            expected_arms = set(current)
        else:
            qual.require(set(current) == expected_arms, "detached report partition arm rosters differ")
        if arms:
            qual.require(set(current) == arms, "detached report arm roster differs from lock")
        for row in view["children"]:
            unit = qual.token(row["unit_id"])
            group = qual.token(row["group_id"])
            qual.require(unit not in groups or groups[unit] == group, "detached report unit group differs across arms")
            groups[unit] = group
        if roster is not None:
            ident = [qual.token(row["evaluator_id"]) for row in view["overall"]["evaluator_results_on_known_task_rosters"]]
            qual.require(len(ident) == len(roster) and set(ident) == set(roster),
                         "detached report evaluator roster differs from lock")
    if scope == "protected":
        for count in lock["nonprotected_cells_excluded"].values():
            qual.require(count % len(expected_arms) == 0, "detached excluded cell count is not a full arm roster")
    return True
