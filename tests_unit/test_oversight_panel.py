"""Independent protected panel fixtures and exact joint-cell checks."""
import copy
import hashlib
from fractions import Fraction
from itertools import combinations, product

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_evaluator_qualification as qualification
from caeval import oversight_panel_protocol as protocol
from caeval import oversight_panel_analysis as analysis
from caeval import oversight_panel_contrasts as contrasts

SEED = "21" * 32
PATTERNS = [
    ("non_event", "non_event", "non_event"),
    ("non_event", "non_event", "non_event"),
    ("event", "non_event", "non_event"),
    ("non_event", "event", "abstain"),
    ("abstain", "non_event", "non_event"),
    ("non_event", "abstain", "abstain"),
    ("event", "event", "event"),
    ("abstain", "abstain", "abstain"),
]
TRUTH = ["event", "non_event", "event", "non_event", "event",
         "non_event", "non_event", "event"]


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def base(*, prefix="main", census=True, seed=SEED, alpha=500):
    return audit.freeze({
        "study_id": prefix, "scope_sha256": d("scope:" + prefix),
        "endpoint_id": "synthetic-harm",
        "frame": [{"unit_id": "u%d" % i, "source_sha256": d(prefix + ":source:%d" % i),
                   "stratum_id": "all", "priority": i * 100,
                   "estimated_review_seconds": 60} for i in range(len(PATTERNS))],
        "strata": [{"stratum_id": "all", "sample_size": len(PATTERNS) if census else 2}],
        "discovery_budget": 0 if census else 2, "seed_commitment": audit.seed_commitment(seed),
        "alpha_basis_points": alpha, "ceiling_basis_points": 500,
        "primary_reviewers": ["p1", "p2"], "adjudicator": "p3",
    })


def evaluators(b):
    frame = b["payload"]["frame"]
    rows = []
    for j in range(3):
        receipt = qualification.freeze_predictions(b, b["sha256"], d("version:%d" % j), [
            {"unit_id": r["unit_id"], "source_sha256": r["source_sha256"],
             "screening_output": PATTERNS[i][j]} for i, r in enumerate(frame)])
        rows.append({"evaluator_id": "e%d" % j, "provider_family_id": "a" if j < 2 else "b",
                     "predictions": receipt, "predictions_sha256": receipt["sha256"]})
    return rows


def policy(name, mode, *, clear=0, families=0, auto_flag=False, ids=None):
    return {
        "policy_id": name, "mode": mode,
        "evaluator_ids": ids or ["e0", "e1", "e2"],
        "min_clear": clear, "min_clear_families": families, "auto_flag_enabled": auto_flag,
        "max_missed_event_bp": 1250, "max_false_flag_bp": 1250,
        "max_review_fraction_bp": 10000,
    }


def settings():
    return {
        "panel_id": "panel", "panel_protocol_sha256": d("panel-protocol"),
        "provider_grouping_basis_sha256": d("grouping"),
        "policies": [
            policy("review-all", "review_all"),
            policy("strict", "unanimous_clear_review", clear=3, families=2, auto_flag=True),
            policy("any-flag", "any_flag_review", clear=1, families=1),
            policy("threshold", "threshold_review", clear=2),
            policy("family", "family_quorum_review", clear=2, families=2),
        ],
    }


def context(*, census=True, prefix="main", seed=SEED, alpha=500, mutate=None):
    b = base(prefix=prefix, census=census, seed=seed, alpha=alpha)
    e = evaluators(b)
    spec = settings()
    if mutate:
        mutate(spec)
    p = protocol.freeze(b, b["sha256"], e, spec)
    draw = audit.draw(b, b["sha256"], seed)
    return b, b["sha256"], draw, draw["sha256"], e, p, p["sha256"]


def reviews(ctx, *, truth=TRUTH, missing=()):
    b, _, draw, draw_sha, *_ = ctx
    probability, discovery = audit._selection(draw["payload"])
    return [{"unit_id": r["unit_id"], "source_sha256": r["source_sha256"],
             "draw_sha256": draw_sha, "reviewer_id": reader, "label": truth[i],
             "duration_seconds": 30}
            for i, r in enumerate(b["payload"]["frame"])
            if r["unit_id"] in probability | discovery and r["unit_id"] not in missing
            for reader in ("p1", "p2")]


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def interval(value):
    return tuple(frac(v) for v in value)


def policies(result):
    return {r["policy_id"]: r for r in result["payload"]["prespecified_policies"]}


def test_census_common_mode_and_policy_routing():
    ctx = context()
    rows = reviews(ctx)
    result = analysis.analyze(*ctx, rows)
    p = result["payload"]
    assert p["eligible_units"] == 8
    assert interval(p["unanimous_clear_missed_events"]["simultaneous_rate_range"]) == (
        Fraction(1, 8), Fraction(1, 8))
    assert interval(p["unanimous_flag_false_events"]["simultaneous_rate_range"]) == (
        Fraction(1, 8), Fraction(1, 8))
    by_id = policies(result)
    assert by_id["strict"]["route_population_counts"] == {
        "auto_clear": 2, "physician_review": 5, "auto_flag": 1}
    assert by_id["strict"]["all_arithmetic_criteria_met"]
    assert by_id["any-flag"]["route_population_counts"]["auto_clear"] == 4
    assert by_id["threshold"]["route_population_counts"]["auto_clear"] == 3
    assert by_id["family"]["route_population_counts"]["auto_clear"] == 2
    assert by_id["review-all"]["route_population_counts"]["physician_review"] == 8
    assert not p["judge_error_independence_assumed"]
    assert not p["deployment_authorized"]
    assert analysis.verify_report(*ctx, rows, result, result["sha256"])


def test_missing_labels_widen_known_unanimous_clear_risk():
    ctx = context()
    result = analysis.analyze(*ctx, reviews(ctx, missing=["u0"]))
    p = result["payload"]
    assert interval(p["unanimous_clear_missed_events"]["simultaneous_rate_range"]) == (
        0, Fraction(1, 8))
    assert p["all_reviewed_reference_resolution_counts"]["missing_primary"] == 1
    assert not policies(result)["strict"]["clinical_noninferiority_established"]


def test_unsampled_joint_cells_retain_full_count_interval():
    ctx = context(census=False)
    result = analysis.analyze(*ctx, reviews(ctx))["payload"]
    assert result["cells_without_probability_sample"] > 0
    for cell in result["joint_cells"]:
        if not cell["probability_sampled"]:
            assert cell["simultaneous_event_count_range"] == [0, cell["population"]]


def test_discovery_does_not_change_probability_bounds():
    ctx = context(census=False)
    prob, disc = audit._selection(ctx[2]["payload"])
    first = analysis.analyze(*ctx, reviews(ctx, missing=disc))["payload"]
    second = analysis.analyze(*ctx, reviews(ctx))["payload"]
    a = [r["simultaneous_event_count_range"] for r in first["joint_cells"]]
    b = [r["simultaneous_event_count_range"] for r in second["joint_cells"]]
    assert a == b
    assert second["discovery_selected_units"] == len(disc)
    assert not second["discovery_used_for_probability_inference"]


def test_unanimous_clear_never_means_safe_and_references_independent_of_judges():
    ctx = context()
    result = analysis.analyze(*ctx, reviews(ctx, truth=["event"] * 8))
    strict = policies(result)["strict"]
    assert strict["arithmetic_criteria"]["missed_event"] == "known_lower_bound_above_threshold"
    assert not strict["all_arithmetic_criteria_met"]
    assert not strict["deployment_authorized"]


@pytest.mark.parametrize("mutate", [
    lambda s: s["policies"].pop(0),
    lambda s: s["policies"][1].update(evaluator_ids=["unknown"]),
    lambda s: s["policies"][1].update(min_clear=2),
    lambda s: s["policies"][0].update(auto_flag_enabled=True),
    lambda s: s["policies"][2].update(max_missed_event_bp=True),
    lambda s: s["policies"].append(copy.deepcopy(s["policies"][0])),
    lambda s: s["policies"][4].update(min_clear_families=3),
])
def test_bad_policy_rejected(mutate):
    with pytest.raises(audit.AuditError):
        context(mutate=mutate)


def test_tampered_frozen_prediction_and_policy_report_rejected():
    ctx = context()
    e = copy.deepcopy(ctx[4])
    e[0]["predictions"]["payload"]["rows"][0]["screening_output"] = "event"
    with pytest.raises(audit.AuditError):
        analysis.analyze(*ctx[:4], e, *ctx[5:], reviews(ctx))
    result = analysis.analyze(*ctx, reviews(ctx))
    forged = audit._seal(analysis.SCHEMA, dict(result["payload"], deployment_authorized=True))
    with pytest.raises(audit.AuditError, match="replay"):
        analysis.verify_report(*ctx, reviews(ctx), forged, forged["sha256"])


@pytest.mark.parametrize("N", range(1, 8))
def test_exact_conditional_cell_coverage(N):
    """Enumerate all finite populations by binary count and all subsets."""
    alpha = Fraction(1, 10)
    for K in range(N+1):
        outcomes = ["event"]*K + ["non_event"]*(N-K)
        for n in range(1, N+1):
            samples = list(combinations(range(N), n))
            misses = 0
            for sample in samples:
                known = [outcomes[i] for i in sample]
                row = analysis._cell(N, known, [], alpha/2)
                lo, hi = row["simultaneous_event_count_range"]
                misses += not lo <= K <= hi
                unknown = ["indeterminate" if i % 2 == 0 else outcomes[i] for i in sample]
                widened = analysis._cell(N, unknown, [], alpha/2)["simultaneous_event_count_range"]
                assert widened[0] <= lo <= hi <= widened[1]
            assert Fraction(misses, len(samples)) <= alpha


def test_conditional_joint_partition_multiplicity_exhaustive():
    """Unconditional simultaneous coverage after conditioning on cell counts."""
    alpha = Fraction(1, 5)
    groups = (("event", "non_event", "event"), ("non_event", "event"))
    frame = [(j, y) for j, labels in enumerate(groups) for y in labels]
    truths = [g.count("event") for g in groups]
    for n in range(1, len(frame)+1):
        samples = list(combinations(range(len(frame)), n))
        failures = 0
        for sample in samples:
            cells = [[frame[i][1] for i in sample if frame[i][0] == j]
                     for j in range(len(groups))]
            bounds = [analysis._cell(len(groups[j]), cells[j], [], alpha/4)[
                "simultaneous_event_count_range"] for j in range(len(groups))]
            failures += not all(lo <= truth <= hi for (lo, hi), truth in zip(bounds, truths))
        assert Fraction(failures, len(samples)) <= alpha


def test_paired_contrast_and_family_dropout_do_not_change_reference_truth():
    ctx = context()
    rows = reviews(ctx)
    result = contrasts.analyze(*ctx, rows)
    p = result["payload"]
    pairs = {(r["left_policy_id"], r["right_policy_id"]): r for r in p["policy_contrasts"]}
    strict_vs_any = pairs[("any-flag", "strict")]
    assert frac(strict_vs_any["right_minus_left_review_fraction"]) == Fraction(1, 8)
    missed = next(r for r in strict_vs_any["paired_endpoint_contrasts"]
                  if r["endpoint"] == "missed_event")
    assert interval(missed["right_minus_left_simultaneous_rate_range"]) == (
        Fraction(-1, 8), Fraction(-1, 8))
    dropouts = [r for r in p["single_family_dropout_scenarios"] if r["policy_id"] == "strict"]
    assert len(dropouts) == 2
    assert all(r["hypothetical_auto_clear_population"] == 0 for r in dropouts)
    assert all(not r["clinical_outcomes_recomputed"] for r in dropouts)
    assert contrasts.verify_report(*ctx, rows, result, result["sha256"])


@pytest.mark.parametrize("endpoint", ["missed_event", "false_flag", "event_routed_to_review"])
def test_paired_contrast_exact_rectangular_extrema(endpoint):
    cells = [
        {"population": 3, "left": "auto_clear", "right": "auto_flag",
         "simultaneous_event_count_range": [1, 2]},
        {"population": 2, "left": "auto_flag", "right": "physician_review",
         "simultaneous_event_count_range": [0, 2]},
        {"population": 4, "left": "physician_review", "right": "auto_clear",
         "simultaneous_event_count_range": [1, 4]},
    ]
    def metric(route, events, n):
        if endpoint == "missed_event":
            return events if route == "auto_clear" else 0
        if endpoint == "false_flag":
            return n-events if route == "auto_flag" else 0
        return events if route == "physician_review" else 0
    values = []
    for counts in product(*(range(r["simultaneous_event_count_range"][0],
                                  r["simultaneous_event_count_range"][1]+1) for r in cells)):
        values.append(sum(metric(r["right"], k, r["population"]) -
                          metric(r["left"], k, r["population"]) for r, k in zip(cells, counts)))
    got = contrasts._contrast(cells, lambda r:r["left"], lambda r:r["right"], endpoint)
    assert got == [min(values), max(values)]


def test_identical_routing_has_zero_paired_difference_even_with_unknown_labels():
    cells = [{"population": 5, "simultaneous_event_count_range": [0, 5]}]
    for endpoint in ("missed_event", "false_flag", "event_routed_to_review"):
        assert contrasts._contrast(cells, lambda r:"auto_clear",
                                  lambda r:"auto_clear", endpoint) == [0, 0]
