"""Actual pytest subprocess and bounded profile regressions."""
import copy
import os
from pathlib import Path
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_pytest_event_junit as events
from tools import issue160_pytest_timing as timing

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "tools.issue160_pytest_timing"
SOURCE = "a" * 40


def run(tmp_path, sources, *, args=(), enable=True, event=False, output_inside=False,
        existing=False, source=SOURCE):
    root = tmp_path / "synthetic-project"
    root.mkdir()
    for path, body in sources.items():
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(textwrap.dedent(body), encoding="utf-8")
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    output = (root if output_inside else tmp_path) / "timing.json"
    if existing:
        output.write_bytes(b"untouched")
    outcome = tmp_path / "events.xml"
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    cmd = [sys.executable, "-m", "pytest", "-q", "--rootdir", str(root), "-p", PLUGIN]
    if enable:
        cmd += ["--issue160-timing-profile", str(output)]
        if source is not None:
            cmd += ["--issue160-timing-source", source]
    if event:
        cmd += ["-p", "tools.issue160_pytest_event_junit", "--issue160-event-junit", str(outcome)]
    result = subprocess.run([*cmd, *args, "tests_unit"], cwd=root, env=env,
                            capture_output=True, text=True, timeout=90)
    return result, output, outcome


def read(output):
    value = gate.read_json(output)
    p = timing.validate(value, value["sha256"])
    return value, p


def test_actual_serial_profile_preserves_collection_phase_and_wall_denominators(tmp_path):
    result, output, _ = run(tmp_path, {
        "tests_unit/test_first.py": """
            import pytest
            import time

            @pytest.fixture
            def prepare():
                time.sleep(.005)
                yield
                time.sleep(.005)

            @pytest.mark.parametrize("private_parameter", ["secret-alpha", "secret-beta"])
            def test_private_case(prepare, private_parameter):
                time.sleep(.005)
                assert private_parameter
        """,
        "tests_unit/test_second.py": """
            def test_other_private_name():
                assert True
        """,
    })
    assert result.returncode == 0, result.stderr
    value, p = read(output)
    assert p["source_commit_label"] == SOURCE
    assert p["python_version"] == "%d.%d" % sys.version_info[:2]
    assert p["collection_finished"]
    assert p["known_file_count"] == 2
    assert p["collected_item_count"] == 3
    assert p["deselected_item_count"] == p["collection_error_report_count"] == 0
    assert p["pytest_exit_status"] == 0
    assert p["phase_report_counts"] == {"setup": 3, "call": 3, "teardown": 3}
    first, second = p["files"]
    assert first["path"] == "tests_unit/test_first.py"
    assert first["collected_item_count"] == 2
    assert first["phase_report_counts"] == {"setup": 2, "call": 2, "teardown": 2}
    assert all(first["phase_duration_us"][phase] >= 8000 for phase in timing.PHASES)
    assert second["collected_item_count"] == 1
    assert p["summed_phase_duration_us"] == sum(p["phase_duration_us"].values())
    assert p["session_wall_us"] > 0
    assert p["unlocated"] == timing._empty(None)
    assert all(p[key] is False for key in timing.FLAGS)
    raw = output.read_bytes()
    for private in (b"secret-alpha", b"secret-beta", b"private_parameter", b"test_private_case",
                    b"test_other_private_name", str(tmp_path).encode()):
        assert private not in raw
    assert raw == gate.canonical(value) + b"\n"


def test_skips_failures_and_teardown_errors_do_not_modify_exit_status(tmp_path):
    result, output, _ = run(tmp_path, {"tests_unit/test_status.py": """
        import pytest

        @pytest.fixture
        def private_teardown():
            yield
            raise RuntimeError("private teardown detail")

        @pytest.mark.skip(reason="private skip reason")
        def test_private_skipped():
            pass

        @pytest.mark.xfail(reason="private xfail reason")
        def test_private_xfail():
            assert False

        def test_private_failed(private_teardown):
            assert False, "private failure detail"
    """})
    assert result.returncode == 1
    _, p = read(output)
    assert p["pytest_exit_status"] == 1
    assert p["collected_item_count"] == 3
    assert p["phase_report_counts"] == {"setup": 3, "call": 2, "teardown": 3}
    raw = output.read_bytes()
    assert b"private failure detail" not in raw and b"private teardown detail" not in raw
    assert b"private skip reason" not in raw and b"private xfail reason" not in raw
    assert not p["test_outcomes_verified"]


def test_collection_error_is_not_an_observed_success(tmp_path):
    result, output, _ = run(tmp_path, {"tests_unit/test_bad.py": "def invalid syntax"})
    assert result.returncode != 0
    _, p = read(output)
    assert p["pytest_exit_status"] == result.returncode
    assert p["collection_error_report_count"] >= 1
    assert p["phase_report_counts"] == dict.fromkeys(timing.PHASES, 0)


def test_empty_selection_remains_empty_and_non_successful(tmp_path):
    result, output, _ = run(tmp_path, {"tests_unit/test_empty.py": "VALUE = 1"})
    assert result.returncode == 5
    _, p = read(output)
    assert p["pytest_exit_status"] == 5
    assert p["collected_item_count"] == p["known_file_count"] == 0
    assert p["collection_finished"]


def test_deselection_is_explicit(tmp_path):
    result, output, _ = run(tmp_path, {"tests_unit/test_selection.py": """
        def test_keep():
            pass

        def test_remove():
            pass
    """}, args=("-k", "keep"))
    assert result.returncode == 0
    _, p = read(output)
    assert p["collected_item_count"] == 1
    assert p["deselected_item_count"] == 1
    assert p["phase_report_counts"] == dict.fromkeys(timing.PHASES, 1)
    assert not p["all_repository_tests_selected"]


def test_actual_subtests_do_not_add_timing_to_enclosing_calls_twice(tmp_path):
    result, output, outcome = run(tmp_path, {"tests_unit/test_subtests.py": """
        import unittest

        class PrivateTest(unittest.TestCase):
            def test_private_subtests(self):
                for i in range(5):
                    with self.subTest(private=i):
                        self.assertTrue(i >= 0)
    """}, event=True)
    assert result.returncode == 0, result.stderr
    _, p = read(output)
    assert p["collected_item_count"] == 1
    assert p["phase_report_counts"] == dict.fromkeys(timing.PHASES, 1)
    assert events.inspect_report(outcome.read_bytes())["call"]["passed"] == 1
    assert b"PrivateTest" not in output.read_bytes()


def test_event_report_is_unchanged_in_format_when_timing_is_enabled(tmp_path):
    result, output, outcome = run(tmp_path, {"tests_unit/test_plain.py": """
        def test_secret():
            assert True
    """}, event=True)
    assert result.returncode == 0
    _, p = read(output)
    assert p["phase_report_counts"]["call"] == 1
    assert events.inspect_report(outcome.read_bytes())["call"]["passed"] == 1
    assert outcome.read_bytes() == events.render([("call", "passed", "tests_unit/test_plain.py")])


@pytest.mark.parametrize("mode", ["disabled", "inside", "existing", "bad_source"])
def test_opt_in_and_output_refusal_do_not_change_pytest_success(tmp_path, mode):
    result, output, _ = run(tmp_path, {"tests_unit/test_plain.py": "def test_ok(): pass"},
                             enable=mode != "disabled", output_inside=mode == "inside",
                             existing=mode == "existing", source="HEAD" if mode == "bad_source" else SOURCE)
    assert result.returncode == 0
    if mode == "existing":
        assert output.read_bytes() == b"untouched"
    else:
        assert not output.exists()
    if mode != "disabled":
        assert "issue160 timing unavailable: configuration" in result.stderr


def test_optional_source_label_is_not_inferred(tmp_path):
    result, output, _ = run(tmp_path, {"tests_unit/test_plain.py": "def test_ok(): pass"}, source=None)
    assert result.returncode == 0
    _, p = read(output)
    assert p["source_commit_label"] is None


def fake_report(path, phase="call", duration=.01, outcome="passed"):
    return SimpleNamespace(location=(path, 4, "private name"), when=phase,
                           outcome=outcome, duration=duration, nodeid="private nodeid")


def recorder(tmp_path, paths=("tests_unit/test_a.py",), *, duration=.01):
    ticks = iter((1_000_000, 2_000_000_000))
    obj = timing.TimingRecorder(tmp_path / "timing.json", SOURCE, clock=lambda: next(ticks))
    obj.pytest_collection_finish(SimpleNamespace(items=[fake_report(path) for path in paths]))
    for path in paths:
        for phase in timing.PHASES:
            obj.pytest_runtest_logreport(fake_report(path, phase, duration))
    return obj


def test_rounding_and_unknown_path_never_uses_nodeid(tmp_path):
    obj = recorder(tmp_path, ("tests_unit/test_a.py", "../unsafe", "/private/path", "other.py"),
                   duration=.0000016)
    p = obj.profile(0)["payload"]
    assert p["known_file_count"] == 1
    assert p["collected_item_count"] == 4
    assert p["files"][0]["phase_duration_us"] == dict.fromkeys(timing.PHASES, 2)
    assert p["unlocated"]["collected_item_count"] == 3
    assert p["unlocated"]["phase_duration_us"] == dict.fromkeys(timing.PHASES, 6)
    assert p["session_wall_us"] == 1_999_000
    assert p["summed_phase_duration_us"] == 24


@pytest.mark.parametrize("duration", [-1, float("inf"), float("nan"), None, True, "1",
                                      timing.MAX_DURATION_US / 1_000_000 + 1])
def test_bad_duration_invalidates_only_diagnostic(tmp_path, duration):
    obj = timing.TimingRecorder(tmp_path / "timing.json")
    obj.pytest_runtest_logreport(fake_report("tests_unit/test_a.py", duration=duration))
    assert obj.invalid == "phase"
    assert not obj.rows
    with pytest.raises(ValueError):
        obj.profile(0)


@pytest.mark.parametrize("kind", ["file", "item", "reports", "total"])
def test_resource_overflow_refuses_partial_profile(tmp_path, monkeypatch, kind):
    name, limit = {"file": ("MAX_FILES", 1), "item": ("MAX_ITEMS", 1),
                   "reports": ("MAX_REPORTS", 1), "total": ("MAX_DURATION_US", 10_000)}[kind]
    monkeypatch.setattr(timing, name, limit)
    obj = timing.TimingRecorder(tmp_path / "timing.json")
    if kind == "file":
        obj.pytest_collection_finish(SimpleNamespace(items=[fake_report("tests_unit/test_a.py"),
                                                             fake_report("tests_unit/test_b.py")]))
    elif kind == "item":
        obj.pytest_collection_finish(SimpleNamespace(items=[fake_report("tests_unit/test_a.py")]*2))
    else:
        for _ in range(2):
            obj.pytest_runtest_logreport(fake_report("tests_unit/test_a.py"))
    assert obj.invalid
    with pytest.raises(ValueError):
        obj.profile(0)


@pytest.mark.parametrize("kind", ["count", "duration", "roster", "path", "unknown", "flag",
                                  "source", "version", "negative", "bool", "extra", "zero_reports"])
def test_resealed_profile_mutations_rejected(tmp_path, kind):
    value = recorder(tmp_path, ("tests_unit/test_a.py", "tests_unit/test_b.py")).profile(0)
    p = copy.deepcopy(value["payload"])
    if kind == "count":
        p["collected_item_count"] += 1
    elif kind == "duration":
        p["summed_phase_duration_us"] += 1
    elif kind == "roster":
        p["files"].reverse()
    elif kind == "path":
        p["files"][0]["path"] = "../private"
    elif kind == "unknown":
        p["unlocated"]["path"] = "tests_unit/test_unknown.py"
    elif kind == "flag":
        p["full_ci_verified"] = True
    elif kind == "source":
        p["source_commit_label"] = "HEAD"
    elif kind == "version":
        p["python_version"] = "3.09"
    elif kind == "negative":
        p["session_wall_us"] = -1
    elif kind == "bool":
        p["files"][0]["phase_report_counts"]["setup"] = True
    elif kind == "extra":
        p["files"][0]["nodeid"] = "private nodeid"
    else:
        p["files"][0]["phase_report_counts"]["setup"] = 0
    forged = gate.seal(timing.SCHEMA, p)
    with pytest.raises(ValueError):
        timing.validate(forged, forged["sha256"])


def test_independent_profile_pin_and_exact_byte_limit(tmp_path, monkeypatch):
    value = recorder(tmp_path).profile(0)
    with pytest.raises(ValueError):
        timing.validate(value, "f"*64)
    monkeypatch.setattr(timing, "MAX_PROFILE_BYTES", 1)
    with pytest.raises(ValueError, match="byte budget"):
        timing.validate(value, value["sha256"])


def test_phase_timing_failure_does_not_publish_or_print_private_data(tmp_path, capsys):
    obj = timing.TimingRecorder(tmp_path / "timing.json")
    obj.pytest_runtest_logreport(fake_report("tests_unit/test_a.py", duration="private detail"))
    obj.pytest_sessionfinish(SimpleNamespace(), 0)
    assert capsys.readouterr().err == "issue160 timing unavailable: phase\n"
    assert not obj.target.exists()


def test_distributed_config_refusal_without_registering(tmp_path, capsys):
    class Config:
        option = SimpleNamespace(numprocesses=2)
        rootpath = tmp_path
        pluginmanager = SimpleNamespace(register=lambda *a: pytest.fail("distributed recorder registered"))

        def getoption(self, name):
            return str(tmp_path / "timing.json")

    timing.pytest_configure(Config())
    assert capsys.readouterr().err == "issue160 timing unavailable: configuration\n"



def test_session_limits_are_not_changed_by_inner_recorder_tests(tmp_path, monkeypatch):
    outer = timing.TimingRecorder(tmp_path / "outer.json")
    monkeypatch.setattr(timing, "MAX_REPORTS", 1)
    inner = timing.TimingRecorder(tmp_path / "inner.json")
    for _ in range(3):
        outer.pytest_runtest_logreport(fake_report("tests_unit/test_a.py"))
        inner.pytest_runtest_logreport(fake_report("tests_unit/test_a.py"))
    assert outer.reports == 3 and outer.invalid is None
    assert inner.invalid == "phase"
