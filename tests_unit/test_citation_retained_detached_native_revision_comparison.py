"""Native exact reference revisions must lie within detached scalar bounds."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_native_revision_comparison as compare
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot


@pytest.fixture(scope="module", params=["matched", "protected"])
def example(request):
    common, refs, pin, _ = prepare(request.param, selected=["group_integrity"])
    old = snapshot(common, dict(refs, evidence=[]), pin)
    new = snapshot(common, refs, pin)
    manifest, prepared = common[1], common[3]
    rows = []
    for item in (old, new):
        files = export._project(manifest, prepared, item["attachment"], item["result"])
        index = export._index(manifest, prepared, item["attachment"], item["result"], files)
        rows.append((index, index["sha256"], files))
    a, b = rows
    value = sensitivity.report(*a, *b)
    change = bundle.compare_references(*common, old, new)
    return value, change, a, b


def args(example):
    value, change, a, b = example
    return value, value["sha256"], change, change["sha256"], a[0], a[1], b[0], b[1]


def mutate(value, change):
    p = copy.deepcopy(value["payload"])
    change(p)
    return qual.seal(value["schema"], p)


def mutate_revision(change, fn):
    def edit(p):
        p["revision_report"] = mutate(p["revision_report"], fn)
    return mutate(change, edit)


def active(p):
    views = p["by_partition"] if "by_partition" in p else [p]
    return next(v for v in views if v["overall"]["known_task_roster_response_count"])


def domain(p):
    return next(x for x in active(p)["overall"]["domains"].values() if x["planned_task_count"])


def test_actual_native_exact_matrices_lie_within_detached_bounds(example, monkeypatch):
    value, change, a, b = example
    monkeypatch.setattr(bundle, "compare_references", lambda *args: pytest.fail("native raw revision replayed"))
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport opened"))
    result = compare.inspect(*args(example))
    p = result["payload"]
    assert p["sensitivity_sha256"] == value["sha256"]
    assert p["native_change_sha256"] == change["sha256"]
    assert p["native_revision_sha256"] == change["payload"]["revision_report"]["sha256"]
    assert p["previous_index_sha256"] == a[1]
    assert p["current_index_sha256"] == b[1]
    assert p["disclosed_native_exact_matrices_within_detached_bounds"]
    assert p["native_exact_revision_arithmetic_recomputed"]
    assert p["exact_scalar_range_checks"] > 0
    assert p["exact_scalar_range_checks"] == sum(x["exact_scalar_range_checks"] for x in p["views"])
    assert not p["native_transports_independently_inspected"]
    assert not p["original_native_revision_independently_replayed"]
    assert not p["native_child_and_group_projections_independently_recomputed"]
    assert not p["clinical_validation"]
    assert not p["deployment_authorized"]
    assert compare.verify(*args(example), result, result["sha256"]) == result


def test_exact_native_revision_scope_does_not_pool_partitions(example):
    result = compare.inspect(*args(example))["payload"]
    if result["scope"] == "matched":
        assert [x["partition"] for x in result["views"]] == [None]
    else:
        assert {x["partition"] for x in result["views"]} == {"qualification", "external"}
    assert not result["qualification_and_external_pooled"]


@pytest.mark.parametrize("field", ["input_manifest_sha256", "prepared_sha256",
                                  "previous_result_sha256", "current_result_sha256"])
def test_wrapper_must_bind_original_frozen_study_and_results(example, field):
    value, change, a, b = example
    bad = mutate(change, lambda p: p.update({field: d("different")}))
    with pytest.raises(ValueError):
        compare.inspect(*args((value, bad, a, b)))


@pytest.mark.parametrize("field", ["previous_report_sha256", "current_report_sha256",
                                  "pre_reference_artifact_lock_sha256"])
def test_native_revision_must_bind_original_index_native_commitments(example, field):
    value, change, a, b = example
    bad = mutate_revision(change, lambda p: p.update({field: d("different")}))
    with pytest.raises(ValueError):
        compare.inspect(*args((value, bad, a, b)))


@pytest.mark.parametrize("field", ["clinical_validation", "current_reference_selected_as_truth",
                                  "previous_reference_superseded", "deployment_authorized"])
def test_native_wrapper_authority_cannot_be_promoted(example, field):
    value, change, a, b = example
    bad = mutate(change, lambda p: p.update({field: True}))
    with pytest.raises(ValueError, match="unestablished authority"):
        compare.inspect(*args((value, bad, a, b)))


def test_native_revision_authority_boundary_is_recomputed(example):
    value, change, a, b = example
    bad = mutate_revision(change, lambda p: p.update(population_inference=True))
    with pytest.raises(ValueError, match="authority boundary"):
        compare.inspect(*args((value, bad, a, b)))


def test_native_exact_transition_count_tamper_refused(example):
    value, change, a, b = example
    def edit(p):
        domain(p)["reference_transition_counts"][0]["count"] += 1
    bad = mutate_revision(change, edit)
    with pytest.raises(ValueError):
        compare.inspect(*args((value, bad, a, b)))


def test_native_transition_coordinate_order_refused(example):
    value, change, a, b = example
    bad = mutate_revision(change, lambda p: domain(p)["reference_transition_counts"].reverse())
    with pytest.raises(ValueError, match="coordinate order"):
        compare.inspect(*args((value, bad, a, b)))


def test_native_exact_event_counts_recompute_from_matrix(example):
    value, change, a, b = example
    def edit(p):
        row = domain(p)
        row["changed_binary_label_count"] += 1
    bad = mutate_revision(change, edit)
    with pytest.raises(ValueError, match="arithmetic differs"):
        compare.inspect(*args((value, bad, a, b)))


def test_conditioned_native_matrix_requires_fixed_outcome_order(example):
    value, change, a, b = example
    def edit(p):
        row = domain(p)["by_fixed_evaluator_prediction"][0]
        row["predictions"].reverse()
    bad = mutate_revision(change, edit)
    with pytest.raises(ValueError, match="fixed outcome order"):
        compare.inspect(*args((value, bad, a, b)))


def test_conditioned_native_matrix_cannot_hide_reference_count_change(example):
    value, change, a, b = example
    def edit(p):
        row = domain(p)["by_fixed_policy_route"][0]["routes"][0]
        row["current_reference_counts"]["unknown"] += 1
    bad = mutate_revision(change, edit)
    with pytest.raises(ValueError, match="arithmetic differs"):
        compare.inspect(*args((value, bad, a, b)))


def test_native_exact_revision_wrong_index_pin_refused(example):
    values = list(args(example))
    values[-1] = d("wrong pin")
    with pytest.raises(ValueError):
        compare.inspect(*values)


def test_exact_matrix_outside_necessary_interval_is_rejected():
    from collections import Counter
    from caeval import citation_retained_detached_revision_bounds as b
    matrix = Counter({("adverse", "nonadverse"): 1})
    projection = b.intervals(b.bounds(
        {"adverse": 1, "nonadverse": 0, "unknown": 0},
        {"adverse": 0, "nonadverse": 1, "unknown": 0}))
    assert compare._within(matrix, projection) == len(b.PAIRS) + len(b.EVENTS)
    projection["event", "any_label_changed"] = (0, 0)
    with pytest.raises(ValueError, match="outside detached necessary range"):
        compare._within(matrix, projection)


def test_structural_comparison_receipt_cannot_claim_independent_native_replay(example):
    result = compare.inspect(*args(example))
    bad = mutate(result, lambda p: p.update(original_native_revision_independently_replayed=True))
    with pytest.raises(ValueError, match="does not replay"):
        compare.verify(*args(example), bad, bad["sha256"])
