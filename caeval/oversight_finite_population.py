"""Exact finite-population research bounds for protected probability audits.

This is not a binomial model or an estimate of future patient risk. The
calculation assumes simple random sampling without replacement from a fixed
finite stratum, and correct binary reference labels. Unknown sampled labels
can be conservatively treated as events by the caller.
"""
from fractions import Fraction
from math import comb

MAX_POPULATION = 10_000


class FinitePopulationError(ValueError):
    """Invalid finite-population inputs."""


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise FinitePopulationError("invalid finite-population count")
    return value


def _parameters(population, sample, events, observed):
    population = _integer(population, 1, MAX_POPULATION)
    sample = _integer(sample, 1, population)
    events = _integer(events, 0, population)
    observed = _integer(observed, -1, sample)
    return population, sample, events, observed


def hypergeometric_lower_count(population, sample, events, observed):
    """Return integers (favorable samples, all samples), without rounding.

    For a fixed population containing K events, every unordered size-n
    subset is equiprobable. The count of subsets with j events is
    C(K,j) C(N-K,n-j). The adjacent-term recurrence avoids recomputing
    binomial coefficients inside the summation.
    """
    N, n, K, k = _parameters(population, sample, events, observed)
    denominator = comb(N, n)
    lower = max(0, n - (N - K))
    upper = min(n, K)
    if k < lower:
        return 0, denominator
    if k >= upper:
        return denominator, denominator
    term = comb(K, lower) * comb(N - K, n - lower)
    numerator = term
    for j in range(lower, k):
        a = (K - j) * (n - j)
        b = (j + 1) * (N - K - n + j + 1)
        term, remainder = divmod(term * a, b)
        if remainder:
            raise ArithmeticError("nonintegral hypergeometric recurrence")
        numerator += term
    if not 0 <= numerator <= denominator:
        raise ArithmeticError("invalid hypergeometric count")
    return numerator, denominator


def hypergeometric_cdf(population, sample, events, observed):
    """Exact lower-tail probability as a rational number."""
    return Fraction(*hypergeometric_lower_count(
        population, sample, events, observed))


def _alpha(alpha):
    if not isinstance(alpha, Fraction) or not 0 < alpha < 1:
        raise FinitePopulationError("alpha must be an interior Fraction")
    return alpha


def upper_event_count(population, sample, observed, alpha):
    """Invert the one-sided exact test to bound finite-population event count.

    Retain candidate K precisely when P_K(X <= observed) > alpha.
    The lower-tail probability is nonincreasing in K: couple populations by
    changing one non-event into an event and use the same sampled subset.
    The inverted confidence set has coverage at least 1-alpha for each K.
    The returned integer is an upper confidence bound, not a certificate.
    """
    N, n, _, k = _parameters(population, sample, 0, observed)
    if k < 0:
        raise FinitePopulationError("negative observed count")
    alpha = _alpha(alpha)
    if n == N:
        return k
    if k == n:
        return N
    lo = k  # the observed events must exist; tail is one at K=k
    hi = N - n + k + 1  # impossible to observe so few events; excluded
    while hi - lo > 1:
        mid = (lo + hi) // 2
        num, den = hypergeometric_lower_count(N, n, mid, k)
        if num * alpha.denominator > den * alpha.numerator:
            lo = mid
        else:
            hi = mid
    return lo


def summarize_strata(strata, alpha):
    """Bonferroni upper bound for total events across fixed strata.

    Each row is (population, sampled, known events, unknown sampled labels).
    Treat every unknown as an event for the worst-case bound, and every
    unknown as a non-event for the optimistic sensitivity analysis. The
    latter is not a valid bound when unknown labels might be events.
    No assumption of independence between stratum confidence events is used.
    """
    alpha = _alpha(alpha)
    if not isinstance(strata, (list, tuple)) or not 1 <= len(strata) <= 50:
        raise FinitePopulationError("invalid stratum count")
    adjusted = alpha / len(strata)
    rows = []
    total = 0
    known_total = 0
    missing_total = 0
    sampled_total = 0
    estimate_low = Fraction(0)
    estimate_high = Fraction(0)
    upper_optimistic = 0
    upper_conservative = 0
    for row in strata:
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            raise FinitePopulationError("invalid stratum summary")
        N, n, k, missing = row
        N, n, _, k = _parameters(N, n, 0, k)
        if k < 0:
            raise FinitePopulationError("negative observed count")
        missing = _integer(missing, 0, n - k)
        total += N
        if total > MAX_POPULATION:
            raise FinitePopulationError("combined population exceeds limit")
        known_total += k
        missing_total += missing
        sampled_total += n
        lo = Fraction(N * k, n)
        hi = Fraction(N * (k + missing), n)
        estimate_low += lo
        estimate_high += hi
        optimistic = upper_event_count(N, n, k, adjusted)
        conservative = upper_event_count(N, n, k + missing, adjusted)
        upper_optimistic += optimistic
        upper_conservative += conservative
        rows.append({
            "population": N,
            "sampled": n,
            "known_events": k,
            "unknown": missing,
            "known_non_events": n - k - missing,
            "inclusion_probability": Fraction(n, N),
            "weighted_estimated_events_low": lo,
            "weighted_estimated_events_high": hi,
            "optimistic_upper_events": optimistic,
            "conservative_upper_events": conservative,
        })
    return {
        "strata": rows,
        "population": total,
        "sampled": sampled_total,
        "known_events": known_total,
        "unknown": missing_total,
        "alpha": alpha,
        "per_stratum_alpha": adjusted,
        "estimated_rate_low": estimate_low / total,
        "estimated_rate_high": estimate_high / total,
        "estimate_if_complete": (
            estimate_low / total if missing_total == 0 else None),
        "optimistic_upper_rate": Fraction(upper_optimistic, total),
        "conservative_upper_rate": Fraction(upper_conservative, total),
        "conservative_upper_events": upper_conservative,
        "deterministic_known_event_rate": Fraction(known_total, total),
        "deterministic_maximum_event_rate": Fraction(
            total - (sampled_total - known_total - missing_total), total),
    }
