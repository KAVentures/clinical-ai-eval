"""Native cross-candidate review navigation and non-transfer invariants."""
import copy
import subprocess
import sys

import pytest

from tools import issue160_cross_pr_review_worklist as worklist
from tools import issue160_cross_pr_source_handoff as handoff
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_source_review_packets as packets
from tests_unit.test_issue160_cross_pr_source_handoff import scenario, args, observe
from tests_unit.test_issue160_dependency_branch_audit import branch, commit, git, put


def inputs(scenario):
    value = observe(scenario)
    return value, value["sha256"], *args(scenario)


def build(scenario):
    return worklist.capture(*inputs(scenario), authorized=True)


def branches(value):
    return {row["dependency_pr"]: row for row in value["payload"]["branches"]}


def paths(row):
    return {path["path"]: path for path in row["paths"]}


def delta(value):
    return {row["path"]: row for row in value["payload"]["candidate_changes"]}


def test_complete_native_navigation(scenario):
    value = build(scenario)
    p = value["payload"]
    assert p["branch_count"] == 4
    assert p["proposal_union_path_reference_count"] == 8
    assert p["candidate_delta_count"] == 3
    assert p["candidate_delta_outside_all_proposals_count"] == 1
    assert p["roster_counts"] == {"retained": 2, "previous_only": 1, "current_only": 1}
    indexed = branches(value)
    assert indexed[1]["union_path_count"] == 4
    assert indexed[1]["previous_path_count"] == 3
    assert indexed[1]["current_path_count"] == 4
    assert indexed[1]["previous"]["specific_path_task_count"] == 0
    assert indexed[1]["current"]["specific_path_task_count"] == 3
    assert indexed[4]["previous"]["empty_proposal"]
    assert indexed[4]["current"]["empty_proposal"]
    assert indexed[4]["paths"] == []
    assert indexed[4]["independent_branch_review_required"]
    assert indexed[168]["previous"] is None
    assert indexed[2]["current"] is None
    assert p["closed_dependency_count"] == p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in worklist.FLAGS)
    assert all(row["independent_branch_review_required"] and not row["dependency_closed"]
               for row in p["branches"])
    assert worklist.verify(value, value["sha256"], *inputs(scenario), authorized=True) == value
    assert git(scenario[0], "status", "--porcelain") == ""


def test_path_task_contexts_and_changed_proposals(scenario):
    value = build(scenario)
    p = value["payload"]
    indexed = branches(value)
    first = paths(indexed[1])
    common = first["common.py"]
    assert common["proposal_state"] == "same_entries"
    assert common["previous_proposal"]["candidate_state"] == "matches_proposal"
    assert common["current_proposal"]["candidate_state"] == "matches_fork_base"
    assert common["previous_link"]["state"] == "branch_review_only"
    assert common["current_link"]["state"] == "specific_path_task"
    assert common["task_link_state"] == "current_specific_only"
    assert common["current_link"]["path_task_id"] == packets._path_task_id(
        p["current"]["audit_sha256"], 1, "common.py")
    assert common["previous_link"]["branch_task_id"] == packets._branch_task_id(
        p["previous"]["audit_sha256"], 1)
    assert common["current_link"]["branch_task_id"] != common["previous_link"]["branch_task_id"]
    assert common["current_link"]["path_task_context_sha256"]
    assert "candidate_matches_fork_instead_of_proposal" in common["current_link"]["reasons"]
    assert "shared_proposal_path" in common["current_link"]["reasons"]
    assert common["independent_review_required"] and not common["historical_resolution_transferred"]
    assert first["new.py"]["proposal_state"] == "current_only"
    assert first["new.py"]["previous_link"]["state"] == "outside_proposal_branch_review"
    assert first["new.py"]["previous_proposal"] is None
    assert first["new.py"]["current_link"]["state"] == "branch_review_only"
    assert first["same.py"]["candidate_delta_row_id"] is None
    absent = paths(indexed[2])["omitted.py"]
    assert absent["proposal_state"] == "previous_only"
    assert absent["current_link"]["state"] == "dependency_not_listed"
    assert absent["current_link"]["branch_task_id"] is None
    assert absent["previous_link"]["state"] == "specific_path_task"
    assert absent["task_link_state"] == "previous_specific_only"


def test_delta_links_include_multiple_proposals_without_double_count(scenario):
    value = build(scenario)
    rows = delta(value)
    assert rows["additional.py"]["outside_all_declared_proposals"]
    assert rows["additional.py"]["proposal_links"] == []
    assert rows["new.py"]["proposal_reference_count"] == 1
    assert rows["common.py"]["proposal_reference_count"] == 2
    assert [x["dependency_pr"] for x in rows["common.py"]["proposal_links"]] == [1, 168]
    for row in rows.values():
        assert row["independent_review_required"] and not row["review_completed"]
        for ref in row["proposal_links"]:
            linked = paths(branches(value)[ref["dependency_pr"]])[row["path"]]
            assert linked["row_id"] == ref["proposal_row_id"]
            assert linked["candidate_delta_row_id"] == row["row_id"]
            assert ref["previous_proposal_present"] == (linked["previous_proposal"] is not None)
            assert ref["current_proposal_present"] == (linked["current_proposal"] is not None)


def test_same_candidate_object_still_has_distinct_packet_context(scenario):
    root, old, new = scenario
    new = copy.deepcopy(new)
    new["candidate_commit"] = old["candidate_commit"]
    value = build((root, old, new))
    p = value["payload"]
    assert not p["candidate_changes"]
    assert p["candidate_delta_count"] == 0
    first = branches(value)[1]
    assert first["previous"]["branch_task_id"] != first["current"]["branch_task_id"]
    assert p["previous_source_packets_sha256"] != p["current_source_packets_sha256"]
    assert not p["historical_notes_transferred"]


def test_reversed_observation_is_not_implicit_chronology(scenario):
    root, old, new = scenario
    value = build((root, new, old))
    first = paths(branches(value)[1])
    assert first["new.py"]["proposal_state"] == "previous_only"
    assert first["common.py"]["task_link_state"] == "previous_specific_only"
    assert delta(value)["additional.py"]["change_kind"] == "removed"
    assert branches(value)[168]["roster_state"] == "previous_only"


def test_reordered_roster_is_canonical(scenario):
    root, old, new = scenario
    old, new = copy.deepcopy(old), copy.deepcopy(new)
    old["branches"].reverse()
    new["branches"].reverse()
    assert build((root, old, new)) == build(scenario)


def test_changed_proposed_entry_and_fork_are_not_same_subject_equivalence(scenario):
    root, old, new = scenario
    new = copy.deepcopy(new)
    git(root, "checkout", "-b", "new-fork", old["main_commit"])
    put(root, "common.py", "changed fork\n")
    fork = commit(root, "changed fork")
    put(root, "common.py", "new proposal at changed fork\n")
    head = commit(root, "new proposal")
    new["branches"] = [branch(1, fork, head)]
    value = build((root, old, new))
    row = paths(branches(value)[1])["common.py"]
    assert row["proposal_state"] == "changed_fork_and_proposed_entry"
    assert row["previous_proposal"]["fork_entry"] != row["current_proposal"]["fork_entry"]
    assert row["previous_proposal"]["proposed_entry"] != row["current_proposal"]["proposed_entry"]
    assert row["independent_review_required"]


@pytest.mark.parametrize("old,new,expected", [
    (None, {"fork_entry": None, "proposed_entry": 1}, "current_only"),
    ({"fork_entry": None, "proposed_entry": 1}, None, "previous_only"),
    ({"fork_entry": 0, "proposed_entry": 1}, {"fork_entry": 0, "proposed_entry": 1}, "same_entries"),
    ({"fork_entry": 0, "proposed_entry": 1}, {"fork_entry": 2, "proposed_entry": 1}, "changed_fork"),
    ({"fork_entry": 0, "proposed_entry": 1}, {"fork_entry": 0, "proposed_entry": 2}, "changed_proposed_entry"),
    ({"fork_entry": 0, "proposed_entry": 1}, {"fork_entry": 2, "proposed_entry": 3},
     "changed_fork_and_proposed_entry"),
])
def test_proposal_state_truth_table(old, new, expected):
    assert worklist._proposal_state(old, new) == expected


@pytest.mark.parametrize("a,b,expected", [
    (None, None, "neither_specific"),
    ("x", None, "previous_specific_only"),
    (None, "y", "current_specific_only"),
    ("x", "y", "both_specific"),
])
def test_task_state_truth_table(a, b, expected):
    assert worklist._task_state({"path_task_id": a}, {"path_task_id": b}) == expected


@pytest.mark.parametrize("kind", ["authority", "bad_pin", "tampered_handoff", "budget", "missing_commit"])
def test_inputs_fail_closed(scenario, monkeypatch, kind):
    value, pin, root, old, old_pin, new, new_pin = inputs(scenario)
    authorized = True
    if kind == "authority":
        authorized = 1
    elif kind == "bad_pin":
        pin = "0" * 64
    elif kind == "tampered_handoff":
        p = copy.deepcopy(value["payload"])
        p["historical_review_transferred"] = True
        value = gate.seal(handoff.SCHEMA, p)
        pin = value["sha256"]
    elif kind == "budget":
        monkeypatch.setattr(worklist, "MAX_ROWS", 2)
    elif kind == "missing_commit":
        new = copy.deepcopy(new)
        new["candidate_commit"] = "a" * 40
        new_pin = audit.pin_roster(new)
    with pytest.raises(gate.GateError):
        worklist.capture(value, pin, root, old, old_pin, new, new_pin, authorized=authorized)


@pytest.mark.parametrize("kind", [
    "closed", "removed_branch", "removed_path", "removed_delta", "context",
    "note_transfer", "delta_link", "denominator", "omitted_candidate_delta",
])
def test_resealed_worklist_is_not_native_replay(scenario, kind):
    value = build(scenario)
    p = copy.deepcopy(value["payload"])
    if kind == "closed":
        p["closed_dependency_count"] = 1
    elif kind == "removed_branch":
        p["branches"].pop()
    elif kind == "removed_path":
        p["branches"][0]["paths"].pop()
    elif kind == "removed_delta":
        p["candidate_changes"].pop()
    elif kind == "context":
        p["branches"][0]["previous"]["branch_task_context_sha256"] = "a" * 64
    elif kind == "note_transfer":
        p["historical_notes_transferred"] = True
    elif kind == "delta_link":
        p["candidate_changes"][1]["proposal_links"] = []
    elif kind == "denominator":
        p["proposal_union_path_reference_count"] = 0
    else:
        p["candidate_delta_outside_all_proposals_count"] = 0
    forged = gate.seal(worklist.SCHEMA, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        worklist.verify(forged, forged["sha256"], *inputs(scenario), authorized=True)
    with pytest.raises(gate.GateError):
        worklist.verify(forged, value["sha256"], *inputs(scenario), authorized=True)


def test_packet_context_cross_candidate_substitution_is_rejected(scenario):
    _, previous, current = handoff._capture_components(*args(scenario), authorized=True)
    old_packets, new_packets = packets._project(previous), packets._project(current)
    with pytest.raises(gate.GateError, match="audit identity"):
        worklist._context(previous, new_packets)
    assert worklist._context(previous, old_packets)["audit_sha256"] == previous["sha256"]


def test_cli_private_exclusive_outputs(scenario, tmp_path):
    value, pin, root, old, old_pin, new, new_pin = inputs(scenario)
    old_path, new_path, handoff_path = (tmp_path / name for name in
                                        ("old.json", "new.json", "handoff.json"))
    for path, obj in ((old_path, old), (new_path, new), (handoff_path, value)):
        gate.write_json(path, obj)
    result, replay = tmp_path / "worklist.json", tmp_path / "replay.json"
    common = ["--repository", str(root), "--previous-roster", str(old_path),
              "--previous-roster-sha256", old_pin, "--current-roster", str(new_path),
              "--current-roster-sha256", new_pin, "--handoff", str(handoff_path),
              "--handoff-sha256", pin]
    def run(action, output, *extra):
        return subprocess.run([sys.executable, "-m", "tools.issue160_cross_pr_review_worklist",
                               action, *common, "--output", str(output), *extra],
                              capture_output=True, text=True, check=False)
    assert run("capture", result).returncode == 2
    assert not result.exists()
    assert run("capture", root / "unsafe.json", "--confirm-private-custody").returncode == 2
    assert run("capture", result, "--confirm-private-custody", "--report", str(handoff_path)).returncode == 2
    first = run("capture", result, "--confirm-private-custody")
    assert first.returncode == 0, first.stderr
    result_pin = first.stdout.strip()
    assert result_pin == gate.read_json(result)["sha256"]
    assert run("capture", result, "--confirm-private-custody").returncode == 2
    assert run("verify", replay, "--confirm-private-custody").returncode == 2
    second = run("verify", replay, "--confirm-private-custody", "--report", str(result),
                 "--report-sha256", result_pin)
    assert second.returncode == 0, second.stderr
    assert result.read_bytes() == replay.read_bytes()
