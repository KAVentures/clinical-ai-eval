"""Detached retained-report aggregate consistency, not scientific replay.

The retained report already carries exact contingency tables. Reuse its
native metric functions rather than implementing a second scoring engine.
This module checks arithmetic, cross-table denominators, fixed identities,
and additive arm projections. It cannot infer individual task labels,
actual provider execution, reference correctness or clinical validity.
"""
from __future__ import annotations

from collections import Counter
from itertools import product

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_artifacts as artifacts
from . import citation_screening_policy as routing
from . import citation_evaluator_cohort_retained as retained
from . import citation_research_separation as separation

INVENTORIES = ("complete_inventories", "partial_batch_inventories", "missing_inventories")
LOCK_STATES = {"complete": "complete_inventories", "partial_batch": "partial_batch_inventories",
               "not_supplied": "missing_inventories"}


def _equal(left, right, message):
    qual.require(qual.canonical(left) == qual.canonical(right), message)


def _count(value, upper):
    return qual.integer(value, 0, upper)


def _counts(value, keys, upper):
    qual.fields(value, tuple(keys), "detached aggregate count roster differs")
    return Counter({name: _count(value[name], upper) for name in keys})


def _index(rows, field, limit, minimum=0):
    out = {}
    for row in qual.array(rows, limit, minimum):
        qual.require(isinstance(row, dict), "detached aggregate row must be an object")
        key = qual.token(row[field])
        qual.require(key not in out, "duplicate detached aggregate identity")
        out[key] = row
    return out


def _cells(view, name, second, outcomes, n):
    """Read an exact rectangular count table, including explicit zero cells."""
    expected = set(product(ev.REFERENCES, outcomes))
    out = Counter()
    seen = set()
    for row in qual.array(view[name], len(expected), len(expected)):
        qual.fields(row, ("reference", second, "count"))
        ref, outcome = row["reference"], row[second]
        qual.require(isinstance(ref, str) and isinstance(outcome, str),
                     "invalid detached aggregate cell label")
        key = ref, outcome
        qual.require(key in expected and key not in seen, "detached aggregate cell roster differs")
        seen.add(key)
        out[key] = _count(row["count"], n)
    qual.require(seen == expected and sum(out.values()) == n,
                 "detached aggregate table denominator differs")
    return out


def _references(table, outcomes):
    return Counter({ref: sum(table[ref, value] for value in outcomes) for ref in ev.REFERENCES})


def _outcomes(table, outcomes):
    return Counter({value: sum(table[ref, value] for ref in ev.REFERENCES) for value in outcomes})


def _metric(view, n, evaluator):
    if evaluator:
        counts = _cells(view, "reference_prediction_cells", "prediction", ev.PREDICTIONS, n)
        rebuilt = ev._metrics_counts(counts, n)
        labels = ev.PREDICTIONS
    else:
        counts = _cells(view, "reference_route_cells", "route", routing.ROUTES, n)
        rebuilt = routing._metric_counts(counts, n)
        labels = routing.ROUTES
    _equal(view, rebuilt, "detached aggregate metrics differ from native count table")
    return counts, _references(counts, labels), _outcomes(counts, labels)


def _inventory(row, known, task_count, available):
    """Parse the original pooled inventory counters with exact denominators."""
    qual.fields(row, ("evaluator_id", *INVENTORIES, "missing_attempt_tasks", "retained_parse_state_counts"))
    result = Counter({key: _count(row[key], known) for key in INVENTORIES})
    qual.require(sum(result.values()) == known, "detached evaluator inventory response denominator differs")
    missing = _count(row["missing_attempt_tasks"], task_count)
    parse = _counts(row["retained_parse_state_counts"], artifacts.PARSE_STATES, task_count)
    qual.require(sum(parse.values()) + missing == task_count,
                 "detached evaluator inventory task denominator differs")
    qual.require(parse["decoded"] == available,
                 "detached decoded and available prediction counts differ")
    if result["missing_inventories"] == known:
        qual.require(missing == task_count, "detached all-missing inventory claims retained attempts")
    if result["complete_inventories"] == known:
        qual.require(missing == 0, "detached complete inventory claims missing attempts")
    return result, missing, parse


def _summary(summary):
    """Check all native metrics within a single overall or arm view."""
    n = _counts(summary["planned_task_counts_on_known_rosters"], ev.DOMAINS, ev.MAX_TASKS)
    known = _count(summary["known_task_roster_response_count"], retained.MAX_CELLS)
    total = sum(n.values())
    models = _index(summary["evaluator_results_on_known_task_rosters"], "evaluator_id", ev.MAX_EVALUATORS, 1)
    policies = _index(summary["policy_results_on_known_task_rosters"], "policy_id", routing.MAX_POLICIES, 1)
    inventories = _index(summary["artifact_inventory_by_evaluator"], "evaluator_id", ev.MAX_EVALUATORS, 1)
    qual.require(set(inventories) == set(models), "detached aggregate evaluator inventory roster differs")
    model_ids = {}
    policy_rules = {}
    references = {}
    model_cells = {}
    policy_cells = {}
    inventory_counts = {}

    def reference(domain, counts):
        if domain in references:
            qual.require(references[domain] == counts, "detached aggregate reference margins differ")
        else:
            references[domain] = counts

    for ident, row in models.items():
        qual.fields(row, ("evaluator_id", "identity_sha256", "domains"))
        identity = qual.digest(row["identity_sha256"])
        qual.require(identity not in model_ids.values(), "duplicate detached evaluator identity commitment")
        model_ids[ident] = identity
        qual.fields(row["domains"], ev.DOMAINS)
        available = 0
        for domain in ev.DOMAINS:
            cells, refs, preds = _metric(row["domains"][domain], n[domain], True)
            model_cells[ident, domain] = cells
            reference(domain, refs)
            available += sum(preds[p] for p in ev.PREDICTIONS if p != "unavailable")
        inventory_counts[ident] = _inventory(inventories[ident], known, total, available)

    for ident, row in policies.items():
        qual.fields(row, ("policy_id", "rule", "domains"))
        rule = row["rule"]
        qual.require(isinstance(rule, str) and rule in routing.RULES, "unknown detached policy rule")
        policy_rules[ident] = rule
        qual.fields(row["domains"], ev.DOMAINS)
        for domain in ev.DOMAINS:
            cells, refs, routes = _metric(row["domains"][domain], n[domain], False)
            policy_cells[ident, domain] = cells
            reference(domain, refs)
            if rule == "review_all":
                qual.require(routes["review"] == n[domain], "detached review-all policy bypasses review")
    return {
        "models": model_ids, "policies": policy_rules, "references": references,
        "model_cells": model_cells, "policy_cells": policy_cells, "inventories": inventory_counts,
        "tasks": n, "known": known,
    }


def _same_roster(a, b):
    qual.require(a["models"] == b["models"], "detached aggregate evaluator identity roster differs")
    qual.require(a["policies"] == b["policies"], "detached aggregate policy rule roster differs")


def _same_counts(left, right):
    # Python 3.9 Counter equality distinguishes absent from zero keys.
    return all(left[key] == right[key] for key in set(left) | set(right))


def _sum_counters(values):
    out = Counter()
    for value in values:
        out.update(value)
    return out


def _arm_sum(overall, arms):
    for arm in arms:
        _same_roster(overall, arm)
    qual.require(overall["known"] == sum(arm["known"] for arm in arms),
                 "detached aggregate arm response sum differs")
    qual.require(overall["tasks"] == _sum_counters(arm["tasks"] for arm in arms),
                 "detached aggregate arm task sum differs")
    for field in ("model_cells", "policy_cells", "references"):
        for key, counts in overall[field].items():
            qual.require(_same_counts(counts, _sum_counters(arm[field][key] for arm in arms)),
                         "detached aggregate arm contingency sum differs")
    for ident, (counts, missing, parse) in overall["inventories"].items():
        entries = [arm["inventories"][ident] for arm in arms]
        qual.require(_same_counts(counts, _sum_counters(value[0] for value in entries))
                     and missing == sum(value[1] for value in entries)
                     and _same_counts(parse, _sum_counters(value[2] for value in entries)),
                     "detached aggregate arm artifact sum differs")


def _lock_inventory(cells, model_ids):
    """Original matched lock contains per-cell artifact counts, not labels.

    Protected locks intentionally omit these details. Their detached
    verification must not manufacture a matched lock or claim this check.
    """
    totals = {ident: (Counter(), 0, Counter()) for ident in model_ids}
    for cell in cells:
        if cell["status"] != "response_plan_replayed":
            qual.require(cell["evaluators"] is None, "unknown detached lock cell contains evaluator rows")
            continue
        tasks = sum(_counts(cell["planned_task_counts"], ev.DOMAINS, ev.MAX_TASKS).values())
        rows = _index(cell["evaluators"], "evaluator_id", ev.MAX_EVALUATORS, 1)
        qual.require(set(rows) == set(model_ids), "detached lock evaluator roster differs")
        for ident, row in rows.items():
            status = row["attempt_inventory_status"]
            qual.require(isinstance(status, str) and status in LOCK_STATES,
                         "unknown detached lock inventory status")
            missing = _count(row["missing_attempt_task_count"], tasks)
            parse = row["parse_state_counts"]
            counts = Counter()
            if status == "not_supplied":
                qual.require(parse is None and missing == tasks
                             and row["output_sha256"] is None and row["artifact_receipt_sha256"] is None
                             and row["missing_batch_indices"] is None,
                             "missing detached lock inventory claims retained output")
            else:
                qual.digest(row["output_sha256"])
                qual.digest(row["artifact_receipt_sha256"])
                # Batched artifacts additionally count tasks in missing
                # batches, which are excluded from the pooled parse table.
                allowed = set(artifacts.PARSE_STATES) | {"batch_not_supplied"}
                qual.require(isinstance(parse, dict) and set(artifacts.PARSE_STATES) <= set(parse) <= allowed,
                             "detached lock parse state roster differs")
                counts = _counts({s: parse[s] for s in artifacts.PARSE_STATES}, artifacts.PARSE_STATES, tasks)
                qual.require(_count(parse.get("batch_not_supplied", 0), tasks) == missing
                             and sum(counts.values()) + missing == tasks,
                             "detached lock parse denominator differs")
                if status == "complete":
                    qual.require(missing == 0 and not row["missing_batch_indices"],
                                 "complete detached lock inventory claims missing batch")
                else:
                    indices = qual.array(row["missing_batch_indices"], ev.MAX_TASKS, 1)
                    for index in indices:
                        _count(index, ev.MAX_TASKS)
                    qual.require(len(set(indices)) == len(indices),
                                 "duplicate detached missing batch index")
            old, old_missing, old_parse = totals[ident]
            old[LOCK_STATES[status]] += 1
            old_parse.update(counts)
            totals[ident] = old, old_missing + missing, old_parse
    return totals


def _compare_lock(overall, cells):
    expected = _lock_inventory(cells, overall["models"])
    for ident, (counts, missing, parse) in overall["inventories"].items():
        want = expected[ident]
        qual.require(_same_counts(counts, want[0]) and missing == want[1] and _same_counts(parse, want[2]),
                     "detached aggregate artifact counts differ from matched lock")


def _view(view, lock_cells=None):
    overall = _summary(view["overall"])
    arm_rows = _index(view["by_arm"], "arm_id", retained.cohort.MAX_ARMS, 1)
    arms = {ident: _summary(row) for ident, row in arm_rows.items()}
    _arm_sum(overall, list(arms.values()))
    if lock_cells is not None:
        _compare_lock(overall, lock_cells)
        for ident, arm in arms.items():
            _compare_lock(arm, [row for row in lock_cells if row["arm_id"] == ident])
    return overall, set(arms)


def check(scope, lock, report):
    """Validate existing native aggregate tables and projection relationships.

    Call after validating exact detached cell rosters and task counts.
    Protected qualification and external views are never pooled. Their
    identity rosters must agree even if one partition has zero cells.
    Only matched locks contain per-evaluator attempt metadata.
    """
    if scope == "matched":
        _view(report, lock["cells"])
        return
    qual.require(scope == "protected", "unknown detached aggregate scope")
    parts = _index(report["by_partition"], "partition", len(separation.PROTECTED), len(separation.PROTECTED))
    qual.require(set(parts) == set(separation.PROTECTED), "detached aggregate partition roster differs")
    views = [_view(parts[part]) for part in sorted(parts)]
    first, first_arms = views[0]
    for current, arms in views[1:]:
        _same_roster(first, current)
        qual.require(first_arms == arms, "detached aggregate partition arm roster differs")
