"""Check disclosed native exact revision matrices against detached sensitivity.

An independently pinned native change receipt is additional evidence,
not a new ground truth. Verify its snapshot associations using the two
independently pinned detached index headers, reconcile native matrix
arithmetic and compare every disclosed exact transition coordinate
with the prior necessary scalar ranges. No raw study inputs are read
and original scientific replay is not established by this adapter.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_pair as pair
from . import citation_retained_detached_revision_bounds as bounds
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_export as export

SCHEMA = "citation-retained-detached-native-revision-comparison/1"
LIMITATIONS = (
    "Only independently pinned sensitivity, native change, and detached index metadata were opened.",
    "Exact native transition matrices were recomputed arithmetically, not from individual reference tasks.",
    "The disclosed exact native counts must fall within each corresponding detached scalar range.",
    "A match is a consistency check, not an independent reference, provider or clinical validation.",
    "Original locked inputs and full native scientific replay remain necessary.",
)


def _header(sensitivity, sensitivity_pin, change, change_pin, previous_index, previous_pin,
            current_index, current_pin):
    scope = pair.preflight_indexes(previous_index, previous_pin, current_index, current_pin)
    a, ae = export._index_header(previous_index, previous_pin)
    b, be = export._index_header(current_index, current_pin)
    p = structure._header(sensitivity, sensitivity_pin, {
        "previous_index_sha256": previous_pin, "current_index_sha256": current_pin})
    for key in ("scope", "input_manifest_sha256", "prepared_sha256"):
        qual.require(p[key] == a[key] == b[key], "detached sensitivity frozen study differs from indexes")
    qual.require(p["pre_reference_lock_sha256"] == ae["pre_reference_lock"]["native_sha256"] ==
                 be["pre_reference_lock"]["native_sha256"], "detached sensitivity lock differs from indexes")
    wrapper = qual.open_envelope(change, bundle.CHANGE, change_pin)
    qual.fields(wrapper, ("scope", "input_manifest_sha256", "prepared_sha256",
                          "previous_result_sha256", "current_result_sha256", "revision_report",
                          "previous_reference_superseded", "current_reference_selected_as_truth",
                          "clinical_validation", "decision_grade", "deployment_authorized"),
                "native revision wrapper fields differ")
    for field in ("scope", "input_manifest_sha256", "prepared_sha256"):
        qual.require(wrapper[field] == p[field], "native revision belongs to different frozen study")
    qual.require(wrapper["previous_result_sha256"] == a["study_result_sha256"] and
                 wrapper["current_result_sha256"] == b["study_result_sha256"],
                 "native revision result commitments differ from detached indexes")
    for flag in ("previous_reference_superseded", "current_reference_selected_as_truth",
                 "clinical_validation", "decision_grade", "deployment_authorized"):
        qual.require(wrapper[flag] is False, "native revision wrapper claims unestablished authority")
    native = wrapper["revision_report"]
    schema = bundle.revision.PROTECTED_REPORT if scope == "protected" else bundle.revision.REPORT
    payload = qual.open_envelope(native, schema, native["sha256"])
    qual.require(payload["pre_reference_artifact_lock_sha256"] == p["pre_reference_lock_sha256"],
                 "native revision lock differs from detached sensitivity")
    qual.require(payload["previous_report_sha256"] == ae["original_report"]["native_sha256"] and
                 payload["current_report_sha256"] == be["original_report"]["native_sha256"],
                 "native revision report commitments differ from detached indexes")
    qual.require(payload["same_report"] is (payload["previous_report_sha256"] == payload["current_report_sha256"]),
                 "native revision same-report flag differs")
    for field, value in bundle.revision._boundary().items():
        structure._same(payload[field], value, "native revision authority boundary differs")
    if scope == "protected":
        qual.require(payload["qualification_and_external_pooled"] is False,
                     "native revision pools protected partitions")
    return p, native, payload


def _counts(record):
    n = qual.integer(record["planned_task_count"], 0, structure.aggregates.ev.MAX_TASKS)
    rows = qual.array(record["reference_transition_counts"], len(bounds.PAIRS), len(bounds.PAIRS))
    counts = Counter()
    for (a, b), row in zip(bounds.PAIRS, rows):
        qual.fields(row, ("previous", "current", "count"), "native revision transition row fields differ")
        qual.require(row["previous"] == a and row["current"] == b,
                     "native revision transition coordinate order differs")
        counts[a, b] = qual.integer(row["count"], 0, n)
    rebuilt = bundle.revision._transitions(counts, n)
    for field, value in rebuilt.items():
        structure._same(record[field], value, "native revision transition arithmetic differs")
    return counts, rebuilt


def _values(counts):
    result = {("cell", a, b): counts[a, b] for a, b in bounds.PAIRS}
    result.update({("event", name): sum(counts[cell] for cell in event)
                   for name, event in bounds.EVENTS.items()})
    return result


def _within(counts, coordinates):
    values = _values(counts)
    qual.require(set(values) == set(coordinates), "native revision coordinate roster differs")
    for key, value in values.items():
        lo, hi = coordinates[key]
        qual.require(lo <= value <= hi, "native exact revision lies outside detached necessary range")
    return len(values)


def _margins(rebuilt, marginal):
    for field in ("planned_task_count", "previous_reference_counts", "current_reference_counts"):
        structure._same(rebuilt[field], marginal[field], "native exact revision reference margin differs")


def _same_matrix(actual, expected, message):
    # Matrices are internal Counters indexed by tuple coordinates, not
    # JSON objects. Every constituent cell has already passed strict
    # integer validation. Compare all nine canonical coordinates.
    qual.require(set(actual) <= set(bounds.PAIRS) and set(expected) <= set(bounds.PAIRS),
                 "native revision matrix coordinate roster differs")
    qual.require(all(type(actual[cell]) is int and type(expected[cell]) is int
                     and actual[cell] == expected[cell] for cell in bounds.PAIRS), message)


def _strata(rows, outcomes, expected, total, key, values_key):
    indexed = {}
    for row in qual.array(rows, len(expected), len(expected)):
        qual.fields(row, (key, values_key), "native revision conditioned roster fields differ")
        ident = qual.token(row[key])
        qual.require(ident in expected and ident not in indexed,
                     "native revision conditioned identity roster differs")
        indexed[ident] = row
    qual.require(list(indexed) == sorted(expected), "native revision conditioned order differs")
    checks = 0
    for ident, (_, marginal_strata, projected) in expected.items():
        values = qual.array(indexed[ident][values_key], len(outcomes), len(outcomes))
        aggregate = Counter()
        for outcome, record, marginal in zip(outcomes, values, marginal_strata):
            qual.require(record["fixed_outcome"] == outcome, "native revision fixed outcome order differs")
            counts, rebuilt = _counts(record)
            qual.fields(record, ("fixed_outcome", *rebuilt), "native revision conditioned fields differ")
            _margins(rebuilt, marginal)
            checks += _within(counts, bounds.intervals(marginal))
            aggregate.update(counts)
        _same_matrix(aggregate, total, "native revision conditioned transition sum differs")
        checks += _within(aggregate, projected)
    return checks


def _domain(record, expected):
    counts, rebuilt = _counts(record)
    qual.fields(record, (*rebuilt, "by_fixed_evaluator_prediction", "by_fixed_policy_route"),
                "native aggregate transition domain fields differ")
    _margins(rebuilt, expected["marginal"])
    checks = _within(counts, expected["outer"])
    checks += _within(counts, bounds.intervals(expected["marginal"]))
    if expected["response"] is not None:
        checks += _within(counts, expected["response"])
    if expected["arm_projection"] is not None:
        checks += _within(counts, expected["arm_projection"])
    checks += _strata(record["by_fixed_evaluator_prediction"], structure.aggregates.ev.PREDICTIONS,
                      expected["models"], counts, "evaluator_id", "predictions")
    checks += _strata(record["by_fixed_policy_route"], structure.aggregates.routing.ROUTES,
                      expected["policies"], counts, "policy_id", "routes")
    return counts, checks


def _summary(record, expected):
    meta, domains = expected
    for field in ("planned_response_count", "known_task_roster_response_count"):
        structure._same(record[field], meta[field], "native revision response denominator differs")
    qual.require(record["both_canonical_metric_marginals_reconciled"] is True,
                 "native revision omits canonical margin declaration")
    states = structure.aggregates.retained.REFERENCE_STATES
    rows = qual.array(record["reference_attachment_transitions"], len(states)**2, len(states)**2)
    old, new = Counter(), Counter()
    for (a, b), row in zip(((a, b) for a in states for b in states), rows):
        qual.fields(row, ("previous", "current", "count"))
        qual.require(row["previous"] == a and row["current"] == b, "native reference status transition order differs")
        n = qual.integer(row["count"], 0, meta["planned_response_count"])
        qual.require((a == "task_roster_unknown") == (b == "task_roster_unknown") or n == 0,
                     "native reference revision changed unknown task roster")
        old[a] += n
        new[b] += n
    for counts, field in ((old, "previous_reference_status_counts"), (new, "current_reference_status_counts")):
        structure._same({k: v for k, v in counts.items() if v}, meta[field],
                        "native reference status margin differs")
    qual.fields(record["domains"], structure.aggregates.ev.DOMAINS)
    result = {d: _domain(record["domains"][d], expected_domain)
              for d, expected_domain in domains.items()}
    return result


def _view(partition, native, expected, arms):
    overall = _summary(native["overall"], expected)
    by_arm = {}
    for row in qual.array(native["by_arm"], len(arms), len(arms)):
        ident = qual.token(row["arm_id"])
        qual.require(ident in arms and ident not in by_arm, "native exact revision target arm roster differs")
        by_arm[ident] = _summary(row, arms[ident])
    qual.require(list(by_arm) == sorted(arms), "native exact revision target arm order differs")
    checked = 0
    for domain, (counts, count) in overall.items():
        summed = Counter()
        checked += count
        for arm in by_arm.values():
            arm_counts, arm_checks = arm[domain]
            summed.update(arm_counts)
            checked += arm_checks
        _same_matrix(summed, counts, "native exact revision disjoint arm transition sum differs")
    return {
        "partition": partition,
        "target_arm_count": len(arms),
        "semantic_domain_count": len(overall),
        "exact_scalar_range_checks": checked,
    }


def inspect(sensitivity, sensitivity_pin, change, change_pin, previous_index, previous_pin,
            current_index, current_pin):
    p, native, payload = _header(sensitivity, sensitivity_pin, change, change_pin,
                                previous_index, previous_pin, current_index, current_pin)
    views = structure._views(p)
    if p["scope"] == "matched":
        native_views = {None: payload}
    else:
        native_views = pair.bundle.handoff._named(payload["by_partition"], "partition")
    qual.require(set(native_views) == {part for part, _, _ in views},
                 "native exact revision partition roster differs")
    result = [_view(part, native_views[part], overall, arms) for part, overall, arms in views]
    return qual.seal(SCHEMA, {
        "sensitivity_sha256": sensitivity_pin,
        "native_change_sha256": change_pin,
        "native_revision_sha256": native["sha256"],
        "scope": p["scope"],
        **{field: p[field] for field in structure.PINS},
        "views": result,
        "exact_scalar_range_checks": sum(r["exact_scalar_range_checks"] for r in result),
        "disclosed_native_exact_matrices_within_detached_bounds": True,
        "native_exact_revision_arithmetic_recomputed": True,
        "native_transports_independently_inspected": False,
        "original_native_revision_independently_replayed": False,
        "native_child_and_group_projections_independently_recomputed": False,
        **{flag: False for flag in structure.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def verify(sensitivity, sensitivity_pin, change, change_pin, previous_index, previous_pin,
           current_index, current_pin, inspection, inspection_pin):
    qual.open_envelope(inspection, SCHEMA, inspection_pin)
    rebuilt = inspect(sensitivity, sensitivity_pin, change, change_pin, previous_index, previous_pin,
                      current_index, current_pin)
    structure._same(rebuilt, inspection, "native exact revision comparison does not replay")
    return rebuilt
