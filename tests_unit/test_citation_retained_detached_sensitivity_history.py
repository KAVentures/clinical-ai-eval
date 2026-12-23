"""Pinned adjacent sensitivity receipts preserve shared snapshot margins."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_detached_sensitivity_history as diagnostics
from caeval import citation_retained_detached_sensitivity_structure as structure
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_pair import native_exports


@pytest.fixture(scope="module", params=["matched", "protected"])
def example(request):
    a, b = native_exports(request.param, selected=["group_integrity", "source_lineage"])
    prefix = history.inspect([a, b])
    anchor = {"position": 2, "checkpoint_sha256": prefix["payload"]["latest_checkpoint_sha256"]}
    h = history.inspect([a, b, a, b], anchor=anchor)
    first, reverse = sensitivity.report(*a, *b), sensitivity.report(*b, *a)
    items = [(first, first["sha256"]), (reverse, reverse["sha256"]), (first, first["sha256"])]
    return h, items, a, b, anchor


def inspect(example, **kwargs):
    h, items, _, _, _ = example
    return diagnostics.inspect(h, h["sha256"], items, **kwargs)


def mutate(receipt, fn):
    p = copy.deepcopy(receipt["payload"])
    fn(p)
    return qual.seal(receipt["schema"], p)


def rows(result):
    for view in result["payload"]["views"]:
        yield view["overall"]
        yield from view["by_arm"]


def domains(result):
    for row in rows(result):
        yield from row["domains"].values()


def test_history_receipts_link_to_each_ordered_native_pair(example, monkeypatch):
    h, items, a, b, anchor = example
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport opened"))
    result = inspect(example, expected_checkpoint=anchor)
    p = result["payload"]
    assert p["history_sha256"] == h["sha256"]
    assert p["latest_checkpoint_sha256"] == h["payload"]["latest_checkpoint_sha256"]
    assert p["snapshot_count"] == 4
    assert p["adjacent_sensitivity_count"] == 3
    assert p["distinct_ordered_sensitivity_pair_count"] == 2
    assert p["distinct_index_count"] == 2
    assert p["distinct_reference_attachment_count"] == 2
    assert p["adjacent_native_pair_commitments_matched"]
    assert p["revisited_disclosed_snapshot_margins_consistent"]
    assert p["independently_supplied_checkpoint_matched"]
    assert not p["native_transports_independently_inspected"]
    assert not p["joint_task_trajectory_established"]
    assert not p["statistical_confidence_intervals_computed"]
    assert all(p[k] is False for k in history.FALSE_FLAGS)
    assert diagnostics.verify(h, h["sha256"], items, result, result["sha256"],
                              expected_checkpoint=anchor) == result


def test_revisited_snapshot_side_commitments_are_direction_independent(example):
    result = inspect(example)["payload"]
    a, b, c = result["snapshot_side_commitments"]
    assert a["previous_side_sha256"] == b["current_side_sha256"] == c["previous_side_sha256"]
    assert a["current_side_sha256"] == b["previous_side_sha256"] == c["current_side_sha256"]
    assert a["sensitivity_sha256"] == c["sensitivity_sha256"]


def test_transition_instances_do_not_inflate_unique_task_denominator(example):
    result = inspect(example)
    for row in domains(result):
        n = row["planned_task_count"]
        assert row["adjacent_comparison_count"] == 3
        assert row["task_transition_instance_count"] == 3 * n
        ever = row["tasks_ever_changing_label_necessary_outer_range"]
        assert 0 <= ever["lower"] <= ever["upper"] <= n
        repeated = row["repeated_transition_event_count_ranges"]["any_label_changed"]
        assert 0 <= repeated["lower"] <= repeated["upper"] <= 3*n
        assert ever["upper"] <= repeated["upper"]
        assert not row["joint_task_trajectory_established"]


def test_repeated_change_ranges_reconcile_with_disjoint_arms(example):
    result = inspect(example)
    for view in result["payload"]["views"]:
        for domain, row in view["overall"]["domains"].items():
            parts = [a["domains"][domain] for a in view["by_arm"]]
            assert sum(x["planned_task_count"] for x in parts) == row["planned_task_count"]
            for name, total in row["repeated_transition_event_count_ranges"].items():
                lows = sum(x["repeated_transition_event_count_ranges"][name]["lower"] for x in parts)
                highs = sum(x["repeated_transition_event_count_ranges"][name]["upper"] for x in parts)
                assert lows <= total["lower"] <= total["upper"] <= highs


def test_same_endpoint_reference_does_not_erase_intermediate_changes(example):
    _, items, a, b, _ = example
    h = history.inspect([a, b, a])
    result = diagnostics.inspect(h, h["sha256"], items[:2])
    for row in domains(result):
        assert row["endpoint_reference_attachment_identical"]
        endpoint = row["endpoint_marginal_only"]["event_count_ranges"]["any_label_changed"]
        assert endpoint == {"lower": 0, "upper": 0}
        repeated = row["repeated_transition_event_count_ranges"]["any_label_changed"]
        assert repeated["lower"] >= 0
    assert any(row["repeated_transition_event_count_ranges"]["any_label_changed"]["lower"] > 0
               for row in domains(result))


def test_history_scope_preserves_protected_partitions(example):
    result = inspect(example)["payload"]
    if result["scope"] == "matched":
        assert [x["partition"] for x in result["views"]] == [None]
    else:
        assert {x["partition"] for x in result["views"]} == {"qualification", "external"}
    assert not result["qualification_and_external_pooled"]


def test_missing_or_extra_adjacent_sensitivity_receipt_refused(example):
    h, items, _, _, _ = example
    for changed in (items[:-1], items + items[:1]):
        with pytest.raises(ValueError):
            diagnostics.inspect(h, h["sha256"], changed)


def test_wrong_sequence_rejected_before_any_structural_margin_work(example, monkeypatch):
    h, items, _, _, _ = example
    monkeypatch.setattr(structure, "_views", lambda *args: pytest.fail("unexpected structural margin work"))
    with pytest.raises(ValueError, match="index order"):
        diagnostics.inspect(h, h["sha256"], [items[1], items[0], items[2]])


def test_wrong_native_pair_commitment_rejected_before_margin_work(example, monkeypatch):
    h, items, _, _, _ = example
    bad = mutate(items[1][0], lambda p: p.update(native_pair_inspection_sha256=d("different pair")))
    changed = [items[0], (bad, bad["sha256"]), items[2]]
    monkeypatch.setattr(structure, "_views", lambda *args: pytest.fail("unexpected structural margin work"))
    with pytest.raises(ValueError, match="native pair commitment"):
        diagnostics.inspect(h, h["sha256"], changed)


@pytest.mark.parametrize("field", ["scope", "input_manifest_sha256", "prepared_sha256", "pre_reference_lock_sha256"])
def test_frozen_study_mismatch_refused(example, field):
    h, items, _, _, _ = example
    def change(p):
        p[field] = ("protected" if p[field] == "matched" else "matched") if field == "scope" else d("other")
    bad = mutate(items[1][0], change)
    changed = [items[0], (bad, bad["sha256"]), items[2]]
    with pytest.raises(ValueError, match="different frozen study"):
        diagnostics.inspect(h, h["sha256"], changed)


def test_supplement_selection_cannot_change_across_history(example):
    h, items, _, _, _ = example
    bad = mutate(items[1][0], lambda p: p.update(response_reference_margins_supplied=False))
    with pytest.raises(ValueError, match="response margin availability changed"):
        diagnostics.inspect(h, h["sha256"], [items[0], (bad, bad["sha256"]), items[2]])


def test_wrong_history_anchor_rejected(example):
    _, _, _, _, anchor = example
    with pytest.raises(ValueError, match="independently retained checkpoint"):
        inspect(example, expected_checkpoint=dict(anchor, checkpoint_sha256=d("other")))


def test_history_receipt_budget_refuses_instead_of_truncating(example, monkeypatch):
    monkeypatch.setattr(diagnostics, "MAX_SENSITIVITY_BYTES", 1)
    with pytest.raises(ValueError, match="receipt budget exceeded"):
        inspect(example)


def test_bad_independent_sensitivity_pin_rejected(example):
    h, items, _, _, _ = example
    bad = [(items[0][0], d("bad independent pin")), *items[1:]]
    with pytest.raises(ValueError):
        diagnostics.inspect(h, h["sha256"], bad)


def test_repeated_index_different_disclosed_snapshot_margin_detected(example):
    h, items, _, _, _ = example
    checkpoints = [row["payload"] for row in h["payload"]["checkpoints"]]
    first = structure._views(items[0][0]["payload"])
    indexes, attachments = {}, {}
    diagnostics._check_side(checkpoints[0], first, "previous", indexes, attachments)
    changed = copy.deepcopy(first)
    _, overall, _ = next(x for x in changed if x[1][0]["known_task_roster_response_count"])
    row = next(r for r in overall[1].values() if r["n"])
    row["marginal"]["previous_reference_counts"]["unknown"] += 1
    with pytest.raises(ValueError, match="inconsistent disclosed snapshot margins"):
        diagnostics._check_side(checkpoints[0], changed, "previous", indexes, attachments)


def test_same_attachment_different_index_cannot_change_side_projection(example):
    h, items, _, _, _ = example
    checkpoint = h["payload"]["checkpoints"][0]["payload"]
    views = structure._views(items[0][0]["payload"])
    indexes, attachments = {}, {}
    diagnostics._check_side(checkpoint, views, "previous", indexes, attachments)
    other = dict(checkpoint, index_sha256=d("other transport index"))
    changed = copy.deepcopy(views)
    _, overall, _ = next(x for x in changed if x[1][0]["known_task_roster_response_count"])
    row = next(r for r in overall[1].values() if r["n"])
    row["marginal"]["previous_reference_counts"]["unknown"] += 1
    with pytest.raises(ValueError, match="revisited sensitivity attachment"):
        diagnostics._check_side(other, changed, "previous", indexes, attachments)


def test_same_ordered_pair_must_retain_deterministic_sensitivity_receipt():
    mapping = {}
    diagnostics._remember(mapping, ("a", "b"), "pin1", "mismatch")
    diagnostics._remember(mapping, ("b", "a"), "pin2", "mismatch")
    diagnostics._remember(mapping, ("a", "b"), "pin1", "mismatch")
    with pytest.raises(ValueError, match="mismatch"):
        diagnostics._remember(mapping, ("a", "b"), "pin3", "mismatch")


def test_ever_changed_uses_union_not_addition():
    assert diagnostics._ever_changed(10, [(2, 4), (3, 5)], (1, 8)) == (3, 9)
    assert diagnostics._ever_changed(10, [(2, 4), (3, 8)], (5, 9)) == (5, 10)
    assert diagnostics._ever_changed(10, [(0, 0), (0, 0)], (0, 0)) == (0, 0)
    with pytest.raises(ValueError, match="ever-changed"):
        diagnostics._ever_changed(10, [(0, 1), (0, 1)], (3, 4))


def test_single_snapshot_has_no_adjacent_sensitivity_diagnostic(example):
    _, _, a, _, _ = example
    value = history.inspect([a])
    with pytest.raises(ValueError, match="at least two"):
        diagnostics.inspect(value, value["sha256"], [])


def test_history_diagnostic_tamper_detected_by_independent_replay(example):
    h, items, _, _, _ = example
    result = inspect(example)
    bad = mutate(result, lambda p: p.update(distinct_index_count=99))
    with pytest.raises(ValueError, match="does not replay"):
        diagnostics.verify(h, h["sha256"], items, bad, bad["sha256"])


def test_authority_claim_refused_before_replaying_history(example, monkeypatch):
    h, items, _, _, _ = example
    result = inspect(example)
    bad = mutate(result, lambda p: p.update(clinical_validation=True))
    monkeypatch.setattr(diagnostics, "inspect", lambda *args, **kw: pytest.fail("unexpected replay"))
    with pytest.raises(ValueError, match="unestablished authority"):
        diagnostics.verify(h, h["sha256"], items, bad, bad["sha256"])
