"""Integrated dossier continuity, using native matched and protected fixtures.

The tests exercise independently retained plan and dossier pins,
not synthetic success flags in place of canonical evidence replay.
"""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_history as history
from caeval import citation_retained_detached_joint_diagnostic as joint
from caeval import citation_retained_detached_revision_sensitivity as sensitivity
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_continuity as continuity
from caeval import citation_retained_detached_workflow_plan as plan
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal, spec_of


def dossier(native, keys, *, exact=True, joint_selected=True, total=0, anchor=False):
    snapshots = [native[k] for k in keys]
    indexes = [x[1] for x in snapshots]
    h = history.inspect(snapshots)
    a = {"position": 2, "checkpoint_sha256": h["payload"]["checkpoint_sha256s"][1]} if anchor else None
    if a is not None:
        h = history.inspect(snapshots, anchor=a)
    spec = joint.freeze_spec(0, total) if joint_selected else None
    inputs = {"history": h}
    if spec is not None:
        inputs["joint_spec"] = spec
    sens, changes = [], []
    cached = {}
    for i, snapshot in enumerate(snapshots, 1):
        inputs[plan._position_role("snapshot", i)] = snapshot[0]
    for i, (left, right) in enumerate(zip(keys, keys[1:]), 1):
        key = (left, right)
        if key not in cached:
            if key == ("a", "b"):
                cached[key] = native["forward"]
            elif key == ("b", "a"):
                cached[key] = native["reverse"]
            else:
                cached[key] = sensitivity.report(*native[left], *native[right])
        value = cached[key]
        inputs[plan._position_role("sensitivity", i)] = value
        sens.append(value["sha256"])
        change = native["change"] if exact and key == ("a", "b") else None
        changes.append(None if change is None else change["sha256"])
        if change is not None:
            inputs[plan._position_role("native_change", i)] = change
    frozen = plan.freeze({
        "history_sha256": h["sha256"], "snapshot_index_sha256s": indexes,
        "sensitivity_sha256s": sens, "native_change_sha256s": changes,
        "joint_spec_sha256": None if spec is None else spec["sha256"],
        "expected_checkpoint": a,
    })
    index, files = workflow.build(frozen, frozen["sha256"], inputs)
    return index, index["sha256"], frozen, frozen["sha256"], files


@pytest.fixture(scope="module")
def sequence(native_history):
    old = dossier(native_history, ("a", "b"))
    new = dossier(native_history, ("a", "b", "a", "b"), anchor=True)
    return old, new


@pytest.fixture(scope="module")
def optional_changes(native_history):
    return {
        "none": dossier(native_history, ("a", "b"), exact=False, joint_selected=False),
        "exact": dossier(native_history, ("a", "b"), exact=True, joint_selected=False),
        "joint": dossier(native_history, ("a", "b"), exact=False, joint_selected=True),
        "both": dossier(native_history, ("a", "b"), exact=True, joint_selected=True),
        "different_joint": dossier(native_history, ("a", "b"), exact=False, joint_selected=True, total=1),
    }


def compare(sequence, **kwargs):
    a, b = sequence
    return continuity.compare(*a, *b, **kwargs)


def test_extension_replays_both_pinned_dossiers_and_full_checkpoint_prefix(sequence, monkeypatch):
    old, new = sequence
    monkeypatch.setattr(export, "inspect", lambda *args: pytest.fail("native transport opened"))
    result = compare(sequence)
    p = result["payload"]
    assert p["both_complete_selected_metadata_pipelines_replayed"]
    assert p["entire_declared_history_prefix_preserved"]
    assert p["previous_workflow_index_sha256"] == old[1]
    assert p["current_workflow_index_sha256"] == new[1]
    assert p["previous_plan_sha256"] == old[3]
    assert p["current_plan_sha256"] == new[3]
    assert p["retained_snapshot_count"] == 2
    assert p["current_snapshot_count"] == 4
    assert p["appended_declared_snapshot_count"] == 2
    assert p["new_distinct_index_commitment_count"] == 0
    assert p["appended_revisited_index_count"] == 2
    assert p["all_prior_optional_selections_preserved"]
    assert not p["selection_change_requires_operator_review"]
    assert all(p[k] is False for k in continuity.FLAGS)
    assert continuity.verify(*old, *new, result, result["sha256"]) == result


def test_extension_preserves_exact_historical_analysis_commitments(sequence):
    old, new = sequence
    p = compare(sequence)["payload"]
    assert len(p["by_retained_adjacent_pair"]) == 1
    row = p["by_retained_adjacent_pair"][0]
    assert row["sensitivity_sha256"] == old[4]["sensitivity_01"]["sha256"]
    assert row["sensitivity_structure_sha256"] == old[4]["sensitivity_structure_01"]["sha256"]
    assert row["native_exact_comparison"]["selection_status"] == "same_selection"
    assert row["joint_diagnostic"]["selection_status"] == "same_selection"
    for kind in ("native_exact_comparison", "joint_diagnostic"):
        assert row[kind]["previous_analysis_sha256"] == row[kind]["current_analysis_sha256"]
        assert row[kind]["same_selected_analysis_reproduced"]


def test_repeated_pairs_are_not_new_independent_encounters(sequence):
    p = compare(sequence)["payload"]
    rows = p["appended_adjacent_pairs"]
    assert [row["position"] for row in rows] == [2, 3]
    assert [row["ordered_pair_previously_in_retained_prefix"] for row in rows] == [False, True]
    assert rows[-1]["first_ordered_pair_position"] == 1
    assert all(r["index_commitment_previously_seen"] for r in p["appended_index_positions"])
    assert not p["actual_new_clinical_encounters_established"]


def test_a_new_index_commitment_is_not_a_new_patient(native_history):
    old = dossier(native_history, ("a", "a"), exact=False, joint_selected=False)
    new = dossier(native_history, ("a", "a", "b", "b"), exact=False, joint_selected=False)
    result = continuity.compare(*old, *new)["payload"]
    assert result["appended_declared_snapshot_count"] == 2
    assert result["new_distinct_index_commitment_count"] == 1
    assert result["appended_revisited_index_count"] == 1
    assert [x["index_commitment_previously_seen"] for x in result["appended_index_positions"]] == [False, True]
    assert not result["actual_new_clinical_encounters_established"]


def test_same_dossier_comparison_does_not_invent_new_evidence(sequence):
    old, _ = sequence
    p = continuity.compare(*old, *old)["payload"]
    assert p["appended_declared_snapshot_count"] == 0
    assert p["appended_adjacent_pairs"] == []
    assert p["appended_index_positions"] == []
    assert p["current_checkpoint_sha256"] == p["retained_checkpoint_sha256"]


def test_independent_current_anchor_can_extend_prior_checkpoint_custody(sequence):
    old, new = sequence
    p = compare(sequence)["payload"]
    assert p["previous_plan_anchor"] is None
    assert p["current_plan_anchor"]["position"] == 2
    assert p["current_plan_anchor"]["checkpoint_sha256"] == p["retained_checkpoint_sha256"]
    assert not p["chronological_order_independently_verified"]


def test_shorter_dossier_refused_before_any_expensive_replay(sequence, monkeypatch):
    old, new = sequence
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("unexpected dossier replay"))
    with pytest.raises(ValueError, match="shorter"):
        continuity.compare(*new, *old)


def test_reordered_prefix_refused_at_plan_preflight(sequence):
    old, new = sequence
    raw = spec_of(old[2])
    raw["snapshot_index_sha256s"].reverse()
    altered = plan.freeze(raw)
    with pytest.raises(ValueError, match="snapshot prefix"):
        continuity.preflight_plans(altered, altered["sha256"], new[2], new[3])


def test_sensitivity_prefix_pin_must_match_even_if_snapshot_order_matches(sequence):
    old, new = sequence
    raw = spec_of(old[2])
    raw["sensitivity_sha256s"][0] = d("new sensitivity")
    altered = plan.freeze(raw)
    with pytest.raises(ValueError, match="sensitivity prefix"):
        continuity.preflight_plans(altered, altered["sha256"], new[2], new[3])


@pytest.mark.parametrize("a,b", [("none", "exact"), ("none", "joint"), ("both", "none"),
                                  ("joint", "different_joint")])
def test_strict_selection_mode_refuses_changes_before_replay(optional_changes, monkeypatch, a, b):
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("unexpected dossier replay"))
    with pytest.raises(ValueError, match="retained optional analysis selection"):
        continuity.compare(*optional_changes[a], *optional_changes[b])


@pytest.mark.parametrize("a,b,native_status,joint_status", [
    ("none", "exact", "newly_selected", "not_selected_in_either"),
    ("none", "joint", "not_selected_in_either", "newly_selected"),
    ("both", "none", "no_longer_selected", "no_longer_selected"),
    ("joint", "different_joint", "not_selected_in_either", "different_selection"),
    ("exact", "both", "same_selection", "newly_selected"),
])
def test_explicit_selection_disclosure_preserves_auditable_prior_results(optional_changes, a, b,
                                                                         native_status, joint_status):
    old, new = optional_changes[a], optional_changes[b]
    p = continuity.compare(*old, *new, selection_mode="disclose_changes")["payload"]
    assert p["entire_declared_history_prefix_preserved"]
    assert not p["all_prior_optional_selections_preserved"]
    assert p["selection_change_requires_operator_review"]
    assert p["joint_specification_selection_status"] == joint_status
    assert p["native_exact_selection_status_counts"][native_status] == 1
    row = p["by_retained_adjacent_pair"][0]
    assert row["native_exact_comparison"]["selection_status"] == native_status
    assert row["joint_diagnostic"]["selection_status"] == joint_status
    for kind, role, status in (
        ("native_exact_comparison", "native_comparison_01", native_status),
        ("joint_diagnostic", "joint_01", joint_status),
    ):
        assert row[kind]["previous_analysis_sha256"] == (old[4][role]["sha256"] if role in old[4] else None)
        assert row[kind]["current_analysis_sha256"] == (new[4][role]["sha256"] if role in new[4] else None)
        assert row[kind]["same_selected_analysis_reproduced"] is (status == "same_selection")
    assert not p["prior_clinical_claims_transferred"]
    assert not p["clinical_requalification_completed"]


def test_disclosure_mode_is_not_a_permission_to_change_historical_snapshot_prefix(sequence):
    old, new = sequence
    raw = spec_of(old[2])
    raw["snapshot_index_sha256s"].reverse()
    changed = plan.freeze(raw)
    with pytest.raises(ValueError, match="snapshot prefix"):
        continuity.preflight_plans(changed, changed["sha256"], new[2], new[3], selection_mode="disclose_changes")


@pytest.mark.parametrize("bad", [True, None, "skip_checks", 1])
def test_selection_mode_must_be_explicit_valid_policy(sequence, bad):
    with pytest.raises(ValueError, match="selection mode"):
        compare(sequence, selection_mode=bad)


def test_independent_plan_pin_must_be_checked_before_index_reads(sequence):
    old, new = sequence
    with pytest.raises(ValueError):
        continuity.preflight_plans(old[2], d("wrong"), new[2], new[3])


def test_independent_dossier_index_pin_must_be_checked_before_replay(sequence, monkeypatch):
    old, new = sequence
    changed = list(new)
    changed[1] = d("wrong")
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("unexpected dossier replay"))
    with pytest.raises(ValueError):
        continuity.compare(*old, *changed)


def test_prefix_member_commitment_detects_resealed_derivative_substitution(sequence, monkeypatch):
    old, new = sequence
    def mutate(p):
        row = next(r for r in p["entries"] if r["role"] == "sensitivity_structure_01")
        row["role_bound_sha256"] = d("substitution")
    altered = reseal(new[0], mutate)
    changed = (altered, altered["sha256"], *new[2:])
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("unexpected dossier replay"))
    with pytest.raises(ValueError, match="prefix member commitment"):
        continuity.compare(*old, *changed)


def test_prior_selected_native_comparison_commitment_cannot_drift(sequence, monkeypatch):
    old, new = sequence
    def mutate(p):
        row = next(r for r in p["entries"] if r["role"] == "native_comparison_01")
        row["native_sha256"] = d("substituted native comparison")
    altered = reseal(new[0], mutate)
    changed = (altered, altered["sha256"], *new[2:])
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("unexpected dossier replay"))
    with pytest.raises(ValueError, match="native exact analysis member commitment"):
        continuity.compare(*old, *changed)


def test_same_joint_spec_cannot_hide_changed_joint_result(sequence, monkeypatch):
    old, new = sequence
    def mutate(p):
        row = next(r for r in p["entries"] if r["role"] == "joint_01")
        row["native_sha256"] = d("substituted joint result")
    altered = reseal(new[0], mutate)
    changed = (altered, altered["sha256"], *new[2:])
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("unexpected dossier replay"))
    with pytest.raises(ValueError, match="joint analysis member commitment"):
        continuity.compare(*old, *changed)


def test_combined_dossier_byte_limit_applies_before_expensive_replay(sequence, monkeypatch):
    monkeypatch.setattr(continuity, "LIMIT", 1)
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("unexpected dossier replay"))
    with pytest.raises(ValueError, match="continuity byte budget"):
        compare(sequence)


def test_tampered_later_dossier_member_is_not_hidden_by_valid_prefix(sequence):
    old, new = sequence
    files = copy.deepcopy(new[4])
    files["report"] = reseal(files["report"], lambda p: p.update(decision_grade=True))
    with pytest.raises(ValueError):
        continuity.compare(*old, *new[:4], files)


@pytest.mark.parametrize("flag", continuity.FLAGS)
def test_resealed_prior_comparison_authority_claim_refuses_before_replay(sequence, monkeypatch, flag):
    old, new = sequence
    # The receipt is deliberately minimal: this gate must refuse the
    # forged authority before reaching complete metadata comparison.
    p = {
        "previous_workflow_index_sha256": old[1], "current_workflow_index_sha256": new[1],
        "previous_plan_sha256": old[3], "current_plan_sha256": new[3],
        "selection_mode": "preserve", **{key: False for key in continuity.FLAGS},
    }
    p[flag] = True
    bad = qual.seal(continuity.SCHEMA, p)
    monkeypatch.setattr(continuity, "compare", lambda *a, **kw: pytest.fail("unexpected comparison"))
    with pytest.raises(ValueError, match="unestablished authority"):
        continuity.verify(*old, *new, bad, bad["sha256"])


def test_verification_does_not_allow_selection_mode_switch(sequence):
    old, new = sequence
    result = compare(sequence)
    with pytest.raises(ValueError, match="different inputs"):
        continuity.verify(*old, *new, result, result["sha256"], selection_mode="disclose_changes")


def test_resealed_comparison_count_does_not_reproduce(sequence):
    old, new = sequence
    result = compare(sequence)
    bad = reseal(result, lambda p: p.update(appended_declared_snapshot_count=999))
    with pytest.raises(ValueError, match="does not replay"):
        continuity.verify(*old, *new, bad, bad["sha256"])


def test_selection_status_is_explicit_for_all_pin_presence_cases():
    assert continuity._selection(None, None) == "not_selected_in_either"
    assert continuity._selection("same", "same") == "same_selection"
    assert continuity._selection(None, "new") == "newly_selected"
    assert continuity._selection("old", None) == "no_longer_selected"
    assert continuity._selection("old", "new") == "different_selection"
