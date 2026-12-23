"""Pinned private identity comparison against the real advisory planner."""
import copy
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tools import issue160_advisory_test_balance as balance
from tools import issue160_advisory_test_observation as observations
from tools import issue160_integration_gate as gate
from tools import issue160_private_test_comparison as compare
from tools import issue160_pytest_private_identity as private
from tests_unit.test_issue160_advisory_test_balance import baseline, planned, profile
from tests_unit.test_issue160_dependency_branch_audit import commit, git, put


KEY = bytes(range(32))


def item(path, number, *, key=KEY):
    row = private._row(path, private.identity(key, path + "::test_synthetic[%d]" % number))
    for phase in private.PHASES:
        row["phases"][phase] = {"outcome": "passed", "xfail_marker_present": False}
    return row


def retained(source, rows, *, version="3.12", key=KEY, finished=True,
             deselected=0, errors=0, status=0):
    rows = sorted(copy.deepcopy(rows), key=lambda row: row["identity_hmac_sha256"])
    value = gate.seal(private.SCHEMA, private._payload(source, version, private.key_commitment(key),
                      finished, deselected, errors, status, rows))
    private.validate(value, value["sha256"])
    return value


@pytest.fixture
def ready(baseline):
    plan = planned(baseline)
    files = plan["payload"]["files"]
    rows = [item(row["path"], n) for row in files for n in range(row["collected_item_count"])]
    original = retained(baseline[1], rows)
    supplied = []
    for group in plan["payload"]["partitions"]:
        observed = retained(baseline[1], [row for row in rows if row["path"] in group["paths"]])
        supplied.append((group["shard"], observed, observed["sha256"]))
    return (*baseline, plan, plan["sha256"], original, original["sha256"], supplied)


def capture(args):
    return compare.capture(*args, authorized=True)


def replacement(args, index, rows, **kwargs):
    changed = retained(args[1], rows, **kwargs)
    result = list(args[-1])
    result[index-1] = (index, changed, changed["sha256"])
    return (*args[:-1], result)


def test_matching_item_and_phase_observations_do_not_authorize_replacement(ready):
    value = capture(ready)
    p = value["payload"]
    assert p["expected_partition_count"] == p["supplied_profile_count"] == 2
    assert p["expected_item_count"] == p["distinct_observed_item_count"] == 5
    assert p["observed_item_reference_count"] == 5
    assert p["missing_profile_shards"] == p["duplicate_observed_identities"] == []
    assert p["matching_observation_shards"] == [1, 2]
    assert p["all_observed_item_and_phase_comparisons_match"]
    assert p["key_commitment"] == private.key_commitment(KEY)
    assert all(p[key] is False for key in compare.FLAGS)
    for row in p["shards"]:
        assert row["missing_identity_hmacs"] == row["unexpected_identity_hmacs"] == []
        assert row["changed_item_observations"] == row["blockers"] == []
        assert row["matching_observed_item_count"] == row["expected_item_count"]
    assert compare.verify(value, value["sha256"], *ready, authorized=True) == value
    assert capture((*ready[:-1], list(reversed(ready[-1])))) == value


def test_equal_file_counts_can_hide_replaced_test_identity(ready):
    rows = copy.deepcopy(ready[-1][0][1]["payload"]["items"])
    prior = rows[0]["identity_hmac_sha256"]
    rows[0]["identity_hmac_sha256"] = private.identity(KEY, "different exact pytest identity")
    changed = rows[0]["identity_hmac_sha256"]
    args = replacement(ready, 1, rows)
    old_p, new_p = ready[-1][0][1]["payload"], args[-1][0][1]["payload"]
    assert compare._file_denominators(old_p) == compare._file_denominators(new_p)
    p = capture(args)["payload"]
    first = p["shards"][0]
    assert first["missing_identity_hmacs"] == [prior]
    assert first["unexpected_identity_hmacs"] == [changed]
    assert first["matching_observed_item_count"] == first["expected_item_count"] - 1
    assert not p["all_observed_item_and_phase_comparisons_match"]


@pytest.mark.parametrize("kind", ["ordinary_outcome", "xfail_marker", "subtests", "file"])
def test_same_identity_can_have_different_observed_behavior(ready, kind):
    rows = copy.deepcopy(ready[-1][0][1]["payload"]["items"])
    row = rows[0]
    if kind == "ordinary_outcome":
        row["phases"]["call"]["outcome"] = "skipped"
    elif kind == "xfail_marker":
        row["phases"]["call"]["xfail_marker_present"] = True
    elif kind == "subtests":
        row["subtest_counts"]["passed"]["ordinary"] = 1
    else:
        row["path"] = "tests_unit/test_other.py"
    p = capture(replacement(ready, 1, rows))["payload"]
    first = p["shards"][0]
    assert first["missing_identity_hmacs"] == first["unexpected_identity_hmacs"] == []
    assert first["blockers"] == ["item_observations_differ"]
    changed = first["changed_item_observations"][0]
    assert changed["identity_hmac_sha256"] == row["identity_hmac_sha256"]
    assert changed["reasons"] == [
        "ordinary_phase_observations_differ" if kind in ("ordinary_outcome", "xfail_marker")
        else "subtest_outcome_counts_differ" if kind == "subtests" else "file_path_differs"]
    assert changed["differing_phases"] == (["call"] if kind in ("ordinary_outcome", "xfail_marker") else [])
    assert not p["all_observed_item_and_phase_comparisons_match"]


def test_duplicate_identity_across_shards_remains_visible(ready):
    rows = copy.deepcopy(ready[-1][0][1]["payload"]["items"])
    duplicate = ready[-1][1][1]["payload"]["items"][0]
    rows.append(duplicate)
    p = capture(replacement(ready, 1, rows))["payload"]
    assert p["duplicate_observed_identities"] == [
        {"identity_hmac_sha256": duplicate["identity_hmac_sha256"], "shards": [1, 2]}]
    assert p["distinct_observed_item_count"] == 5
    assert p["observed_item_reference_count"] == 6
    assert not p["all_observed_item_and_phase_comparisons_match"]


@pytest.mark.parametrize("count", [0, 1])
def test_missing_identity_profiles_are_not_empty_observations(ready, count):
    p = capture((*ready[:-1], ready[-1][:count]))["payload"]
    assert p["supplied_profile_count"] == count
    assert p["missing_profile_shards"] == list(range(count+1, 3))
    assert not p["all_observed_item_and_phase_comparisons_match"]
    for row in p["shards"][count:]:
        assert row["profile_state"] == "not_supplied"
        assert row["observed_item_count"] is None
        assert row["missing_identity_hmacs"] is None
        assert row["matching_observed_item_count"] is None
        assert row["blockers"] == ["profile_not_supplied"]


@pytest.mark.parametrize("kind,blocker", [
    ("failed_status", "nonzero_pytest_exit_status"),
    ("collection", "collection_not_finished"),
    ("deselected", "deselection_observed"),
    ("errors", "collection_errors_observed"),
    ("phase", "incomplete_item_phase_observation"),
    ("failed_phase", "failed_ordinary_phase_observed"),
    ("failed_subtest", "failed_subtest_observed"),
])
def test_failed_or_incomplete_observations_not_promoted(ready, kind, blocker):
    rows = copy.deepcopy(ready[-1][0][1]["payload"]["items"])
    kwargs = {}
    if kind == "failed_status":
        kwargs["status"] = 1
    elif kind == "collection":
        kwargs["finished"] = False
    elif kind == "deselected":
        kwargs["deselected"] = 1
    elif kind == "errors":
        kwargs["errors"] = 1
    elif kind == "phase":
        rows[0]["phases"]["call"] = None
    elif kind == "failed_phase":
        rows[0]["phases"]["call"]["outcome"] = "failed"
    else:
        rows[0]["subtest_counts"]["failed"]["ordinary"] = 1
    result = capture(replacement(ready, 1, rows, **kwargs))["payload"]
    assert blocker in result["shards"][0]["blockers"]
    assert result["matching_observation_shards"] == [2]
    assert not result["all_observed_item_and_phase_comparisons_match"]


@pytest.mark.parametrize("kind", ["key", "version", "source", "duplicate", "index", "pin"])
def test_shard_profiles_must_use_exact_scope_and_independent_pins(ready, kind):
    values = list(ready[-1])
    n, original, pin = values[0]
    rows = original["payload"]["items"]
    if kind == "duplicate":
        values[1] = values[0]
    elif kind == "index":
        values[0] = (True, original, pin)
    elif kind == "pin":
        values[0] = (n, original, "f"*64)
    else:
        value = retained("f"*40 if kind == "source" else ready[1], rows,
                         version="3.11" if kind == "version" else "3.12",
                         key=bytes(reversed(KEY)) if kind == "key" else KEY)
        values[0] = (n, value, value["sha256"])
    with pytest.raises(ValueError):
        capture((*ready[:-1], values))


@pytest.mark.parametrize("kind", ["missing", "extra", "phase", "failed", "deselected", "source"])
def test_baseline_must_reconcile_with_pinned_timing_roster(ready, kind, monkeypatch):
    rows = copy.deepcopy(ready[-3]["payload"]["items"])
    kwargs = {}
    source = ready[1]
    if kind == "missing":
        rows.pop()
    elif kind == "extra":
        rows.append(item(rows[0]["path"], 999))
    elif kind == "phase":
        rows[0]["phases"]["call"] = None
        rows[0]["phases"]["setup"]["outcome"] = "skipped"
    elif kind == "failed":
        kwargs["status"] = 1
    elif kind == "deselected":
        kwargs["deselected"] = 1
    else:
        source = "f"*40
    value = retained(source, rows, **kwargs)
    monkeypatch.setattr(compare, "_supplied", lambda *a: pytest.fail("invalid baseline reached shard comparison"))
    with pytest.raises(ValueError):
        capture((*ready[:-3], value, value["sha256"], ready[-1]))


def test_resealed_comparison_and_authorization(ready):
    value = capture(ready)
    with pytest.raises(ValueError, match="authorization"):
        compare.capture(*ready)
    with pytest.raises(ValueError):
        compare.verify(value, "f"*64, *ready, authorized=True)
    p = copy.deepcopy(value["payload"])
    p["full_ci_replacement_authorized"] = True
    altered = gate.seal(compare.SCHEMA, p)
    with pytest.raises(ValueError, match="does not reproduce"):
        compare.verify(altered, altered["sha256"], *ready, authorized=True)


@pytest.mark.parametrize("kind", ["bytes", "items"])
def test_aggregate_budgets_refuse_before_comparison(ready, monkeypatch, kind):
    if kind == "bytes":
        monkeypatch.setattr(compare, "MAX_INPUT_BYTES", len(gate.canonical(ready[-3])))
    else:
        monkeypatch.setattr(compare, "MAX_INPUT_ITEMS", 5)
    monkeypatch.setattr(compare, "_row", lambda *a: pytest.fail("over-budget profile reached comparison"))
    with pytest.raises(ValueError, match="aggregate private identity"):
        capture(ready)


def test_actual_serial_and_partitioned_pytest_identity_rehearsal(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    put(root, "pytest.ini", "[pytest]\n")
    put(root, "tests_unit/test_first.py", """
import pytest

@pytest.mark.parametrize("number", [1, 2, 3])
def test_one(number):
    assert number > 0
""")
    put(root, "tests_unit/test_second.py", """
import pytest

@pytest.mark.skip(reason="synthetic skip")
def test_skip():
    pass

@pytest.mark.xfail(reason="synthetic xfail")
def test_xfail():
    assert False

def test_other():
    assert True
""")
    put(root, "tests_unit/test_third.py", """
import unittest

class Synthetic(unittest.TestCase):
    def test_subtests(self):
        for i in range(3):
            with self.subTest(value=i):
                self.assertTrue(i >= 0)
""")
    head = commit(root, "exact synthetic pytest source")
    key_path = tmp_path / "key"
    key_path.write_bytes(KEY)
    key_path.chmod(0o600)
    checkout = Path(private.__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(checkout), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)

    def invoke(label, paths):
        output = tmp_path / (label + "-identity.json")
        timing = tmp_path / (label + "-timing.json")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--rootdir", str(root),
             "-p", "no:cacheprovider", "-p", "tools.issue160_pytest_private_identity",
             "--issue160-identity-profile", str(output), "--issue160-identity-key-file", str(key_path),
             "--issue160-identity-source", head, "-p", "tools.issue160_pytest_timing",
             "--issue160-timing-profile", str(timing), "--issue160-timing-source", head, *paths],
            cwd=root, env=env, capture_output=True, text=True, timeout=90)
        assert result.returncode == 0, result.stdout + result.stderr
        return gate.read_json(timing), gate.read_json(output)

    timing_value, serial = invoke("serial", ["tests_unit"])
    assert serial["payload"]["collected_item_count"] == 7
    args = (root, head, timing_value, timing_value["sha256"], 2)
    plan = planned(args)
    shard_timings, shard_identities = [], []
    for group in plan["payload"]["partitions"]:
        index = group["shard"]
        timing, identity = invoke("shard-%d" % index, group["paths"])
        shard_timings.append((index, timing, timing["sha256"]))
        shard_identities.append((index, identity, identity["sha256"]))
    timing_observation = observations.capture(*args, plan, plan["sha256"], shard_timings, authorized=True)
    assert timing_observation["payload"]["all_observed_file_and_phase_denominators_match"]
    actual = compare.capture(*args, plan, plan["sha256"], serial, serial["sha256"],
                             shard_identities, authorized=True)
    assert actual["payload"]["all_observed_item_and_phase_comparisons_match"]
    assert not actual["payload"]["full_ci_replacement_authorized"]
    assert not actual["payload"]["individual_subtest_outcomes_equivalent"]
    assert git(root, "status", "--porcelain") == ""


def test_cli_exact_comparison_reproduction_and_output_boundary(ready, tmp_path, capsys):
    root, head, timing_value, timing_pin, count, plan, plan_pin, original, original_pin, values = ready
    args = ["--repository", str(root), "--source-commit", head, "--shards", str(count),
            "--confirm-private-custody"]
    for name, value, pin in (("timing-profile", timing_value, timing_pin), ("plan", plan, plan_pin),
                             ("baseline-identities", original, original_pin)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        args += ["--" + name, str(path), "--" + name + "-sha256", pin]
    for index, value, pin in values:
        path = tmp_path / ("identity-%d.json" % index)
        gate.write_json(path, value)
        args += ["--shard-identities", str(index), str(path), pin]
    out = tmp_path / "comparison.json"
    assert compare.main(["capture", *args, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(ready)
    assert capsys.readouterr().out.strip() == value["sha256"]
    checked = tmp_path / "checked.json"
    assert compare.main(["verify", *args, "--comparison", str(out),
                         "--comparison-sha256", value["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    assert compare.main(["capture", *args, "--output", str(out)]) == 2
    assert compare.main(["capture", *args, "--output", str(root / "forbidden.json")]) == 2
