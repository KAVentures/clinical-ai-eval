"""Independent public-report oracle for protected target transport.

All inputs are synthetic finite frames. This tests exact arithmetic,
missing-reference accounting and scope binding, not transport validity,
clinical qualification or deployment authority.
"""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from itertools import product
from math import comb
import random

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_transport_sensitivity as transport
from tests_unit.test_issue160_native_audit_oracle import (
    SEED, d, plan_for, reference_design, expected_reference, selections,
)

SCALE = 10000
ZERO = Fraction(0)
ONE = Fraction(1)
AUTHORITY = (
    "target_weights_independently_verified",
    "within_component_shift_bounds_validated",
    "target_population_independently_evaluated",
    "clinical_evidence_transferred",
    "clinical_validation",
    "decision_grade",
    "deployment_authorized",
)


def fraction(raw):
    return Fraction(raw["numerator"], raw["denominator"])


def interval(raw):
    return tuple(map(fraction, raw))


def cdf(N, n, K, k):
    """Integer hypergeometric CDF without production recurrence."""
    return Fraction(sum(
        comb(K, x) * comb(N - K, n - x)
        for x in range(max(0, n - N + K), min(k, n, K) + 1)
    ), comb(N, n))


def upper(N, n, k, alpha):
    """Enumerate all possible population event totals."""
    return max(K for K in range(N + 1) if cdf(N, n, K, k) > alpha)


def rows_for(plan, draw, design):
    source = {r["unit_id"]: r["source_sha256"]
              for r in plan["payload"]["frame"]}
    return [
        {"reviewer_id": role, "unit_id": unit, "source_sha256": source[unit],
         "draw_sha256": draw["sha256"], "label": label,
         "duration_seconds": 19}
        for role, labels in sorted(design.items())
        for unit, label in sorted(labels.items())
    ]


def source_oracle(plan, draw, design):
    probability, discovery = selections(draw)
    expected = expected_reference(probability | discovery, design)
    alpha = Fraction(plan["payload"]["alpha_basis_points"], SCALE)
    tail = alpha / (2 * len(draw["payload"]["audit"]))
    by_stratum = {r["unit_id"]: r["stratum_id"]
                  for r in plan["payload"]["frame"]}
    summaries = {}
    conflicts = []
    for stratum in draw["payload"]["audit"]:
        name = stratum["stratum_id"]
        N, n = stratum["population"], stratum["sample_size"]
        counts = Counter(expected[u][0] for u in stratum["unit_ids"])
        k, unknown = counts["event"], counts["indeterminate"]
        lo = Fraction(N - upper(N, n, n - k, tail), N)
        hi = Fraction(upper(N, n, k + unknown, tail), N)
        summaries[name] = (N, n, k, unknown, lo, hi)
        known = Counter(expected[u][0] for u in probability | discovery
                        if by_stratum[u] == name)
        if Fraction(known["event"], N) > hi or Fraction(N - known["non_event"], N) < lo:
            conflicts.append(name)
    return summaries, sorted(conflicts), alpha, tail


def component(name, source, lo, hi, decrease=0, increase=0):
    return {
        "component_id": name, "source_stratum_id": source,
        "min_weight_bp": lo, "max_weight_bp": hi,
        "max_decrease_bp": SCALE if source is None else decrease,
        "max_increase_bp": SCALE if source is None else increase,
        "assumption_sha256": d("synthetic transport assumption:" + name),
    }


def spec(components):
    return {
        "target_scope_sha256": d("synthetic target scope"),
        "target_frame_sha256": d("synthetic target frame"),
        "scenario_id": "hypothetical-target",
        "mixture_provenance_sha256": d("synthetic mixture provenance"),
        "components": components,
    }


def vertices(components):
    """All vertices of a box intersected with a single equality.

    At a vertex at most one coordinate can be strictly inside its interval:
    otherwise moving two free coordinates by equal and opposite amounts
    produces a nontrivial line segment through the purported vertex.
    Enumerate endpoint assignments rather than greedily allocating mass.
    """
    ranges = [(r["min_weight_bp"], r["max_weight_bp"]) for r in components]
    found = set()
    for free in range(len(ranges)):
        fixed = [i for i in range(len(ranges)) if i != free]
        for endpoints in product(*(sorted(set(ranges[i])) for i in fixed)):
            weights = [0] * len(ranges)
            for i, endpoint in zip(fixed, endpoints):
                weights[i] = endpoint
            weights[free] = SCALE - sum(weights)
            if ranges[free][0] <= weights[free] <= ranges[free][1]:
                found.add(tuple(weights))
    assert found, "the supplied synthetic weight intervals must be feasible"
    return sorted(found)


def weighted(weights, risks):
    return sum((Fraction(w, SCALE) * p for w, p in zip(weights, risks)), ZERO)


def extremes(components, risks):
    return min(weighted(w, risks) for w in vertices(components)), max(
        weighted(w, risks) for w in vertices(components))


def verify_witness(raw, components, risks, expected):
    by_id = {r["component_id"]: r["weight_bp"] for r in raw}
    assert len(raw) == len(by_id) == len(components)
    assert set(by_id) == {c["component_id"] for c in components}
    weights = tuple(by_id[c["component_id"]] for c in components)
    assert sum(weights) == SCALE
    assert all(c["min_weight_bp"] <= w <= c["max_weight_bp"]
               for c, w in zip(components, weights))
    assert weighted(weights, risks) == expected
    assert weights in vertices(components)


def verify(plan, draw, design, components):
    rows = rows_for(plan, draw, design)
    raw = spec(components)
    frozen = transport.freeze(plan, plan["sha256"], raw)
    args = (plan, plan["sha256"], draw, draw["sha256"],
            frozen, frozen["sha256"], rows)
    result = transport.analyze(*args)
    p = result["payload"]
    summaries, conflicts, alpha, tail = source_oracle(plan, draw, design)
    actual = {r["stratum_id"]: r for r in p["source_strata"]}
    assert set(actual) == set(summaries)
    assert fraction(p["source_alpha"]) == alpha
    assert fraction(p["per_direction_source_stratum_alpha"]) == tail
    for name, (N, n, k, unknown, lo, hi) in summaries.items():
        row = actual[name]
        assert (row["population"], row["sampled"], row["known_events"],
                row["unknown"]) == (N, n, k, unknown)
        assert interval(row["source_event_rate_range"]) == (lo, hi)
    ordered = sorted(components, key=lambda c: c["component_id"])
    lo_values, hi_values, unsupported = [], [], []
    assert len(p["target_components"]) == len(ordered)
    for row, c in zip(p["target_components"], ordered):
        assert {k: row[k] for k in c} == c
        source = c["source_stratum_id"]
        if source is None:
            assert row["source_event_rate_range"] is None
            lo, hi = ZERO, ONE
        else:
            base_lo, base_hi = summaries[source][-2:]
            assert interval(row["source_event_rate_range"]) == (base_lo, base_hi)
            lo = max(ZERO, base_lo - Fraction(c["max_decrease_bp"], SCALE))
            hi = min(ONE, base_hi + Fraction(c["max_increase_bp"], SCALE))
        assert interval(row["target_event_rate_range_under_assumptions"]) == (lo, hi)
        assert row["unsupported_target_component"] is (source is None)
        lo_values.append(lo)
        hi_values.append(hi)
        unsupported.append(Fraction(source is None))
    lower = extremes(ordered, lo_values)[0]
    upper_bound = extremes(ordered, hi_values)[1]
    assert interval(p["target_rate_range_under_assumptions"]) == (lower, upper_bound)
    assert interval(p["possible_unsupported_target_mass"]) == extremes(ordered, unsupported)
    verify_witness(p["lower_witness_weights"], ordered, lo_values, lower)
    verify_witness(p["upper_witness_weights"], ordered, hi_values, upper_bound)
    ceiling = Fraction(plan["payload"]["ceiling_basis_points"], SCALE)
    expected = ("source_known_labels_conflict_requires_investigation" if conflicts
                else "assumption_dependent_lower_bound_above_source_ceiling" if lower > ceiling
                else "assumption_dependent_upper_bound_at_or_below_source_ceiling" if upper_bound <= ceiling
                else "insufficient_to_bound_target_at_source_ceiling")
    assert fraction(p["source_ceiling_for_sensitivity_only"]) == ceiling
    assert p["source_known_label_conflicts"] == conflicts
    assert p["interpretation"] == expected
    assert p["source_intervals_conditional_on_valid_reference"] is True
    assert all(p[k] is False for k in AUTHORITY)
    assert p["base_plan_sha256"] == plan["sha256"]
    assert p["draw_sha256"] == draw["sha256"]
    assert p["transport_plan_sha256"] == frozen["sha256"]
    assert p["source_scope_sha256"] == plan["payload"]["scope_sha256"]
    assert p["target_scope_sha256"] == raw["target_scope_sha256"]
    assert p["target_frame_sha256"] == raw["target_frame_sha256"]
    assert transport.verify_report(*args, result, result["sha256"])
    assert transport.analyze(*args[:-1], list(reversed(rows))) == result
    assert transport.freeze(plan, plan["sha256"], spec(list(reversed(components)))) == frozen
    return args, result


def fixture_for(mode):
    plan = plan_for("transport-oracle-" + mode, census=mode == "census")
    draw = audit.draw(plan, plan["sha256"], SEED)
    return plan, draw, reference_design(draw, mode)


@pytest.mark.parametrize("mode", ["zero", "missing", "dispute", "discovery", "census"])
def test_fixed_and_uncertain_mixtures(mode):
    plan, draw, design = fixture_for(mode)
    mixtures = [
        [component("a", "first", SCALE, SCALE)],
        [component("a", None, SCALE, SCALE)],
        [component("a", "first", 3000, 3000),
         component("b", "second", 7000, 7000)],
        [component("a", "first", 1000, 6000, 1500, 2000),
         component("b", "second", 1000, 8000, 3000, 1000),
         component("c", None, 0, 4000)],
        [component("a", "first", 0, SCALE, 0, SCALE),
         component("b", "first", 0, SCALE, SCALE, 0),
         component("c", "second", 0, SCALE)],
        [component("a", "first", 0, 0),
         component("b", "second", SCALE, SCALE),
         component("c", None, 0, 0)],
    ]
    for components in mixtures:
        _, result = verify(plan, draw, design, components)
        if len(components) == 1 and components[0]["source_stratum_id"] is None:
            assert interval(result["payload"]["target_rate_range_under_assumptions"]) == (ZERO, ONE)
            assert interval(result["payload"]["possible_unsupported_target_mass"]) == (ONE, ONE)


def randomized_components(rng, n):
    # Generate an explicit feasible witness before defining interval bounds.
    cuts = sorted([0, SCALE] + [rng.randrange(SCALE + 1) for _ in range(n - 1)])
    weights = [b - a for a, b in zip(cuts, cuts[1:])]
    return [
        component("part-%02d" % i, rng.choice(("first", "second", None)),
                  rng.randint(0, w), rng.randint(w, SCALE),
                  rng.randrange(SCALE + 1), rng.randrange(SCALE + 1))
        for i, w in enumerate(weights)
    ]


def test_seeded_vertex_oracle_across_repeated_source_and_unsupported_mass():
    rng = random.Random(160189)
    for mode in ("zero", "dispute", "missing", "discovery", "census"):
        plan, draw, design = fixture_for(mode)
        for case in range(24):
            components = randomized_components(rng, 1 + case % 6)
            verify(plan, draw, design, components)


def test_discovery_does_not_change_source_sampling_intervals():
    plan, draw, _ = fixture_for("zero")
    components = [component("a", "first", 0, SCALE),
                  component("b", "second", 0, SCALE),
                  component("c", None, 0, 2000)]
    _, zero = verify(plan, draw, reference_design(draw, "zero"), components)
    _, discovery = verify(plan, draw, reference_design(draw, "discovery"), components)
    assert zero["payload"]["source_strata"] == discovery["payload"]["source_strata"]
    assert zero["payload"]["target_rate_range_under_assumptions"] == discovery["payload"]["target_rate_range_under_assumptions"]
    assert zero["payload"]["review_records_sha256"] != discovery["payload"]["review_records_sha256"]


def test_unknown_reference_and_wider_assumptions_never_narrow_census_interval():
    plan, draw, design = fixture_for("census")
    components = [component("a", "first", 6000, 6000),
                  component("b", "second", 4000, 4000)]
    _, original = verify(plan, draw, design, components)
    unknown = deepcopy(design)
    unit = sorted(selections(draw)[0])[0]
    del unknown["b"][unit]
    _, missing = verify(plan, draw, unknown, components)
    wider = deepcopy(components)
    for c in wider:
        c.update(min_weight_bp=0, max_weight_bp=SCALE,
                 max_decrease_bp=3000, max_increase_bp=4000)
    _, expanded = verify(plan, draw, unknown, wider)
    a, b = interval(original["payload"]["target_rate_range_under_assumptions"])
    c, e = interval(missing["payload"]["target_rate_range_under_assumptions"])
    f, g = interval(expanded["payload"]["target_rate_range_under_assumptions"])
    assert ZERO <= f <= c <= a <= b <= e <= g <= ONE


def test_exact_scope_and_report_replay_reject_forged_authority():
    plan, draw, design = fixture_for("missing")
    components = [component("a", "first", 0, SCALE),
                  component("b", None, 0, SCALE)]
    args, report = verify(plan, draw, design, components)
    for flag in AUTHORITY:
        payload = deepcopy(report["payload"])
        payload[flag] = True
        forged = audit._seal(transport.REPORT_SCHEMA, payload)
        with pytest.raises(audit.AuditError):
            transport.verify_report(*args, forged, forged["sha256"])
    other = deepcopy(spec(components))
    other["target_scope_sha256"] = d("different target")
    second = transport.freeze(plan, plan["sha256"], other)
    assert second["sha256"] != args[5]
    with pytest.raises(audit.AuditError):
        transport.analyze(*args[:4], second, args[5], args[6])
    with pytest.raises(audit.AuditError):
        transport.verify_report(*args[:4], second, second["sha256"], args[6],
                                report, report["sha256"])
    other_plan, other_draw, _ = fixture_for("zero")
    with pytest.raises(audit.AuditError):
        transport.analyze(other_plan, other_plan["sha256"], other_draw,
                          other_draw["sha256"], *args[4:])


@pytest.mark.parametrize("kind", ["excess_minimum", "insufficient_maximum",
                                  "duplicate", "unknown_source", "unsupported_shift"])
def test_invalid_target_spec_refuses_instead_of_normalizing(kind):
    plan, _, _ = fixture_for("zero")
    c = [component("a", "first", 0, SCALE),
         component("b", None, 0, SCALE)]
    if kind == "excess_minimum":
        for row in c:
            row["min_weight_bp"] = 6000
    elif kind == "insufficient_maximum":
        for row in c:
            row["max_weight_bp"] = 4000
    elif kind == "duplicate":
        c[1]["component_id"] = "a"
    elif kind == "unknown_source":
        c[0]["source_stratum_id"] = "nonexistent"
    else:
        c[1]["max_increase_bp"] = 9999
    with pytest.raises(audit.AuditError):
        transport.freeze(plan, plan["sha256"], spec(c))
