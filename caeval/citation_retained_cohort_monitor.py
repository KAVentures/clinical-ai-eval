"""Declared release monitoring tied to exact retained cohort evidence.

This adapter uses the existing version monitor and retained handoff. It
does not authenticate model identity, observe external providers, create
a second risk ledger, or extend a qualification. Its impact map shows
which previously replayed research metrics depend on a changed or
unobserved declaration.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_retained_cohort as protected
from . import citation_retained_cohort_handoff as handoff
from . import citation_evaluator_version_monitor as monitor
from . import citation_screening_policy as routing
from . import citation_research_separation as separation

DESIGN = "citation-retained-cohort-monitor-design/1"
REPORT = "citation-retained-cohort-monitor-impact/1"
SCOPE_KEY = "citation-retained-monitor-scope/1"
ENTRY_KEY = "citation-retained-monitor-entry/1"
PRESENTATION_KEY = "citation-retained-monitor-presentation/1"
# Only these fields are independently matched against the frozen design.
# Remaining commitments are explicitly operator-declared, never inferred
# from a protocol name or evaluator configuration-basis hash.
BOUND_FIELDS = ("evaluator_identity_sha256", "target_identity_sha256",
                "policy_sha256", "source_policy_sha256", "scope_sha256",
                "reference_protocol_sha256")
DECLARED_FIELDS = tuple(field for field in monitor.FIELDS if field not in BOUND_FIELDS)
STATES = ("declared_change_detected", "unresolved_observation_gap",
          "no_detected_declared_change_or_gap")


def _entry_id(arm, evaluator):
    # The canonical monitor expects token identifiers of bounded length.
    # A domain-separated digest avoids concatenation and delimiter collisions.
    return qual.hash_value(ENTRY_KEY, [qual.token(arm), qual.token(evaluator)])


def _scope_commitment(spec, units, partition):
    # Input bytes are not needed for this declaration. The frozen unit
    # identities, group IDs and scope commitments establish the scope of
    # the monitoring evidence, not actual clinical applicability.
    return qual.hash_value(SCOPE_KEY, {
        "partition": partition, "as_of": spec["as_of"],
        "units": [{"unit_id": ident, "group_id": row["group_id"],
                   "scope": row["scope"]} for ident, row in sorted(units.items())],
    })


def _roster(cohort_design, cohort_pin, evaluator_design, evaluator_pin, design, design_pin,
            partition=None, split_units=None):
    spec, arms, units = cohort._open_design(cohort_design, cohort_pin)
    es, models, formats, rs = retained._open(
        cohort_design, cohort_pin, evaluator_design, evaluator_pin, design, design_pin)
    if split_units is not None:
        units = {ident: row for ident, row in units.items()
                 if split_units[ident]["partition"] == partition}
    scope_pin = _scope_commitment(spec, units, partition)
    policies = routing._spec(rs["policy_spec"], models)
    entries = {}
    for arm, target in sorted(arms.items()):
        for ident, model in sorted(models.items()):
            entry = _entry_id(arm, ident)
            qual.require(entry not in entries, "duplicate monitoring entry")
            entries[entry] = {
                "entry_id": entry, "arm_id": arm, "evaluator_id": ident,
                "bound_commitments": {
                    "evaluator_identity_sha256": model["identity_sha256"],
                    "target_identity_sha256": target["target_identity_sha256"],
                    "policy_sha256": model["policy_sha256"],
                    "source_policy_sha256": spec["source_policy_sha256"],
                    "scope_sha256": scope_pin,
                    "reference_protocol_sha256": es["reference_basis_sha256"],
                },
                "configuration_basis_sha256": model["configuration_basis_sha256"],
                "presentation_sha256": qual.hash_value(PRESENTATION_KEY, formats[ident]),
                "dependent_policy_ids": sorted(k for k, p in policies.items() if ident in p["evaluators"]),
            }
    qual.require(len(entries) <= monitor.MAX_ENTRIES, "monitoring entry budget exceeded")
    return entries, policies


def _spec(spec, entries, cutoff):
    qual.fields(spec, ("monitor_id", "protocol_sha256", "baseline_on", "entries", "research_only"))
    qual.require(spec["research_only"] is True, "research-only monitoring required")
    qual.token(spec["monitor_id"])
    qual.digest(spec["protocol_sha256"])
    baseline = qual._day(spec["baseline_on"])
    qual.require(baseline >= qual._day(cutoff), "monitor baseline precedes retained study cutoff")
    rows = {}
    for row in qual.array(spec["entries"], monitor.MAX_ENTRIES, 1):
        qual.fields(row, ("entry_id", "declared_commitments", "basis_sha256", "max_observation_age_days"))
        ident = qual.token(row["entry_id"])
        qual.require(ident in entries and ident not in rows, "unknown or duplicate monitoring entry")
        qual.fields(row["declared_commitments"], DECLARED_FIELDS)
        for value in row["declared_commitments"].values():
            qual.digest(value)
        qual.digest(row["basis_sha256"])
        qual.integer(row["max_observation_age_days"], 0, 365)
        rows[ident] = row
    qual.require(set(rows) == set(entries), "monitor must cover every frozen arm and evaluator")
    return rows


def _baseline(scope, partition, handoff_receipt, entries, spec, cutoff):
    rows = _spec(spec, entries, cutoff)
    original = monitor.freeze({
        "monitor_id": spec["monitor_id"], "protocol_sha256": spec["protocol_sha256"],
        # The underlying monitor's historical schema uses the term
        # qualification_report; here this is only a research handoff pin.
        "qualification_report_sha256": handoff_receipt["sha256"],
        "baseline_on": spec["baseline_on"], "research_only": True,
        "entries": [{
            "entry_id": ident,
            "commitments": {**entry["bound_commitments"], **rows[ident]["declared_commitments"]},
            "basis_sha256": rows[ident]["basis_sha256"],
            "max_observation_age_days": rows[ident]["max_observation_age_days"],
        } for ident, entry in sorted(entries.items())],
    })
    return qual.seal(DESIGN, {
        "scope": scope, "partition": partition,
        "handoff_sha256": handoff_receipt["sha256"],
        "spec": spec, "original_monitor_baseline": original,
        "entry_roster": [entries[k] for k in sorted(entries)],
        "bound_fields": list(BOUND_FIELDS), "operator_declared_fields": list(DECLARED_FIELDS),
        "research_only": True,
    })


def _context(args, receipt, pin, scoped, partition):
    # Bind the actual replayed research report, never a caller-selected
    # digest by itself. Existing protected verification applies the
    # original partition, access and separation rules.
    if scoped:
        qual.require(partition in separation.PROTECTED, "invalid protected monitor partition")
        value = handoff.verify_protected(*args, receipt=receipt, receipt_pin=pin)
        cd, cp, _, _, split, sp, ed, ep, _, _, rd, rp = args[:12]
        _, _, units, _ = separation._open(cd, cp, split, sp)
        entries, policies = _roster(cd, cp, ed, ep, rd, rp, partition, units)
        cutoff = args[21]  # protected report's separation assessment date
        views = [row for row in value["payload"]["views"] if row["partition"] == partition]
        qual.require(len(views) == 1, "protected monitor partition view missing")
        scope = "protected"
    else:
        qual.require(partition is None, "matched monitor cannot choose protected partition")
        value = handoff.verify(*args, receipt=receipt, receipt_pin=pin)
        cd, cp, _, _, ed, ep, rd, rp = args[:8]
        entries, policies = _roster(cd, cp, ed, ep, rd, rp)
        cutoff = cd["payload"]["as_of"]
        views = value["payload"]["views"]
        qual.require(len(views) == 1 and views[0]["partition"] is None, "matched monitor view missing")
        scope = "matched"
    return value, entries, policies, cutoff, views[0], scope


def roster(cohort_design, cohort_pin, evaluator_design, evaluator_pin, design, design_pin):
    """Metadata-only frozen entry roster, before declaring monitor fields."""
    entries, _ = _roster(cohort_design, cohort_pin, evaluator_design, evaluator_pin, design, design_pin)
    return [entries[k] for k in sorted(entries)]


def protected_roster(cohort_design, cohort_pin, split, split_pin, evaluator_design,
                     evaluator_pin, policy_design, policy_pin, retained_design, retained_pin,
                     design, design_pin, partition):
    qual.require(partition in separation.PROTECTED, "invalid protected monitor partition")
    protected._open(cohort_design, cohort_pin, split, split_pin, evaluator_design, evaluator_pin,
                    policy_design, policy_pin, retained_design, retained_pin, design, design_pin)
    _, _, units, _ = separation._open(cohort_design, cohort_pin, split, split_pin)
    entries, _ = _roster(cohort_design, cohort_pin, evaluator_design, evaluator_pin,
                         retained_design, retained_pin, partition, units)
    return [entries[k] for k in sorted(entries)]


def freeze(args, receipt, pin, spec, *, partition=None):
    """Bind the baseline to a replayed matched or protected handoff.

    args is the exact original handoff argument tuple. Protected scope
    must explicitly name one partition; it is never pooled with another.
    """
    scoped = partition is not None
    value, entries, _, cutoff, view, scope = _context(args, receipt, pin, scoped, partition)
    qual.require(view["planned_response_count"] > 0, "cannot monitor an empty research partition")
    return _baseline(scope, partition, value, entries, spec, cutoff)


def _open(args, receipt, pin, design, design_pin):
    p = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(p, ("scope", "partition", "handoff_sha256", "spec", "original_monitor_baseline",
                    "entry_roster", "bound_fields", "operator_declared_fields", "research_only"))
    qual.require(p["scope"] == ("matched" if p["partition"] is None else "protected"),
                 "monitor scope differs from partition")
    value, entries, policies, cutoff, view, scope = _context(
        args, receipt, pin, p["scope"] == "protected", p["partition"])
    qual.require(view["planned_response_count"] > 0, "cannot monitor an empty research partition")
    expected = _baseline(scope, p["partition"], value, entries, p["spec"], cutoff)
    qual.require(qual.canonical(expected) == qual.canonical(design), "cohort monitor design does not replay")
    return p, value, entries, policies, view


def _state(row):
    if row["requalification_required_by_declared_change"]:
        return STATES[0]
    if row["unresolved_observation_gap"]:
        return STATES[1]
    return STATES[2]


def _policy_view(policies, entries):
    by_id = {row["evaluator_id"]: row for row in entries}
    result = []
    for ident, policy in sorted(policies.items()):
        deps = sorted(policy["evaluators"])
        qual.require(set(deps) <= set(by_id), "monitor policy dependency roster differs")
        changed = [key for key in deps if by_id[key]["declared_change_detected"]]
        gaps = [key for key in deps if by_id[key]["unresolved_observation_gap"]]
        result.append({
            "policy_id": ident, "dependent_evaluator_ids": deps,
            "evaluator_dependencies_with_declared_changes": changed,
            "evaluator_dependencies_with_observation_gaps": gaps,
            "evaluator_dependency_change_detected": bool(changed),
            "evaluator_dependency_gap_detected": bool(gaps),
            "review_required_for_evaluator_dependency": bool(changed or gaps),
            "policy_itself_monitored": False,
            "policy_qualification_extended": False,
        })
    return result


def _impact(entries, policies, view, original):
    observed = {}
    for row in original["payload"]["entries"]:
        ident = row["entry_id"]
        qual.require(ident not in observed, "duplicate original monitor entry")
        observed[ident] = row
    qual.require(set(observed) == set(entries), "original monitor entry roster differs")
    arm_index = {}
    for row in view["by_arm"]:
        ident = row["arm_id"]
        qual.require(ident not in arm_index, "duplicate handoff arm")
        arm_index[ident] = row
    qual.require(set(arm_index) == {e["arm_id"] for e in entries.values()},
                 "monitor arm roster differs from handoff")
    arms = []
    state_counts = Counter()
    for arm, prior in sorted(arm_index.items()):
        results = []
        for ident, entry in sorted(entries.items()):
            if entry["arm_id"] != arm:
                continue
            row = observed[ident]
            status = _state(row)
            state_counts[status] += 1
            results.append({
                "entry_id": ident, "evaluator_id": entry["evaluator_id"],
                "status": status, "current_observation_status": row["current_observation_status"],
                "declared_change_detected": row["requalification_required_by_declared_change"],
                "unresolved_observation_gap": row["unresolved_observation_gap"],
                "historical_change_count": row["historical_change_count"],
                "historical_unavailable_count": row["historical_unavailable_count"],
                "historical_stale_interval_count": row["historical_stale_interval_count"],
                "historical_changed_fields": row["historical_changed_fields"],
                "latest_observation_sha256": row["latest_observation_sha256"],
                "latest_observation_age_days": row["latest_observation_age_days"],
                "review_required_for_declared_evaluator_dependency": status != STATES[2],
                "prior_evaluator_metric_task_roster": prior["known_task_counts"],
                "prior_evaluator_metric_receipt_superseded": False,
            })
        policy_rows = _policy_view(policies, results)
        arms.append({
            "arm_id": arm,
            "prior_planned_response_count": prior["planned_response_count"],
            "prior_known_task_roster_response_count": prior["known_task_roster_response_count"],
            "prior_known_task_counts": prior["known_task_counts"],
            "evaluators": results, "policies": policy_rows,
            "any_evaluator_dependency_review_required": any(r["review_required_for_declared_evaluator_dependency"]
                                                            for r in results),
            "any_policy_dependency_review_required": any(r["review_required_for_evaluator_dependency"]
                                                         for r in policy_rows),
        })
    qual.require(sum(state_counts.values()) == len(entries), "monitor impact entry denominator differs")
    qual.require(sum(row["prior_planned_response_count"] for row in arms) ==
                 view["planned_response_count"], "monitor impact response denominator differs")
    return {
        "entry_status_counts": {s: state_counts[s] for s in STATES},
        "by_target_arm": arms,
        "entries_requiring_declared_dependency_review": state_counts[STATES[0]] + state_counts[STATES[1]],
        "no_detected_declared_change_or_gap": state_counts[STATES[0]] + state_counts[STATES[1]] == 0,
    }


def _report_from_context(context, pin, design_pin, observations, as_of):
    p, value, entries, policies, view = context
    baseline = p["original_monitor_baseline"]
    original = monitor.report(baseline, baseline["sha256"], observations, as_of)
    impact = _impact(entries, policies, view, original)
    qual.require(impact["no_detected_declared_change_or_gap"] ==
                 original["payload"]["no_detected_declared_change_or_gap"],
                 "original monitor and impact status differ")
    return qual.seal(REPORT, {
        "scope": p["scope"], "partition": p["partition"],
        "monitor_design_sha256": design_pin, "handoff_sha256": pin,
        "original_monitor_report_sha256": original["sha256"],
        "original_monitor_baseline_sha256": baseline["sha256"], "as_of": as_of,
        "prior_handoff_required_components_replayed": value["payload"]["all_required_components_replayed"],
        "prior_declared_split_metadata_checks_clear": value["payload"]["declared_split_metadata_checks_clear"],
        **impact,
        "prior_evidence_superseded": False, "qualification_extended": False,
        "actual_provider_identity_verified": False, "actual_execution_verified": False,
        "behavioral_drift_excluded": False, "observation_inventory_complete_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "classification": "restricted_research_metadata",
        "limitations": [
            "The original monitor's qualification-report field binds only a replayed research handoff.",
            "Only selected declared fields are bound to the existing design; other commitments are operator declarations.",
            "The reference-protocol field is the declared reference basis commitment, not an independently retained protocol document.",
            "A declared change or gap identifies dependency review work, not observed clinical deterioration.",
            "Historical change remains visible when an original declaration returns.",
            "Review-all does not depend on evaluators but its own policy is not monitored or qualified here.",
            "Protected partitions and target-arm evidence are not treated as independent samples or pooled.",
        ],
    })


def report(args, receipt, pin, design, design_pin, observations, as_of):
    context = _open(args, receipt, pin, design, design_pin)
    return _report_from_context(context, pin, design_pin, observations, as_of)


def verify(args, receipt, pin, design, design_pin, observations, as_of, report_receipt, report_pin):
    qual.open_envelope(report_receipt, REPORT, report_pin)
    rebuilt = report(args, receipt, pin, design, design_pin, observations, as_of)
    qual.require(qual.canonical(rebuilt) == qual.canonical(report_receipt),
                 "cohort monitoring impact does not replay")
    return rebuilt
