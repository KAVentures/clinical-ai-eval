"""Software-only regression coverage for clean-wheel citation acceptance.

The local command adapter deliberately runs the real checkout CLIs to
exercise the orchestration contract. It does NOT prove wheel installation.
The actual approved-wheel rehearsal is a separate CI command.
"""
import copy
import importlib
import json
import os
from pathlib import Path
import subprocess

import pytest

from tools import issue160_citation_wheel_acceptance as acceptance
from tools import issue160_integration_gate as gate
from tools import issue160_installed_acceptance as existing


def digest(value):
    return gate.digest({"synthetic": value})


def original_stage(name):
    if name.endswith("-verify-review"):
        return name.replace("-verify-review", "-review")
    if "-verify-brief-" in name:
        return name.replace("-verify-brief-", "-brief-")
    return {"verify-continuity": "compare-continuity",
            "verify-selection-change": "disclose-selection-change"}.get(name, name)


def make_report():
    return gate.seal(acceptance.SCHEMA, {
        "release_id": digest("release"), "source_commit": "a" * 40,
        "version": "0.1.0", "stage_timeout_seconds": 120,
        "installed_module_names": sorted(["caeval", *acceptance.MODULES.values()]),
        "interface_inventory_sha256": digest("inventory"),
        "scopes": [
            {"scope": scope, "stages": [
                {"stage": name,
                 "state": "expected_refusal" if name in acceptance.REFUSALS else "passed",
                 "receipt_sha256": None if name in acceptance.REFUSALS else digest([scope, original_stage(name)])}
                for name in acceptance.SCOPE_STAGES
            ]} for scope in acceptance.SCOPES
        ],
        "all_synthetic_stages_passed": True,
        "approved_bundle_rechecked": True,
        "source_checkout_used_as_synthetic_reference": True,
        **{key: False for key in acceptance.FLAGS},
        "limitations": list(acceptance.LIMITATIONS),
    })


def mutate(value, change):
    payload = copy.deepcopy(value["payload"])
    change(payload)
    return gate.seal(value["schema"], payload)


def test_receipt_requires_complete_ordered_synthetic_scope_and_stage_roster():
    report = make_report()
    payload = acceptance.validate(report, report["sha256"])
    assert [row["scope"] for row in payload["scopes"]] == ["matched", "protected"]
    for row in payload["scopes"]:
        assert [stage["stage"] for stage in row["stages"]] == list(acceptance.SCOPE_STAGES)
        assert len(row["stages"]) == 43
        assert sum(stage["state"] == "expected_refusal" for stage in row["stages"]) == 7
    assert all(payload[flag] is False for flag in acceptance.FLAGS)


@pytest.mark.parametrize("flag", acceptance.FLAGS)
def test_resealed_report_cannot_promote_authority(flag):
    report = mutate(make_report(), lambda p: p.update({flag: True}))
    with pytest.raises(ValueError, match="unsupported citation acceptance claim"):
        acceptance.validate(report, report["sha256"])


@pytest.mark.parametrize("change", [
    lambda p: p["scopes"].pop(),
    lambda p: p["scopes"].reverse(),
    lambda p: p["scopes"][0]["stages"].pop(),
    lambda p: p["scopes"][0]["stages"].reverse(),
    lambda p: p["scopes"][0]["stages"][0].update(state="skipped"),
    lambda p: p["scopes"][0]["stages"][0].update(receipt_sha256=None),
    lambda p: p["scopes"][0]["stages"][-1].update(receipt_sha256="0" * 64),
    lambda p: p["scopes"][0]["stages"][-1].update(state="passed"),
    lambda p: p["installed_module_names"].pop(),
    lambda p: p["limitations"].clear(),
    lambda p: p.update(all_synthetic_stages_passed=False),
    lambda p: p.update(source_checkout_used_as_synthetic_reference=False),
    lambda p: p.update(approved_bundle_rechecked=False),
    lambda p: p.update(stage_timeout_seconds=True),
    lambda p: p.update(stage_timeout_seconds=601),
])
def test_rehashed_incomplete_report_is_refused(change):
    report = mutate(make_report(), change)
    with pytest.raises(ValueError):
        acceptance.validate(report, report["sha256"])


def test_receipt_pin_is_independent_of_embedded_digest():
    with pytest.raises(ValueError):
        acceptance.validate(make_report(), "0" * 64)


def test_refusal_row_has_no_passing_digest():
    rows = []
    acceptance._record(rows, "wrong-index-refused")
    assert rows == [{"stage": "wrong-index-refused", "state": "expected_refusal", "receipt_sha256": None}]
    with pytest.raises(ValueError):
        acceptance._record(rows, "wrong-index-refused", digest("invalid"))
    with pytest.raises(ValueError):
        acceptance._record(rows, "initial-review")


@pytest.mark.parametrize("timeout", [True, False, 0, -1, 601, 1.0, "1"])
def test_stage_timeout_is_strictly_bounded(timeout):
    with pytest.raises(ValueError):
        acceptance._timeout(timeout)


@pytest.fixture
def runner(tmp_path):
    tmp_path.chmod(0o700)
    installed = tmp_path / "installed"
    interpreter = installed / "venv" / "bin" / "python"
    interpreter.parent.mkdir(parents=True)
    interpreter.write_text("synthetic interpreter placeholder", encoding="utf-8")
    root = tmp_path / "work"
    root.mkdir(mode=0o700)
    return acceptance.Runner(interpreter, installed, root, 5)


def outcome(root, value=None, *, status=0, error=b""):
    root.mkdir(mode=0o700)
    stdout = root / "stdout"
    stderr = root / "stderr"
    stdout.write_bytes(b"" if value is None else json.dumps(value).encode("utf-8"))
    stderr.write_bytes(error)
    return status, stdout, stderr


def test_installed_command_requires_metadata_stdout_and_exact_receipt(runner, monkeypatch):
    expected = {"schema": "fixture/1", "sha256": digest("fixture"), "payload": {"a": 1}}
    target = runner.root / "receipt.json"
    acceptance._put(target, expected)
    calls = []
    def execute(args):
        calls.append(args)
        return outcome(runner.root / "result", {
            "schema": expected["schema"], "sha256": expected["sha256"], "research_only": True})
    monkeypatch.setattr(runner, "execute", execute)
    assert runner.command("review", "review", ["--out", str(target)], expected) == expected["sha256"]
    assert calls == [["-m", acceptance.MODULES["review"], "review", "--out", str(target)]]


@pytest.mark.parametrize("bad", [
    {"schema": "fixture/1", "sha256": "0"*64, "research_only": True},
    {"schema": "fixture/1", "sha256": digest("fixture"), "research_only": 1},
    {"schema": "fixture/1", "sha256": digest("fixture"), "research_only": True, "extra": "content"},
    {"schema": "fixture/1", "sha256": digest("fixture"), "software_inventory_only": True},
])
def test_stdout_cannot_replace_the_source_expected_metadata(runner, monkeypatch, bad):
    expected = {"schema": "fixture/1", "sha256": digest("fixture"), "payload": {}}
    target = runner.root / "receipt.json"
    acceptance._put(target, expected)
    monkeypatch.setattr(runner, "execute", lambda args: outcome(runner.root / "result", bad))
    with pytest.raises(ValueError, match="stdout differs"):
        runner.command("review", "review", ["--out", str(target)], expected)


def test_receipt_payload_mismatch_detected_even_with_correct_stdout(runner, monkeypatch):
    expected = {"schema": "fixture/1", "sha256": digest("fixture"), "payload": {"x": 1}}
    target = runner.root / "receipt.json"
    acceptance._put(target, {**expected, "payload": {"x": True}})
    monkeypatch.setattr(runner, "execute", lambda args: outcome(runner.root / "result", {
        "schema": expected["schema"], "sha256": expected["sha256"], "research_only": True}))
    with pytest.raises(ValueError, match="receipt differs"):
        runner.command("review", "review", ["--out", str(target)], expected)


def test_directory_member_roster_and_every_value_are_checked(runner):
    root = runner.root / "dossier"
    root.mkdir(mode=0o700)
    index, files = {"index": True}, {"a": {"count": 1}, "b": {"count": 0}}
    acceptance._put(root / "index.json", index)
    for role, value in files.items():
        acceptance._put(root / (role + ".json"), value)
    acceptance._manifest(root, index, files)
    acceptance._put(root / "extra.json", {})
    with pytest.raises(ValueError, match="member roster differs"):
        acceptance._manifest(root, index, files)
    (root / "extra.json").unlink()
    (root / "b.json").unlink()
    acceptance._put(root / "b.json", {"count": False})
    with pytest.raises(ValueError, match="member differs"):
        acceptance._manifest(root, index, files)


@pytest.mark.parametrize("code,error,stdout", [
    (0, b"refused", None), (1, b"refused", None),
    (2, b"", None), (2, b"refused", {"unexpected": True}),
])
def test_expected_refusal_requires_exact_exit_contract(runner, monkeypatch, code, error, stdout):
    target = runner.root / "refused.json"
    monkeypatch.setattr(runner, "execute", lambda args: outcome(
        runner.root / "result", stdout, status=code, error=error))
    with pytest.raises(ValueError, match="did not refuse"):
        runner.refuse("review", "review", ["--out", str(target)], target)


def test_refused_command_must_not_publish_any_output(runner, monkeypatch):
    target = runner.root / "refused.json"
    def execute(args):
        acceptance._put(target, {"partial": True})
        return outcome(runner.root / "result", status=2, error=b"refused")
    monkeypatch.setattr(runner, "execute", execute)
    with pytest.raises(ValueError, match="published output"):
        runner.refuse("review", "review", ["--out", str(target)], target)


def test_probe_refuses_source_checkout_module_origin(runner, monkeypatch):
    names = ["caeval", *acceptance.MODULES.values()]
    origins = {name: str(runner.interpreter) for name in names}
    origins["caeval"] = str(acceptance.ROOT / "caeval" / "__init__.py")
    monkeypatch.setattr(runner, "execute", lambda args: outcome(runner.root / "result", {
        "prefix": str(runner.installed / "venv"), "isolated": True, "origins": origins}))
    with pytest.raises(ValueError, match="outside approved installation"):
        runner.probe()


@pytest.mark.parametrize("isolated", [False, 1, None])
def test_probe_requires_actual_isolated_import_flag(runner, monkeypatch, isolated):
    names = ["caeval", *acceptance.MODULES.values()]
    monkeypatch.setattr(runner, "execute", lambda args: outcome(runner.root / "result", {
        "prefix": str(runner.installed / "venv"), "isolated": isolated,
        "origins": {name: str(runner.interpreter) for name in names}}))
    with pytest.raises(ValueError, match="prefix differs"):
        runner.probe()


def test_process_uses_fixed_isolated_interpreter_and_sanitized_environment(runner, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-secret")
    monkeypatch.setenv("PYTHONPATH", "/untrusted-source")
    monkeypatch.setenv("CAEVAL_HOME", "/untrusted-data")
    observed = {}
    class Process:
        pid = 123456
        def wait(self, timeout=None):
            observed.setdefault("waits", []).append(timeout)
            return 0
    def popen(args, **kw):
        observed.update(args=args, kwargs=kw)
        kw["stdout"].write(b"{}")
        return Process()
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(os, "killpg", lambda pid, sig: observed.update(cleaned=pid))
    code, stdout, stderr = runner.execute(["-c", "pass"])
    assert code == 0
    assert observed["args"] == [str(runner.interpreter), "-I", "-B", "-c", "pass"]
    kw = observed["kwargs"]
    assert kw["cwd"].parent == runner.root
    assert kw["start_new_session"] is True
    assert kw["stdin"] == subprocess.DEVNULL
    assert not set(("OPENAI_API_KEY", "PYTHONPATH", "CAEVAL_HOME")) & set(kw["env"])
    assert kw["env"]["HOME"] == str(kw["cwd"])
    assert observed["waits"] == [5, None]
    assert observed["cleaned"] == 123456
    assert stdout.read_bytes() == b"{}"


def test_timeout_still_cleans_entire_disposable_process_group(runner, monkeypatch):
    observed = []
    class Process:
        pid = 123456
        def wait(self, timeout=None):
            observed.append(timeout)
            if timeout is not None:
                raise subprocess.TimeoutExpired("synthetic", timeout)
            return -9
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: Process())
    monkeypatch.setattr(os, "killpg", lambda pid, sig: observed.append(pid))
    with pytest.raises(ValueError, match="timed out"):
        runner.execute(["-c", "pass"])
    assert observed == [5, 123456, None]


@pytest.mark.parametrize("field", ["stdout", "stderr"])
def test_output_limit_is_enforced_after_trusted_process_exit(runner, monkeypatch, field):
    class Process:
        pid = 123456
        def wait(self, timeout=None):
            return 0
    def popen(args, **kw):
        kw[field].write(b"x"*9)
        return Process()
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(os, "killpg", lambda *a: None)
    monkeypatch.setattr(existing, "MAX_OUTPUT", 8)
    with pytest.raises(ValueError, match="output exceeds limit"):
        runner.execute(["-c", "pass"])


class CheckoutRunner:
    """Run real checkout CLIs through the same receipt checks.

    This adapter tests the orchestration and expected outputs without
    claiming the subprocess or clean installation was exercised.
    """
    def __init__(self, runner, capsys):
        self.runner, self.capsys = runner, capsys
        self.n = 0

    def execute(self, args):
        assert args[0] == "-m"
        module = importlib.import_module(args[1])
        code = module.main(args[2:])
        captured = self.capsys.readouterr()
        self.n += 1
        root = self.runner.root / ("checkout-%04d" % self.n)
        root.mkdir(mode=0o700)
        stdout, stderr = root / "stdout", root / "stderr"
        stdout.write_text(captured.out, encoding="utf-8")
        stderr.write_text(captured.err, encoding="utf-8")
        return code, stdout, stderr


@pytest.mark.parametrize("scope", acceptance.SCOPES)
def test_scope_orchestration_replays_real_native_synthetic_receipts(runner, capsys, monkeypatch, scope):
    adapter = CheckoutRunner(runner, capsys)
    monkeypatch.setattr(runner, "execute", adapter.execute)
    root = runner.root / scope
    root.mkdir(mode=0o700)
    result = acceptance.Scope(runner, root, scope).run()
    assert result["scope"] == scope
    assert [r["stage"] for r in result["stages"]] == list(acceptance.SCOPE_STAGES)
    assert adapter.n == len(acceptance.SCOPE_STAGES)
    assert {r["stage"] for r in result["stages"] if r["state"] == "expected_refusal"} == set(acceptance.REFUSALS)
    assert not (root / "wrong-index.json").exists()
    assert not (root / "tampered-member.json").exists()


def test_release_confirmation_is_required_before_checking_wheels(monkeypatch):
    monkeypatch.setattr(acceptance.offline_release, "verify", lambda *a: pytest.fail("unapproved release read"))
    with pytest.raises(ValueError, match="explicit trusted"):
        acceptance.run("unused", digest("release"), "unused", "a"*40)


def test_wrong_release_source_commit_rejected_before_installed_code(monkeypatch):
    monkeypatch.setattr(acceptance.offline_release, "verify", lambda *a: {"source_commit": "b"*40})
    monkeypatch.setattr(acceptance.offline_release, "check_install", lambda *a: pytest.fail("installed code ran"))
    with pytest.raises(ValueError, match="approved citation source commit differs"):
        acceptance.run("unused", digest("release"), "unused", "a"*40, confirmed=True)


def test_wrong_checkout_commit_rejected_before_installed_code(monkeypatch):
    monkeypatch.setattr(acceptance.offline_release, "verify", lambda *a: {"source_commit": "a"*40})
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, "b"*40+"\n", ""))
    monkeypatch.setattr(acceptance.offline_release, "check_install", lambda *a: pytest.fail("installed code ran"))
    with pytest.raises(ValueError, match="checkout commit differs"):
        acceptance.run("unused", digest("release"), "unused", "a"*40, confirmed=True)


def test_existing_output_refused_before_any_release_check(tmp_path, monkeypatch):
    destination = tmp_path / "existing.json"
    destination.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(acceptance, "run", lambda *a, **kw: pytest.fail("acceptance ran"))
    assert acceptance.main(["--bundle", str(tmp_path), "--installed", str(tmp_path),
                            "--approve-release", digest("release"), "--source-commit", "a"*40,
                            "--confirm-trusted-wheels", "--output", str(destination)]) == 2
    assert destination.read_text(encoding="utf-8") == "unchanged"


def test_cli_refuses_output_inside_approved_release_directories(tmp_path, monkeypatch):
    bundle, installed = tmp_path / "bundle", tmp_path / "install"
    bundle.mkdir()
    installed.mkdir()
    monkeypatch.setattr(acceptance, "run", lambda *a, **kw: pytest.fail("acceptance ran"))
    for root in (bundle, installed):
        output = root / "receipt.json"
        assert acceptance.main(["--bundle", str(bundle), "--installed", str(installed),
                                "--approve-release", digest("release"), "--source-commit", "a"*40,
                                "--confirm-trusted-wheels", "--output", str(output)]) == 2
        assert not output.exists()


def test_selection_fixture_does_not_invent_optional_receipts():
    old, new = {"sha256": digest("a")}, {"sha256": digest("b")}
    snapshots = [(old, old["sha256"], {}), (new, new["sha256"], {})]
    change = {"sha256": digest("change")}
    computation = {"sha256": digest("joint")}
    selected, receipts = acceptance._selection(snapshots, change, computation, None)
    assert selected["native_change_sha256s"] == [change["sha256"]]
    assert selected["joint_spec_sha256"] == computation["sha256"]
    assert receipts == {0: change}
    unselected, receipts = acceptance._selection(snapshots, change, computation, None, optional=False)
    assert unselected["native_change_sha256s"] == [None]
    assert unselected["joint_spec_sha256"] is None
    assert receipts == {}
    assert unselected["snapshot_index_sha256s"] == selected["snapshot_index_sha256s"]


def test_repeated_pair_fixture_retains_selection_only_for_forward_direction():
    a, b = {"sha256": digest("a")}, {"sha256": digest("b")}
    snapshots = [(x, x["sha256"], {}) for x in (a, b, a, b)]
    change, spec = {"sha256": digest("change")}, {"sha256": digest("joint")}
    anchor = {"position": 2, "checkpoint_sha256": digest("anchor")}
    selection, receipts = acceptance._selection(snapshots, change, spec, anchor)
    assert selection["expected_checkpoint"] == anchor
    assert selection["native_change_sha256s"] == [change["sha256"], None, change["sha256"]]
    assert receipts == {0: change, 2: change}


def test_scope_stage_roster_includes_all_negative_controls_without_success_digests():
    stages = acceptance.SCOPE_STAGES
    assert len(stages) == len(set(stages)) == 43
    assert set(acceptance.REFUSALS) <= set(stages)
    assert stages.index("strict-selection-change-refused") < stages.index("disclose-selection-change")
    assert stages.index("extra-member-refused") < stages.index("tampered-member-refused")
    assert "unselected-brief-complete" not in stages


def test_selection_change_refusal_is_required_even_if_positive_stages_pass():
    report = make_report()
    bad = mutate(report, lambda p: p["scopes"][1]["stages"].__setitem__(
        acceptance.SCOPE_STAGES.index("strict-selection-change-refused"),
        {"stage": "strict-selection-change-refused", "state": "passed", "receipt_sha256": digest("bad")}))
    with pytest.raises(ValueError, match="expected refusal"):
        acceptance.validate(bad, bad["sha256"])


@pytest.mark.parametrize("stage", [
    "initial-verify-review", "extended-verify-review", "unselected-verify-review",
    "initial-verify-brief-overview", "initial-verify-brief-complete",
    "extended-verify-brief-overview", "extended-verify-brief-complete",
    "verify-continuity", "verify-selection-change",
])
def test_resealed_success_must_reproduce_same_stage_commitment(stage):
    def edit(payload):
        row = next(r for r in payload["scopes"][0]["stages"] if r["stage"] == stage)
        row["receipt_sha256"] = digest("different replay")
    forged = mutate(make_report(), edit)
    with pytest.raises(ValueError, match="replay commitment differs"):
        acceptance.validate(forged, forged["sha256"])


@pytest.mark.parametrize("status", [1, 2, 128])
def test_tracked_source_changes_or_git_errors_refuse_before_installed_code(monkeypatch, status):
    monkeypatch.setattr(acceptance.offline_release, "verify", lambda *a: {"source_commit": "a"*40})
    seen = []
    def git(args, **kw):
        seen.append(args)
        if args[1] == "rev-parse":
            return subprocess.CompletedProcess(args, 0, "a"*40+"\n", "")
        return subprocess.CompletedProcess(args, status, b"", b"")
    monkeypatch.setattr(subprocess, "run", git)
    monkeypatch.setattr(acceptance.offline_release, "check_install", lambda *a: pytest.fail("installed code ran"))
    with pytest.raises(ValueError, match="tracked synthetic source checkout differs"):
        acceptance.run("unused", digest("release"), "unused", "a"*40, confirmed=True)
    assert seen == [
        ["git", "rev-parse", "HEAD"],
        ["git", "diff", "--no-ext-diff", "--no-textconv", "--quiet", "a"*40,
         "--", "caeval", "tests_unit", "tools"],
    ]


def test_clean_tracked_source_checkout_preflight_uses_exact_retained_commit(monkeypatch):
    calls = []
    def git(args, **kw):
        calls.append((args, kw))
        if args[1] == "rev-parse":
            return subprocess.CompletedProcess(args, 0, "a"*40+"\n", "")
        return subprocess.CompletedProcess(args, 0, b"", b"")
    monkeypatch.setattr(subprocess, "run", git)
    acceptance._check_source_checkout("a"*40)
    assert len(calls) == 2
    assert all(kw["cwd"] == acceptance.ROOT for _, kw in calls)
    assert calls[1][1]["stdin"] == subprocess.DEVNULL
    assert calls[1][1]["timeout"] == 30
