"""Source review packets preserve branch-specific exact source observations."""
import copy

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_source_review_packets as packets
from tests_unit.test_issue160_dependency_branch_audit import graph, git, put, commit, roster, branch


@pytest.fixture
def prepared(graph):
    root, value, _ = graph
    pin = audit.pin_roster(value)
    retained = audit.capture(root, value, pin)
    return root, retained, retained["sha256"], value, pin


def test_replayed_path_packets_preserve_every_dependency_and_nonmatching_path(prepared):
    result = packets.capture(*prepared)
    p = result["payload"]
    assert p["audit_sha256"] == prepared[2]
    assert p["roster_sha256"] == prepared[4]
    assert p["source_reference_count"] == 6
    assert p["branch_review_count"] == 4
    assert p["path_review_task_count"] == 4
    assert p["matched_paths_without_specific_path_task"] == 2
    assert p["navigation_component_count"] == 3
    assert p["closed_requirement_count"] == 0
    assert p["independent_review_required"]
    assert all(p[k] is False for k in packets.FLAGS)
    assert packets.verify(result, result["sha256"], *prepared) == result
    assert git(prepared[0], "status", "--porcelain") == ""


def test_reverted_ancestor_keeps_branch_specific_review(prepared):
    p = packets.capture(*prepared)["payload"]
    first = p["branch_review_packets"][0]
    assert first["head_is_ancestor_of_candidate"]
    assert not first["all_proposed_paths_match_candidate"]
    assert first["manual_branch_review_required"]
    assert first["matching_paths_without_specific_path_task"] == 2
    task = next(row for row in p["path_review_tasks"] if row["dependency_pr"] == 1)
    assert task["path"] == "common.py"
    assert task["candidate_entry"] == task["fork_entry"]
    assert task["proposed_entry"] != task["candidate_entry"]
    assert "candidate_matches_fork_instead_of_proposal" in task["review_reasons"]
    assert task["head_commit"] == first["head_commit"]
    assert task["fork_commit"] == first["fork_commit"]
    assert not task["semantically_resolved"]


def test_exact_path_overlap_keeps_distinct_proposals(prepared):
    p = packets.capture(*prepared)["payload"]
    common = [row for row in p["path_review_tasks"] if row["path"] == "common.py"]
    assert [row["dependency_pr"] for row in common] == [1, 2]
    assert common[0]["task_id"] != common[1]["task_id"]
    assert common[0]["proposed_entry"] != common[1]["proposed_entry"]
    assert common[0]["shared_path_observations"][0]["other_proposing_prs"] == [2]
    assert common[1]["shared_path_observations"][0]["other_proposing_prs"] == [1]
    assert all("different_entries_proposed_at_same_path" in row["review_reasons"] for row in common)
    group = next(row for row in p["path_navigation_components"] if row["contains_shared_path"])
    assert group["paths"] == ["common.py"]
    assert group["dependency_prs"] == [1, 2]
    assert group["task_count"] == 2
    assert not group["merge_conflict_established"]


def test_stacked_dependency_and_empty_proposal_remain_open(prepared):
    p = packets.capture(*prepared)["payload"]
    stacked, empty = p["branch_review_packets"][2:]
    assert stacked["declared_base_ref"] == "first"
    assert stacked["declared_base_commit"] == stacked["fork_commit"]
    assert stacked["path_review_task_count"] == 1
    assert empty["empty_proposal"] and empty["path_review_task_count"] == 0
    assert empty["manual_branch_review_required"]
    assert empty["semantic_review_still_required"]
    assert not empty["supersession_authorized"]


def test_task_ids_bound_to_exact_audit_pin():
    assert packets._path_task_id("a"*64, 1, "x") == packets._path_task_id("a"*64, 1, "x")
    assert packets._path_task_id("a"*64, 1, "x") != packets._path_task_id("b"*64, 1, "x")
    assert packets._path_task_id("a"*64, 1, "x") != packets._path_task_id("a"*64, 2, "x")
    assert packets._path_task_id("a"*64, 1, "x") != packets._path_task_id("a"*64, 1, "y")
    assert packets._path_task_id("a"*64, 1, "x") != packets._branch_task_id("a"*64, 1)


def test_packet_requires_actual_audit_replay(prepared, monkeypatch):
    args = list(prepared)
    payload = copy.deepcopy(args[1]["payload"])
    payload["branches"][0]["paths"].pop()
    args[1] = gate.seal(audit.REPORT, payload)
    args[2] = args[1]["sha256"]
    monkeypatch.setattr(packets, "_project", lambda *a: pytest.fail("unreplayed audit projected"))
    with pytest.raises(ValueError, match="differs from pinned replay"):
        packets.capture(*args)


def test_packet_replay_refuses_resealed_claim(prepared):
    result = packets.capture(*prepared)
    payload = dict(result["payload"], source_differences_resolved=True)
    forged = gate.seal(packets.SCHEMA, payload)
    with pytest.raises(ValueError, match="does not reproduce"):
        packets.verify(forged, forged["sha256"], *prepared)


def test_budget_blocks_oversized_task_roster(prepared, monkeypatch):
    monkeypatch.setattr(packets, "MAX_TASKS", 1)
    with pytest.raises(ValueError, match="budget"):
        packets.capture(*prepared)


@pytest.fixture
def prefix_graph(tmp_path):
    root = tmp_path / "prefix"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic reviewer")
    git(root, "config", "user.email", "review@example.invalid")
    put(root, "baseline.py", "baseline\n")
    main = commit(root, "main")
    git(root, "checkout", "-b", "file")
    put(root, "shape", "file\n")
    first = commit(root, "file proposal")
    git(root, "checkout", "-b", "directory", main)
    put(root, "shape/child", "nested\n")
    child = commit(root, "directory proposal")
    git(root, "checkout", "-b", "identical", main)
    put(root, "shape", "file\n")
    put(root, "other", "other\n")
    third = commit(root, "same path proposal")
    git(root, "checkout", "file")
    value = roster(main, first, [branch(1, main, first), branch(2, main, child), branch(3, main, third)])
    pin = audit.pin_roster(value)
    retained = audit.capture(root, value, pin)
    return root, retained, retained["sha256"], value, pin


def test_prefix_and_exact_overlap_components_keep_all_involved_paths(prefix_graph):
    p = packets.capture(*prefix_graph)["payload"]
    rows = {(r["dependency_pr"], r["path"]): r for r in p["path_review_tasks"]}
    assert set(rows) == {(1, "shape"), (2, "shape/child"), (3, "shape"), (3, "other")}
    matched = rows[1, "shape"]
    assert matched["candidate_state"] == "matches_proposal"
    assert "shared_proposal_path" in matched["review_reasons"]
    assert "different_entries_proposed_at_same_path" not in matched["review_reasons"]
    assert "file_directory_proposal_overlap" in matched["review_reasons"]
    child = rows[2, "shape/child"]
    assert child["prefix_observations"][0]["other_proposing_prs"] == [1, 3]
    assert child["prefix_observations"][0]["relation"] == "descendant_of_other_proposal"
    group = next(g for g in p["path_navigation_components"] if g["contains_prefix_overlap"])
    assert group["task_count"] == 3
    assert group["dependency_prs"] == [1, 2, 3]
    assert group["paths"] == ["shape", "shape/child"]
    assert not group["merge_conflict_established"]


def test_identical_source_match_without_overlap_retains_branch_review(prepared):
    root, _, _, value, _ = prepared
    put(root, "stacked.py", "stacked\n")
    value = copy.deepcopy(value)
    value["candidate_commit"] = commit(root, "include stacked")
    pin = audit.pin_roster(value)
    retained = audit.capture(root, value, pin)
    p = packets.capture(root, retained, retained["sha256"], value, pin)["payload"]
    stacked = p["branch_review_packets"][2]
    assert stacked["all_proposed_paths_match_candidate"]
    assert stacked["path_review_task_count"] == 0
    assert stacked["matching_paths_without_specific_path_task"] == 1
    assert stacked["manual_branch_review_required"]


def test_cli_source_packets_replay_and_output_protection(prepared, tmp_path, capsys):
    root, retained, retained_pin, value, pin = prepared
    paths = {name: tmp_path / (name+".json") for name in ("audit", "roster", "packet", "verified")}
    gate.write_json(paths["audit"], retained)
    gate.write_json(paths["roster"], value)
    flags = ["--repository", str(root), "--audit", str(paths["audit"]), "--audit-sha256", retained_pin,
             "--roster", str(paths["roster"]), "--roster-sha256", pin]
    assert packets.main(["capture", *flags, "--output", str(paths["packet"])]) == 0
    result = gate.read_json(paths["packet"])
    assert packets.main(["verify", *flags, "--report", str(paths["packet"]), "--report-sha256",
                         result["sha256"], "--output", str(paths["verified"])]) == 0
    assert gate.read_json(paths["verified"]) == result
    assert packets.main(["capture", *flags, "--output", str(paths["packet"])]) == 2
    assert packets.main(["capture", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert str(root) not in capsys.readouterr().out
