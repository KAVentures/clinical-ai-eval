"""Exact design power for a fixed finite-frame protected probability audit.

This planner assumes a fixed true event count in each stratum and uniform
sampling without replacement. It computes the probability that the summed
Bonferroni upper counts satisfy the prespecified finite-frame risk ceiling.
It is not a clinical trial outcome model, an estimate of real-world risk,
or a guarantee that future reference labels will be correct or complete.
"""
from fractions import Fraction
from math import comb

from . import oversight_finite_population as finite

SCHEMA = "protected-audit-stratified-power/1"
MAX_STRATA = 50
MAX_SCENARIOS = 40
MAX_TRANSITIONS = 1_000_000
MAX_SUPPORT = 30_000


class PowerError(ValueError):
    """Invalid design or bounded calculation exceeded."""


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise PowerError("invalid design count")
    return value


def _fields(row, keys):
    if not isinstance(row, dict) or set(row) != set(keys):
        raise PowerError("unexpected design fields")


def _fraction(value):
    if not isinstance(value, Fraction) or not 0 < value < 1:
        raise PowerError("alpha must be an interior Fraction")
    return value


def _ratio(value):
    return {"numerator": value.numerator, "denominator": value.denominator}


def _token(value):
    import re
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}", value):
        raise PowerError("invalid opaque stratum or scenario identifier")
    return value


def _design(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_STRATA:
        raise PowerError("invalid design stratum inventory")
    result = {}
    total = 0
    for row in rows:
        _fields(row, ("stratum_id", "population", "sample_size"))
        key = _token(row["stratum_id"])
        if key in result:
            raise PowerError("duplicate design stratum")
        N = _integer(row["population"], 1, finite.MAX_POPULATION)
        n = _integer(row["sample_size"], 1, N)
        total += N
        result[key] = (N, n)
    if total > finite.MAX_POPULATION:
        raise PowerError("combined finite-frame population exceeds limit")
    return dict(sorted(result.items()))


def _scenario(raw, design):
    _fields(raw, ("scenario_id", "strata"))
    name = _token(raw["scenario_id"])
    values = raw["strata"]
    if not isinstance(values, list) or len(values) != len(design):
        raise PowerError("scenario must account for every stratum")
    rows = {}
    for row in values:
        _fields(row, ("stratum_id", "true_events", "maximum_unknown_labels"))
        key = _token(row["stratum_id"])
        if key not in design or key in rows:
            raise PowerError("duplicate or unknown scenario stratum")
        N, n = design[key]
        rows[key] = (_integer(row["true_events"], 0, N),
                     _integer(row["maximum_unknown_labels"], 0, n))
    if set(rows) != set(design):
        raise PowerError("scenario stratum inventory differs from design")
    return name, rows


def _weights(N, n, K):
    """Integer hypergeometric probability weights for all feasible outcomes."""
    low = max(0, n - N + K)
    high = min(n, K)
    term = comb(K, low) * comb(N - K, n - low)
    weights = [(low, term)]
    for k in range(low, high):
        numerator = term * (K - k) * (n - k)
        denominator = (k + 1) * (N - K - n + k + 1)
        term, remainder = divmod(numerator, denominator)
        if remainder:
            raise ArithmeticError("nonintegral sampling probability weight")
        weights.append((k + 1, term))
    total = comb(N, n)
    if sum(value for _, value in weights) != total:
        raise ArithmeticError("sampling weights do not conserve probability")
    return weights, total


def _distribution(N, n, K, missing, alpha, cache, support):
    """Joint distribution of the clean and worst-case missing upper counts."""
    weights, total = _weights(N, n, K)
    support[0] += len(weights)
    if support[0] > MAX_SUPPORT:
        raise PowerError("exact power support exceeds bounded calculation")
    clean = {}
    stressed = {}
    for k, weight in weights:
        # If at most m sampled labels are hidden, treating each unknown
        # as an event yields at most min(n, k+m) events. This maximum is
        # attainable by hiding non-events first, without changing sampling.
        for destination, count in ((clean, k), (stressed, min(n, k + missing))):
            key = N, n, count
            if key not in cache:
                cache[key] = finite.upper_event_count(N, n, count, alpha)
            bound = cache[key]
            destination[bound] = destination.get(bound, 0) + weight
    if sum(clean.values()) != total or sum(stressed.values()) != total:
        raise ArithmeticError("upper-count weights do not conserve probability")
    return clean, stressed, total


def _acceptance(distributions, target, transitions):
    """Exact favorable assignment count for a sum of independent upper counts.

    All partial totals greater than the target can be dropped because
    subsequent upper counts are nonnegative. Integers avoid rounding in
    very small probabilities. Stratum sampling independence is required.
    """
    states = {0: 1}
    for distribution in distributions:
        next_states = {}
        for subtotal, prefix_weight in states.items():
            for upper, weight in distribution.items():
                transitions[0] += 1
                if transitions[0] > MAX_TRANSITIONS:
                    raise PowerError("exact power convolution exceeds bounded calculation")
                combined = subtotal + upper
                if combined <= target:
                    next_states[combined] = (next_states.get(combined, 0) +
                                             prefix_weight * weight)
        states = next_states
        if not states:
            return 0
    return sum(states.values())


def evaluate(design, scenarios, alpha, ceiling):
    """Evaluate prespecified true-count and worst-case missingness scenarios.

    alpha and ceiling are exact Fractions. Each scenario supplies one true
    finite-frame event count and maximum number of hidden sample labels per
    stratum. The clean probability and worst-case missingness probability
    are exact under independent uniform stratum draws. This is not a claim
    of power against unspecified alternatives or every null configuration.
    """
    design = _design(design)
    alpha = _fraction(alpha)
    if not isinstance(ceiling, Fraction) or not 0 <= ceiling <= 1:
        raise PowerError("ceiling must be a Fraction between zero and one")
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= MAX_SCENARIOS:
        raise PowerError("invalid scenario count")
    normalized = dict()
    for raw in scenarios:
        name, rows = _scenario(raw, design)
        if name in normalized:
            raise PowerError("duplicate scenario identifier")
        normalized[name] = rows
    total = sum(N for N, _ in design.values())
    target = (total * ceiling).numerator // (total * ceiling).denominator
    adjusted = alpha / len(design)
    cache = {}
    support = [0]
    transitions = [0]
    results = []
    for name, scenario in sorted(normalized.items()):
        clean = []
        stressed = []
        denominator = 1
        strata = []
        total_events = 0
        for key, (N, n) in design.items():
            K, missing = scenario[key]
            a, b, d = _distribution(N, n, K, missing, adjusted, cache, support)
            clean.append(a)
            stressed.append(b)
            denominator *= d
            total_events += K
            strata.append({"stratum_id": key, "population": N,
                           "sample_size": n, "true_events": K,
                           "maximum_unknown_labels": missing,
                           "clean_upper_count_range": [min(a), max(a)],
                           "stressed_upper_count_range": [min(b), max(b)]})
        clean_count = _acceptance(clean, target, transitions)
        stressed_count = _acceptance(stressed, target, transitions)
        if not 0 <= stressed_count <= clean_count <= denominator:
            raise ArithmeticError("invalid exact design probability")
        clean_p = Fraction(clean_count, denominator)
        stressed_p = Fraction(stressed_count, denominator)
        exceeds = total_events > target
        # An upper confidence bound <= ceiling when the true count exceeds
        # ceiling is a noncoverage event, so Bonferroni bounds its probability.
        if exceeds and clean_p > alpha:
            raise ArithmeticError("computed acceptance violates confidence bound")
        # Exact rational probabilities are encoded as strings: denominators
        # may be enormous, exceeding JSON/JS safe integer and Python's decimal
        # conversion limit. Hex is lossless and has no such limit.
        def encoded(p):
            return {"numerator_hex": format(p.numerator, "x"),
                    "denominator_hex": format(p.denominator, "x"),
                    "approximate_probability": float(p)}
        results.append({"scenario_id": name, "strata": strata,
                        "true_events": total_events,
                        "true_finite_frame_rate": _ratio(Fraction(total_events, total)),
                        "true_count_exceeds_ceiling": exceeds,
                        "clean_acceptance_probability": encoded(clean_p),
                        "worst_case_missing_acceptance_probability": encoded(stressed_p),
                        "clean_probability_is_false_favorable_comparison": exceeds,
                        "decision_grade": False})
    return {"schema": SCHEMA,
            "population": total,
            "sampled_units": sum(n for _, n in design.values()),
            "alpha": _ratio(alpha), "per_stratum_alpha": _ratio(adjusted),
            "prespecified_finite_frame_ceiling": _ratio(ceiling),
            "maximum_compatible_count_for_ceiling": target,
            "scenarios": results, "support_terms": support[0],
            "convolution_transitions": transitions[0],
            "assumptions": ["independent uniform draws across fixed strata",
                            "fixed true binary event count in each stratum",
                            "correct reference labels when observed",
                            "worst-case unknown labels hidden after sampling",
                            "fixed sample sizes and ceiling before outcomes"],
            "exact_for_supplied_scenarios_only": True,
            "clinical_validation": False, "decision_grade": False,
            "deployment_authorized": False}
