"""Cross-profile reconciliation of independent timing, identity and event pins."""
import copy
import hashlib
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_profile_reconciliation as reconcile
from tools import issue160_pytest_event_junit as events
from tools import issue160_pytest_private_identity as private
from tools import issue160_pytest_timing as timing
from tests_unit.test_issue160_advisory_test_balance import file_row, profile
from tests_unit.test_issue160_private_test_comparison import item, retained, KEY

A = "tests_unit/test_first.py"
B = "tests_unit/test_second.py"
SOURCE = "a"*40


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def inputs(identity, timed, raw):
    return identity, identity["sha256"], timed, timed["sha256"], raw, digest(raw)


@pytest.fixture
def ready():
    first = item(A, 1)
    first["subtest_counts"]["passed"]["ordinary"] = 2
    second = item(B, 1)
    second["phases"]["setup"]["outcome"] = "skipped"
    second["phases"]["call"] = None
    third = item(B, 2)
    third["phases"]["call"] = {"outcome": "skipped", "xfail_marker_present": True}
    identity = retained(SOURCE, [first, second, third])
    a, b = file_row(A, 1000), file_row(B, 2000, 2)
    b["phase_report_counts"]["call"] = 1
    timed = profile(SOURCE, [a, b])
    raw = events.render([
        ("subtest", "passed", A), ("subtest", "passed", A), ("call", "passed", A),
        ("setup", "skipped", B), ("call", "skipped", B),
    ])
    return inputs(identity, timed, raw)


def capture(args):
    return reconcile.capture(*args, authorized=True)


def test_matching_profiles_reconcile_without_revealing_identity_tokens(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["identity_profile_sha256"] == ready[1]
    assert p["timing_profile_sha256"] == ready[3]
    assert p["raw_event_report_sha256"] == ready[5]
    assert p["identity_collected_item_count"] == p["timing_collected_item_count"] == 3
    assert p["xml_event_count"] == p["identity_derived_noncollection_event_count"] == 5
    assert p["matching_file_count"] == p["file_count"] == 2
    assert p["discrepant_paths"] == p["blockers"] == []
    assert p["observed_profile_counts_reconcile"]
    first, second = p["files"]
    assert first["identity_derived_event_counts"]["subtest"]["passed"] == 2
    assert second["identity_derived_event_counts"]["setup"]["passed"] == 0
    assert second["identity_derived_event_counts"]["setup"]["skipped"] == 1
    assert second["identity_phase_report_counts"]["setup"] == 2
    assert second["identity_phase_report_counts"]["call"] == 1
    assert all(p[key] is False for key in reconcile.FLAGS)
    raw = gate.canonical(value)
    for row in ready[0]["payload"]["items"]:
        assert row["identity_hmac_sha256"].encode() not in raw
    assert ready[0]["payload"]["key_commitment"].encode() not in raw
    assert reconcile.verify(value, value["sha256"], *ready, authorized=True) == value


@pytest.mark.parametrize("kind", ["changed_status", "changed_kind", "changed_path", "missing", "extra", "unknown"])
def test_same_event_totals_can_hide_different_path_phase_or_outcome(ready, kind):
    triples = events._canonical_events(ready[4])
    if kind == "changed_status":
        triples[2] = ("call", "skipped", A)
    elif kind == "changed_kind":
        triples[0] = ("call", "passed", A)
    elif kind == "changed_path":
        triples[0] = ("subtest", "passed", B)
    elif kind == "missing":
        triples.pop()
    elif kind == "extra":
        triples.append(("call", "passed", "tests_unit/test_extra.py"))
    else:
        triples[0] = ("subtest", "passed", None)
    raw = events.render(triples)
    p = capture((*ready[:4], raw, digest(raw)))["payload"]
    assert "file_observations_differ" in p["blockers"]
    assert p["discrepant_paths"]
    if kind == "unknown":
        assert "unlocated_outcome_events" in p["blockers"]
    if kind in ("changed_status", "changed_kind", "changed_path"):
        assert p["xml_event_count"] == 5
    assert not p["observed_profile_counts_reconcile"]


@pytest.mark.parametrize("kind", ["count", "phase", "missing", "extra", "unknown", "status", "deselected"])
def test_timing_discrepancies_remain_explicit(ready, kind):
    p = ready[2]["payload"]
    rows = copy.deepcopy(p["files"])
    kwargs = {}
    if kind == "count":
        rows[0]["collected_item_count"] += 1
    elif kind == "phase":
        rows[0]["phase_report_counts"]["teardown"] += 1
    elif kind == "missing":
        rows.pop()
    elif kind == "extra":
        rows.append(file_row("tests_unit/test_extra.py", 100))
    elif kind == "unknown":
        unknown = timing._empty(None)
        unknown["collected_item_count"] = 1
        kwargs["unknown"] = unknown
    elif kind == "status":
        kwargs["status"] = 1
    else:
        kwargs["deselected"] = 1
    timed = profile(SOURCE, rows, **kwargs)
    result = capture(inputs(ready[0], timed, ready[4]))["payload"]
    assert not result["observed_profile_counts_reconcile"]
    if kind in ("count", "phase", "missing", "extra"):
        assert "file_observations_differ" in result["blockers"]
    elif kind == "unknown":
        assert "unlocated_timing_observations" in result["blockers"]
    elif kind == "status":
        assert "pytest_exit_status_differs" in result["blockers"]
    else:
        assert "deselected_item_count_differs" in result["blockers"]


def test_failed_infrastructure_phases_map_to_event_errors_not_call_failures():
    row = item(A, 1)
    row["phases"]["setup"]["outcome"] = "failed"
    row["phases"]["call"] = None
    row["phases"]["teardown"]["outcome"] = "failed"
    identity = retained(SOURCE, [row], status=1)
    timed = file_row(A, 0)
    timed["phase_report_counts"]["call"] = 0
    timing_value = profile(SOURCE, [timed], status=1)
    raw = events.render([("setup", "error", A), ("teardown", "error", A)])
    p = capture(inputs(identity, timing_value, raw))["payload"]
    assert p["matching_file_count"] == 1
    assert p["discrepant_paths"] == []
    assert p["xml_event_count"] == 2
    assert p["blockers"] == ["nonzero_pytest_exit_status", "failed_item_observation"]


def test_collection_error_and_skip_events_remain_separate():
    identity = retained(SOURCE, [], finished=False, errors=1, status=2)
    timed = profile(SOURCE, [], complete=False, errors=1, status=2)
    raw = events.render([("collection", "error", None), ("collection", "skipped", None)])
    p = capture(inputs(identity, timed, raw))["payload"]
    assert p["xml_collection_event_counts"]["error"] == 1
    assert p["xml_collection_event_counts"]["skipped"] == 1
    assert "collection_skip_events_not_reconciled" in p["blockers"]
    assert "collection_error_event_count_differs" not in p["blockers"]
    assert "empty_identity_selection" in p["blockers"]


def test_extra_collection_error_event_is_not_hidden_by_unlocated_bucket(ready):
    raw = events.render(events._canonical_events(ready[4]) + [("collection", "error", None)])
    p = capture((*ready[:4], raw, digest(raw)))["payload"]
    assert "collection_error_event_count_differs" in p["blockers"]
    assert "unlocated_outcome_events" not in p["blockers"]


@pytest.mark.parametrize("index", [1, 3, 5])
def test_every_independent_pin_is_required(ready, index):
    args = list(ready)
    args[index] = "f"*64
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("kind", ["source", "version", "legacy", "noncanonical", "authority"])
def test_cross_profile_scope_or_format_mismatch_refused(ready, kind):
    if kind in ("source", "version"):
        rows = ready[2]["payload"]["files"]
        value = profile("f"*40 if kind == "source" else SOURCE, rows,
                        version="3.11" if kind == "version" else "3.12")
        args = inputs(ready[0], value, ready[4])
        with pytest.raises(ValueError, match="scope differs"):
            capture(args)
    elif kind in ("legacy", "noncanonical"):
        raw = (b'<testsuite tests="1" failures="0" errors="0" skipped="0"><testcase name="legacy"/></testsuite>'
               if kind == "legacy" else ready[4]+b" ")
        with pytest.raises(ValueError):
            capture((*ready[:4], raw, digest(raw)))
    else:
        value = capture(ready)
        p = copy.deepcopy(value["payload"])
        p["joint_execution_authenticated"] = True
        altered = gate.seal(reconcile.SCHEMA, p)
        with pytest.raises(ValueError, match="does not reproduce"):
            reconcile.verify(altered, altered["sha256"], *ready, authorized=True)


def test_explicit_private_authorization_and_path_budget(ready, monkeypatch):
    with pytest.raises(ValueError, match="authorization"):
        reconcile.capture(*ready)
    monkeypatch.setattr(reconcile, "MAX_PATHS", 1)
    with pytest.raises(ValueError, match="path budget"):
        capture(ready)


def test_actual_three_plugin_observations_reconcile(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    tests = root / "tests_unit"
    tests.mkdir()
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests / "test_synthetic.py").write_text("""
import pytest
import unittest

@pytest.mark.parametrize("value", [1, 2, 3])
def test_pass(value):
    assert value

@pytest.mark.skip(reason="synthetic")
def test_skip():
    pass

@pytest.mark.xfail(reason="synthetic")
def test_xfail():
    assert False

class Synthetic(unittest.TestCase):
    def test_subtests(self):
        for i in range(3):
            with self.subTest(value=i):
                self.assertTrue(i >= 0)
""", encoding="utf-8")
    key_path = tmp_path / "key"
    key_path.write_bytes(KEY)
    key_path.chmod(0o600)
    ident, timed, outcome = (tmp_path / name for name in ("identity.json", "timing.json", "events.xml"))
    checkout = Path(private.__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(checkout), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    cmd = [sys.executable, "-m", "pytest", "-q", "--rootdir", str(root),
           "-p", "tools.issue160_pytest_private_identity",
           "--issue160-identity-profile", str(ident), "--issue160-identity-key-file", str(key_path),
           "--issue160-identity-source", SOURCE, "-p", "tools.issue160_pytest_timing",
           "--issue160-timing-profile", str(timed), "--issue160-timing-source", SOURCE,
           "-p", "tools.issue160_pytest_event_junit", "--issue160-event-junit", str(outcome), "tests_unit"]
    result = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    value = capture(inputs(gate.read_json(ident), gate.read_json(timed), outcome.read_bytes()))
    p = value["payload"]
    assert p["identity_collected_item_count"] == p["timing_collected_item_count"] == 6
    assert p["observed_profile_counts_reconcile"], p["blockers"]
    assert not p["joint_execution_authenticated"]
    assert events.inspect_report(outcome.read_bytes()) == events.kind_counts(events._canonical_events(outcome.read_bytes()))


def test_cli_reproduces_receipt_and_refuses_protected_output(ready, tmp_path, capsys):
    root = tmp_path / "source"
    root.mkdir()
    ident, timed, outcome = (tmp_path / name for name in ("identity.json", "timing.json", "events.xml"))
    gate.write_json(ident, ready[0])
    gate.write_json(timed, ready[2])
    outcome.write_bytes(ready[4])
    args = ["--repository", str(root), "--identity-profile", str(ident), "--identity-profile-sha256", ready[1],
            "--timing-profile", str(timed), "--timing-profile-sha256", ready[3],
            "--event-report", str(outcome), "--event-report-sha256", ready[5], "--confirm-private-custody"]
    out = tmp_path / "reconciled.json"
    assert reconcile.main(["capture", *args, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(ready)
    assert capsys.readouterr().out.strip() == value["sha256"]
    checked = tmp_path / "checked.json"
    assert reconcile.main(["verify", *args, "--report", str(out), "--report-sha256", value["sha256"],
                           "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    assert reconcile.main(["capture", *args, "--output", str(root / "forbidden.json")]) == 2
    assert reconcile.main(["capture", *args, "--output", str(out)]) == 2
