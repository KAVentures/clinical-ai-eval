"""Historical tests and helper overlays on real synthetic Git objects."""
import copy
import os
from pathlib import Path

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_historical_contract_rehearsal as review
from tools import issue160_integration_gate as gate
from tools import issue160_pytest_private_identity as private
from tests_unit.test_issue160_dependency_branch_audit import git, put, commit
from tests_unit.test_issue160_stack_consolidation import build_target


def graph(tmp_path, *, regressed=False):
    root, scratch = tmp_path / "source", tmp_path / "scratch"
    root.mkdir()
    scratch.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "test@example.invalid")
    put(root, "contract.py", "def answer():\n    return 1\n")
    put(root, "tests_unit/__init__.py", "")
    put(root, "tests_unit/helper.py", "EXPECTED = 1\n")
    put(root, "tests_unit/test_contract.py",
        "from contract import answer\nfrom tests_unit.helper import EXPECTED\n"
        "def test_original_contract():\n    assert answer() == EXPECTED\n")
    put(root, "tests_unit/test_removed.py", "def test_legacy_helper():\n    assert True\n")
    base = commit(root, "original main")
    git(root, "checkout", "-b", "historical")
    put(root, "tests_unit/test_contract.py",
        "import pytest\nfrom contract import answer\nfrom tests_unit.helper import EXPECTED\n"
        "@pytest.mark.parametrize('trial', [1, 2])\n"
        "def test_original_contract(trial):\n    assert answer() == EXPECTED\n"
        "@pytest.mark.skip(reason='private fixture reason')\ndef test_skipped():\n    assert False\n")
    historical = commit(root, "historical original tests")
    git(root, "checkout", "-b", "successor", base)
    put(root, "contract.py", "def answer():\n    return %d\n" % (2 if regressed else 1))
    # These later test files deliberately cannot be allowed to replace
    # the original test contracts or their helper.
    put(root, "tests_unit/helper.py", "EXPECTED = 2\n")
    put(root, "tests_unit/test_contract.py", "def test_wrong_successor_contract():\n    assert False\n")
    (root / "tests_unit/test_removed.py").unlink()
    put(root, "tests_unit/test_new.py", "def test_successor_only():\n    assert False\n")
    head = commit(root, "successor source and revised test tree")
    target = build_target(root, base, head)
    candidate = {k: target[k] for k in ("pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha")}
    reader = gate.Git(root)
    candidate["checkout_complete_tree_sha256"] = gate._tree_digest(reader.tree(candidate["checkout_sha"]))
    original = reader.tree(historical)
    tests = ["tests_unit/test_contract.py", "tests_unit/test_removed.py"]
    spec = {"schema": review.SPEC, "repository": audit.REPOSITORY, "issue": 160,
            "candidate": candidate, "cases": [{"dependency_pr": 162, "original_head": historical,
                "selected_tests": [{"path": path, "blob_oid": original[path]["oid"]} for path in tests]}]}
    return root, scratch, spec


@pytest.fixture
def ready(tmp_path):
    return graph(tmp_path)


def freeze(spec):
    return review.freeze(spec, gate.digest(review.normalize(spec)))


def execute(value):
    root, scratch, spec = value
    plan = freeze(spec)
    return review.run(root, plan, plan["sha256"], 162, scratch, seconds=60, authorized=True)


def test_exact_original_tests_and_helpers_replay_on_successor(ready):
    root, scratch, spec = ready
    report = execute(ready)
    p = report["payload"]
    c = p["comparison"]
    assert c["selected_contract_observations_match"]
    assert c["comparison_blockers"] == []
    assert c["original"]["collected_item_count"] == c["successor"]["collected_item_count"] == 4
    assert c["shared_item_count"] == 4
    assert c["missing_original_item_count"] == c["additional_successor_item_count"] == c["changed_shared_item_count"] == 0
    assert c["original"]["phase_outcome_counts"]["call"]["passed"] == 3
    assert c["successor"]["phase_outcome_counts"]["setup"]["skipped"] == 1
    assert c["original"]["boundary_verified"] and c["successor"]["boundary_verified"]
    assert p["historical_test_tree_path_count"] == 4
    assert p["selected_test_path_count"] == 2
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == 0
    text = gate.canonical(report).decode()
    assert "private fixture reason" not in text and "test_original_contract" not in text
    assert "identity_hmac_sha256" not in text and str(root) not in text
    assert list(scratch.iterdir()) == []
    assert git(root, "status", "--porcelain") == ""
    assert (root / "tests_unit/test_new.py").is_file()
    assert not (root / "tests_unit/test_removed.py").exists()


def test_regressed_source_is_detected_by_original_not_successor_tests(tmp_path):
    p = execute(graph(tmp_path, regressed=True))["payload"]["comparison"]
    assert not p["selected_contract_observations_match"]
    assert p["original"]["process_exit_status"] == 0 and p["successor"]["process_exit_status"] == 1
    assert p["shared_item_count"] == 4 and p["changed_shared_item_count"] == 2
    assert p["successor"]["phase_outcome_counts"]["call"]["failed"] == 2
    assert "shared_identity_outcome_changed" in p["comparison_blockers"]


@pytest.mark.parametrize("kind", ["pin", "duplicate", "not_test", "wrong_blob", "wrong_tree", "wrong_checkout", "no_case"])
def test_invalid_scope_refused_before_any_disposable_clone(ready, monkeypatch, kind):
    root, scratch, value = ready
    spec = copy.deepcopy(value)
    row = spec["cases"][0]
    if kind == "duplicate":
        row["selected_tests"].append(row["selected_tests"][0])
    elif kind == "not_test":
        row["selected_tests"][0]["path"] = "contract.py"
    elif kind == "wrong_blob":
        row["selected_tests"][0]["blob_oid"] = "f"*40
    elif kind == "wrong_tree":
        spec["candidate"]["checkout_complete_tree_sha256"] = "f"*64
    elif kind == "wrong_checkout":
        spec["candidate"]["checkout_tree_sha"] = "f"*40
    monkeypatch.setattr(review, "_clone", lambda *args: pytest.fail("invalid inputs accessed disposable clone"))
    with pytest.raises(gate.GateError):
        plan = freeze(spec)
        review.run(root, plan, "f"*64 if kind == "pin" else plan["sha256"],
                   999 if kind == "no_case" else 162, scratch, authorized=True)
    assert list(scratch.iterdir()) == []


def test_exact_index_overlay_and_raw_blob_checks(ready, tmp_path):
    root, scratch, spec = ready
    p = freeze(spec)["payload"]
    reader, case, merge, before, after, expected = review._source_scope(root, p["spec"], 162)
    clone = scratch / "target"
    repo = review._clone(reader, clone, merge["commit"])
    review._git_write(repo, "restore", "--source=" + case["original_head"], "--staged", "--worktree", "--", "tests_unit")
    assert review.verify_worktree(clone, merge["commit"], expected)["tracked_file_count"] == len(expected)
    assert "tests_unit/test_new.py" not in expected
    assert "tests_unit/test_removed.py" in expected
    put(clone, "contract.py", "changed source\n")
    with pytest.raises(gate.GateError, match="unstaged"):
        review.verify_worktree(clone, merge["commit"], expected)
    review._git_write(repo, "restore", "--worktree", "--", "contract.py")
    put(clone, "untracked.txt", "unexpected\n")
    with pytest.raises(gate.GateError, match="untracked"):
        review.verify_worktree(clone, merge["commit"], expected)
    (clone / "untracked.txt").unlink()
    review._git_write(repo, "restore", "--source=HEAD", "--staged", "--worktree", "--", "tests_unit")
    with pytest.raises(gate.GateError, match="index"):
        review.verify_worktree(clone, merge["commit"], expected)


def test_unavailable_private_profile_is_not_a_zero_test_pass():
    a = {"process_state": "completed", "process_exit_status": 2, "boundary_verified": True,
         "pre_execution_tree": {}, "profile": None}
    b = dict(a, process_state="timeout", process_exit_status=None, boundary_verified=False)
    result = review.compare_observations(a, b, ["tests_unit/test_contract.py"])
    assert not result["selected_contract_observations_match"]
    assert result["shared_item_count"] is None
    assert "original:private_identity_profile_unavailable" in result["comparison_blockers"]
    assert "successor:execution_timeout" in result["comparison_blockers"]
    assert "successor:post_execution_boundary_changed" in result["comparison_blockers"]


def test_different_private_keys_are_not_comparable():
    path = "tests_unit/test_contract.py"
    version = "3.12"
    a = private._row(path, "a"*64)
    for phase in private.PHASES:
        a["phases"][phase] = {"outcome": "passed", "xfail_marker_present": False}
    def observation(key):
        value = gate.seal(private.SCHEMA, private._payload("1"*40, version, key, True, 0, 0, 0, [a]))
        return {"process_state": "completed", "process_exit_status": 0, "boundary_verified": True,
                "pre_execution_tree": {}, "profile": value}
    with pytest.raises(gate.GateError, match="key differs"):
        review.compare_observations(observation("2"*64), observation("3"*64), [path])


def test_cli_exclusive_frozen_run_and_authorization(ready, tmp_path, capsys):
    root, scratch, spec = ready
    inp, frozen, report = (tmp_path / name for name in ("spec.json", "plan.json", "report.json"))
    gate.write_json(inp, spec)
    plan = freeze(spec)
    common = ["--confirm-private-custody"]
    assert review.main(["freeze", "--spec", str(inp), "--spec-sha256", plan["payload"]["spec_sha256"],
                        "--output", str(frozen), *common]) == 0
    assert capsys.readouterr().out.strip() == plan["sha256"]
    flags = ["run", "--repository", str(root), "--scratch", str(scratch), "--dependency-pr", "162",
             "--plan", str(frozen), "--plan-sha256", plan["sha256"], "--seconds", "60",
             "--output", str(report), *common]
    assert review.main(flags) == 2
    assert not report.exists()
    assert review.main([*flags, "--confirm-trusted-disposable-execution"]) == 0
    assert gate.read_json(report)["payload"]["comparison"]["selected_contract_observations_match"]
    assert review.main([*flags, "--confirm-trusted-disposable-execution"]) == 2
