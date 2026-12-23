"""Cross-module matched cohort calibration and decision curve oracle.

Synthetic finite completions, not estimates of clinical risk or utility.
Check complete public reports from both production modules rather than
their private helpers. All comparisons retain the same eligible cohort,
shared missing reference labels, and explicit unavailable predictions.
"""
from collections import Counter
from fractions import Fraction
from itertools import product
import random

import pytest

from caeval import risk_probability as risk
from caeval import clinical_decision_curve as curve


S = 10000
THRESHOLDS = (1, 2000, 5000, 8000, 9999)
EDGES = (0, 1, 2000, 5000, 8000, 9999, S)
POLICIES = ("baseline", "candidate", "act_all", "act_none")
VALUES = (0, 1, 1999, 2000, 4999, 5000, 7999, 8000, 9998, 9999, S, None)


def fraction(k, n):
    return float(Fraction(k, n)) if n else None


def interval(values):
    values = list(values)
    return [float(min(values)), float(max(values))] if values else [None, None]


def plans(n):
    spec = {
        "endpoint": "synthetic-event", "horizon": "day30",
        "baseline_version": "baseline-v1", "candidate_version": "candidate-v2",
        "unit_ids": ["unit-%02d" % i for i in range(n)],
    }
    return (
        risk.freeze(dict(spec, bin_edges_bp=list(EDGES))),
        curve.freeze(dict(spec, action="synthetic-action", thresholds_bp=list(THRESHOLDS))),
    )


def docs(cohort):
    # A None row is missing entirely; a tuple of null fields is a
    # submitted but unresolved row. Both remain in the denominator.
    return [{"unit_id": "unit-%02d" % i, "label": row[0],
             "baseline_bp": row[1], "candidate_bp": row[2]}
            for i, row in enumerate(cohort) if row is not None]


def normalized(cohort):
    return [row if row is not None else (None, None, None) for row in cohort]


def possible(x, *, label=False):
    if x is not None:
        return (x,)
    return (False, True) if label else (0, S)


def completions(cohort):
    # Endpoints suffice for sharp Brier extremes and every possible
    # action at interior thresholds. Labels are shared across both
    # arms, not separately imputed to favor either candidate.
    choices = [tuple(product(possible(y, label=True), possible(b), possible(c)))
               for y, b, c in normalized(cohort)]
    return list(product(*choices))


def loss(y, p):
    return Fraction(p - S * int(y), S) ** 2


def mean(values):
    values = list(values)
    return sum(values, Fraction(0)) / len(values) if values else None


def observed(cohort, pos):
    return [(row[0], row[pos]) for row in normalized(cohort)
            if row[0] is not None and row[pos] is not None]


def calibration(cohort, pos):
    # Direct scan of each frozen bin, rather than bisecting the edges.
    results = []
    data = normalized(cohort)
    for i, (left, right) in enumerate(zip(EDGES, EDGES[1:])):
        last = i == len(EDGES) - 2
        scores = [(row[0], row[pos]) for row in data
                  if row[pos] is not None and left <= row[pos]
                  and (row[pos] < right or last and row[pos] == right)]
        known = [label for label, _ in scores if label is not None]
        events = sum(y is True for y in known)
        n = len(scores)
        results.append({
            "lower_bp": left, "upper_bp": right, "upper_inclusive": last,
            "n_scored": n, "n_reference_known": len(known),
            "mean_probability": fraction(sum(p for _, p in scores), n * S),
            "observed_event_rate": fraction(events, len(known)),
            "event_rate_bounds_given_scores": [
                fraction(events, n), fraction(events + n - len(known), n)],
        })
    return results


def verify_risk(report, cohort, worlds):
    N = len(cohort)
    data = normalized(cohort)
    assert report["n_planned"] == N
    assert report["n_outcome_rows"] == sum(row is not None for row in cohort)
    assert report["n_reference_known"] == sum(row[0] is not None for row in data)
    assert not report["decision_grade"] and not report["publication_safe"]
    for pos, name in ((1, "baseline"), (2, "candidate")):
        arm = report[name]
        rows = observed(cohort, pos)
        point = mean(loss(y, p) for y, p in rows)
        assert arm["complete_case_brier"] == (None if point is None else float(point))
        assert arm["n_complete"] == len(rows)
        assert arm["n_scored"] == sum(r[pos] is not None for r in data)
        values = [mean(loss(row[0], row[pos]) for row in w) for w in worlds]
        assert arm["cohort_brier_bounds"] == interval(values)
        bins = calibration(cohort, pos)
        assert arm["calibration_bins"] == bins
        assert sum(b["n_scored"] for b in bins) == arm["n_scored"]
        assert sum(b["n_reference_known"] for b in bins) == arm["n_complete"]
    pairs = [(y, b, c) for y, b, c in data if None not in (y, b, c)]
    delta = mean(loss(y, c) - loss(y, b) for y, b, c in pairs)
    p = report["paired"]
    assert p["n_complete"] == len(pairs)
    assert p["complete_case_brier_delta"] == (None if delta is None else float(delta))
    assert p["cohort_brier_delta_bounds"] == interval(
        mean(loss(y, c) - loss(y, b) for y, b, c in w) for w in worlds)


def acts(row, t):
    _, b, c = row
    return (None if b is None else int(b >= t),
            None if c is None else int(c >= t), 1, 0)


def utility(label, action, threshold):
    weight = Fraction(threshold, S - threshold)
    return action * (1 if label else -weight)


def confusion(rows):
    c = Counter((int(y), a) for y, a in rows if y is not None and a is not None)
    return dict(tp=c[1, 1], fp=c[0, 1], tn=c[0, 0], fn=c[1, 0])


def verify_curve(report, cohort, worlds):
    data = normalized(cohort)
    N = len(data)
    assert report["n_planned"] == N
    assert report["n_outcome_rows"] == sum(r is not None for r in cohort)
    assert report["n_reference_known"] == sum(row[0] is not None for row in data)
    assert not report["decision_grade"] and not report["publication_safe"]
    assert [row["threshold_bp"] for row in report["thresholds"]] == list(THRESHOLDS)
    for threshold in report["thresholds"]:
        t = threshold["threshold_bp"]
        assert threshold["false_positive_weight"] == float(Fraction(t, S - t))
        assert set(threshold["policies"]) == set(POLICIES)
        assert set(threshold["candidate_minus"]) == {"baseline", "act_all", "act_none"}
        known = list(zip((row[0] for row in data), (acts(row, t) for row in data)))
        # Enumerate confusion and benefit directly over entire complete
        # worlds. A ratio without a possible positive denominator is
        # undefined, not silently zero.
        all_worlds = []
        for w in worlds:
            matrices = [[] for _ in POLICIES]
            for row in w:
                for i, a in enumerate(acts(row, t)):
                    matrices[i].append((row[0], a))
            all_worlds.append(matrices)
        benefit = [[] for _ in POLICIES]
        for i, policy in enumerate(POLICIES):
            observed_rows = [(y, a[i]) for y, a in known]
            complete = [(y, a) for y, a in observed_rows if y is not None and a is not None]
            point = mean(utility(y, a, t) for y, a in complete)
            c = confusion(observed_rows)
            sensitivity, specificity = [], []
            for matrices in all_worlds:
                rows = matrices[i]
                pos = [a for y, a in rows if y]
                neg = [a for y, a in rows if not y]
                if pos:
                    sensitivity.append(Fraction(sum(pos), len(pos)))
                if neg:
                    specificity.append(Fraction(sum(1 - a for a in neg), len(neg)))
                benefit[i].append(mean(utility(y, a, t) for y, a in rows))
            expected = {
                "n_complete": len(complete),
                "n_action_known": sum(a is not None for _, a in observed_rows),
                "complete_confusion": c,
                "complete_sensitivity": fraction(c["tp"], c["tp"] + c["fn"]),
                "complete_specificity": fraction(c["tn"], c["tn"] + c["fp"]),
                "cohort_sensitivity_bounds_conditional": interval(sensitivity),
                "cohort_specificity_bounds_conditional": interval(specificity),
                "complete_case_net_benefit": None if point is None else float(point),
                "cohort_net_benefit_bounds": interval(benefit[i]),
            }
            assert threshold["policies"][policy] == expected, (policy, t, cohort)
        for i in (0, 2, 3):
            vals = [c - b for c, b in zip(benefit[1], benefit[i])]
            actual = threshold["candidate_minus"][POLICIES[i]]
            observed_delta = [utility(y, a[1], t) - utility(y, a[i], t)
                              for y, a in known
                              if y is not None and a[1] is not None and a[i] is not None]
            point = mean(observed_delta)
            assert actual == {
                "n_complete": len(observed_delta),
                "complete_case_delta": None if point is None else float(point),
                "cohort_delta_bounds": interval(vals),
            }, (POLICIES[i], t, cohort)


def verify(cohort):
    p, q = plans(len(cohort))
    rows = docs(cohort)
    worlds = completions(cohort)
    r = risk.analyze(p, p["plan_sha256"], rows)
    c = curve.analyze(q, q["plan_sha256"], rows)
    verify_risk(r, cohort, worlds)
    verify_curve(c, cohort, worlds)
    assert r == risk.analyze(p, p["plan_sha256"], list(reversed(rows)))
    assert c == curve.analyze(q, q["plan_sha256"], list(reversed(rows)))
    return r, c


@pytest.mark.parametrize("cohort", [
    [None],
    [(None, None, None)],
    [(False, 0, S), (True, S, 0)],
    [(None, 2000, 2000), (None, 5000, 5000), (None, 9999, 9999)],
    [(False, None, S), (True, 5000, None), None],
    [(None, 2000, 1999), (None, 5000, 4999), (None, 9999, 9998)],
    [(False, 0, 0), (False, 5000, 0), (False, 9999, S)],
    [(True, 0, 1), (True, 2000, 5000), (True, S, 9999)],
])
def test_shared_frozen_cohort_explicit_edge_cases(cohort):
    verify(cohort)


def test_seeded_small_cohort_full_completion_oracle():
    rng = random.Random(160189)
    for case in range(120):
        n = 1 + case % 4
        cohort = [None if rng.random() < 0.12 else
                  (rng.choice((False, True, None)),
                   rng.choice(VALUES), rng.choice(VALUES))
                  for _ in range(n)]
        verify(cohort)


def test_paired_contrast_respects_identical_actions_but_not_identical_calibration():
    cohort = [(None, 2000, 3000), (None, 5000, 6000), (None, 8000, 9000)]
    r, c = verify(cohort)
    assert r["paired"]["cohort_brier_delta_bounds"][0] < 0
    assert r["paired"]["cohort_brier_delta_bounds"][1] > 0
    for t in c["thresholds"]:
        assert t["candidate_minus"]["baseline"]["cohort_delta_bounds"] == [0, 0]
    # Identical thresholded actions need not mean identical probability
    # calibration, or agreement with an unknown actual clinical outcome.
    assert r["paired"]["n_complete"] == 0


def test_different_plans_cannot_reuse_same_digest_despite_shared_cohort():
    p, q = plans(3)
    rows = docs([(True, 0, S), (False, S, 0), None])
    with pytest.raises(risk.RiskError):
        risk.analyze(p, q["plan_sha256"], rows)
    with pytest.raises(curve.CurveError):
        curve.analyze(q, p["plan_sha256"], rows)
    for plan, analyze, error in ((p, risk.analyze, risk.RiskError),
                                 (q, curve.analyze, curve.CurveError)):
        with pytest.raises(error):
            analyze(plan, plan["plan_sha256"], rows + [rows[0]])
        with pytest.raises(error):
            analyze(plan, plan["plan_sha256"], rows + [
                {"unit_id": "outside", "label": True, "baseline_bp": 0, "candidate_bp": S}])
