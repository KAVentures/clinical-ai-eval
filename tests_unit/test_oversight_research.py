"""Synthetic tests of allocation and fixed-frame comparative research."""
import copy
import hashlib
from fractions import Fraction
from itertools import product

import pytest

from caeval import oversight_allocation as allocation
from caeval import oversight_audit as audit
from caeval import oversight_policy_benchmark as benchmark
from caeval import oversight_finite_population as fp


def digest(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def base_spec():
    return {
        "study_id": "synthetic-fixed-frame",
        "scope_sha256": digest("scope"),
        "endpoint_id": "harm",
        "frame": [{"unit_id": "u%d" % i,
                   "source_sha256": digest("source-%d" % i),
                   "stratum_id": "a" if i < 6 else "b",
                   "priority": 100 * i,
                   "estimated_review_seconds": 30 if i < 6 else 60}
                  for i in range(10)],
        "strata": [{"stratum_id": "a", "sample_size": 2},
                   {"stratum_id": "b", "sample_size": 2}],
        "discovery_budget": 1,
        "seed_commitment": audit.seed_commitment("11" * 32),
        "alpha_basis_points": 500,
        "ceiling_basis_points": 2000,
        "primary_reviewers": ["p1", "p2"], "adjudicator": "p3",
    }


def base():
    plan = audit.freeze(base_spec())
    return plan, plan["sha256"]


def grid():
    return [{"stratum_id": "a", "sample_sizes": list(range(1, 7))},
            {"stratum_id": "b", "sample_sizes": list(range(1, 5))}]


def test_allocation_matches_brute_force_for_multiple_ceilings():
    for ceiling in (0, 1000, 2000, 4000, 10000):
        spec = base_spec()
        spec["ceiling_basis_points"] = ceiling
        locked = audit.freeze(spec)
        report = allocation.plan(locked, locked["sha256"], grid())
        payload = report["payload"]
        alpha = Fraction(1, 40)
        candidates = []
        for a, b in product(range(1, 7), range(1, 5)):
            upper = (fp.upper_event_count(6, a, 0, alpha) +
                     fp.upper_event_count(4, b, 0, alpha))
            if Fraction(upper, 10) <= Fraction(ceiling, 10000):
                candidates.append((a * 60 + b * 120, a + b, upper, (a, b)))
        want = min(candidates)
        got = payload["minimum_expected_cost_feasible_allocation"]
        assert payload["feasible_in_supplied_grid"]
        assert (frac(got["expected_primary_review_seconds"]),
                got["sampled"], got["upper_events_if_zero"],
                tuple(row["sample_size"] for row in got["strata"])) == want
        assert frac(got["worst_upper_rate_if_one_sample_label_unknown"]) >= (
            frac(got["upper_rate_if_zero"]))
        assert allocation.verify(locked, locked["sha256"], grid(), report,
                                 report["sha256"])


def test_infeasible_grid_does_not_invent_smaller_sample_or_pass():
    plan, sha = base()
    small = [{"stratum_id": "a", "sample_sizes": [1]},
             {"stratum_id": "b", "sample_sizes": [1]}]
    out = allocation.plan(plan, sha, small)["payload"]
    assert out["feasible_in_supplied_grid"] is False
    assert out["minimum_expected_cost_feasible_allocation"] is None
    assert frac(out["minimum_zero_event_upper_rate_in_grid"]) > Fraction(1, 5)
    assert out["decision_grade"] is False


@pytest.mark.parametrize("change", [
    lambda g: g.pop(),
    lambda g: g[0].update(sample_sizes=[0]),
    lambda g: g[0].update(sample_sizes=[7]),
    lambda g: g[0].update(sample_sizes=[1, 1]),
    lambda g: g[1].update(stratum_id="a"),
    lambda g: g[1].update(sample_sizes=[True]),
])
def test_bad_allocation_grid_rejected(change):
    plan, sha = base()
    g = grid()
    change(g)
    with pytest.raises(audit.AuditError):
        allocation.plan(plan, sha, g)


def test_allocation_report_reseal_detected():
    plan, sha = base()
    report = allocation.plan(plan, sha, grid())
    changed = copy.deepcopy(report["payload"])
    changed["decision_grade"] = True
    forged = audit._seal(allocation.SCHEMA, changed)
    with pytest.raises(audit.AuditError):
        allocation.verify(plan, sha, grid(), forged, forged["sha256"])


def benchmark_inputs(labels=None):
    plan, sha = base()
    # Highest priority cases are mostly non-events; one event is
    # low-priority. This is a synthetic common-mode failure example.
    labels = labels if labels is not None else {
        "u0": "event", "u8": "event", "u3": "indeterminate"}
    rows = [{"unit_id": r["unit_id"], "source_sha256": r["source_sha256"],
             "label": labels.get(r["unit_id"], "non_event")}
            for r in plan["payload"]["frame"]]
    reference = benchmark.seal_reference(plan, sha, rows)
    seeds = ["22" * 32, "33" * 32, "44" * 32]
    spec = {
        "benchmark_id": "fixed-test",
        "reference_sha256": reference["sha256"],
        "seed_commitments": [audit.seed_commitment(s) for s in seeds],
        "unit_budget": 4,
        "baseline_policy_id": "random",
        "policies": [
            {"policy_id": "random", "kind": "probability_only",
             "strata": [{"stratum_id": "a", "sample_size": 2},
                        {"stratum_id": "b", "sample_size": 2}],
             "discovery_budget": 0},
            {"policy_id": "protected", "kind": "protected_plus_discovery",
             "strata": [{"stratum_id": "a", "sample_size": 1},
                        {"stratum_id": "b", "sample_size": 1}],
             "discovery_budget": 2},
            {"policy_id": "targeted", "kind": "priority_only",
             "strata": [], "discovery_budget": 4},
        ],
    }
    frozen = benchmark.freeze(plan, sha, spec)
    return (plan, sha, frozen, frozen["sha256"], reference, seeds), spec, rows


def test_matched_budgets_and_probability_only_inference():
    args, _, _ = benchmark_inputs()
    report = benchmark.analyze(*args)
    result = report["payload"]
    assert result["reference_counts"] == {
        "event": 2, "indeterminate": 1, "non_event": 7}
    assert result["seed_count"] == 3
    assert result["independent_clinical_frame_count"] == 1
    assert result["repeated_seeds_are_independent_clinical_observations"] is False
    for trial in result["trials"]:
        for row in trial["policies"]:
            assert sum(row["selected"].values()) == 4
            assert sum(row["unselected"].values()) == 6
            assert row["selected"]["event"] + row["unselected"]["event"] == 2
            assert row["selected"]["indeterminate"] + row["unselected"]["indeterminate"] == 1
            if row["policy_id"] == "targeted":
                assert row["selected_unit_ids"] == ["u6", "u7", "u8", "u9"]
                assert row["unselected"]["event"] == 1
                assert row["probability_inference"] is None
            else:
                assert row["probability_inference"] is not None
            assert row["decision_grade"] is False
    summary = {r["policy_id"]: r for r in result["descriptive_summary"]}
    assert frac(summary["targeted"]["known_events_missed"]["mean"]) == 1
    assert all(frac(v["mean"]) == 0 for v in summary["random"][
        "paired_deltas_vs_probability_baseline"].values())
    assert result["deployment_authorized"] is False
    assert benchmark.verify_report(*args, report, report["sha256"])


def test_reference_and_seed_order_invariance():
    args, spec, rows = benchmark_inputs()
    plan, sha, frozen, frozen_sha, reference, seeds = args
    reverse_reference = benchmark.seal_reference(plan, sha, list(reversed(rows)))
    spec["seed_commitments"].reverse()
    spec["policies"].reverse()
    assert reverse_reference == reference
    assert benchmark.freeze(plan, sha, spec) == frozen
    assert benchmark.analyze(*args) == benchmark.analyze(
        plan, sha, frozen, frozen_sha, reverse_reference, list(reversed(seeds)))


def test_reference_unknowns_are_not_dropped():
    args, _, _ = benchmark_inputs({f"u{i}": "indeterminate" for i in range(10)})
    out = benchmark.analyze(*args)["payload"]
    for trial in out["trials"]:
        for row in trial["policies"]:
            assert row["selected"]["indeterminate"] == 4
            assert row["unselected"]["indeterminate"] == 6
            assert row["known_event_capture"] is None
            assert [frac(v) for v in row[
                "possible_event_capture_range_conditional_on_events"]] == [0, 1]
            assert [frac(v) for v in row["unreviewed_event_rate_range"]] == [0, 1]
            if row["probability_inference"]:
                assert frac(row["probability_inference"]["conservative_upper_rate"]) == 1


def test_no_events_capture_is_undefined_not_perfect():
    args, _, _ = benchmark_inputs({})
    out = benchmark.analyze(*args)["payload"]
    assert out["reference_counts"]["event"] == 0
    for trial in out["trials"]:
        for row in trial["policies"]:
            assert row["known_event_capture"] is None
            assert row["possible_event_capture_range_conditional_on_events"] is None


def test_reference_and_policy_tampering_refused():
    args, spec, rows = benchmark_inputs()
    plan, sha, frozen, frozen_sha, reference, seeds = args
    with pytest.raises(audit.AuditError):
        benchmark.seal_reference(plan, sha, rows[:-1])
    modified = copy.deepcopy(rows)
    modified[0]["source_sha256"] = "0" * 64
    with pytest.raises(audit.AuditError):
        benchmark.seal_reference(plan, sha, modified)
    modified = copy.deepcopy(rows)
    modified[0]["label"] = "non_event"
    wrong_reference = benchmark.seal_reference(plan, sha, modified)
    with pytest.raises(audit.AuditError):
        benchmark.analyze(plan, sha, frozen, frozen_sha, wrong_reference, seeds)
    with pytest.raises(audit.AuditError):
        benchmark.analyze(plan, sha, frozen, frozen_sha, reference, seeds[:-1])
    with pytest.raises(audit.AuditError):
        benchmark.analyze(plan, sha, frozen, frozen_sha, reference,
                          [seeds[0], seeds[0], seeds[2]])
    changed = copy.deepcopy(spec)
    changed["policies"][1]["discovery_budget"] = 1
    with pytest.raises(audit.AuditError):
        benchmark.freeze(plan, sha, changed)
    changed = copy.deepcopy(spec)
    changed["baseline_policy_id"] = "targeted"
    with pytest.raises(audit.AuditError):
        benchmark.freeze(plan, sha, changed)


def test_benchmark_resealed_report_is_rejected():
    args, _, _ = benchmark_inputs()
    report = benchmark.analyze(*args)
    payload = copy.deepcopy(report["payload"])
    payload["independent_clinical_frame_count"] = 3
    forged = audit._seal(benchmark.REPORT_SCHEMA, payload)
    with pytest.raises(audit.AuditError):
        benchmark.verify_report(*args, forged, forged["sha256"])
