"""Bounded joint aggregate diagnostics over retained native sensitivity receipts."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_revision_bounds as bounds
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_detached_joint_diagnostic as joint
from caeval import citation_retained_detached_sensitivity_structure as structure
from caeval import citation_retained_detached_transport_constraints as transport
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_pair import native_exports


@pytest.fixture(scope="module", params=["matched", "protected"])
def value(request):
    a, b = native_exports(request.param, selected=["group_integrity"])
    return sensitivity.report(*a, *b)


def report(value, per=1000, total=10000, **kwargs):
    spec = joint.freeze_spec(per, total)
    return joint.report(value, value["sha256"], spec, spec["sha256"], **kwargs)


def all_domains(result):
    for view in result["payload"]["views"]:
        yield from view["domains"]


def all_diagnostics(result):
    for row in all_domains(result):
        yield row["overall_diagnostic"]
        for arm in row["by_arm"]:
            yield arm["diagnostic"]


def test_joint_diagnostic_reuses_structure_without_native_transport_reads(value, monkeypatch):
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("unexpected native transport read"))
    result = report(value)
    p = result["payload"]
    assert p["all_aggregate_cell_boxes_feasible"]
    assert p["aggregate_views_checked"] == len(list(all_diagnostics(result)))
    assert sum(p["enumeration_status_counts"].values()) == p["aggregate_views_checked"]
    assert p["enumeration_nodes_consumed"] + p["enumeration_nodes_remaining"] == p["total_enumeration_node_budget"]
    assert p["sensitivity_sha256"] == value["sha256"]
    assert not p["joint_arm_and_overall_table_assignment_established"]
    assert not p["overlapping_evaluator_and_policy_strata_jointly_reconstructed"]
    assert not p["native_transports_independently_inspected"]
    assert not p["clinical_validation"]
    assert p["classification"] == "restricted_research_metadata"


def test_reconciled_aggregate_bounds_never_widen_original_scalar_ranges(value):
    result = report(value)
    expected = {(v["partition"], d): row for v in value["payload"]["views"]
                for d, row in v["overall"]["domains"].items()}
    for view in result["payload"]["views"]:
        for row in view["domains"]:
            n = row["planned_task_count"]
            original = bounds.intervals(expected[view["partition"], row["domain"]]["combined_necessary_outer_count_ranges"])
            tightened = bounds.intervals(row["reconciled_necessary_outer_count_ranges"])
            summed = bounds.intervals(row["disjoint_arm_necessary_count_ranges"])
            for key, (lo, hi) in tightened.items():
                assert 0 <= lo <= hi <= n
                assert original[key][0] <= lo <= hi <= original[key][1]
                assert summed[key][0] <= lo <= hi <= summed[key][1]
            assert not row["joint_arm_and_overall_table_assignment_established"]


def test_all_aggregate_enumerations_can_complete_without_clinical_claim(value):
    result = report(value, per=100000, total=200000)
    assert result["payload"]["all_aggregate_searches_completed"]
    for row in all_diagnostics(result):
        assert row["enumeration"]["status"] == "completed"
        assert row["enumeration"]["feasible_aggregate_table_count"] >= 1
        assert row["all_disclosed_aggregate_constraints_jointly_feasible"] is True
        assert not row["individual_task_assignments_reconstructed"]


def test_bounds_only_spec_never_claims_completed_joint_search(value):
    result = report(value, per=0, total=100)
    p = result["payload"]
    assert p["enumeration_status_counts"]["not_requested"] == p["aggregate_views_checked"]
    assert p["enumeration_nodes_consumed"] == 0
    assert not p["all_aggregate_searches_completed"]
    for row in all_diagnostics(result):
        assert row["enumeration"]["exact_scalar_count_ranges"] is None
        assert row["all_disclosed_aggregate_constraints_jointly_feasible"] is None


def test_zero_global_budget_means_bounds_only(value):
    result = report(value, per=1000, total=0)
    assert result["payload"]["enumeration_nodes_consumed"] == 0
    assert result["payload"]["enumeration_status_counts"]["not_requested"] == result["payload"]["aggregate_views_checked"]


def test_global_budget_exhaustion_preserves_later_outer_ranges(value):
    result = report(value, per=1000, total=1)
    p = result["payload"]
    assert p["enumeration_nodes_consumed"] == 1
    assert p["enumeration_nodes_remaining"] == 0
    assert p["enumeration_status_counts"]["node_budget_exhausted"] == 1
    assert p["enumeration_status_counts"]["global_budget_exhausted"] == p["aggregate_views_checked"] - 1
    for row in all_diagnostics(result):
        assert row["enumeration"]["exact_scalar_count_ranges"] is None
        assert row["cell_box_feasible"]


def test_per_view_budget_does_not_consume_unneeded_global_budget(value):
    result = report(value, per=1, total=1000)
    p = result["payload"]
    assert p["enumeration_status_counts"]["node_budget_exhausted"] == p["aggregate_views_checked"]
    assert p["enumeration_nodes_consumed"] == p["aggregate_views_checked"]
    assert p["enumeration_nodes_remaining"] == 1000 - p["aggregate_views_checked"]


def test_spec_and_receipt_replay_exactly(value):
    spec = joint.freeze_spec(100, 1000)
    original = joint.report(value, value["sha256"], spec, spec["sha256"])
    assert joint.verify(value, value["sha256"], spec, spec["sha256"],
                        original, original["sha256"]) == original
    different = joint.freeze_spec(100, 1001)
    with pytest.raises(ValueError, match="different inputs"):
        joint.verify(value, value["sha256"], different, different["sha256"],
                     original, original["sha256"])


@pytest.mark.parametrize("per,total", [
    (True, 1), (-1, 1), (1.0, 1), (1, True), (1, -1), (1, 1.0),
    (transport.MAX_ENUMERATION_NODES + 1, 1),
    (1, joint.MAX_TOTAL_ENUMERATION_NODES + 1),
])
def test_spec_bounds_are_strict(per, total):
    with pytest.raises(ValueError):
        joint.freeze_spec(per, total)


def test_resealed_spec_cannot_disable_bounds_only_safeguard(value):
    good = joint.freeze_spec()
    p = dict(good["payload"], bounds_only_when_budget_exhausted=False)
    bad = qual.seal(joint.SPEC, p)
    with pytest.raises(ValueError, match="specification differs"):
        joint.report(value, value["sha256"], bad, bad["sha256"])


@pytest.mark.parametrize("flag", [
    "clinical_validation", "decision_grade", "deployment_authorized",
    "joint_arm_and_overall_table_assignment_established",
    "native_transports_independently_inspected",
    "response_reference_projection_independently_recomputed",
])
def test_prior_diagnostic_authority_checked_before_aggregate_computation(value, flag, monkeypatch):
    spec = joint.freeze_spec(0, 0)
    original = joint.report(value, value["sha256"], spec, spec["sha256"])
    bad = qual.seal(joint.SCHEMA, dict(original["payload"], **{flag: True}))
    monkeypatch.setattr(joint, "report", lambda *args, **kw: pytest.fail("unexpected aggregate computation"))
    with pytest.raises(ValueError, match="unestablished authority"):
        joint.verify(value, value["sha256"], spec, spec["sha256"], bad, bad["sha256"])


def test_structurally_invalid_sensitivity_cannot_reach_transport_solver(value, monkeypatch):
    changed = copy.deepcopy(value["payload"])
    changed["views"][0]["overall"]["planned_response_count"] += 1
    bad = qual.seal(sensitivity.SCHEMA, changed)
    monkeypatch.setattr(transport, "analyze", lambda *a, **kw: pytest.fail("unexpected solver call"))
    with pytest.raises(ValueError):
        report(bad)


def test_independent_index_associations_are_preserved(value):
    p = value["payload"]
    expected = {key: p[key] for key in ("previous_index_sha256", "current_index_sha256")}
    result = report(value, per=0, total=0, expected_indexes=expected)
    assert result["payload"]["independently_supplied_index_commitments_matched"]
    with pytest.raises(ValueError):
        report(value, expected_indexes=dict(expected, previous_index_sha256=d("other")))


def test_wrong_diagnostic_count_is_refused_even_when_input_pins_match(value):
    spec = joint.freeze_spec(0, 0)
    original = joint.report(value, value["sha256"], spec, spec["sha256"])
    changed = qual.seal(joint.SCHEMA, dict(original["payload"], aggregate_views_checked=99))
    with pytest.raises(ValueError, match="does not replay"):
        joint.verify(value, value["sha256"], spec, spec["sha256"], changed, changed["sha256"])
