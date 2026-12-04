"""Multi-dependency content accounting against actual synthetic Git graphs."""
import copy
from pathlib import Path

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_multi_dependency_content as content
from tests_unit.test_issue160_dependency_branch_audit import graph, git, put, commit, branch, roster


def inputs(root, frozen):
    pin = audit.pin_roster(frozen)
    retained = audit.capture(root, frozen, pin)
    return root, frozen, pin, retained, retained["sha256"]


def ready(root, frozen):
    native = inputs(root, frozen)
    plan = content.freeze(*native)
    return plan, plan["sha256"], *native


def reseal(value, edit):
    payload = copy.deepcopy(value["payload"])
    edit(payload)
    return gate.seal(value["schema"], payload)


def entry(root, commit_id, path):
    return gate.Git(root).tree(commit_id).get(path)


def row(path, expected, basis="a"*64):
    return {"path": path, "expected": expected, "basis_sha256": basis}


def proposal_rows(plan):
    return {item["path"]: item for item in plan["payload"]["proposal_paths"]}


def differences(report):
    return {item["path"]: item for item in report["payload"]["differences"]}


def init(root):
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    put(root, "keep.py", "unchanged\n")
    return commit(root, "base")


@pytest.fixture
def clean_union(tmp_path):
    root = tmp_path / "clean-union"
    base = init(root)
    git(root, "checkout", "-b", "one")
    put(root, "first.py", "first\n")
    first = commit(root, "first proposal")
    git(root, "checkout", "main")
    git(root, "checkout", "-b", "two")
    put(root, "second.py", "second\n")
    second = commit(root, "second proposal")
    git(root, "checkout", "main")
    put(root, "main.py", "main advance\n")
    main = commit(root, "advance")
    git(root, "checkout", "-b", "candidate")
    git(root, "merge", "--no-edit", "one")
    git(root, "merge", "--no-edit", "two")
    candidate = git(root, "rev-parse", "HEAD")
    return root, roster(main, candidate, [branch(1, base, first), branch(2, base, second)])


def test_disjoint_proposals_reproduce_complete_candidate_tree(clean_union):
    root, frozen = clean_union
    args = ready(root, frozen)
    plan = args[0]
    p = plan["payload"]
    assert p["dependency_branch_count"] == 2
    assert p["proposal_reference_count"] == p["proposal_path_count"] == 2
    assert p["proposal_path_state_counts"] == {
        "main_already_matches_proposal": 0, "automatic_exact_proposal": 2,
        "divergent_proposed_entries": 0, "reviewed_main_differs_from_fork": 0}
    assert p["automatic_exact_tree_available"]
    assert p["automatic_exact_tree_sha256"] == p["candidate_tree_sha256"]
    assert p["outside_proposal_candidate_changes"] == []
    result = content.check(*args)
    q = result["payload"]
    assert q["exact_candidate_content_accounted_for"]
    assert q["all_declared_dependency_heads_ancestors"]
    assert q["exact_content_and_all_dependency_ancestry_observed"]
    assert q["difference_count"] == 0
    assert q["expected_tree_sha256"] == q["candidate_tree_sha256"]
    assert q["candidate_path_count"] == q["expected_path_count"] == 4
    assert all(q[key] is False for key in content.FLAGS)
    assert content.verify(result, result["sha256"], *args) == result
    assert content.verify_plan(*args) == plan
    assert git(root, "status", "--porcelain") == ""


def test_existing_audit_graph_preserves_stacked_and_empty_proposals(graph):
    root, frozen, base = graph
    args = ready(root, frozen)
    p = args[0]["payload"]
    assert p["dependency_branch_count"] == 4
    assert p["proposal_reference_count"] == 6
    assert p["proposal_path_count"] == 5
    paths = proposal_rows(args[0])
    assert paths["common.py"]["state"] == "divergent_proposed_entries"
    assert [ref["dependency_pr"] for ref in paths["common.py"]["proposal_references"]] == [1, 2]
    assert paths["common.py"]["provisional_entry"] == entry(root, frozen["main_commit"], "common.py")
    assert paths["stacked.py"]["proposal_references"][0]["fork_commit"] == frozen["branches"][2]["base_commit"]
    assert paths["stacked.py"]["state"] == "automatic_exact_proposal"
    assert p["dependencies"][-1]["changed_path_count"] == 0
    assert p["required_resolution_paths"] == ["common.py"]
    assert not p["automatic_exact_tree_available"]
    assert p["automatic_exact_tree_sha256"] is None
    q = content.check(*args)
    actual = differences(q)
    assert actual["common.py"]["state"] == "unresolved_proposal_path"
    assert actual["stacked.py"]["state"] == "missing_candidate_path"
    assert actual["second.py"]["state"] == "candidate_entry_differs"
    assert "remove.py" not in actual
    assert "first.py" not in actual
    assert not q["payload"]["exact_candidate_content_accounted_for"]


def test_identical_changes_from_distinct_branches_are_one_path_two_references(tmp_path):
    root = tmp_path / "repo"
    base = init(root)
    git(root, "checkout", "-b", "a")
    put(root, "same.py", "same\n")
    first = commit(root, "first")
    git(root, "checkout", "-b", "b", base)
    put(root, "same.py", "same\n")
    second = commit(root, "second")
    git(root, "checkout", "main")
    git(root, "merge", "--no-edit", "a")
    main = git(root, "rev-parse", "HEAD")
    args = ready(root, roster(main, main, [branch(1, base, first), branch(2, base, second)]))
    p = args[0]["payload"]
    assert p["proposal_reference_count"] == 2
    assert p["proposal_path_count"] == 1
    assert p["proposal_paths"][0]["state"] == "main_already_matches_proposal"
    q = content.check(*args)["payload"]
    assert q["exact_candidate_content_accounted_for"]
    assert not q["all_declared_dependency_heads_ancestors"]
    assert not q["exact_content_and_all_dependency_ancestry_observed"]


def test_main_change_not_overwritten_even_by_unanimous_proposal(tmp_path):
    root = tmp_path / "repo"
    base = init(root)
    git(root, "checkout", "-b", "a")
    put(root, "keep.py", "proposal\n")
    a = commit(root, "proposal")
    git(root, "checkout", "main")
    put(root, "keep.py", "new main\n")
    main = commit(root, "main changed")
    args = ready(root, roster(main, main, [branch(1, base, a)]))
    p = args[0]["payload"]
    assert p["required_resolution_paths"] == ["keep.py"]
    observed = p["proposal_paths"][0]
    assert observed["state"] == "reviewed_main_differs_from_fork"
    assert observed["provisional_entry"] == observed["reviewed_main_entry"]
    q = content.check(*args)["payload"]
    assert q["difference_state_counts"]["unresolved_proposal_path"] == 1
    assert not q["exact_candidate_content_accounted_for"]


def test_stacked_proposal_does_not_infer_precedence(tmp_path):
    root = tmp_path / "repo"
    base = init(root)
    git(root, "checkout", "-b", "a")
    put(root, "keep.py", "first\n")
    first = commit(root, "first")
    git(root, "checkout", "-b", "b")
    put(root, "keep.py", "second\n")
    second = commit(root, "second")
    args = ready(root, roster(base, second, [branch(1, base, first), branch(2, first, second)]))
    p = args[0]["payload"]
    observed = p["proposal_paths"][0]
    assert observed["state"] == "divergent_proposed_entries"
    assert observed["proposal_references"][1]["fork_entry"] == entry(root, first, "keep.py")
    assert p["required_resolution_paths"] == ["keep.py"]
    assert not content.check(*args)["payload"]["exact_candidate_content_accounted_for"]
    spec = {"rows": [row("keep.py", entry(root, second, "keep.py"))]}
    resolution = content.freeze_resolutions(args[0], args[1], spec, *args[2:])
    q = content.check(*args, resolutions=resolution, resolutions_pin=resolution["sha256"])["payload"]
    assert q["exact_candidate_content_accounted_for"]
    assert q["all_declared_dependency_heads_ancestors"]
    assert q["exact_content_and_all_dependency_ancestry_observed"]
    assert not q["external_review_verified_by_software"]


@pytest.fixture
def file_directory(tmp_path):
    root = tmp_path / "repo"
    base = init(root)
    git(root, "checkout", "-b", "a")
    put(root, "nested", "file\n")
    first = commit(root, "file proposal")
    git(root, "checkout", "-b", "b", base)
    put(root, "nested/child.py", "child\n")
    second = commit(root, "directory proposal")
    return root, roster(base, first, [branch(1, base, first), branch(2, base, second)])


def test_file_directory_conflict_requires_both_endpoints(file_directory):
    root, frozen = file_directory
    args = ready(root, frozen)
    p = args[0]["payload"]
    assert p["unresolved_proposal_paths"] == []
    assert p["provisional_file_directory_conflicts"] == [{"file": "nested", "descendant": "nested/child.py"}]
    assert p["required_resolution_paths"] == ["nested", "nested/child.py"]
    q = content.check(*args)
    assert differences(q)["nested"]["state"] == "unresolved_file_directory_conflict"
    assert differences(q)["nested/child.py"]["state"] == "unresolved_file_directory_conflict"
    with pytest.raises(ValueError, match="every required"):
        content.freeze_resolutions(args[0], args[1], {"rows": [row("nested", None)]}, *args[2:])
    spec = {"rows": [row("nested", entry(root, frozen["candidate_commit"], "nested")),
                     row("nested/child.py", None)]}
    resolved = content.freeze_resolutions(args[0], args[1], spec, *args[2:])
    assert resolved["payload"]["required_resolution_count"] == 2
    assert resolved["payload"]["explicit_integration_edit_count"] == 0
    checked = content.check(*args, resolutions=resolved, resolutions_pin=resolved["sha256"])["payload"]
    assert checked["exact_candidate_content_accounted_for"]
    assert not checked["all_declared_dependency_heads_ancestors"]


def test_resolving_prefix_endpoints_to_incompatible_entries_is_refused(file_directory):
    root, frozen = file_directory
    args = ready(root, frozen)
    spec = {"rows": [row("nested", entry(root, frozen["branches"][0]["head_commit"], "nested")),
                     row("nested/child.py", entry(root, frozen["branches"][1]["head_commit"], "nested/child.py"))]}
    with pytest.raises(ValueError, match="valid flat Git tree"):
        content.freeze_resolutions(args[0], args[1], spec, *args[2:])


def test_prefix_conflict_with_unchanged_reviewed_main_path(tmp_path):
    root = tmp_path / "repo"
    base = init(root)
    git(root, "checkout", "-b", "proposal")
    put(root, "nested/child.py", "child\n")
    head = commit(root, "directory proposal")
    git(root, "checkout", "main")
    put(root, "nested", "main file\n")
    main = commit(root, "main file")
    args = ready(root, roster(main, main, [branch(1, base, head)]))
    p = args[0]["payload"]
    assert p["required_resolution_paths"] == ["nested", "nested/child.py"]
    assert p["proposal_path_count"] == 1
    assert "nested" not in proposal_rows(args[0])
    assert p["provisional_file_directory_conflicts"] == [{"file": "nested", "descendant": "nested/child.py"}]


def test_candidate_only_changes_require_explicit_integration_edit(clean_union):
    root, frozen = clean_union
    put(root, "unrelated.py", "new integration-only\n")
    put(root, "main.py", "modified main\n")
    (root / "keep.py").unlink()
    frozen["candidate_commit"] = commit(root, "integration edits")
    args = ready(root, frozen)
    p = args[0]["payload"]
    assert p["automatic_exact_tree_available"]
    assert p["outside_proposal_candidate_change_count"] == 3
    assert [(item["path"], item["change_kind"]) for item in p["outside_proposal_candidate_changes"]] == [
        ("keep.py", "removed"), ("main.py", "changed"), ("unrelated.py", "added")]
    q = differences(content.check(*args))
    assert q["keep.py"]["state"] == "missing_candidate_path"
    assert q["main.py"]["state"] == "candidate_entry_differs"
    assert q["unrelated.py"]["state"] == "unexpected_candidate_path"
    spec = {"rows": [row(item["path"], item["candidate_entry"]) for item in p["outside_proposal_candidate_changes"]]}
    resolved = content.freeze_resolutions(args[0], args[1], spec, *args[2:])
    assert resolved["payload"]["required_resolution_count"] == 0
    assert resolved["payload"]["explicit_integration_edit_count"] == 3
    result = content.check(*args, resolutions=resolved, resolutions_pin=resolved["sha256"])
    assert result["payload"]["exact_content_and_all_dependency_ancestry_observed"]
    assert result["payload"]["expected_tree_sha256"] == p["candidate_tree_sha256"]
    assert content.verify(result, result["sha256"], *args, resolutions=resolved,
                          resolutions_pin=resolved["sha256"]) == result


def test_explicit_deviation_on_unambiguous_proposal_is_not_implicit_approval(clean_union):
    root, frozen = clean_union
    put(root, "first.py", "adapted\n")
    frozen["candidate_commit"] = commit(root, "adapted candidate")
    args = ready(root, frozen)
    assert differences(content.check(*args))["first.py"]["state"] == "candidate_entry_differs"
    spec = {"rows": [row("first.py", entry(root, frozen["candidate_commit"], "first.py"))]}
    resolved = content.freeze_resolutions(args[0], args[1], spec, *args[2:])
    assert resolved["payload"]["rows"][0]["kind"] == "explicit_integration_edit"
    q = content.check(*args, resolutions=resolved, resolutions_pin=resolved["sha256"])["payload"]
    assert q["exact_candidate_content_accounted_for"]
    assert not q["all_functionality_preserved"]
    assert not q["merge_authorized"]


def test_resolution_specification_does_not_require_candidate_match_to_freeze(clean_union):
    root, frozen = clean_union
    args = ready(root, frozen)
    spec = {"rows": [row("first.py", None)]}
    resolved = content.freeze_resolutions(args[0], args[1], spec, *args[2:])
    q = content.check(*args, resolutions=resolved, resolutions_pin=resolved["sha256"])
    assert not q["payload"]["exact_candidate_content_accounted_for"]
    assert differences(q)["first.py"]["state"] == "unexpected_candidate_path"


@pytest.mark.parametrize("kind", ["missing", "duplicate", "redundant", "bad_basis", "bad_path",
                                  "bad_entry", "extra_field", "bad_rows", "too_many"])
def test_invalid_resolution_specifications_are_refused(graph, monkeypatch, kind):
    root, frozen, _ = graph
    args = ready(root, frozen)
    required = row("common.py", entry(root, frozen["candidate_commit"], "common.py"))
    rows = [required]
    if kind == "missing":
        rows = []
    elif kind == "duplicate":
        rows.append(copy.deepcopy(required))
    elif kind == "redundant":
        rows.append(row("first.py", entry(root, frozen["candidate_commit"], "first.py")))
    elif kind == "bad_basis":
        required["basis_sha256"] = "HEAD"
    elif kind == "bad_path":
        required["path"] = "../common.py"
    elif kind == "bad_entry":
        required["expected"] = {"mode": "100644", "type": "blob", "oid": "HEAD"}
    elif kind == "extra_field":
        required["review_verified"] = True
    elif kind == "bad_rows":
        rows = "not a list"
    else:
        monkeypatch.setattr(gate, "MAX_RESOLUTIONS", 0)
    with pytest.raises(ValueError):
        content.freeze_resolutions(args[0], args[1], {"rows": rows}, *args[2:])


def test_resolution_row_order_is_canonical(clean_union):
    root, frozen = clean_union
    args = ready(root, frozen)
    rows = [row("second.py", None, "b"*64), row("first.py", None)]
    first = content.freeze_resolutions(args[0], args[1], {"rows": rows}, *args[2:])
    second = content.freeze_resolutions(args[0], args[1], {"rows": list(reversed(rows))}, *args[2:])
    assert first == second


@pytest.mark.parametrize("field,replacement", [
    ("roster_sha256", "f"*64), ("dependency_audit_sha256", "f"*64),
    ("proposal_reference_count", 99), ("required_resolution_paths", ["missing.py"]),
    ("automatic_exact_tree_sha256", "f"*64), ("merge_authorized", True),
])
def test_resealed_plan_cannot_replace_native_replay(clean_union, field, replacement):
    args = list(ready(*clean_union))
    changed = reseal(args[0], lambda p: p.update({field: replacement}))
    args[:2] = [changed, changed["sha256"]]
    with pytest.raises(ValueError):
        content.check(*args)


def test_resealed_resolution_cannot_claim_external_review(clean_union):
    args = ready(*clean_union)
    resolved = content.freeze_resolutions(args[0], args[1], {"rows": [row("first.py", None)]}, *args[2:])
    changed = reseal(resolved, lambda p: p.update(external_review_verified_by_software=True))
    with pytest.raises(ValueError, match="resolutions do not reproduce"):
        content.check(*args, resolutions=changed, resolutions_pin=changed["sha256"])


@pytest.mark.parametrize("flag", content.FLAGS)
def test_resealed_report_cannot_add_authority(clean_union, flag):
    args = ready(*clean_union)
    checked = content.check(*args)
    altered = reseal(checked, lambda p: p.update({flag: True}))
    with pytest.raises(ValueError, match="does not reproduce"):
        content.verify(altered, altered["sha256"], *args)


def test_independent_pins_and_resolution_pairs_are_mandatory(clean_union):
    args = list(ready(*clean_union))
    for pos in (1, 4, 6):
        changed = args.copy()
        changed[pos] = "f"*64
        with pytest.raises(ValueError):
            content.check(*changed)
    with pytest.raises(ValueError, match="required together"):
        content.check(*args, resolutions={})
    with pytest.raises(ValueError, match="required together"):
        content.check(*args, resolutions_pin="f"*64)


def test_pinned_worktree_state_is_not_used(clean_union):
    root, frozen = clean_union
    args = ready(root, frozen)
    original = content.check(*args)
    put(root, "first.py", "private uncommitted edit\n")
    put(root, "secret.py", "private new file\n")
    assert content.check(*args) == original
    assert "secret.py" not in str(original)


def test_cli_native_plan_resolutions_and_exact_report_replay(clean_union, tmp_path, capsys):
    root, frozen = clean_union
    native = inputs(root, frozen)
    paths = {name: tmp_path / (name + ".json") for name in
             ("roster", "audit", "plan", "spec", "resolutions", "report", "verified", "verified-plan")}
    gate.write_json(paths["roster"], frozen)
    gate.write_json(paths["audit"], native[3])
    base = ["--repository", str(root), "--roster", str(paths["roster"]), "--roster-sha256", native[2],
            "--audit", str(paths["audit"]), "--audit-sha256", native[4]]
    assert content.main(["freeze", *base, "--output", str(paths["plan"])]) == 0
    plan = gate.read_json(paths["plan"])
    assert capsys.readouterr().out.strip() == plan["sha256"]
    args = base + ["--plan", str(paths["plan"]), "--plan-sha256", plan["sha256"]]
    assert content.main(["verify-plan", *args, "--output", str(paths["verified-plan"])]) == 0
    assert gate.read_json(paths["verified-plan"]) == plan
    gate.write_json(paths["spec"], {"rows": []})
    assert content.main(["freeze-resolutions", *args, "--spec", str(paths["spec"]),
                         "--output", str(paths["resolutions"])]) == 0
    resolved = gate.read_json(paths["resolutions"])
    args += ["--resolutions", str(paths["resolutions"]), "--resolutions-sha256", resolved["sha256"]]
    assert content.main(["check", *args, "--output", str(paths["report"])]) == 0
    report = gate.read_json(paths["report"])
    assert report["payload"]["exact_candidate_content_accounted_for"]
    assert content.main(["verify", *args, "--report", str(paths["report"]),
                         "--report-sha256", report["sha256"], "--output", str(paths["verified"])]) == 0
    assert gate.read_json(paths["verified"]) == report
    assert content.main(["check", *args, "--output", str(paths["report"])]) == 2
    assert content.main(["check", *args, "--output", str(root / "forbidden.json")]) == 2



@pytest.fixture
def special_entries(tmp_path):
    import os
    root = tmp_path / "special"
    base = init(root)
    git(root, "config", "core.filemode", "true")
    git(root, "checkout", "-b", "mode-proposal")
    os.chmod(root / "keep.py", 0o755)
    git(root, "update-index", "--chmod=+x", "keep.py")
    git(root, "commit", "-m", "executable mode")
    executable = git(root, "rev-parse", "HEAD")
    git(root, "checkout", "-b", "link-proposal", base)
    try:
        os.symlink("private-target", root / "link")
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    link = commit(root, "symlink proposal")
    git(root, "checkout", "-b", "gitlink-proposal", base)
    git(root, "update-index", "--add", "--cacheinfo", "160000," + base + ",module")
    git(root, "commit", "-m", "gitlink proposal")
    gitlink = git(root, "rev-parse", "HEAD")
    git(root, "checkout", "main")
    git(root, "checkout", "-b", "candidate")
    git(root, "merge", "--no-edit", "mode-proposal")
    git(root, "merge", "--no-edit", "link-proposal")
    git(root, "merge", "--no-edit", "gitlink-proposal")
    candidate = git(root, "rev-parse", "HEAD")
    return root, roster(base, candidate, [branch(1, base, executable),
                                          branch(2, base, link), branch(3, base, gitlink)])


def test_modes_symlinks_and_gitlinks_are_exact_tree_entries(special_entries):
    root, frozen = special_entries
    args = ready(root, frozen)
    rows = proposal_rows(args[0])
    executable = rows["keep.py"]["proposal_references"][0]
    assert executable["fork_entry"]["oid"] == executable["proposed_entry"]["oid"]
    assert executable["fork_entry"]["mode"] == "100644"
    assert executable["proposed_entry"]["mode"] == "100755"
    assert rows["link"]["provisional_entry"]["mode"] == "120000"
    assert rows["link"]["provisional_entry"]["type"] == "blob"
    assert rows["module"]["provisional_entry"]["mode"] == "160000"
    assert rows["module"]["provisional_entry"]["type"] == "commit"
    assert rows["module"]["provisional_entry"]["oid"] == frozen["main_commit"]
    assert content.check(*args)["payload"]["exact_content_and_all_dependency_ancestry_observed"]
    assert "private-target" not in str(args[0])


def test_mode_only_candidate_regression_is_detected(special_entries):
    root, frozen = special_entries
    (root / "keep.py").chmod(0o644)
    git(root, "update-index", "--chmod=-x", "keep.py")
    git(root, "commit", "-m", "mode regression")
    frozen["candidate_commit"] = git(root, "rev-parse", "HEAD")
    result = differences(content.check(*ready(root, frozen)))["keep.py"]
    assert result["state"] == "candidate_entry_differs"
    assert result["actual"]["oid"] == result["expected"]["oid"]
    assert result["actual"]["mode"] == "100644"
    assert result["expected"]["mode"] == "100755"


def test_replacing_symlink_with_regular_file_is_not_exact_match(special_entries):
    root, frozen = special_entries
    (root / "link").unlink()
    put(root, "link", "private-target")
    git(root, "add", "link")
    git(root, "commit", "-m", "regular file replaces symlink")
    frozen["candidate_commit"] = git(root, "rev-parse", "HEAD")
    result = differences(content.check(*ready(root, frozen)))["link"]
    assert result["state"] == "candidate_entry_differs"
    assert result["expected"]["oid"] == result["actual"]["oid"]
    assert result["expected"]["mode"] == "120000"
    assert result["actual"]["mode"] == "100644"


def test_sha256_git_repository_uses_full_exact_object_identifiers(tmp_path):
    import subprocess
    root = tmp_path / "sha256"
    root.mkdir()
    proc = subprocess.run(["git", "-C", str(root), "init", "-b", "main", "--object-format=sha256"],
                          capture_output=True)
    if proc.returncode:
        pytest.skip("installed Git does not support SHA-256 repositories")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    put(root, "base.py", "base\n")
    base = commit(root, "base")
    git(root, "checkout", "-b", "proposal")
    put(root, "proposal.py", "proposal\n")
    head = commit(root, "proposal")
    frozen = roster(base, head, [branch(1, base, head)])
    frozen["object_format"] = "sha256"
    args = ready(root, frozen)
    p = args[0]["payload"]
    assert p["object_format"] == "sha256"
    assert len(p["candidate_commit"]) == 64
    assert len(p["proposal_paths"][0]["provisional_entry"]["oid"]) == 64
    assert content.check(*args)["payload"]["exact_content_and_all_dependency_ancestry_observed"]


def test_identical_deletions_across_proposals_are_exact_not_missing(tmp_path):
    root = tmp_path / "deletions"
    base = init(root)
    git(root, "checkout", "-b", "a")
    (root / "keep.py").unlink()
    first = commit(root, "first deletion")
    git(root, "checkout", "-b", "b", base)
    (root / "keep.py").unlink()
    second = commit(root, "second deletion")
    args = ready(root, roster(base, first, [branch(1, base, first), branch(2, base, second)]))
    p = args[0]["payload"]
    row = p["proposal_paths"][0]
    assert row["proposal_reference_count"] == 2
    assert row["provisional_entry"] is None
    assert row["state"] == "automatic_exact_proposal"
    assert p["provisional_tree_path_count"] == 0
    q = content.check(*args)["payload"]
    assert q["exact_candidate_content_accounted_for"]
    assert q["candidate_path_count"] == 0
    assert not q["all_declared_dependency_heads_ancestors"]


def test_deletion_and_modification_are_divergent_proposals(tmp_path):
    root = tmp_path / "delete-modify"
    base = init(root)
    git(root, "checkout", "-b", "a")
    (root / "keep.py").unlink()
    first = commit(root, "deletion")
    git(root, "checkout", "-b", "b", base)
    put(root, "keep.py", "changed\n")
    second = commit(root, "modification")
    args = ready(root, roster(base, second, [branch(1, base, first), branch(2, base, second)]))
    row = proposal_rows(args[0])["keep.py"]
    assert row["state"] == "divergent_proposed_entries"
    assert row["proposal_references"][0]["proposed_entry"] is None
    assert row["proposal_references"][1]["proposed_entry"] is not None
    assert content.check(*args)["payload"]["remaining_required_resolution_paths"] == ["keep.py"]


def test_same_proposal_with_different_forks_requires_explicit_review(tmp_path):
    root = tmp_path / "different-forks"
    base = init(root)
    git(root, "checkout", "-b", "first")
    put(root, "keep.py", "final\n")
    first = commit(root, "first")
    git(root, "checkout", "-b", "intermediate", base)
    put(root, "keep.py", "intermediate\n")
    fork = commit(root, "intermediate")
    git(root, "checkout", "-b", "second")
    put(root, "keep.py", "final\n")
    second = commit(root, "second")
    args = ready(root, roster(base, first, [branch(1, base, first), branch(2, fork, second)]))
    row = proposal_rows(args[0])["keep.py"]
    assert row["proposal_references"][0]["proposed_entry"] == row["proposal_references"][1]["proposed_entry"]
    assert row["proposal_references"][0]["fork_entry"] != row["proposal_references"][1]["fork_entry"]
    assert row["state"] == "reviewed_main_differs_from_fork"
    assert row["explicit_path_resolution_required"]
    assert content.check(*args)["payload"]["remaining_required_resolution_paths"] == ["keep.py"]


def test_resolution_introducing_new_prefix_conflict_refused(clean_union):
    root, frozen = clean_union
    args = ready(root, frozen)
    proposed = entry(root, frozen["candidate_commit"], "first.py")
    spec = {"rows": [row("first.py/child", proposed)]}
    with pytest.raises(ValueError, match="valid flat Git tree"):
        content.freeze_resolutions(args[0], args[1], spec, *args[2:])


def test_prefix_enumeration_is_bounded_before_materializing_all_pairs(monkeypatch):
    visited = []

    def synthetic(tree):
        for i in range(10):
            visited.append(i)
            yield "prefix", "prefix/child-%d" % i

    monkeypatch.setattr(gate, "_paths", synthetic)
    monkeypatch.setattr(audit, "MAX_REFERENCES", 2)
    with pytest.raises(ValueError, match="prefix-conflict budget"):
        content._prefixes({})
    assert visited == [0, 1, 2]


def test_internal_tree_reuse_requires_exact_commitments(clean_union):
    args = ready(*clean_union)
    p, provisional, candidate = content._replay(args[0], args[1], *args[2:])
    for name in ("provisional", "candidate"):
        before, actual = dict(provisional), dict(candidate)
        target = before if name == "provisional" else actual
        target.pop("keep.py")
        with pytest.raises(ValueError, match="tree differs"):
            content._check_replayed(args[0], args[1], before, actual)
    assert content._check_replayed(args[0], args[1], provisional, candidate) == content.check(*args)


def test_reused_audit_pin_scope_is_verified(clean_union):
    args = ready(*clean_union)
    repository, frozen, pin, retained, retained_pin = args[2:]
    for field, replacement in (("roster_sha256", "f"*64), ("candidate_commit", "f"*40),
                               ("main_commit", "f"*40), ("candidate_pr", 999),
                               ("merge_authorized", True)):
        fake = reseal(retained, lambda p: p.update({field: replacement}))
        with pytest.raises(ValueError):
            content._from_replayed_audit(repository, frozen, pin, fake, fake["sha256"])
    plan, provisional, candidate = content._from_replayed_audit(*args[2:])
    assert plan == args[0]
    assert content._check_replayed(plan, plan["sha256"], provisional, candidate) == content.check(*args)



def test_replayed_check_cannot_accept_unpaired_resolution_digest(clean_union):
    args = ready(*clean_union)
    _, provisional, candidate = content._replay(args[0], args[1], *args[2:])
    with pytest.raises(ValueError, match="required together"):
        content._check_replayed(args[0], args[1], provisional, candidate, resolutions_pin="a"*64)
    with pytest.raises(ValueError, match="required together"):
        content._check_replayed(args[0], args[1], provisional, candidate, resolutions={})
