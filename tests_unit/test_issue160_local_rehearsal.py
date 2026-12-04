"""Real subprocess local rehearsal and independently replayable custody."""
import copy
import os
from pathlib import Path
import shutil
import sys
import time

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rehearsal as rehearsal
from tools import issue160_local_rehearsal_verify as verification
from tools import issue160_pytest_event_junit as events
from tools import issue160_pytest_private_identity as private
from tools import issue160_rehearsal_checkout as checkout
from tests_unit.test_issue160_dependency_branch_audit import commit, git, put

KEY = bytes(range(32))
A = "tests_unit/test_first.py"
B = "tests_unit/test_second.py"
C = "tests_unit/test_third.py"


@pytest.fixture
def prepared(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    # Use the actual source modules from the current checked-out test
    # environment. No mock pytest hooks or installed package substitution.
    package = Path(rehearsal.__file__).resolve().parent
    target = root / "tools"
    target.mkdir()
    for path in package.glob("*.py"):
        shutil.copyfile(path, target / path.name)
    put(root, "pytest.ini", "[pytest]\n")
    put(root, A, """
import pytest

@pytest.mark.parametrize("private_parameter", ["secret-one", "secret-two"])
def test_first(private_parameter):
    assert private_parameter
""")
    put(root, B, """
import pytest

@pytest.mark.skip(reason="synthetic skip")
def test_skip():
    pass

@pytest.mark.xfail(reason="synthetic expected failure")
def test_xfail():
    assert False
""")
    put(root, C, """
import unittest

class Synthetic(unittest.TestCase):
    def test_subtests(self):
        for i in range(3):
            with self.subTest(value=i):
                self.assertTrue(i >= 0)
""")
    head = commit(root, "trusted synthetic checkout")
    key = tmp_path / "key"
    key.write_bytes(KEY)
    key.chmod(0o600)
    return root, head, key, tmp_path / "workspace", 2, 120


def capture(args):
    return rehearsal.capture(*args, authorized=True)


def verify(args, value):
    return verification.verify(args[3], value["sha256"], args[0], authorized=True)


@pytest.fixture
def completed(prepared):
    value = capture(prepared)
    assert value["payload"]["all_observed_rehearsal_profiles_match"], value["payload"]["runs"]
    return prepared, value


def test_actual_serial_and_partition_rehearsal_and_native_receipt_replay(completed, monkeypatch):
    args, value = completed
    root, head, key, workspace, count, seconds = args
    p = value["payload"]
    assert p["checkout"] == checkout.verify(root, head)
    assert p["key_commitment"] == private.key_commitment(KEY)
    assert p["requested_partition_count"] == count
    assert p["requested_process_timeout_seconds"] == seconds
    assert p["planning_state"] == "planned"
    assert p["plugin_autoload_disabled"]
    assert [row["label"] for row in p["runs"]] == ["baseline", "partition-01", "partition-02"]
    assert all(row["state"] == "completed" and row["exit_status"] == 0
               and row["profiles_reconciled"] for row in p["runs"])
    assert len(p["members"]) == 3*4+3
    assert all(p[key] is False for key in rehearsal.FLAGS)
    assert not list(workspace.glob("*scratch*"))
    assert not (workspace / "key").exists()
    assert git(root, "status", "--porcelain", "--ignored") == ""
    manifest = gate.read_json(workspace / rehearsal.MANIFEST)
    assert manifest == value
    assert [row["path"] for row in p["members"]] == sorted(
        str(path.relative_to(workspace).as_posix()) for path in workspace.rglob("*")
        if path.is_file() and path.name != rehearsal.MANIFEST)
    for path in workspace.rglob("*"):
        if path.is_file():
            assert KEY not in path.read_bytes()
            assert b"secret-one" not in path.read_bytes()
            assert b"secret-two" not in path.read_bytes()
            if os.name == "posix":
                assert path.stat().st_mode & 0o077 == 0
    key.unlink()
    monkeypatch.setattr(rehearsal, "_run", lambda *a: pytest.fail("verification executed tests"))
    result = verify(args, value)["payload"]
    assert result["retained_members_reproduced"]
    assert result["native_checkout_reproduced"]
    assert result["derived_observations_reproduced"]
    assert result["all_observed_rehearsal_profiles_match"]
    assert not result["test_execution_repeated"]
    assert not result["private_key_authenticated"]
    assert not result["original_process_status_authenticated"]
    assert all(result[key] is False for key in rehearsal.FLAGS)


def test_process_timeout_is_retained_without_claiming_success(prepared, monkeypatch):
    calls = []

    def interrupted(command, repository, env, seconds):
        calls.append(command)
        return "timeout", None

    monkeypatch.setattr(rehearsal, "_run", interrupted)
    result = capture(prepared)
    p = result["payload"]
    assert len(calls) == 1
    assert p["planning_state"] == "baseline_profiles_unavailable"
    assert p["runs"] == [{"label": "baseline", "state": "timeout", "exit_status": None,
                          "profiles_reconciled": False}]
    assert p["members"] == []
    assert p["plan_sha256"] is None
    assert not p["all_observed_rehearsal_profiles_match"]
    assert verify(prepared, result)["payload"]["all_observed_rehearsal_profiles_match"] is False


def test_partition_timeout_preserves_valid_baseline_and_missing_shards(prepared, monkeypatch):
    original = rehearsal._run
    calls = []

    def interrupted(command, repository, env, seconds):
        calls.append(command)
        if len(calls) > 1:
            return "timeout", None
        return original(command, repository, env, seconds)

    monkeypatch.setattr(rehearsal, "_run", interrupted)
    result = capture(prepared)
    p = result["payload"]
    assert p["planning_state"] == "planned"
    assert [row["state"] for row in p["runs"]] == ["completed", "timeout"]
    assert len(p["members"]) == 7
    assert not p["all_observed_rehearsal_profiles_match"]
    observed = gate.read_json(prepared[3] / "timing-observation.json")["payload"]
    assert observed["missing_profile_shards"] == [1, 2]
    assert verify(prepared, result)["payload"]["all_observed_rehearsal_profiles_match"] is False


def test_failed_baseline_retains_valid_profiles_but_does_not_plan(prepared):
    root, _, *rest = prepared
    put(root, C, "def test_failed(): assert False, 'private failure detail'\n")
    head = commit(root, "synthetic failing baseline")
    args = (root, head, *rest)
    value = capture(args)
    p = value["payload"]
    assert p["planning_state"] == "baseline_not_reconciled"
    assert len(p["runs"]) == 1
    assert p["runs"][0]["exit_status"] == 1
    assert p["runs"][0]["state"] == "completed"
    assert not p["runs"][0]["profiles_reconciled"]
    assert len(p["members"]) == 4
    assert all(b"private failure detail" not in path.read_bytes()
               for path in args[3].rglob("*") if path.is_file())
    assert verify(args, value)["payload"]["all_observed_rehearsal_profiles_match"] is False


def test_missing_diagnostic_outputs_are_not_published(prepared, monkeypatch):
    def incomplete(command, repository, env, seconds):
        path = Path(command[command.index("--issue160-timing-profile")+1])
        path.write_text("unvalidated private output", encoding="utf-8")
        return "completed", 0

    monkeypatch.setattr(rehearsal, "_run", incomplete)
    value = capture(prepared)
    p = value["payload"]
    assert p["planning_state"] == "baseline_profiles_unavailable"
    assert p["runs"][0]["state"] == "profiles_unavailable"
    assert p["members"] == []
    assert list(prepared[3].iterdir()) == [prepared[3] / rehearsal.MANIFEST]
    assert not list(prepared[3].parent.glob("issue160-scratch-*"))
    assert verify(prepared, value)["payload"]["all_observed_rehearsal_profiles_match"] is False


def test_excess_partition_count_is_explicit_planning_refusal(prepared):
    args = (*prepared[:4], 4, prepared[5])
    value = capture(args)
    p = value["payload"]
    assert p["planning_state"] == "partition_count_exceeds_observed_files"
    assert len(p["runs"]) == 1 and p["runs"][0]["profiles_reconciled"]
    assert p["plan_sha256"] is None
    assert verify(args, value)["payload"]["planning_state"] == p["planning_state"]


@pytest.mark.parametrize("kind", ["authorization", "source", "dirty", "key", "inside", "existing",
                                  "count", "timeout", "key_in_source"])
def test_invalid_preflight_never_executes_tests(prepared, monkeypatch, kind):
    args = list(prepared)
    if kind == "source":
        args[1] = "HEAD"
    elif kind == "dirty":
        put(args[0], "unexpected", "dirty")
    elif kind == "key":
        args[2].write_bytes(b"short")
    elif kind == "inside":
        args[3] = args[0] / "forbidden"
    elif kind == "existing":
        args[3].mkdir()
        (args[3] / "existing").write_text("preserve")
    elif kind == "count":
        args[4] = 0
    elif kind == "timeout":
        args[5] = 0
    elif kind == "key_in_source":
        args[2] = args[0] / "key"
        args[2].write_bytes(KEY)
        args[2].chmod(0o600)
    monkeypatch.setattr(rehearsal, "_run", lambda *a: pytest.fail("preflight executed tests"))
    with pytest.raises(ValueError):
        rehearsal.capture(*args, authorized=kind != "authorization")
    if kind == "existing":
        assert (args[3] / "existing").read_text() == "preserve"
    else:
        assert not args[3].exists()


@pytest.mark.parametrize("kind", ["source", "key"])
def test_post_execution_boundary_changes_prevent_manifest_publication(prepared, monkeypatch, kind):
    def modified(command, repository, env, seconds):
        if kind == "source":
            put(repository, C, "def test_modified(): pass\n")
        else:
            prepared[2].write_bytes(bytes(reversed(KEY)))
        return "completed", 0

    monkeypatch.setattr(rehearsal, "_run", modified)
    with pytest.raises(ValueError):
        capture(prepared)
    assert not (prepared[3] / rehearsal.MANIFEST).exists()


def test_timeout_process_wait_is_bounded(tmp_path):
    started = time.monotonic()
    state, status = rehearsal._run([sys.executable, "-c", "import time; time.sleep(20)"],
                                   tmp_path, dict(os.environ), .1)
    assert state == "timeout" and status is None
    assert time.monotonic() - started < 10


def test_environment_removes_implicit_pytest_and_python_injection(tmp_path, monkeypatch):
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "PYTHONHOME"):
        monkeypatch.setenv(key, "private override")
    env = rehearsal._environment(tmp_path)
    assert not set(("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "PYTHONHOME")) & set(env)
    assert env["PYTHONDONTWRITEBYTECODE"] == env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    assert all(env[key] == str(tmp_path) for key in ("TMPDIR", "TMP", "TEMP"))


@pytest.mark.parametrize("kind", ["extra", "missing", "member_bytes", "manifest_bytes", "wrong_pin",
                                  "extra_nested", "symlink", "root_symlink"])
def test_recipient_verifier_refuses_workspace_tampering(completed, monkeypatch, kind):
    args, value = completed
    root = args[3]
    target = root / "baseline" / "events.xml"
    pin = value["sha256"]
    if kind == "extra":
        (root / "unexpected.json").write_text("{}")
    elif kind == "missing":
        target.unlink()
    elif kind == "member_bytes":
        target.write_bytes(target.read_bytes() + b"\n")
    elif kind == "manifest_bytes":
        path = root / rehearsal.MANIFEST
        path.write_bytes(path.read_bytes() + b" ")
    elif kind == "wrong_pin":
        pin = "f"*64
    elif kind == "extra_nested":
        (target.parent / "secret.txt").write_text("unexpected")
    elif kind == "symlink":
        target.unlink()
        try:
            target.symlink_to(root / "partition-01/events.xml")
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
    else:
        alias = root.parent / "alias"
        try:
            alias.symlink_to(root, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
        root = alias
    monkeypatch.setattr(rehearsal, "_run", lambda *a: pytest.fail("verification executed tests"))
    with pytest.raises(ValueError):
        verification.verify(root, pin, args[0], authorized=True)


def reseal(value, edit):
    payload = copy.deepcopy(value["payload"])
    edit(payload)
    return gate.seal(rehearsal.SCHEMA, payload)


@pytest.mark.parametrize("kind", ["authority", "order", "timeout", "missing_derived", "member_path",
                                  "member_size", "run_flag", "no_plan", "extra"])
def test_manifest_shape_and_authority_refused_before_replay(completed, kind):
    args, value = completed
    def edit(p):
        if kind == "authority":
            p["full_ci_replacement_authorized"] = True
        elif kind == "order":
            p["runs"].reverse()
        elif kind == "timeout":
            p["runs"][0] = {"label": "baseline", "state": "timeout", "exit_status": None,
                             "profiles_reconciled": False}
        elif kind == "missing_derived":
            p["identity_comparison_sha256"] = None
        elif kind == "member_path":
            p["members"][0]["path"] = "../outside"
        elif kind == "member_size":
            p["members"][0]["size_bytes"] = True
        elif kind == "run_flag":
            p["runs"][0]["profiles_reconciled"] = 1
        elif kind == "no_plan":
            p["planning_state"] = "baseline_not_reconciled"
        else:
            p["unexpected"] = True
    forged = reseal(value, edit)
    with pytest.raises(ValueError):
        verification._header(forged, forged["sha256"])


def test_resealed_overall_match_must_reproduce(completed):
    args, value = completed
    forged = reseal(value, lambda p: p.update(all_observed_rehearsal_profiles_match=False))
    path = args[3] / rehearsal.MANIFEST
    path.write_bytes(gate.canonical(forged)+b"\n")
    with pytest.raises(ValueError, match="overall rehearsal match flag differs"):
        verification.verify(args[3], forged["sha256"], args[0], authorized=True)


def test_resealed_derived_receipt_and_member_digest_do_not_replace_reproduction(completed):
    args, value = completed
    root = args[3]
    path = root / "identity-comparison.json"
    original = gate.read_json(path)
    p = copy.deepcopy(original["payload"])
    p["all_observed_item_and_phase_comparisons_match"] = False
    forged_comparison = gate.seal(original["schema"], p)
    path.write_bytes(gate.canonical(forged_comparison)+b"\n")

    def edit(p):
        p["identity_comparison_sha256"] = forged_comparison["sha256"]
        p["members"] = rehearsal._budget(root, [row["path"] for row in p["members"]])

    forged = reseal(value, edit)
    (root / rehearsal.MANIFEST).write_bytes(gate.canonical(forged)+b"\n")
    with pytest.raises(ValueError, match="does not reproduce"):
        verification.verify(root, forged["sha256"], args[0], authorized=True)


def test_cli_native_verification_without_key(completed, tmp_path, capsys):
    args, value = completed
    args[2].unlink()
    output = tmp_path / "receipt.json"
    common = ["--directory", str(args[3]), "--manifest-sha256", value["sha256"],
              "--repository", str(args[0]), "--confirm-private-custody"]
    assert verification.main([*common, "--output", str(output)]) == 0
    actual = gate.read_json(output)
    assert capsys.readouterr().out.strip() == actual["sha256"]
    assert actual == verify(args, value)
    assert verification.main([*common, "--output", str(args[3] / "forbidden.json")]) == 2
    assert verification.main([*common, "--output", str(output)]) == 2
