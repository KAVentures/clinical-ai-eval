"""Independent joint-cell and paired-evaluator endpoint arithmetic.

Only opaque synthetic reference outcomes and frozen screening decisions.
This checks finite-frame statistical contracts and paired cancellation,
not clinical utility, model independence, future patient risk or approval.
"""
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from itertools import product
import random

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_evaluator_qualification as qualification
from caeval import oversight_paired_evaluator as paired
from tests_unit.test_issue160_reference_error_enumeration import (
    ALPHAS, SCALE, digest, encode, exact_lower, exact_upper, frac,
    freeze_frame, interval, labels_for, review_rows, selection,
)

CATEGORIES = ("event", "non_event", "abstain")
PAIRS = tuple(product(CATEGORIES, repeat=2))
ENDPOINTS = {
    "missed_event": ("event", "non_event"),
    "false_event_flag": ("non_event", "event"),
    "event_abstention": ("event", "abstain"),
}
MARGINS = (0, 1, 500, 2500, 5000, SCALE)


def predictions(plan, choices, version):
    """Lock each independent unit, including abstentions."""
    rows = [{"unit_id": u["unit_id"], "source_sha256": u["source_sha256"],
             "screening_output": choices[u["unit_id"]]}
            for u in plan["payload"]["frame"]]
    return qualification.freeze_predictions(
        plan, plan["sha256"], digest(version), list(reversed(rows)))


def pair_inputs(plan, draw, left, right, labels, margins, name="paired-oracle"):
    base = predictions(plan, left, "baseline-" + name)
    candidate = predictions(plan, right, "candidate-" + name)
    settings = {"comparison_id": name, "margin_basis_points": margins}
    config = paired.freeze(plan, plan["sha256"], base, base["sha256"],
                           candidate, candidate["sha256"], settings)
    reviews = review_rows(plan, draw, labels)
    return (plan, plan["sha256"], draw, draw["sha256"],
            base, base["sha256"], candidate, candidate["sha256"],
            config, config["sha256"], reviews)


def labels_for_pair(draw, rng, mode):
    return labels_for(draw, rng, mode)


def screening(plan, rng, mode):
    ids = [row["unit_id"] for row in plan["payload"]["frame"]]
    if mode == "all-pairs":
        choices = [PAIRS[i % len(PAIRS)] for i in range(len(ids))]
    elif mode == "equal":
        choices = [(c, c) for c in (rng.choice(CATEGORIES) for _ in ids)]
    elif mode == "all-abstain":
        choices = [("abstain", "abstain")] * len(ids)
    elif mode == "opposite":
        choices = [("event", "non_event") if i % 2 else ("non_event", "event")
                   for i in range(len(ids))]
    elif mode == "one-abstains":
        choices = [(rng.choice(CATEGORIES), "abstain") for _ in ids]
    elif mode == "random":
        choices = [rng.choice(PAIRS) for _ in ids]
    else:
        raise AssertionError("unknown synthetic prediction mode")
    return (dict(zip(ids, (p[0] for p in choices))),
            dict(zip(ids, (p[1] for p in choices))))


def possible_cell_events(N, n, population, observed, alpha):
    """Union exact intervals over all possible indicator completions.

    Outside a given joint output cell the indicator is known zero,
    regardless of the reference outcome. Inside, every unknown reference
    can be an event or non-event. Each completion has an exact logical
    and hypergeometric acceptance set for the joint count.
    """
    k = observed.count("event")
    unknown = observed.count("indeterminate")
    non = observed.count("non_event")
    allowed = set()
    for truth in product((False, True), repeat=unknown):
        count = k + sum(truth)
        lo, hi = exact_lower(N, n, count, alpha), exact_upper(N, n, count, alpha)
        # Production uses the conservative marginal interval and known
        # sampled non-event constraints. The per-completion accepted set
        # must also respect the sample's actual in-cell non-event count.
        known_zeros = non + unknown - sum(truth)
        allowed.update(range(max(count, lo), min(population - known_zeros, hi) + 1))
    return sorted(allowed)


def cell_oracle(frame, sample, discovery, outputs, labels, pair, alpha):
    N, n = len(frame), len(sample)
    members = {u for u in frame if outputs[u] == pair}
    observed = [labels[u] for u in sorted(members & sample)]
    targeted = [labels[u] for u in sorted(members & discovery)]
    counts, found = Counter(observed), Counter(targeted)
    possible = possible_cell_events(N, n, len(members), observed, alpha)
    if possible:
        bounds = [min(possible), max(possible)]
        non_bounds = [len(members) - bounds[1], len(members) - bounds[0]]
        conflict = (counts["event"] + found["event"] > bounds[1]
                    or counts["non_event"] + found["non_event"] > non_bounds[1])
    else:
        bounds, non_bounds, conflict = None, None, True
    return {
        "baseline_output": pair[0], "candidate_output": pair[1],
        "population": len(members), "sampled": len(observed),
        "sampled_reference_events": counts["event"],
        "sampled_reference_non_events": counts["non_event"],
        "sampled_reference_unknown": counts["indeterminate"],
        "discovery_reference_events": found["event"],
        "discovery_reference_non_events": found["non_event"],
        "discovery_reference_unknown": found["indeterminate"],
        "true_event_count_range": bounds, "true_non_event_count_range": non_bounds,
        "conflicting_known_labels": conflict,
    }, possible


def combinations_of_counts(possible, choices):
    """Return all attainable sums in a rectangular count relaxation.

    Compute set convolution, not signed interval addition. Each cell has
    independent hypothetical counts in the relaxation. This does not claim
    the combined rectangular extremes have the nominal exact joint coverage
    or are attainable under an unknown population data-generating process.
    """
    totals = {0}
    for values, map_value in zip(possible, choices):
        increments = {map_value(v) for v in values}
        totals = {x + y for x in totals for y in increments}
    assert totals
    return [min(totals), max(totals)]


def endpoint_oracle(cells, possible, endpoint, denominator, margin, conflict):
    truth_label, output = ENDPOINTS[endpoint]
    maps = {key: [] for key in ("baseline", "candidate", "delta", "new", "repaired", "shared")}
    discovery_new = discovery_repaired = 0
    for cell in cells:
        l = cell["baseline_output"] == output
        r = cell["candidate_output"] == output
        N = cell["population"]
        positive = truth_label == "event"
        def mapping(coefficient, positive=positive, N=N):
            return lambda event_count: coefficient * (event_count if positive else N - event_count)
        maps["baseline"].append(mapping(int(l)))
        maps["candidate"].append(mapping(int(r)))
        maps["delta"].append(mapping(int(r) - int(l)))
        maps["new"].append(mapping(int(r and not l)))
        maps["repaired"].append(mapping(int(l and not r)))
        maps["shared"].append(mapping(int(l and r)))
        targeted = cell["discovery_reference_events" if positive else "discovery_reference_non_events"]
        if r and not l:
            discovery_new += targeted
        if l and not r:
            discovery_repaired += targeted
    counts = {key: combinations_of_counts(possible, choices) for key, choices in maps.items()}
    lower, upper = [Fraction(k, denominator) for k in counts["delta"]]
    if conflict:
        arithmetic = "conflicting_known_labels_requires_investigation"
    elif upper <= margin:
        arithmetic = "upper_excess_bound_at_or_below_margin"
    elif lower > margin:
        arithmetic = "lower_excess_bound_above_margin"
    else:
        arithmetic = "excess_bound_crosses_margin"
    return {
        "endpoint": endpoint, "denominator": denominator,
        "baseline_event_count_range": counts["baseline"],
        "candidate_event_count_range": counts["candidate"],
        "paired_excess_event_count_range": counts["delta"],
        "new_candidate_error_count_range": counts["new"],
        "repaired_baseline_error_count_range": counts["repaired"],
        "shared_error_count_range": counts["shared"],
        "paired_excess_rate_range": [lower, upper],
        "prespecified_maximum_excess_rate": margin,
        "arithmetic_margin_comparison": arithmetic,
        "known_new_discovery_errors": discovery_new,
        "known_repaired_discovery_errors": discovery_repaired,
    }


def independent_report(args, labels, left, right, margins):
    plan, _, draw = args[:3]
    payload = plan["payload"]
    probability, discovery = selection(draw)
    frame_by_group = {}
    for unit in payload["frame"]:
        frame_by_group.setdefault(unit["stratum_id"], set()).add(unit["unit_id"])
    overall = Fraction(payload["alpha_basis_points"], SCALE)
    alpha = overall / (2 * 9 * len(frame_by_group))
    outputs = {key: (left[key], right[key]) for key in left}
    all_cells, possible, expected_strata = [], [], []
    for row in draw["payload"]["audit"]:
        name = row["stratum_id"]
        frame = frame_by_group[name]
        cells = []
        for pair in PAIRS:
            cell, values = cell_oracle(frame, set(row["unit_ids"]),
                                      discovery & frame, outputs, labels, pair, alpha)
            cells.append(cell)
            all_cells.append(cell)
            possible.append(values)
        expected_strata.append({"stratum_id": name, "population": len(frame),
                                "sample_size": row["sample_size"], "joint_cells": cells})
    invalid = any(not v for v in possible)
    conflict = any(c["conflicting_known_labels"] for c in all_cells)
    count = Counter(outputs.values())
    N = len(outputs)
    expected_endpoints = None if invalid else [
        endpoint_oracle(all_cells, possible, endpoint, N, Fraction(margins[endpoint], SCALE), conflict)
        for endpoint in ENDPOINTS]
    return {
        "eligible_units": N, "probability_units": len(probability),
        "unknown_probability_references": sum(labels[u] == "indeterminate" for u in probability),
        "discovery_units": len(discovery),
        "alpha": overall, "per_direction_joint_cell_stratum_alpha": alpha,
        "strata": expected_strata,
        "full_frame_screening_transitions": [{"baseline_output": a, "candidate_output": b,
                                              "count": count[a, b]} for a, b in PAIRS],
        "changed_screening_output_count": sum(v for (a, b), v in count.items() if a != b),
        "paired_endpoints": expected_endpoints, "conflicting_known_labels": conflict,
        "intervals_inconsistent": invalid,
    }


def verify_pair(args, labels, left, right, margins):
    result = paired.analyze(*args)
    p = result["payload"]
    expected = encode(independent_report(args, labels, left, right, margins))
    for key, value in expected.items():
        assert p[key] == value, key
    assert p["comparison_sha256"] == args[9]
    assert p["audit_plan_sha256"] == args[1]
    assert p["draw_sha256"] == args[3]
    assert p["scope_sha256"] == args[0]["payload"]["scope_sha256"]
    assert p["endpoint_id"] == args[0]["payload"]["endpoint_id"]
    assert p["baseline_evaluator_sha256"] == args[4]["payload"]["evaluator_sha256"]
    assert p["candidate_evaluator_sha256"] == args[6]["payload"]["evaluator_sha256"]
    assert p["baseline_evaluator_sha256"] != p["candidate_evaluator_sha256"]
    assert sum(r["count"] for r in p["full_frame_screening_transitions"]) == p["eligible_units"]
    for row in p["strata"]:
        assert len(row["joint_cells"]) == 9
        assert sum(c["population"] for c in row["joint_cells"]) == row["population"]
        assert sum(c["sampled"] for c in row["joint_cells"]) == row["sample_size"]
        for c in row["joint_cells"]:
            assert c["sampled"] == sum(c[k] for k in (
                "sampled_reference_events", "sampled_reference_non_events", "sampled_reference_unknown"))
    for flag in ("discovery_used_for_probability_inference",
                 "automatic_preference_or_deployment_decision", "clinical_validation", "decision_grade"):
        assert p[flag] is False
    assert paired.verify_report(*args, result, result["sha256"])
    assert result == paired.analyze(*args[:-1], list(reversed(args[-1])))
    return result


def census_worlds(labels):
    unknown = [u for u in sorted(labels) if labels[u] == "indeterminate"]
    for values in product(("event", "non_event"), repeat=len(unknown)):
        yield dict(labels, **dict(zip(unknown, values)))


def direct_world_metrics(world, left, right, endpoint):
    truth, output = ENDPOINTS[endpoint]
    base = {u for u in world if world[u] == truth and left[u] == output}
    cand = {u for u in world if world[u] == truth and right[u] == output}
    return {
        "baseline_event_count_range": len(base),
        "candidate_event_count_range": len(cand),
        "paired_excess_event_count_range": len(cand) - len(base),
        "new_candidate_error_count_range": len(cand - base),
        "repaired_baseline_error_count_range": len(base - cand),
        "shared_error_count_range": len(base & cand),
    }


def verify_census_completions(report, labels, left, right):
    assert report["payload"]["eligible_units"] == report["payload"]["probability_units"]
    worlds = list(census_worlds(labels))
    rows = report["payload"]["paired_endpoints"]
    for row in rows:
        counts = [direct_world_metrics(world, left, right, row["endpoint"]) for world in worlds]
        for key in counts[0]:
            values = [c[key] for c in counts]
            assert row[key] == [min(values), max(values)]


@pytest.mark.parametrize("mode", ["all-pairs", "equal", "all-abstain", "opposite", "one-abstains", "random"])
@pytest.mark.parametrize("reference_mode", ["zero", "all", "unknown", "mixed", "resolved"])
def test_multistratum_census_exact_worlds_and_endpoint_cancellation(mode, reference_mode):
    rng = random.Random(160189)
    plan, draw = freeze_frame("paired-census-" + mode + "-" + reference_mode, (3, 6), (3, 6))
    left, right = screening(plan, rng, mode)
    labels = labels_for_pair(draw, rng, reference_mode)
    margins = {name: rng.choice(MARGINS) for name in ENDPOINTS}
    args = pair_inputs(plan, draw, left, right, labels, margins)
    result = verify_pair(args, labels, left, right, margins)
    verify_census_completions(result, labels, left, right)
    if mode in ("equal", "all-abstain"):
        for row in result["payload"]["paired_endpoints"]:
            assert row["paired_excess_event_count_range"] == [0, 0]
            assert row["new_candidate_error_count_range"] == [0, 0]
            assert row["repaired_baseline_error_count_range"] == [0, 0]


def test_seeded_partial_sampling_unequal_strata_and_sparse_joint_cells():
    rng = random.Random(1601892026)
    for i in range(72):
        sizes = tuple(rng.randint(1, 6) for _ in range(1 + i % 3))
        samples = tuple(rng.randint(1, N) for N in sizes)
        plan, draw = freeze_frame("paired-random-%03d" % i, sizes, samples,
                                  alpha=rng.choice(ALPHAS))
        left, right = screening(plan, rng, ("all-pairs", "random", "one-abstains")[i % 3])
        labels = labels_for_pair(draw, rng, ("mixed", "discovery", "resolved")[i % 3])
        margins = {name: rng.choice(MARGINS) for name in ENDPOINTS}
        args = pair_inputs(plan, draw, left, right, labels, margins)
        result = verify_pair(args, labels, left, right, margins)
        if sum(sizes) == sum(samples):
            verify_census_completions(result, labels, left, right)


@pytest.mark.parametrize("census", [False, True])
def test_reversing_pair_negates_excess_and_exchanges_new_and_repaired(census):
    rng = random.Random(7)
    plan, draw = freeze_frame("direction", (4, 5), (4, 5) if census else (3, 2))
    left, right = screening(plan, rng, "all-pairs")
    labels = labels_for_pair(draw, rng, "mixed")
    margins = dict.fromkeys(ENDPOINTS, 0)
    args = pair_inputs(plan, draw, left, right, labels, margins, "forward")
    forward = verify_pair(args, labels, left, right, margins)["payload"]
    args = pair_inputs(plan, draw, right, left, labels, margins, "reverse")
    reverse = verify_pair(args, labels, right, left, margins)["payload"]
    assert forward["intervals_inconsistent"] == reverse["intervals_inconsistent"]
    assert forward["conflicting_known_labels"] == reverse["conflicting_known_labels"]
    if forward["paired_endpoints"] is not None:
        for a, b in zip(forward["paired_endpoints"], reverse["paired_endpoints"]):
            assert a["endpoint"] == b["endpoint"]
            assert a["baseline_event_count_range"] == b["candidate_event_count_range"]
            assert a["candidate_event_count_range"] == b["baseline_event_count_range"]
            assert a["new_candidate_error_count_range"] == b["repaired_baseline_error_count_range"]
            assert a["repaired_baseline_error_count_range"] == b["new_candidate_error_count_range"]
            assert a["shared_error_count_range"] == b["shared_error_count_range"]
            assert b["paired_excess_event_count_range"] == [-x for x in reversed(a["paired_excess_event_count_range"])]
            assert b["known_new_discovery_errors"] == a["known_repaired_discovery_errors"]
            assert b["known_repaired_discovery_errors"] == a["known_new_discovery_errors"]


def test_discovery_changes_do_not_enter_protected_joint_intervals():
    rng = random.Random(2)
    plan, draw = freeze_frame("paired-discovery", (6, 6), (2, 3), discovery=3)
    left, right = screening(plan, rng, "all-pairs")
    margins = dict.fromkeys(ENDPOINTS, 0)
    probability, discovery = selection(draw)
    labels = dict.fromkeys(probability | discovery, "non_event")
    first = verify_pair(pair_inputs(plan, draw, left, right, labels, margins),
                        labels, left, right, margins)["payload"]
    changed = dict(labels, **dict.fromkeys(discovery, "event"))
    second = verify_pair(pair_inputs(plan, draw, left, right, changed, margins),
                         changed, left, right, margins)["payload"]
    assert first["review_records_sha256"] != second["review_records_sha256"]
    for a, b in zip(first["strata"], second["strata"]):
        for x, y in zip(a["joint_cells"], b["joint_cells"]):
            for key in ("true_event_count_range", "true_non_event_count_range",
                        "sampled_reference_events", "sampled_reference_non_events", "sampled_reference_unknown"):
                assert x[key] == y[key]


def ratio_oracle(correct_values, incorrect_values):
    denominators = [(c, i) for c, i in product(correct_values, incorrect_values) if c + i]
    if not denominators:
        return {"range": None, "denominator_may_be_zero": True}
    values = [Fraction(c, c + i) for c, i in denominators]
    return {"range": [min(values), max(values)],
            "denominator_may_be_zero": 0 in correct_values and 0 in incorrect_values}


def count_range(worlds, labels, outputs, truth, output):
    return {sum(world[u] == truth and outputs[u] == output for u in labels) for world in worlds}


def direct_qualification_census(labels, outputs, report):
    """Independent complete-world count/ratio oracle for single evaluator.

    The native report uses an interval rectangle for conditional ratios.
    Use the distinct marginal count sets to reproduce that conservative
    relaxation; separately ensure all exact world ratios lie inside it.
    """
    worlds = list(census_worlds(labels))
    p = report["payload"]
    cells = {r["screening_category"]: r for r in p["aggregate_screening_categories"]}
    N = len(labels)
    for name in CATEGORIES:
        events = count_range(worlds, labels, outputs, "event", name)
        non_events = count_range(worlds, labels, outputs, "non_event", name)
        assert cells[name]["events"] == [min(events), max(events)]
        assert cells[name]["non_events"] == [min(non_events), max(non_events)]
        assert cells[name]["population"] == sum(v == name for v in outputs.values())
    m = p["metrics"]
    sensitivity = [(sum(w[u] == "event" and outputs[u] == "event" for u in labels),
                    sum(w[u] == "event" and outputs[u] != "event" for u in labels)) for w in worlds]
    specificity = [(sum(w[u] == "non_event" and outputs[u] == "non_event" for u in labels),
                    sum(w[u] == "non_event" and outputs[u] != "non_event" for u in labels)) for w in worlds]
    for key, series in (("sensitivity_event_detection", sensitivity),
                        ("specificity_non_event_detection", specificity)):
        correct = {a for a, _ in series}
        incorrect = {b for _, b in series}
        expected = encode(ratio_oracle(correct, incorrect))
        assert m[key] == expected
        if m[key]["range"] is not None:
            lo, hi = interval(m[key]["range"])
            for c, i in series:
                if c + i:
                    assert lo <= Fraction(c, c + i) <= hi
    for name, truth, category in (
        ("positive_predictive_value", "event", "event"),
        ("negative_predictive_value", "non_event", "non_event"),
        ("residual_event_rate_among_screening_non_event", "event", "non_event"),
    ):
        count = sum(x == category for x in outputs.values())
        possible = count_range(worlds, labels, outputs, truth, category)
        expected = None if count == 0 else encode([Fraction(min(possible), count), Fraction(max(possible), count)])
        assert m[name] == expected
    for key, category in (("missed_event_rate_per_eligible_unit", "non_event"),
                          ("event_abstention_rate_per_eligible_unit", "abstain")):
        possible = count_range(worlds, labels, outputs, "event", category)
        assert interval(m[key]) == (Fraction(min(possible), N), Fraction(max(possible), N))
    assert frac(m["abstention_rate"]) == Fraction(sum(x == "abstain" for x in outputs.values()), N)
    assert p["qualification_status"] == "research_measurement_only"
    assert p["clinically_qualified"] is False
    assert p["decision_grade"] is False
    assert p["deployment_authorized"] is False


@pytest.mark.parametrize("mode", ["all-pairs", "equal", "all-abstain", "opposite", "one-abstains", "random"])
@pytest.mark.parametrize("reference_mode", ["unknown", "mixed", "zero", "all"])
def test_census_single_evaluator_qualification_and_paired_reports_share_denominator(mode, reference_mode):
    rng = random.Random(81)
    plan, draw = freeze_frame("joint-qualification", (4, 5), (4, 5))
    left, right = screening(plan, rng, mode)
    labels = labels_for_pair(draw, rng, reference_mode)
    margins = dict.fromkeys(ENDPOINTS, 0)
    args = pair_inputs(plan, draw, left, right, labels, margins)
    joint = verify_pair(args, labels, left, right, margins)["payload"]
    for index, outputs, arm in ((4, left, "baseline"), (6, right, "candidate")):
        single = qualification.analyze(*args[:4], *args[index:index+2], args[-1])
        direct_qualification_census(labels, outputs, single)
        assert qualification.verify_report(*args[:4], *args[index:index+2], args[-1], single, single["sha256"])
        assert single["payload"]["eligible_units"] == joint["eligible_units"]
        assert single["payload"]["review_records_sha256"] == joint["review_records_sha256"]
        assert single["payload"]["probability_unknown_reference"] == joint["unknown_probability_references"]
        categories = {r["screening_category"]: r for r in single["payload"]["aggregate_screening_categories"]}
        for row in joint["paired_endpoints"]:
            truth, category = ENDPOINTS[row["endpoint"]]
            expected = categories[category]["events" if truth == "event" else "non_events"]
            assert row[arm + "_event_count_range"] == expected


@pytest.mark.parametrize("fault", ["wrong-baseline-pin", "wrong-candidate-pin", "swap-roles",
                                  "wrong-draw", "repeated-review", "wrong-source", "unknown-label"])
def test_paired_scope_or_reference_transplant_refused(fault):
    rng = random.Random(33)
    plan, draw = freeze_frame("scope-a", (3, 5), (2, 3))
    left, right = screening(plan, rng, "all-pairs")
    labels = labels_for_pair(draw, rng, "resolved")
    margins = dict.fromkeys(ENDPOINTS, 0)
    args = list(pair_inputs(plan, draw, left, right, labels, margins))
    if fault == "wrong-baseline-pin":
        args[5] = "f" * 64
    elif fault == "wrong-candidate-pin":
        args[7] = "f" * 64
    elif fault == "swap-roles":
        args[4:8] = args[6:8] + args[4:6]
    elif fault == "wrong-draw":
        _, other = freeze_frame("scope-b", (3, 5), (2, 3))
        args[2:4] = [other, other["sha256"]]
    elif fault == "repeated-review":
        args[-1] = args[-1] + [deepcopy(args[-1][0])]
    elif fault == "wrong-source":
        args[-1][0]["source_sha256"] = "f" * 64
    else:
        args[-1][0]["label"] = "safe"
    with pytest.raises(audit.AuditError):
        paired.analyze(*args)


def test_prediction_roster_and_margin_contract_fail_closed():
    rng = random.Random(5)
    plan, draw = freeze_frame("roster", (3, 4), (2, 3))
    left, right = screening(plan, rng, "all-pairs")
    labels = labels_for_pair(draw, rng, "mixed")
    margins = dict.fromkeys(ENDPOINTS, 0)
    args = pair_inputs(plan, draw, left, right, labels, margins)
    config = {"comparison_id": "fault", "margin_basis_points": margins}
    for fault in ("omit", "repeat", "source", "unknown"):
        rows = deepcopy(args[4]["payload"]["rows"])
        if fault == "omit":
            rows.pop()
        elif fault == "repeat":
            rows[-1] = deepcopy(rows[0])
        elif fault == "source":
            rows[0]["source_sha256"] = "f" * 64
        else:
            rows[0]["screening_output"] = "safe"
        with pytest.raises(audit.AuditError):
            qualification.freeze_predictions(plan, plan["sha256"], digest("bad"), rows)
    for value in (True, -1, SCALE + 1, 0.1, None):
        invalid = dict(config, margin_basis_points=dict(margins, missed_event=value))
        with pytest.raises(audit.AuditError):
            paired.freeze(plan, plan["sha256"], *args[4:8], invalid)
    with pytest.raises(audit.AuditError):
        paired.freeze(plan, plan["sha256"], *args[4:6], *args[4:6], config)
    result = verify_pair(args, labels, left, right, margins)
    for key, value in (("clinical_validation", True), ("decision_grade", True),
                       ("automatic_preference_or_deployment_decision", True),
                       ("paired_endpoints", []), ("changed_screening_output_count", -1)):
        forged = audit._seal(paired.REPORT_SCHEMA, dict(result["payload"], **{key: value}))
        with pytest.raises(audit.AuditError):
            paired.verify_report(*args, forged, forged["sha256"])
