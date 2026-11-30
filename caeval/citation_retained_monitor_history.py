"""Independently replayable append-only declared monitoring history.

This is an offline consistency check over pinned snapshots, not a
persistent log or proof that the submitted observations were complete.
The original monitor's history is sticky only within the supplied
inventory. This adapter detects omission, substitution and retroactive
insertion across explicitly retained checkpoints.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_evaluator_version_monitor as monitor
from . import citation_retained_cohort_monitor as impact

REPORT = "citation-retained-cohort-monitor-history/1"
CHECKPOINT = "citation-retained-cohort-monitor-checkpoint/1"
MAX_CHECKPOINTS = 24


def _snapshot(context, pin, design_pin, item):
    qual.fields(item, ("as_of", "observations", "receipt", "receipt_sha256"))
    expected = qual.digest(item["receipt_sha256"])
    qual.open_envelope(item["receipt"], impact.REPORT, expected)
    rebuilt = impact._report_from_context(context, pin, design_pin, item["observations"], item["as_of"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(item["receipt"]),
                 "historical monitor impact does not replay")
    baseline = context[0]["original_monitor_baseline"]
    cutoff = qual._day(item["as_of"])
    _, _, observed = monitor._observations(baseline, baseline["sha256"], item["observations"], cutoff)
    return cutoff, {key: value[0] for key, value in observed.items()}, rebuilt


def _extension(old_day, old, day, current):
    qual.require(day >= old_day, "monitor checkpoint cutoff moved backwards")
    qual.require(set(old) <= set(current), "previous monitor observation omitted")
    qual.require(all(current[key] == prior for key, prior in old.items()),
                 "previous monitor observation substituted")
    added = set(current) - set(old)
    qual.require(all(qual._day(key[1]) > old_day for key in added),
                 "new observation at or before previous cutoff requires separate correction review")
    return sorted(added)


def _entry_index(report):
    result = {}
    for arm in report["payload"]["by_target_arm"]:
        for row in arm["evaluators"]:
            ident = row["entry_id"]
            qual.require(ident not in result, "duplicate historical monitor entry")
            result[ident] = (arm["arm_id"], row)
    return result


def _policy_index(report):
    result = {}
    for arm in report["payload"]["by_target_arm"]:
        for row in arm["policies"]:
            key = arm["arm_id"], row["policy_id"]
            qual.require(key not in result, "duplicate historical monitor policy")
            result[key] = row
    return result


def _impact_changes(previous, current):
    prior, now = _entry_index(previous), _entry_index(current)
    qual.require(set(prior) == set(now), "historical monitoring roster changed")
    result = []
    transitions = Counter()
    for ident, (arm, row) in sorted(now.items()):
        old_arm, old = prior[ident]
        qual.require(arm == old_arm and old["evaluator_id"] == row["evaluator_id"],
                     "historical monitor entry identity changed")
        qual.require(not old["declared_change_detected"] or row["declared_change_detected"],
                     "historical declared change disappeared")
        qual.require(set(old["historical_changed_fields"]) <= set(row["historical_changed_fields"]),
                     "historical changed field disappeared")
        for field in ("historical_change_count", "historical_unavailable_count",
                      "historical_stale_interval_count"):
            qual.require(row[field] >= old[field], "historical event count decreased")
        transitions[old["status"], row["status"]] += 1
        result.append({
            "entry_id": ident, "arm_id": arm, "evaluator_id": row["evaluator_id"],
            "previous_status": old["status"], "current_status": row["status"],
            "new_declared_change_detected": row["declared_change_detected"] and not old["declared_change_detected"],
            "previous_change_retained": old["declared_change_detected"],
            "new_changed_fields": sorted(set(row["historical_changed_fields"]) -
                                         set(old["historical_changed_fields"])),
            "previous_observation_gap": old["unresolved_observation_gap"],
            "current_observation_gap": row["unresolved_observation_gap"],
            "historical_gap_at_previous_checkpoint": old["unresolved_observation_gap"],
            "prior_research_evidence_superseded": False,
        })
    qual.require(sum(transitions.values()) == len(result), "historical entry transition denominator differs")
    before, after = _policy_index(previous), _policy_index(current)
    qual.require(set(before) == set(after), "historical policy roster changed")
    policies = []
    for key, row in sorted(after.items()):
        old = before[key]
        qual.require(old["dependent_evaluator_ids"] == row["dependent_evaluator_ids"],
                     "historical policy dependency roster changed")
        old_changes = set(old["evaluator_dependencies_with_declared_changes"])
        changes = set(row["evaluator_dependencies_with_declared_changes"])
        qual.require(old_changes <= changes, "historical policy dependency change disappeared")
        policies.append({
            "arm_id": key[0], "policy_id": key[1],
            "new_changed_evaluator_dependencies": sorted(changes - old_changes),
            "previous_evaluator_dependency_review_required": old["review_required_for_evaluator_dependency"],
            "current_evaluator_dependency_review_required": row["review_required_for_evaluator_dependency"],
            "previous_gap_dependencies": old["evaluator_dependencies_with_observation_gaps"],
            "current_gap_dependencies": row["evaluator_dependencies_with_observation_gaps"],
            "policy_itself_monitored": False,
        })
    return {
        "entry_transitions": [{"previous": a, "current": b, "count": transitions[a, b]}
                              for a in impact.STATES for b in impact.STATES],
        "entries": result, "policy_dependency_transitions": policies,
    }


def _checkpoint(design_pin, handoff_pin, prior_pin, cutoff, inventory, report):
    return qual.seal(CHECKPOINT, {
        "monitor_design_sha256": design_pin, "handoff_sha256": handoff_pin,
        "previous_checkpoint_sha256": prior_pin, "as_of": cutoff.isoformat(),
        "monitor_impact_report_sha256": report["sha256"],
        "observation_inventory_sha256": qual.hash_value(CHECKPOINT, [
            {"entry_id": key[0], "observed_on": key[1], "observation_sha256": value}
            for key, value in sorted(inventory.items())]),
        "observation_count": len(inventory),
    })


def _history(context, pin, design_pin, snapshots):
    rows = []
    history = []
    prior_day = prior_inventory = prior_report = prior_checkpoint = None
    gap_entries = set()
    changed_entries = set()
    for item in qual.array(snapshots, MAX_CHECKPOINTS, 1):
        day, inventory, receipt = _snapshot(context, pin, design_pin, item)
        # Each retained snapshot is independently pinned. Even if the
        # report is unchanged, its checkpoint retains the chain parent.
        if prior_day is None:
            added = sorted(inventory)
            changes = None
        else:
            added = _extension(prior_day, prior_inventory, day, inventory)
            changes = _impact_changes(prior_report, receipt)
        p = receipt["payload"]
        for ident, (_, row) in _entry_index(receipt).items():
            if row["unresolved_observation_gap"]:
                gap_entries.add(ident)
            if row["declared_change_detected"]:
                changed_entries.add(ident)
        parent = None if prior_checkpoint is None else prior_checkpoint["sha256"]
        checkpoint = _checkpoint(design_pin, pin, parent, day, inventory, receipt)
        rows.append({
            "checkpoint": checkpoint,
            "new_observation_count": len(added),
            "new_observation_commitments": [{"entry_id": key[0], "observed_on": key[1],
                                             "observation_sha256": inventory[key]} for key in added],
            "entry_status_counts": p["entry_status_counts"],
            "entries_requiring_declared_dependency_review": p["entries_requiring_declared_dependency_review"],
            "changes_from_previous": changes,
        })
        history.append(checkpoint["sha256"])
        prior_day, prior_inventory, prior_report, prior_checkpoint = day, inventory, receipt, checkpoint
    return rows, history, gap_entries, changed_entries


def report(args, receipt, pin, design, design_pin, snapshots, *, expected_prior=None):
    """Replay cumulative observation history against an optional retained anchor.

    expected_prior, when supplied, pins the checkpoint immediately before
    the final checkpoint. The caller must retain that digest outside this
    package. An attacker can rewrite a self-contained unanchored history.
    """
    context = impact._open(args, receipt, pin, design, design_pin)
    return _assemble_history(context, pin, design_pin, snapshots, expected_prior=expected_prior)


def _assemble_history(context, pin, design_pin, snapshots, *, expected_prior=None):
    """Canonical history assembly after the caller establishes its context boundary."""
    rows, history, gaps, changed = _history(context, pin, design_pin, snapshots)
    if expected_prior is not None:
        qual.require(len(history) >= 2 and history[-2] == qual.digest(expected_prior),
                     "monitor history differs from independently retained prior checkpoint")
    final = rows[-1]["checkpoint"]["payload"]
    qual.require(sum(row["new_observation_count"] for row in rows) == final["observation_count"],
                 "cumulative monitor observation denominator differs")
    return qual.seal(REPORT, {
        "scope": context[0]["scope"], "partition": context[0]["partition"],
        "monitor_design_sha256": design_pin, "handoff_sha256": pin,
        "checkpoint_count": len(history), "checkpoint_sha256s": history,
        "latest_checkpoint_sha256": history[-1],
        "expected_prior_checkpoint_sha256": expected_prior,
        "prior_checkpoint_pin_matched": expected_prior is not None,
        "final_observation_count": final["observation_count"],
        "entries_with_observation_gap_at_any_checkpoint": sorted(gaps),
        "entries_with_declared_change_at_any_checkpoint": sorted(changed),
        "checkpoints": rows, "historical_observations_preserved": True,
        "independently_verified_observation_inventory_complete": False,
        "chronological_order_independently_verified": False,
        "prior_research_evidence_superseded": False,
        "qualification_extended": False, "actual_provider_identity_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "The supplied snapshots replay against one immutable monitor design and research handoff.",
            "Every previous observation must be preserved; new observations cannot predate or equal the prior cutoff.",
            "Late-arriving evidence requires a separate correction review; this report cannot rewrite earlier checkpoints.",
            "A caller-retained prior digest detects history replacement only relative to that external anchor.",
            "Neither a hash chain nor a clear declared observation proves actual chronology, completeness or clinical safety.",
        ],
    })


def verify(args, receipt, pin, design, design_pin, snapshots, report_receipt, report_pin,
           *, expected_prior=None):
    qual.open_envelope(report_receipt, REPORT, report_pin)
    rebuilt = report(args, receipt, pin, design, design_pin, snapshots,
                     expected_prior=expected_prior)
    qual.require(qual.canonical(rebuilt) == qual.canonical(report_receipt),
                 "monitor history does not replay")
    return rebuilt
