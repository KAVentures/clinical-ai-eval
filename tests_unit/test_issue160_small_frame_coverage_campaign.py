"""Exhaustive small-frame coverage campaign using public native reports.

Every sample subset is weighted equally, as required by the finite-frame
SRS design. Seeds are searched only to realize each subset in a fictional
test; this is NOT evidence that the production seed generator is uniform,
nor an approved method of selecting clinical seeds. Each study is
independently frozen with its own seed commitment. The statistical
claims tested below are conditional on the explicit synthetic world,
protected sample design and reference-error caps.
"""
from collections import Counter
from fractions import Fraction
from itertools import combinations, product
from math import comb

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_paired_evaluator as paired
from caeval import oversight_reference_sensitivity as reference
from tests_unit.test_issue160_reference_error_enumeration import (
    cap_scenario, freeze_frame, interval, review_rows, selection,
)
from tests_unit.test_issue160_paired_joint_cell_enumeration import (
    ENDPOINTS, direct_world_metrics, pair_inputs,
)


def all_subsets(sizes, samples):
    """Enumerate the complete product of unordered stratum samples."""
    options = [
        tuple(combinations(("unit-%02d-%02d" % (i, j) for j in range(N)), n))
        for i, (N, n) in enumerate(zip(sizes, samples))
    ]
    return {tuple(tuple(group) for group in choice) for choice in product(*options)}


def sample_key(draw):
    return tuple(tuple(r["unit_ids"]) for r in draw["payload"]["audit"])


def realize_samples(sizes, samples, alpha, ceiling):
    """Realize every pre-enumerated subset using canonical plan/draw APIs.

    This deterministic bounded test searches distinct seeds with frozen
    opaque identifiers, never edits a draw receipt or supplies an
    uncommitted seed. Search frequencies are discarded.
    """
    required = all_subsets(sizes, samples)
    found = {}
    assert len(required) <= 64
    for i in range(4096):
        plan, draw = freeze_frame("coverage-subset-%04d" % i, sizes, samples,
                                  alpha=alpha, ceiling=ceiling, discovery=0)
        key = sample_key(draw)
        assert key in required
        found.setdefault(key, (plan, draw))
        if set(found) == required:
            break
    assert set(found) == required, "test could not realize all synthetic sample subsets"
    return [found[key] for key in sorted(found)]


def frame_truth(sizes, totals):
    return {"unit-%02d-%02d" % (i, j): "event" if j < K else "non_event"
            for i, (N, K) in enumerate(zip(sizes, totals)) for j in range(N)}


def corrupt(draw, world, mode):
    """Construct deterministic, possibly sample-dependent reference errors.

    At most one resolved false-negative and one resolved false-positive
    per stratum. Unknowns remain unknown. This is intentionally adverse,
    rather than an assumption that reviewer errors are random.
    """
    labels = {}
    for row in draw["payload"]["audit"]:
        units = sorted(row["unit_ids"])
        labels.update({u: world[u] for u in units})
        events = [u for u in units if world[u] == "event"]
        non_events = [u for u in units if world[u] == "non_event"]
        if mode in ("error", "error-and-missing"):
            if events:
                labels[events[0]] = "non_event"
            if non_events:
                labels[non_events[-1]] = "event"
        if mode in ("missing", "error-and-missing"):
            labels[units[len(units) // 2]] = "indeterminate"
    return labels


def caps_hold(draw, world, observed, scenario):
    for stratum, cap in zip(draw["payload"]["audit"], scenario["strata"]):
        assert stratum["stratum_id"] == cap["stratum_id"]
        units = stratum["unit_ids"]
        fn = sum(world[u] == "event" and observed[u] == "non_event" for u in units)
        fp = sum(world[u] == "non_event" and observed[u] == "event" for u in units)
        assert fn <= cap["false_negative_cap"]
        assert fp <= cap["false_positive_cap"]


def source_coverage_case(sizes, samples, alpha, ceiling):
    frame = realize_samples(sizes, samples, alpha, ceiling)
    total_samples = 1
    for N, n in zip(sizes, samples):
        total_samples *= comb(N, n)
    assert total_samples == len(frame)
    modes = ("exact", "missing", "error", "error-and-missing")
    counts = Counter()
    for totals in product(*(range(N + 1) for N in sizes)):
        world = frame_truth(sizes, totals)
        total_events = sum(totals)
        for plan, draw in frame:
            scenarios = [cap_scenario("one-error-each", draw, [(1, 1)] * len(sizes)),
                         cap_scenario("full", draw, [(n, n) for n in samples])]
            config = reference.freeze(plan, plan["sha256"], scenarios)
            for mode in modes:
                observed = corrupt(draw, world, mode)
                for scenario in scenarios:
                    caps_hold(draw, world, observed, scenario)
                args = (plan, plan["sha256"], draw, draw["sha256"], config,
                        config["sha256"], review_rows(plan, draw, observed))
                p = reference.analyze(*args)["payload"]
                actual = Fraction(total_events, sum(sizes))
                results = {r["scenario_id"]: r for r in p["scenarios"]}
                # Every tested cap holds by construction; the full cap
                # always gives the trivial logical interval.
                assert interval(results["full"]["true_event_rate_range_under_caps"]) == (0, 1)
                lo, hi = interval(results["one-error-each"]["true_event_rate_range_under_caps"])
                logical_lo, logical_hi = interval(results["one-error-each"]["logical_true_event_rate_range_under_caps"])
                assert logical_lo <= actual <= logical_hi
                counts[totals, mode, "cap"] += lo <= actual <= hi
                if mode in ("exact", "missing"):
                    lo0, hi0 = interval(p["zero_error_comparator"]["true_event_rate_range_under_caps"])
                    counts[totals, mode, "zero"] += lo0 <= actual <= hi0
                    assert lo <= lo0 <= hi0 <= hi
                assert not p["clinical_validation"] and not p["decision_grade"]
                assert not p["deployment_authorized"]
    for totals in product(*(range(N + 1) for N in sizes)):
        for mode in modes:
            assert Fraction(counts[totals, mode, "cap"], total_samples) >= 1 - Fraction(alpha, 10000)
            if mode in ("exact", "missing"):
                assert Fraction(counts[totals, mode, "zero"], total_samples) >= 1 - Fraction(alpha, 10000)


@pytest.mark.parametrize("sizes,samples,alpha,ceiling", [
    ((5,), (2,), 2500, 2500),
    ((5,), (4,), 1000, 5000),
    ((3, 3), (2, 1), 2500, 5000),
])
def test_actual_reference_reports_cover_every_fixed_small_world(sizes, samples, alpha, ceiling):
    source_coverage_case(sizes, samples, alpha, ceiling)


def pair_choices(world, mode):
    ordered = sorted(world)
    if mode == "different":
        left = ("event", "abstain", "non_event")
        right = ("non_event", "event", "abstain")
    elif mode == "shared":
        left = right = ("event", "abstain", "non_event")
    else:
        left = ("non_event", "non_event", "event")
        right = ("event", "abstain", "non_event")
    return (dict(zip(ordered, (left[i % 3] for i in range(len(ordered))))),
            dict(zip(ordered, (right[i % 3] for i in range(len(ordered))))))


def check_joint_cell_truth(report, world, plan, left, right):
    """A simultaneous coverage event across every joint cell."""
    by_stratum = {}
    for u in plan["payload"]["frame"]:
        by_stratum.setdefault(u["stratum_id"], []).append(u["unit_id"])
    valid = True
    for row in report["strata"]:
        frame = by_stratum[row["stratum_id"]]
        for c in row["joint_cells"]:
            members = [u for u in frame if left[u] == c["baseline_output"]
                       and right[u] == c["candidate_output"]]
            actual = sum(world[u] == "event" for u in members)
            bounds = c["true_event_count_range"]
            if bounds is None or not bounds[0] <= actual <= bounds[1]:
                valid = False
    return valid


@pytest.mark.parametrize("mode", ["different", "shared", "partly-shared"])
def test_joint_cell_simultaneous_coverage_and_endpoint_inclusion(mode):
    sizes, samples, alpha = (3, 3), (2, 2), 2500
    roster = realize_samples(sizes, samples, alpha, 5000)
    coverage = Counter()
    for totals in product(*(range(N + 1) for N in sizes)):
        world = frame_truth(sizes, totals)
        left, right = pair_choices(world, mode)
        for plan, draw in roster:
            for missing in (False, True):
                observed = corrupt(draw, world, "missing" if missing else "exact")
                args = pair_inputs(plan, draw, left, right, observed,
                                   dict.fromkeys(ENDPOINTS, 0), "coverage-pair")
                p = paired.analyze(*args)["payload"]
                covers_cells = check_joint_cell_truth(p, world, plan, left, right)
                coverage[totals, missing] += covers_cells
                if covers_cells:
                    # On the simultaneous cell event, every endpoint
                    # count, including signed excess, must be contained.
                    assert p["paired_endpoints"] is not None
                    assert not p["conflicting_known_labels"]
                    for row in p["paired_endpoints"]:
                        expected = direct_world_metrics(world, left, right, row["endpoint"])
                        for key, actual in expected.items():
                            lo, hi = row[key]
                            assert lo <= actual <= hi
                        delta = Fraction(expected["paired_excess_event_count_range"], len(world))
                        lo, hi = interval(row["paired_excess_rate_range"])
                        assert lo <= delta <= hi
                if mode == "shared" and p["paired_endpoints"] is not None:
                    assert all(r["paired_excess_event_count_range"] == [0, 0]
                               for r in p["paired_endpoints"])
                assert not p["clinical_validation"] and not p["decision_grade"]
                assert not p["automatic_preference_or_deployment_decision"]
    for totals in product(*(range(N + 1) for N in sizes)):
        for missing in (False, True):
            assert Fraction(coverage[totals, missing], len(roster)) >= 1 - Fraction(alpha, 10000)
