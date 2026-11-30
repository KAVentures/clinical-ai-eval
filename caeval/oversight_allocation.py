"""Fixed-grid, exact rare-event allocation planning for protected audits.

This is conditional planning, not measured evidence. Find the minimum
expected primary-review workload among supplied allocations for which a
zero-event fully resolved stratified audit could meet a prespecified
finite-frame upper risk ceiling. The ceiling is supplied by the approved
research protocol; this module never supplies a universal safety threshold.
"""
from collections import defaultdict
from fractions import Fraction

from . import oversight_audit as audit
from . import oversight_finite_population as finite

SCHEMA = "protected-audit-allocation-grid/1"
MAX_CHOICES_PER_STRATUM = 200
MAX_TRANSITIONS = 2_000_000


def _grid(spec, grid):
    strata = defaultdict(list)
    for row in spec["frame"]:
        strata[row["stratum_id"]].append(row["estimated_review_seconds"])
    choices = {}
    for row in audit._array(grid, len(strata), len(strata)):
        audit._fields(row, ("stratum_id", "sample_sizes"),
                      "invalid allocation grid row")
        key = audit._token(row["stratum_id"])
        audit._require(key in strata and key not in choices,
                       "unknown or duplicate allocation stratum")
        N = len(strata[key])
        sizes = [audit._integer(n, 1, N) for n in audit._array(
            row["sample_sizes"], MAX_CHOICES_PER_STRATUM, 1)]
        audit._require(len(set(sizes)) == len(sizes),
                       "duplicate candidate sample size")
        choices[key] = sorted(sizes)
    audit._require(set(choices) == set(strata),
                   "allocation grid omits a probability stratum")
    return strata, choices


def _options(durations, sizes, alpha):
    N = len(durations)
    expected_seconds_per_unit = Fraction(2 * sum(durations), N)
    rows = []
    for n in sizes:
        upper = finite.upper_event_count(N, n, 0, alpha)
        rows.append({
            "sample_size": n,
            "upper_events_if_zero": upper,
            "expected_primary_review_seconds": n * expected_seconds_per_unit,
        })
    return rows


def _pareto(options):
    # In ascending upper-count order, a state is dominated if an existing
    # state has no greater cost/sample count lexicographically.
    best = None
    result = {}
    for upper in sorted(options):
        value = options[upper]
        score = value[:2]
        if best is None or score < best:
            result[upper] = value
            best = score
    return result


def _select(options_by_stratum, target):
    # Sparse dynamic programming over integer total compatible events.
    # Each state stores (cost, n, allocation). A state with fewer compatible
    # events and no greater lexicographic cost cannot become worse later.
    # Use exact rational costs and deterministic tie-breaks.
    states = {0: (Fraction(0), 0, ())}
    transitions = 0
    for options in options_by_stratum:
        next_states = {}
        for accumulated, value in states.items():
            for opt in options:
                transitions += 1
                audit._require(transitions <= MAX_TRANSITIONS,
                               "allocation grid exceeds bounded search")
                upper = accumulated + opt["upper_events_if_zero"]
                if upper > target:
                    continue
                candidate = (
                    value[0] + opt["expected_primary_review_seconds"],
                    value[1] + opt["sample_size"],
                    value[2] + (opt["sample_size"],),
                )
                previous = next_states.get(upper)
                if previous is None or candidate < previous:
                    next_states[upper] = candidate
        if not next_states:
            return None, transitions
        states = _pareto(next_states)
    # Prefer lowest cost, then fewest reviewed units, then smaller upper
    # event count, then lexicographic sample sizes in canonical stratum order.
    upper, value = min(states.items(), key=lambda item: (
        item[1][0], item[1][1], item[0], item[1][2]))
    return (upper, value), transitions


def plan(base_plan, expected_base, grid):
    """Return exact feasibility on the supplied candidate grid.

    The zero-event comparison is calculated with all labels resolved. The
    optimum cannot guarantee zero events, valid labels, future risk or
    feasible real-world workload. Missingness sensitivity is reported for
    the chosen allocation; it is not optimized away.
    """
    spec = audit.verify_plan(base_plan, expected_base)
    strata, choices = _grid(spec, grid)
    keys = sorted(strata)
    alpha = Fraction(spec["alpha_basis_points"], 10_000)
    adjusted = alpha / len(keys)
    ceiling = Fraction(spec["ceiling_basis_points"], 10_000)
    total = len(spec["frame"])
    target = (ceiling * total).numerator // (ceiling * total).denominator
    options = [_options(strata[key], choices[key], adjusted) for key in keys]
    minimum_achievable_upper = sum(min(
        row["upper_events_if_zero"] for row in group) for group in options)
    selected, transitions = _select(options, target)
    result = None
    if selected is not None:
        upper, (cost, n, allocation) = selected
        rows = []
        one_unknown_upper = upper
        for key, group, size in zip(keys, options, allocation):
            chosen = next(row for row in group if row["sample_size"] == size)
            after_unknown = finite.upper_event_count(
                len(strata[key]), size, 1, adjusted)
            one_unknown_upper = max(one_unknown_upper,
                                    upper - chosen["upper_events_if_zero"] +
                                    after_unknown)
            rows.append({"stratum_id": key, "population": len(strata[key]),
                         **chosen, "upper_events_if_one_unknown": after_unknown})
        result = {
            "sampled": n,
            "expected_primary_review_seconds": cost,
            "upper_events_if_zero": upper,
            "upper_rate_if_zero": Fraction(upper, total),
            "worst_upper_rate_if_one_sample_label_unknown":
                Fraction(one_unknown_upper, total),
            "strata": rows,
        }
    return audit._seal(SCHEMA, audit._fraction({
        "base_plan_sha256": expected_base,
        "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"],
        "population": total,
        "alpha": alpha,
        "per_stratum_alpha": adjusted,
        "prespecified_ceiling": ceiling,
        "maximum_compatible_event_count_for_ceiling": target,
        "minimum_zero_event_upper_rate_in_grid":
            Fraction(minimum_achievable_upper, total),
        "grid": [{"stratum_id": key, "population": len(strata[key]),
                  "options": group} for key, group in zip(keys, options)],
        "feasible_in_supplied_grid": result is not None,
        "minimum_expected_cost_feasible_allocation": result,
        "search_transitions": transitions,
        "objective": "minimum_expected_primary_review_seconds",
        "assumptions": [
            "every sampled reference resolved as non-event in planning scenario",
            "simple random sampling without replacement in each fixed stratum",
            "accurate clinical reference and complete eligible frame",
            "review cost expected from frozen estimated durations",
            "no discovery, adjudication, operational overhead or clinical claim",
        ],
        "zero_event_scenario_only": True,
        "global_minimum_outside_supplied_grid_claimed": False,
        "decision_grade": False,
    }))


def verify(base_plan, expected_base, grid, report, expected):
    audit._open(report, SCHEMA, expected)
    rebuilt = plan(base_plan, expected_base, grid)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "allocation report does not replay")
    return True
