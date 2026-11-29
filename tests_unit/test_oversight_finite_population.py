"""Exact reference calculations and exhaustive small-frame coverage."""
from fractions import Fraction
from itertools import combinations
from math import comb

import pytest

from caeval import oversight_finite_population as fp


@pytest.mark.parametrize("N", range(1, 10))
def test_exact_tail_against_subset_enumeration(N):
    for n in range(1, N + 1):
        subsets = list(combinations(range(N), n))
        for K in range(N + 1):
            outcomes = [sum(i < K for i in subset) for subset in subsets]
            for k in range(-1, n + 1):
                expected = Fraction(sum(x <= k for x in outcomes), len(subsets))
                assert fp.hypergeometric_cdf(N, n, K, k) == expected


@pytest.mark.parametrize("alpha", [Fraction(1, 20), Fraction(1, 10),
                                   Fraction(1, 4), Fraction(1, 2)])
def test_exact_inversion_and_coverage(alpha):
    for N in range(1, 15):
        for n in range(1, N + 1):
            for k in range(n + 1):
                accepted = [K for K in range(N + 1)
                            if fp.hypergeometric_cdf(N, n, K, k) > alpha]
                assert fp.upper_event_count(N, n, k, alpha) == max(accepted)
            for K in range(N + 1):
                # Compute noncoverage from the exact sampling distribution,
                # rather than simulation or another implementation of inversion.
                unfavorable = 0
                for k in range(max(0, n - N + K), min(n, K) + 1):
                    if fp.upper_event_count(N, n, k, alpha) < K:
                        unfavorable += comb(K, k) * comb(N - K, n - k)
                assert Fraction(unfavorable, comb(N, n)) <= alpha


def test_census_and_zero_events():
    assert fp.upper_event_count(100, 100, 3, Fraction(1, 20)) == 3
    assert fp.upper_event_count(100, 100, 0, Fraction(1, 20)) == 0
    assert fp.upper_event_count(100, 1, 0, Fraction(1, 20)) == 94
    assert fp.upper_event_count(100, 1, 1, Fraction(1, 20)) == 100
    assert fp.upper_event_count(100, 10, 0, Fraction(1, 20)) > 0


@pytest.mark.parametrize("population,sample,events,observed", [
    (True, 1, 0, 0), (0, 1, 0, 0), (10_001, 1, 0, 0),
    (10, 0, 0, 0), (10, 11, 0, 0), (10, 2, -1, 0),
    (10, 2, 11, 0), (10, 2, 1, 3), (10, 2, 1, -2),
    (10, 2.0, 1, 0),
])
def test_reject_invalid_counts(population, sample, events, observed):
    with pytest.raises(fp.FinitePopulationError):
        fp.hypergeometric_cdf(population, sample, events, observed)


@pytest.mark.parametrize("alpha", [0.05, Fraction(0), Fraction(1), True])
def test_reject_invalid_alpha(alpha):
    with pytest.raises(fp.FinitePopulationError):
        fp.upper_event_count(10, 3, 0, alpha)


def test_weighted_stratification_and_unknown_sensitivity():
    out = fp.summarize_strata([(100, 10, 2, 1), (10, 10, 1, 0)],
                              Fraction(1, 20))
    assert out["sampled"] == 20
    assert out["population"] == 110
    assert out["estimated_rate_low"] == Fraction(21, 110)
    assert out["estimated_rate_high"] == Fraction(31, 110)
    assert out["estimate_if_complete"] is None
    assert out["per_stratum_alpha"] == Fraction(1, 40)
    assert out["optimistic_upper_rate"] < out["conservative_upper_rate"]
    assert out["deterministic_known_event_rate"] == Fraction(3, 110)
    assert out["deterministic_maximum_event_rate"] == Fraction(94, 110)


def test_all_unknown_census_remains_unbounded():
    out = fp.summarize_strata([(20, 20, 0, 20)], Fraction(1, 20))
    assert out["conservative_upper_rate"] == 1
    assert out["optimistic_upper_rate"] == 0
    assert out["estimate_if_complete"] is None


def test_large_rare_event_bound_and_monotonicity():
    alpha = Fraction(1, 20)
    previous = -1
    for k in (0, 1, 2, 5, 10, 100):
        upper = fp.upper_event_count(10_000, 3_000, k, alpha)
        assert k <= upper <= 7_000 + k
        assert upper >= previous
        previous = upper


def test_stratum_limits_and_impossible_unknowns():
    for rows in ([], [(10, 4, 3, 2)], [(10_000, 1, 0, 0),
                  (1, 1, 0, 0)], [(1, 1, 0, 0)] * 51):
        with pytest.raises(fp.FinitePopulationError):
            fp.summarize_strata(rows, Fraction(1, 20))
