"""Synthetic Git handoffs: exact source observations, never release authority."""
import copy
import subprocess
import sys

import pytest

from tools import issue160_cross_pr_source_handoff as handoff
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_dependency_branch_audit import branch, commit, git, put, roster


@pytest.fixture
def scenario(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    put(root, "common.py", "base\n")
    put(root, "remove.py", "base\n")
    base = commit(root, "base")
    git(root, "checkout", "-b", "dep")
    put(root, "common.py", "old proposal\n")
    put(root, "same.py", "unchanged proposal\n")
    (root / "remove.py").unlink()
    first = commit(root, "first")
    put(root, "new.py", "new proposal\n")
    second = commit(root, "second")
    git(root, "checkout", "-b", "omitted", base)
    put(root, "omitted.py", "not present\n")
    omitted = commit(root, "omitted")
    git(root, "checkout", "-b", "successor", first)
    put(root, "common.py", "base\n")
    put(root, "new.py", "new proposal\n")
    put(root, "additional.py", "outside proposal\n")
    successor = commit(root, "successor")
    old = roster(base, first, [branch(1, base, first), branch(2, base, omitted),
                               branch(4, base, base)])
    old["candidate_pr"] = 168
    new = roster(base, successor, [branch(1, base, second), branch(4, base, base),
                                    branch(168, base, first)])
    new["candidate_pr"] = 170
    return root, old, new


def args(scenario):
    root, old, new = scenario
    return root, old, audit.pin_roster(old), new, audit.pin_roster(new)


def observe(scenario):
    return handoff.capture(*args(scenario), authorized=True)


def by_number(payload):
    return {row["number"]: row for row in payload["dependencies"]}


def test_cross_pr_source_handoff_retains_prior_proposals(scenario):
    value = observe(scenario)
    p = value["payload"]
    assert p["previous"]["pr"] == 168 and p["current"]["pr"] == 170
    assert p["candidate_relation"] == "forward" and p["main_relation"] == "identical"
    assert p["roster_counts"] == {"retained": 2, "previous_only": 1, "current_only": 1}
    assert p["previous_dependency_count"] == p["current_dependency_count"] == 3
    assert p["dependency_union_count"] == 4
    rows = by_number(p)
    first = rows[1]
    old = first["previous_proposal"]
    new = first["current_proposal"]
    assert old["proposal_path_count"] == 3
    assert new["proposal_path_count"] == 4
    assert old["before_all_nonempty_paths_match"]
    assert not old["after_all_nonempty_paths_match"]
    assert old["lost_exact_matches"] == 1
    assert new["lost_exact_matches"] == new["gained_exact_matches"] == 1
    assert old["after_counts"] == {"matches_proposal": 2, "matches_fork_base": 1,
                                  "different_from_both": 0}
    assert new["after_counts"]["matches_proposal"] == 3
    assert first["previous_head_ancestor_of_current_candidate"]
    assert not first["current_head_ancestor_of_previous_candidate"]
    assert rows[2]["current_proposal"] is None
    assert rows[2]["previous_proposal"]["proposal_path_count"] == 1
    assert rows[4]["current_proposal"]["empty_proposal"]
    assert not rows[4]["current_proposal"]["after_all_nonempty_paths_match"]
    assert rows[168]["is_previous_candidate"]
    assert rows[168]["previous_proposal"] is None
    assert p["previous_candidate_listed_as_current_dependency"]
    assert p["candidate_delta"]["counts"] == {"added": 2, "removed": 0, "changed": 1}
    assert {x["path"] for x in p["candidate_delta"]["paths"]} == {
        "common.py", "new.py", "additional.py"}
    assert p["new_pr_exact_review_required"]
    assert all(not p[k] for k in handoff.FLAGS)
    assert all(row["independent_review_required"] and not row["dependency_closed"]
               for row in rows.values())
    assert handoff.verify(value, value["sha256"], *args(scenario), authorized=True) == value
    assert git(scenario[0], "status", "--porcelain") == ""


def test_equal_candidate_commits_do_not_transfer_authority(scenario):
    root, old, new = scenario
    new = copy.deepcopy(new)
    new["candidate_commit"] = old["candidate_commit"]
    result = observe((root, old, new))["payload"]
    assert result["candidate_relation"] == "identical"
    assert result["candidate_delta"]["changed_path_count"] == 0
    assert result["new_pr_exact_review_required"]
    assert result["historical_ci_transferred"] is False
    assert result["historical_review_transferred"] is False


def test_reverse_direction_keeps_both_rosters(scenario):
    root, old, new = scenario
    result = observe((root, new, old))["payload"]
    assert result["candidate_relation"] == "rewound"
    assert result["current_candidate_listed_as_previous_dependency"]
    assert by_number(result)[168]["roster_state"] == "previous_only"


def test_reordered_roster_is_canonically_equivalent(scenario):
    root, old, new = scenario
    old = copy.deepcopy(old)
    new = copy.deepcopy(new)
    old["branches"].reverse()
    new["branches"].reverse()
    assert observe((root, old, new)) == observe(scenario)


@pytest.mark.parametrize("kind", ["authority", "pin", "same_pr", "format"])
def test_invalid_scope_refused_before_native_audits(scenario, monkeypatch, kind):
    root, old, old_pin, new, new_pin = args(scenario)
    allowed = True
    if kind == "authority":
        allowed = 1  # strict bool, not truthiness
    elif kind == "pin":
        old_pin = "0" * 64
    elif kind == "same_pr":
        old = copy.deepcopy(old)
        old["candidate_pr"] = 170
        old_pin = audit.pin_roster(old)
    else:
        new = copy.deepcopy(new)
        new["object_format"] = "sha256"
        for name in ("main_commit", "candidate_commit"):
            new[name] = "a" * 64
        for row in new["branches"]:
            row["base_commit"] = row["head_commit"] = "b" * 64
        new_pin = audit.pin_roster(new)
    def unexpected(*a, **k):
        pytest.fail("native audit must not run")
    monkeypatch.setattr(audit, "capture", unexpected)
    with pytest.raises(gate.GateError):
        handoff.capture(root, old, old_pin, new, new_pin, authorized=allowed)


@pytest.mark.parametrize("mutation", ["authority", "omission", "delta", "state", "audit", "roster"])
def test_resealed_receipts_fail_independent_replay(scenario, mutation):
    original = observe(scenario)
    p = copy.deepcopy(original["payload"])
    if mutation == "authority":
        p["historical_ci_transferred"] = True
    elif mutation == "omission":
        p["dependencies"].pop()
    elif mutation == "delta":
        p["candidate_delta"]["paths"].pop()
    elif mutation == "state":
        p["dependencies"][0]["previous_proposal"]["lost_exact_matches"] = 0
    elif mutation == "audit":
        p["previous"]["audit_sha256"] = "0" * 64
    else:
        p["roster_counts"]["retained"] = 0
    forged = gate.seal(handoff.SCHEMA, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        handoff.verify(forged, forged["sha256"], *args(scenario), authorized=True)
    with pytest.raises(gate.GateError):
        handoff.verify(forged, original["sha256"], *args(scenario), authorized=True)


def test_native_input_missing_and_aggregate_budget(scenario, monkeypatch):
    root, old, new = scenario
    wrong = copy.deepcopy(new)
    wrong["candidate_commit"] = "a" * 40
    with pytest.raises(gate.GateError):
        observe((root, old, wrong))
    monkeypatch.setattr(handoff, "MAX_REFERENCES", 1)
    with pytest.raises(gate.GateError, match="aggregate"):
        observe(scenario)


def test_projection_counts_state_changes_without_conflating_absence():
    before = {"a": {"mode": "100644", "type": "blob", "oid": "a" * 40}}
    after = {}
    branch_row = {"fork_commit": "a" * 40, "head_commit": "b" * 40,
                  "changed_path_count": 1,
                  "paths": [{"path": "a", "fork_entry": before["a"], "proposed_entry": None}]}
    value = handoff._projection(branch_row, before, after)
    assert value["gained_exact_matches"] == 1
    assert value["after_all_nonempty_paths_match"]
    assert value["changed_candidate_entries"][0]["after_entry"] is None
    assert sum(x["count"] for x in value["state_transitions"]) == 1
    assert handoff._projection(None, before, after) is None


def test_cli_exclusive_private_capture_and_replay(scenario, tmp_path):
    root, old, old_pin, new, new_pin = args(scenario)
    old_path, new_path = tmp_path / "old.json", tmp_path / "new.json"
    gate.write_json(old_path, old)
    gate.write_json(new_path, new)
    result, replay = tmp_path / "handoff.json", tmp_path / "replay.json"
    common = ["--repository", str(root), "--previous-roster", str(old_path),
              "--previous-roster-sha256", old_pin, "--current-roster", str(new_path),
              "--current-roster-sha256", new_pin]
    def run(action, output, *extra):
        return subprocess.run([sys.executable, "-m", "tools.issue160_cross_pr_source_handoff",
                               action, *common, "--output", str(output), *extra],
                              capture_output=True, text=True, check=False)
    assert run("capture", result).returncode == 2
    assert not result.exists()
    assert run("capture", root / "unsafe.json", "--confirm-private-custody").returncode == 2
    first = run("capture", result, "--confirm-private-custody")
    assert first.returncode == 0, first.stderr
    pin = first.stdout.strip()
    assert pin == gate.read_json(result)["sha256"]
    assert run("capture", result, "--confirm-private-custody").returncode == 2
    second = run("verify", replay, "--confirm-private-custody", "--report", str(result),
                 "--report-sha256", pin)
    assert second.returncode == 0, second.stderr
    assert result.read_bytes() == replay.read_bytes()
