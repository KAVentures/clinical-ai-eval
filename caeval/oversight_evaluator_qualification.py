"""Finite-frame evaluator error evidence from protected probability review.

The module measures a frozen binary screening output (event, non_event,
abstain) against independent clinical reference review. It does not run an
evaluator, change claim authority or certify the underlying reference.
Exact finite-population count bounds are simultaneous over all three
screening categories and both directions, using Bonferroni allocation.
"""
from collections import Counter
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_finite_population as finite

PREDICTION_SCHEMA = "protected-evaluator-screen-predictions/1"
REPORT_SCHEMA = "protected-evaluator-qualification/1"
CATEGORIES = ("event", "non_event", "abstain")


def freeze_predictions(plan, expected_plan, evaluator_sha256, rows):
    """Bind the complete screening outputs before independent labels appear.

    The externally pinned evaluator digest must identify the exact model,
    prompt, settings, tools, endpoint and decision policy. Missing output is
    explicitly represented as abstain; the caller must not remove units.
    Identity and timing of actual screening are not proven by a digest.
    """
    spec = audit.verify_plan(plan, expected_plan)
    frame = {row["unit_id"]: row for row in spec["frame"]}
    normalized = []
    seen = set()
    for row in audit._array(rows, len(frame), len(frame)):
        audit._fields(row, ("unit_id", "source_sha256", "screening_output"),
                      "invalid evaluator screening row")
        key = audit._token(row["unit_id"])
        audit._require(key in frame and key not in seen,
                       "duplicate or unknown evaluator screening unit")
        seen.add(key)
        digest = audit._digest(row["source_sha256"])
        audit._require(digest == frame[key]["source_sha256"],
                       "evaluator screening source digest mismatch")
        output = row["screening_output"]
        audit._require(isinstance(output, str) and output in CATEGORIES,
                       "invalid screening output")
        normalized.append({"unit_id": key, "source_sha256": digest,
                           "screening_output": output})
    audit._require(seen == set(frame), "screening roster is incomplete")
    return audit._seal(PREDICTION_SCHEMA, {
        "plan_sha256": expected_plan,
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "evaluator_sha256": audit._digest(evaluator_sha256),
        "rows": sorted(normalized, key=lambda row: row["unit_id"]),
        "clinical_validation": False,
    })


def _verify_predictions(plan, expected_plan, predictions, expected_predictions):
    payload = audit._open(predictions, PREDICTION_SCHEMA, expected_predictions)
    audit._fields(payload, ("plan_sha256", "scope_sha256", "endpoint_id",
                            "evaluator_sha256", "rows", "clinical_validation"),
                  "invalid screening receipt")
    rebuilt = freeze_predictions(plan, expected_plan,
                                 payload["evaluator_sha256"], payload["rows"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(predictions),
                   "screening receipt does not replay")
    return payload


def _bounds(N, n, known, unknown, category_population, alpha):
    """Bound the count of true events in one known screening category.

    A sample member outside the category is a known zero of this joint
    indicator even if its clinical reference label is unresolved.
    For the lower count bound invert an upper bound on the complement,
    treating all unknown indicator values as complement events.
    """
    lower = N - finite.upper_event_count(N, n, n - known, alpha)
    upper = finite.upper_event_count(N, n, known + unknown, alpha)
    lower = max(known, lower)
    upper = min(category_population, upper)
    # Exact logical constraints from sampled non-events in the category
    # are applied by the caller. A disjoint interval is a visible failure,
    # never silently clipped into an apparently favorable result.
    return lower, upper


def _metric(correct, incorrect):
    """Ratio bounds conditional on a nonzero true denominator.

    The input is two disjoint count intervals. Rectangular relaxation is
    conservative; no joint attainability of the extremes is claimed.
    """
    c_low, c_high = correct
    i_low, i_high = incorrect
    if c_high + i_high == 0:
        return {"range": None, "denominator_may_be_zero": True}
    lower = (Fraction(c_low, c_low + i_high)
             if c_low + i_high else Fraction(1))
    upper = (Fraction(c_high, c_high + i_low)
             if c_high + i_low else Fraction(0))
    return {"range": [lower, upper],
            "denominator_may_be_zero": c_low + i_low == 0}


def _sum_intervals(*values):
    return [sum(row[0] for row in values), sum(row[1] for row in values)]


def _rate(interval, denominator):
    return [Fraction(interval[0], denominator),
            Fraction(interval[1], denominator)] if denominator else None


def _stratum(frame, sample, outputs, labels, alpha):
    N, n = len(frame), len(sample)
    rows = []
    for category in CATEGORIES:
        population = sum(outputs[key] == category for key in frame)
        selected = [key for key in sample if outputs[key] == category]
        counts = Counter(labels[key] for key in selected)
        k = counts["event"]
        unknown = counts["indeterminate"]
        non_event = counts["non_event"]
        lower, upper = _bounds(N, n, k, unknown, population, alpha)
        upper = min(upper, population - non_event)
        consistent = 0 <= lower <= upper <= population
        rows.append({
            "screening_category": category,
            "category_population": population,
            "category_sampled": len(selected),
            "sampled_reference_events": k,
            "sampled_reference_non_events": non_event,
            "sampled_reference_unknown": unknown,
            "event_count_range": [lower, upper] if consistent else None,
            "non_event_count_range": [population - upper, population - lower]
            if consistent else None,
            "interval_consistent_with_observed_labels": consistent,
        })
    return rows


def analyze(plan, expected_plan, draw, expected_draw,
            predictions, expected_predictions, reviews):
    """Compute conservative conditional qualification metrics, not approval.

    Sensitivity treats abstention as not detecting the event; specificity
    treats abstention as not returning non_event. Abstention burden is also
    reported separately. Auto-accepted residual event risk has the exact
    full-frame denominator of screening non_event outputs. Discovery labels
    remain visible but never enter probability intervals.
    """
    spec, draw_payload = audit.verify_draw(plan, expected_plan, draw,
                                           expected_draw)
    frozen = _verify_predictions(plan, expected_plan, predictions,
                                 expected_predictions)
    outputs = {row["unit_id"]: row["screening_output"] for row in frozen["rows"]}
    index = audit._index_reviews(spec, draw_payload, expected_draw, reviews)
    probability, discovery = audit._selection(draw_payload)
    labels = {unit: audit._resolve(spec, index, unit)[0]
              for unit in probability | discovery}
    grouped = {}
    for row in spec["frame"]:
        grouped.setdefault(row["stratum_id"], []).append(row["unit_id"])
    overall_alpha = Fraction(spec["alpha_basis_points"], 10_000)
    adjusted = overall_alpha / (2 * len(CATEGORIES) * len(grouped))
    strata = []
    aggregate = {c: {"population": 0, "events": [0, 0],
                     "non_events": [0, 0], "known_discovery_events": 0,
                     "known_discovery_non_events": 0}
                 for c in CATEGORIES}
    consistent = True
    for row in draw_payload["audit"]:
        name = row["stratum_id"]
        cells = _stratum(grouped[name], row["unit_ids"], outputs, labels,
                         adjusted)
        for cell in cells:
            target = aggregate[cell["screening_category"]]
            target["population"] += cell["category_population"]
            if not cell["interval_consistent_with_observed_labels"]:
                consistent = False
                continue
            target["events"] = _sum_intervals(target["events"],
                                               cell["event_count_range"])
            target["non_events"] = _sum_intervals(target["non_events"],
                                                   cell["non_event_count_range"])
        strata.append({"stratum_id": name, "population": row["population"],
                       "sample_size": row["sample_size"], "categories": cells})
    for key in discovery:
        category = aggregate[outputs[key]]
        if labels[key] == "event":
            category["known_discovery_events"] += 1
        elif labels[key] == "non_event":
            category["known_discovery_non_events"] += 1
    diagnostics = []
    metrics = None
    if consistent:
        for category, row in aggregate.items():
            audited_events = sum(
                cell["sampled_reference_events"] for s in strata
                for cell in s["categories"] if cell["screening_category"] == category)
            audited_non_events = sum(
                cell["sampled_reference_non_events"] for s in strata
                for cell in s["categories"] if cell["screening_category"] == category)
            if (audited_events + row["known_discovery_events"] > row["events"][1]
                    or audited_non_events + row["known_discovery_non_events"] >
                    row["non_events"][1]):
                diagnostics.append("known_labels_outside_" + category + "_bound")
        positive, negative, abstain = [aggregate[c] for c in CATEGORIES]
        event_count = _sum_intervals(positive["events"], negative["events"],
                                     abstain["events"])
        nonevent_count = _sum_intervals(positive["non_events"],
                                        negative["non_events"],
                                        abstain["non_events"])
        metrics = {
            "true_event_count_range": event_count,
            "true_non_event_count_range": nonevent_count,
            "sensitivity_event_detection": _metric(
                positive["events"], _sum_intervals(negative["events"],
                                                    abstain["events"])),
            "specificity_non_event_detection": _metric(
                negative["non_events"], _sum_intervals(positive["non_events"],
                                                        abstain["non_events"])),
            "positive_predictive_value": _rate(positive["events"],
                                                positive["population"]),
            "negative_predictive_value": _rate(negative["non_events"],
                                                negative["population"]),
            "residual_event_rate_among_screening_non_event": _rate(
                negative["events"], negative["population"]),
            "missed_event_rate_per_eligible_unit": _rate(
                negative["events"], len(outputs)),
            "abstention_rate": Fraction(abstain["population"], len(outputs)),
            "event_abstention_rate_per_eligible_unit": _rate(
                abstain["events"], len(outputs)),
            "interpretation_blocked_by_conflicting_known_labels": bool(diagnostics),
        }
    else:
        diagnostics.append("statistical_interval_inconsistent_with_known_sample")
    by_category = []
    for category in CATEGORIES:
        row = dict(aggregate[category])
        if not consistent:
            row["events"] = None
            row["non_events"] = None
        by_category.append({"screening_category": category, **row})
    rows = [index[key] for key in sorted(index)]
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "predictions_sha256": expected_predictions,
        "review_records_sha256": audit._hash("protected-audit-reviews/1", rows),
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "evaluator_sha256": frozen["evaluator_sha256"],
        "eligible_units": len(outputs),
        "probability_reviewed_units": len(probability),
        "probability_unknown_reference": sum(
            labels[key] == "indeterminate" for key in probability),
        "discovery_reviewed_units": len(discovery),
        "alpha": overall_alpha,
        "per_direction_category_stratum_alpha": adjusted,
        "strata": strata,
        "aggregate_screening_categories": by_category,
        "metrics": metrics,
        "diagnostics": diagnostics,
        "qualification_status": "research_measurement_only" if not diagnostics
        else "conflicting_evidence_requires_investigation",
        "assumptions": [
            "frozen representative finite frame and protected probability draw",
            "complete frozen screening roster before reference exposure",
            "reference labels accurate under approved endpoint",
            "unknown reference labels propagated to both count bounds",
            "simultaneous Bonferroni count intervals across categories and strata",
            "no extrapolation to new patients, sites, tasks or evaluator versions",
            "no automated evaluator can verify its own clinical correctness",
        ],
        "discovery_used_for_probability_inference": False,
        "clinically_qualified": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, predictions,
                  expected_predictions, reviews, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, predictions,
                      expected_predictions, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "evaluator qualification report does not replay")
    return True
