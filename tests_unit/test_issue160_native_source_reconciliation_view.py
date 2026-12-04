"""Source reconciliation retains the complete native dependency denominator."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_native_provider_review as provider
from tools import issue160_native_source_reconciliation_view as view
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_notes as notes
from tests_unit.test_issue160_combined_candidate_evidence import prepare, prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_native_provider_review import inputs
from tests_unit.test_issue160_private_review_notes import (
    native, event_chain, capture_args, cli_files, note, task,
)


def capture(native, events):
    return view.capture(*capture_args(native, events), authorized=True)


def branch_rows(value):
    return {row["dependency_pr"]: row for row in value["payload"]["branches"]}


def original_sources(native):
    args, value, plan = native
    root, raw, mp, pp = args[:4]
    manifest, members = bundle.open_package(raw, mp, authorized=True)
    roster = bundle._json(members["roster.json"])
    pin = manifest["payload"]["semantic_pins"]["dependency_roster_sha256"]
    return audit.capture(root, roster, pin)


def projections(native, events):
    args, value, plan = native
    journal = notes.capture(*capture_args(native, events), authorized=True)
    capability = matrix.capture(*args[:4], authorized=True)
    source = original_sources(native)
    return value, journal, capability, source


def test_all_dependency_paths_and_exact_source_entries_preserved(native):
    value = capture(native, [])
    p = value["payload"]
    source = original_sources(native)
    a = source["payload"]
    assert p["dependency_audit_sha256"] == source["sha256"]
    assert p["native_provider_review_sha256"] == native[1]["sha256"]
    assert p["review_plan_sha256"] == native[2]["sha256"]
    assert p["identity"] == native[1]["payload"]["identity"]
    assert p["branch_count"] == a["branch_count"] == 2
    assert p["source_path_reference_count"] == a["source_reference_count"] == 4
    expected = {(row["number"], path["path"]): path
                for row in a["branches"] for path in row["paths"]}
    actual = {(row["dependency_pr"], path["path"]): path
              for row in p["branches"] for path in row["paths"]}
    assert set(actual) == set(expected)
    assert p["unique_changed_path_count"] == len({path for _, path in actual})
    for key, path in actual.items():
        old = expected[key]
        for field in ("path", "change_kind", "fork_entry", "proposed_entry", "candidate_entry",
                      "candidate_state"):
            assert path[field] == old[field]
        assert path["reviewed_main_entry"] == old["main_entry"]
        assert path["reviewed_main_state"] == old["main_state"]
        assert path["semantic_review_still_required"]
    assert sum(p["candidate_path_reference_state_counts"].values()) == len(actual)
    assert p["selected_path_reference_count"] + p["other_path_reference_count"] == len(actual)
    assert p["specific_path_task_count"] + p["branch_only_path_count"] == len(actual)
    assert p["source_review_task_count"] + p["other_review_task_count"] == p["journal_task_count"]
    assert p["closed_requirement_count"] == p["closed_task_count"] == 0
    assert all(p[key] is False for key in view.FLAGS)
    assert p["private_custody_required"] and p["independent_review_required"]
    assert view.verify(value, value["sha256"], *capture_args(native, []), authorized=True) == value
    assert git(native[0][0], "status", "--porcelain") == ""


def test_matching_paths_without_specific_tasks_remain_open(native):
    p = capture(native, [])["payload"]
    assert p["specific_path_task_count"] == 0
    assert p["branch_only_path_count"] == p["source_path_reference_count"]
    for row in p["branches"]:
        assert row["all_proposed_paths_match_candidate"]
        assert row["head_is_ancestor_of_candidate"]
        assert row["branch_note_summary"]["manual_note_state"] == "no_notes"
        assert not row["branch_note_summary"]["task_closed"]
        assert not row["supersession_authorized"]
        assert not row["semantic_equivalence_established"]
        for path in row["paths"]:
            assert path["review_task_state"] == "branch_review_only"
            assert path["specific_path_task"] is None
            assert path["semantic_review_still_required"]


def test_exact_selected_path_mapping_not_inferred_for_other_paths(native):
    p = capture(native, [])["payload"]
    m = matrix.capture(*native[0][:4], authorized=True)["payload"]
    artifacts = {row["path"]: row for row in m["selected_artifacts"]}
    for branch in p["branches"]:
        for row in branch["paths"]:
            selected = row["selected_artifact"]
            native_artifact = artifacts.get(row["path"])
            if native_artifact is None:
                assert selected is None
            else:
                assert selected is not None
                assert selected["kind"] == native_artifact["kind"]
                assert selected["linked_capability_ids"] == native_artifact["linked_capability_ids"]
                assert selected["linked_master_requirement_ids"] == native_artifact["linked_master_requirement_ids"]
    assert p["selected_path_reference_count"] == p["source_path_reference_count"]
    assert p["other_path_reference_count"] == 0


def test_unselected_proposal_paths_remain_visible_without_inferred_mapping(overlapping):
    p = capture(overlapping, [])["payload"]
    paths = [(branch["dependency_pr"], row) for branch in p["branches"] for row in branch["paths"]]
    unmapped = [(number, row) for number, row in paths if row["selected_artifact"] is None]
    assert p["other_path_reference_count"] == len(unmapped)
    assert p["selected_path_reference_count"] + len(unmapped) == len(paths)
    assert {(number, row["path"]) for number, row in unmapped} >= {
        (3, "caeval/folder_path"), (4, "caeval/folder_path/child.py")}
    assert all(row["semantic_review_still_required"] for _, row in unmapped)
    assert all(row["specific_path_task"] is not None for _, row in unmapped)


def test_provider_unclassified_pr_and_non_source_tasks_remain_visible(native):
    p = capture(native, [])["payload"]
    assert p["unclassified_open_pr_numbers"] == [999]
    assert p["observed_blockers"] == [{"origin": "provider_metadata", "label": "unclassified_open_pr:999"}]
    blocker = next(row for row in p["other_review_tasks"] if row["kind"] == "reported_blocker")
    assert blocker["subject"] == p["observed_blockers"][0]
    assert blocker["note_summary"]["manual_note_state"] == "no_notes"
    assert not blocker["note_summary"]["task_closed"]
    assert sum(row["kind"] == "independent_review" for row in p["other_review_tasks"]) == 5


def test_private_notes_preserve_disagreement_and_withdrawals_without_labels(native):
    events = event_chain(native[2])
    value = capture(native, events)
    p = value["payload"]
    assert p["journal_event_count"] == 4
    assert p["review_event_sha256"] == [event["sha256"] for event in events]
    assert p["tasks_with_active_notes"] == 2
    assert p["tasks_with_active_disagreement"] == 1
    row = next(row for row in p["branches"] if row["branch_note_summary"]["task_id"] ==
               task(native[2], "dependency_branch"))
    summary = row["branch_note_summary"]
    assert summary["note_count"] == 3
    assert summary["active_note_count"] == 1
    assert summary["active_disagreement_count"] == 1
    assert summary["active_note_sha256"] == [events[1]["sha256"]]
    assert summary["withdrawn_note_sha256"] == [events[0]["sha256"]]
    assert summary["note_sha256"] == [events[i]["sha256"] for i in (0, 1, 3)]
    blocker = next(row for row in p["other_review_tasks"] if row["kind"] == "reported_blocker")
    assert blocker["note_summary"]["active_followup_count"] == 1
    assert not summary["task_closed"] and not blocker["note_summary"]["task_closed"]
    for event in events:
        assert event["payload"]["note"] not in str(value)
        assert event["payload"]["reviewer_label"] not in str(value)
    assert "self_declared_reviewer_labels" not in str(value)


def test_all_notes_withdrawn_retains_history(native):
    plan = native[2]
    ident = task(plan, "dependency_branch")
    a = note(plan, ident)
    b = note(plan, ident, 2, a["sha256"], action="withdrawal", responds_to=a["sha256"])
    p = capture(native, [a, b])["payload"]
    summary = next(row["branch_note_summary"] for row in p["branches"]
                   if row["branch_note_summary"]["task_id"] == ident)
    assert summary["manual_note_state"] == "all_notes_withdrawn"
    assert summary["active_note_count"] == 0
    assert summary["withdrawn_note_sha256"] == [a["sha256"]]
    assert summary["note_count"] == 2
    assert not summary["task_closed"]


@pytest.fixture
def mismatched(graph):
    root, *_ = graph
    # Change one exact proposal path back to its fork contents and remove
    # a different proposal addition. The audit must not treat either as
    # equivalent to the dependency proposal.
    write(root, "caeval/old.py", "not executed\n")
    (root / "caeval/citation_fixture.py").unlink()
    commit(root, "synthetic candidate omits dependency changes")
    args = inputs(prepare(graph), new_open=True)
    value = provider.capture(*args, authorized=True)
    return args, value, notes.freeze(value, value["sha256"], authorized=True)


def test_unmatched_path_task_bound_to_exact_git_and_journal_subject(mismatched):
    plan = mismatched[2]
    path_id = task(plan, "dependency_path")
    event = note(plan, path_id, action="followup_requested", text="private source review")
    p = capture(mismatched, [event])["payload"]
    rows = [(branch, path) for branch in p["branches"] for path in branch["paths"]
            if path["specific_path_task"] is not None]
    assert rows
    assert p["specific_path_task_count"] == len(rows)
    assert all(path["review_task_state"] == "specific_path_review_required" for _, path in rows)
    assert any(path["candidate_state"] != "matches_proposal" for _, path in rows)
    branch, path = next((branch, path) for branch, path in rows
                        if path["specific_path_task"]["note_summary"]["task_id"] == path_id)
    specific = path["specific_path_task"]
    assert specific["note_summary"]["active_followup_count"] == 1
    assert specific["note_summary"]["active_note_sha256"] == [event["sha256"]]
    component = next(row for row in p["navigation_components"]
                     if row["component_id"] == specific["navigation_component_id"])
    assert specific["source_task_id"] in component["task_ids"]
    assert path["path"] in component["paths"]
    assert branch["dependency_pr"] in component["dependency_prs"]
    assert not specific["note_summary"]["task_closed"]
    assert "private source review" not in str(p)


@pytest.mark.parametrize("kind", ["wrong_candidate", "wrong_package", "wrong_audit", "wrong_branch",
                                 "wrong_entry", "wrong_path_count", "wrong_selected_ref",
                                 "wrong_journal", "wrong_context", "wrong_note_count"])
def test_adapter_refuses_inconsistent_replayed_inputs(native, kind):
    v, j, m, a = copy.deepcopy(projections(native, []))
    if kind == "wrong_candidate":
        m["payload"]["identity"]["head_sha"] = "f"*40
    elif kind == "wrong_package":
        m["payload"]["package_sha256"] = "f"*64
    elif kind == "wrong_audit":
        a["sha256"] = "f"*64
    elif kind == "wrong_branch":
        m["payload"]["dependency_proposals"].pop()
    elif kind == "wrong_entry":
        a["payload"]["branches"][0]["paths"][0]["candidate_entry"] = None
    elif kind == "wrong_path_count":
        a["payload"]["branches"][0]["changed_path_count"] += 1
    elif kind == "wrong_selected_ref":
        artifact = next(row for row in m["payload"]["selected_artifacts"] if row["exact_dependency_proposals"])
        artifact["exact_dependency_proposals"][0]["candidate_state"] = "different_from_both"
    elif kind == "wrong_journal":
        j["payload"]["native_provider_review_sha256"] = "f"*64
    elif kind == "wrong_context":
        row = next(row for row in j["payload"]["task_notes"] if row["kind"] == "dependency_branch")
        row["source_context_sha256"] = "f"*64
    else:
        row = next(row for row in j["payload"]["task_notes"] if row["kind"] == "dependency_branch")
        row["note_count"] += 1
    with pytest.raises(ValueError):
        view._project(v, j, m, a)


def test_note_summary_never_closes_task(native):
    j = notes.capture(*capture_args(native, []), authorized=True)
    row = copy.deepcopy(j["payload"]["task_notes"][0])
    row["task_closed"] = True
    with pytest.raises(ValueError, match="authority"):
        view._note_summary(row)


def test_incomplete_component_membership_refused(mismatched):
    packet = copy.deepcopy(mismatched[1]["payload"]["derived_source_packet"]["payload"])
    assert packet["path_navigation_components"]
    packet["path_navigation_components"].pop()
    with pytest.raises(ValueError, match="component task roster"):
        view._components(packet)


def test_duplicate_component_membership_refused(mismatched):
    packet = copy.deepcopy(mismatched[1]["payload"]["derived_source_packet"]["payload"])
    packet["path_navigation_components"].append(packet["path_navigation_components"][0])
    with pytest.raises(ValueError, match="repeated component"):
        view._components(packet)


def test_private_authorization_before_native_replay(native, monkeypatch):
    monkeypatch.setattr(notes, "capture", lambda *a, **k: pytest.fail("unauthorized replay"))
    with pytest.raises(ValueError, match="authorization"):
        view.capture(*capture_args(native, []))


def test_invalid_event_pin_refused_before_matrix_capture(native, monkeypatch):
    events = event_chain(native[2])
    args = list(capture_args(native, events))
    args[5] = ["f"*64] + args[5][1:]
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("invalid journal replayed"))
    with pytest.raises(ValueError):
        view.capture(*args, authorized=True)


def test_resealed_view_cannot_claim_semantic_equivalence(native):
    value = capture(native, [])
    forged = reseal(value, lambda p: p.update(semantic_equivalence_established=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        view.verify(forged, forged["sha256"], *capture_args(native, []), authorized=True)


def test_resealed_view_cannot_omit_dependency_path(native):
    value = capture(native, [])
    forged = reseal(value, lambda p: p["branches"][0]["paths"].pop())
    with pytest.raises(ValueError, match="does not reproduce"):
        view.verify(forged, forged["sha256"], *capture_args(native, []), authorized=True)


def test_cli_capture_verify_and_output_boundaries(native, tmp_path, capsys):
    events = event_chain(native[2])
    flags, event_dir = cli_files(native, tmp_path, events)
    out = tmp_path / "reconciliation.json"
    assert view.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(native, events)
    assert capsys.readouterr().out.strip() == value["sha256"]
    checked = tmp_path / "verified.json"
    assert view.main(["verify", *flags, "--report", str(out), "--report-sha256", value["sha256"],
                      "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    for target in (out, native[0][0] / "forbidden.json", event_dir / "forbidden.json"):
        assert view.main(["capture", *flags, "--output", str(target)]) == 2
    output = capsys.readouterr()
    assert all(event["payload"]["note"] not in output.out + output.err for event in events)



@pytest.fixture
def overlapping(graph):
    from tests_unit.test_issue160_dependency_branch_audit import branch
    root, roster, extension, baseline = graph
    # Retain two distinct proposals touching the same file, a proposal
    # whose source tree is empty relative to its fork, and incompatible
    # file/directory entries. Do not actually merge the alternatives.
    base = roster["main_commit"]
    git(root, "checkout", "-b", "alternative", base)
    write(root, "caeval/old.py", "alternative source\n")
    write(root, "caeval/folder_path", "a file proposal\n")
    head = commit(root, "alternative proposal")
    git(root, "checkout", "-b", "nested", base)
    write(root, "caeval/folder_path/child.py", "a directory proposal\n")
    nested = commit(root, "directory proposal")
    git(root, "checkout", "combined")
    roster = copy.deepcopy(roster)
    roster["branches"].extend([branch(3, base, head), branch(4, base, nested), branch(5, base, base)])
    args = inputs(prepare((root, roster, extension, baseline)))
    value = provider.capture(*args, authorized=True)
    return args, value, notes.freeze(value, value["sha256"], authorized=True)


def test_overlapping_proposals_preserve_each_reference_not_unique_path_count(overlapping):
    p = capture(overlapping, [])["payload"]
    assert p["branch_count"] == 5
    paths = [(branch["dependency_pr"], path) for branch in p["branches"] for path in branch["paths"]]
    repeated = [(number, path) for number, path in paths if path["path"] == "caeval/old.py"]
    assert [number for number, _ in repeated] == [1, 3]
    assert p["unique_changed_path_count"] < p["source_path_reference_count"]
    assert sum(len(row["dependency_prs"]) for row in p["unique_changed_paths"]) == p["source_path_reference_count"]
    assert len({path["specific_path_task"]["source_task_id"] for _, path in repeated}) == 2
    assert repeated[0][1]["candidate_state"] == "matches_proposal"
    assert repeated[1][1]["candidate_state"] == "different_from_both"
    assert len({path["specific_path_task"]["navigation_component_id"] for _, path in repeated}) == 1
    assert all(path["semantic_review_still_required"] for _, path in repeated)


def test_prefix_overlap_remains_separate_source_navigation_not_actual_conflict(overlapping):
    p = capture(overlapping, [])["payload"]
    components = [row for row in p["navigation_components"] if row["contains_prefix_overlap"]]
    assert len(components) == 1
    component = components[0]
    assert component["dependency_prs"] == [3, 4]
    assert component["paths"] == ["caeval/folder_path", "caeval/folder_path/child.py"]
    assert component["merge_conflict_established"] is False
    assert component["manual_review_required"]


def test_empty_proposal_retains_open_branch_task_and_zero_path_count(overlapping):
    row = branch_rows(capture(overlapping, []))[5]
    assert row["empty_proposal"]
    assert row["changed_path_count"] == row["specific_path_task_count"] == row["branch_only_path_count"] == 0
    assert row["paths"] == []
    assert row["all_proposed_paths_match_candidate"] is False
    assert row["branch_note_summary"]["manual_note_state"] == "no_notes"
    assert row["branch_note_summary"]["independent_review_required"]
    assert row["supersession_authorized"] is False


def test_provider_drift_never_overridden_by_exact_source_match(prepared):
    args = inputs(prepared, moved_head=True)
    value = provider.capture(*args, authorized=True)
    native = args, value, notes.freeze(value, value["sha256"], authorized=True)
    p = capture(native, [])["payload"]
    row = p["branches"][0]
    assert row["all_proposed_paths_match_candidate"]
    assert row["provider_exact_metadata_observed"] is False
    assert row["frozen_head_commit"] != row["observed_provider_head"]
    assert "frozen_field_changed:head_commit" in row["provider_metadata_blockers"]
    assert not row["supersession_authorized"]
