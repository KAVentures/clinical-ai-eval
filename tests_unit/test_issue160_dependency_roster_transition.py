"""Exact dependency roster transitions against actual local synthetic Git histories."""
import copy
from pathlib import Path
import subprocess
import sys

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_dependency_roster_transition as transition
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_dependency_branch_audit import branch, commit, git, put, roster
from tests_unit.test_issue160_citation_traceability import reseal


def snapshot(root, old, new):
    return transition.capture(root, old, audit.pin_roster(old), new, audit.pin_roster(new))


def indexed(value):
    return {row["number"]: row for row in value["payload"]["branches"]}


def paths(row):
    return {path["path"]: path for path in row["changed_paths"]}


def start(root):
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    put(root, "base.py", "original\n")
    put(root, "delete.py", "delete\n")
    put(root, "shared.py", "shared\n")
    return commit(root, "baseline")


@pytest.fixture
def refreshed(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "dependency")
    put(root, "base.py", "old dependency proposal\n")
    put(root, "unchanged.py", "unchanged dependency proposal\n")
    old_head = commit(root, "old dependency")
    put(root, "new.py", "new independent fix\n")
    (root / "delete.py").unlink()
    new_head = commit(root, "advanced dependency")
    git(root, "checkout", "-b", "omitted", base)
    put(root, "omitted.py", "still needs review\n")
    omitted = commit(root, "omitted proposal")
    git(root, "checkout", "-b", "added", base)
    put(root, "added.py", "newly listed proposal\n")
    added = commit(root, "newly listed proposal")
    git(root, "checkout", "-b", "candidate", old_head)
    old_candidate = commit(root, "integration observation") if git(root, "status", "--porcelain") else old_head
    put(root, "new.py", "new independent fix\n")
    (root / "delete.py").unlink()
    # The new tip delta is present, but a prior dependency path has
    # been reverted. Exact delta coverage must not imply whole proposal.
    put(root, "base.py", "original\n")
    new_candidate = commit(root, "backport fix and revert prior path")
    old = roster(base, old_candidate, [
        branch(1, base, old_head), branch(2, base, omitted), branch(4, base, base),
    ])
    new = roster(base, new_candidate, [
        branch(1, base, new_head, draft=True), branch(3, base, added), branch(4, base, base),
    ])
    return root, old, new


def test_forward_tip_exact_delta_without_ancestry_is_not_whole_proposal_preservation(refreshed):
    root, old, new = refreshed
    value = snapshot(root, old, new)
    p = value["payload"]
    assert p["previous_roster_sha256"] == audit.pin_roster(old)
    assert p["current_roster_sha256"] == audit.pin_roster(new)
    assert p["previous_branch_count"] == p["current_branch_count"] == 3
    assert p["distinct_branch_count"] == 4
    assert p["roster_state_counts"] == {"retained": 2, "newly_listed": 1, "no_longer_listed": 1}
    assert p["main_relation"] == "identical"
    assert p["candidate_relation"] == "forward"
    assert p["forward_head_pr_numbers"] == [1]
    assert p["nonempty_tip_delta_matching_candidate_pr_numbers"] == [1]
    assert p["newly_listed_pr_numbers"] == [3]
    assert p["no_longer_listed_pr_numbers"] == [2]
    first = indexed(value)[1]
    assert first["head_relation"] == "forward"
    assert first["fork_relation"] == first["base_relation"] == "identical"
    assert first["changed_roster_fields"] == ["draft", "head_commit"]
    assert first["previous"]["head_is_ancestor_of_candidate"]
    assert not first["current"]["head_is_ancestor_of_candidate"]
    assert first["previous_proposed_path_count"] == 2
    assert first["current_proposed_path_count"] == 4
    assert first["relevant_path_count"] == 4
    assert first["expanded_changed_path_count"] == 3
    assert first["unchanged_observation_path_count"] == 1
    assert first["tip_delta_available"]
    assert first["tip_delta_path_count"] == 2
    assert first["tip_delta_on_current_candidate_counts"] == {
        "matches_current_tip": 2, "matches_previous_tip": 0, "different_from_both": 0}
    assert first["tip_delta_on_previous_candidate_counts"]["matches_previous_tip"] == 2
    assert first["tip_delta_on_current_main_counts"]["matches_previous_tip"] == 2
    assert first["all_nonempty_tip_delta_paths_match_current_candidate"]
    assert not first["all_nonempty_current_proposed_paths_match_candidate"]
    assert first["previous_proposal_on_previous_candidate_counts"]["matches_proposal"] == 2
    assert first["previous_proposal_on_current_candidate_counts"]["matches_fork_base"] == 1
    assert first["current_proposal_on_current_candidate_counts"]["matches_proposal"] == 3
    assert first["current_proposal_on_current_candidate_counts"]["matches_fork_base"] == 1
    rows = paths(first)
    assert set(rows) == {"base.py", "delete.py", "new.py"}
    assert rows["base.py"]["tip_delta"] is None
    assert rows["base.py"]["proposal_transition"] == "unchanged"
    assert rows["base.py"]["reasons"] == ["candidate_entry_changed"]
    assert rows["base.py"]["previous_proposal_on_previous_candidate"] == "matches_proposal"
    assert rows["base.py"]["previous_proposal_on_current_candidate"] == "matches_fork_base"
    assert rows["delete.py"]["tip_delta"]["current_tip_entry"] is None
    assert rows["delete.py"]["tip_delta"]["change_kind"] == "removed"
    assert rows["new.py"]["tip_delta"]["previous_tip_entry"] is None
    assert rows["new.py"]["tip_delta"]["change_kind"] == "added"
    assert rows["new.py"]["proposal_transition"] == "new"
    assert p["closed_dependency_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in transition.FLAGS)
    assert all(row["independent_review_required"] and not row["dependency_closed"] for row in p["branches"])
    assert transition.verify(value, value["sha256"], root, old, audit.pin_roster(old),
                             new, audit.pin_roster(new)) == value
    assert git(root, "status", "--porcelain") == ""


def test_removed_new_and_empty_dependency_distinct_from_empty_tip_delta(refreshed):
    root, old, new = refreshed
    rows = indexed(snapshot(root, old, new))
    omitted, added, empty = rows[2], rows[3], rows[4]
    assert omitted["roster_state"] == "no_longer_listed"
    assert omitted["previous"] is not None and omitted["current"] is None
    assert omitted["head_relation"] is None
    assert omitted["tip_delta_available"] is False
    assert omitted["tip_delta_path_count"] is None
    assert omitted["tip_delta_on_current_candidate_counts"] is None
    assert omitted["previous_proposed_path_count"] == 1
    assert omitted["current_proposed_path_count"] == 0
    assert paths(omitted)["omitted.py"]["proposal_transition"] == "withdrawn"
    assert not omitted["dependency_closed"]
    assert added["roster_state"] == "newly_listed"
    assert added["previous"] is None and added["current"] is not None
    assert added["tip_delta_path_count"] is None
    assert paths(added)["added.py"]["proposal_transition"] == "new"
    assert not added["all_nonempty_current_proposed_paths_match_candidate"]
    assert empty["roster_state"] == "retained"
    assert empty["head_relation"] == "identical"
    assert empty["tip_delta_available"]
    assert empty["tip_delta_path_count"] == 0
    assert empty["tip_delta_on_current_candidate_counts"] == {key: 0 for key in transition.TIP_STATES}
    assert not empty["all_nonempty_tip_delta_paths_match_current_candidate"]
    assert not empty["all_nonempty_current_proposed_paths_match_candidate"]


def test_unchanged_roster_has_complete_denominators_but_no_expanded_paths(refreshed):
    root, old, _ = refreshed
    p = snapshot(root, old, old)["payload"]
    assert p["candidate_relation"] == p["main_relation"] == "identical"
    assert p["retained_head_relation_counts"] == {
        "identical": 3, "forward": 0, "rewound": 0, "diverged": 0}
    assert p["relevant_source_reference_count"] == 3
    assert p["expanded_changed_source_reference_count"] == 0
    assert p["unchanged_observation_reference_count"] == 3
    assert all(row["changed_paths"] == [] for row in p["branches"])
    assert all(row["changed_roster_fields"] == [] for row in p["branches"])
    assert not p["previous_ci_success_carried_forward"]


def test_reversed_transition_exposes_rewound_heads_and_candidate(refreshed):
    root, old, new = refreshed
    p = snapshot(root, new, old)["payload"]
    assert p["candidate_relation"] == "rewound"
    assert p["rewound_or_diverged_head_pr_numbers"] == [1]
    first = p["branches"][0]
    assert first["head_relation"] == "rewound"
    assert first["tip_delta_on_current_candidate_counts"]["matches_current_tip"] == 2
    assert first["all_nonempty_tip_delta_paths_match_current_candidate"]
    assert not first["dependency_closed"]


def test_divergent_head_and_candidate_are_explicit(refreshed):
    root, old, new = refreshed
    git(root, "checkout", "-b", "rewritten", old["main_commit"])
    put(root, "base.py", "rewritten independent proposal\n")
    put(root, "other.py", "new divergent proposal\n")
    rewritten = commit(root, "rewrite dependency")
    changed = copy.deepcopy(new)
    changed["candidate_commit"] = rewritten
    changed["branches"][0]["head_commit"] = rewritten
    p = snapshot(root, old, changed)["payload"]
    first = p["branches"][0]
    assert p["candidate_relation"] == "diverged"
    assert first["head_relation"] == "diverged"
    assert first["current"]["head_is_ancestor_of_candidate"]
    assert first["all_nonempty_tip_delta_paths_match_current_candidate"]
    assert p["rewound_or_diverged_head_pr_numbers"] == [1]
    assert paths(first)["base.py"]["proposal_transition"] == "changed_proposal"
    assert paths(first)["unchanged.py"]["proposal_transition"] == "withdrawn"
    assert not first["supersession_authorized"]


def test_base_drift_can_change_proposal_without_head_delta(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "dependency")
    put(root, "base.py", "first\n")
    first = commit(root, "first")
    put(root, "base.py", "second\n")
    head = commit(root, "second")
    old = roster(base, head, [branch(1, base, head)])
    new = roster(base, head, [branch(1, first, head, base_ref="stacked")])
    first_row = indexed(snapshot(root, old, new))[1]
    assert first_row["head_relation"] == "identical"
    assert first_row["base_relation"] == first_row["fork_relation"] == "forward"
    assert first_row["tip_delta_path_count"] == 0
    assert first_row["proposal_transition_counts"]["changed_fork"] == 1
    row = paths(first_row)["base.py"]
    assert row["proposal_transition"] == "changed_fork"
    assert row["previous_proposal"]["proposed_entry"] == row["current_proposal"]["proposed_entry"]
    assert row["previous_proposal"]["fork_entry"] != row["current_proposal"]["fork_entry"]
    assert row["tip_delta"] is None
    assert row["reasons"] == ["proposal_changed"]


def test_main_drift_is_visible_even_without_changed_tip_or_candidate(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "dependency")
    put(root, "base.py", "first\n")
    head = commit(root, "proposal")
    old = roster(base, head, [branch(1, base, head)])
    new = roster(head, head, [branch(1, base, head)])
    p = snapshot(root, old, new)["payload"]
    assert p["main_relation"] == "forward"
    assert p["candidate_relation"] == "identical"
    row = p["branches"][0]
    assert row["tip_delta_path_count"] == 0
    assert row["expanded_changed_path_count"] == 1
    assert paths(row)["base.py"]["reasons"] == ["main_entry_changed"]
    assert row["current"]["head_is_ancestor_of_main"]


def test_file_mode_symlink_and_file_directory_changes_are_exact(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "dependency")
    put(root, "mode.sh", "echo synthetic\n")
    put(root, "node", "old file\n")
    first = commit(root, "first")
    git(root, "update-index", "--chmod=+x", "mode.sh")
    (root / "node").unlink()
    put(root, "node/child.py", "new child\n")
    try:
        (root / "link").symlink_to("base.py")
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    # Keep executable bit on worktree so git add does not undo the mode.
    (root / "mode.sh").chmod(0o755)
    head = commit(root, "mode and directory change")
    old = roster(base, first, [branch(1, base, first)])
    new = roster(base, head, [branch(1, base, head)])
    row = indexed(snapshot(root, old, new))[1]
    changes = paths(row)
    assert row["tip_delta_path_count"] == 4
    assert changes["node"]["tip_delta"]["change_kind"] == "removed"
    assert changes["node/child.py"]["tip_delta"]["change_kind"] == "added"
    assert changes["link"]["tip_delta"]["current_tip_entry"]["mode"] == "120000"
    before = changes["mode.sh"]["tip_delta"]["previous_tip_entry"]
    after = changes["mode.sh"]["tip_delta"]["current_tip_entry"]
    assert before["mode"] == "100644" and after["mode"] == "100755"
    assert before["oid"] == after["oid"]
    assert row["all_nonempty_tip_delta_paths_match_current_candidate"]


@pytest.mark.parametrize("kind", ["previous_pin", "current_pin", "bad_previous", "candidate_pr", "format", "repository"])
def test_scope_and_pins_are_checked_before_git_access(refreshed, monkeypatch, kind):
    root, old, new = refreshed
    old, new = copy.deepcopy(old), copy.deepcopy(new)
    a, b = audit.pin_roster(old), audit.pin_roster(new)
    if kind == "previous_pin":
        a = "f"*64
    elif kind == "current_pin":
        b = "f"*64
    elif kind == "bad_previous":
        old["unexpected"] = True
    elif kind == "candidate_pr":
        new["candidate_pr"] = 999
        b = audit.pin_roster(new)
    elif kind == "format":
        new["object_format"] = "sha256"
        new["main_commit"] = new["candidate_commit"] = "a"*64
        for row in new["branches"]:
            row["base_commit"] = row["head_commit"] = "b"*64
        b = audit.pin_roster(new)
    else:
        new["repository"] = "other/repo"
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid scope reached Git"))
    with pytest.raises(ValueError):
        transition.capture(root, old, a, new, b)


def test_missing_local_commit_and_non_descendant_candidate_refused(refreshed):
    root, old, new = refreshed
    changed = copy.deepcopy(new)
    changed["branches"][0]["head_commit"] = "f"*40
    with pytest.raises(ValueError):
        snapshot(root, old, changed)
    changed = copy.deepcopy(new)
    changed["main_commit"] = new["branches"][0]["head_commit"]
    with pytest.raises(ValueError, match="pinned main"):
        snapshot(root, old, changed)


def test_reference_and_document_budgets_are_enforced(refreshed, monkeypatch):
    root, old, new = refreshed
    monkeypatch.setattr(audit, "MAX_REFERENCES", 1)
    with pytest.raises(ValueError, match="source reference limit"):
        snapshot(root, old, new)
    monkeypatch.setattr(audit, "MAX_REFERENCES", 120_000)
    monkeypatch.setattr(gate, "MAX_DOC_BYTES", 1)
    with pytest.raises(ValueError, match="document budget"):
        snapshot(root, old, new)


@pytest.mark.parametrize("kind", ["authority", "count", "tip", "omission", "pin"])
def test_resealed_transition_cannot_promote_or_hide_evidence(refreshed, kind):
    root, old, new = refreshed
    value = snapshot(root, old, new)
    pin = value["sha256"]
    if kind == "pin":
        pin = "f"*64
    else:
        def edit(p):
            if kind == "authority":
                p["supersession_authorized"] = True
            elif kind == "count":
                p["relevant_source_reference_count"] += 1
            elif kind == "tip":
                p["branches"][0]["all_nonempty_current_proposed_paths_match_candidate"] = True
            else:
                p["no_longer_listed_pr_numbers"] = []
        value = reseal(value, edit)
        pin = value["sha256"]
    with pytest.raises(ValueError):
        transition.verify(value, pin, root, old, audit.pin_roster(old), new, audit.pin_roster(new))


def test_cli_actual_module_capture_verify_and_output_boundary(refreshed, tmp_path):
    root, old, new = refreshed
    previous, current = tmp_path / "old.json", tmp_path / "new.json"
    gate.write_json(previous, old)
    gate.write_json(current, new)
    args = ["--repository", str(root), "--previous-roster", str(previous),
            "--previous-roster-sha256", audit.pin_roster(old), "--current-roster", str(current),
            "--current-roster-sha256", audit.pin_roster(new)]
    output = tmp_path / "transition.json"
    command = [sys.executable, "-m", "tools.issue160_dependency_roster_transition"]
    checkout = Path(transition.__file__).resolve().parents[1]
    def run(action, *extra):
        return subprocess.run([*command, action, *args, *extra], cwd=checkout,
                              capture_output=True, text=True, timeout=90)
    result = run("capture", "--output", str(output))
    assert result.returncode == 0
    value = gate.read_json(output)
    assert value == snapshot(root, old, new)
    assert result.stdout.strip() == value["sha256"]
    verified = tmp_path / "verified.json"
    result = run("verify", "--report", str(output), "--report-sha256", value["sha256"],
                 "--output", str(verified))
    assert result.returncode == 0
    assert gate.read_json(verified) == value
    assert run("capture", "--output", str(output)).returncode == 2
    assert run("capture", "--output", str(root / "forbidden.json")).returncode == 2
    assert git(root, "status", "--porcelain") == ""



def test_shared_tree_pass_produces_exact_canonical_audits(refreshed, monkeypatch):
    root, old, new = refreshed
    op, np = audit.pin_roster(old), audit.pin_roster(new)
    prior = audit.capture(root, old, op)
    current = audit.capture(root, new, np)
    expected = transition.capture(root, old, op, new, np)
    seen = []
    original = gate.Git.tree

    def track(self, oid):
        seen.append(oid)
        return original(self, oid)

    monkeypatch.setattr(gate.Git, "tree", track)
    actual, a, b = transition.capture_components(root, old, op, new, np)
    assert (actual, a, b) == (expected, prior, current)
    # The common root trees are read once. The changed dependency's
    # new head is not a root and is read once in its branch pair.
    for oid in {old["main_commit"], old["candidate_commit"], new["candidate_commit"],
                new["branches"][0]["head_commit"]}:
        assert seen.count(oid) == 1
    assert len(seen) == len(set(seen))


def test_identical_roster_transition_shares_same_branch_pair_trees(refreshed, monkeypatch):
    root, old, _ = refreshed
    pin = audit.pin_roster(old)
    expected = audit.capture(root, old, pin)
    seen = []
    original = gate.Git.tree

    def track(self, oid):
        seen.append(oid)
        return original(self, oid)

    monkeypatch.setattr(gate.Git, "tree", track)
    delta, a, b = transition.capture_components(root, old, pin, old, pin)
    assert a == b == expected
    assert delta["payload"]["expanded_changed_source_reference_count"] == 0
    assert seen.count(old["branches"][1]["head_commit"]) == 1
    assert seen.count(old["main_commit"]) == 1


def test_shared_tree_pass_preserves_audit_overlap_and_prefix_semantics(tmp_path):
    root = tmp_path / "repo"
    base = start(root)
    git(root, "checkout", "-b", "first")
    put(root, "shared.py", "one\n")
    put(root, "node", "old file\n")
    first = commit(root, "first")
    git(root, "checkout", "-b", "second", base)
    put(root, "shared.py", "two\n")
    put(root, "node/child.py", "child\n")
    second = commit(root, "second")
    old = roster(base, first, [branch(1, base, first)])
    new = roster(base, first, [branch(1, base, first), branch(2, base, second)])
    _, a, b = transition.capture_components(root, old, audit.pin_roster(old), new, audit.pin_roster(new))
    assert a == audit.capture(root, old, audit.pin_roster(old))
    assert b == audit.capture(root, new, audit.pin_roster(new))
    assert b["payload"]["shared_proposal_paths"][0]["different_proposed_entries"]
    assert b["payload"]["file_directory_proposal_overlaps"][0]["prefix"] == "node"


def test_transition_is_invariant_to_roster_order(refreshed):
    root, old, new = refreshed
    expected = snapshot(root, old, new)
    old, new = copy.deepcopy(old), copy.deepcopy(new)
    old["branches"].reverse()
    new["branches"].reverse()
    assert snapshot(root, old, new) == expected



@pytest.mark.parametrize("kind", ["expanded_count", "omitted_count", "proposal_count", "reason",
                                  "tip_count", "tip_state", "residual", "duplicate_path", "closure",
                                  "top_count", "relation_counts"])
def test_compact_transition_checks_retained_denominators_without_git(refreshed, monkeypatch, kind):
    root, old, new = refreshed
    value = snapshot(root, old, new)
    assert transition.validate_compact(value, value["sha256"]) == value["payload"]

    def edit(p):
        row = p["branches"][0]
        if kind == "expanded_count":
            row["expanded_changed_path_count"] += 1
        elif kind == "omitted_count":
            row["unchanged_observation_path_count"] += 1
        elif kind == "proposal_count":
            row["proposal_transition_counts"]["unchanged"] += 1
        elif kind == "reason":
            row["changed_paths"][0]["reasons"] = []
        elif kind == "tip_count":
            row["tip_delta_path_count"] = 0
        elif kind == "tip_state":
            tip = next(item["tip_delta"] for item in row["changed_paths"] if item["tip_delta"] is not None)
            tip["current_candidate_state"] = "matches_previous_tip"
        elif kind == "residual":
            counter = row["previous_proposal_on_previous_candidate_counts"]
            counter["matches_proposal"] -= 1
            counter["different_from_both"] += 1
        elif kind == "duplicate_path":
            row["changed_paths"][1]["path"] = row["changed_paths"][0]["path"]
        elif kind == "closure":
            row["dependency_closed"] = True
        elif kind == "top_count":
            p["relevant_source_reference_count"] += 1
        else:
            p["retained_head_relation_counts"]["forward"] += 1
    altered = reseal(value, edit)
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("compact validation accessed Git"))
    with pytest.raises(ValueError):
        transition.validate_compact(altered, altered["sha256"])
