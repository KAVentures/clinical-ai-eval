"""Prespecified subgroup diagnostics on the protected probability audit.

Groups can overlap across dimensions, but each dimension must account for
every eligible unit, including an explicit unknown membership category.
Every group/category/stratum count interval shares one Bonferroni error
budget. The report never treats missing or sparse subgroup references as
evidence of safety or transfers results to another site or population.
"""
from collections import Counter, defaultdict
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_evaluator_qualification as qualification

PLAN_SCHEMA = "protected-audit-subgroup-plan/1"
REPORT_SCHEMA = "protected-audit-subgroup-report/1"
UNKNOWN = "unknown"
MAX_DIMENSIONS = 8
MAX_LEVELS = 12
MAX_GROUPS = 32
MAX_CELLS = 480
CATEGORIES = qualification.CATEGORIES


def _dimensions(raw):
    dimensions = []
    seen = set()
    for row in audit._array(raw, MAX_DIMENSIONS, 1):
        audit._fields(row, ("dimension_id", "levels"),
                      "invalid subgroup dimension")
        key = audit._token(row["dimension_id"])
        audit._require(key not in seen, "duplicate subgroup dimension")
        seen.add(key)
        levels = sorted(audit._token(v) for v in audit._array(
            row["levels"], MAX_LEVELS, 2))
        audit._require(len(set(levels)) == len(levels) and UNKNOWN in levels,
                       "distinct levels and explicit unknown level required")
        dimensions.append({"dimension_id": key, "levels": levels})
    dimensions.sort(key=lambda row: row["dimension_id"])
    audit._require(sum(len(row["levels"]) for row in dimensions) <= MAX_GROUPS,
                   "too many prespecified subgroup levels")
    return dimensions


def _membership(frame, dimensions, raw):
    ids = {row["unit_id"]: row["source_sha256"] for row in frame}
    levels = {row["dimension_id"]: set(row["levels"]) for row in dimensions}
    found = set()
    normalized = []
    for row in audit._array(raw, len(frame), len(frame)):
        audit._fields(row, ("unit_id", "source_sha256", "membership"),
                      "invalid subgroup membership row")
        key = audit._token(row["unit_id"])
        audit._require(key in ids and key not in found,
                       "unknown or duplicate subgroup member")
        found.add(key)
        source = audit._digest(row["source_sha256"])
        audit._require(source == ids[key], "subgroup source commitment changed")
        mapping = audit._fields(row["membership"], levels,
                                "every dimension requires explicit membership")
        checked = {}
        for dimension in sorted(levels):
            label = audit._token(mapping[dimension])
            audit._require(label in levels[dimension],
                           "undeclared subgroup level")
            checked[dimension] = label
        normalized.append({"unit_id": key, "source_sha256": source,
                           "membership": checked})
    audit._require(found == set(ids), "subgroup frame incomplete")
    return sorted(normalized, key=lambda row: row["unit_id"])


def freeze(plan, expected_plan, predictions, expected_predictions, spec):
    """Lock group definitions, complete membership, margins and sample minima.

    A source custodian must lock membership before reviewing outcomes, using
    an approved data dictionary. The software cannot establish truthfulness
    of demographic attributes, membership independence or external blinding.
    Use opaque approved level codes, not raw clinical text.
    """
    base = audit.verify_plan(plan, expected_plan)
    output = qualification._verify_predictions(
        plan, expected_plan, predictions, expected_predictions)
    audit._fields(spec, ("subgroup_study_id", "dimensions", "membership",
                         "minimum_sampled_units", "minimum_resolved_units",
                         "residual_ceiling_basis_points"),
                  "invalid subgroup study settings")
    dimensions = _dimensions(spec["dimensions"])
    membership = _membership(base["frame"], dimensions, spec["membership"])
    group_count = sum(len(row["levels"]) for row in dimensions)
    audit._require(group_count * len(base["strata"]) * len(CATEGORIES) <= MAX_CELLS,
                   "subgroup confidence family exceeds supported cell count")
    minimum_sample = audit._integer(spec["minimum_sampled_units"], 1,
                                    len(base["frame"]))
    minimum_resolved = audit._integer(spec["minimum_resolved_units"], 1,
                                      minimum_sample)
    ceiling = audit._integer(spec["residual_ceiling_basis_points"], 0, 10_000)
    return audit._seal(PLAN_SCHEMA, {
        "audit_plan_sha256": expected_plan,
        "prediction_sha256": expected_predictions,
        "evaluator_sha256": output["evaluator_sha256"],
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "subgroup_study_id": audit._token(spec["subgroup_study_id"]),
        "dimensions": dimensions,
        "membership": membership,
        "minimum_sampled_units": minimum_sample,
        "minimum_resolved_units": minimum_resolved,
        "residual_ceiling_basis_points": ceiling,
        "alpha_basis_points": base["alpha_basis_points"],
        "decision_grade": False,
    })


def _verify(plan, expected_plan, predictions, expected_predictions,
            locked, expected_locked):
    payload = audit._open(locked, PLAN_SCHEMA, expected_locked)
    keys = ("subgroup_study_id", "dimensions", "membership",
            "minimum_sampled_units", "minimum_resolved_units",
            "residual_ceiling_basis_points")
    audit._require(isinstance(payload, dict) and all(k in payload for k in keys),
                   "invalid subgroup plan")
    rebuilt = freeze(plan, expected_plan, predictions, expected_predictions,
                     {key: payload[key] for key in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(locked),
                   "subgroup plan does not replay")
    return payload


def _groups(locked):
    result = {}
    for dimension in locked["dimensions"]:
        for level in dimension["levels"]:
            result[(dimension["dimension_id"], level)] = set()
    for row in locked["membership"]:
        for dimension, level in row["membership"].items():
            result[(dimension, level)].add(row["unit_id"])
    return result


def _cell(frame, sample, discovery, members, outputs, labels, category, alpha):
    ids = {key for key in frame if key in members and outputs[key] == category}
    sampled = ids.intersection(sample)
    discovered = ids.intersection(discovery)
    observed = Counter(labels[key] for key in sampled)
    found = Counter(labels[key] for key in discovered)
    k, m, z = (observed["event"], observed["indeterminate"],
               observed["non_event"])
    population = len(ids)
    lower, upper = qualification._bounds(len(frame), len(sample), k, m,
                                         population, alpha)
    upper = min(upper, population - z)
    consistent = 0 <= lower <= upper <= population
    conflict = (not consistent or k + found["event"] > upper or
                z + found["non_event"] > population - lower)
    return {
        "screening_output": category,
        "population": population,
        "probability_sampled": len(sampled),
        "sampled_reference_events": k,
        "sampled_reference_non_events": z,
        "sampled_reference_unknown": m,
        "discovery_reference_events": found["event"],
        "discovery_reference_non_events": found["non_event"],
        "discovery_reference_unknown": found["indeterminate"],
        "event_count_range": [lower, upper] if consistent else None,
        "non_event_count_range": [population - upper, population - lower]
        if consistent else None,
        "conflicting_known_labels": conflict,
    }


def _aggregate(cells):
    result = []
    for category in CATEGORIES:
        rows = [row for row in cells if row["screening_output"] == category]
        keys = ("population", "probability_sampled", "sampled_reference_events",
                "sampled_reference_non_events", "sampled_reference_unknown",
                "discovery_reference_events", "discovery_reference_non_events",
                "discovery_reference_unknown")
        summary = {k: sum(row[k] for row in rows) for k in keys}
        valid = all(row["event_count_range"] is not None for row in rows)
        summary.update({
            "screening_output": category,
            "event_count_range": qualification._sum_intervals(
                *(row["event_count_range"] for row in rows)) if valid else None,
            "non_event_count_range": qualification._sum_intervals(
                *(row["non_event_count_range"] for row in rows)) if valid else None,
            "conflicting_known_labels": any(
                row["conflicting_known_labels"] for row in rows),
        })
        result.append(summary)
    return result


def _group_summary(members, strata, minimum_sample, minimum_resolved, ceiling):
    cells = [cell for row in strata for cell in row["cells"]]
    categories = _aggregate(cells)
    sampled = sum(row["probability_sampled"] for row in categories)
    known = sum(row["sampled_reference_events"] +
                row["sampled_reference_non_events"] for row in categories)
    population = len(members)
    negative = next(row for row in categories if row["screening_output"] ==
                    "non_event")
    conflict = any(row["conflicting_known_labels"] for row in categories)
    residual = None
    status = "not_assessed"
    if not population:
        status = "empty_group"
    elif conflict:
        status = "conflicting_known_labels"
    elif sampled < minimum_sample or known < minimum_resolved:
        status = "insufficient_group_reference_coverage"
    elif not negative["population"]:
        status = "no_non_event_screening_outputs"
    elif (negative["probability_sampled"] < minimum_sample or
          negative["sampled_reference_events"] +
          negative["sampled_reference_non_events"] < minimum_resolved):
        # A large reviewed group can still have almost no independently
        # reviewed non-event screening outputs, the residual-risk denominator.
        status = "insufficient_non_event_output_reference_coverage"
    elif negative["event_count_range"] is None:
        status = "inconsistent_probability_interval"
    else:
        residual = qualification._rate(negative["event_count_range"],
                                       negative["population"])
        if residual[1] <= ceiling:
            status = "arithmetic_upper_bound_at_or_below_ceiling"
        elif residual[0] > ceiling:
            status = "arithmetic_lower_bound_above_ceiling"
        else:
            status = "arithmetic_interval_crosses_ceiling"
    # Preserve the measured interval even when sparse, but prevent a
    # favorable comparison from being interpreted as supported coverage.
    if negative["population"] and negative["event_count_range"] is not None:
        residual = qualification._rate(negative["event_count_range"],
                                       negative["population"])
    metrics = None
    if population and all(row["event_count_range"] is not None for row in categories):
        p, n, a = categories
        metrics = {
            "sensitivity_event_detection": qualification._metric(
                p["event_count_range"], qualification._sum_intervals(
                    n["event_count_range"], a["event_count_range"])),
            "specificity_non_event_detection": qualification._metric(
                n["non_event_count_range"], qualification._sum_intervals(
                    p["non_event_count_range"], a["non_event_count_range"])),
            "missed_event_rate_per_group_unit": qualification._rate(
                n["event_count_range"], population),
            "abstention_rate": Fraction(a["population"], population),
            "residual_event_rate_among_non_event_outputs": residual,
        }
    return {
        "population": population,
        "probability_sampled": sampled,
        "probability_resolved": known,
        "probability_unknown": sampled - known,
        "minimum_sampled_units": minimum_sample,
        "minimum_resolved_units": minimum_resolved,
        "non_event_output_population": negative["population"],
        "non_event_output_probability_sampled": negative["probability_sampled"],
        "non_event_output_probability_resolved":
            negative["sampled_reference_events"] +
            negative["sampled_reference_non_events"],
        "prespecified_residual_rate_ceiling": ceiling,
        "interpretation_status": status,
        "conflicting_known_labels": conflict,
        "categories": categories,
        "metrics": metrics,
        "strata": strata,
        "decision_grade": False,
    }


def analyze(plan, expected_plan, draw, expected_draw, predictions,
            expected_predictions, locked, expected_locked, reviews):
    """Compute simultaneous group intervals, retaining absent and unknown levels."""
    subgroup = _verify(plan, expected_plan, predictions, expected_predictions,
                       locked, expected_locked)
    spec, draw_payload = audit.verify_draw(plan, expected_plan, draw,
                                           expected_draw)
    index = audit._index_reviews(spec, draw_payload, expected_draw, reviews)
    probability, discovery = audit._selection(draw_payload)
    labels = {key: audit._resolve(spec, index, key)[0]
              for key in probability | discovery}
    outputs = {r["unit_id"]: r["screening_output"]
               for r in predictions["payload"]["rows"]}
    by_stratum = defaultdict(list)
    for row in spec["frame"]:
        by_stratum[row["stratum_id"]].append(row["unit_id"])
    groups = _groups(subgroup)
    alpha = Fraction(spec["alpha_basis_points"], 10_000)
    family = 2 * len(groups) * len(by_stratum) * len(CATEGORIES)
    adjusted = alpha / family
    ceiling = Fraction(subgroup["residual_ceiling_basis_points"], 10_000)
    summaries = []
    for (dimension, level), members in sorted(groups.items()):
        strata = []
        for row in draw_payload["audit"]:
            name = row["stratum_id"]
            frame = by_stratum[name]
            sample = set(row["unit_ids"])
            found = discovery.intersection(frame)
            cells = [_cell(frame, sample, found, members, outputs, labels,
                           category, adjusted) for category in CATEGORIES]
            strata.append({"stratum_id": name, "frame_population": len(frame),
                           "frame_sample_size": len(sample), "cells": cells})
        summary = _group_summary(members, strata,
                                 subgroup["minimum_sampled_units"],
                                 subgroup["minimum_resolved_units"], ceiling)
        summaries.append({"dimension_id": dimension, "level": level, **summary})
    # Cross-dimensional membership overlaps. Never sum groups from
    # different dimensions as if they were independent patients.
    for dimension in subgroup["dimensions"]:
        rows = [row for row in summaries
                if row["dimension_id"] == dimension["dimension_id"]]
        audit._require(sum(r["population"] for r in rows) == len(outputs) and
                       sum(r["probability_sampled"] for r in rows) == len(probability),
                       "subgroup denominator conservation failure")
    states = Counter(row["interpretation_status"] for row in summaries)
    unknown_membership = [
        {"dimension_id": row["dimension_id"], "population": row["population"]}
        for row in summaries if row["level"] == UNKNOWN]
    rows = [index[key] for key in sorted(index)]
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "subgroup_plan_sha256": expected_locked,
        "audit_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "predictions_sha256": expected_predictions,
        "review_records_sha256": audit._hash("protected-audit-reviews/1", rows),
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "evaluator_sha256": subgroup["evaluator_sha256"],
        "eligible_units": len(outputs),
        "probability_units": len(probability),
        "discovery_units": len(discovery),
        "alpha": alpha,
        "simultaneous_one_sided_test_count": family,
        "per_test_alpha": adjusted,
        "groups": summaries,
        "unknown_membership_by_dimension": unknown_membership,
        "interpretation_state_counts": dict(sorted(states.items())),
        "assumptions": [
            "all subgroup levels, membership and minima locked before outcome exposure",
            "complete eligible frame and screening output roster",
            "valid protected simple random sample in each design stratum",
            "correct clinical reference under approved protocol",
            "joint subgroup/category indicators known zero outside the cell",
            "simultaneous Bonferroni error budget includes all declared levels",
            "no independence assumption across overlapping dimensions",
            "no future-site or future-patient generalization",
        ],
        "discovery_used_for_probability_inference": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, predictions,
                  expected_predictions, locked, expected_locked, reviews,
                  report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, predictions,
                      expected_predictions, locked, expected_locked, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "subgroup report does not replay")
    return True
