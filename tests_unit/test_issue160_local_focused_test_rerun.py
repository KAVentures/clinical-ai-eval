"""Regression tests for the explicit local focused rerun boundary.

Synthetic repositories contain only tiny test modules and a pinned merge.
No real clinical data, model credentials, or external test services are
involved in these tests.
"""
import copy
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tools import issue160_changed_test_rerun_plan as selection
from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_local_focused_test_rerun as rerun
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_pytest_event_junit as events
from tests_unit.test_issue160_changed_test_rerun_plan import select
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, ready, capture
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal

OTHER = "tests_unit/test_other.py"


@pytest.fixture
def local(tmp_path):
    root = tmp_path / "trusted"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    write(root, "README.md", "synthetic only\n")
    base = commit(root, "base")
    git(root, "checkout", "-b", "candidate")
    write(root, CHANGED, "def test_synthetic():\n    assert True\n")
    write(root, OTHER, "def test_other():\n    assert True\n")
    head = commit(root, "candidate")
    git(root, "checkout", "main")
    git(root, "merge", "--no-ff", "--no-edit", "candidate")
    checkout = git(root, "rev-parse", "HEAD")
    identity = {"repository": "synthetic/example", "repository_id": 13,
                "pr_number": 168, "head_sha": head, "base_sha": base,
                "checkout_sha": checkout, "checkout_tree_sha": git(root, "rev-parse", checkout + "^{tree}"),
                "run_id": 51, "run_attempt": 2}
    tree = gate.Git(root).tree(checkout)
    return root, identity, tree


def synthetic_report(local, *, paths=(CHANGED,)):
    root, identity, tree = local
    env = [{"python_version": version, "receipt_state": "not_observed", "receipt_sha256": None,
            "report_format": None, "job": {"status": "queued", "conclusion": None,
                                          "required_success_observed": False}}
           for version in tested.VERSIONS]
    rows = []
    for path in sorted(paths):
        rows.append({
            "path": path, "candidate_source_state": "present",
            "whole_tree_accounting_state": "exact_proposal_or_main_entry_observed",
            "remaining_required_resolution": False, "candidate_difference": False,
            "linked_master_requirement_ids": [], "review_context_task_ids": ["a"*64],
            "direct_source_journal_task_ids": ["a"*64],
            "review_task_closed": False, "requirement_test_success_established": False,
            "environments": [{
                "python_version": item["python_version"], "receipt_state": "not_observed",
                "receipt_sha256": None, "report_format": None, "job_status": "queued",
                "job_conclusion": None, "job_required_success_observed": False,
                "path_observation_state": "receipt_not_available", "tracked_path_receipt_row_observed": False,
                "reported_outcome_counts": None, "reported_outcome_count": None,
                "test_execution_independently_reproduced": False, "implementation_coverage_established": False,
            } for item in env],
        })
    return gate.seal(changed.SCHEMA, {
        "identity": identity, "candidate_source_commit": identity["head_sha"],
        "candidate_tree_sha256": gate._tree_digest(tree), "changed_test_paths": rows,
        "changed_test_path_count": len(rows), "environments": env, "environment_count": len(env),
        "supplemental_pytest_blockers": ["synthetic missing receipts"],
        "observed_integration_blockers": [],
        "private_custody_required": True, "independent_review_required": True,
        "closed_task_count": 0, "closed_requirement_count": 0,
        **{key: False for key in changed.FLAGS},
    })


def inputs(local, *, paths=(CHANGED,)):
    report = synthetic_report(local, paths=paths)
    plan = select(report, paths)
    return local[0], plan, plan["sha256"], report, report["sha256"]


def run(args, **kwargs):
    return rerun.run(*args, authorized=True, trusted_test_code=True,
                     isolated_environment=True, **kwargs)


def simulated(monkeypatch, values, *, state="completed", status=0):
    invocations = []

    def execute(command, root, env, timeout):
        invocations.append((command, root, env, timeout))
        target = Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--issue160-event-junit=")))
        if values is not None:
            target.write_bytes(events.render(values))
        return state, status

    monkeypatch.setattr(rerun, "_execute", execute)
    return invocations


def test_native_plan_from_real_review_fixture_binds_checkout(ready):
    report = capture(ready)
    plan = select(report)
    root = ready[0][0][0]
    checked_root, sources = rerun._checkout(root, plan)
    assert checked_root == root.resolve()
    assert [row["path"] for row in sources] == [CHANGED]
    assert sources[0]["git_entry"]["oid"] == gate.Git(root).tree(plan["payload"]["identity"]["checkout_sha"])[CHANGED]["oid"]


def test_success_receipt_is_local_and_minimized(local, monkeypatch):
    args = inputs(local)
    invocations = simulated(monkeypatch, [("call", "passed", CHANGED), ("subtest", "passed", CHANGED)])
    value = run(args, timeout=30)
    p = value["payload"]
    assert p["identity"] == local[1]
    assert p["selected_paths"] == [CHANGED]
    assert p["selected_path_count"] == 1
    assert p["selected_source_commitments"][0]["git_entry"] == local[2][CHANGED]
    assert p["execution_state"] == "completed"
    assert p["process_exit_code"] == 0
    assert p["event_observation"]["summary"]["reported_outcome_counts"] == {
        "passed": 2, "failed": 0, "error": 0, "skipped": 0}
    assert p["local_process_invoked"]
    assert p["selected_checkout_rechecked_after_invocation"]
    assert p["original_ci_evidence_unchanged"]
    assert not p["raw_event_report_included"] and not p["stdout_stderr_retained"]
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in rerun.FLAGS)
    command, root, env, timeout = invocations[0]
    assert command[0] == sys.executable
    assert command[-2:] == ["--", CHANGED]
    assert "--rootdir" in command
    assert root == local[0].resolve()
    assert timeout == 30
    assert not Path(env["HOME"]).exists()
    assert git(local[0], "status", "--porcelain") == ""


@pytest.mark.parametrize("confirm", ["authorized", "trusted_test_code", "isolated_environment"])
def test_explicit_execution_confirmations_before_checkout(local, monkeypatch, confirm):
    args = inputs(local)
    monkeypatch.setattr(rerun, "_checkout", lambda *a: pytest.fail("unapproved checkout"))
    kwargs = dict(authorized=True, trusted_test_code=True, isolated_environment=True)
    kwargs[confirm] = False
    with pytest.raises(ValueError):
        rerun.run(*args, **kwargs)


@pytest.mark.parametrize("timeout", [0, -1, True, 1.5, 3601, None])
def test_timeout_bound(local, timeout):
    with pytest.raises(ValueError, match="timeout"):
        run(inputs(local), timeout=timeout)


def test_wrong_head_refused_without_running(local, monkeypatch):
    args = inputs(local)
    git(local[0], "checkout", "candidate")
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("wrong checkout executed"))
    with pytest.raises(ValueError, match="HEAD differs"):
        run(args)


@pytest.mark.parametrize("kind", ["tracked", "untracked", "staged"])
def test_dirty_checkout_refused(local, monkeypatch, kind):
    args = inputs(local)
    if kind == "untracked":
        write(local[0], "untracked.py", "private\n")
    else:
        write(local[0], CHANGED, "modified\n")
        if kind == "staged":
            git(local[0], "add", CHANGED)
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("dirty checkout executed"))
    with pytest.raises(ValueError, match="clean"):
        run(args)


def test_skip_worktree_cannot_hide_selected_byte_changes(local, monkeypatch):
    args = inputs(local)
    git(local[0], "update-index", "--skip-worktree", CHANGED)
    write(local[0], CHANGED, "changed while index suppresses status\n")
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("hidden modification executed"))
    with pytest.raises(ValueError, match="index flags"):
        run(args)


def test_selected_symlink_refused_even_when_pointing_to_identical_bytes(local):
    root, _, tree = local
    path = root / CHANGED
    data = path.read_bytes()
    target = root / "outside.py"
    target.write_bytes(data)
    path.unlink()
    try:
        path.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    with pytest.raises(ValueError, match="symlink"):
        rerun._regular(root, CHANGED, tree[CHANGED])


def test_test_path_mode_is_checked_independently(local):
    if os.name != "posix":
        pytest.skip("POSIX executable mode required")
    root, _, tree = local
    (root / CHANGED).chmod(0o755)
    with pytest.raises(ValueError, match="mode differs"):
        rerun._regular(root, CHANGED, tree[CHANGED])


def test_modified_checkout_after_invocation_does_not_produce_receipt(local, monkeypatch):
    def execute(command, root, env, timeout):
        write(root, CHANGED, "changed during execution\n")
        return "completed", 0
    monkeypatch.setattr(rerun, "_execute", execute)
    with pytest.raises(ValueError, match="clean"):
        run(inputs(local))


@pytest.mark.parametrize("state,status,values", [
    ("completed", 1, [("call", "failed", CHANGED)]),
    ("completed", 2, None),
    ("completed", 5, []),
    ("timed_out", None, None),
])
def test_non_success_is_an_observation_not_a_pass(local, monkeypatch, state, status, values):
    simulated(monkeypatch, values, state=state, status=status)
    p = run(inputs(local))["payload"]
    assert p["execution_state"] == state
    assert p["process_exit_code"] == status
    if values is None:
        assert p["event_observation"] is None
    else:
        assert p["event_observation"]["summary"]["reported_case_count"] == len(values)
    assert not p["full_ci_reproduced"]


@pytest.mark.parametrize("values", [None, [], [("call", "failed", CHANGED)],
                                     [("setup", "error", CHANGED)]])
def test_success_without_consistent_minimized_report_is_refused(local, monkeypatch, values):
    simulated(monkeypatch, values)
    with pytest.raises(ValueError, match="successful local"):
        run(inputs(local))


def test_out_of_selection_observations_are_retained_in_denominator(local, monkeypatch):
    simulated(monkeypatch, [("call", "passed", CHANGED), ("call", "passed", OTHER)])
    p = run(inputs(local))["payload"]["event_observation"]["summary"]
    assert p["reported_case_count"] == 2
    assert p["selected_test_paths"][0]["reported_case_count"] == 1
    assert p["association_outcome_counts"]["other_test_path"]["passed"] == 1


def test_environment_does_not_forward_model_keys_or_pytest_overrides(tmp_path, monkeypatch):
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GITHUB_TOKEN", "PYTEST_ADDOPTS", "PYTHONPATH",
                "AWS_SECRET_ACCESS_KEY", "GIT_DIR"):
        monkeypatch.setenv(key, "private-value")
    env = rerun._environment(tmp_path)
    assert "private-value" not in env.values()
    assert env["HOME"] == str(tmp_path / "home")
    assert env["TMPDIR"] == str(tmp_path / "temp")
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert env["PYTHONNOUSERSITE"] == "1"


def test_real_process_runner_completed_and_timeout(tmp_path):
    env = rerun._environment(tmp_path)
    assert rerun._execute([sys.executable, "-c", "raise SystemExit(7)"], tmp_path, env, 10) == ("completed", 7)
    assert rerun._execute([sys.executable, "-c", "import time; time.sleep(20)"], tmp_path, env, 1) == ("timed_out", None)


def test_actual_pytest_plugin_records_focused_file_without_logs(local, monkeypatch):
    # The test tool is installed in the test environment or importable from
    # the repository's original checkout. Inject only that trusted tool
    # path for this synthetic test fixture, never into production command.
    original = rerun._environment
    tools_root = Path(rerun.__file__).resolve().parents[1]
    def env(scratch):
        result = original(scratch)
        result["PYTHONPATH"] = str(tools_root)
        result["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        return result
    monkeypatch.setattr(rerun, "_environment", env)
    p = run(inputs(local), timeout=60)["payload"]
    assert p["execution_state"] == "completed"
    assert p["process_exit_code"] == 0
    assert p["event_observation"]["summary"]["reported_case_count"] == 1
    assert p["event_observation"]["summary"]["selected_test_paths"][0]["path"] == CHANGED
    assert p["event_observation"]["summary"]["selected_test_paths"][0]["reported_outcome_counts"]["passed"] == 1


def test_cli_exclusive_output_and_non_success_exit(local, monkeypatch, tmp_path, capsys):
    args = inputs(local)
    root, plan, plan_pin, report, report_pin = args
    a, b = tmp_path / "plan.json", tmp_path / "report.json"
    gate.write_json(a, plan)
    gate.write_json(b, report)
    flags = ["--repository", str(root), "--plan", str(a), "--plan-sha256", plan_pin,
             "--report", str(b), "--report-sha256", report_pin, "--confirm-private-custody",
             "--confirm-trusted-test-code", "--confirm-isolated-environment"]
    calls = simulated(monkeypatch, [("call", "failed", CHANGED)], status=1)
    out = tmp_path / "rerun.json"
    assert rerun.main([*flags, "--output", str(out)]) == 3
    assert capsys.readouterr().out.strip() == gate.read_json(out)["sha256"]
    assert rerun.main([*flags, "--output", str(out)]) == 2
    assert rerun.main([*flags, "--output", str(root / "forbidden.json")]) == 2
    assert len(calls) == 1



@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
@pytest.mark.parametrize("path", [CHANGED, OTHER])
def test_hidden_worktree_flags_refused_even_on_unselected_source(local, monkeypatch, flag, path):
    args = inputs(local)
    git(local[0], "update-index", flag, path)
    write(local[0], path, "hidden modification\n")
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("hidden checkout executed"))
    with pytest.raises(ValueError, match="index flags"):
        run(args)


def test_regular_blob_check_rejects_byte_changes_independent_of_index(local):
    root, _, tree = local
    write(root, CHANGED, "modified\n")
    with pytest.raises(ValueError, match="bytes differ"):
        rerun._regular(root, CHANGED, tree[CHANGED])


def test_checkout_aggregate_source_budget_is_enforced_before_execution(local, monkeypatch):
    args = inputs(local, paths=(CHANGED, OTHER))
    sizes = [(local[0] / name).stat().st_size for name in (CHANGED, OTHER)]
    monkeypatch.setattr(rerun, "MAX_TOTAL_TEST_SOURCE_BYTES", max(sizes))
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("oversized checkout executed"))
    with pytest.raises(ValueError, match="aggregate selected test source budget"):
        run(args)


@pytest.mark.parametrize("state,status", [("completed", True), ("completed", None),
                                           ("timed_out", 0), ("unknown", 0)])
def test_invalid_process_observation_is_not_published(local, monkeypatch, state, status):
    simulated(monkeypatch, None, state=state, status=status)
    with pytest.raises(ValueError, match="invalid local process observation"):
        run(inputs(local))


def test_checkout_root_must_be_exact_not_a_nested_directory(local, monkeypatch):
    args = list(inputs(local))
    args[0] = local[0] / "tests_unit"
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("nested checkout executed"))
    with pytest.raises(ValueError, match="exact checkout root"):
        run(args)


def test_pinned_git_commitment_rejects_changed_plan_tree(local, monkeypatch):
    args = list(inputs(local))
    report = reseal(args[3], lambda p: p.update(candidate_tree_sha256="f"*64))
    plan = select(report)
    args[1:] = [plan, plan["sha256"], report, report["sha256"]]
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("incorrect tree executed"))
    with pytest.raises(ValueError, match="complete tree differs"):
        run(args)


def test_checkout_postflight_rejects_index_flags_added_by_test(local, monkeypatch):
    args = inputs(local)

    def execute(command, root, env, timeout):
        git(root, "update-index", "--skip-worktree", OTHER)
        return "completed", 0

    monkeypatch.setattr(rerun, "_execute", execute)
    with pytest.raises(ValueError, match="index flags"):
        run(args)


def test_selected_source_regular_file_limit(local, monkeypatch):
    root, _, tree = local
    monkeypatch.setattr(rerun, "MAX_TEST_SOURCE_BYTES", 1)
    with pytest.raises(ValueError, match="bounded ordinary test source"):
        rerun._regular(root, CHANGED, tree[CHANGED])


def test_rerun_report_has_no_private_environment_paths(local, monkeypatch):
    simulated(monkeypatch, [("call", "passed", CHANGED)])
    p = run(inputs(local))["payload"]
    assert str(local[0]) not in str(p)
    assert "issue160-rerun-" not in str(p)
    assert "PYTHONPATH" not in str(p)
    assert "Independent follow-up requested" not in str(p)
