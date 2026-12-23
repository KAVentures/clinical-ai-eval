"""Independent finite-frame checks of protected advanced research methods."""
import copy
import hashlib
from fractions import Fraction
from itertools import combinations, product, permutations

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_finite_population as finite
from caeval import oversight_model_assisted as assisted
from caeval import oversight_reference_sensitivity as reference
from caeval import oversight_sequential as sequential
from caeval import oversight_transport_sensitivity as transport

SEED = "81" * 32


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def fraction(value):
    return Fraction(value["numerator"], value["denominator"])


def interval(value):
    return tuple(fraction(v) for v in value)


def setup(*, census=False, ceiling=2000):
    frame = [
        {"unit_id": "u%d" % i, "source_sha256": digest("source-%d" % i),
         "stratum_id": "a" if i < 6 else "b", "priority": i * 100,
         "estimated_review_seconds": 30 + i}
        for i in range(10)
    ]
    plan = audit.freeze({
        "study_id": "synthetic-advanced",
        "scope_sha256": digest("approved-synthetic-protocol"),
        "endpoint_id": "harm",
        "frame": frame,
        "strata": [{"stratum_id": "a", "sample_size": 6 if census else 4},
                   {"stratum_id": "b", "sample_size": 4 if census else 3}],
        "discovery_budget": 0 if census else 2,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500,
        "ceiling_basis_points": ceiling,
        "primary_reviewers": ["p1", "p2"], "adjudicator": "p3",
    })
    drawn = audit.draw(plan, plan["sha256"], SEED)
    return plan, plan["sha256"], drawn, drawn["sha256"]


def reviews(args, labels, units=None):
    plan, _, drawn, draw_sha = args
    selected, discovery = audit._selection(drawn["payload"])
    units = selected | discovery if units is None else set(units)
    frame = {r["unit_id"]: r for r in plan["payload"]["frame"]}
    return [{"unit_id": key, "source_sha256": frame[key]["source_sha256"],
             "draw_sha256": draw_sha, "reviewer_id": reader,
             "label": labels.get(key, "non_event"), "duration_seconds": 31}
            for key in sorted(units) for reader in ("p1", "p2")
            if labels.get(key) != "missing"]


def looks():
    return [
        {"alpha_basis_points": 100,
         "strata": [{"stratum_id": "a", "sample_size": 1},
                    {"stratum_id": "b", "sample_size": 1}]},
        {"alpha_basis_points": 150,
         "strata": [{"stratum_id": "a", "sample_size": 2},
                    {"stratum_id": "b", "sample_size": 2}]},
        {"alpha_basis_points": 250,
         "strata": [{"stratum_id": "a", "sample_size": 4},
                    {"stratum_id": "b", "sample_size": 3}]},
    ]


def seq_args():
    args = setup()
    plan, sha, *_ = args
    lock = sequential.freeze(plan, sha, looks())
    schedule = sequential.schedule(*args, lock, lock["sha256"])
    return (*args, lock, lock["sha256"], schedule, schedule["sha256"])


def scheduled_ids(args, look):
    return {u for row in args[6]["payload"]["looks"][look - 1]["strata"]
            for u in row["unit_ids"]}


def test_sequential_prespecified_prefixes_reproduce_full_draw():
    args = seq_args()
    first, second, final = [scheduled_ids(args, n) for n in (1, 2, 3)]
    selected, discovery = audit._selection(args[2]["payload"])
    assert first < second < final == selected
    assert not final & discovery
    packet = sequential.packet(*args, 1, "p1", [])["payload"]
    assert {r["unit_id"] for r in packet["assignments"]} == first
    assert "strata" not in packet and "seed_reveal" not in packet
    assert all(set(r) == {"unit_id", "source_sha256"}
               for r in packet["assignments"])


def test_sequential_look_replay_and_unknowns():
    args = seq_args()
    snapshots = []
    for i in (1, 2, 3):
        snapshots.append({"look": i, "reviews": reviews(
            args[:4], {"u0": "event", "u1": "missing"}, scheduled_ids(args, i))})
    report = sequential.analyze(*args, snapshots)
    out = report["payload"]
    assert out["looks_replayed"] == 3
    assert out["all_planned_looks_completed"]
    assert fraction(out["allocated_alpha_through_last_look"]) == Fraction(1, 20)
    prior = sequential.GENESIS
    bounds = []
    for look, receipt in enumerate(out["look_receipts"], 1):
        p = receipt["payload"]
        assert p["parent_look_sha256"] == prior
        prior = receipt["sha256"]
        assert p["look"] == look
        assert p["eligible_prefix_units"] == len(scheduled_ids(args, look))
        assert not p["discovery_included"]
        bounds.append(fraction(p["finite_frame_inference"]["conservative_upper_rate"]))
    assert fraction(out["simultaneous_upper_rate_across_completed_looks"]) == min(bounds)
    assert fraction(out["latest_upper_rate"]) == bounds[-1]
    assert out["last_look_sha256"] == prior
    assert sequential.verify_report(*args, snapshots, report, report["sha256"])
    partial = sequential.analyze(*args, snapshots[:1])["payload"]
    assert partial["looks_replayed"] == 1
    assert not partial["all_planned_looks_completed"]
    assert not partial["automatic_stop_or_approval"]


@pytest.mark.parametrize("mutate", [
    lambda a: a[0].update(alpha_basis_points=101),
    lambda a: a[0]["strata"][0].update(sample_size=0),
    lambda a: a[1]["strata"][0].update(sample_size=0),
    lambda a: a[1]["strata"][1].update(stratum_id="a"),
    lambda a: a[-1]["strata"][0].update(sample_size=3),
    lambda a: a[1].update(strata=copy.deepcopy(a[0]["strata"])),
    lambda a: a[0].update(alpha_basis_points=True),
])
def test_sequential_rejects_bad_design(mutate):
    plan, sha, *_ = setup()
    design = looks()
    mutate(design)
    with pytest.raises(audit.AuditError):
        sequential.freeze(plan, sha, design)


def test_sequential_no_early_look_membership_or_rewrites():
    args = seq_args()
    first, second = [scheduled_ids(args, n) for n in (1, 2)]
    initial = reviews(args[:4], {}, first)
    current = reviews(args[:4], {}, second)
    changed = copy.deepcopy(current)
    next(r for r in changed if r["unit_id"] in first)["label"] = "event"
    for malformed in (
        [{"look": 2, "reviews": current}],
        [{"look": 1, "reviews": current}],
        [{"look": 1, "reviews": initial}, {"look": 2, "reviews": changed}],
        [{"look": 1, "reviews": initial}, {"look": 2, "reviews": []}],
    ):
        with pytest.raises(audit.AuditError):
            sequential.analyze(*args, malformed)
    second_only = second - first
    assert second_only
    future = next(iter(second_only))
    extra = reviews(args[:4], {}, [future])
    with pytest.raises(audit.AuditError):
        sequential.packet(*args, 1, "p1", initial + extra)


def test_sequential_dispute_packet_uses_existing_reference_rule():
    args = seq_args()
    selected = scheduled_ids(args, 1)
    rows = reviews(args[:4], {}, selected)
    key = sorted(selected)[0]
    next(row for row in rows if row["unit_id"] == key and
         row["reviewer_id"] == "p1")["label"] = "event"
    packet = sequential.packet(*args, 1, "p3", rows)["payload"]
    assert [r["unit_id"] for r in packet["assignments"]] == [key]


@pytest.mark.parametrize("N", range(2, 7))
def test_prespecified_prefix_union_bound_exhaustive(N):
    """Enumerate full orderings; nested looks need not be independent."""
    counts = sorted(set((1, max(1, N // 2), N)))
    spend = Fraction(1, 10 * len(counts))
    orderings = list(permutations(range(N)))
    for K in range(N + 1):
        fail = 0
        for ordering in orderings:
            misses = False
            for n in counts:
                k = sum(key < K for key in ordering[:n])
                upper = finite.upper_event_count(N, n, k, spend)
                misses |= upper < K
            fail += misses
        assert Fraction(fail, len(orderings)) <= Fraction(1, 10)


def assisted_plan(args):
    rows = [{"unit_id": row["unit_id"],
             "source_sha256": row["source_sha256"],
             "score_bp": None if i == 9 else (9000 if i % 2 else 1000)}
            for i, row in enumerate(args[0]["payload"]["frame"])]
    spec = {"auxiliary_sha256": digest("proxy"),
            "rows": rows, "band_boundaries_bp": [5000],
            "missing_fallback_bp": 3000,
            "direct_alpha_bp": 150, "difference_alpha_bp": 150,
            "poststratified_alpha_bp": 200}
    locked = assisted.freeze(*args[:2], spec)
    return locked, spec


def test_model_assisted_census_resolves_to_truth_even_with_bad_predictions():
    args = setup(census=True)
    locked, _ = assisted_plan(args)
    rows = reviews(args, {"u0": "event", "u8": "event"})
    report = assisted.analyze(*args, locked, locked["sha256"], rows)
    out = report["payload"]
    m = out["metrics"]
    assert fraction(m["full_frame_auxiliary_mean"]) != Fraction(1, 5)
    for field in ("direct_human_only_estimate_if_complete",
                  "difference_estimate_if_complete",
                  "conditional_poststratified_estimate_if_complete"):
        assert fraction(m[field]) == Fraction(1, 5)
    for field in ("direct_exact_confidence_range",
                  "difference_chebyshev_confidence_range",
                  "conditional_poststratified_exact_confidence_range",
                  "simultaneous_intersection_confidence_range"):
        assert interval(m[field]) == (Fraction(1, 5), Fraction(1, 5))
    assert fraction(out["simultaneous_total_alpha"]) == Fraction(1, 20)
    assert out["missing_auxiliary_scores"] == 1
    assert out["deployment_authorized"] is False
    assert assisted.verify_report(*args, locked, locked["sha256"],
                                  rows, report, report["sha256"])


def test_model_assisted_all_unknowns_and_missing_proxy_band():
    args = setup(census=True)
    locked, _ = assisted_plan(args)
    result = assisted.analyze(*args, locked, locked["sha256"], [])["payload"]
    m = result["metrics"]
    assert m["difference_estimate_if_complete"] is None
    assert m["conditional_poststratified_estimate_if_complete"] is None
    assert interval(m["simultaneous_intersection_confidence_range"]) == (0, 1)
    assert any(r["auxiliary_band"] == "missing" for r in m["conditional_poststrata"])


def test_model_assisted_discovery_not_in_confidence_estimation():
    args = setup()
    locked, _ = assisted_plan(args)
    selected, discovery = audit._selection(args[2]["payload"])
    initial = reviews(args, {}, selected)
    full = initial + reviews(args, {u: "event" for u in discovery}, discovery)
    x = assisted.analyze(*args, locked, locked["sha256"], initial)["payload"]
    y = assisted.analyze(*args, locked, locked["sha256"], full)["payload"]
    assert x["metrics"] == y["metrics"]
    assert y["known_discovery_events"] == 2


def test_auxiliary_prediction_provenance_and_alpha_rejected():
    args = setup()
    _, spec = assisted_plan(args)
    for mutation in (
        lambda s: s["rows"].pop(),
        lambda s: s["rows"][0].update(score_bp=True),
        lambda s: s["rows"][0].update(source_sha256="0" * 64),
        lambda s: s.update(band_boundaries_bp=[5000, 2000]),
        lambda s: s.update(poststratified_alpha_bp=201),
    ):
        changed = copy.deepcopy(spec)
        mutation(changed)
        with pytest.raises(audit.AuditError):
            assisted.freeze(*args[:2], changed)


@pytest.mark.parametrize("N", range(2, 7))
def test_difference_estimator_design_unbiased_and_interval_coverage(N):
    """Enumerate all subsets with deliberately incorrect auxiliary scores."""
    frame = list(range(N))
    scores = {i: Fraction((i * 3 + 2) % 7, 6) for i in frame}
    for K in range(N + 1):
        truth = {i: "event" if i < K else "non_event" for i in frame}
        population_mean = Fraction(K, N)
        for n in range(1, N + 1):
            estimates = []
            misses = 0
            samples = list(combinations(frame, n))
            for sample in samples:
                result = assisted._difference_cell(frame, sample, truth, scores,
                                                   Fraction(1, 10))
                estimates.append(result["difference_estimate_if_complete"])
                bounds = result["difference_confidence_range"]
                misses += bounds is None or not bounds[0] <= population_mean <= bounds[1]
            assert sum(estimates, Fraction(0)) / len(samples) == population_mean
            assert Fraction(misses, len(samples)) <= Fraction(1, 10)


def test_exact_outward_rounding_not_optimistic():
    for value in (Fraction(0), Fraction(1, 9), Fraction(2, 3), Fraction(300, 7)):
        radius = assisted._ceil_sqrt_fraction(value)
        assert radius * radius >= value
        assert radius == 0 or (radius - Fraction(1, assisted.RADIUS_SCALE)) ** 2 < value


@pytest.mark.parametrize("N", range(2, 7))
def test_conditional_poststratum_exact_coverage(N):
    frame = list(range(N))
    cell = set(frame[::2])
    for K in range(N + 1):
        labels = {i: "event" if i < K else "non_event" for i in frame}
        true_count = sum(i < K for i in cell)
        for n in range(1, N + 1):
            by_size = {}
            for sample in combinations(frame, n):
                chosen = set(sample) & cell
                summary = assisted._cell_summary(cell, chosen, labels,
                                                 Fraction(1, 20))
                lo, hi = summary["event_count_range"]
                by_size.setdefault(len(chosen), []).append(lo <= true_count <= hi)
            for checks in by_size.values():
                assert Fraction(sum(not x for x in checks), len(checks)) <= Fraction(1, 10)


def error_plan(args):
    sizes = {r["stratum_id"]: r["sample_size"] for r in args[0]["payload"]["strata"]}
    scenarios = [
        {"scenario_id": "small-error", "assumption_sha256": digest("assumption"),
         "strata": [{"stratum_id": key, "false_negative_cap": 1,
                     "false_positive_cap": 1} for key in sorted(sizes)]},
        {"scenario_id": "unrestricted-error", "assumption_sha256": digest("unknown"),
         "strata": [{"stratum_id": key, "false_negative_cap": n,
                     "false_positive_cap": n} for key, n in sorted(sizes.items())]},
    ]
    locked = reference.freeze(*args[:2], scenarios)
    return locked, scenarios


def test_reference_error_caps_widen_census_and_preserve_missingness():
    args = setup(census=True)
    locked, _ = error_plan(args)
    rows = reviews(args, {"u0": "event", "u1": "missing", "u6": "event"})
    report = reference.analyze(*args, locked, locked["sha256"], rows)
    out = report["payload"]
    assert interval(out["zero_error_comparator"]["true_event_rate_range_under_caps"]) == (
        Fraction(1, 5), Fraction(3, 10))
    scenarios = {r["scenario_id"]: r for r in out["scenarios"]}
    assert interval(scenarios["small-error"]["true_event_rate_range_under_caps"]) == (
        Fraction(0), Fraction(1, 2))
    assert interval(scenarios["unrestricted-error"]["true_event_rate_range_under_caps"]) == (0, 1)
    assert not out["reference_error_rates_estimated"]
    assert reference.verify_report(*args, locked, locked["sha256"], rows,
                                   report, report["sha256"])


@pytest.mark.parametrize("N", range(1, 7))
def test_reference_sensitivity_covers_every_admissible_sample_label_completion(N):
    for n in range(1, N + 1):
        for k in range(n + 1):
            for unknown in range(n - k + 1):
                for fn in range(n - k - unknown + 1):
                    for fp in range(k + 1):
                        alpha = Fraction(1, 20)
                        result = reference._count_bounds(N, n, k, unknown, fn, fp, alpha)
                        lo, hi = result["finite_frame_true_event_count_range"]
                        a, b = result["possible_true_sample_events"]
                        for true in range(a, b + 1):
                            true_lower = N - finite.upper_event_count(N, n, n - true, alpha)
                            true_upper = finite.upper_event_count(N, n, true, alpha)
                            assert lo <= true_lower <= true_upper <= hi


def test_reference_tipping_grid_matches_exhaustive_allocations():
    args = setup(census=True, ceiling=2000)
    rows = reviews(args, {"u0": "event"})
    result = reference.tipping_points(*args, rows)["payload"]
    witness = result["tipping_witness"]
    assert witness["minimum_total_false_negative_cap"] == 2
    assert fraction(witness["witness_upper_rate"]) == Fraction(3, 10)
    assert fraction(result["zero_error_upper_rate"]) == Fraction(1, 10)


def test_reference_tipping_already_inconclusive_is_zero():
    args = setup(census=False, ceiling=0)
    result = reference.tipping_points(*args, reviews(args, {}))["payload"]
    assert result["tipping_witness"]["minimum_total_false_negative_cap"] == 0


def transport_plan(args):
    spec = {
        "target_scope_sha256": digest("new-target-scope"),
        "target_frame_sha256": digest("target-frame"),
        "scenario_id": "hypothetical-site",
        "mixture_provenance_sha256": digest("mix"),
        "components": [
            {"component_id": "shared-a", "source_stratum_id": "a",
             "min_weight_bp": 4000, "max_weight_bp": 6000,
             "max_decrease_bp": 0, "max_increase_bp": 1000,
             "assumption_sha256": digest("a-shift")},
            {"component_id": "shared-b", "source_stratum_id": "b",
             "min_weight_bp": 2000, "max_weight_bp": 4000,
             "max_decrease_bp": 1000, "max_increase_bp": 0,
             "assumption_sha256": digest("b-shift")},
            {"component_id": "unsupported", "source_stratum_id": None,
             "min_weight_bp": 1000, "max_weight_bp": 3000,
             "max_decrease_bp": 10000, "max_increase_bp": 10000,
             "assumption_sha256": digest("unsupported")},
        ],
    }
    locked = transport.freeze(*args[:2], spec)
    return locked, spec


def test_transport_mixture_exact_and_unsupported_mass_retained():
    args = setup(census=True)
    locked, _ = transport_plan(args)
    rows = reviews(args, {"u0": "event", "u6": "event"})
    report = transport.analyze(*args, locked, locked["sha256"], rows)
    out = report["payload"]
    # A risk in [1/6, 4/15]; B in [3/20, 1/4]; unsupported [0,1].
    # Lower: 0.4 A, 0.3 B, 0.3 unsupported. Upper: 0.5 A,
    # 0.2 B, 0.3 unsupported. Exact greedy witness, no renormalization.
    assert interval(out["target_rate_range_under_assumptions"]) == (
        Fraction(67, 600), Fraction(29, 60))
    assert interval(out["possible_unsupported_target_mass"]) == (
        Fraction(1, 10), Fraction(3, 10))
    assert not out["clinical_evidence_transferred"]
    assert transport.verify_report(*args, locked, locked["sha256"], rows,
                                   report, report["sha256"])


def test_transport_greedy_matches_exhaustive_weight_grid():
    components = [
        {"component_id": "a", "min_weight_bp": 1000, "max_weight_bp": 6000},
        {"component_id": "b", "min_weight_bp": 2000, "max_weight_bp": 5000},
        {"component_id": "c", "min_weight_bp": 1000, "max_weight_bp": 7000},
    ]
    for risks in product((Fraction(0), Fraction(1, 3), Fraction(1)), repeat=3):
        feasible = []
        for a in range(1000, 6001, 1000):
            for b in range(2000, 5001, 1000):
                c = 10000 - a - b
                if 1000 <= c <= 7000:
                    feasible.append(sum(Fraction(w, 10000) * r
                                        for w, r in zip((a, b, c), risks)))
        lo, _ = transport._extreme(components, risks, maximize=False)
        hi, _ = transport._extreme(components, risks, maximize=True)
        assert lo == min(feasible)
        assert hi == max(feasible)


@pytest.mark.parametrize("mutation", [
    lambda s: s["components"][0].update(source_stratum_id="unknown"),
    lambda s: s["components"][2].update(max_increase_bp=0),
    lambda s: s["components"][0].update(min_weight_bp=7000),
    lambda s: s["components"][0].update(max_weight_bp=4000),
    lambda s: s["components"][1].update(component_id="shared-a"),
])
def test_transport_bad_assumptions_rejected(mutation):
    args = setup()
    _, spec = transport_plan(args)
    mutation(spec)
    # The fourth mutation alone is still feasible (4000+4000+3000).
    # Make the complete upper mass insufficient for that case.
    if spec["components"][0]["max_weight_bp"] == 4000:
        spec["components"][1]["max_weight_bp"] = 2000
    with pytest.raises(audit.AuditError):
        transport.freeze(*args[:2], spec)


def test_advanced_receipts_are_bound_to_plan_and_tamper_detected():
    args = setup()
    methods = [(assisted, assisted_plan), (reference, error_plan),
               (transport, transport_plan)]
    for method, make in methods:
        locked, _ = make(args)
        rows = reviews(args, {})
        report = method.analyze(*args, locked, locked["sha256"], rows)
        modified = copy.deepcopy(report["payload"])
        modified["deployment_authorized"] = True
        forged = audit._seal(method.REPORT_SCHEMA, modified)
        with pytest.raises(audit.AuditError):
            method.verify_report(*args, locked, locked["sha256"], rows,
                                 forged, forged["sha256"])
        with pytest.raises(audit.AuditError):
            method.analyze(*args, locked, "0" * 64, rows)
    seq = seq_args()
    snapshot = [{"look": 1, "reviews": []}]
    report = sequential.analyze(*seq, snapshot)
    changed = copy.deepcopy(report["payload"])
    changed["automatic_stop_or_approval"] = True
    forged = audit._seal(sequential.REPORT_SCHEMA, changed)
    with pytest.raises(audit.AuditError):
        sequential.verify_report(*seq, snapshot, forged, forged["sha256"])
