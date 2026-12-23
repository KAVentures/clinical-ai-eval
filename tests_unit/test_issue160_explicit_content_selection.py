"""Operator source-side choices are explicit and use the canonical content gate."""
import copy

import pytest

from tools import issue160_explicit_content_selection as selection
from tools import issue160_integration_gate as gate
from tools import issue160_multi_dependency_content as content
from tests_unit.test_issue160_dependency_branch_audit import graph, git, put, commit
from tests_unit.test_issue160_multi_dependency_content import (
    clean_union, file_directory, ready, entry, reseal, differences,
)


def choice(path, side, pr=None, explicit=None, basis="a"*64):
    return {"path": path, "side": side, "dependency_pr": pr,
            "explicit_entry": explicit, "basis_sha256": basis}


def capture(args, choices):
    return selection.capture(args[0], args[1], {"choices": choices}, *args[2:], authorized=True)


def test_select_exact_proposed_side_preserves_other_candidate_differences(graph):
    root, frozen, _ = graph
    args = ready(root, frozen)
    report = capture(args, [choice("common.py", "proposed", 1)])
    p = report["payload"]
    observed = p["selections"][0]
    assert observed["selected_entry"] == entry(root, frozen["branches"][0]["head_commit"], "common.py")
    assert not observed["selected_entry_matches_candidate"]
    assert observed["required_resolution_path"]
    assert observed["basis_approval_established"] is False
    assert p["required_resolution_count"] == 1
    assert p["explicit_integration_edit_count"] == 0
    assert not p["entire_expected_tree_matches_candidate"]
    native = content.freeze_resolutions(args[0], args[1], p["resolution_specification"], *args[2:])
    assert native == p["resolution"]
    checked = content.check(*args, resolutions=native, resolutions_pin=native["sha256"])
    assert differences(checked)["common.py"]["state"] == "candidate_entry_differs"
    assert differences(checked)["stacked.py"]["state"] == "missing_candidate_path"
    assert all(p[key] is False for key in selection.FLAGS)
    assert selection.verify(report, report["sha256"], args[0], args[1],
                            {"choices": [choice("common.py", "proposed", 1)]},
                            *args[2:], authorized=True) == report


def test_select_other_proposal_explicitly_not_pr_number_precedence(graph):
    root, frozen, _ = graph
    args = ready(root, frozen)
    a = capture(args, [choice("common.py", "proposed", 1)])
    b = capture(args, [choice("common.py", "proposed", 2)])
    assert a["payload"]["resolution_sha256"] != b["payload"]["resolution_sha256"]
    assert a["payload"]["selections"][0]["selected_entry"] != b["payload"]["selections"][0]["selected_entry"]
    assert b["payload"]["selections"][0]["selected_entry"] == entry(
        root, frozen["branches"][1]["head_commit"], "common.py")


@pytest.mark.parametrize("side,pr", [("reviewed_main", None), ("candidate", None), ("fork", 1), ("fork", 2)])
def test_explicit_original_side_may_match_candidate_without_proving_review(graph, side, pr):
    root, frozen, _ = graph
    args = ready(root, frozen)
    report = capture(args, [choice("common.py", side, pr)])
    p = report["payload"]
    assert p["selections"][0]["selected_entry_matches_candidate"]
    assert p["all_selected_entries_match_candidate"]
    assert not p["entire_expected_tree_matches_candidate"]
    assert not p["semantic_equivalence_established"]
    assert not p["merge_authorized"]


def test_explicit_absent_side_and_proposed_deletion_are_distinct_choices(file_directory):
    root, frozen = file_directory
    args = ready(root, frozen)
    report = capture(args, [
        choice("nested", "proposed", 1),
        choice("nested/child.py", "absent"),
    ])
    p = report["payload"]
    assert p["selections"][1]["selected_entry"] is None
    assert p["required_resolution_count"] == 2
    assert p["entire_expected_tree_matches_candidate"]
    assert not p["external_review_verified"]
    assert git(root, "status", "--porcelain") == ""


def test_deletion_and_addition_fork_absence_can_be_selected(graph):
    root, frozen, _ = graph
    args = ready(root, frozen)
    report = capture(args, [
        choice("common.py", "reviewed_main"),
        choice("first.py", "fork", 1),
        choice("remove.py", "fork", 1),
    ])
    p = report["payload"]
    by_path = {row["path"]: row for row in p["selections"]}
    assert by_path["first.py"]["selected_entry"] is None
    assert by_path["remove.py"]["selected_entry"] == entry(root, frozen["main_commit"], "remove.py")
    assert p["required_resolution_count"] == 1
    assert p["explicit_integration_edit_count"] == 2


def test_explicit_candidate_only_edit_is_bound_to_exact_git_entry(clean_union):
    root, frozen = clean_union
    put(root, "new.py", "integration only\n")
    frozen["candidate_commit"] = commit(root, "extra integration edit")
    args = ready(root, frozen)
    report = capture(args, [choice("new.py", "candidate")])
    p = report["payload"]
    assert p["selections"][0]["selected_entry"] == entry(root, frozen["candidate_commit"], "new.py")
    assert p["entire_expected_tree_matches_candidate"]
    assert p["explicit_integration_edit_count"] == 1
    assert p["resolution"]["payload"]["rows"][0]["basis_sha256"] == "a"*64


def test_explicit_entry_can_select_future_reviewed_content_without_claiming_candidate_match(clean_union):
    root, frozen = clean_union
    args = ready(root, frozen)
    explicit = entry(root, frozen["candidate_commit"], "second.py")
    report = capture(args, [choice("first.py", "explicit_entry", explicit=explicit)])
    p = report["payload"]
    assert p["selections"][0]["selected_entry"] == explicit
    assert not p["all_selected_entries_match_candidate"]
    assert not p["entire_expected_tree_matches_candidate"]
    assert p["explicit_integration_edit_count"] == 1


def test_empty_selection_only_when_no_required_resolution_paths(clean_union, graph):
    assert capture(ready(*clean_union), [])["payload"]["entire_expected_tree_matches_candidate"]
    root, frozen, _ = graph
    with pytest.raises(ValueError, match="every required"):
        capture(ready(root, frozen), [])


def test_no_automatic_choice_on_missing_required_endpoint(file_directory):
    root, frozen = file_directory
    with pytest.raises(ValueError, match="every required"):
        capture(ready(root, frozen), [choice("nested", "candidate")])


def test_conflicting_explicit_choices_refused(file_directory):
    root, frozen = file_directory
    with pytest.raises(ValueError, match="valid flat Git tree"):
        capture(ready(root, frozen), [choice("nested", "proposed", 1), choice("nested/child.py", "proposed", 2)])


@pytest.mark.parametrize("kind", [
    "duplicate", "bad_side", "bad_pr", "missing_pr", "unexpected_pr", "unknown_reference",
    "wrong_path_reference", "explicit_missing", "explicit_unexpected", "explicit_bad_oid",
    "bad_basis", "unsafe_path", "out_of_scope", "redundant", "extra_field", "bad_list",
])
def test_bad_operator_choices_fail_closed(graph, kind):
    root, frozen, _ = graph
    args = ready(root, frozen)
    row = choice("common.py", "proposed", 1)
    rows = [row]
    if kind == "duplicate":
        rows.append(copy.deepcopy(row))
    elif kind == "bad_side":
        row["side"] = "automatic"
    elif kind == "bad_pr":
        row["dependency_pr"] = True
    elif kind == "missing_pr":
        row["dependency_pr"] = None
    elif kind == "unexpected_pr":
        row["side"] = "candidate"
    elif kind == "unknown_reference":
        row["dependency_pr"] = 999
    elif kind == "wrong_path_reference":
        row["dependency_pr"] = 3
    elif kind == "explicit_missing":
        row.update(side="explicit_entry", dependency_pr=None)
    elif kind == "explicit_unexpected":
        row["explicit_entry"] = entry(root, frozen["main_commit"], "common.py")
    elif kind == "explicit_bad_oid":
        row.update(side="explicit_entry", dependency_pr=None, explicit_entry={"mode": "100644", "type": "blob", "oid": "HEAD"})
    elif kind == "bad_basis":
        row["basis_sha256"] = "HEAD"
    elif kind == "unsafe_path":
        row["path"] = "../common.py"
    elif kind == "out_of_scope":
        rows.append(choice("unrelated.py", "reviewed_main"))
    elif kind == "redundant":
        rows.append(choice("first.py", "candidate"))
    elif kind == "extra_field":
        row["approved"] = True
    else:
        rows = "not a list"
    with pytest.raises(ValueError):
        capture(args, rows)


def test_selection_order_canonical_and_basis_digests_not_ignored(file_directory):
    args = ready(*file_directory)
    rows = [choice("nested", "candidate"), choice("nested/child.py", "absent", basis="b"*64)]
    report = capture(args, rows)
    assert capture(args, list(reversed(rows))) == report
    changed = copy.deepcopy(rows)
    changed[1]["basis_sha256"] = "c"*64
    second = capture(args, changed)
    assert second["payload"]["expected_tree_sha256"] == report["payload"]["expected_tree_sha256"]
    assert second["sha256"] != report["sha256"]
    assert second["payload"]["resolution_sha256"] != report["payload"]["resolution_sha256"]


def test_missing_authorization_prevents_native_replay(graph, monkeypatch):
    root, frozen, _ = graph
    args = ready(root, frozen)
    monkeypatch.setattr(content, "_replay", lambda *a: pytest.fail("unapproved native replay"))
    with pytest.raises(ValueError, match="authorization"):
        selection.capture(args[0], args[1], {"choices": []}, *args[2:])


def test_resealed_report_cannot_add_approval_or_change_resolution(graph):
    root, frozen, _ = graph
    args = ready(root, frozen)
    choices = [choice("common.py", "proposed", 1)]
    report = capture(args, choices)
    for field, value in (("evidence_basis_verified", True), ("resolution_sha256", "f"*64),
                         ("merge_authorized", True)):
        fake = reseal(report, lambda p: p.update({field: value}))
        with pytest.raises(ValueError, match="does not reproduce"):
            selection.verify(fake, fake["sha256"], args[0], args[1], {"choices": choices},
                             *args[2:], authorized=True)


def test_cli_verified_export_produces_native_resolution_document(file_directory, tmp_path, capsys):
    root, frozen = file_directory
    args = ready(root, frozen)
    choices = {"choices": [choice("nested", "candidate"), choice("nested/child.py", "absent")]}
    objects = {"roster": frozen, "audit": args[5], "plan": args[0], "choices": choices}
    for name, value in objects.items():
        gate.write_json(tmp_path / (name + ".json"), value)
    flags = ["--repository", str(root), "--roster", str(tmp_path / "roster.json"), "--roster-sha256", args[4],
             "--audit", str(tmp_path / "audit.json"), "--audit-sha256", args[6],
             "--plan", str(tmp_path / "plan.json"), "--plan-sha256", args[1],
             "--choices", str(tmp_path / "choices.json"), "--confirm-private-custody"]
    out = tmp_path / "selection.json"
    assert selection.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert capsys.readouterr().out.strip() == value["sha256"]
    flags += ["--report", str(out), "--report-sha256", value["sha256"]]
    resolved = tmp_path / "resolved.json"
    assert selection.main(["export-resolution", *flags, "--output", str(resolved)]) == 0
    result = gate.read_json(resolved)
    assert result == value["payload"]["resolution"]
    assert capsys.readouterr().out.strip() == result["sha256"]
    assert content.check(*args, resolutions=result, resolutions_pin=result["sha256"])["payload"][
        "exact_candidate_content_accounted_for"]
    assert selection.main(["export-resolution", *flags, "--output", str(resolved)]) == 2
