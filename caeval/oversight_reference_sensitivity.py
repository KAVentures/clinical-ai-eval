"""Reference-error sensitivity for a fixed protected probability audit.

The independently reviewed binary reference is not assumed to be error-free
in this analysis. Scenarios impose explicit deterministic maximum counts of
misclassified resolved sampled labels by stratum. They are assumptions, not
estimated physician error rates. An unvalidated error cap cannot establish
a clinical safety claim. Unknown reference labels always remain unknown.
"""
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_finite_population as finite

PLAN_SCHEMA = "protected-reference-error-plan/1"
REPORT_SCHEMA = "protected-reference-error-report/1"
MAX_SCENARIOS = 40


def freeze(plan, expected_plan, scenarios):
    """Lock finite-sample error-cap scenarios before reference exposure.

    False-negative cap: maximum number of sampled resolved non-event
    references whose actual endpoint is event. False-positive cap:
    maximum number of sampled resolved event references whose actual
    endpoint is non-event. Caps are NOT probabilities or estimates.
    The same protected sample and same per-stratum alpha apply to all
    scenarios; monotone inversion yields simultaneous sensitivity to any
    admissible cap without selecting a favorable scenario.
    """
    base = audit.verify_plan(plan, expected_plan)
    sizes = {r["stratum_id"]: r["sample_size"] for r in base["strata"]}
    normalized = []
    identifiers = set()
    for raw in audit._array(scenarios, MAX_SCENARIOS, 1):
        audit._fields(raw, ("scenario_id", "assumption_sha256",
                            "strata"), "invalid error scenario")
        key = audit._token(raw["scenario_id"])
        audit._require(key not in identifiers, "duplicate error scenario")
        identifiers.add(key)
        caps = {}
        for row in audit._array(raw["strata"], len(sizes), len(sizes)):
            audit._fields(row, ("stratum_id", "false_negative_cap",
                                "false_positive_cap"), "invalid error caps")
            stratum = audit._token(row["stratum_id"])
            audit._require(stratum in sizes and stratum not in caps,
                           "unknown or duplicate error-cap stratum")
            n = sizes[stratum]
            caps[stratum] = {
                "stratum_id": stratum,
                "false_negative_cap": audit._integer(
                    row["false_negative_cap"], 0, n),
                "false_positive_cap": audit._integer(
                    row["false_positive_cap"], 0, n),
            }
        audit._require(set(caps) == set(sizes), "incomplete error-cap roster")
        normalized.append({
            "scenario_id": key,
            "assumption_sha256": audit._digest(raw["assumption_sha256"]),
            "strata": [caps[s] for s in sorted(caps)],
        })
    return audit._seal(PLAN_SCHEMA, {
        "base_plan_sha256": expected_plan,
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "scenarios": sorted(normalized, key=lambda x: x["scenario_id"]),
        "assumptions_validated": False,
        "decision_grade": False,
    })


def _verify(plan, expected_plan, sensitivity, expected_sensitivity):
    payload = audit._open(sensitivity, PLAN_SCHEMA, expected_sensitivity)
    audit._require(isinstance(payload, dict) and "scenarios" in payload,
                   "invalid error-cap plan")
    rebuilt = freeze(plan, expected_plan, payload["scenarios"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(sensitivity),
                   "error-cap plan does not replay")
    return payload


def _count_bounds(N, n, k, unknown, fn_cap, fp_cap, alpha):
    """Propagate deterministic sample error caps through monotone inversion.

    Conditional on the specified caps holding for the realized sample,
    the unknown true sample count lies in [k-min(k,fp), k+unknown+
    min(n-k-unknown,fn)]. Use the lower endpoint for lower confidence
    inversion and the upper endpoint for upper inversion. The underlying
    exact interval for the true count remains contained in this widened
    interval, so coverage is at least 1-2*alpha when the caps hold
    almost surely. If caps are only conjectured, the result is a sensitivity
    analysis, not an unconditional confidence guarantee.
    """
    non_events = n - k - unknown
    true_min = k - min(k, fp_cap)
    true_max = k + unknown + min(non_events, fn_cap)
    lower = N - finite.upper_event_count(N, n, n - true_min, alpha)
    upper = finite.upper_event_count(N, n, true_max, alpha)
    return {
        "population": N,
        "sampled": n,
        "reference_events": k,
        "reference_non_events": non_events,
        "reference_unknown": unknown,
        "false_negative_cap": fn_cap,
        "false_positive_cap": fp_cap,
        "possible_true_sample_events": [true_min, true_max],
        "finite_frame_true_event_count_range": [lower, upper],
        "logical_true_event_count_range": [true_min, N - n + true_max],
    }


def _scenario(base, drawn, index, scenario, alpha):
    caps = {r["stratum_id"]: r for r in scenario["strata"]}
    cells = []
    for row in drawn["audit"]:
        name = row["stratum_id"]
        summary = audit._summary(base, index, row["unit_ids"])
        cap = caps[name]
        cells.append({"stratum_id": name, **_count_bounds(
            row["population"], row["sample_size"], summary["events"],
            summary["unknown"], cap["false_negative_cap"],
            cap["false_positive_cap"], alpha)})
    N = len(base["frame"])
    lower, upper = [sum(row["finite_frame_true_event_count_range"][i]
                        for row in cells) for i in range(2)]
    logical = [sum(row["logical_true_event_count_range"][i] for row in cells)
               for i in range(2)]
    ceiling = Fraction(base["ceiling_basis_points"], 10_000)
    if Fraction(logical[0], N) > ceiling:
        status = "assumed_error_caps_imply_known_events_above_ceiling"
    elif Fraction(upper, N) <= ceiling:
        status = "assumption_dependent_upper_bound_at_or_below_ceiling"
    else:
        status = "insufficient_to_bound_at_ceiling_under_caps"
    return {
        "scenario_id": scenario["scenario_id"],
        "assumption_sha256": scenario["assumption_sha256"],
        "strata": cells,
        "true_event_count_range_under_caps": [lower, upper],
        "true_event_rate_range_under_caps": [
            Fraction(lower, N), Fraction(upper, N)],
        "logical_true_event_rate_range_under_caps": [
            Fraction(logical[0], N), Fraction(logical[1], N)],
        "arithmetic_status": status,
        "error_caps_independently_established": False,
    }


def analyze(plan, expected_plan, draw, expected_draw, sensitivity,
            expected_sensitivity, reviews):
    """Analyze the fixed draw with a prespecified set of error scenarios.

    The zero-cap comparator still assumes the resolved labels are
    correct. Each scenario is widened around the same latent true-count
    confidence event; simultaneous coverage holds for the scenarios
    whose caps actually hold, using the original simultaneous true-count
    intervals (not a separate error budget for every hypothetical cap).
    Discovery is not used as truth because its labels may also be wrong.
    """
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    locked = _verify(plan, expected_plan, sensitivity, expected_sensitivity)
    index = audit._index_reviews(base, drawn, expected_draw, reviews)
    alpha = Fraction(base["alpha_basis_points"], 10_000)
    per_tail = alpha / (2 * len(drawn["audit"]))
    comparator = {"scenario_id": "zero_reference_error_assumption",
                  "assumption_sha256": "0" * 64,
                  "strata": [{"stratum_id": r["stratum_id"],
                              "false_negative_cap": 0,
                              "false_positive_cap": 0}
                             for r in drawn["audit"]]}
    zero = _scenario(base, drawn, index, comparator, per_tail)
    out = [_scenario(base, drawn, index, s, per_tail)
           for s in locked["scenarios"]]
    selected, discovery = audit._selection(drawn)
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "base_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "sensitivity_plan_sha256": expected_sensitivity,
        "scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"],
        "review_records_sha256": audit._hash(
            "protected-audit-reviews/1", [index[key] for key in sorted(index)]),
        "eligible_units": len(base["frame"]),
        "probability_units": len(selected),
        "alpha": alpha,
        "per_direction_stratum_alpha": per_tail,
        "prespecified_ceiling": Fraction(base["ceiling_basis_points"], 10_000),
        "zero_error_comparator": zero,
        "scenarios": out,
        "worst_scenario_upper_rate": max(
            row["true_event_rate_range_under_caps"][1] for row in out),
        "discovery_descriptive_reference_labels_only":
            audit._summary(base, index, discovery),
        "unknown_error_caps_can_invalidate_every_nontrivial_bound": True,
        "unconditional_reference_accuracy_claim": False,
        "reference_error_rates_estimated": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, sensitivity,
                  expected_sensitivity, reviews, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, sensitivity,
                      expected_sensitivity, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "reference-error report does not replay")
    return True


def tipping_points(plan, expected_plan, draw, expected_draw, reviews):
    """Describe how many false-negative labels could invalidate a bound.

    Find the smallest TOTAL number of possible misclassified resolved
    non-event labels across strata for which some allocation makes the
    one-sided upper bound exceed the frozen ceiling. A dynamic programme
    maximizing event counts at each error budget yields the exact answer
    over integer caps, with a bounded work limit. This is post hoc
    sensitivity, not a separately preregistered inference or error rate.
    The zero-error bound uses the original one-sided alpha split.
    """
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    index = audit._index_reviews(base, drawn, expected_draw, reviews)
    target = Fraction(base["ceiling_basis_points"] * len(base["frame"]), 10_000)
    alpha = Fraction(base["alpha_basis_points"], 10_000 * len(drawn["audit"]))
    summaries = []
    for row in drawn["audit"]:
        s = audit._summary(base, index, row["unit_ids"])
        N, n = row["population"], row["sample_size"]
        summaries.append((row["stratum_id"], N, n, s["events"], s["unknown"],
                          s["non_events"]))
    # The upper count is monotone in false-negative error allowance.
    # Limit expensive grids rather than returning an unjustified estimate.
    max_error = sum(s[-1] for s in summaries)
    audit._require(max_error <= 1500 and len(summaries) * (max_error + 1) <= 30_000,
                   "tipping-point grid exceeds bounded exact analysis")
    states = {0: (0, ())}
    transitions = 0
    for name, N, n, k, unknown, non_events in summaries:
        options = [finite.upper_event_count(N, n, k + unknown + x, alpha)
                   for x in range(non_events + 1)]
        updated = {}
        for used, (upper, allocation) in states.items():
            for extra, value in enumerate(options):
                transitions += 1
                audit._require(transitions <= 1_000_000,
                               "tipping-point dynamic programme exceeds limit")
                cost = used + extra
                new = (upper + value, allocation + (extra,))
                prior = updated.get(cost)
                if prior is None or new[0] > prior[0] or (
                        new[0] == prior[0] and new[1] < prior[1]):
                    updated[cost] = new
        states = updated
    failure = next((x for x in sorted(states) if states[x][0] > target), None)
    if failure is None:
        witness = None
    else:
        upper, allocation = states[failure]
        witness = {
            "minimum_total_false_negative_cap": failure,
            "witness_stratum_caps": [
                {"stratum_id": row[0], "false_negative_cap": cap}
                for row, cap in zip(summaries, allocation)],
            "witness_upper_rate": Fraction(upper, len(base["frame"])),
        }
    return audit._seal("protected-reference-error-tipping/1", audit._fraction({
        "base_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "scope_sha256": base["scope_sha256"],
        "review_records_sha256": audit._hash(
            "protected-audit-reviews/1", [index[key] for key in sorted(index)]),
        "zero_error_upper_rate": Fraction(states[0][0], len(base["frame"])),
        "possible_false_negative_errors": max_error,
        "tipping_witness": witness,
        "bounded_exact_grid_transitions": transitions,
        "post_hoc_assumption_sensitivity_only": True,
        "decision_grade": False,
        "deployment_authorized": False,
    }))
