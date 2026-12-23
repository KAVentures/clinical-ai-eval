"""Historical reference-revision diagnostics on a frozen retained cohort.

Both original reference reports and the exact pre-reference artifact lock
are independently replayed. A later reference is not presumed correct or
authorized to supersede the earlier reference. This diagnostic separates
changed labels from changed evaluator artifacts, which are forbidden here.
No reference is selected and no clinical decision is inferred.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_paired as paired
from . import citation_screening_policy as routing
from . import citation_protected_retained_cohort as protected
from . import citation_research_separation as separation

REPORT = "citation-retained-reference-revision/1"
PROTECTED_REPORT = "citation-protected-reference-revision/1"
CHANGES = ("unchanged_unknown", "unchanged_adverse", "unchanged_nonadverse",
           "newly_resolved_adverse", "newly_resolved_nonadverse",
           "lost_adverse_label", "lost_nonadverse_label",
           "adverse_to_nonadverse", "nonadverse_to_adverse")


def _change(first, second):
    qual.require(first in ev.REFERENCES and second in ev.REFERENCES,
                 "invalid reference revision label")
    if first == second:
        return "unchanged_" + first
    if first == "unknown":
        return "newly_resolved_" + second
    if second == "unknown":
        return "lost_" + first + "_label"
    return first + "_to_" + second


def _transitions(counts, n):
    qual.require(all(a in ev.REFERENCES and b in ev.REFERENCES and
                     type(value) is int and value >= 0 for (a, b), value in counts.items()),
                 "invalid reference transition counts")
    qual.require(sum(counts.values()) == n, "reference revision denominator differs")
    changed = Counter()
    for (a, b), count in counts.items():
        changed[_change(a, b)] += count
    qual.require(sum(changed.values()) == n, "reference change categories differ")
    return {
        "planned_task_count": n,
        "previous_reference_counts": {a: sum(counts[a, b] for b in ev.REFERENCES) for a in ev.REFERENCES},
        "current_reference_counts": {b: sum(counts[a, b] for a in ev.REFERENCES) for b in ev.REFERENCES},
        "reference_transition_counts": [
            {"previous": a, "current": b, "count": counts[a, b]}
            for a in ev.REFERENCES for b in ev.REFERENCES],
        "reference_change_counts": {name: changed[name] for name in CHANGES},
        "changed_binary_label_count": sum(count for (a, b), count in counts.items() if a != b),
        "reversed_determinate_label_count": changed["adverse_to_nonadverse"] + changed["nonadverse_to_adverse"],
    }


def _bucket():
    return {"cells": 0, "known_cells": 0, "reference_status": Counter(),
            "reference_transitions": {d: Counter() for d in ev.DOMAINS},
            "prediction_transitions": {}, "route_transitions": {},
            "reference_report_changes": Counter(), "review_submission_changes": Counter()}


def _reference_status(old, new):
    qual.require(old in retained.REFERENCE_STATES and new in retained.REFERENCE_STATES,
                 "invalid reference attachment status")
    qual.require((old == "task_roster_unknown") == (new == "task_roster_unknown"),
                 "reference revision cannot change known task roster")
    return old, new


def _delta(old, new):
    if old is None and new is None:
        return "neither_supplied"
    if old is None:
        return "newly_supplied"
    if new is None:
        return "no_longer_supplied"
    return "unchanged" if old == new else "changed"


def _metadata(previous, current, previous_proof, current_proof):
    for key in ("unit_id", "arm_id", "group_id", "response_plan_status", "planned_task_counts"):
        qual.require(previous[key] == current[key], "reference revision changed frozen cell identity")
    old, new = _reference_status(previous["reference_status"], current["reference_status"])
    a, b = previous["reference_report_sha256"], current["reference_report_sha256"]
    qual.require((previous_proof is None) == (a is None) and (current_proof is None) == (b is None),
                 "reference revision proof association differs")
    def submissions(proof):
        if proof is None:
            return None
        return sorted(row["sha256"] for row in proof["submissions"])
    x, y = submissions(previous_proof), submissions(current_proof)
    return {
        "unit_id": previous["unit_id"], "arm_id": previous["arm_id"], "group_id": previous["group_id"],
        "previous_reference_status": old, "current_reference_status": new,
        "previous_reference_report_sha256": a, "current_reference_report_sha256": b,
        "reference_report_change": _delta(a, b),
        "review_submission_roster_change": _delta(x, y),
        "previous_submission_count": None if x is None else len(x),
        "current_submission_count": None if y is None else len(y),
        "previous_comparison_report_sha256": previous["comparison_report_sha256"],
        "current_comparison_report_sha256": current["comparison_report_sha256"],
        "previous_policy_report_sha256": previous["policy_report_sha256"],
        "current_policy_report_sha256": current["policy_report_sha256"],
        "planned_task_counts": previous["planned_task_counts"],
        "domains": None,
    }


def _task_diagnostics(data, previous, current, models, policies):
    plan, outputs, cd, _ = data
    _, first, _ = retained._reference(previous, plan)
    _, second, _ = retained._reference(current, plan)
    tasks = [ev._task_key(t) for t in cd["payload"]["tasks"]]
    a, b = ev._reference(first), ev._reference(second)
    qual.require(len(set(tasks)) == len(tasks) and set(tasks) == set(a) == set(b),
                 "reference revision task roster differs")
    predictions = paired._predictions(plan, plan["sha256"], cd, cd["sha256"], outputs, tasks, models)
    result = {d: {"references": Counter(),
                  "predictions": {ident: Counter() for ident in models},
                  "routes": {ident: Counter() for ident in policies}} for d in ev.DOMAINS}
    for key in tasks:
        first_label, second_label = a[key], b[key]
        domain = result[key[0]]
        domain["references"][first_label, second_label] += 1
        for ident in models:
            domain["predictions"][ident][first_label, second_label, predictions[ident][key]] += 1
        for ident, spec in policies.items():
            decision = routing._route(spec, [predictions[e][key] for e in spec["evaluators"]])
            domain["routes"][ident][first_label, second_label, decision] += 1
    return result


def _conditioned(counts, references, outcomes, n):
    """Project exact label revisions with the prediction or route held fixed."""
    qual.require(all(a in ev.REFERENCES and b in ev.REFERENCES and c in outcomes
                     and type(value) is int and value >= 0
                     for (a, b, c), value in counts.items()), "invalid conditioned reference transitions")
    qual.require(sum(counts.values()) == n, "conditioned task denominator differs")
    for a in ev.REFERENCES:
        for b in ev.REFERENCES:
            qual.require(sum(counts[a, b, c] for c in outcomes) == references[a, b],
                         "conditioned reference transition denominator differs")
    return [{
        "fixed_outcome": c,
        **_transitions(Counter({(a, b): counts[a, b, c] for a in ev.REFERENCES for b in ev.REFERENCES}),
                       sum(counts[a, b, c] for a in ev.REFERENCES for b in ev.REFERENCES)),
    } for c in outcomes]


def _domain_summary(raw, models, policies):
    counts = raw["references"]
    n = sum(counts.values())
    return {
        **_transitions(counts, n),
        "by_fixed_evaluator_prediction": [{
            "evaluator_id": ident,
            "predictions": _conditioned(raw["predictions"][ident], counts, ev.PREDICTIONS, n),
        } for ident in sorted(models)],
        "by_fixed_policy_route": [{
            "policy_id": ident,
            "routes": _conditioned(raw["routes"][ident], counts, routing.ROUTES, n),
        } for ident in sorted(policies)],
    }


def _accumulate(bucket, row, raw):
    bucket["cells"] += 1
    bucket["reference_status"][row["previous_reference_status"], row["current_reference_status"]] += 1
    bucket["reference_report_changes"][row["reference_report_change"]] += 1
    bucket["review_submission_changes"][row["review_submission_roster_change"]] += 1
    if raw is None:
        return
    bucket["known_cells"] += 1
    for d, view in raw.items():
        bucket["reference_transitions"][d].update(view["references"])
        for ident, counts in view["predictions"].items():
            bucket["prediction_transitions"].setdefault((d, ident), Counter()).update(counts)
        for ident, counts in view["routes"].items():
            bucket["route_transitions"].setdefault((d, ident), Counter()).update(counts)


def _marginal(counts, outcomes, side):
    return Counter({(label, outcome): sum(counts[(label, other, outcome) if side == 0 else
                                                (other, label, outcome)] for other in ev.REFERENCES)
                    for label in ev.REFERENCES for outcome in outcomes})


def _check_marginals(bucket, previous, current, models, policies):
    """Reconcile both ends to the canonical evaluator and routing metrics."""
    for side, base in enumerate((previous, current)):
        qual.require(base["planned_response_count"] == bucket["cells"] and
                     base["known_task_roster_response_count"] == bucket["known_cells"],
                     "reference revision response denominator differs")
        state = Counter()
        for pair, n in bucket["reference_status"].items():
            state[pair[side]] += n
        qual.require({s: state[s] for s in retained.REFERENCE_STATES} == base["reference_status_counts"],
                     "reference revision attachment counts differ")
        em = {row["evaluator_id"]: row for row in base["evaluator_results_on_known_task_rosters"]}
        pm = {row["policy_id"]: row for row in base["policy_results_on_known_task_rosters"]}
        qual.require(set(em) == set(models) and set(pm) == set(policies),
                     "reference revision evaluator or policy roster differs")
        for d in ev.DOMAINS:
            n = sum(bucket["reference_transitions"][d].values())
            qual.require(n == base["planned_task_counts_on_known_rosters"][d],
                         "reference revision task denominator differs")
            for ident in models:
                counts = _marginal(bucket["prediction_transitions"].get((d, ident), Counter()),
                                   ev.PREDICTIONS, side)
                rebuilt = ev._metrics_counts(counts, n)
                qual.require(qual.canonical(rebuilt) == qual.canonical(em[ident]["domains"][d]),
                             "reference revision evaluator marginal differs")
            for ident in policies:
                counts = _marginal(bucket["route_transitions"].get((d, ident), Counter()), routing.ROUTES, side)
                rebuilt = routing._metric_counts(counts, n)
                qual.require(qual.canonical(rebuilt) == qual.canonical(pm[ident]["domains"][d]),
                             "reference revision routing marginal differs")


def _summary(bucket, previous, current, models, policies):
    _check_marginals(bucket, previous, current, models, policies)
    changes = ("neither_supplied", "newly_supplied", "no_longer_supplied", "unchanged", "changed")
    return {
        "planned_response_count": bucket["cells"],
        "known_task_roster_response_count": bucket["known_cells"],
        "reference_attachment_transitions": [
            {"previous": a, "current": b, "count": bucket["reference_status"][a, b]}
            for a in retained.REFERENCE_STATES for b in retained.REFERENCE_STATES],
        "reference_report_change_counts": {s: bucket["reference_report_changes"][s] for s in changes},
        "review_submission_roster_change_counts": {s: bucket["review_submission_changes"][s] for s in changes},
        "domains": {d: _domain_summary({
            "references": bucket["reference_transitions"][d],
            "predictions": {i: bucket["prediction_transitions"].get((d, i), Counter()) for i in models},
            "routes": {i: bucket["route_transitions"].get((d, i), Counter()) for i in policies},
        }, models, policies) for d in ev.DOMAINS},
        "both_canonical_metric_marginals_reconciled": True,
    }


def _index(rows, key):
    out = {}
    for row in rows:
        ident = key(row)
        qual.require(ident not in out, "duplicate reference revision row")
        out[ident] = row
    return out


GROUP_EVENTS = ("any_binary_label_change", "any_newly_resolved_label", "any_lost_label",
                "any_determinate_label_reversal", "any_adverse_to_nonadverse",
                "any_nonadverse_to_adverse")
GROUP_DOMAINS = (*ev.DOMAINS, "combined")


def _event_count(view, event):
    counts = view["reference_change_counts"]
    if event == "any_binary_label_change":
        return view["changed_binary_label_count"]
    if event == "any_newly_resolved_label":
        return counts["newly_resolved_adverse"] + counts["newly_resolved_nonadverse"]
    if event == "any_lost_label":
        return counts["lost_adverse_label"] + counts["lost_nonadverse_label"]
    if event == "any_determinate_label_reversal":
        return view["reversed_determinate_label_count"]
    if event == "any_adverse_to_nonadverse":
        return counts["adverse_to_nonadverse"]
    if event == "any_nonadverse_to_adverse":
        return counts["nonadverse_to_adverse"]
    raise qual.QualificationError("unknown group reference change event")


def _group_bucket(rows):
    groups = {}
    for row in rows:
        ident = qual.token(row["group_id"])
        bucket = groups.setdefault(ident, {"planned": 0, "known": 0, "events": Counter(),
                                          "tasks": Counter(), "report_changes": Counter()})
        bucket["planned"] += 1
        bucket["report_changes"][row["reference_report_change"]] += 1
        if row["domains"] is None:
            continue
        bucket["known"] += 1
        for domain in ev.DOMAINS:
            view = row["domains"][domain]
            bucket["tasks"][domain] += view["planned_task_count"]
            bucket["tasks"]["combined"] += view["planned_task_count"]
            for event in GROUP_EVENTS:
                n = _event_count(view, event)
                qual.require(0 <= n <= view["planned_task_count"],
                             "group reference event count differs")
                bucket["events"][domain, event] += n
                bucket["events"]["combined", event] += n
    return groups


def _group_range(low, high, n):
    qual.require(type(low) is int and type(high) is int and 0 <= low <= high <= n,
                 "invalid group reference revision range")
    return {"lower_count": low, "upper_count": high,
            "lower_fraction_of_planned_groups": ev._fraction(low, n),
            "upper_fraction_of_planned_groups": ev._fraction(high, n)}


def _group_summary(rows, aggregate):
    """Count observed changes once per declared group, not once per task.

    Unknown labels in an existing reference are actual recorded labels for
    this revision diagnostic, not imputed determinate labels. Missing
    response plans are distinct unknown task rosters. The outer bound is
    conservative: an unobserved roster may add an event but cannot erase
    an event already present on a retained roster.
    """
    groups = _group_bucket(rows)
    n = len(groups)
    qual.require(sum(g["planned"] for g in groups.values()) == aggregate["planned_response_count"]
                 and sum(g["known"] for g in groups.values()) == aggregate["known_task_roster_response_count"],
                 "group reference revision response denominator differs")
    result = {}
    for domain in GROUP_DOMAINS:
        sources = ev.DOMAINS if domain == "combined" else (domain,)
        task_count = sum(g["tasks"][domain] for g in groups.values())
        qual.require(task_count == sum(aggregate["domains"][d]["planned_task_count"] for d in sources),
                     "group reference revision task denominator differs")
        events = []
        for event in GROUP_EVENTS:
            observed = sum(g["events"][domain, event] > 0 for g in groups.values())
            outer = sum(g["events"][domain, event] > 0 or g["known"] != g["planned"]
                        for g in groups.values())
            tasks = sum(g["events"][domain, event] for g in groups.values())
            qual.require(tasks == sum(_event_count(aggregate["domains"][d], event) for d in sources),
                         "group reference revision event denominator differs")
            events.append({
                "event": event, "observed_task_event_count": tasks,
                "groups_with_observed_event": observed,
                "groups_with_no_observed_event_and_complete_plan_rosters": sum(
                    g["events"][domain, event] == 0 and g["known"] == g["planned"]
                    for g in groups.values()),
                "known_roster_observed_group_fraction": ev._fraction(observed, n),
                "all_planned_groups_conservative_outer_range": _group_range(observed, outer, n),
            })
        result[domain] = {"known_task_count": task_count, "events": events}
    return {
        "planned_declared_group_count": n,
        "planned_response_count": sum(g["planned"] for g in groups.values()),
        "groups_with_complete_plan_rosters": sum(g["known"] == g["planned"] for g in groups.values()),
        "groups_with_no_known_plan": sum(g["known"] == 0 for g in groups.values()),
        "groups_with_changed_reference_report_commitment": sum(
            any(g["report_changes"][s] for s in ("changed", "newly_supplied", "no_longer_supplied"))
            for g in groups.values()),
        "domains": result,
        "group_independence_verified": False,
        "missing_plan_events_observed": False,
    }


def _group_views(children, by_arm):
    return [{"arm_id": view["arm_id"], **_group_summary(
        [row for row in children if row["arm_id"] == view["arm_id"]], view)}
        for view in by_arm]


def _view(previous, current, data, models, policies, arms, old_proofs, new_proofs):
    a = _index(previous["children"], cohort._key)
    b = _index(current["children"], cohort._key)
    qual.require(set(a) == set(b), "reference revision cell roster differs")
    old = _index(old_proofs, cohort._key)
    new = _index(new_proofs, cohort._key)
    pa = _index(previous["by_arm"], lambda row: row["arm_id"])
    pb = _index(current["by_arm"], lambda row: row["arm_id"])
    qual.require(set(pa) == set(pb) == set(arms), "reference revision arm roster differs")
    overall = _bucket()
    by_arm = {arm: _bucket() for arm in arms}
    children = []
    for key in sorted(a):
        row = _metadata(a[key], b[key], old.get(key), new.get(key))
        raw = None
        if key in data:
            qual.require(row["planned_task_counts"] is not None, "reference revision known task roster missing")
            raw = _task_diagnostics(data[key], old.get(key), new.get(key), models, policies)
            # Cell output is deliberately compact. Full conditioned
            # matrices appear in aggregate views, not once per response.
            row["domains"] = {d: _transitions(raw[d]["references"], row["planned_task_counts"][d])
                              for d in ev.DOMAINS}
        else:
            qual.require(row["planned_task_counts"] is None, "reference revision fabricated task roster")
        _accumulate(overall, row, raw)
        _accumulate(by_arm[key[1]], row, raw)
        children.append(row)
    arm_views = [{"arm_id": arm, **_summary(by_arm[arm], pa[arm], pb[arm], models, policies)}
                 for arm in sorted(arms)]
    return {
        "children": children, "overall": _summary(overall, previous["overall"], current["overall"], models, policies),
        "by_arm": arm_views, "group_revision_by_target_arm": _group_views(children, arm_views),
        "group_target_arms_pooled": False,
    }


def _snapshot(item):
    qual.fields(item, ("evidence", "receipt", "receipt_sha256"))
    qual.digest(item["receipt_sha256"])
    return item


def _boundary():
    return {
        "same_pre_reference_artifact_lock_required": True, "evaluator_predictions_held_fixed": True,
        "policy_routes_held_fixed": True, "previous_reference_superseded": False,
        "current_reference_selected_as_truth": False, "chronological_order_independently_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "population_inference": False, "classification": "restricted_research_metadata",
        "limitations": [
            "Both reference snapshots are independently replayed on the exact same frozen response plans and evaluator artifacts.",
            "A newly resolved, withdrawn or reversed binary label is a descriptive reference change, not proof of correction.",
            "A changed primary report may have identical binary labels; report and submission commitments remain visible.",
            "Neither snapshot is automatically superseded, selected as truth, or authorized for clinical use.",
            "Group views count observed label changes once per declared group, not verified independent patients.",
            "No access chronology, reviewer independence, or population inference is established.",
        ],
    }


def report(cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
           evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin, previous, current):
    common = (cohort_design, cohort_pin, inventory, inventory_pin, evaluator_design,
              evaluator_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    a, b = _snapshot(previous), _snapshot(current)
    first, second = [retained.verify(*common, row["evidence"], row["receipt"], row["receipt_sha256"])
                     for row in (a, b)]
    _, data, models, policies, arms, _ = retained._replay_stage(*common)
    view = _view(first["payload"], second["payload"], data, models, policies, arms, a["evidence"], b["evidence"])
    return qual.seal(REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "retained_design_sha256": design_pin, "pre_reference_artifact_lock_sha256": lock_pin,
        "previous_report_sha256": first["sha256"], "current_report_sha256": second["sha256"],
        "same_report": first["sha256"] == second["sha256"], **view, **_boundary(),
    })


def verify(*args, receipt, receipt_pin):
    qual.open_envelope(receipt, REPORT, receipt_pin)
    rebuilt = report(*args)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "reference revision does not replay")
    return rebuilt


def protected_report(cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
                     evaluator_design, evaluator_pin, policy_design, policy_pin,
                     retained_design, retained_pin, design, design_pin, plans, attempts,
                     lock_receipt, lock_pin, access, attestations, as_of, separation_receipt,
                     separation_pin, previous, current):
    common = (cohort_design, cohort_pin, inventory, inventory_pin, split, split_pin,
              evaluator_design, evaluator_pin, policy_design, policy_pin, retained_design,
              retained_pin, design, design_pin, plans, attempts, lock_receipt, lock_pin)
    audit = (access, attestations, as_of, separation_receipt, separation_pin)
    a, b = _snapshot(previous), _snapshot(current)
    first, second = [protected.verify(*common, row["evidence"], *audit, row["receipt"], row["receipt_sha256"])
                     for row in (a, b)]
    _, replayed, split_units = protected._replay(*common)
    _, data, models, policies, arms, _ = replayed
    x, y = first["payload"], second["payload"]
    qual.require(x["declared_split_metadata_checks_clear"] == y["declared_split_metadata_checks_clear"] and
                 x["nonprotected_cells_excluded"] == y["nonprotected_cells_excluded"],
                 "reference revision separation evidence differs")
    pa = _index(x["by_partition"], lambda row: row["partition"])
    pb = _index(y["by_partition"], lambda row: row["partition"])
    qual.require(set(pa) == set(pb) == set(separation.PROTECTED), "reference revision partition roster differs")
    views = []
    for partition in sorted(pa):
        refs = [[row for row in item["evidence"] if split_units[row["unit_id"]]["partition"] == partition]
                for item in (a, b)]
        view = _view(pa[partition], pb[partition], data, models, policies, arms, *refs)
        views.append({"partition": partition, **view})
    qual.require(sum(v["overall"]["planned_response_count"] for v in views) ==
                 x["protected_planned_cell_count"] == y["protected_planned_cell_count"],
                 "reference revision protected denominator differs")
    return qual.seal(PROTECTED_REPORT, {
        "cohort_design_sha256": cohort_pin, "cohort_inventory_sha256": inventory_pin,
        "split_design_sha256": split_pin, "protected_retained_design_sha256": design_pin,
        "pre_reference_artifact_lock_sha256": lock_pin, "separation_report_sha256": separation_pin,
        "previous_report_sha256": first["sha256"], "current_report_sha256": second["sha256"],
        "same_report": first["sha256"] == second["sha256"],
        "declared_split_metadata_checks_clear": x["declared_split_metadata_checks_clear"],
        "nonprotected_cells_excluded": x["nonprotected_cells_excluded"],
        "qualification_and_external_pooled": False, "by_partition": views, **_boundary(),
    })


def verify_protected(*args, receipt, receipt_pin):
    qual.open_envelope(receipt, PROTECTED_REPORT, receipt_pin)
    rebuilt = protected_report(*args)
    qual.require(qual.canonical(rebuilt) == qual.canonical(receipt), "protected reference revision does not replay")
    return rebuilt
