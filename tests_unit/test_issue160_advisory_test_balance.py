"""Exact-source advisory test balancing and timing observation regressions."""
import copy
import random

import pytest

from tools import issue160_advisory_test_balance as balance
from tools import issue160_advisory_test_observation as observation
from tools import issue160_integration_gate as gate
from tools import issue160_pytest_timing as timing
from tests_unit.test_issue160_dependency_branch_audit import commit, git, put


A = "tests_unit/test_a.py"
B = "tests_unit/test_b.py"
C = "tests_unit/c_test.py"
D = "tests_unit/custom.py"
UNOBSERVED = "tests_unit/test_unobserved.py"


def file_row(path, weight, count=1):
    row = timing._empty(path)
    row["collected_item_count"] = count
    row["phase_report_counts"] = dict.fromkeys(timing.PHASES, count)
    row["phase_duration_us"] = {"setup": 0, "call": weight, "teardown": 0}
    return row


def profile(source, files, *, version="3.12", complete=True, deselected=0,
            errors=0, status=0, wall=30000, unknown=None):
    rows = sorted(copy.deepcopy(files), key=lambda row: row["path"])
    value = gate.seal(timing.SCHEMA, timing._payload(
        source, version, complete, deselected, errors, status, wall, rows,
        timing._empty(None) if unknown is None else unknown))
    timing.validate(value, value["sha256"])
    return value


@pytest.fixture
def baseline(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    for path in (A, B, C, D, UNOBSERVED, "tests_unit/conftest.py", "caeval/test_unrelated.py"):
        put(root, path, "# synthetic source\n")
    head = commit(root, "test roster")
    value = profile(head, [file_row(A, 9000, 2), file_row(B, 8000),
                           file_row(C, 4000), file_row(D, 3000)])
    return root, head, value, value["sha256"], 2


def planned(args):
    return balance.capture(*args, authorized=True)


def assessed(args, plan, supplied):
    return observation.capture(*args, plan, plan["sha256"], supplied, authorized=True)


def profile_for_partition(args, plan, index, **kwargs):
    rows = {row["path"]: row for row in args[2]["payload"]["files"]}
    paths = plan["payload"]["partitions"][index - 1]["paths"]
    selected = [copy.deepcopy(rows[path]) for path in paths]
    return profile(args[1], selected, **kwargs)


def supplied(args, plan):
    result = []
    for group in plan["payload"]["partitions"]:
        index = group["shard"]
        value = profile_for_partition(args, plan, index, wall=15000 + index)
        result.append((index, value, value["sha256"]))
    return result


def test_advisory_exact_source_partition_and_unobserved_discovery_candidates(baseline):
    root, head, value, pin, count = baseline
    plan = planned(baseline)
    p = plan["payload"]
    assert p["timing_profile_sha256"] == pin
    assert p["source_commit"] == head
    assert p["source_tree_sha256"] == gate._tree_digest(gate.Git(root).tree(head))
    assert p["observed_file_count"] == 4
    assert p["observed_collected_item_count"] == 5
    assert p["default_discovery_candidate_count"] == 4
    assert p["unobserved_default_discovery_candidates"] == [UNOBSERVED]
    assert p["observed_paths_outside_default_patterns"] == [D]
    assert p["observed_summed_phase_duration_us"] == 24000
    assert p["largest_observed_file_weight_us"] == 9000
    assert p["idealized_lower_bound_us"] == p["largest_partition_weight_us"] == 12000
    assert p["partitions"] == [
        {"shard": 1, "file_count": 2, "collected_item_count": 3,
         "observed_weight_us": 12000, "paths": [D, A]},
        {"shard": 2, "file_count": 2, "collected_item_count": 2,
         "observed_weight_us": 12000, "paths": [C, B]},
    ]
    assert p["advisory_only"]
    assert all(p[key] is False for key in balance.FLAGS)
    assert balance.verify(plan, plan["sha256"], *baseline, authorized=True) == plan
    for row in p["files"]:
        assert row["source_entry"] == gate.Git(root).tree(head)[row["path"]]


def test_balancing_uses_exact_pinned_git_commit_not_dirty_worktree(baseline):
    expected = planned(baseline)
    root, _, _, _, _ = baseline
    put(root, A, "different worktree text\n")
    put(root, "tests_unit/test_new.py", "new untracked file\n")
    assert planned(baseline) == expected
    commit(root, "different current checkout")
    assert planned(baseline) == expected


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_each_observed_file_assigned_exactly_once(baseline, count):
    p = planned((*baseline[:-1], count))["payload"]
    assigned = [path for group in p["partitions"] for path in group["paths"]]
    assert sorted(assigned) == sorted((A, B, C, D))
    assert len(assigned) == len(set(assigned))
    assert all(group["file_count"] > 0 for group in p["partitions"])
    assert sum(group["collected_item_count"] for group in p["partitions"]) == 5
    assert sum(group["observed_weight_us"] for group in p["partitions"]) == 24000
    assert p["idealized_lower_bound_us"] <= p["largest_partition_weight_us"] <= 24000


def test_lpt_tie_breaks_are_stable_even_for_zero_duration_files():
    files = [{"path": "tests_unit/test_%03d.py" % i, "observed_weight_us": 0,
              "collected_item_count": i % 3 + 1} for i in range(25)]
    expected = balance._allocate(files, 7)
    for seed in range(10):
        shuffled = files[:]
        random.Random(seed).shuffle(shuffled)
        assert balance._allocate(shuffled, 7) == expected
    assert all(group["file_count"] > 0 for group in expected)
    assert sum(group["file_count"] for group in expected) == len(files)


def test_lpt_partition_is_deterministic_for_varied_weights_and_counts():
    rng = random.Random(160)
    for size in (1, 2, 5, 33, 100):
        files = [{"path": "tests_unit/test_%03d.py" % i, "observed_weight_us": rng.randrange(1000),
                  "collected_item_count": rng.randrange(1, 100)} for i in range(size)]
        total = sum(row["observed_weight_us"] for row in files)
        for count in range(1, min(size, 8) + 1):
            groups = balance._allocate(files, count)
            assert all(group["file_count"] for group in groups)
            assert sorted(path for group in groups for path in group["paths"]) == sorted(row["path"] for row in files)
            assert sum(group["observed_weight_us"] for group in groups) == total
            assert sum(group["collected_item_count"] for group in groups) == sum(row["collected_item_count"] for row in files)
            assert max(group["observed_weight_us"] for group in groups) >= (total + count - 1) // count


@pytest.mark.parametrize("count", [0, -1, 5, 33, True, 2.0])
def test_invalid_shard_count_rejected_before_native_git(baseline, monkeypatch, count):
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid count accessed Git"))
    with pytest.raises(ValueError):
        planned((*baseline[:-1], count))


@pytest.mark.parametrize("kind", ["failed", "incomplete", "deselected", "errors", "unlocated",
                                  "phase_count", "extra_phase", "empty", "wrong_source", "no_source"])
def test_incomplete_or_incomparable_profile_cannot_plan(baseline, monkeypatch, kind):
    root, head, original, _, count = baseline
    rows = copy.deepcopy(original["payload"]["files"])
    kwargs = {}
    source = head
    if kind == "failed":
        kwargs["status"] = 1
    elif kind == "incomplete":
        kwargs["complete"] = False
    elif kind == "deselected":
        kwargs["deselected"] = 1
    elif kind == "errors":
        kwargs["errors"] = 1
    elif kind == "unlocated":
        kwargs["unknown"] = timing._empty(None)
        kwargs["unknown"]["collected_item_count"] = 1
    elif kind == "phase_count":
        rows[0]["phase_report_counts"]["setup"] -= 1
    elif kind == "extra_phase":
        rows[0]["phase_report_counts"]["call"] += 1
    elif kind == "empty":
        rows = []
    elif kind == "wrong_source":
        source = "f"*40
    else:
        source = None
    value = profile(source, rows, **kwargs)
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("invalid selection accessed Git"))
    with pytest.raises(ValueError):
        planned((root, head, value, value["sha256"], count))


def test_untracked_file_rejected_even_with_successful_observed_counts(baseline):
    root, head, _, _, count = baseline
    value = profile(head, [file_row(A, 10), file_row("tests_unit/test_missing.py", 20)])
    with pytest.raises(ValueError, match="not a tracked regular"):
        planned((root, head, value, value["sha256"], count))


def test_setup_skip_preserves_lower_call_denominator_without_assuming_missing_tests(baseline):
    root, head, original, _, count = baseline
    rows = copy.deepcopy(original["payload"]["files"])
    rows[0]["phase_report_counts"]["call"] -= 1
    rows[0]["phase_duration_us"]["call"] = 0
    value = profile(head, rows)
    p = planned((root, head, value, value["sha256"], count))["payload"]
    assert p["observed_collected_item_count"] == 5
    assert p["files"][0]["phase_report_counts"]["call"] <= p["files"][0]["collected_item_count"]
    assert not p["selection_equivalence_established"]


def test_plan_independent_pins_and_authorization(baseline):
    plan = planned(baseline)
    with pytest.raises(ValueError):
        balance.capture(*baseline)
    with pytest.raises(ValueError):
        planned((*baseline[:3], "f"*64, baseline[4]))
    with pytest.raises(ValueError):
        balance.verify(plan, "f"*64, *baseline, authorized=True)
    p = copy.deepcopy(plan["payload"])
    p["full_suite_replacement_authorized"] = True
    forged = gate.seal(balance.SCHEMA, p)
    with pytest.raises(ValueError, match="does not reproduce"):
        balance.verify(forged, forged["sha256"], *baseline, authorized=True)


def test_observation_matching_denominators_are_not_outcome_or_speedup_evidence(baseline):
    plan = planned(baseline)
    values = supplied(baseline, plan)
    result = assessed(baseline, plan, values)
    p = result["payload"]
    assert p["expected_partition_count"] == p["supplied_profile_count"] == 2
    assert p["missing_profile_shards"] == []
    assert p["matching_denominator_shards"] == [1, 2]
    assert p["all_observed_file_and_phase_denominators_match"]
    assert p["duplicate_observed_file_paths"] == []
    assert p["expected_collected_item_count"] == p["observed_collected_item_count_sum"] == 5
    assert p["baseline_session_wall_us"] == 30000
    assert p["observed_supplied_shard_wall_us_sum"] == 30003
    assert p["maximum_observed_shard_session_wall_us_if_denominators_match"] == 15002
    assert all(p[key] is False for key in observation.FLAGS)
    for row in p["shards"]:
        assert row["observed_file_and_phase_denominators_match"]
        assert row["blockers"] == []
        assert all(file["phase_duration_delta_us"] == dict.fromkeys(timing.PHASES, 0)
                   for file in row["file_observations"])
    assert observation.verify(result, result["sha256"], *baseline, plan, plan["sha256"], values,
                              authorized=True) == result
    assert assessed(baseline, plan, list(reversed(values))) == result


@pytest.mark.parametrize("count", [0, 1])
def test_missing_shard_profiles_are_unavailable_not_zero(baseline, count):
    plan = planned(baseline)
    p = assessed(baseline, plan, supplied(baseline, plan)[:count])["payload"]
    assert p["supplied_profile_count"] == count
    assert p["missing_profile_shards"] == list(range(count + 1, 3))
    assert not p["all_observed_file_and_phase_denominators_match"]
    assert p["maximum_observed_shard_session_wall_us_if_denominators_match"] is None
    for row in p["shards"][count:]:
        assert row["profile_state"] == "not_supplied"
        assert row["observed_paths"] is None and row["observed_collected_item_count"] is None
        assert row["observed_session_wall_us"] is None
        assert row["blockers"] == ["profile_not_supplied"]


@pytest.mark.parametrize("kind,blocker", [
    ("failed", "nonzero_pytest_exit_status"), ("incomplete", "collection_not_finished"),
    ("deselected", "deselection_observed"), ("errors", "collection_errors_observed"),
    ("missing", "missing_expected_files"), ("extra", "unexpected_files"),
    ("phase", "file_phase_report_counts_differ"), ("count", "file_collected_item_count_differs"),
    ("unlocated", "unlocated_observations"),
])
def test_observed_denominator_discrepancies_retained_without_claiming_completeness(baseline, kind, blocker):
    plan = planned(baseline)
    values = supplied(baseline, plan)
    rows = copy.deepcopy(values[0][1]["payload"]["files"])
    kwargs = {}
    if kind == "failed":
        kwargs["status"] = 1
    elif kind == "incomplete":
        kwargs["complete"] = False
    elif kind == "deselected":
        kwargs["deselected"] = 1
    elif kind == "errors":
        kwargs["errors"] = 1
    elif kind == "missing":
        rows.pop()
    elif kind == "extra":
        rows.append(file_row(B, 100))
    elif kind == "phase":
        rows[0]["phase_report_counts"]["setup"] += 1
    elif kind == "count":
        rows[0]["collected_item_count"] += 1
    else:
        unknown = timing._empty(None)
        unknown["collected_item_count"] = 1
        kwargs["unknown"] = unknown
    bad = profile(baseline[1], rows, **kwargs)
    values[0] = (1, bad, bad["sha256"])
    p = assessed(baseline, plan, values)["payload"]
    first = p["shards"][0]
    assert blocker in first["blockers"]
    assert p["matching_denominator_shards"] == [2]
    assert not p["all_observed_file_and_phase_denominators_match"]
    assert p["maximum_observed_shard_session_wall_us_if_denominators_match"] is None
    if kind == "extra":
        assert p["duplicate_observed_file_paths"] == [{"path": B, "shards": [1, 2]}]
    if kind in ("phase", "count"):
        assert first["file_observations"][0]["phase_duration_delta_us"] is None


@pytest.mark.parametrize("kind", ["duplicate", "index", "bool", "pin", "source", "version"])
def test_bad_shard_profile_roster_or_scope_refused(baseline, kind):
    plan = planned(baseline)
    values = supplied(baseline, plan)
    index, value, pin = values[0]
    if kind == "duplicate":
        values[1] = values[0]
    elif kind == "index":
        values[0] = (3, value, pin)
    elif kind == "bool":
        values[0] = (True, value, pin)
    elif kind == "pin":
        values[0] = (index, value, "f"*64)
    else:
        rows = value["payload"]["files"]
        new = profile("f"*40 if kind == "source" else baseline[1], rows,
                      version="3.11" if kind == "version" else "3.12")
        values[0] = (index, new, new["sha256"])
    with pytest.raises(ValueError):
        assessed(baseline, plan, values)


def test_observation_rejects_resealed_authority(baseline):
    plan = planned(baseline)
    values = supplied(baseline, plan)
    result = assessed(baseline, plan, values)
    p = copy.deepcopy(result["payload"])
    p["same_test_outcomes_established"] = True
    forged = gate.seal(observation.SCHEMA, p)
    with pytest.raises(ValueError, match="does not reproduce"):
        observation.verify(forged, forged["sha256"], *baseline, plan, plan["sha256"], values, authorized=True)


def test_advisory_and_observation_cli_exact_replay(baseline, tmp_path, capsys):
    root, head, value, pin, count = baseline
    timing_path = tmp_path / "timing.json"
    gate.write_json(timing_path, value)
    args = ["--repository", str(root), "--source-commit", head,
            "--timing-profile", str(timing_path), "--timing-profile-sha256", pin,
            "--shards", str(count), "--confirm-private-custody"]
    out = tmp_path / "plan.json"
    assert balance.main(["capture", *args, "--output", str(out)]) == 0
    plan = gate.read_json(out)
    assert plan == planned(baseline)
    assert capsys.readouterr().out.strip() == plan["sha256"]
    checked = tmp_path / "checked.json"
    args += ["--plan", str(out), "--plan-sha256", plan["sha256"]]
    assert balance.main(["verify", *args, "--output", str(checked)]) == 0
    assert gate.read_json(checked) == plan
    values = supplied(baseline, plan)
    for index, value, pin in values:
        path = tmp_path / ("shard-%d.json" % index)
        gate.write_json(path, value)
        args += ["--shard-profile", str(index), str(path), pin]
    observed = tmp_path / "observation.json"
    assert observation.main(["capture", *args, "--output", str(observed)]) == 0
    result = gate.read_json(observed)
    assert result == assessed(baseline, plan, values)
    checked = tmp_path / "checked-observation.json"
    assert observation.main(["verify", *args, "--observation", str(observed),
                             "--observation-sha256", result["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    assert observation.main(["capture", *args, "--output", str(root / "forbidden.json")]) == 2
    assert observation.main(["capture", *args, "--output", str(observed)]) == 2
    assert git(root, "status", "--porcelain") == ""



@pytest.mark.parametrize("kind", ["bytes", "files"])
def test_aggregate_shard_profile_budget_is_checked_before_projection(baseline, monkeypatch, kind):
    plan = planned(baseline)
    values = supplied(baseline, plan)
    if kind == "bytes":
        limit = sum(len(gate.canonical(value)) for _, value, _ in values) - 1
        monkeypatch.setattr(observation, "MAX_SUPPLIED_PROFILE_BYTES", limit)
    else:
        monkeypatch.setattr(observation, "MAX_SUPPLIED_FILE_REFERENCES", 3)
    monkeypatch.setattr(observation, "_row", lambda *a: pytest.fail("over-budget profile reached projection"))
    with pytest.raises(ValueError, match="aggregate supplied"):
        assessed(baseline, plan, values)


def test_cli_shard_profile_reads_respect_aggregate_byte_budget(baseline, tmp_path, monkeypatch):
    plan = planned(baseline)
    values = supplied(baseline, plan)
    rows = []
    sizes = []
    for index, value, pin in values:
        path = tmp_path / ("shard-%d.json" % index)
        gate.write_json(path, value)
        rows.append((str(index), str(path), pin))
        sizes.append(path.stat().st_size)
    assert observation._read_supplied(rows) == values
    monkeypatch.setattr(observation, "MAX_SUPPLIED_PROFILE_BYTES", sum(sizes) - 1)
    with pytest.raises(ValueError):
        observation._read_supplied(rows)


def test_tracked_symlink_is_not_an_advisory_regular_test_file(baseline, tmp_path):
    root, _, _, _, count = baseline
    path = "tests_unit/test_link.py"
    try:
        (root / path).symlink_to("test_a.py")
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    head = commit(root, "symlink")
    value = profile(head, [file_row(A, 10), file_row(path, 20)])
    with pytest.raises(ValueError, match="tracked regular"):
        planned((root, head, value, value["sha256"], count))


def test_observation_rejects_replaced_advisory_plan_before_reading_profiles(baseline, monkeypatch):
    plan = planned(baseline)
    p = copy.deepcopy(plan["payload"])
    p["partitions"][0]["paths"].append(B)
    forged = gate.seal(balance.SCHEMA, p)
    monkeypatch.setattr(observation, "_profile_roster", lambda *a: pytest.fail("forged plan reached observation"))
    with pytest.raises(ValueError, match="does not reproduce"):
        observation.capture(*baseline, forged, forged["sha256"], [], authorized=True)



def test_actual_pytest_profiles_reconcile_with_advisory_partitions(tmp_path):
    """Exercise the real recorder, planner and observer in one synthetic checkout."""
    import os
    from pathlib import Path
    import subprocess
    import sys

    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Synthetic")
    git(root, "config", "user.email", "synthetic@example.invalid")
    put(root, "pytest.ini", "[pytest]\n")
    put(root, "tests_unit/conftest.py", """
import pytest

@pytest.fixture(scope="session")
def shared():
    return "synthetic"
""")
    put(root, A, """
import pytest

@pytest.mark.parametrize("number", [1, 2, 3])
def test_one(shared, number):
    assert shared and number > 0
""")
    put(root, B, """
import pytest

@pytest.mark.skip(reason="synthetic skip")
def test_skip():
    pass

def test_two(shared):
    assert shared
""")
    put(root, C, "def test_three(): assert True\n")
    head = commit(root, "synthetic real pytest profile")
    checkout = Path(timing.__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(checkout), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
               PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)

    def invoke(label, paths):
        output = tmp_path / (label + ".json")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--rootdir", str(root),
             "-p", "no:cacheprovider", "-p", "tools.issue160_pytest_timing",
             "--issue160-timing-profile", str(output), "--issue160-timing-source", head, *paths],
            cwd=root, env=env, capture_output=True, text=True, timeout=90)
        assert result.returncode == 0, result.stdout + result.stderr
        value = gate.read_json(output)
        timing.validate(value, value["sha256"])
        return value

    original = invoke("baseline", ["tests_unit"])
    assert original["payload"]["collected_item_count"] == 6
    assert original["payload"]["phase_report_counts"] == {"setup": 6, "call": 5, "teardown": 6}
    args = (root, head, original, original["sha256"], 2)
    plan = planned(args)
    assert plan["payload"]["unobserved_default_discovery_candidates"] == []
    actual = []
    for group in plan["payload"]["partitions"]:
        index = group["shard"]
        value = invoke("partition-%d" % index, group["paths"])
        actual.append((index, value, value["sha256"]))
    result = assessed(args, plan, actual)["payload"]
    assert result["all_observed_file_and_phase_denominators_match"]
    assert result["observed_collected_item_count_sum"] == 6
    assert result["matching_denominator_shards"] == [1, 2]
    assert result["maximum_observed_shard_session_wall_us_if_denominators_match"] > 0
    assert not result["same_test_outcomes_established"]
    assert not result["speedup_established"]
    assert git(root, "status", "--porcelain") == ""
