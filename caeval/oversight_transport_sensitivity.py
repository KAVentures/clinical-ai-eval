"""Explicit finite-frame-to-target transport assumption sensitivity.

This is NOT validation of transportability, population drift monitoring, or
a new institutional safety claim. It takes the existing protected audit as
source evidence and projects hypothetical target mixtures only under supplied
absolute within-stratum risk-shift allowances. Unsupported target mass has
risk in [0,1]. Target weights, allowances and provenance must be locked
independently of outcomes; uncertainty in weights is handled by a bounded
simplex, not by normalizing missing population coverage away.
"""
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_finite_population as finite

PLAN_SCHEMA = "protected-target-transport-plan/1"
REPORT_SCHEMA = "protected-target-transport-report/1"
SCALE = 10_000
MAX_SCENARIOS = 30


def _target_component(raw, source_strata):
    audit._fields(raw, ("component_id", "source_stratum_id",
                        "min_weight_bp", "max_weight_bp", "max_decrease_bp",
                        "max_increase_bp", "assumption_sha256"),
                  "invalid target mixture component")
    component = audit._token(raw["component_id"])
    source = raw["source_stratum_id"]
    if source is not None:
        source = audit._token(source)
        audit._require(source in source_strata, "unknown source stratum")
    lo = audit._integer(raw["min_weight_bp"], 0, SCALE)
    hi = audit._integer(raw["max_weight_bp"], lo, SCALE)
    decrease = audit._integer(raw["max_decrease_bp"], 0, SCALE)
    increase = audit._integer(raw["max_increase_bp"], 0, SCALE)
    if source is None:
        audit._require(decrease == SCALE and increase == SCALE,
                       "unsupported target mass must retain full risk range")
    return {
        "component_id": component,
        "source_stratum_id": source,
        "min_weight_bp": lo,
        "max_weight_bp": hi,
        "max_decrease_bp": decrease,
        "max_increase_bp": increase,
        "assumption_sha256": audit._digest(raw["assumption_sha256"]),
    }


def freeze(plan, expected_plan, spec):
    """Lock target identity, feasible mixture and change allowances.

    The source is the finite cohort in the base plan. An explicitly
    named source stratum must correspond to the same endpoint and unit
    definition in the target component, as certified externally. Unknown
    or novel strata must use source_stratum_id=null. A target population
    split into multiple components may reuse a source stratum only under
    separate explicit shift assumptions; the source confidence intervals
    are shared, not counted as independent.
    """
    base = audit.verify_plan(plan, expected_plan)
    audit._fields(spec, ("target_scope_sha256", "target_frame_sha256",
                         "scenario_id", "mixture_provenance_sha256",
                         "components"), "invalid target transport spec")
    source_strata = {r["stratum_id"] for r in base["strata"]}
    components = [_target_component(r, source_strata)
                  for r in audit._array(spec["components"], 100, 1)]
    components.sort(key=lambda r: r["component_id"])
    audit._require(len({r["component_id"] for r in components}) == len(components),
                   "duplicate target component")
    minimum = sum(r["min_weight_bp"] for r in components)
    maximum = sum(r["max_weight_bp"] for r in components)
    audit._require(minimum <= SCALE <= maximum,
                   "target weight intervals do not contain a full mixture")
    return audit._seal(PLAN_SCHEMA, {
        "base_plan_sha256": expected_plan,
        "source_scope_sha256": base["scope_sha256"],
        "target_scope_sha256": audit._digest(spec["target_scope_sha256"]),
        "target_frame_sha256": audit._digest(spec["target_frame_sha256"]),
        "endpoint_id": base["endpoint_id"],
        "scenario_id": audit._token(spec["scenario_id"]),
        "mixture_provenance_sha256": audit._digest(
            spec["mixture_provenance_sha256"]),
        "components": components,
        "transport_assumptions_independently_validated": False,
        "decision_grade": False,
    })


def _verify(plan, expected_plan, transport, expected_transport):
    payload = audit._open(transport, PLAN_SCHEMA, expected_transport)
    fields = ("target_scope_sha256", "target_frame_sha256", "scenario_id",
              "mixture_provenance_sha256", "components")
    audit._require(isinstance(payload, dict) and all(k in payload for k in fields),
                   "invalid transport plan")
    rebuilt = freeze(plan, expected_plan, {k: payload[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(transport),
                   "transport plan does not replay")
    return payload


def _extreme(components, risks, *, maximize):
    """Exact linear optimization on bounded weight simplex.

    Initialize all weights at their lower bounds and greedily allocate
    remaining mass to highest (or lowest) risk first. An exchange
    argument proves optimality: any unit of mass assigned to a lower
    coefficient while a higher coefficient has capacity can improve the
    maximum by moving it. Weights and risks are exact rationals.
    """
    audit._require(len(components) == len(risks), "mixture dimension mismatch")
    weights = [r["min_weight_bp"] for r in components]
    remaining = SCALE - sum(weights)
    order = sorted(range(len(components)),
                   key=lambda i: ((-risks[i] if maximize else risks[i]),
                                  components[i]["component_id"]))
    for i in order:
        add = min(remaining, components[i]["max_weight_bp"] - weights[i])
        weights[i] += add
        remaining -= add
    audit._require(remaining == 0 and sum(weights) == SCALE,
                   "infeasible target weight allocation")
    rate = sum((Fraction(w, SCALE) * p for w, p in zip(weights, risks)),
               Fraction(0))
    return rate, [{"component_id": c["component_id"], "weight_bp": w}
                  for c, w in zip(components, weights)]


def _source_intervals(base, drawn, index):
    H = len(drawn["audit"])
    alpha = Fraction(base["alpha_basis_points"], SCALE)
    per_tail = alpha / (2 * H)
    intervals = {}
    counts = []
    for row in drawn["audit"]:
        N, n = row["population"], row["sample_size"]
        summary = audit._summary(base, index, row["unit_ids"])
        k, unknown = summary["events"], summary["unknown"]
        lower = N - finite.upper_event_count(N, n, n - k, per_tail)
        upper = finite.upper_event_count(N, n, k + unknown, per_tail)
        interval = [Fraction(lower, N), Fraction(upper, N)]
        key = row["stratum_id"]
        intervals[key] = interval
        counts.append({
            "stratum_id": key, "population": N, "sampled": n,
            "known_events": k, "unknown": unknown,
            "source_event_rate_range": interval,
        })
    return counts, intervals, alpha, per_tail


def _components(locked, intervals):
    rows = []
    for row in locked["components"]:
        key = row["source_stratum_id"]
        if key is None:
            source = None
            lo, hi = Fraction(0), Fraction(1)
        else:
            source = intervals[key]
            lo = max(Fraction(0), source[0] -
                     Fraction(row["max_decrease_bp"], SCALE))
            hi = min(Fraction(1), source[1] +
                     Fraction(row["max_increase_bp"], SCALE))
        rows.append({
            **row, "source_event_rate_range": source,
            "target_event_rate_range_under_assumptions": [lo, hi],
            "unsupported_target_component": key is None,
        })
    return rows


def analyze(plan, expected_plan, draw, expected_draw, transport,
            expected_transport, reviews):
    """Project a sensitivity interval under explicitly supplied assumptions.

    Source simultaneous exact confidence bounds are reused. The target
    interval is an outer bound on every admissible target mixture and
    per-component absolute risk shift. It is conditional on both valid
    source references and correct transport assumptions; a confidence
    interval on source risk is NOT proof of a target safety claim.
    Discovery is not included in the statistical source intervals.
    """
    base, drawn = audit.verify_draw(plan, expected_plan, draw, expected_draw)
    locked = _verify(plan, expected_plan, transport, expected_transport)
    index = audit._index_reviews(base, drawn, expected_draw, reviews)
    source_counts, intervals, alpha, per_tail = _source_intervals(
        base, drawn, index)
    components = _components(locked, intervals)
    low = [r["target_event_rate_range_under_assumptions"][0] for r in components]
    high = [r["target_event_rate_range_under_assumptions"][1] for r in components]
    lower, lower_weights = _extreme(components, low, maximize=False)
    upper, upper_weights = _extreme(components, high, maximize=True)
    unsupported = [Fraction(r["unsupported_target_component"])
                   for r in components]
    missing_low, _ = _extreme(components, unsupported, maximize=False)
    missing_high, _ = _extreme(components, unsupported, maximize=True)
    ceiling = Fraction(base["ceiling_basis_points"], SCALE)
    if lower > ceiling:
        interpretation = "assumption_dependent_lower_bound_above_source_ceiling"
    elif upper <= ceiling:
        interpretation = "assumption_dependent_upper_bound_at_or_below_source_ceiling"
    else:
        interpretation = "insufficient_to_bound_target_at_source_ceiling"
    # Check source contradictions against observed discovery labels,
    # including known non-events. Do not silently endorse a favorable
    # projection when the underlying source intervals conflict.
    _, discovery = audit._selection(drawn)
    grouped = {r["unit_id"]: r["stratum_id"] for r in base["frame"]}
    by_stratum = {r["stratum_id"]: [] for r in drawn["audit"]}
    for unit in discovery:
        by_stratum[grouped[unit]].append(unit)
    audit_rows = {r["stratum_id"]: r for r in drawn["audit"]}
    conflicts = []
    for key, ids in by_stratum.items():
        sampled = audit._summary(base, index, audit_rows[key]["unit_ids"])
        targeted = audit._summary(base, index, ids)
        N = audit_rows[key]["population"]
        known = sampled["events"] + targeted["events"]
        non_events = sampled["non_events"] + targeted["non_events"]
        lo, hi = intervals[key]
        if Fraction(known, N) > hi or Fraction(N - non_events, N) < lo:
            conflicts.append(key)
    if conflicts:
        interpretation = "source_known_labels_conflict_requires_investigation"
    return audit._seal(REPORT_SCHEMA, audit._fraction({
        "base_plan_sha256": expected_plan,
        "draw_sha256": expected_draw,
        "transport_plan_sha256": expected_transport,
        "source_scope_sha256": base["scope_sha256"],
        "target_scope_sha256": locked["target_scope_sha256"],
        "target_frame_sha256": locked["target_frame_sha256"],
        "scenario_id": locked["scenario_id"],
        "endpoint_id": base["endpoint_id"],
        "review_records_sha256": audit._hash(
            "protected-audit-reviews/1", [index[key] for key in sorted(index)]),
        "source_alpha": alpha,
        "per_direction_source_stratum_alpha": per_tail,
        "source_strata": source_counts,
        "target_components": components,
        "possible_unsupported_target_mass": [missing_low, missing_high],
        "target_rate_range_under_assumptions": [lower, upper],
        "lower_witness_weights": lower_weights,
        "upper_witness_weights": upper_weights,
        "source_known_label_conflicts": sorted(conflicts),
        "source_ceiling_for_sensitivity_only": ceiling,
        "interpretation": interpretation,
        "source_intervals_conditional_on_valid_reference": True,
        "target_weights_independently_verified": False,
        "within_component_shift_bounds_validated": False,
        "target_population_independently_evaluated": False,
        "clinical_evidence_transferred": False,
        "clinical_validation": False,
        "decision_grade": False,
        "deployment_authorized": False,
    }))


def verify_report(plan, expected_plan, draw, expected_draw, transport,
                  expected_transport, reviews, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(plan, expected_plan, draw, expected_draw, transport,
                      expected_transport, reviews)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "transport sensitivity report does not replay")
    return True
