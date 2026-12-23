"""Exhaustive exact sampling reference tests for stratified design power."""
from fractions import Fraction
from itertools import combinations, product

import pytest

from caeval import oversight_finite_population as finite
from caeval import oversight_stratified_power as power


def decode(row):
    return Fraction(int(row["numerator_hex"], 16), int(row["denominator_hex"], 16))


def design(N, n, M, m):
    return [{"stratum_id": "a", "population": N, "sample_size": n},
            {"stratum_id": "b", "population": M, "sample_size": m}]


def scenario(K, L, u=0, v=0, name="fixed"):
    return {"scenario_id": name, "strata": [
        {"stratum_id": "a", "true_events": K, "maximum_unknown_labels": u},
        {"stratum_id": "b", "true_events": L, "maximum_unknown_labels": v}]}


def reference(N, n, M, m, K, L, u, v, alpha, target):
    a = [sum(i < K for i in subset) for subset in combinations(range(N), n)]
    b = [sum(i < L for i in subset) for subset in combinations(range(M), m)]
    good = 0
    stressed = 0
    for x, y in product(a, b):
        good += (finite.upper_event_count(N, n, x, alpha / 2) +
                 finite.upper_event_count(M, m, y, alpha / 2) <= target)
        stressed += (finite.upper_event_count(N, n, min(n, x + u), alpha / 2) +
                     finite.upper_event_count(M, m, min(m, y + v), alpha / 2) <= target)
    return Fraction(good, len(a) * len(b)), Fraction(stressed, len(a) * len(b))


@pytest.mark.parametrize("N,n,M,m", [(3, 2, 4, 2), (4, 3, 3, 3), (2, 1, 5, 4)])
def test_exact_power_matches_full_subset_enumeration(N, n, M, m):
    alpha = Fraction(1, 5)
    for K, L in product(range(N + 1), range(M + 1)):
        for target in range(N + M + 1):
            out = power.evaluate(design(N, n, M, m), [scenario(K, L, 1, 1)],
                                 alpha, Fraction(target, N + M))["scenarios"][0]
            clean, stressed = reference(N, n, M, m, K, L, 1, 1, alpha, target)
            assert decode(out["clean_acceptance_probability"]) == clean
            assert decode(out["worst_case_missing_acceptance_probability"]) == stressed
            assert stressed <= clean
            if K + L > target:
                assert clean <= alpha


def test_census_has_deterministic_count_and_missing_stress():
    out = power.evaluate(design(5, 5, 5, 5), [scenario(1, 1, 1, 0)],
                         Fraction(1, 20), Fraction(2, 10))["scenarios"][0]
    assert decode(out["clean_acceptance_probability"]) == 1
    assert decode(out["worst_case_missing_acceptance_probability"]) == 0
    assert out["true_count_exceeds_ceiling"] is False


def test_scenario_order_is_canonical_and_duplicate_rejected():
    a = scenario(1, 2, name="a")
    b = scenario(2, 3, name="b")
    d = design(5, 3, 6, 4)
    assert power.evaluate(d, [a, b], Fraction(1, 20), Fraction(1, 4)) == (
        power.evaluate(list(reversed(d)), [b, a], Fraction(1, 20), Fraction(1, 4)))
    with pytest.raises(power.PowerError):
        power.evaluate(d, [a, a], Fraction(1, 20), Fraction(1, 4))


@pytest.mark.parametrize("change", [
    lambda d: d[0].update(sample_size=0),
    lambda d: d[0].update(sample_size=True),
    lambda d: d[0].update(population=10001),
    lambda d: d[1].update(stratum_id="a"),
])
def test_invalid_design(change):
    d = design(5, 3, 6, 4)
    change(d)
    with pytest.raises(power.PowerError):
        power.evaluate(d, [scenario(1, 2)], Fraction(1, 20), Fraction(1, 4))


@pytest.mark.parametrize("change", [
    lambda s: s["strata"].pop(),
    lambda s: s["strata"][0].update(true_events=6),
    lambda s: s["strata"][0].update(maximum_unknown_labels=4),
    lambda s: s["strata"][1].update(stratum_id="a"),
])
def test_invalid_scenario(change):
    s = scenario(1, 2)
    change(s)
    with pytest.raises(power.PowerError):
        power.evaluate(design(5, 3, 6, 4), [s], Fraction(1, 20), Fraction(1, 4))


def test_bounded_calculation_fails_closed(monkeypatch):
    monkeypatch.setattr(power, "MAX_TRANSITIONS", 1)
    with pytest.raises(power.PowerError):
        power.evaluate(design(5, 3, 6, 4), [scenario(1, 2)],
                       Fraction(1, 20), Fraction(1, 4))


def test_large_exact_probability_is_lossless_and_json_compatible():
    out = power.evaluate(design(100, 40, 100, 40), [scenario(1, 2)],
                         Fraction(1, 20), Fraction(1, 10))
    import json
    row = json.loads(json.dumps(out))["scenarios"][0]
    p = decode(row["clean_acceptance_probability"])
    assert 0 <= p <= 1
    assert float(p) == row["clean_acceptance_probability"]["approximate_probability"]
    assert row["decision_grade"] is False
