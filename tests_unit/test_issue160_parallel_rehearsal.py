"""Actual local parallel rehearsals and bounded retained measurement checks."""
import copy
import os
from pathlib import Path
import shutil
import threading
import time

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rehearsal as serial
from tools import issue160_parallel_rehearsal as parallel
from tools import issue160_parallel_rehearsal_verify as verification
from tools import issue160_pytest_private_identity as private
from tests_unit.test_issue160_dependency_branch_audit import commit, git, put
from tests_unit.test_issue160_local_rehearsal import completed, prepared, KEY


def window(start, end, state="completed"):
    return {"state": state, "process_wait_window": (
        None if start is None else {"start_offset_us": start, "end_offset_us": end})}


def test_process_wait_intervals_distinguish_sum_union_and_overlap():
    rows = [window(1, 8), window(4, 12), window(12, 15), window(16, 16),
            window(None, None, "not_started_timeout")]
    assert parallel._metrics(rows, 20, 2) == {
        "experiment_elapsed_us": 20, "started_process_count": 4,
        "process_wait_us_sum": 18, "process_wait_union_us": 14,
        "overlapping_process_wait_us": 4, "peak_overlapping_process_waits": 2,
    }


def test_three_way_overlap_counts_time_once_not_pairs():
    rows = [window(0, 10), window(1, 9), window(2, 8)]
    p = parallel._metrics(rows, 10, 3)
    assert p["process_wait_us_sum"] == 24
    assert p["process_wait_union_us"] == 10
    assert p["overlapping_process_wait_us"] == 8
    assert p["peak_overlapping_process_waits"] == 3


def test_adjacent_waits_are_not_concurrent():
    p = parallel._metrics([window(0, 5), window(5, 10)], 10, 2)
    assert p["peak_overlapping_process_waits"] == 1
    assert p["overlapping_process_wait_us"] == 0
    assert p["process_wait_union_us"] == 10


def test_all_unstarted_waits_remain_distinct_from_zero_duration_process():
    p = parallel._metrics([window(None, None, "not_started_timeout")]*2, 10, 2)
    assert p == {
        "experiment_elapsed_us": 10, "started_process_count": 0, "process_wait_us_sum": 0,
        "process_wait_union_us": 0, "overlapping_process_wait_us": 0,
        "peak_overlapping_process_waits": 0,
    }
    assert parallel._metrics([window(5, 5)], 10, 2)["started_process_count"] == 1


@pytest.mark.parametrize("kind", ["negative", "reversed", "outside", "bool", "missing", "unstarted",
                                  "limit", "extra", "elapsed", "oversized"])
def test_invalid_process_window_accounting_refused(kind):
    rows = [window(1, 5), window(3, 7)]
    elapsed, workers = 10, 2
    if kind == "negative":
        rows[0] = window(-1, 5)
    elif kind == "reversed":
        rows[0] = window(5, 1)
    elif kind == "outside":
        rows[0] = window(1, 11)
    elif kind == "bool":
        rows[0] = window(True, 5)
    elif kind == "missing":
        rows[0] = window(None, None)
    elif kind == "unstarted":
        rows[0]["state"] = "not_started_timeout"
    elif kind == "limit":
        rows.append(window(4, 6))
    elif kind == "extra":
        rows[0]["process_wait_window"]["private_path"] = "/private"
    elif kind == "elapsed":
        elapsed = True
    else:
        elapsed = parallel.MAX_INTERVAL_US+1
    with pytest.raises(ValueError):
        parallel._metrics(rows, elapsed, workers)


@pytest.mark.parametrize("workers,count", [(1, 2), (3, 2), (5, 5), (2, 1), (2, 9),
                                            (True, 2), (2, True), (2.0, 2)])
def test_worker_limits_refused(workers, count):
    with pytest.raises(ValueError):
        parallel._workers(workers, count)


def clone(root, target):
    git(root, "clone", "--local", "--no-hardlinks", str(root), str(target))
    return target


@pytest.fixture
def ready(completed):
    args, value = completed
    root, _, key, baseline, count, seconds = args
    clones = [(index, clone(root, baseline.parent / ("clone-%02d" % index)))
              for index in range(1, count+1)]
    return (root, baseline, value["sha256"], key, baseline.parent / "parallel",
            clones, 2, seconds)


def capture(args):
    return parallel.capture(*args, authorized=True)


def verify(args, value):
    return verification.verify(args[4], value["sha256"], args[0], args[1], args[2], authorized=True)


@pytest.fixture
def captured(ready):
    value = capture(ready)
    assert value["payload"]["all_observed_parallel_profiles_match"], value["payload"]["runs"]
    return ready, value


def test_actual_parallel_partitions_and_recipient_replay_without_worker_clones_or_key(captured, monkeypatch):
    args, value = captured
    reference, baseline, baseline_pin, key, root, clones, workers, seconds = args
    p = value["payload"]
    assert p["sequential_manifest_sha256"] == baseline_pin
    assert p["worker_limit"] == workers
    assert p["partition_count"] == p["independent_clone_count"] == 2
    assert p["requested_process_timeout_seconds"] == seconds
    assert [row["label"] for row in p["runs"]] == ["partition-01", "partition-02"]
    assert all(row["state"] == "completed" and row["profiles_reconciled"] for row in p["runs"])
    assert p["metrics"]["started_process_count"] == 2
    assert 1 <= p["metrics"]["peak_overlapping_process_waits"] <= 2
    assert p["metrics"]["experiment_elapsed_us"] >= p["metrics"]["process_wait_union_us"] > 0
    assert p["historical_serial_baseline_wall_us"] > 0
    assert p["historical_sequential_partition_wall_us_sum"] > 0
    assert p["key_commitment"] == private.key_commitment(KEY)
    assert all(p[key] is False for key in parallel.FLAGS)
    assert len(p["members"]) == 10
    assert [row["path"] for row in p["members"]] == sorted(
        path.relative_to(root).as_posix() for path in root.rglob("*")
        if path.is_file() and path.name != parallel.MANIFEST)
    for path in root.rglob("*"):
        if path.is_file():
            raw = path.read_bytes()
            assert KEY not in raw
            assert b"secret-one" not in raw
            assert str(reference).encode() not in raw
            assert str(clones[0][1]).encode() not in raw
            if os.name == "posix":
                assert path.stat().st_mode & 0o077 == 0
    assert git(reference, "status", "--porcelain", "--ignored") == ""
    for _, clone_root in clones:
        assert git(clone_root, "status", "--porcelain", "--ignored") == ""
        shutil.rmtree(clone_root)
    key.unlink()
    monkeypatch.setattr(serial, "_run", lambda *a: pytest.fail("recipient executed tests"))
    result = verify(args, value)["payload"]
    assert result["retained_members_reproduced"]
    assert result["sequential_baseline_reproduced"]
    assert result["wait_interval_arithmetic_reproduced"]
    assert result["all_observed_parallel_profiles_match"]
    assert not result["original_worker_clones_inspected_by_recipient"]
    assert not result["original_wait_measurement_authenticated"]
    assert not result["private_key_authenticated"]
    assert all(result[key] is False for key in parallel.FLAGS)


def test_executor_really_dispatches_two_worker_calls_concurrently(ready, monkeypatch):
    # This synthetic synchronization asserts concurrency of the bounded
    # runner calls without assuming that OS scheduling produces a
    # particular overlap in the real subprocess regression.
    barrier = threading.Barrier(2)
    observed = []
    lock = threading.Lock()

    def run(command, repository, env, seconds):
        with lock:
            observed.append((repository, env["TMPDIR"], seconds))
        barrier.wait(timeout=10)
        time.sleep(.025)
        return "timeout", None

    monkeypatch.setattr(serial, "_run", run)
    value = capture(ready)
    p = value["payload"]
    assert len(observed) == 2
    assert observed[0][0] != observed[1][0]
    assert observed[0][1] != observed[1][1]
    assert all(row[2] > 0 for row in observed)
    assert p["metrics"]["peak_overlapping_process_waits"] == 2
    assert p["metrics"]["overlapping_process_wait_us"] > 0
    assert p["metrics"]["started_process_count"] == 2
    assert all(row["state"] == "timeout" for row in p["runs"])
    assert len(p["members"]) == 2
    assert not p["all_observed_parallel_profiles_match"]
    assert verify(ready, value)["payload"]["all_observed_parallel_profiles_match"] is False


def test_missing_profile_does_not_publish_unvalidated_bytes(ready, monkeypatch):
    def missing(command, repository, env, seconds):
        path = Path(command[command.index("--issue160-timing-profile")+1])
        path.write_text("unvalidated private output")
        return "completed", 0

    monkeypatch.setattr(serial, "_run", missing)
    value = capture(ready)
    p = value["payload"]
    assert all(row["state"] == "profiles_unavailable" and row["exit_status"] == 0
               for row in p["runs"])
    assert p["metrics"]["started_process_count"] == 2
    assert sorted(path.name for path in ready[4].iterdir()) == sorted(
        [parallel.MANIFEST, *parallel.DERIVED])
    assert not p["all_observed_parallel_profiles_match"]
    assert verify(ready, value)["payload"]["all_observed_parallel_profiles_match"] is False


def test_one_missing_worker_preserves_other_verified_partition(ready, monkeypatch):
    original = serial._run
    first = ready[5][0][1]

    def missing(command, repository, env, seconds):
        if repository == first:
            return "completed", 1
        return original(command, repository, env, seconds)

    monkeypatch.setattr(serial, "_run", missing)
    value = capture(ready)
    p = value["payload"]
    assert [row["state"] for row in p["runs"]] == ["profiles_unavailable", "completed"]
    assert p["runs"][0]["exit_status"] == 1
    assert len(p["members"]) == 6
    assert not p["all_observed_parallel_profiles_match"]
    observed = gate.read_json(ready[4] / "timing-observation.json")["payload"]
    assert observed["missing_profile_shards"] == [1]
    assert verify(ready, value)["payload"]["all_observed_parallel_profiles_match"] is False


def test_expired_worker_deadline_never_starts_subprocess(ready, tmp_path, monkeypatch):
    ctx = parallel._baseline(ready[1], ready[2], ready[0])
    p = ctx["manifest"]["payload"]
    origin = time.monotonic_ns()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    target = tmp_path / "out"
    target.mkdir()
    monkeypatch.setattr(serial, "_run", lambda *a: pytest.fail("expired worker executed tests"))
    row, values = parallel._run_partition(target, ready[5][0][1], p["checkout"]["source_commit"],
        p["checkout"], ready[3], p["key_commitment"], ctx["plan"]["payload"]["partitions"][0],
        scratch, serial._environment(scratch), origin, origin-1, 100000)
    assert row == {"label": "partition-01", "state": "not_started_timeout", "exit_status": None,
                   "profiles_reconciled": False, "process_wait_window": None}
    assert values is None
    assert not list(target.iterdir())


@pytest.mark.parametrize("kind", ["authorization", "pin", "key", "workers", "count", "duplicate_index",
                                  "bool_index", "duplicate_root", "reference_root", "dirty", "output_inside",
                                  "baseline_overlap", "existing"])
def test_parallel_preflight_refuses_invalid_scope_before_any_execution(ready, monkeypatch, kind):
    args = list(ready)
    args[5] = list(args[5])
    if kind == "pin":
        args[2] = "f"*64
    elif kind == "key":
        args[3].write_bytes(bytes(reversed(KEY)))
    elif kind == "workers":
        args[6] = 3
    elif kind == "count":
        args[5].pop()
    elif kind == "duplicate_index":
        args[5][1] = (1, args[5][1][1])
    elif kind == "bool_index":
        args[5][0] = (True, args[5][0][1])
    elif kind == "duplicate_root":
        args[5][1] = (2, args[5][0][1])
    elif kind == "reference_root":
        args[5][1] = (2, args[0])
    elif kind == "dirty":
        put(args[5][1][1], "untracked.txt", "unexpected")
    elif kind == "output_inside":
        args[4] = args[5][0][1] / "forbidden"
    elif kind == "baseline_overlap":
        args[4] = args[1] / "forbidden"
    elif kind == "existing":
        args[4].mkdir()
        (args[4] / "keep").write_text("preserve")
    monkeypatch.setattr(serial, "_run", lambda *a: pytest.fail("invalid preflight executed tests"))
    with pytest.raises(ValueError):
        parallel.capture(*args, authorized=kind != "authorization")
    if kind == "existing":
        assert (args[4] / "keep").read_text() == "preserve"
    else:
        assert not args[4].exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX hardlink check")
def test_independent_clone_refuses_tracked_hardlink_alias(ready, tmp_path):
    root, baseline, pin, _, _, clones, _, _ = ready
    ctx = parallel._baseline(baseline, pin, root)
    expected = ctx["manifest"]["payload"]["checkout"]
    source = expected["source_commit"]
    first = clones[0][1]
    path = first / "tests_unit/test_first.py"
    alias = tmp_path / "external-hardlink"
    os.link(path, alias)
    assert git(first, "status", "--porcelain") == ""
    with pytest.raises(ValueError, match="hardlink aliases"):
        parallel._independent_clone(first, source, expected)


def test_linked_git_worktree_is_not_an_independent_clone(ready):
    root, baseline, pin, _, _, _, _, _ = ready
    ctx = parallel._baseline(baseline, pin, root)
    expected = ctx["manifest"]["payload"]["checkout"]
    source = expected["source_commit"]
    linked = baseline.parent / "linked"
    git(root, "worktree", "add", "--detach", str(linked), source)
    try:
        with pytest.raises(ValueError, match="independent clone"):
            parallel._independent_clone(linked, source, expected)
    finally:
        git(root, "worktree", "remove", str(linked))


def test_worker_source_drift_refuses_final_manifest(ready, monkeypatch):
    first = ready[5][0][1]

    def dirty(command, repository, env, seconds):
        if repository == first:
            put(repository, "unexpected.txt", "modified")
        return "completed", 0

    monkeypatch.setattr(serial, "_run", dirty)
    with pytest.raises(ValueError):
        capture(ready)
    assert not (ready[4] / parallel.MANIFEST).exists()


def reseal(value, edit):
    p = copy.deepcopy(value["payload"])
    edit(p)
    return gate.seal(parallel.SCHEMA, p)


@pytest.mark.parametrize("kind", ["worker_limit", "clone_count", "interval", "metric", "authority",
                                  "run_order", "member_path", "missing_pin", "unstarted", "extra"])
def test_resealed_manifest_header_rejects_inconsistent_observations(captured, kind):
    _, value = captured

    def edit(p):
        if kind == "worker_limit":
            p["worker_limit"] = 1
        elif kind == "clone_count":
            p["independent_clone_count"] += 1
        elif kind == "interval":
            p["runs"][0]["process_wait_window"]["end_offset_us"] = p["metrics"]["experiment_elapsed_us"]+1
        elif kind == "metric":
            p["metrics"]["process_wait_us_sum"] += 1
        elif kind == "authority":
            p["full_ci_replacement_authorized"] = True
        elif kind == "run_order":
            p["runs"].reverse()
        elif kind == "member_path":
            p["members"][0]["path"] = "../outside"
        elif kind == "missing_pin":
            p["sequential_verification_sha256"] = None
        elif kind == "unstarted":
            p["runs"][0]["process_wait_window"] = None
        else:
            p["unexpected"] = True

    forged = reseal(value, edit)
    with pytest.raises(ValueError):
        verification._header(forged, forged["sha256"])


@pytest.mark.parametrize("kind", ["extra", "missing", "bytes", "manifest", "pin", "baseline_pin", "nested", "symlink"])
def test_parallel_workspace_tampering_refused(captured, monkeypatch, kind):
    args, value = captured
    root = args[4]
    target = root / "partition-01/events.xml"
    pin, baseline_pin = value["sha256"], args[2]
    if kind == "extra":
        (root / "unexpected.json").write_text("{}")
    elif kind == "missing":
        target.unlink()
    elif kind == "bytes":
        target.write_bytes(target.read_bytes()+b" ")
    elif kind == "manifest":
        path = root / parallel.MANIFEST
        path.write_bytes(path.read_bytes()+b" ")
    elif kind == "pin":
        pin = "f"*64
    elif kind == "baseline_pin":
        baseline_pin = "f"*64
    elif kind == "nested":
        (target.parent / "secret.txt").write_text("unexpected")
    else:
        target.unlink()
        try:
            target.symlink_to(root / "partition-02/events.xml")
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
    monkeypatch.setattr(serial, "_run", lambda *a: pytest.fail("recipient executed tests"))
    with pytest.raises(ValueError):
        verification.verify(root, pin, args[0], args[1], baseline_pin, authorized=True)


@pytest.mark.parametrize("field", ["historical_serial_baseline_wall_us",
                                   "historical_sequential_partition_wall_us_sum",
                                   "all_observed_parallel_profiles_match"])
def test_resealed_claims_must_reproduce_from_independently_pinned_inputs(captured, field):
    args, value = captured
    def edit(p):
        p[field] = False if field == "all_observed_parallel_profiles_match" else p[field]+1
    forged = reseal(value, edit)
    (args[4] / parallel.MANIFEST).write_bytes(gate.canonical(forged)+b"\n")
    with pytest.raises(ValueError, match="differs"):
        verify(args, forged)


def test_resealed_derived_profile_pin_does_not_replace_native_reproduction(captured):
    args, value = captured
    path = args[4] / "identity-comparison.json"
    original = gate.read_json(path)
    p = copy.deepcopy(original["payload"])
    p["all_observed_item_and_phase_comparisons_match"] = False
    forged_comparison = gate.seal(original["schema"], p)
    path.write_bytes(gate.canonical(forged_comparison)+b"\n")

    def edit(p):
        p["identity_comparison_sha256"] = forged_comparison["sha256"]
        p["members"] = serial._budget(args[4], [row["path"] for row in p["members"]])

    forged = reseal(value, edit)
    (args[4] / parallel.MANIFEST).write_bytes(gate.canonical(forged)+b"\n")
    with pytest.raises(ValueError, match="pin differs"):
        verify(args, forged)


def test_parallel_cli_and_recipient_output_boundary(ready, tmp_path, capsys):
    args = ready
    root, baseline, pin, key, target, clones, workers, seconds = args
    command = ["--repository", str(root), "--baseline-directory", str(baseline),
               "--baseline-manifest-sha256", pin, "--key-file", str(key), "--directory", str(target),
               "--workers", str(workers), "--timeout-seconds", str(seconds),
               "--confirm-trusted-parallel-test-execution"]
    for index, clone_root in clones:
        command += ["--checkout", str(index), str(clone_root)]
    assert parallel.main(command) == 0
    value = gate.read_json(target / parallel.MANIFEST)
    assert capsys.readouterr().out.strip() == value["sha256"]
    key.unlink()
    output = tmp_path / "parallel-verification.json"
    command = ["--repository", str(root), "--baseline-directory", str(baseline),
               "--baseline-manifest-sha256", pin, "--directory", str(target),
               "--manifest-sha256", value["sha256"], "--confirm-private-custody"]
    assert verification.main([*command, "--output", str(output)]) == 0
    assert gate.read_json(output) == verify(args, value)
    assert verification.main([*command, "--output", str(target / "forbidden.json")]) == 2
    assert verification.main([*command, "--output", str(baseline / "forbidden.json")]) == 2
    assert verification.main([*command, "--output", str(output)]) == 2
