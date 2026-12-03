"""Reviewer projection contract against native synthetic dossier fixtures."""
from collections import Counter

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_revision_bounds as bounds
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_review as review
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal
from tests_unit.test_citation_retained_detached_workflow_continuity import dossier, sequence, optional_changes


@pytest.fixture(scope="module")
def result(sequence):
    _, current = sequence
    return current, review.review(*current)


def pairs(value):
    return value["payload"]["by_adjacent_pair"]


def rows(value):
    for pair in pairs(value):
        for row in pair["views"]:
            yield pair, row


def domains(value):
    for pair, row in rows(value):
        for domain in row["domains"]:
            yield pair, row, domain


def test_reviewer_projection_replays_every_selected_metadata_calculation(result, monkeypatch):
    current, value = result
    monkeypatch.setattr(export, "inspect", lambda *a: pytest.fail("native transport opened"))
    assert review.review(*current) == value
    assert review.verify(*current, value, value["sha256"]) == value
    p = value["payload"]
    assert p["workflow_index_sha256"] == current[1]
    assert p["workflow_plan_sha256"] == current[3]
    assert p["workflow_report_sha256"] == current[4]["report"]["sha256"]
    assert p["history_sha256"] == current[4]["history"]["sha256"]
    assert p["sensitivity_history_sha256"] == current[4]["sensitivity_history"]["sha256"]
    assert p["all_selected_metadata_calculations_independently_replayed"]
    assert all(p[k] is False for k in review.FLAGS)
    assert p["classification"] == "restricted_research_metadata"


def test_reviewer_projection_preserves_every_declared_pair_occurrence(result):
    current, value = result
    p = value["payload"]
    assert p["declared_snapshot_count"] == 4
    assert p["adjacent_pair_count"] == 3
    assert p["distinct_ordered_pair_count"] == 2
    assert [r["position"] for r in pairs(value)] == [1, 2, 3]
    assert [r["first_ordered_pair_position"] for r in pairs(value)] == [1, 2, 1]
    assert [r["repeated_ordered_pair"] for r in pairs(value)] == [False, False, True]
    a, _, b = pairs(value)
    assert a["views"] == b["views"]
    assert a["sensitivity_sha256"] == b["sensitivity_sha256"]


def test_partition_and_arm_roster_remain_unpooled(result):
    current, value = result
    for pair in pairs(value):
        partitions = {row["partition"] for row in pair["views"]}
        if value["payload"]["scope"] == "protected":
            assert partitions == {"external", "qualification"}
        else:
            assert partitions == {None}
        for part in partitions:
            selected = [r for r in pair["views"] if r["partition"] == part]
            overall = [r for r in selected if r["arm_id"] is None]
            arms = [r for r in selected if r["arm_id"] is not None]
            assert len(overall) == 1
            assert len(arms) == len({r["arm_id"] for r in arms})
            for field in review.RESPONSE_FIELDS[:5]:
                assert overall[0]["response_denominators"][field] == sum(r["response_denominators"][field] for r in arms)


def test_response_unknown_roster_and_semantic_unknown_labels_are_not_conflated(result):
    _, value = result
    for pair, row in rows(value):
        meta = row["response_denominators"]
        assert meta["planned_response_count"] == meta["known_task_roster_response_count"] + meta["unknown_task_roster_response_count"]
        assert meta["known_task_roster_response_count"] == meta["same_reference_commitment_response_count"] + meta["different_reference_commitment_response_count"]
        for field in ("previous_reference_status_counts", "current_reference_status_counts"):
            assert sum(meta[field].values()) == meta["planned_response_count"]
            assert meta[field].get("task_roster_unknown", 0) == meta["unknown_task_roster_response_count"]
        if meta["unknown_task_roster_response_count"]:
            assert "unknown_response_task_roster" in row["declared_evidence_gaps"]
        for domain in row["domains"]:
            for side in ("previous_reference_counts", "current_reference_counts"):
                assert set(domain[side]) == set(bounds.LABELS)
                assert sum(domain[side].values()) == domain["planned_semantic_task_count"]
            assert not domain["independent_encounter_denominator_available"]
            assert not domain["clinical_failure_rate_available"]


def test_all_event_ranges_equal_canonical_source_sensitivity_projections(result):
    current, value = result
    files = current[4]
    for pair, row, domain in domains(value):
        source = files["sensitivity_{:02d}".format(pair["position"])]["payload"]
        view = next(v for v in source["views"] if v["partition"] == row["partition"])
        arm = row["arm_id"]
        summary = view["overall"] if arm is None else next(a for a in view["by_arm"] if a["arm_id"] == arm)
        original = summary["domains"][domain["domain"]]
        assert domain["marginal_only_event_count_ranges"] == original["marginal_only"]["event_count_ranges"]
        assert domain["necessary_outer_event_count_ranges"] == original["combined_necessary_outer_count_ranges"]["event_count_ranges"]
        assert domain["same_reference_commitment_task_count"] == original["same_reference_commitment_task_count"]
        assert domain["different_reference_commitment_task_count"] == original["different_reference_commitment_task_count"]


def test_history_projection_preserves_endpoint_and_repeated_change_bounds(result):
    current, value = result
    source = current[4]["sensitivity_history"]["payload"]
    for row in value["payload"]["historical_views"]:
        view = next(v for v in source["views"] if v["partition"] == row["partition"])
        arm = row["arm_id"]
        summary = view["overall"] if arm is None else next(a for a in view["by_arm"] if a["arm_id"] == arm)
        for domain in row["domains"]:
            original = summary["domains"][domain["domain"]]
            assert domain["endpoint_marginal_only_event_count_ranges"] == original["endpoint_marginal_only"]["event_count_ranges"]
            assert domain["repeated_transition_event_count_ranges"] == original["repeated_transition_event_count_ranges"]
            assert domain["tasks_ever_changing_label_necessary_outer_range"] == original["tasks_ever_changing_label_necessary_outer_range"]
            assert domain["task_transition_instance_count"] == domain["planned_semantic_task_count"] * domain["adjacent_comparison_count"]
            assert not domain["joint_task_trajectory_established"]


def test_unselected_optional_analyses_are_visible_not_zero_or_pass(optional_changes):
    value = review.review(*optional_changes["none"])
    for pair, row, domain in domains(value):
        j = domain["joint_diagnostic"]
        assert j["status"] == "not_selected"
        assert all(v is None for k, v in j.items() if k != "status")
        assert "native_exact_matrix_comparison_not_supplied" in row["declared_evidence_gaps"]
        assert "joint_aggregate_search_not_selected:" + domain["domain"] in row["declared_evidence_gaps"]
        assert pair["native_exact_scalar_range_checks"] is None


def test_bounds_only_joint_run_has_necessary_ranges_but_no_exact_table_count(optional_changes):
    value = review.review(*optional_changes["joint"])
    for pair, row, domain in domains(value):
        j = domain["joint_diagnostic"]
        assert j["status"] == "not_requested"
        assert j["flow_necessary_event_count_ranges"] is not None
        assert j["exact_scalar_event_count_ranges"] is None
        assert j["feasible_aggregate_table_count"] is None
        assert j["nodes_visited"] == 0
        assert "joint_aggregate_search_not_requested:" + domain["domain"] in row["declared_evidence_gaps"]
        if row["arm_id"] is None:
            assert j["reconciled_necessary_event_count_ranges"] is not None
        else:
            assert j["reconciled_necessary_event_count_ranges"] is None


def test_native_exact_checks_do_not_remove_scientific_evidence_gaps(optional_changes):
    value = review.review(*optional_changes["exact"])
    for pair, row in rows(value):
        assert pair["native_exact_scalar_range_checks"] > 0
        assert "native_exact_matrix_comparison_not_supplied" not in row["declared_evidence_gaps"]
        assert "original_scientific_replay_not_established" in row["declared_evidence_gaps"]
        assert "clinical_validation_not_established" in row["declared_evidence_gaps"]
        assert "independent_encounter_denominator_unavailable" in row["declared_evidence_gaps"]


def test_coverage_counts_unique_pair_views_not_repeated_positions(result):
    _, value = result
    counts, gaps = Counter(), Counter()
    unique_views = 0
    for pair, row in rows(value):
        if pair["repeated_ordered_pair"]:
            continue
        unique_views += 1
        gaps.update(row["declared_evidence_gaps"])
        counts.update(d["joint_diagnostic"]["status"] for d in row["domains"])
    c = value["payload"]["coverage"]
    assert c["distinct_ordered_pair_view_count"] == unique_views
    assert c["distinct_ordered_pair_domain_view_count"] == sum(counts.values())
    assert c["joint_diagnostic_domain_view_status_counts"] == {s: counts[s] for s in review.JOINT_STATES}
    assert c["evidence_gap_view_counts"] == dict(gaps)
    assert c["view_counts_are_not_independent_encounters"]


def test_wrong_dossier_pin_refuses_before_projection(sequence, monkeypatch):
    _, current = sequence
    monkeypatch.setattr(review, "_pairs", lambda *a: pytest.fail("projection ran"))
    changed = list(current)
    changed[1] = d("wrong")
    with pytest.raises(ValueError):
        review.review(*changed)


def test_mutated_source_member_refuses_before_projection(sequence, monkeypatch):
    _, current = sequence
    changed = dict(current[4])
    changed["report"] = reseal(changed["report"], lambda p: p.update(clinical_validation=True))
    monkeypatch.setattr(review, "_pairs", lambda *a: pytest.fail("projection ran"))
    with pytest.raises(ValueError):
        review.review(*current[:4], changed)


@pytest.mark.parametrize("flag", review.FLAGS)
def test_resealed_prior_projection_authority_claim_refuses_before_replay(result, monkeypatch, flag):
    current, value = result
    forged = reseal(value, lambda p: p.update({flag: True}))
    monkeypatch.setattr(review, "review", lambda *a: pytest.fail("unexpected replay"))
    with pytest.raises(ValueError, match="unestablished authority"):
        review.verify(*current, forged, forged["sha256"])


def test_resealed_projection_cannot_change_count_or_remove_gaps(result):
    current, value = result
    for mutate in (
        lambda p: p.update(declared_snapshot_count=999),
        lambda p: p["by_adjacent_pair"][0]["views"][0].update(declared_evidence_gaps=[]),
        lambda p: p["historical_views"].pop(),
    ):
        changed = reseal(value, mutate)
        with pytest.raises(ValueError, match="does not reproduce"):
            review.verify(*current, changed, changed["sha256"])


def test_output_budget_fails_closed(sequence, monkeypatch):
    _, current = sequence
    monkeypatch.setattr(review, "LIMIT", 1)
    with pytest.raises(ValueError, match="review projection byte budget"):
        review.review(*current)


def test_exact_native_matrices_expose_only_aggregate_counts_and_preserve_range_membership(optional_changes):
    current = optional_changes["exact"]
    value = review.review(*current)
    for pair, row, domain in domains(value):
        matrix = domain["disclosed_exact_native_matrix"]
        assert matrix is not None
        assert matrix["planned_semantic_task_count"] == domain["planned_semantic_task_count"]
        assert matrix["previous_reference_counts"] == domain["previous_reference_counts"]
        assert matrix["current_reference_counts"] == domain["current_reference_counts"]
        assert sum(r["count"] for r in matrix["exact_transition_counts"]) == domain["planned_semantic_task_count"]
        assert [(r["previous"], r["current"]) for r in matrix["exact_transition_counts"]] == list(bounds.PAIRS)
        for event, count in matrix["exact_event_counts"].items():
            allowed = domain["necessary_outer_event_count_ranges"][event]
            assert allowed["lower"] <= count <= allowed["upper"]
        assert not matrix["original_native_revision_independently_replayed"]
        assert set(matrix) == {"planned_semantic_task_count", "previous_reference_counts", "current_reference_counts",
                               "exact_transition_counts", "exact_event_counts", "original_native_revision_independently_replayed"}


def test_missing_native_comparison_keeps_exact_counts_null_not_zero(optional_changes):
    value = review.review(*optional_changes["none"])
    for _, _, domain in domains(value):
        assert domain["disclosed_exact_native_matrix"] is None
        for key in ("by_fixed_evaluator_prediction", "by_fixed_policy_route"):
            for conditioned in domain[key]:
                for stratum in conditioned["strata"]:
                    assert stratum["disclosed_exact_native_matrix"] is None


def test_conditioned_exact_counts_reconcile_with_each_individual_aggregate_view(optional_changes):
    value = review.review(*optional_changes["exact"])
    for _, _, domain in domains(value):
        exact = domain["disclosed_exact_native_matrix"]
        expected = {(r["previous"], r["current"]): r["count"] for r in exact["exact_transition_counts"]}
        for key, count_key in (("by_fixed_evaluator_prediction", "fixed_evaluator_stratification_count"),
                               ("by_fixed_policy_route", "fixed_policy_stratification_count")):
            assert len(domain[key]) == domain[count_key]
            for conditioned in domain[key]:
                assert not conditioned["overlapping_outcome_strata_jointly_reconstructed"]
                assert sum(r["planned_semantic_task_count"] for r in conditioned["strata"]) == domain["planned_semantic_task_count"]
                counts = Counter()
                for stratum in conditioned["strata"]:
                    matrix = stratum["disclosed_exact_native_matrix"]
                    assert matrix is not None
                    counts.update({(r["previous"], r["current"]): r["count"] for r in matrix["exact_transition_counts"]})
                    for name, count in matrix["exact_event_counts"].items():
                        bound = stratum["necessary_event_count_ranges"][name]
                        assert bound["lower"] <= count <= bound["upper"]
                assert all(counts[cell] == expected[cell] for cell in bounds.PAIRS)


def test_conditioned_margins_and_ids_match_native_sensitivity_source(result):
    current, value = result
    for pair, row, domain in domains(value):
        source = current[4]["sensitivity_{:02d}".format(pair["position"])]["payload"]
        view = next(v for v in source["views"] if v["partition"] == row["partition"])
        arm = row["arm_id"]
        summary = view["overall"] if arm is None else next(a for a in view["by_arm"] if a["arm_id"] == arm)
        original = summary["domains"][domain["domain"]]
        for key, ident, roster_field in (
            ("by_fixed_evaluator_prediction", "evaluator_id", "fixed_prediction_strata"),
            ("by_fixed_policy_route", "policy_id", "fixed_route_strata"),
        ):
            assert [r[ident] for r in domain[key]] == [r[ident] for r in original[key]]
            for a, b in zip(domain[key], original[key]):
                assert a["stratified_necessary_event_count_ranges"] == b["stratified_count_ranges"]["event_count_ranges"]
                for x, y in zip(a["strata"], b[roster_field]):
                    assert x["fixed_outcome"] == y["fixed_outcome"]
                    assert x["previous_reference_counts"] == y["previous_reference_counts"]
                    assert x["current_reference_counts"] == y["current_reference_counts"]
                    assert x["necessary_event_count_ranges"] == y["event_count_ranges"]
