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
    recorder = events.EventRecorder(target, max_events=1)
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



def test_outer_session_budget_is_not_changed_by_unit_test_of_inner_recorder(tmp_path):
    """Run the actual plugin while a test temporarily patches its global budget."""
    result, raw, summary, kinds = run_pytest(tmp_path, """
        from types import SimpleNamespace
        from tools import issue160_pytest_event_junit as events

        def test_a():
            pass

        def test_b(monkeypatch, tmp_path):
            monkeypatch.setattr(events, "MAX_EVENTS", 1)
            inner = events.EventRecorder(tmp_path / "inner.xml")
            report = SimpleNamespace(when="call", outcome="passed",
                                     location=("tests_unit/test_synthetic.py", 0, "private"))
            inner.pytest_runtest_logreport(report)
            inner.pytest_runtest_logreport(report)
            assert inner.invalid
            assert inner.invalid_reason == "event_budget"

        def test_c():
            pass
    """)
    assert result.returncode == 0
    assert summary["reported_case_count"] == 3
    assert kinds["call"]["passed"] == 3
    assert b"private" not in raw
    assert "retention unavailable" not in result.stderr


@pytest.mark.parametrize("limit", [0, -1, True, 1.5, None])
def test_explicit_recorder_budget_validation(tmp_path, limit):
    if limit is None:
        assert events.EventRecorder(tmp_path / "events.xml").max_events == events.MAX_EVENTS
    else:
        with pytest.raises(ValueError, match="invalid recorder event budget"):
            events.EventRecorder(tmp_path / "events.xml", max_events=limit)


def test_separate_recorders_do_not_share_event_budget(tmp_path):
    one = events.EventRecorder(tmp_path / "one.xml", max_events=1)
    two = events.EventRecorder(tmp_path / "two.xml", max_events=2)
    report = SimpleNamespace(when="call", outcome="passed", location=(TEST_FILE, 0, "private"))
    for recorder in (one, two):
        recorder.pytest_runtest_logreport(report)
        recorder.pytest_runtest_logreport(report)
    assert one.invalid and one.events == []
    assert not two.invalid and len(two.events) == 2


def test_invalid_recorder_reports_only_fixed_reason(tmp_path, capsys):
    root = tmp_path / "project"
    root.mkdir()
    recorder = events.EventRecorder(tmp_path / "report.xml")
    recorder.pytest_runtest_logreport(SimpleNamespace(when="call", outcome="private unexpected value"))
    recorder.pytest_sessionfinish(SimpleNamespace(config=SimpleNamespace(rootpath=root)), 0)
    assert recorder.invalid_reason == "report_shape"
    assert capsys.readouterr().err.strip() == "issue160 event retention unavailable: report_shape"
    assert not recorder.target.exists()


@pytest.mark.parametrize("stage", ["target_check", "event_encoding", "exclusive_publication"])
def test_finish_failure_does_not_disclose_exception_or_publish_success(tmp_path, monkeypatch, capsys, stage):
    root = tmp_path / "project"
    root.mkdir()
    recorder = events.EventRecorder(tmp_path / "report.xml")
    def fail(*args):
        raise ValueError("private path and test details")
    monkeypatch.setattr(events, {"target_check": "_check_target", "event_encoding": "render",
                                 "exclusive_publication": "_write_private"}[stage], fail)
    recorder.pytest_sessionfinish(SimpleNamespace(config=SimpleNamespace(rootpath=root)), 0)
    assert capsys.readouterr().err.strip() == "issue160 event retention unavailable: " + stage
    assert not recorder.target.exists()


def previous_tree_encoding(rows):
    """Independent reproduction of the established event-v1 byte contract."""
    counts = dict(passed=0, failed=0, error=0, skipped=0)
    root = ET.Element("testsuites", {"name": events.ROOT_NAME})
    suite = ET.SubElement(root, "testsuite", {"name": "issue160 outcome events"})
    for index, (kind, status, path) in enumerate(rows, 1):
        counts[status] += 1
        attrs = {"classname": "issue160." + kind, "name": "event-%06d" % index}
        if path is not None:
            attrs["file"] = path
        node = ET.SubElement(suite, "testcase", attrs)
        if status != "passed":
            ET.SubElement(node, "failure" if status == "failed" else status)
    suite.attrib.update(tests=str(len(rows)), failures=str(counts["failed"]),
                        errors=str(counts["error"]), skipped=str(counts["skipped"]))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


@pytest.mark.parametrize("rows", [
    [],
    [("call", "passed", None)],
    [("call", "failed", 'tests_unit/test_&"<>.py')],
    [("setup", "error", "tests_unit/test_å.py"), ("subtest", "skipped", TEST_FILE)],
    [("call", "passed", TEST_FILE)] * 100,
])
def test_incremental_encoding_preserves_previous_exact_bytes(rows):
    raw = events.render(rows)
    assert raw == previous_tree_encoding(rows)
    assert events._canonical_events(raw) == rows


def test_event_renderer_enforces_byte_budget_before_serializing_all_cases(monkeypatch):
    rows = [("call", "passed", TEST_FILE)] * 20
    single = events.render(rows[:1])
    monkeypatch.setattr(events, "MAX_XML_BYTES", len(single) + 8)
    original = ET.tostring
    emitted = []

    def spy(node, *a, **k):
        emitted.append(node.tag)
        return original(node, *a, **k)

    monkeypatch.setattr(ET, "tostring", spy)
    with pytest.raises(ValueError, match="byte budget"):
        events.render(rows)
    assert emitted[0] == "testsuites"
    assert 1 <= emitted.count("testcase") < len(rows)


@pytest.mark.parametrize("kind", ["depth", "two_suites", "misplaced_case", "unexpected_child",
                                  "outcome_attr", "too_many_outcomes", "too_many_cases"])
def test_standalone_event_inspection_bounds_noncanonical_structure(monkeypatch, kind):
    raw = events.render([("call", "failed", TEST_FILE)])
    if kind == "depth":
        raw = raw.replace(b"<failure />", b"<failure><nested /></failure>")
    elif kind == "two_suites":
        raw = raw.replace(b"</testsuites>", b'<testsuite name="x" tests="0" failures="0" errors="0" skipped="0" /></testsuites>')
    elif kind == "misplaced_case":
        raw = raw.replace(b"<testcase ", b"<wrapper><testcase ").replace(b"</testcase>", b"</testcase></wrapper>")
    elif kind == "unexpected_child":
        raw = raw.replace(b"<failure />", b"<properties />")
    elif kind == "outcome_attr":
        raw = raw.replace(b"<failure />", b'<failure message="private" />')
    elif kind == "too_many_outcomes":
        raw = raw.replace(b"<failure />", b"<failure /><failure />")
    else:
        raw = events.render([("call", "passed", TEST_FILE)] * 2)
        monkeypatch.setattr(events, "MAX_EVENTS", 1)
    with pytest.raises(ValueError):
        events.inspect_report(raw)
