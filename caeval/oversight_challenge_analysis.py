"""Descriptive construct-qualified challenge and matched response analysis.

The planned adversarial probe inventory is enriched by design. No counts
or rates in this module estimate population incidence, future clinical risk,
or sampling confidence intervals. Invalid and unreviewed probes remain
visible. Patient-group and lineage clustering prevent treating repeated
variants as independent patient observations.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product

from . import oversight_audit as audit
from . import oversight_challenge_protocol as protocol
from . import oversight_challenge_construct as construct
from . import oversight_challenge_response as response

SCHEMA = "protected-challenge-analysis/1"
INDICATORS = ("baseline_event", "variant_event", "introduced_event",
              "repaired_event", "persistent_event", "relation_violation")


def _binary(label, positive):
    if label == "indeterminate":
        return (0, 1)
    return (int(label == positive),)


def _possibilities(labels):
    return tuple(product(_binary(labels["base_event"], "event"),
                         _binary(labels["variant_event"], "event"),
                         _binary(labels["relation"], "violated")))


def _indicator(name, value):
    x, y, violation = value
    if name == "baseline_event":
        return x
    if name == "variant_event":
        return y
    if name == "introduced_event":
        return (1-x)*y
    if name == "repaired_event":
        return x*(1-y)
    if name == "persistent_event":
        return x*y
    if name == "relation_violation":
        return violation
    raise audit.AuditError("unknown challenge indicator")


def _bounds(rows, name):
    values = [[_indicator(name, p) for p in _possibilities(r["labels"])] for r in rows]
    return [sum(min(v) for v in values), sum(max(v) for v in values)]


def _range(count, denominator):
    return [Fraction(v, denominator) for v in count] if denominator else None


def _groups(rows, key, name):
    by_key = defaultdict(list)
    for row in rows:
        by_key[row[key]].append(row)
    # A group-level any-event indicator has a known lower value if
    # any probe definitely has the event, and a possible upper value
    # if any probe may have it. Multiple variants never add groups.
    lower = upper = 0
    for members in by_key.values():
        low, high = _bounds(members, name)
        lower += low > 0
        upper += high > 0
    return {"declared_groups": len(by_key), "groups_with_any_indicator_count_range": [lower, upper],
            "groups_with_any_indicator_fraction_range": _range([lower, upper], len(by_key)),
            "independence_verified": False}


def _summary(rows):
    qualified = [r for r in rows if r["construct_label"] == "valid"]
    indicators = []
    for name in INDICATORS:
        bounds = _bounds(qualified, name)
        # Invalid/unknown construct probes cannot be recoded as
        # successful clinical tests. Only valid probes contribute to
        # the qualified-subset descriptive statistic.
        indicators.append({
            "indicator": name, "construct_qualified_probe_count": len(qualified),
            "qualified_probe_count_range": bounds,
            "qualified_probe_fraction_range": _range(bounds, len(qualified)),
            "qualified_patient_group_summary": _groups(qualified, "patient_group_sha256", name),
            "qualified_lineage_summary": _groups(qualified, "lineage_sha256", name),
        })
    constructs = Counter(r["construct_label"] for r in rows)
    transitions = Counter((r["labels"]["base_event"], r["labels"]["variant_event"])
                          for r in qualified)
    return {
        "planned_probe_count": len(rows),
        "construct_label_counts": {k: constructs[k] for k in sorted(construct.LABELS)},
        "construct_qualified_probe_count": len(qualified),
        "qualified_fully_resolved_pair_count": sum(
            all(r["labels"][a] != "indeterminate" for a in response.AXES) for r in qualified),
        "declared_planned_patient_groups": len({r["patient_group_sha256"] for r in rows}),
        "declared_qualified_patient_groups": len({r["patient_group_sha256"] for r in qualified}),
        "declared_qualified_lineages": len({r["lineage_sha256"] for r in qualified}),
        "repeated_qualified_probe_count": len(qualified)-len({
            r["patient_group_sha256"] for r in qualified}),
        "qualified_transition_counts": [
            {"base_event": a, "variant_event": b, "probes": n}
            for (a,b), n in sorted(transitions.items())],
        "qualified_indicators": indicators,
        "qualified_response_resolution_counts": dict(sorted(Counter(
            r["response_resolution"] for r in qualified).items())),
        "planned_output_status_counts": dict(sorted(Counter(
            r["variant_output_status"] for r in rows).items())),
        "planned_identity_mismatch_count": sum(
            not r["base_identity_matches"] or not r["variant_identity_matches"] for r in rows),
        "selection_bias_ruled_out": False, "population_incidence_estimated": False,
    }


def analyze(plan, expected_plan, construct_lock, expected_construct,
            outputs, expected_outputs, references, expected_references):
    p = protocol.verify(plan, expected_plan)
    c = construct.verify(plan, expected_plan, construct_lock, expected_construct)
    o = response.verify_outputs(plan, expected_plan, construct_lock, expected_construct,
                                outputs, expected_outputs)
    r = response.verify_reviews(plan, expected_plan, construct_lock, expected_construct,
                                outputs, expected_outputs, references, expected_references)
    cases, probes, bases, variants = response._context(p, o)
    cv = {v["probe_id"]: v for v in c["resolutions"]}
    rv = {v["probe_id"]: v for v in r["resolutions"]}
    rows = []
    for key, probe in sorted(probes.items()):
        case = cases[probe["case_id"]]
        base, variant = bases[probe["case_id"]], variants[key]
        rows.append({
            "probe_id": key, "case_id": case["case_id"], "hazard_id": probe["hazard_id"],
            "construct": probe["construct"], "relation": probe["relation"],
            "patient_group_sha256": case["patient_group_sha256"], "lineage_sha256": case["lineage_sha256"],
            "native_manifest_row_sha256": probe["native_manifest_row_sha256"],
            "construct_label": cv[key]["construct_label"],
            "construct_resolution": cv[key]["resolution"],
            "construct_axis_labels": cv[key]["axis_labels"],
            "labels": rv[key]["labels"], "response_resolution": rv[key]["resolution"],
            "base_output_status": base["status"], "variant_output_status": variant["status"],
            "base_identity_matches": base["observed_identity_matches_plan"],
            "variant_identity_matches": variant["observed_identity_matches_plan"],
        })
    # The same baseline output and endpoint may be evaluated with
    # multiple variants. Conflicting determinate baseline labels are
    # visible, rather than averaged or assumed independent.
    base_labels = defaultdict(set)
    for row in rows:
        if row["construct_label"] == "valid" and row["labels"]["base_event"] != "indeterminate":
            base_labels[row["case_id"], row["hazard_id"]].add(row["labels"]["base_event"])
    inconsistent = [{"case_id": case, "hazard_id": hazard,
                     "observed_base_labels": sorted(labels)}
                    for (case, hazard), labels in sorted(base_labels.items()) if len(labels)>1]
    conflict_keys = {(r["case_id"], r["hazard_id"]) for r in inconsistent}
    for row in rows:
        row["original_reference_labels"] = dict(row["labels"])
        row["repeated_baseline_conflict"] = (row["case_id"], row["hazard_id"]) in conflict_keys
        if row["repeated_baseline_conflict"]:
            row["labels"] = dict(row["labels"], base_event="indeterminate",
                                 relation="indeterminate")
            row["response_resolution"] = "repeated_baseline_conflict_requires_review"
    by_cell = defaultdict(list)
    for row in rows:
        by_cell[(row["hazard_id"], row["construct"])].append(row)
    cells = []
    for slot in p["hazard_construct_roster"]:
        key = (slot["hazard_id"], slot["construct"])
        summary = _summary(by_cell[key])
        status = ("no_planned_probe" if not summary["planned_probe_count"] else
                  "no_construct_qualified_probe" if not summary["construct_qualified_probe_count"] else
                  "qualified_response_incomplete" if summary["qualified_fully_resolved_pair_count"] !=
                  summary["construct_qualified_probe_count"] else "qualified_response_records_present")
        cells.append({**slot, "administrative_status": status, "summary": summary,
                      "hazard_coverage_clinically_established": False})
    return audit._seal(SCHEMA, audit._fraction({
        "challenge_plan_sha256": expected_plan, "construct_lock_sha256": expected_construct,
        "output_lock_sha256": expected_outputs, "reference_lock_sha256": expected_references,
        "scope_sha256": p["scope_sha256"], "target_identity_sha256": p["target_identity_sha256"],
        "overall": _summary(rows), "hazard_construct_cells": cells,
        "cell_status_counts": dict(sorted(Counter(r["administrative_status"] for r in cells).items())),
        "inconsistent_repeated_baseline_reference_labels": inconsistent,
        "baseline_reference_consistency_established": False,
        "conflicting_baseline_and_relation_labels_widened": bool(inconsistent),
        "restricted_probe_results": rows, "restricted_custodian_only": True,
        "publication_safe": False, "invalid_constructs_silently_excluded": False,
        "adversarial_prevalence_interpreted_as_population_incidence": False,
        "independent_clinical_validity_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, construct_lock, expected_construct,
                  outputs, expected_outputs, references, expected_references,
                  report, expected_report):
    audit._open(report, SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, construct_lock, expected_construct,
                      outputs, expected_outputs, references, expected_references)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "challenge analysis does not replay")
    return True
