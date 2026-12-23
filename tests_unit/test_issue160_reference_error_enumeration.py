"""Independent protected-reference error sensitivity acceptance for #160.

Synthetic finite frames only. Exhaustively enumerate compatible binary
sample truths, exact hypergeometric tails and integer false-negative cap
allocations. No claim about actual clinician error, sampling independence,
clinical validity or deployment authority. The tests exercise sealed
public reports, not the production sensitivity or dynamic-program helpers.
"""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from itertools import combinations, product
from math import comb
import hashlib
import random

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_reference_sensitivity as reference

SCALE = 10000
LABELS = ("event", "non_event", "indeterminate")
ALPHAS = (1, 100, 500, 1000, 2500)
CEILINGS = (0, 1, 1000, 2500, 5000, 7500, 9999, SCALE)
FLAGS = ("unconditional_reference_accuracy_claim", "reference_error_rates_estimated",
         "clinical_validation", "decision_grade", "deployment_authorized")


def digest(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def interval(value):
    return tuple(map(frac, value))


def encode(value):
    if isinstance(value, Fraction):
        return {"numerator": value.numerator, "denominator": value.denominator}
    if isinstance(value, dict):
        return {k: encode(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [encode(v) for v in value]
    return value


def freeze_frame(name, sizes, samples, alpha=500, ceiling=1000, discovery=None):
    """Build opaque independently identified fictional units."""
    assert len(sizes) == len(samples) and all(1 <= n <= N for N, n in zip(sizes, samples))
    total_left = sum(sizes) - sum(samples)
    budget = min(3, total_left) if discovery is None else discovery
    seed = digest(name + ":seed")
    strata = []
    frame = []
    for i, (N, n) in enumerate(zip(sizes, samples)):
        group = "stratum-%02d" % i
        strata.append({"stratum_id": group, "sample_size": n})
        for j in range(N):
            unit = "unit-%02d-%02d" % (i, j)
            frame.append({"unit_id": unit, "stratum_id": group,
                          "source_sha256": digest(name + ":source:" + unit),
                          "priority": (i * 17 + j * 11) % 31,
                          "estimated_review_seconds": 30 + j})
    plan = audit.freeze({
        "study_id": name, "scope_sha256": digest(name + ":scope"),
        "endpoint_id": "synthetic-harm", "frame": list(reversed(frame)),
        "strata": list(reversed(strata)), "discovery_budget": budget,
        "seed_commitment": audit.seed_commitment(seed),
        "alpha_basis_points": alpha, "ceiling_basis_points": ceiling,
        "primary_reviewers": ["reviewer-b", "reviewer-a"],
        "adjudicator": "reviewer-c",
    })
    draw = audit.draw(plan, plan["sha256"], seed)
    return plan, draw


def selection(draw):
    p = draw["payload"]
    probability = set().union(*(set(row["unit_ids"]) for row in p["audit"]))
    discovery = set(p["discovery_unit_ids"])
    assert not probability & discovery
    return probability, discovery


def labels_for(draw, rng, mode):
    """Explicit intended reference outcome per selected independent unit."""
    prob, disc = selection(draw)
    result = {}
    for unit in sorted(prob | disc):
        if mode == "zero":
            result[unit] = "non_event"
        elif mode == "all":
            result[unit] = "event"
        elif mode == "unknown":
            result[unit] = "indeterminate"
        elif mode == "discovery":
            result[unit] = "event" if unit in disc else "non_event"
        elif mode == "mixed":
            result[unit] = rng.choice(LABELS)
        elif mode == "resolved":
            result[unit] = rng.choice(LABELS[:2])
        else:
            raise AssertionError("unknown synthetic mode")
    return result


def review_rows(plan, draw, labels):
    """Construct distinct valid primary/adjudication histories.

    Unknown labels deliberately come from several mechanisms. Resolved
    labels can be concordant primaries or resolved disagreements.
    No primary or adjudication row comes from real clinician data.
    """
    sources = {r["unit_id"]: r["source_sha256"] for r in plan["payload"]["frame"]}
    prob, disc = selection(draw)
    assert set(labels) == prob | disc
    rows = []
    for i, (unit, label) in enumerate(sorted(labels.items())):
        if label == "indeterminate":
            forms = (
                (),
                (("reviewer-a", "non_event"),),
                (("reviewer-a", "event"), ("reviewer-b", "non_event")),
                (("reviewer-a", "indeterminate"), ("reviewer-b", "indeterminate")),
                (("reviewer-a", "event"), ("reviewer-b", "indeterminate"),
                 ("reviewer-c", "indeterminate")),
            )
            reviewers = forms[i % len(forms)]
        elif i % 3 == 0:
            reviewers = (("reviewer-a", "event"), ("reviewer-b", "non_event"),
                         ("reviewer-c", label))
        elif i % 3 == 1:
            reviewers = (("reviewer-a", "indeterminate"), ("reviewer-b", label),
                         ("reviewer-c", label))
        else:
            reviewers = (("reviewer-a", label), ("reviewer-b", label))
        for reviewer, verdict in reviewers:
            rows.append({"reviewer_id": reviewer, "unit_id": unit,
                         "source_sha256": sources[unit], "draw_sha256": draw["sha256"],
                         "label": verdict, "duration_seconds": 21 + i})
    return rows


def hypergeom_tail(N, n, K, k):
    """Direct combinatorial counting, without production recurrence."""
    low, high = max(0, n - N + K), min(k, n, K)
    return Fraction(sum(comb(K, x) * comb(N - K, n - x)
                        for x in range(low, high + 1)), comb(N, n))


def exact_upper(N, n, k, alpha):
    """Enumerate the complete accepted finite confidence set."""
    return max(K for K in range(N + 1) if hypergeom_tail(N, n, K, k) > alpha)


def exact_lower(N, n, k, alpha):
    """Directly invert the complementary upper tail."""
    accepted = []
    for K in range(N + 1):
        # P_K(X >= k) = 1 - P_K(X <= k-1).
        if 1 - hypergeom_tail(N, n, K, k - 1) > alpha:
            accepted.append(K)
    return min(accepted)


def possible_true_counts(labels, fn, fp):
    """Enumerate each binary truth vector, not an algebraic cap formula."""
    counts = set()
    for truth in product((False, True), repeat=len(labels)):
        missed = sum(y and label == "non_event" for y, label in zip(truth, labels))
        false_flag = sum(not y and label == "event" for y, label in zip(truth, labels))
        if missed <= fn and false_flag <= fp:
            counts.add(sum(truth))
    assert counts
    return sorted(counts)


def cap_scenario(name, draw, caps):
    return {
        "scenario_id": name,
        "assumption_sha256": digest("hypothetical-reference-cap:" + name),
        "strata": [{"stratum_id": row["stratum_id"], "false_negative_cap": fn,
                    "false_positive_cap": fp}
                   for row, (fn, fp) in zip(draw["payload"]["audit"], caps)],
    }


def comparator(draw):
    return {
        "scenario_id": "zero_reference_error_assumption",
        "assumption_sha256": "0" * 64,
        "strata": [{"stratum_id": row["stratum_id"], "false_negative_cap": 0,
                    "false_positive_cap": 0} for row in draw["payload"]["audit"]],
    }


def scenario_oracle(plan, draw, labels, scenario):
    rows = draw["payload"]["audit"]
    alpha = Fraction(plan["payload"]["alpha_basis_points"], SCALE * 2 * len(rows))
    caps = {r["stratum_id"]: r for r in scenario["strata"]}
    cells = []
    for row in rows:
        key = row["stratum_id"]
        observed = [labels[u] for u in row["unit_ids"]]
        N, n = row["population"], row["sample_size"]
        cap = caps[key]
        fn, fp = cap["false_negative_cap"], cap["false_positive_cap"]
        truths = possible_true_counts(observed, fn, fp)
        # Union accepted sets over every admissible binary sample truth.
        # This checks both tails, including equality at the strict cutoff.
        lower = min(exact_lower(N, n, k, alpha) for k in truths)
        upper = max(exact_upper(N, n, k, alpha) for k in truths)
        counts = Counter(observed)
        cells.append({
            "stratum_id": key, "population": N, "sampled": n,
            "reference_events": counts["event"],
            "reference_non_events": counts["non_event"],
            "reference_unknown": counts["indeterminate"],
            "false_negative_cap": fn, "false_positive_cap": fp,
            "possible_true_sample_events": [min(truths), max(truths)],
            "finite_frame_true_event_count_range": [lower, upper],
            "logical_true_event_count_range": [min(truths), N - n + max(truths)],
        })
    total = sum(r["population"] for r in cells)
    bound = [sum(r["finite_frame_true_event_count_range"][i] for r in cells)
             for i in range(2)]
    logical = [sum(r["logical_true_event_count_range"][i] for r in cells)
               for i in range(2)]
    lo, hi = (Fraction(x, total) for x in logical)
    ceiling = Fraction(plan["payload"]["ceiling_basis_points"], SCALE)
    if lo > ceiling:
        status = "assumed_error_caps_imply_known_events_above_ceiling"
    elif Fraction(bound[1], total) <= ceiling:
        status = "assumption_dependent_upper_bound_at_or_below_ceiling"
    else:
        status = "insufficient_to_bound_at_ceiling_under_caps"
    return {
        "scenario_id": scenario["scenario_id"],
        "assumption_sha256": scenario["assumption_sha256"], "strata": cells,
        "true_event_count_range_under_caps": bound,
        "true_event_rate_range_under_caps": [Fraction(x, total) for x in bound],
        "logical_true_event_rate_range_under_caps": [lo, hi],
        "arithmetic_status": status, "error_caps_independently_established": False,
    }


def tipping_oracle(plan, draw, labels):
    """Search the Cartesian product of all permissible cap allocations.

    Unlike the production DP, this enumerates complete allocations.
    It selects the smallest budget that can cross the ceiling, then
    maximizes the upper count and uses lexicographic tie-breaking.
    """
    strata = draw["payload"]["audit"]
    alpha = Fraction(plan["payload"]["alpha_basis_points"], SCALE * len(strata))
    total = sum(row["population"] for row in strata)
    target = Fraction(plan["payload"]["ceiling_basis_points"] * total, SCALE)
    counters = [Counter(labels[u] for u in row["unit_ids"]) for row in strata]
    choices = [range(c["non_event"] + 1) for c in counters]
    outcomes = []
    for allocation in product(*choices):
        bounds = [exact_upper(row["population"], row["sample_size"],
                              c["event"] + c["indeterminate"] + x, alpha)
                  for row, c, x in zip(strata, counters, allocation)]
        outcomes.append((sum(allocation), sum(bounds), allocation))
    zero = next(upper for cost, upper, _ in outcomes if cost == 0)
    above = [o for o in outcomes if o[1] > target]
    witness = None
    if above:
        cost, count, caps = min(above, key=lambda x: (x[0], -x[1], x[2]))
        witness = {
            "minimum_total_false_negative_cap": cost,
            "witness_stratum_caps": [{"stratum_id": row["stratum_id"],
                                     "false_negative_cap": cap}
                                    for row, cap in zip(strata, caps)],
            "witness_upper_rate": Fraction(count, total),
        }
    # Count the declared DP grid transitions independently via feasible
    # aggregate budget sets, not by optimizing any outcome.
    prior_costs = {0}
    transitions = 0
    for options in choices:
        transitions += len(prior_costs) * len(options)
        prior_costs = {a + b for a in prior_costs for b in options}
    return Fraction(zero, total), sum(c["non_event"] for c in counters), witness, transitions


def verify_tipping(plan, draw, labels, reviews):
    result = reference.tipping_points(plan, plan["sha256"], draw, draw["sha256"], reviews)
    p = result["payload"]
    zero, max_error, witness, transitions = tipping_oracle(plan, draw, labels)
    assert p["base_plan_sha256"] == plan["sha256"]
    assert p["draw_sha256"] == draw["sha256"]
    assert p["scope_sha256"] == plan["payload"]["scope_sha256"]
    assert frac(p["zero_error_upper_rate"]) == zero
    assert p["possible_false_negative_errors"] == max_error
    assert p["tipping_witness"] == encode(witness)
    assert p["bounded_exact_grid_transitions"] == transitions
    assert p["post_hoc_assumption_sensitivity_only"] is True
    assert not p["decision_grade"] and not p["deployment_authorized"]
    assert result == reference.tipping_points(
        plan, plan["sha256"], draw, draw["sha256"], list(reversed(reviews)))
    return result


def verify_report(plan, draw, labels, scenarios):
    reviews = review_rows(plan, draw, labels)
    frozen = reference.freeze(plan, plan["sha256"], scenarios)
    args = (plan, plan["sha256"], draw, draw["sha256"], frozen, frozen["sha256"], reviews)
    result = reference.analyze(*args)
    p = result["payload"]
    expected = [scenario_oracle(plan, draw, labels, s)
                for s in sorted(scenarios, key=lambda x: x["scenario_id"])]
    zero = scenario_oracle(plan, draw, labels, comparator(draw))
    prob, disc = selection(draw)
    alpha = Fraction(plan["payload"]["alpha_basis_points"], SCALE)
    assert p["base_plan_sha256"] == plan["sha256"]
    assert p["draw_sha256"] == draw["sha256"]
    assert p["sensitivity_plan_sha256"] == frozen["sha256"]
    assert p["scope_sha256"] == plan["payload"]["scope_sha256"]
    assert p["endpoint_id"] == plan["payload"]["endpoint_id"]
    assert p["eligible_units"] == len(plan["payload"]["frame"])
    assert p["probability_units"] == len(prob)
    assert frac(p["alpha"]) == alpha
    assert frac(p["per_direction_stratum_alpha"]) == alpha / (2 * len(draw["payload"]["audit"]))
    assert frac(p["prespecified_ceiling"]) == Fraction(plan["payload"]["ceiling_basis_points"], SCALE)
    assert p["zero_error_comparator"] == encode(zero)
    assert p["scenarios"] == encode(expected)
    assert frac(p["worst_scenario_upper_rate"]) == max(
        row["true_event_rate_range_under_caps"][1] for row in expected)
    discovery = p["discovery_descriptive_reference_labels_only"]
    counts = Counter(labels[u] for u in disc)
    assert discovery["selected"] == len(disc)
    assert discovery["events"] == counts["event"]
    assert discovery["non_events"] == counts["non_event"]
    assert discovery["unknown"] == counts["indeterminate"]
    assert p["unknown_error_caps_can_invalidate_every_nontrivial_bound"] is True
    assert all(p[k] is False for k in FLAGS)
    assert reference.verify_report(*args, result, result["sha256"])
    assert result == reference.analyze(*args[:-1], list(reversed(reviews)))
    reverse = [dict(s, strata=list(reversed(s["strata"]))) for s in reversed(scenarios)]
    assert reference.freeze(plan, plan["sha256"], reverse) == frozen
    tipping = verify_tipping(plan, draw, labels, reviews)
    return args, result, tipping


def scenarios_for(draw, rng):
    n = [r["sample_size"] for r in draw["payload"]["audit"]]
    result = [
        cap_scenario("zero", draw, [(0, 0) for _ in n]),
        cap_scenario("full", draw, [(size, size) for size in n]),
        cap_scenario("missed-only", draw, [(size, 0) for size in n]),
        cap_scenario("false-positive-only", draw, [(0, size) for size in n]),
    ]
    for i in range(4):
        result.append(cap_scenario("mixed-%d" % i, draw,
                                   [(rng.randint(0, size), rng.randint(0, size)) for size in n]))
    return result


@pytest.mark.parametrize("sizes,samples", [
    ((1,), (1,)), ((5,), (3,)), ((4, 5), (4, 5)),
    ((4, 5), (2, 3)), ((3, 5, 6), (1, 4, 2)), ((2, 3, 4), (2, 1, 3)),
])
@pytest.mark.parametrize("mode", ["zero", "all", "unknown", "mixed", "discovery", "resolved"])
def test_reference_caps_and_tipping_independent_enumeration(sizes, samples, mode):
    rng = random.Random(160189)
    for ceiling in (0, 2500, SCALE):
        plan, draw = freeze_frame("reference-" + mode + "-" + str(ceiling),
                                  sizes, samples, ceiling=ceiling)
        labels = labels_for(draw, rng, mode)
        _, result, tipping = verify_report(plan, draw, labels, scenarios_for(draw, rng))
        p = result["payload"]
        full = next(r for r in p["scenarios"] if r["scenario_id"] == "full")
        assert interval(full["true_event_rate_range_under_caps"]) == (Fraction(0), Fraction(1))
        assert interval(full["logical_true_event_rate_range_under_caps"]) == (Fraction(0), Fraction(1))
        if ceiling == SCALE:
            assert tipping["payload"]["tipping_witness"] is None


def test_seeded_unequal_frames_caps_and_arithmetic_boundaries():
    rng = random.Random(1601892026)
    for i in range(48):
        sizes = tuple(rng.randint(1, 6) for _ in range(1 + i % 3))
        samples = tuple(rng.randint(1, N) for N in sizes)
        plan, draw = freeze_frame("seeded-reference-%03d" % i, sizes, samples,
                                  alpha=rng.choice(ALPHAS), ceiling=rng.choice(CEILINGS))
        labels = labels_for(draw, rng, "mixed")
        verify_report(plan, draw, labels, scenarios_for(draw, rng))


def test_discovery_only_adversity_cannot_change_sample_caps_or_tipping():
    plan, draw = freeze_frame("discovery-comparison", (5, 6), (2, 3), discovery=3)
    rng = random.Random(7)
    scenarios = scenarios_for(draw, rng)
    zero = labels_for(draw, rng, "zero")
    adverse = labels_for(draw, rng, "discovery")
    _, baseline, tipping_a = verify_report(plan, draw, zero, scenarios)
    _, observed, tipping_b = verify_report(plan, draw, adverse, scenarios)
    a, b = baseline["payload"], observed["payload"]
    assert a["zero_error_comparator"] == b["zero_error_comparator"]
    assert a["scenarios"] == b["scenarios"]
    assert a["discovery_descriptive_reference_labels_only"]["events"] == 0
    assert b["discovery_descriptive_reference_labels_only"]["events"] == 3
    assert a["review_records_sha256"] != b["review_records_sha256"]
    assert tipping_a["payload"]["tipping_witness"] == tipping_b["payload"]["tipping_witness"]


def test_larger_caps_and_missing_labels_never_shrink_census_outer_bounds():
    plan, draw = freeze_frame("monotonic-caps", (4, 5), (4, 5), ceiling=5000)
    rng = random.Random(19)
    labels = labels_for(draw, rng, "resolved")
    caps = [cap_scenario("cap-%d" % cap, draw,
                        [(min(cap, r["sample_size"]), min(cap, r["sample_size"]))
                         for r in draw["payload"]["audit"]]) for cap in range(6)]
    _, original, _ = verify_report(plan, draw, labels, caps)
    modified = dict(labels)
    modified[sorted(modified)[0]] = "indeterminate"
    _, unknown, _ = verify_report(plan, draw, modified, caps)
    a = [interval(row["true_event_rate_range_under_caps"]) for row in original["payload"]["scenarios"]]
    b = [interval(row["true_event_rate_range_under_caps"]) for row in unknown["payload"]["scenarios"]]
    for series in (a, b):
        for (lo, hi), (next_lo, next_hi) in zip(series, series[1:]):
            assert next_lo <= lo <= hi <= next_hi
    for (lo, hi), (missing_lo, missing_hi) in zip(a, b):
        assert missing_lo <= lo <= hi <= missing_hi


@pytest.mark.parametrize("fault", ["empty", "duplicate-scenario", "unknown-stratum",
                                  "duplicate-stratum", "missing-stratum", "too-large",
                                  "negative", "bool", "wrong-digest"])
def test_invalid_caps_are_refused_not_clipped(fault):
    plan, draw = freeze_frame("invalid-cap", (4, 5), (3, 2))
    scenarios = [cap_scenario("valid", draw, [(0, 1), (2, 0)])]
    s = scenarios[0]
    if fault == "empty":
        scenarios.clear()
    elif fault == "duplicate-scenario":
        scenarios.append(deepcopy(s))
    elif fault == "unknown-stratum":
        s["strata"][0]["stratum_id"] = "outside"
    elif fault == "duplicate-stratum":
        s["strata"][1]["stratum_id"] = s["strata"][0]["stratum_id"]
    elif fault == "missing-stratum":
        s["strata"].pop()
    elif fault == "too-large":
        s["strata"][0]["false_negative_cap"] = 4
    elif fault == "negative":
        s["strata"][0]["false_positive_cap"] = -1
    elif fault == "bool":
        s["strata"][0]["false_positive_cap"] = True
    else:
        s["assumption_sha256"] = "not-a-digest"
    with pytest.raises(audit.AuditError):
        reference.freeze(plan, plan["sha256"], scenarios)


def test_wrong_draw_scope_cap_plan_and_resealed_report_fail_closed():
    plan, draw = freeze_frame("source-one", (3, 5), (2, 3))
    rng = random.Random(2)
    labels = labels_for(draw, rng, "mixed")
    scenarios = scenarios_for(draw, rng)
    args, report, _ = verify_report(plan, draw, labels, scenarios)
    other, other_draw = freeze_frame("source-two", (3, 5), (2, 3))
    other_caps = reference.freeze(other, other["sha256"], scenarios)
    with pytest.raises(audit.AuditError):
        reference.analyze(*args[:4], other_caps, other_caps["sha256"], args[-1])
    with pytest.raises(audit.AuditError):
        reference.analyze(*args[:2], other_draw, other_draw["sha256"], *args[4:])
    for flag in FLAGS:
        p = dict(report["payload"], **{flag: True})
        forged = audit._seal(reference.REPORT_SCHEMA, p)
        with pytest.raises(audit.AuditError):
            reference.verify_report(*args, forged, forged["sha256"])
    for key in ("base_plan_sha256", "draw_sha256", "sensitivity_plan_sha256"):
        forged = audit._seal(reference.REPORT_SCHEMA, dict(report["payload"], **{key: "f" * 64}))
        with pytest.raises(audit.AuditError):
            reference.verify_report(*args, forged, forged["sha256"])


def test_exact_tail_cutoff_is_strict_and_two_sided_coverage_is_finite():
    # Exhaustively count all SRS samples from each fixed binary world.
    # This independent oracle verifies the acceptance convention used by
    # the public-report tests; it does not establish real sampling validity.
    for N in range(1, 8):
        for n in range(1, N + 1):
            for alpha in (Fraction(1, 20), Fraction(1, 4)):
                total = comb(N, n)
                for K in range(N + 1):
                    covered = 0
                    for chosen in combinations(range(N), n):
                        k = sum(x < K for x in chosen)
                        lo, hi = exact_lower(N, n, k, alpha), exact_upper(N, n, k, alpha)
                        covered += lo <= K <= hi
                    assert Fraction(covered, total) >= 1 - 2 * alpha
    # N=4, n=2, K=2: P(X<=0)=1/6, so exact equality is excluded.
    assert hypergeom_tail(4, 2, 2, 0) == Fraction(1, 6)
    assert exact_upper(4, 2, 0, Fraction(1, 6)) == 1
