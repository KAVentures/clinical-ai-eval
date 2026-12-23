"""Real pytest subprocess and adversarial retained identity regressions."""
import copy
import os
from pathlib import Path
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_pytest_private_identity as private
from tools import issue160_pytest_event_junit as events

ROOT = Path(__file__).resolve().parents[1]
KEY = bytes(range(32))
SOURCE = "a"*40
PATH = "tests_unit/test_synthetic.py"


def run(tmp_path, source, *, key=KEY, label=SOURCE, enabled=True, flags=(),
        key_mode=0o600, key_inside=False, output_inside=False, existing=False):
    root = tmp_path / "source"
    root.mkdir()
    path = root / PATH
    path.parent.mkdir()
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    key_path = (root if key_inside else tmp_path) / "key"
    key_path.write_bytes(key)
    key_path.chmod(key_mode)
    out = (root if output_inside else tmp_path) / "identities.json"
    if existing:
        out.write_bytes(b"untouched")
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    cmd = [sys.executable, "-m", "pytest", "-q", "--rootdir", str(root),
           "-p", "tools.issue160_pytest_private_identity"]
    if enabled:
        cmd += ["--issue160-identity-profile", str(out), "--issue160-identity-key-file",
                str(key_path), "--issue160-identity-source", label]
    result = subprocess.run([*cmd, *flags, "tests_unit"], cwd=root, env=env,
                            capture_output=True, text=True, timeout=90)
    return result, out


def read(path):
    value = gate.read_json(path)
    return private.validate(value, value["sha256"])


def test_real_parametrized_items_use_exact_keyed_nodeids_without_raw_values(tmp_path):
    result, output = run(tmp_path, """
        import pytest

        @pytest.mark.parametrize("private_parameter", ["secret-one", "secret-two"])
        def test_private(private_parameter):
            assert private_parameter
    """)
    assert result.returncode == 0, result.stderr
    p = read(output)
    assert p["collected_item_count"] == 2
    assert p["collection_finished"]
    assert p["key_commitment"] == private.key_commitment(KEY)
    assert p["source_commit_label"] == SOURCE
    assert p["python_version"] == "%d.%d" % sys.version_info[:2]
    expected = [private.identity(KEY, PATH + "::test_private[" + name + "]")
                for name in ("secret-one", "secret-two")]
    assert [row["identity_hmac_sha256"] for row in p["items"]] == sorted(expected)
    assert all(row["path"] == PATH for row in p["items"])
    for row in p["items"]:
        assert all(state == {"outcome": "passed", "xfail_marker_present": False}
                   for state in row["phases"].values())
    assert all(p[key] is False for key in private.FLAGS)
    raw = output.read_bytes()
    for secret in (b"secret-one", b"secret-two", b"test_private", b"private_parameter",
                   KEY, KEY.hex().encode(), str(tmp_path).encode()):
        assert secret not in raw


def test_key_domain_separation_and_exact_nodeid_bytes():
    assert private.key_commitment(KEY) != private.identity(KEY, "issue160-key-commitment-v1")
    assert private.identity(KEY, "same") == private.identity(KEY, "same")
    assert private.identity(KEY, "same") != private.identity(bytes(reversed(KEY)), "same")
    assert private.identity(KEY, "é") != private.identity(KEY, "e\u0301")
    assert private.identity(KEY, "test[x]") != private.identity(KEY, "test[y]")
    assert len(private.identity(KEY, "test")) == 64


def test_real_skip_xfail_failure_and_teardown_are_distinct(tmp_path):
    result, output = run(tmp_path, """
        import pytest

        @pytest.fixture
        def private_teardown():
            yield
            raise RuntimeError("private teardown detail")

        @pytest.mark.skip(reason="private skip reason")
        def test_skip():
            pass

        @pytest.mark.xfail(reason="private xfail reason")
        def test_xfail():
            assert False

        def test_failure(private_teardown):
            assert False, "private failure detail"
    """)
    assert result.returncode == 1, result.stderr
    p = read(output)
    rows = {row["identity_hmac_sha256"]: row for row in p["items"]}
    skip = rows[private.identity(KEY, PATH+"::test_skip")]["phases"]
    assert skip["setup"]["outcome"] == "skipped" and skip["call"] is None
    xfail = rows[private.identity(KEY, PATH+"::test_xfail")]["phases"]
    assert xfail["call"] == {"outcome": "skipped", "xfail_marker_present": True}
    failure = rows[private.identity(KEY, PATH+"::test_failure")]["phases"]
    assert failure["call"]["outcome"] == failure["teardown"]["outcome"] == "failed"
    assert p["pytest_exit_status"] == 1
    assert b"private failure detail" not in output.read_bytes()
    assert b"private teardown detail" not in output.read_bytes()
    assert b"private skip reason" not in output.read_bytes()
    assert b"private xfail reason" not in output.read_bytes()


def test_real_deselection_and_empty_collection_remain_explicit(tmp_path):
    result, output = run(tmp_path, """
        def test_keep(): pass
        def test_remove(): pass
    """, flags=("-k", "keep"))
    assert result.returncode == 0
    p = read(output)
    assert p["collected_item_count"] == p["deselected_item_count"] == 1
    assert not p["all_repository_tests_selected"]


def test_collection_error_never_invents_item_outcomes(tmp_path):
    result, output = run(tmp_path, "def invalid syntax")
    assert result.returncode != 0
    p = read(output)
    assert p["collection_error_report_count"] >= 1
    assert p["pytest_exit_status"] != 0
    assert not p["items"]


def test_real_subtests_only_retain_parent_outcome_counts(tmp_path):
    result, output = run(tmp_path, """
        import unittest

        class PrivateCase(unittest.TestCase):
            def test_subtests(self):
                for i in range(3):
                    with self.subTest(secret_parameter=i):
                        self.assertTrue(i >= 0)
    """)
    assert result.returncode == 0, result.stdout + result.stderr
    p = read(output)
    assert p["collected_item_count"] == 1
    assert p["items"][0]["phases"]["call"]["outcome"] == "passed"
    # Native subtest reporting is version dependent. The older pytest
    # runner can expose only the enclosing unittest report.
    import pytest as pytest_module
    major = int(pytest_module.__version__.split(".")[0])
    assert p["subtest_outcome_counts"]["passed"]["ordinary"] == (3 if major >= 9 else 0)
    assert not p["individual_subtest_identities_established"]
    assert b"secret_parameter" not in output.read_bytes()


@pytest.mark.parametrize("kind", ["disabled", "key_size", "source", "key_inside", "output_inside", "existing"])
def test_opt_in_and_invalid_configuration_do_not_change_pytest_exit_status(tmp_path, kind):
    result, output = run(tmp_path, "def test_ok(): pass", enabled=kind != "disabled",
                         key=b"short" if kind == "key_size" else KEY,
                         label="HEAD" if kind == "source" else SOURCE,
                         key_inside=kind == "key_inside", output_inside=kind == "output_inside",
                         existing=kind == "existing")
    assert result.returncode == 0
    if kind == "existing":
        assert output.read_bytes() == b"untouched"
    else:
        assert not output.exists()
    if kind != "disabled":
        assert "issue160 private identity unavailable: configuration" in result.stderr


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode check")
def test_world_readable_key_refused(tmp_path):
    result, output = run(tmp_path, "def test_ok(): pass", key_mode=0o644)
    assert result.returncode == 0
    assert not output.exists()
    assert "issue160 private identity unavailable: configuration" in result.stderr


def test_key_file_symlink_refused(tmp_path):
    target = tmp_path / "key"
    target.write_bytes(KEY)
    target.chmod(0o600)
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    with pytest.raises(ValueError):
        private.read_private_key(alias)
    assert private.read_private_key(target) == KEY


def fake(nodeid=PATH+"::private", path=PATH, phase="call", outcome="passed", **extra):
    return SimpleNamespace(nodeid=nodeid, location=(path, 4, "private"), when=phase,
                           outcome=outcome, **extra)


def recorder(tmp_path, items=None):
    value = private.Recorder(tmp_path / "out.json", KEY, SOURCE)
    value.pytest_collection_finish(SimpleNamespace(items=items if items is not None else [fake()]))
    return value


def complete(value, nodeid=PATH+"::private"):
    for phase in private.PHASES:
        value.pytest_runtest_logreport(fake(nodeid, phase=phase))
    return value.profile(0)


@pytest.mark.parametrize("kind", ["duplicate", "unlocated", "long", "empty"])
def test_bad_collected_identity_refuses_partial_profile(tmp_path, kind):
    items = {
        "duplicate": [fake(), fake()],
        "unlocated": [fake(path="../private")],
        "long": [fake(nodeid="x"*(private.MAX_NODE_BYTES+1))],
        "empty": [fake(nodeid="")],
    }[kind]
    value = recorder(tmp_path, items)
    assert value.invalid == "collection"
    with pytest.raises(ValueError):
        value.profile(0)


@pytest.mark.parametrize("kind", ["repeat", "unknown", "path", "phase", "outcome"])
def test_bad_phase_report_invalidates_only_diagnostic(tmp_path, kind, capsys):
    value = recorder(tmp_path)
    if kind == "repeat":
        value.pytest_runtest_logreport(fake(phase="setup"))
        report = fake(phase="setup")
    elif kind == "unknown":
        report = fake(nodeid="other")
    elif kind == "path":
        report = fake(path="tests_unit/other.py")
    elif kind == "phase":
        report = fake(phase="invalid")
    else:
        report = fake(outcome="invalid")
    value.pytest_runtest_logreport(report)
    assert value.invalid == "phase"
    value.pytest_sessionfinish(SimpleNamespace(), 0)
    assert capsys.readouterr().err == "issue160 private identity unavailable: phase\n"
    assert not value.target.exists()


def test_profile_is_independent_of_later_recorder_mutation(tmp_path):
    value = recorder(tmp_path)
    output = complete(value)
    token = next(iter(value.items))
    value.items[token]["phases"]["call"]["outcome"] = "failed"
    assert output["payload"]["items"][0]["phases"]["call"]["outcome"] == "passed"
    private.validate(output, output["sha256"])


@pytest.mark.parametrize("kind", ["count", "token", "extra", "phase", "marker", "subtests",
                                  "key", "scope", "authority", "order", "duplicate", "path"])
def test_resealed_profile_mutations_are_rejected(tmp_path, kind):
    other = PATH+"::other"
    value = recorder(tmp_path, [fake(), fake(nodeid=other)])
    complete(value)
    for phase in private.PHASES:
        value.pytest_runtest_logreport(fake(other, phase=phase))
    original = value.profile(0)
    p = copy.deepcopy(original["payload"])
    row = p["items"][0]
    if kind == "count":
        p["collected_item_count"] += 1
    elif kind == "token":
        row["identity_hmac_sha256"] = "not-a-digest"
    elif kind == "extra":
        row["nodeid"] = "raw secret"
    elif kind == "phase":
        row["phases"]["setup"] = None
    elif kind == "marker":
        row["phases"]["call"]["xfail_marker_present"] = 1
    elif kind == "subtests":
        row["subtest_counts"]["passed"]["ordinary"] = -1
    elif kind == "key":
        p["key_commitment"] = "not-a-digest"
    elif kind == "scope":
        p["source_commit_label"] = None
    elif kind == "authority":
        p["execution_attested"] = True
    elif kind == "order":
        p["items"].reverse()
    elif kind == "duplicate":
        p["items"][1] = copy.deepcopy(row)
    else:
        row["path"] = "../secret"
    forged = gate.seal(private.SCHEMA, p)
    with pytest.raises(ValueError):
        private.validate(forged, forged["sha256"])


def test_recorder_budget_snapshot_does_not_change_outer_run(tmp_path, monkeypatch):
    outer = private.Recorder(tmp_path / "outer", KEY, SOURCE)
    monkeypatch.setattr(private, "MAX_ITEMS", 1)
    inner = private.Recorder(tmp_path / "inner", KEY, SOURCE)
    items = [fake(), fake(nodeid="other")]
    outer.pytest_collection_finish(SimpleNamespace(items=items))
    inner.pytest_collection_finish(SimpleNamespace(items=items))
    assert outer.invalid is None
    assert inner.invalid == "collection"


def test_invalid_key_or_nodeid_never_uses_implicit_conversion():
    with pytest.raises(ValueError):
        private.identity("password", "node")
    with pytest.raises(ValueError):
        private.identity(KEY, 42)
    with pytest.raises(ValueError):
        private.key_commitment(b"short")
