"""Native whole-tree accounting navigation retains explicit review evidence."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_multi_dependency_content as content
from tools import issue160_native_content_accounting_view as accounting
from tools import issue160_native_source_reconciliation_view as view
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_source_reconciliation_view import mismatched, overlapping
from tests_unit.test_issue160_private_review_notes import native, capture_args, event_chain, cli_files, note, task


def native_plan(native, events=()):
    args = capture_args(native, list(events))
    inputs = accounting._native_inputs(args)
    plan = content.freeze(*inputs)
    return args, inputs, plan


def capture(native, events=(), **kwargs):
    return accounting.capture(*capture_args(native, list(events)), authorized=True, **kwargs)


def paths(result):
    return {row["path"]: row for row in result["payload"]["navigation_paths"]}


def explicit_spec(native, events=(), basis=None):
    """Synthetic test operator chooses all actual candidate deviations.

    Production never creates this specification automatically.
    """
    args, inputs, plan = native_plan(native, events)
    checked = content.check(plan, plan["sha256"], *inputs)
    actual = gate.Git(inputs[0]).tree(plan["payload"]["candidate_commit"])
    need = set(plan["payload"]["required_resolution_paths"])
    need.update(row["path"] for row in checked["payload"]["differences"])
    basis = {} if basis is None else basis
    spec = {"rows": [
        {"path": path, "expected": actual.get(path), "basis_sha256": basis.get(path, "a"*64)}
        for path in sorted(need)
    ]}
    resolved = content.freeze_resolutions(plan, plan["sha256"], spec, *inputs)
    return args, inputs, plan, resolved


def test_native_join_retains_complete_candidate_denominators(native):
    args, inputs, plan = native_plan(native)
    original = view.capture(*args, authorized=True)
    check = content.check(plan, plan["sha256"], *inputs)
    result = capture(native)
    p = result["payload"]
    q = check["payload"]
    assert p["reconciliation_sha256"] == original["sha256"]
    assert p["content_plan_sha256"] == plan["sha256"]
    assert p["content_check_sha256"] == check["sha256"]
    assert p["dependency_audit_sha256"] == inputs[4]
    assert p["candidate_tree_sha256"] == q["candidate_tree_sha256"]
    assert p["candidate_path_count"] == q["candidate_path_count"]
    assert p["proposal_reference_count"] == original["payload"]["source_path_reference_count"]
    assert p["proposal_path_count"] == original["payload"]["unique_changed_path_count"]
    assert p["candidate_difference_count"] == q["difference_count"]
    assert p["accounted_navigation_path_count"] == len(p["navigation_paths"])
    assert p["linked_distinct_journal_task_count"] == len(p["linked_journal_tasks"])
    assert len({row["journal_task_id"] for row in p["linked_journal_tasks"]}) == p["linked_distinct_journal_task_count"]
    assert sum(row["proposal_reference_count"] for row in p["navigation_paths"]) == p["proposal_reference_count"]
    assert p["unclassified_open_pr_numbers"] == [999]
    assert p["private_custody_required"]
    assert p["independent_review_required"]
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[flag] is False for flag in accounting.FLAGS)
    assert accounting.verify(result, result["sha256"], *args, authorized=True) == result
    assert git(native[0][0], "status", "--porcelain") == ""


def test_branch_only_matching_path_is_linked_to_existing_branch_task(native):
    p = paths(capture(native))["caeval/old.py"]
    assert p["proposal_reference_count"] == 1
    ref = p["proposal_references"][0]
    assert ref["review_task_state"] == "branch_review_only"
    assert ref["journal_task_id"] == ref["branch_journal_task_id"]
    assert p["direct_source_journal_task_ids"] == [ref["journal_task_id"]]
    assert p["review_context_task_ids"] == sorted({ref["journal_task_id"], p["independent_native_review_task_id"]})
    assert p["accounting_state"] == "exact_proposal_or_main_entry_observed"
    assert not p["review_task_closed"]


def test_mismatched_paths_are_not_hidden_by_other_matching_proposals(mismatched):
    result = capture(mismatched)
    p = result["payload"]
    rows = paths(result)
    old = rows["caeval/old.py"]
    citation = rows["caeval/citation_fixture.py"]
    assert old["candidate_difference"]["state"] == "candidate_entry_differs"
    assert citation["candidate_difference"]["state"] == "missing_candidate_path"
    for row in (old, citation):
        assert row["accounting_state"] == "candidate_content_differs"
        assert len(row["direct_source_journal_task_ids"]) == 1
        ref = row["proposal_references"][0]
        assert ref["review_task_state"] == "specific_path_review_required"
        assert ref["journal_task_id"] != ref["branch_journal_task_id"]
        assert row["direct_source_journal_task_ids"] == [ref["journal_task_id"]]
    assert p["candidate_difference_count"] >= 2
    assert not p["exact_candidate_content_accounted_for"]


def test_conflicting_proposals_keep_both_contexts_and_prefix_neighbors(overlapping):
    p = capture(overlapping)["payload"]
    rows = {row["path"]: row for row in p["navigation_paths"]}
    old = rows["caeval/old.py"]
    assert old["proposal_state"] == "divergent_proposed_entries"
    assert old["accounting_state"] == "explicit_resolution_required"
    assert old["remaining_required_resolution"]
    assert [ref["dependency_pr"] for ref in old["proposal_references"]] == [1, 3]
    assert len(old["direct_source_journal_task_ids"]) == 2
    assert old["candidate_difference"]["state"] == "unresolved_proposal_path"
    prefix, child = rows["caeval/folder_path"], rows["caeval/folder_path/child.py"]
    assert prefix["prefix_conflict_related_paths"] == [child["path"]]
    assert child["prefix_conflict_related_paths"] == [prefix["path"]]
    assert prefix["prefix_related_journal_task_ids"] == child["direct_source_journal_task_ids"]
    assert child["prefix_related_journal_task_ids"] == prefix["direct_source_journal_task_ids"]
    assert prefix["remaining_required_resolution"] and child["remaining_required_resolution"]
    assert p["remaining_required_resolution_count"] == 3


def test_outside_proposal_changes_do_not_invent_specific_tasks(native):
    result = capture(native)
    p = result["payload"]
    outside = [row for row in p["navigation_paths"] if row["outside_proposal_candidate_change"] is not None]
    assert outside
    assert len(outside) == p["outside_proposal_candidate_change_count"]
    for row in outside:
        assert row["proposal_reference_count"] == 0
        assert row["proposal_references"] == []
        assert row["direct_source_journal_task_ids"] == []
        assert row["review_context_task_ids"] == [p["independent_native_review_task_id"]]
        assert row["accounting_state"] == "candidate_content_differs"


def test_resolution_specification_can_account_exact_tree_without_establishing_approval(overlapping):
    args, inputs, plan, resolved = explicit_spec(overlapping)
    result = accounting.capture(*args, resolutions=resolved, resolutions_pin=resolved["sha256"], authorized=True)
    p = result["payload"]
    assert p["remaining_required_resolution_count"] == 0
    assert p["candidate_difference_count"] == 0
    assert p["exact_candidate_content_accounted_for"]
    assert p["expected_tree_sha256"] == p["candidate_tree_sha256"]
    assert not p["all_declared_dependency_heads_ancestors"]
    specified = [row for row in p["navigation_paths"] if row["explicit_specification"] is not None]
    assert len(specified) == len(resolved["payload"]["rows"])
    assert all(row["accounting_state"] == "explicit_specification_matches_candidate" for row in specified)
    assert all(row["basis_observation"]["retained_note_state"] == "not_a_retained_note_commitment" for row in specified)
    assert all(row["basis_observation"]["basis_approval_established"] is False for row in specified)
    assert not p["note_digest_establishes_approval"]
    assert not p["all_functionality_preserved"]
    assert not p["supersession_authorized"]
    assert accounting.verify(result, result["sha256"], *args, resolutions=resolved,
                             resolutions_pin=resolved["sha256"], authorized=True) == result


def test_active_note_basis_retains_exact_task_but_never_means_approval(overlapping):
    plan = overlapping[2]
    selected = next(row["task_id"] for row in plan["payload"]["tasks"]
                    if row["kind"] == "dependency_path" and row["subject"]["path"] == "caeval/old.py")
    event = note(plan, selected, text="Private reviewer observation; independent review still needed.")
    args, _, _, resolved = explicit_spec(overlapping, [event], basis={"caeval/old.py": event["sha256"]})
    result = accounting.capture(*args, resolutions=resolved, resolutions_pin=resolved["sha256"], authorized=True)
    row = paths(result)["caeval/old.py"]
    assert row["basis_observation"] == {
        "basis_sha256": event["sha256"], "retained_note_state": "active_note_on_linked_task",
        "journal_task_id": selected, "basis_approval_established": False}
    selected_task = next(row for row in result["payload"]["linked_journal_tasks"] if row["journal_task_id"] == selected)
    assert selected_task["active_note_count"] == 1
    assert event["payload"]["note"] not in str(result)
    assert event["payload"]["reviewer_label"] not in str(result)


def test_basis_on_unrelated_active_note_is_distinguished(overlapping):
    plan = overlapping[2]
    selected = task(plan, "dependency_branch")
    event = note(plan, selected)
    args, _, _, resolved = explicit_spec(overlapping, [event], basis={"caeval/old.py": event["sha256"]})
    result = accounting.capture(*args, resolutions=resolved, resolutions_pin=resolved["sha256"], authorized=True)
    assert paths(result)["caeval/old.py"]["basis_observation"]["retained_note_state"] == "active_note_on_other_task"


def test_withdrawn_basis_remains_visible_without_approval(overlapping):
    plan = overlapping[2]
    selected = next(row["task_id"] for row in plan["payload"]["tasks"]
                    if row["kind"] == "dependency_path" and row["subject"]["path"] == "caeval/old.py")
    first = note(plan, selected)
    withdrawal = note(plan, selected, 2, first["sha256"], action="withdrawal", responds_to=first["sha256"])
    args, _, _, resolved = explicit_spec(overlapping, [first, withdrawal], basis={"caeval/old.py": first["sha256"]})
    result = accounting.capture(*args, resolutions=resolved, resolutions_pin=resolved["sha256"], authorized=True)
    observed = paths(result)["caeval/old.py"]["basis_observation"]
    assert observed["retained_note_state"] == "withdrawn_note_commitment"
    assert observed["basis_approval_established"] is False
    assert observed["journal_task_id"] == selected


def test_explicit_specifications_that_do_not_match_candidate_still_show_difference(native):
    args, inputs, plan = native_plan(native)
    resolved = content.freeze_resolutions(plan, plan["sha256"], {
        "rows": [{"path": "caeval/old.py", "expected": None, "basis_sha256": "b"*64}]
    }, *inputs)
    result = accounting.capture(*args, resolutions=resolved, resolutions_pin=resolved["sha256"], authorized=True)
    row = paths(result)["caeval/old.py"]
    assert row["explicit_specification"]["expected"] is None
    assert row["candidate_difference"]["state"] == "unexpected_candidate_path"
    assert row["accounting_state"] == "candidate_content_differs"
    assert not result["payload"]["exact_candidate_content_accounted_for"]


def test_journal_notes_are_counted_once_in_unique_context_table(native):
    plan = native[2]
    events = event_chain(plan)
    result = capture(native, events)
    p = result["payload"]
    assert len({row["journal_task_id"] for row in p["linked_journal_tasks"]}) == len(p["linked_journal_tasks"])
    for row in p["navigation_paths"]:
        assert len(row["review_context_task_ids"]) == len(set(row["review_context_task_ids"]))
    assert all(event["payload"]["note"] not in str(result) for event in events)
    assert all(event["payload"]["reviewer_label"] not in str(result) for event in events)


@pytest.mark.parametrize("kind", ["audit", "candidate", "main", "count", "refs", "plan", "resolutions"])
def test_adapter_refuses_inconsistent_replayed_inputs(native, kind):
    args, inputs, plan = native_plan(native)
    reconciled = view.capture(*args, authorized=True)
    checked = content.check(plan, plan["sha256"], *inputs)
    v, p, q = copy.deepcopy((reconciled, plan, checked))
    if kind == "audit":
        p["payload"]["dependency_audit_sha256"] = "f"*64
    elif kind == "candidate":
        v["payload"]["candidate_source_commit"] = "f"*40
    elif kind == "main":
        v["payload"]["reviewed_main_commit"] = "f"*40
    elif kind == "count":
        p["payload"]["proposal_path_count"] += 1
    elif kind == "refs":
        p["payload"]["proposal_paths"][0]["proposal_references"][0]["candidate_state"] = "invented"
    elif kind == "plan":
        q["payload"]["plan_sha256"] = "f"*64
    else:
        q["payload"]["resolutions_sha256"] = "f"*64
    with pytest.raises(ValueError):
        accounting._project(v, p, q, None)


def test_resealed_report_cannot_add_approval(native):
    value = capture(native)
    changed = reseal(value, lambda p: p.update(note_digest_establishes_approval=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        accounting.verify(changed, changed["sha256"], *capture_args(native, []), authorized=True)


def test_unapproved_or_malformed_resolution_pair_is_rejected_before_replay(native, monkeypatch):
    monkeypatch.setattr(view, "capture", lambda *a, **k: pytest.fail("unapproved replay"))
    args = capture_args(native, [])
    with pytest.raises(ValueError, match="authorization"):
        accounting.capture(*args)
    with pytest.raises(ValueError, match="required together"):
        accounting.capture(*args, resolutions={}, authorized=True)


def test_cli_native_accounting_replay_and_output_protection(native, tmp_path, capsys):
    flags, events_dir = cli_files(native, tmp_path, [])
    out = tmp_path / "accounting.json"
    assert accounting.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(native)
    assert capsys.readouterr().out.strip() == value["sha256"]
    checked = tmp_path / "checked.json"
    assert accounting.main(["verify", *flags, "--report", str(out), "--report-sha256",
                            value["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    for target in (out, native[0][0] / "forbidden.json", events_dir / "forbidden.json"):
        assert accounting.main(["capture", *flags, "--output", str(target)]) == 2



def test_native_component_reuse_matches_independent_public_checks(native, monkeypatch):
    args, inputs, plan = native_plan(native)
    original = view.capture(*args, authorized=True)
    checked = content.check(plan, plan["sha256"], *inputs)

    def unexpected(*a, **k):
        pytest.fail("whole-tree plan redundantly replayed the same audit")

    monkeypatch.setattr(content, "_native", unexpected)
    v, p, q, report = accounting.capture_components(*args, authorized=True)
    assert v == original
    assert p == plan
    assert q == checked
    assert report["payload"]["content_plan_sha256"] == plan["sha256"]
    assert report["payload"]["content_check_sha256"] == checked["sha256"]


def test_native_component_reuse_includes_explicit_resolutions(overlapping, monkeypatch):
    args, inputs, plan, resolved = explicit_spec(overlapping)
    checked = content.check(plan, plan["sha256"], *inputs, resolutions=resolved,
                            resolutions_pin=resolved["sha256"])
    monkeypatch.setattr(content, "_native", lambda *a, **k: pytest.fail("redundant native audit"))
    _, p, q, value = accounting.capture_components(*args, resolutions=resolved,
                                                    resolutions_pin=resolved["sha256"], authorized=True)
    assert p == plan
    assert q == checked
    assert value["payload"]["exact_candidate_content_accounted_for"]
    assert value["payload"]["resolutions_sha256"] == resolved["sha256"]


def test_reconciliation_public_capture_matches_private_replayed_components(native):
    args = capture_args(native, [])
    value, roster, pin, retained = view._capture_components(*args, authorized=True)
    assert value == view.capture(*args, authorized=True)
    assert retained["sha256"] == value["payload"]["dependency_audit_sha256"]
    from tools import issue160_dependency_branch_audit as audit
    assert audit.pin_roster(roster) == pin
    assert audit.verify(retained, retained["sha256"], native[0][0], roster, pin) == retained
