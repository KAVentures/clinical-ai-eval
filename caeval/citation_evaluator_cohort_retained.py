"""Pre-reference evaluator evidence lock for the existing matched cohort.

The first stage accepts exact response plans and retained evaluator
attempts, never reference labels. Its receipt must be independently
retained before reference access. Later replay cannot prove when a
receipt was created or whether an actor actually accessed labels.
No second clinical scoring engine or persistence layer is introduced.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort as original
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_presentation as presentation
from . import citation_evaluator_artifacts as artifacts
from . import citation_evaluator_paired as paired
from . import citation_screening_policy as routing
from . import citation_protected_policy_cohort as policy_pool

DESIGN = "citation-cohort-retained-evaluator-design/1"
STAGE = "citation-cohort-pre-reference-artifact-lock/1"
REPORT = "citation-cohort-retained-evaluator-report/1"
MAX_CELLS = cohort.MAX_UNITS * cohort.MAX_ARMS
MAX_RAW_BYTES = 24 * 1024 * 1024
MAX_PLAN_BYTES = 24 * 1024 * 1024
STATES = ("response_unavailable", "response_plan_not_supplied", "response_plan_replayed")
REFERENCE_STATES = ("task_roster_unknown", "reference_not_supplied",
                    "reference_partial", "reference_full_roster")


STAGE_LIMITATIONS = (
    "The original cohort inventory fixes the planned response roster.",
    "Only supplied response plans establish known screening task denominators.",
    "Retain the stage digest independently before reference access; replay cannot prove chronology.",
    "A missing inventory, missing batch or malformed attempt is not a clear prediction.",
)

REPORT_LIMITATIONS = (
    "Reference-free lock and native response/reference cohort are independently replayed.",
    "Known response plans without reference reports have unknown reference labels, not unknown task rosters.",
    "Missing responses or missing plans have unknown task denominators.",
    "Retained digest equality does not prove prospective registration or reviewer blinding.",
    "Task-level counts are descriptive, not independent patients or clinical risk estimates.",
)

def freeze(cohort_design, cohort_pin, evaluator_design, evaluator_pin, spec):
    """Lock the original evaluator design, presentation and routing policy.

    The caller must independently retain this design before collection.
    Policy selection after seeing evaluator/reference results is not part
    of this workflow. No policy is selected by the report.
    """
    cohort._open_design(cohort_design, cohort_pin)
    es = original._design(cohort_design, cohort_pin, evaluator_design, evaluator_pin)
    models = ev._models(es["evaluators"])
    qual.fields(spec, ("protocol_sha256", "presentation", "policy_spec", "research_only"))
    qual.require(spec["research_only"] is True, "research-only artifact lock required")
    qual.digest(spec["protocol_sha256"])
    presentation._presentation(spec["presentation"], models)
    routing._spec(spec["policy_spec"], models)
    return qual.seal(DESIGN, {
        "cohort_design_sha256": cohort_pin, "evaluator_design_sha256": evaluator_pin,
        "spec": spec, "max_total_raw_bytes": MAX_RAW_BYTES,
        "max_total_plan_bytes": MAX_PLAN_BYTES,
        "max_pooled_tasks_per_domain": original.MAX_POOLED_TASKS_PER_DOMAIN,
    })


def _open(cohort_design, cohort_pin, evaluator_design, evaluator_pin, design, design_pin):
    v = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(v, ("cohort_design_sha256", "evaluator_design_sha256", "spec",
                    "max_total_raw_bytes", "max_total_plan_bytes", "max_pooled_tasks_per_domain"))
    rebuilt = freeze(cohort_design, cohort_pin, evaluator_design, evaluator_pin, v["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design),
                 "cohort retained evaluator design does not replay")
    es = original._design(cohort_design, cohort_pin, evaluator_design, evaluator_pin)
    models = ev._models(es["evaluators"])
    return es, models, presentation._presentation(v["spec"]["presentation"], models), v["spec"]


def _plans(cohort_design, cohort_pin, inventory, inventory_pin, rows):
    """Validate response plans independently of reference reports."""
    spec, arms, units, entries = cohort._open_inventory(
        cohort_design, cohort_pin, inventory, inventory_pin)
    supplied = cohort._index(rows, ("unit_id", "arm_id", "plan"), cohort._key, MAX_CELLS)
    qual.require(set(supplied) <= set(entries), "unexpected retained response plan cell")
    seen = set()
    total = 0
    for key, row in supplied.items():
        entry = entries[key]
        qual.require(entry["status"] == "available", "unavailable cell cannot have retained response plan")
        plan = row["plan"]
        total += len(qual.canonical(plan))
        qual.require(total <= MAX_PLAN_BYTES, "retained cohort plan byte budget exceeded")
        identity = cohort._bind(spec, arms[key[1]], units[key[0]], plan, entry["plan_sha256"])
        qual.require(identity not in seen, "response identity reused across retained cells")
        seen.add(identity)
    return supplied, arms, units, entries, total


def _attempts(rows, plans):
    out = cohort._index(rows, ("unit_id", "arm_id", "evaluators"), cohort._key, MAX_CELLS)
    qual.require(set(out) <= set(plans), "attempt inventory has no retained response plan")
    return out


def _child(plan, es, formats, spec):
    pin = plan["sha256"]
    design = ev.freeze(plan, pin, es)
    policy = routing.freeze(plan, pin, design, design["sha256"], spec["policy_spec"])
    lock = presentation._presentation_plan(plan, design, formats)
    return design, policy, lock


def child_design(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                 evaluator_pin, design, design_pin, unit_id, arm_id, plan):
    """Regenerate the original child design without accepting reference labels."""
    es, _, formats, spec = _open(cohort_design, cohort_pin, evaluator_design,
                                  evaluator_pin, design, design_pin)
    original.child_design(cohort_design, cohort_pin, evaluator_design, evaluator_pin,
                          inventory, inventory_pin, unit_id, arm_id, plan)
    comparison, policy, lock = _child(plan, es, formats, spec)
    return {"comparison": comparison, "policy": policy, "presentation": lock}


def _lock_cell(key, plan, es, models, formats, spec, attempts, budget):
    comparison, policy, lock = _child(plan, es, formats, spec)
    outputs, receipts, used = presentation._outputs(
        plan, comparison, attempts, models, budget, lock)
    counts = Counter(t["domain"] for t in comparison["payload"]["tasks"])
    expected = lock["payload"]["expected_presentations"]
    supplied = {row["evaluator_id"]: row for row in receipts}
    rows = []
    for item in expected:
        ident = item["evaluator_id"]
        actual = supplied.get(ident)
        missing = actual is None
        complete = not missing and actual.get("complete_batch_attempt_roster", True)
        parse = None if missing else actual["parse_state_counts"]
        missing_tasks = sum(counts.values()) if missing else parse.get("batch_not_supplied", 0)
        if parse is not None:
            qual.require(sum(parse.values()) == sum(counts.values()),
                         "retained evaluator task denominator differs")
        rows.append({
            **item, "attempt_inventory_status": "not_supplied" if missing else
            "complete" if complete else "partial_batch",
            "output_sha256": None if missing else actual["output_sha256"],
            "artifact_receipt_sha256": None if missing else actual["artifact_receipt_sha256"],
            "missing_attempt_task_count": missing_tasks, "parse_state_counts": parse,
            "missing_batch_indices": None if missing else actual.get("missing_batch_indices"),
        })
    cell = {"unit_id": key[0], "arm_id": key[1],
            "comparison_design_sha256": comparison["sha256"],
            "policy_design_sha256": policy["sha256"],
            "presentation_sha256": lock["sha256"],
            "planned_task_counts": {d: counts[d] for d in ev.DOMAINS},
            "evaluators": rows}
    return cell, outputs, comparison, policy, used


def _stage(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempt_sets):
    es, models, formats, spec = _open(cohort_design, cohort_pin, evaluator_design,
                                      evaluator_pin, design, design_pin)
    supplied, arms, units, entries, plan_bytes = _plans(
        cohort_design, cohort_pin, inventory, inventory_pin, plans)
    attempts = _attempts(attempt_sets, supplied)
    cells = []
    data = {}
    total_raw = 0
    counts = Counter()
    task_counts = Counter()
    for key, entry in sorted(entries.items()):
        status = ("response_unavailable" if entry["status"] != "available" else
                  "response_plan_not_supplied" if key not in supplied else "response_plan_replayed")
        counts[status] += 1
        cell = {"unit_id": key[0], "arm_id": key[1], "group_id": units[key[0]]["group_id"],
                "status": status, "inventory_reason": entry["reason"],
                "plan_sha256": entry["plan_sha256"], "comparison_design_sha256": None,
                "policy_design_sha256": None, "presentation_sha256": None,
                "planned_task_counts": None, "evaluators": None}
        if key in supplied:
            plan = supplied[key]["plan"]
            locked, outputs, comparison, policy, used = _lock_cell(
                key, plan, es, models, formats, spec,
                attempts[key]["evaluators"] if key in attempts else [], MAX_RAW_BYTES-total_raw)
            total_raw += used
            task_counts.update(locked["planned_task_counts"])
            for domain in ev.DOMAINS:
                qual.require(task_counts[domain] <= original.MAX_POOLED_TASKS_PER_DOMAIN,
                             "retained cohort pooled task limit exceeded")
            cell.update(locked)
            data[key] = (plan, outputs, comparison, policy)
        cells.append(cell)
    receipt = qual.seal(STAGE, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "evaluator_design_sha256": evaluator_pin, "retained_design_sha256": design_pin,
        "presentation_roster_sha256": qual.hash_value(presentation.PRESENTATION, spec["presentation"]),
        "planned_cell_count": len(entries),
        "response_plan_status_counts": {s: counts[s] for s in STATES},
        "planned_task_counts_on_retained_plans": {d: task_counts[d] for d in ev.DOMAINS},
        "retained_plan_bytes_replayed": plan_bytes, "retained_raw_bytes_replayed": total_raw,
        "cells": cells, "reference_labels_consumed": False,
        "output_frozen_before_reference_access_verified": False,
        "actual_provider_execution_verified": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
        "limitations": list(STAGE_LIMITATIONS),
    })
    return receipt, data, models, routing._spec(spec["policy_spec"], models), arms, units


def lock(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
         evaluator_pin, design, design_pin, plans, attempt_sets):
    """Produce the reference-free artifact receipt."""
    return _stage(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                  evaluator_pin, design, design_pin, plans, attempt_sets)[0]


def _replay_stage(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                  evaluator_pin, design, design_pin, plans, attempt_sets, receipt, receipt_pin):
    qual.open_envelope(receipt, STAGE, receipt_pin)
    result = _stage(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                    evaluator_pin, design, design_pin, plans, attempt_sets)
    qual.require(qual.canonical(result[0]) == qual.canonical(receipt),
                 "pre-reference artifact lock does not replay")
    return result


def verify_lock(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                evaluator_pin, design, design_pin, plans, attempt_sets, receipt, receipt_pin):
    return _replay_stage(cohort_design, cohort_pin, inventory, inventory_pin,
                         evaluator_design, evaluator_pin, design, design_pin,
                         plans, attempt_sets, receipt, receipt_pin)[0]


def _bucket(models, policies):
    return {"evaluators": original._accumulator(models), "policies": policy_pool._accumulator(policies),
            "reference_states": Counter(), "task_counts": Counter(),
            "inventories": {ident: Counter() for ident in models},
            "parse": {ident: Counter() for ident in models}}


def _add(bucket, cell, locked, comparison, policy, models, policies):
    bucket["reference_states"][cell["reference_status"]] += 1
    if comparison is None:
        return
    original._add(bucket["evaluators"], comparison, models)
    policy_pool._add(bucket["policies"], policy, policies)
    bucket["task_counts"].update(locked["planned_task_counts"])
    for row in locked["evaluators"]:
        ident = row["evaluator_id"]
        counter = bucket["inventories"][ident]
        counter[row["attempt_inventory_status"]] += 1
        counter["missing_attempt_tasks"] += row["missing_attempt_task_count"]
        if row["parse_state_counts"] is not None:
            bucket["parse"][ident].update({s: row["parse_state_counts"][s] for s in artifacts.PARSE_STATES})


def _summary(bucket, models, policies):
    states = bucket["reference_states"]
    known = sum(states.values())-states["task_roster_unknown"]
    task_count = sum(bucket["task_counts"].values())
    rows = []
    for ident in sorted(models):
        c = bucket["inventories"][ident]
        parse = bucket["parse"][ident]
        qual.require(c["complete"]+c["partial_batch"]+c["not_supplied"] == known,
                     "artifact response denominator differs")
        qual.require(sum(parse.values())+c["missing_attempt_tasks"] == task_count,
                     "artifact task denominator differs")
        rows.append({"evaluator_id": ident,
                     "complete_inventories": c["complete"], "partial_batch_inventories": c["partial_batch"],
                     "missing_inventories": c["not_supplied"],
                     "missing_attempt_tasks": c["missing_attempt_tasks"],
                     "retained_parse_state_counts": {s: parse[s] for s in artifacts.PARSE_STATES}})
    return {
        "planned_response_count": sum(states.values()),
        "reference_status_counts": {s: states[s] for s in REFERENCE_STATES},
        "known_task_roster_response_count": known,
        "planned_task_counts_on_known_rosters": {d: bucket["task_counts"][d] for d in ev.DOMAINS},
        "evaluator_results_on_known_task_rosters": original._aggregate(bucket["evaluators"], models),
        "policy_results_on_known_task_rosters": policy_pool._aggregate(bucket["policies"], policies),
        "artifact_inventory_by_evaluator": rows,
    }


def _reference(proof, plan):
    if proof is None:
        # Diagnostic empty reference: no physician labels are fabricated.
        return [], qual.report(plan, plan["sha256"], []), "reference_not_supplied"
    qual.require(qual.canonical(proof["plan"]) == qual.canonical(plan),
                 "reference plan differs from pre-reference locked plan")
    report = proof["report"]
    return proof["submissions"], report, ("reference_partial" if report["payload"]["missing_reviewers"]
                                          else "reference_full_roster")


def _analyze(locked, data, models, policies, arms, units, evidence, included=None):
    """Join canonical references to locked tasks and aggregate existing metrics.

    An optional included set is used only by the protected partition
    adapter after it replays the original separation audit.
    """
    refs = {cohort._key(row): row for row in evidence}
    # A reference arriving after the stage cannot introduce a new task
    # roster or change the denominator. A separate lock is required.
    qual.require(set(refs) <= set(data), "reference has no pre-reference retained plan")
    overall = _bucket(models, policies)
    by_arm = {arm: _bucket(models, policies) for arm in arms}
    children = []
    for cell in locked["payload"]["cells"]:
        key = cohort._key(cell)
        if included is not None and key not in included:
            continue
        row = {"unit_id": key[0], "arm_id": key[1], "group_id": units[key[0]]["group_id"],
               "response_plan_status": cell["status"], "reference_status": "task_roster_unknown",
               "reference_report_sha256": None, "comparison_report_sha256": None,
               "paired_report_sha256": None, "policy_report_sha256": None,
               "planned_task_counts": cell["planned_task_counts"]}
        comparison = policy_report = None
        if key in data:
            plan, outputs, cd, pd = data[key]
            proof = refs.get(key)
            submissions, ref, status = _reference(proof, plan)
            pin = plan["sha256"]
            comparison = ev.compare(plan, pin, cd, cd["sha256"], outputs,
                                    submissions, ref, ref["sha256"])
            pairs = paired.report(plan, pin, cd, cd["sha256"], outputs,
                                  submissions, ref, ref["sha256"])
            policy_report = routing.report(plan, pin, cd, cd["sha256"], pd, pd["sha256"],
                                           outputs, submissions, ref, ref["sha256"])
            qual.require(policy_report["payload"]["base_comparison_sha256"] == comparison["sha256"],
                         "retained routing and evaluator comparison differ")
            row.update(reference_status=status,
                       reference_report_sha256=None if proof is None else ref["sha256"],
                       comparison_report_sha256=comparison["sha256"],
                       paired_report_sha256=pairs["sha256"], policy_report_sha256=policy_report["sha256"])
        _add(overall, row, cell, comparison, policy_report, models, policies)
        _add(by_arm[key[1]], row, cell, comparison, policy_report, models, policies)
        children.append(row)
    return {"children": children, "overall": _summary(overall, models, policies),
            "by_arm": [{"arm_id": arm, **_summary(by_arm[arm], models, policies)}
                       for arm in sorted(arms)]}


def report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin, evidence):
    locked, data, models, policies, arms, units = _replay_stage(
        cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
        evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin)
    base = cohort.report(cohort_design, cohort_pin, inventory, inventory_pin, evidence)
    analysis = _analyze(locked, data, models, policies, arms, units, evidence)
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "evaluator_design_sha256": evaluator_pin, "retained_design_sha256": design_pin,
        "pre_reference_artifact_lock_sha256": lock_pin, "canonical_cohort_report_sha256": base["sha256"],
        **analysis, "output_frozen_before_reference_access_verified": False,
        "actual_provider_execution_verified": False, "independence_verified": False,
        "policy_selected": False, "actual_review_effectiveness_measured": False,
        "population_inference": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
        "limitations": list(REPORT_LIMITATIONS),
    })


def verify(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempt_sets, lock_receipt, lock_pin,
           evidence, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                     evaluator_pin, design, design_pin, plans, attempt_sets,
                     lock_receipt, lock_pin, evidence)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "retained evaluator cohort report does not replay")
    return rebuilt


CHANGE = "citation-cohort-artifact-lock-change/1"
CHANGE_STATES = ("unchanged", "newly_retained", "no_longer_retained", "changed")


def _change(first, second):
    if first is None and second is None:
        return "unchanged"
    if first is None:
        return "newly_retained"
    if second is None:
        return "no_longer_retained"
    return "unchanged" if first == second else "changed"


def _changes(first, second):
    """Compare two independently replayed locks on the same immutable design.

    A change receipt is diagnostic, not permission to replace the earlier
    commitment. Even a raw-artifact edit that leaves all predictions
    unchanged must remain detectable via the exact replay digest.
    """
    a, b = first["payload"], second["payload"]
    fields = ("cohort_design_sha256", "cohort_inventory_sha256",
              "evaluator_design_sha256", "retained_design_sha256",
              "presentation_roster_sha256")
    qual.require(all(a[k] == b[k] for k in fields),
                 "cannot compare locks across different frozen designs or inventories")
    old = {cohort._key(row): row for row in a["cells"]}
    new = {cohort._key(row): row for row in b["cells"]}
    qual.require(set(old) == set(new), "lock response roster differs")
    cells = []
    counts = Counter()
    task_delta = Counter()
    evaluator_counts = Counter()
    for key in sorted(old):
        x, y = old[key], new[key]
        qual.require(x["plan_sha256"] == y["plan_sha256"] and
                     x["group_id"] == y["group_id"] and
                     x["inventory_reason"] == y["inventory_reason"],
                     "lock response inventory differs")
        state = _change(x["presentation_sha256"], y["presentation_sha256"])
        qual.require(state != "changed", "same response plan has different presentation")
        counts[state] += 1
        rows = []
        old_models = {row["evaluator_id"]: row for row in (x["evaluators"] or [])}
        new_models = {row["evaluator_id"]: row for row in (y["evaluators"] or [])}
        if old_models and new_models:
            qual.require(set(old_models) == set(new_models), "lock evaluator roster differs")
        for ident in sorted(set(old_models) | set(new_models)):
            previous, current = old_models.get(ident), new_models.get(ident)
            before = None if previous is None else previous["artifact_receipt_sha256"]
            after = None if current is None else current["artifact_receipt_sha256"]
            change = _change(before, after)
            evaluator_counts[ident, change] += 1
            if previous is not None and current is not None:
                qual.require(previous["packet_sha256"] == current["packet_sha256"] and
                             previous["manifest_sha256"] == current["manifest_sha256"],
                             "locked evaluator presentation changed")
            row = {
                "evaluator_id": ident, "artifact_change": change,
                "previous_artifact_receipt_sha256": before, "current_artifact_receipt_sha256": after,
                "previous_output_sha256": None if previous is None else previous["output_sha256"],
                "current_output_sha256": None if current is None else current["output_sha256"],
                "previous_attempt_inventory_status": None if previous is None else previous["attempt_inventory_status"],
                "current_attempt_inventory_status": None if current is None else current["attempt_inventory_status"],
                "previous_missing_attempt_task_count": None if previous is None else previous["missing_attempt_task_count"],
                "current_missing_attempt_task_count": None if current is None else current["missing_attempt_task_count"],
            }
            row["output_commitment_changed"] = row["previous_output_sha256"] != row["current_output_sha256"]
            rows.append(row)
        for domain in ev.DOMAINS:
            task_delta[domain] += (y["planned_task_counts"] or {}).get(domain, 0)
            task_delta[domain] -= (x["planned_task_counts"] or {}).get(domain, 0)
        cells.append({
            "unit_id": key[0], "arm_id": key[1], "group_id": x["group_id"],
            "response_plan_change": state,
            "previous_response_plan_status": x["status"], "current_response_plan_status": y["status"],
            "previous_task_counts": x["planned_task_counts"], "current_task_counts": y["planned_task_counts"],
            "evaluators": rows,
        })
    return qual.seal(CHANGE, {
        **{k: a[k] for k in fields},
        "previous_lock_sha256": first["sha256"], "current_lock_sha256": second["sha256"],
        "same_lock": first["sha256"] == second["sha256"],
        "response_plan_change_counts": {s: counts[s] for s in CHANGE_STATES},
        "known_task_count_delta": {d: task_delta[d] for d in ev.DOMAINS},
        "evaluator_artifact_change_counts": [
            {"evaluator_id": ident, "counts": {s: evaluator_counts[ident, s] for s in CHANGE_STATES}}
            for ident in sorted({k[0] for k in evaluator_counts})
        ],
        "cells": cells, "previous_lock_superseded": False,
        "chronological_order_independently_verified": False,
        "output_frozen_before_reference_access_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "Both original locks must independently replay against the same frozen response inventory.",
            "Changed artifact commitments do not establish changed clinical behavior.",
            "A new receipt cannot retrospectively replace a previously retained pre-reference lock.",
            "Chronological order and actual reference access require external custody evidence.",
        ],
    })


def compare_locks(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                  evaluator_pin, design, design_pin, previous, current):
    """Replay two retained locks; report exact evidence changes without promotion."""
    common = (cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
              evaluator_pin, design, design_pin)
    results = []
    for item in (previous, current):
        qual.fields(item, ("plans", "attempt_sets", "receipt", "receipt_sha256"))
        results.append(verify_lock(*common, item["plans"], item["attempt_sets"],
                                   item["receipt"], item["receipt_sha256"]))
    return _changes(*results)


def verify_change(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                  evaluator_pin, design, design_pin, previous, current, receipt, receipt_pin):
    qual.open_envelope(receipt, CHANGE, receipt_pin)
    rebuilt = compare_locks(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
                            evaluator_pin, design, design_pin, previous, current)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                 "artifact lock change receipt does not replay")
    return rebuilt
