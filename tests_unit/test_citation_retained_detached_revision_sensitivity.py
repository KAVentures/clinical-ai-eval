"""Native detached sensitivity reports and independent margin checks."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_revision_bounds as b
from caeval import citation_retained_detached_revision_sensitivity as s
from caeval import citation_retained_detached_pair as pair
from caeval import citation_retained_reference_revision as native_revision
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_pair import native_exports


@pytest.fixture(scope="module", params=[
    ("matched", False), ("protected", False),
    ("matched", True), ("protected", True),
])
def example(request):
    scope, integrity = request.param
    selected = ["source_lineage"] + (["group_integrity"] if integrity else [])
    a, c = native_exports(scope, selected=selected)
    return a, c, s.report(*a, *c), integrity


def views(report):
    for view in report["payload"]["views"]:
        yield view["overall"]
        yield from view["by_arm"]


def domain_rows(report):
    for view in views(report):
        yield from view["domains"].values()


def test_reports_reuse_native_pair_and_preserve_scope(example):
    a, c, report, integrity = example
    p = report["payload"]
    assert p["native_pair_inspection_sha256"] == pair.inspect(*a, *c)["sha256"]
    assert p["previous_index_sha256"] == a[1]
    assert p["current_index_sha256"] == c[1]
    assert p["response_reference_margins_supplied"] is integrity
    assert p["both_detached_transports_inspected"]
    assert p["native_pair_constraints_checked"]
    assert not p["individual_reference_transitions_reconstructed"]
    assert not p["joint_transition_assignment_established"]
    assert not p["statistical_confidence_intervals_computed"]
    assert not p["clinical_validation"]
    assert not p["current_reference_selected_as_truth"]
    if p["scope"] == "protected":
        assert {v["partition"] for v in p["views"]} == {"qualification", "external"}
    else:
        assert [v["partition"] for v in p["views"]] == [None]


def test_every_domain_preserves_task_denominators_and_intersection(example):
    _, _, report, integrity = example
    for row in domain_rows(report):
        n = row["planned_task_count"]
        assert row["same_reference_commitment_task_count"] + row["different_reference_commitment_task_count"] == n
        base = b.intervals(row["marginal_only"])
        outer = b.intervals(row["combined_necessary_outer_count_ranges"])
        candidates = [b.intervals(x["stratified_count_ranges"]) for x in
                      row["by_fixed_evaluator_prediction"] + row["by_fixed_policy_route"]]
        per_response = row["by_response_reference_margins"]
        assert (per_response is not None) is integrity
        if per_response is not None:
            candidates.append(b.intervals(per_response["stratified_count_ranges"]))
        assert row["constraint_family_count"] == len(candidates) + 1
        for key, (lo, hi) in outer.items():
            assert 0 <= lo <= hi <= n
            assert base[key][0] <= lo <= hi <= base[key][1]
            for other in candidates:
                assert other[key][0] <= lo <= hi <= other[key][1]


def test_target_arms_are_disjoint_and_overall_not_wider_than_sum(example):
    _, _, report, _ = example
    for view in report["payload"]["views"]:
        overall = view["overall"]
        assert sum(row["planned_response_count"] for row in view["by_arm"]) == overall["planned_response_count"]
        for domain, row in overall["domains"].items():
            parts = [a["domains"][domain]["combined_necessary_outer_count_ranges"] for a in view["by_arm"]]
            summed = b.summed(parts)
            assert b.intervals(row["disjoint_arm_count_ranges"]) == summed
            for key, (lo, hi) in b.intervals(row["combined_necessary_outer_count_ranges"]).items():
                assert summed[key][0] <= lo <= hi <= summed[key][1]


def test_changed_commitments_are_not_identified_changed_labels(example):
    _, _, report, _ = example
    for view in views(report):
        assert view["same_reference_commitment_response_count"] + view["different_reference_commitment_response_count"] == view["known_task_roster_response_count"]
        assert view["known_task_roster_response_count"] + view["unknown_task_roster_response_count"] == view["planned_response_count"]
        for row in view["domains"].values():
            upper = row["combined_necessary_outer_count_ranges"]["event_count_ranges"]["any_label_changed"]["upper"]
            assert upper <= row["different_reference_commitment_task_count"]


def test_identical_snapshot_gives_zero_label_changes(example):
    a, _, _, _ = example
    result = s.report(*a, *a)
    for row in domain_rows(result):
        assert row["different_reference_commitment_task_count"] == 0
        assert row["marginal_only"]["identical_reference_commitment"]
        for x, y in b.PAIRS:
            interval = b.intervals(row["combined_necessary_outer_count_ranges"])["cell", x, y]
            if x != y:
                assert interval == (0, 0)


def test_reverse_comparison_transposes_all_outer_cell_bounds(example):
    a, c, report, _ = example
    reverse = s.report(*c, *a)
    for left, right in zip(domain_rows(report), domain_rows(reverse)):
        first = b.intervals(left["combined_necessary_outer_count_ranges"])
        second = b.intervals(right["combined_necessary_outer_count_ranges"])
        for x, y in b.PAIRS:
            assert first["cell", x, y] == second["cell", y, x]
        assert first["event", "unknown_to_determinate"] == second["event", "determinate_to_unknown"]


def test_fixed_prediction_strata_preserve_original_margins(example):
    _, _, report, _ = example
    for row in domain_rows(report):
        for model in row["by_fixed_evaluator_prediction"]:
            strata = model["fixed_prediction_strata"]
            assert tuple(x["fixed_outcome"] for x in strata) == s.aggregates.ev.PREDICTIONS
            assert sum(x["planned_task_count"] for x in strata) == row["planned_task_count"]
            for field in ("previous_reference_counts", "current_reference_counts"):
                assert {label: sum(x[field][label] for x in strata) for label in b.LABELS} == row["marginal_only"][field]
        for policy in row["by_fixed_policy_route"]:
            strata = policy["fixed_route_strata"]
            assert tuple(x["fixed_outcome"] for x in strata) == s.aggregates.routing.ROUTES
            assert sum(x["planned_task_count"] for x in strata) == row["planned_task_count"]


def test_replay_determinism_and_tamper_refusal(example):
    a, c, report, _ = example
    assert s.verify(*a, *c, report, report["sha256"]) == report
    altered = qual.seal(s.SCHEMA, dict(report["payload"], clinical_validation=True))
    with pytest.raises(ValueError, match="does not replay"):
        s.verify(*a, *c, altered, altered["sha256"])


def test_invalid_second_index_pin_refused_before_sensitivity_computation(example, monkeypatch):
    a, c, _, _ = example
    monkeypatch.setattr(s, "_from_verified", lambda *args: pytest.fail("unexpected sensitivity computation"))
    with pytest.raises(ValueError):
        s.report(*a, c[0], d("bad independent pin"), c[2])


def test_capacity_restriction_detects_impossible_label_changes():
    base = b.intervals(b.bounds(dict(zip(b.LABELS, [1, 0, 0])),
                                dict(zip(b.LABELS, [0, 1, 0]))))
    with pytest.raises(ValueError, match="changed reference commitment capacity"):
        s._restrict_changed_capacity(base, 0, 1)


def test_unknown_response_roster_is_not_zero_known_reference_tasks():
    row = {
        "unit_id": "u", "arm_id": "a", "group_id": "g",
        "reference_status": "task_roster_unknown", "reference_report_sha256": None,
        "planned_task_counts": None,
    }
    meta = s._cell_metadata([row], [row])
    assert meta["planned_response_count"] == 1
    assert meta["known_task_roster_response_count"] == 0
    assert meta["unknown_task_roster_response_count"] == 1
    assert meta["known_tasks_with_same_reference_commitment"] == {"coverage": 0, "source": 0}


def test_per_cell_margin_constraint_preserves_empty_known_roster():
    row = {"unit_id": "u", "arm_id": "a", "planned_task_counts": {"coverage": 0, "source": 0},
           "reference_status": "reference_not_supplied", "reference_report_sha256": None}
    margins = {d: {k: 0 for k in b.LABELS} for d in s.aggregates.ev.DOMAINS}
    supplement = {"unit_id": "u", "arm_id": "a", "reference_counts": {"binary_reference_counts": margins}}
    records = s._integrity_cell_bounds({("u", "a"): row}, {("u", "a"): row},
                                       "coverage", [supplement], [supplement])
    assert len(records) == 1
    assert records[0]["planned_task_count"] == 0


def test_conditioned_exact_counts_require_fixed_outcome_total():
    from collections import Counter
    old = Counter({("adverse", "flag"): 1})
    new = Counter({("adverse", "clear"): 1})
    with pytest.raises(ValueError, match="different task counts"):
        s._conditioned(old, new, s.aggregates.ev.PREDICTIONS, False)
