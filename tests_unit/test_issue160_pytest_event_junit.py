"""Actual pytest subprocess regressions for outcome-event evidence retention."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

from tools import issue160_pytest_event_junit as events
from tools import issue160_retained_pytest_report as junit
from tools import issue160_integration_gate as gate

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "tools.issue160_pytest_event_junit"
TEST_FILE = "tests_unit/test_synthetic.py"
SELECTED = {TEST_FILE: "present"}


def run_pytest(tmp_path, source, *, plugin=True, args=(), expected_report=True):
    root = tmp_path / "synthetic-project"
    root.mkdir()
    tests = root / "tests_unit"
    tests.mkdir()
    (tests / "test_synthetic.py").write_text(textwrap.dedent(source), encoding="utf-8")
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    output = tmp_path / "events.xml"
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    cmd = [sys.executable, "-m", "pytest", "-q", "--rootdir", str(root)]
    if plugin:
        cmd.extend(["-p", PLUGIN, "--issue160-event-junit", str(output)])
    cmd.extend(args)
    cmd.append("tests_unit")
    result = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=60)
    if expected_report:
        assert output.is_file(), result.stdout + result.stderr
        raw = output.read_bytes()
        summary = junit.parse(raw, SELECTED)
        kinds = events.inspect_report(raw)
        assert kinds is not None
        assert sum(sum(row.values()) for row in kinds.values()) == summary["reported_case_count"]
        assert sum(summary["reported_outcome_counts"].values()) == summary["reported_case_count"]
        return result, raw, summary, kinds
    assert not output.exists()
    return result


def test_normal_calls_preserve_pass_skip_fail_and_xfail(tmp_path):
    result, raw, summary, kinds = run_pytest(tmp_path, """
        import pytest

        def test_private_pass():
            assert True

        def test_private_failure():
            assert False, "private failure detail"

        @pytest.mark.skip(reason="private skip reason")
        def test_private_skipped():
            pass

        @pytest.mark.xfail(reason="private expected failure")
        def test_private_xfail():
            assert False
    """)
    assert result.returncode == 1
    assert summary["reported_case_count"] == 4
    assert summary["reported_outcome_counts"] == {"passed": 1, "failed": 1, "error": 0, "skipped": 2}
    assert kinds["call"] == {"passed": 1, "failed": 1, "error": 0, "skipped": 1}
    assert kinds["setup"]["skipped"] == 1
    assert not any(kinds["teardown"].values())
    assert summary["association_outcome_counts"]["selected_test_path"] == summary["reported_outcome_counts"]
    for private in (b"test_private", b"private failure detail", b"private skip reason",
                    b"private expected failure", b"traceback"):
        assert private not in raw


def test_successful_setup_and_teardown_are_not_test_outcomes(tmp_path):
    result, raw, summary, kinds = run_pytest(tmp_path, """
        import pytest

        @pytest.fixture
        def resource():
            yield "private data"

        def test_one(resource):
            assert resource
    """)
    assert result.returncode == 0
    assert summary["reported_case_count"] == 1
    assert kinds["call"]["passed"] == 1
    assert not any(kinds["setup"].values())
    assert not any(kinds["teardown"].values())
    assert b"private data" not in raw


def test_setup_error_and_call_failure_with_teardown_error_are_separate(tmp_path):
    result, raw, summary, kinds = run_pytest(tmp_path, """
        import pytest

        @pytest.fixture
        def setup_error():
            raise RuntimeError("private setup error")

        @pytest.fixture
        def teardown_error():
            yield
            raise RuntimeError("private teardown error")

        def test_setup_error(setup_error):
            assert False

        def test_failure_and_teardown(teardown_error):
            assert False, "private call error"
    """)
    assert result.returncode == 1
    assert summary["reported_case_count"] == 3
    assert summary["reported_outcome_counts"] == {"passed": 0, "failed": 1, "error": 2, "skipped": 0}
    assert kinds["setup"]["error"] == 1
    assert kinds["call"]["failed"] == 1
    assert kinds["teardown"]["error"] == 1
    assert b"private" not in raw


def test_passed_call_with_teardown_error_preserves_both_events(tmp_path):
    result, _, summary, kinds = run_pytest(tmp_path, """
        import pytest
        @pytest.fixture
        def resource():
            yield
            raise ValueError("private")
        def test_pass(resource):
            assert True
    """)
    assert result.returncode == 1
    assert summary["reported_case_count"] == 2
    assert kinds["call"]["passed"] == 1
    assert kinds["teardown"]["error"] == 1


def test_collection_error_retained_without_inventing_call(tmp_path):
    result, raw, summary, kinds = run_pytest(tmp_path, """
        raise RuntimeError("private collection error")
    """)
    assert result.returncode != 0
    assert summary["reported_case_count"] == 1
    assert kinds["collection"]["error"] == 1
    assert not any(kinds["call"].values())
    assert b"private collection error" not in raw


def test_empty_collection_is_not_success(tmp_path):
    result, _, summary, kinds = run_pytest(tmp_path, """
        CONSTANT = 1
    """)
    assert result.returncode == 5
    assert summary["reported_case_count"] == 0
    assert all(not any(row.values()) for row in kinds.values())


@pytest.mark.skipif(int(pytest.__version__.split(".")[0]) < 9,
                    reason="native subtest report hooks require pytest 9")
def test_real_passing_unittest_and_pytest_subtests_reconcile_xml(tmp_path):
    result, raw, summary, kinds = run_pytest(tmp_path, """
        import unittest

        class TestPrivate(unittest.TestCase):
            def test_private_unittest(self):
                for i in range(3):
                    with self.subTest(private_parameter=i):
                        self.assertTrue(i >= 0)

        def test_private_pytest(subtests):
            for i in range(4):
                with subtests.test("private parameter", private_parameter=i):
                    assert i >= 0
    """)
    assert result.returncode == 0
    assert kinds["call"]["passed"] == 2
    assert kinds["subtest"]["passed"] == 7
    assert summary["reported_case_count"] == 9
    assert summary["reported_outcome_counts"]["passed"] == 9
    assert b"private_parameter" not in raw
    assert b"TestPrivate" not in raw
    assert b"test_private" not in raw
    assert summary["association_outcome_counts"]["selected_test_path"]["passed"] == 9


@pytest.mark.skipif(int(pytest.__version__.split(".")[0]) < 9,
                    reason="native subtest report hooks require pytest 9")
def test_real_failed_subtests_do_not_get_reclassified_as_passing_cases(tmp_path):
    result, raw, summary, kinds = run_pytest(tmp_path, """
        import unittest

        class TestPrivate(unittest.TestCase):
            def test_sub(self):
                for i in range(3):
                    with self.subTest(private_parameter=i):
                        self.assertNotEqual(i, 1)

        def test_sub(subtests):
            for i in range(3):
                with subtests.test(private_parameter=i):
                    assert i != 1
    """)
    assert result.returncode == 1
    assert kinds["subtest"]["passed"] == 4
    assert kinds["subtest"]["failed"] == 2
    # The outer call report may also be adverse, depending on pytest's
    # unittest/fixture handling. Never infer unique tests from the total.
    assert sum(kinds["call"].values()) == 2
    assert summary["reported_case_count"] == 8
    assert summary["reported_outcome_counts"]["failed"] >= 2
    assert b"private_parameter" not in raw


def test_plugin_not_loaded_does_not_create_report(tmp_path):
    result = run_pytest(tmp_path, "def test_success(): assert True",
                        plugin=False, expected_report=False)
    assert result.returncode == 0


def test_explicit_report_path_required_outside_repo(tmp_path):
    target = tmp_path / "nested" / "report.xml"
    target.parent.mkdir()
    with pytest.raises(ValueError, match="outside reviewed repository"):
        events._check_target(target, tmp_path)


@pytest.mark.parametrize("kind,outcome", [
    ("call", "passed"), ("call", "failed"), ("call", "skipped"),
    ("subtest", "passed"), ("subtest", "failed"), ("subtest", "skipped"),
    ("setup", "error"), ("setup", "skipped"), ("teardown", "error"),
    ("teardown", "skipped"), ("collection", "error"), ("collection", "skipped"),
])
def test_exact_render_roundtrip_per_outcome_kind(kind, outcome):
    raw = events.render([(kind, outcome, TEST_FILE)])
    result = junit.parse(raw, SELECTED)
    assert result["reported_case_count"] == 1
    assert result["reported_outcome_counts"][outcome] == 1
    assert events.inspect_report(raw)[kind][outcome] == 1


def test_event_renderer_does_not_merge_repeated_subtest_reports():
    rows = [("subtest", "passed", TEST_FILE)] * 5 + [("call", "passed", TEST_FILE)]
    raw = events.render(rows)
    summary = junit.parse(raw, SELECTED)
    assert summary["reported_case_count"] == 6
    assert events.inspect_report(raw)["subtest"]["passed"] == 5
    root = ET.fromstring(raw)
    names = [node.get("name") for node in root.iter("testcase")]
    assert names == ["event-%06d" % i for i in range(1, 7)]


@pytest.mark.parametrize("path", [None, "", "../tests_unit/test.py", "/root/tests_unit/test.py",
                                  "tests_unit/../tests_unit/test.py", "tests_unit\\test.py", "other/test.py"])
def test_untrusted_or_unavailable_report_location_not_inferred(path):
    report = SimpleNamespace(when="call", outcome="passed", location=(path, 12, "private"),
                             nodeid="tests_unit/test_synthetic.py::private")
    assert events._event(report) == ("call", "passed", None)


def test_report_location_is_exact_and_node_id_is_not_used():
    report = SimpleNamespace(when="call", outcome="passed", location=(TEST_FILE, 12, "private"),
                             nodeid="tests_unit/other.py::private")
    assert events._event(report) == ("call", "passed", TEST_FILE)


@pytest.mark.parametrize("row", [
    ("unknown", "passed", TEST_FILE), ("call", "error", TEST_FILE),
    ("subtest", "error", TEST_FILE), ("setup", "passed", TEST_FILE),
    ("teardown", "failed", TEST_FILE), ("collection", "passed", TEST_FILE),
    ("collection", "failed", TEST_FILE), ("call", "unknown", TEST_FILE),
    ("call", "passed", "../test.py"),
])
def test_invalid_event_rejected(row):
    with pytest.raises(ValueError):
        events.render([row])


def test_legacy_junit_not_promoted_to_event_format():
    raw = b'<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="legacy" classname="x" /></testsuite></testsuites>'
    assert junit.parse(raw, SELECTED)["reported_case_count"] == 1
    assert events.inspect_report(raw) is None


def test_legacy_junit_omitted_subtest_denominator_remains_invalid():
    raw = b'<testsuites><testsuite tests="4" failures="0" errors="0" skipped="0"><testcase name="legacy" classname="x" /></testsuite></testsuites>'
    with pytest.raises(ValueError, match="suite count does not reproduce"):
        junit.parse(raw, SELECTED)


@pytest.mark.parametrize("edit", [
    lambda raw: raw.replace(b"event-000001", b"private-name"),
    lambda raw: raw.replace(b"issue160.call", b"issue160.unknown"),
    lambda raw: raw.replace(b"event-000001", b"event-000002"),
    lambda raw: raw.replace(b'file="tests_unit/test_synthetic.py"', b'file="../private.py"'),
    lambda raw: raw.replace(b'classname="issue160.call"', b'classname="issue160.call" duration="1"'),
    lambda raw: raw + b"\n",
])
def test_event_marker_cannot_be_used_to_upgrade_arbitrary_xml(edit):
    raw = edit(events.render([("call", "passed", TEST_FILE)]))
    with pytest.raises(ValueError):
        events.inspect_report(raw)


def test_event_xml_preflight_refuses_unsafe_declarations():
    with pytest.raises(ValueError, match="unsafe"):
        events.inspect_report(b'<!DOCTYPE testsuite><testsuite />')


def test_event_budget_overflow_does_not_publish_partial_receipt(tmp_path, monkeypatch):
    target = tmp_path / "events.xml"
    recorder = events.EventRecorder(target)
    monkeypatch.setattr(events, "MAX_EVENTS", 1)
    report = SimpleNamespace(when="call", outcome="passed", location=(TEST_FILE, 0, "test"))
    recorder.pytest_runtest_logreport(report)
    recorder.pytest_runtest_logreport(report)
    assert recorder.invalid
    assert recorder.events == []
    project = tmp_path / "project"
    project.mkdir()
    recorder.pytest_sessionfinish(SimpleNamespace(config=SimpleNamespace(rootpath=project)), 0)
    assert not target.exists()


def test_exclusive_event_report_never_overwrites_existing_file(tmp_path):
    target = tmp_path / "events.xml"
    target.write_bytes(b"existing")
    with pytest.raises(OSError):
        events._write_private(target, b"new")
    assert target.read_bytes() == b"existing"
    assert list(tmp_path.iterdir()) == [target]
