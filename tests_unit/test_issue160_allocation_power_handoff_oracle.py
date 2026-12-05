"""Independent allocation-grid and protected-audit handoff acceptance.

The frozen durations are fictional estimates and the labels are synthetic.
The planner is tested against complete Cartesian enumeration and actual
public audit receipts, not an alternative production optimization engine.
No selection based on observed labels, clinical or deployment decision.
"""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from itertools import combinations, product
from math import comb
import random

import pytest

from caeval import oversight_allocation as allocation
from caeval import oversight_audit as audit
from caeval import oversight_stratified_power as power
from tests_unit.test_issue160_reference_error_enumeration import (
    ALPHAS, CEILINGS, SCALE, digest, exact_upper, frac, freeze_frame,
    review_rows, selection,
)


def grid_for(plan, choices):
    return [{"stratum_id": s["stratum_id"], "sample_sizes": list(sizes)}
            for s, sizes in zip(plan["payload"]["strata"], choices)]


def durations(plan):
    result = {}
    for unit in plan["payload"]["frame"]:
        result.setdefault(unit["stratum_id"], []).append(unit["estimated_review_seconds"])
    return result


def option(N, n, seconds, alpha):
    return {
        "sample_size": n, "upper_events_if_zero": exact_upper(N, n, 0, alpha),
        "expected_primary_review_seconds": n * Fraction(2 * sum(seconds), N),
    }


def rational_json(value):
    if isinstance(value, Fraction):
        return {"numerator": value.numerator, "denominator": value.denominator}
    if isinstance(value, dict):
        return {k: rational_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rational_json(v) for v in value]
    return value


def grid_oracle(plan, grid):
    spec = plan["payload"]
    duration = durations(plan)
    by_key = {r["stratum_id"]: sorted(r["sample_sizes"]) for r in grid}
    keys = sorted(duration)
    population = len(spec["frame"])
    alpha = Fraction(spec["alpha_basis_points"], SCALE)
    a = alpha / len(keys)
    ceiling = Fraction(spec["ceiling_basis_points"], SCALE)
    target = int(ceiling * population)
    groups = [[option(len(duration[k]), n, duration[k], a) for n in by_key[k]]
              for k in keys]
    alternatives = list(product(*groups))
    best_possible = min(sum(r["upper_events_if_zero"] for r in rows) for rows in alternatives)

    def objective(rows):
        return (sum(r["expected_primary_review_seconds"] for r in rows),
                sum(r["sample_size"] for r in rows),
                sum(r["upper_events_if_zero"] for r in rows),
                tuple(r["sample_size"] for r in rows))

    admissible = [rows for rows in alternatives if objective(rows)[2] <= target]
    result = None
    if admissible:
        chosen = min(admissible, key=objective)
        cost, count, upper, sizes = objective(chosen)
        rows = []
        stressed = []
        for key, row, n in zip(keys, chosen, sizes):
            N = len(duration[key])
            unknown_upper = exact_upper(N, n, 1, a)
            rows.append({"stratum_id": key, "population": N, **row,
                         "upper_events_if_one_unknown": unknown_upper})
            stressed.append(upper - row["upper_events_if_zero"] + unknown_upper)
        result = {
            "sampled": count, "expected_primary_review_seconds": cost,
            "upper_events_if_zero": upper, "upper_rate_if_zero": Fraction(upper, population),
            "worst_upper_rate_if_one_sample_label_unknown": Fraction(max(stressed), population),
            "strata": rows,
        }
    return {
        "base_plan_sha256": plan["sha256"], "scope_sha256": spec["scope_sha256"],
        "endpoint_id": spec["endpoint_id"], "population": population,
        "alpha": alpha, "per_stratum_alpha": a, "prespecified_ceiling": ceiling,
        "maximum_compatible_event_count_for_ceiling": target,
        "minimum_zero_event_upper_rate_in_grid": Fraction(best_possible, population),
        "grid": [{"stratum_id": k, "population": len(duration[k]), "options": rows}
                 for k, rows in zip(keys, groups)],
        "feasible_in_supplied_grid": bool(admissible),
        "minimum_expected_cost_feasible_allocation": result,
    }


def check_grid(plan, grid):
    result = allocation.plan(plan, plan["sha256"], grid)
    p = result["payload"]
    for key, value in rational_json(grid_oracle(plan, grid)).items():
        assert p[key] == value, key
    assert p["objective"] == "minimum_expected_primary_review_seconds"
    assert p["zero_event_scenario_only"] is True
    assert p["global_minimum_outside_supplied_grid_claimed"] is False
    assert p["decision_grade"] is False
    assert 0 < p["search_transitions"] <= allocation.MAX_TRANSITIONS
    assert allocation.verify(plan, plan["sha256"], grid, result, result["sha256"])
    reverse = [dict(row, sample_sizes=list(reversed(row["sample_sizes"]))) for row in reversed(grid)]
    assert allocation.plan(plan, plan["sha256"], reverse) == result
    return result


def decode_probability(value):
    p = Fraction(int(value["numerator_hex"], 16), int(value["denominator_hex"], 16))
    assert 0 <= p <= 1
    assert value["approximate_probability"] == float(p)
    assert value["numerator_hex"] == format(p.numerator, "x")
    assert value["denominator_hex"] == format(p.denominator, "x")
    return p


def full_power_oracle(design, scenario, alpha, ceiling):
    """Enumerate every actual stratum sample and every missing-label subset.

    For each sample the worst missingness result is computed by examining
    all ways to hide up to the allowed number of observed labels.
    The confidence count itself is independently inverted.
    """
    strata = sorted(design, key=lambda x: x["stratum_id"])
    config = {r["stratum_id"]: r for r in scenario["strata"]}
    a = alpha / len(strata)
    N = sum(r["population"] for r in strata)
    target = int(ceiling * N)
    outcomes = []
    summaries = []
    for row in strata:
        key, pop, n = row["stratum_id"], row["population"], row["sample_size"]
        K, missing = config[key]["true_events"], config[key]["maximum_unknown_labels"]
        clean, stressed = [], []
        for subset in combinations(range(pop), n):
            labels = [i < K for i in subset]
            observed = sum(labels)
            clean.append(exact_upper(pop, n, observed, a))
            possible = []
            for size in range(missing + 1):
                for masked in combinations(range(n), size):
                    hidden = set(masked)
                    conservative = sum(y or i in hidden for i, y in enumerate(labels))
                    possible.append(exact_upper(pop, n, conservative, a))
            stressed.append(max(possible))
        assert len(clean) == len(stressed) == comb(pop, n)
        outcomes.append(list(zip(clean, stressed)))
        summaries.append({
            **row, "true_events": K, "maximum_unknown_labels": missing,
            "clean_upper_count_range": [min(clean), max(clean)],
            "stressed_upper_count_range": [min(stressed), max(stressed)],
        })
    samples = list(product(*outcomes))
    clean_p = Fraction(sum(sum(x[0] for x in sample) <= target for sample in samples), len(samples))
    stressed_p = Fraction(sum(sum(x[1] for x in sample) <= target for sample in samples), len(samples))
    true_events = sum(r["true_events"] for r in scenario["strata"])
    return summaries, true_events, clean_p, stressed_p


def check_power(design, scenarios, alpha, ceiling):
    report = power.evaluate(design, scenarios, alpha, ceiling)
    N = sum(r["population"] for r in design)
    assert report["population"] == N
    assert report["sampled_units"] == sum(r["sample_size"] for r in design)
    assert frac(report["alpha"]) == alpha
    assert frac(report["per_stratum_alpha"]) == alpha / len(design)
    assert frac(report["prespecified_finite_frame_ceiling"]) == ceiling
    assert report["maximum_compatible_count_for_ceiling"] == int(N * ceiling)
    assert report["exact_for_supplied_scenarios_only"]
    assert report["clinical_validation"] is False
    assert report["decision_grade"] is False
    assert report["deployment_authorized"] is False
    for scenario, row in zip(sorted(scenarios, key=lambda r: r["scenario_id"]), report["scenarios"]):
        summary, actual, clean, stress = full_power_oracle(design, scenario, alpha, ceiling)
        assert row["scenario_id"] == scenario["scenario_id"]
        assert row["strata"] == summary
        assert row["true_events"] == actual
        assert frac(row["true_finite_frame_rate"]) == Fraction(actual, N)
        assert decode_probability(row["clean_acceptance_probability"]) == clean
        assert decode_probability(row["worst_case_missing_acceptance_probability"]) == stress
        assert stress <= clean
        exceeds = actual > int(ceiling * N)
        assert row["true_count_exceeds_ceiling"] is exceeds
        assert row["clean_probability_is_false_favorable_comparison"] is exceeds
        if exceeds:
            assert clean <= alpha
        assert row["decision_grade"] is False
    assert report["support_terms"] > 0
    assert report["convolution_transitions"] > 0
    rev = [dict(s, strata=list(reversed(s["strata"]))) for s in reversed(scenarios)]
    assert power.evaluate(list(reversed(design)), rev, alpha, ceiling) == report
    return report


def design_from_allocation(report):
    rows = report["payload"]["minimum_expected_cost_feasible_allocation"]["strata"]
    return [{k: row[k] for k in ("stratum_id", "population", "sample_size")} for row in rows]


def power_scenario(name, design, counts, missing):
    return {"scenario_id": name, "strata": [
        {"stratum_id": r["stratum_id"], "true_events": k,
         "maximum_unknown_labels": m}
        for r, k, m in zip(design, counts, missing)]}


def refreeze_selected(plan, report):
    """Exercise existing native plan and draw APIs with selected grid sizes.

    This is a new synthetic plan before any labels exist, never a rewrite
    of the original evidence. Discovery is explicitly excluded because
    the allocation planner has not budgeted it.
    """
    p = deepcopy(plan["payload"])
    design = design_from_allocation(report)
    seed = digest(p["study_id"] + ":fresh-selection-seed")
    p.update(study_id=p["study_id"] + "-selected",
             seed_commitment=audit.seed_commitment(seed), discovery_budget=0,
             strata=[{k: row[k] for k in ("stratum_id", "sample_size")} for row in design])
    frozen = audit.freeze(p)
    draw = audit.draw(frozen, frozen["sha256"], seed)
    assert frozen["sha256"] != plan["sha256"]
    assert frozen["payload"]["frame"] == plan["payload"]["frame"]
    assert frozen["payload"]["scope_sha256"] == plan["payload"]["scope_sha256"]
    return frozen, draw


def exercise_native_selected(plan, report):
    config = report["payload"]["minimum_expected_cost_feasible_allocation"]
    if config is None:
        return
    selected, draw = refreeze_selected(plan, report)
    args = (selected, selected["sha256"], draw, draw["sha256"])
    prob, disc = selection(draw)
    assert not disc
    assert len(prob) == config["sampled"]
    labels = dict.fromkeys(prob, "non_event")
    original = audit.analyze(*args, review_rows(selected, draw, labels))
    p = original["payload"]
    assert p["audit"]["unknown"] == p["audit"]["events"] == 0
    assert p["finite_frame_inference"]["conservative_upper_events"] == config["upper_events_if_zero"]
    assert p["finite_frame_inference"]["conservative_upper_rate"] == config["upper_rate_if_zero"]
    assert p["arithmetic_ceiling_comparison"] == "upper_bound_at_or_below_ceiling"
    assert p["workload"]["selected_units"] == config["sampled"]
    frame = {r["unit_id"]: r["estimated_review_seconds"] for r in plan["payload"]["frame"]}
    assert p["workload"]["planned_primary_review_seconds"] == 2 * sum(frame[u] for u in prob)
    # The estimate is an expectation, not the realized sum; both remain visible.
    assert p["workload"]["adjudication_and_overhead_not_prebudgeted"]
    for flag in ("clinical_validation", "decision_grade", "deployment_authorized"):
        assert not p[flag]
    stressed = []
    for unit in sorted(prob):
        unknown = dict(labels, **{unit: "indeterminate"})
        reviews = review_rows(selected, draw, unknown)
        value = audit.analyze(*args, reviews)
        q = value["payload"]
        assert q["audit"]["unknown"] == 1
        assert q["finite_frame_inference"]["sampled"] == len(prob)
        assert audit.verify_report(*args, reviews, value, value["sha256"])
        stressed.append(frac(q["finite_frame_inference"]["conservative_upper_rate"]))
    assert max(stressed) == frac(config["worst_upper_rate_if_one_sample_label_unknown"])
    with pytest.raises(audit.AuditError):
        audit.analyze(plan, plan["sha256"], draw, draw["sha256"], [])


def test_seeded_grid_optimization_and_native_handoff():
    rng = random.Random(1601902026)
    for i in range(90):
        sizes = tuple(rng.randint(1, 7) for _ in range(1 + i % 4))
        choices = [rng.sample(range(1, N + 1), rng.randint(1, N)) for N in sizes]
        plan, _ = freeze_frame("allocation-%03d" % i, sizes, (1,) * len(sizes),
                               alpha=rng.choice(ALPHAS), ceiling=rng.choice(CEILINGS))
        result = check_grid(plan, grid_for(plan, choices))
        exercise_native_selected(plan, result)


@pytest.mark.parametrize("ceiling", [0, 2500, 5000, 7500, SCALE])
def test_planning_power_and_protected_receipts_use_same_selected_design(ceiling):
    plan, _ = freeze_frame("allocation-power-%d" % ceiling, (3, 4), (1, 1),
                           alpha=2500, ceiling=ceiling)
    result = check_grid(plan, grid_for(plan, [(1, 2, 3), (1, 2, 3, 4)]))
    assert result["payload"]["feasible_in_supplied_grid"]
    exercise_native_selected(plan, result)
    design = design_from_allocation(result)
    scenarios = [power_scenario("clean-zero", design, [0, 0], [0, 0]),
                 power_scenario("missing-zero", design, [0, 0], [1, 1]),
                 power_scenario("one-event", design, [1, 0], [1, 0]),
                 power_scenario("all-events", design, [3, 4],
                                [r["sample_size"] for r in design])]
    power_report = check_power(design, scenarios, Fraction(1, 4), Fraction(ceiling, SCALE))
    rows = {r["scenario_id"]: r for r in power_report["scenarios"]}
    assert decode_probability(rows["clean-zero"]["clean_acceptance_probability"]) == 1
    if ceiling == 0:
        assert decode_probability(rows["missing-zero"]["worst_case_missing_acceptance_probability"]) == 0
    if ceiling == SCALE:
        assert all(decode_probability(r["worst_case_missing_acceptance_probability"]) == 1
                   for r in rows.values())


def test_independent_power_grid_all_missingness_caps_and_true_counts():
    # Preselected unequal partial/census combinations: no data-dependent
    # choice and no production finite-population code in the oracle.
    for sizes, sample in [((3,), (2,)), ((3, 4), (1, 3)), ((2, 3, 2), (1, 2, 2))]:
        design = [{"stratum_id": "s%d" % i, "population": N, "sample_size": n}
                  for i, (N, n) in enumerate(zip(sizes, sample))]
        for i, counts in enumerate(product(*(range(N + 1) for N in sizes))):
            missing = tuple((i + j) % (n + 1) for j, n in enumerate(sample))
            scenarios = [power_scenario("complete", design, counts, [0] * len(sizes)),
                         power_scenario("stressed", design, counts, missing),
                         power_scenario("all-hidden", design, counts, sample)]
            for target in (0, sum(sizes) // 2, sum(sizes)):
                report = check_power(design, scenarios, Fraction(1, 4), Fraction(target, sum(sizes)))
                r = {x["scenario_id"]: x for x in report["scenarios"]}
                assert len({decode_probability(x["clean_acceptance_probability"]) for x in r.values()}) == 1
                assert decode_probability(r["all-hidden"]["worst_case_missing_acceptance_probability"]) <= (
                    decode_probability(r["stressed"]["worst_case_missing_acceptance_probability"]) <=
                    decode_probability(r["complete"]["worst_case_missing_acceptance_probability"]))


@pytest.mark.parametrize("fault", ["omit", "unknown", "repeat", "empty", "zero", "bool", "too-big", "duplicate-size"])
def test_grid_roster_validation_and_bounded_search(fault):
    plan, _ = freeze_frame("bad-grid", (4, 5), (1, 1))
    grid = grid_for(plan, [(1, 2), (2, 3)])
    if fault == "omit":
        grid.pop()
    elif fault == "unknown":
        grid[0]["stratum_id"] = "other"
    elif fault == "repeat":
        grid[1]["stratum_id"] = grid[0]["stratum_id"]
    elif fault == "empty":
        grid[0]["sample_sizes"] = []
    elif fault == "zero":
        grid[0]["sample_sizes"] = [0]
    elif fault == "bool":
        grid[0]["sample_sizes"] = [True]
    elif fault == "too-big":
        grid[0]["sample_sizes"] = [5]
    else:
        grid[0]["sample_sizes"] = [2, 2]
    with pytest.raises(audit.AuditError):
        allocation.plan(plan, plan["sha256"], grid)


def test_infeasible_zero_event_grid_and_forged_authority():
    plan, _ = freeze_frame("infeasible-grid", (4, 5), (1, 1), ceiling=0)
    grid = grid_for(plan, [(1,), (1,)])
    result = check_grid(plan, grid)
    assert not result["payload"]["feasible_in_supplied_grid"]
    assert result["payload"]["minimum_expected_cost_feasible_allocation"] is None
    assert frac(result["payload"]["minimum_zero_event_upper_rate_in_grid"]) > 0
    for key, value in (("decision_grade", True), ("feasible_in_supplied_grid", True),
                       ("global_minimum_outside_supplied_grid_claimed", True)):
        fake = audit._seal(allocation.SCHEMA, dict(result["payload"], **{key: value}))
        with pytest.raises(audit.AuditError):
            allocation.verify(plan, plan["sha256"], grid, fake, fake["sha256"])
    with pytest.raises(audit.AuditError):
        allocation.verify(plan, plan["sha256"], grid, result, "f" * 64)


def test_search_limit_raises_instead_of_returning_partial_optimum(monkeypatch):
    plan, _ = freeze_frame("grid-budget", (4, 5), (1, 1), ceiling=SCALE)
    grid = grid_for(plan, [(1, 2, 3, 4), (1, 2, 3, 4, 5)])
    monkeypatch.setattr(allocation, "MAX_TRANSITIONS", 1)
    with pytest.raises(audit.AuditError, match="bounded search"):
        allocation.plan(plan, plan["sha256"], grid)
