"""Explicit, bounded parallel rehearsal of an already verified local plan.

Only run trusted reviewed tests in independently supplied dedicated clones.
This is an experimental measurement, not a sandbox or CI replacement.
The previous sequential rehearsal is retained separately and independently
verified. Its timings are historical observations, not a controlled
counterfactual for the concurrent experiment.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import time

from . import issue160_advisory_test_balance as balance
from . import issue160_advisory_test_observation as observation
from . import issue160_integration_gate as gate
from . import issue160_local_rehearsal as serial
from . import issue160_local_rehearsal_verify as verification
from . import issue160_private_combined_replay as bundle
from . import issue160_private_test_comparison as compare
from . import issue160_pytest_private_identity as private
from . import issue160_pytest_timing as timing
from . import issue160_rehearsal_checkout as checkout

SCHEMA = "issue160-parallel-local-rehearsal/1"
MANIFEST = "parallel-rehearsal.json"
MAX_PARTITIONS = 8
MAX_WORKERS = 4
MAX_INTERVAL_US = 24 * 60 * 60 * 1_000_000
DERIVED = ("timing-observation.json", "identity-comparison.json")
FLAGS = (
    "parallel_speedup_established", "controlled_performance_comparison_established",
    "full_ci_replacement_authorized", "runtime_execution_attested",
    "independent_runtime_environment_established", "test_semantics_equivalent",
    "clinical_qualification_established",
)
LIMITATIONS = (
    "This authorized experiment executes a previously verified advisory plan in separate trusted local clones.",
    "Distinct checkout roots, private Git directories and regular tracked files are checked; this is not process, network or credential isolation.",
    "The same interpreter and explicit pytest plugin configuration are used for current partitions; historical environment equivalence is not established.",
    "Monotonic process wait windows include process startup and termination; overlapping waits do not measure simultaneous CPU execution.",
    "The experiment window includes dispatch, source checks and retained profile processing, but not preflight or final report reproduction.",
    "The earlier serial baseline and partition timings are historical observations, not a matched controlled speedup estimate.",
    "The private operator key and absolute checkout paths are not retained; keyed identifiers and file paths remain private.",
    "No clinical qualification, equivalent test semantics, or replacement of mandatory full CI is established.",
)


def same(a, b, message):
    serial.same(a, b, message)


def _workers(value, count):
    gate.require(type(count) is int and 2 <= count <= MAX_PARTITIONS,
                 "parallel rehearsal requires two to eight planned partitions")
    gate.require(type(value) is int and 2 <= value <= min(MAX_WORKERS, count),
                 "invalid parallel rehearsal worker limit")
    return value


def _disjoint(paths):
    for index, a in enumerate(paths):
        for b in paths[index+1:]:
            gate.require(a != b and a not in b.parents and b not in a.parents,
                         "parallel rehearsal paths overlap")


def _independent_clone(repository, source, expected):
    root = Path(repository).resolve(strict=True)
    metadata = root / ".git"
    gate.require(metadata.is_dir() and not metadata.is_symlink(),
                 "parallel rehearsal requires an independent clone, not a linked worktree")
    git = gate.Git(root)
    raw = os.fsdecode(git._run("rev-parse", "--git-common-dir").rstrip(b"\n"))
    common = (root / raw).resolve(strict=True)
    same(str(common), str(metadata.resolve(strict=True)), "parallel clone Git directory differs")
    same(checkout.verify(root, source), expected, "parallel clone source boundary differs")
    # Refuse hardlinked worktree files on POSIX. Immutable Git object
    # sharing is not a worktree alias and is outside this check.
    if os.name == "posix":
        for path in git.tree(source):
            file = checkout._path(root, path)
            gate.require(file.stat().st_nlink == 1, "parallel tracked file has hardlink aliases")
    return root


def _checkout_roster(rows, count, source, expected, reference, baseline, target, key):
    gate.require(isinstance(rows, (tuple, list)) and len(rows) == count,
                 "one independent checkout per partition required")
    result = {}
    for item in rows:
        gate.require(isinstance(item, (list, tuple)) and len(item) == 2,
                     "invalid parallel checkout roster row")
        index, path = item
        gate.require(type(index) is int and 1 <= index <= count and index not in result,
                     "invalid or duplicate parallel checkout index")
        supplied = Path(path)
        gate.require(not supplied.is_symlink(), "parallel checkout root must not be a symlink")
        result[index] = supplied.resolve(strict=True)
    _disjoint([reference, baseline, target.resolve(), key.resolve(), *result.values()])
    # Only after the cheap complete path roster passes do native reads.
    for index, root in sorted(result.items()):
        _independent_clone(root, source, expected)
    return result


def _baseline(directory, pin, repository):
    root = Path(directory)
    receipt = verification.verify(root, pin, repository, authorized=True)
    gate.require(receipt["payload"]["all_observed_rehearsal_profiles_match"],
                 "successful verified sequential rehearsal required")
    value = serial._json(bundle._read_regular(root / serial.MANIFEST, verification.MAX_MANIFEST_BYTES))
    p, names = verification._header(value, pin)
    same(serial._budget(root, names), p["members"], "sequential rehearsal members changed")
    gate.require(p["planning_state"] == "planned", "sequential rehearsal lacks advisory plan")
    first = p["runs"][0]
    t, i, _, _ = serial._read_profiles(root / "baseline", p["checkout"]["source_commit"],
                                      p["key_commitment"], first["exit_status"], p["python_version"])
    plan = serial._json(bundle._read_regular(root / "plan.json", gate.MAX_DOC_BYTES))
    balance.verify(plan, p["plan_sha256"], repository, p["checkout"]["source_commit"],
                   t, t["sha256"], p["requested_partition_count"], authorized=True)
    old_timing = serial._json(bundle._read_regular(root / "timing-observation.json", gate.MAX_DOC_BYTES))
    gate.open_envelope(old_timing, observation.SCHEMA, p["timing_observation_sha256"])
    old = old_timing["payload"]
    gate.require(old["all_observed_file_and_phase_denominators_match"],
                 "sequential timing denominators do not match")
    return {
        "manifest": value, "receipt": receipt, "timing": t, "identities": i, "plan": plan,
        "historical_serial_baseline_wall_us": old["baseline_session_wall_us"],
        "historical_sequential_partition_wall_us_sum": old["observed_supplied_shard_wall_us_sum"],
    }


def _interval_us(value):
    return timing._integer(value, MAX_INTERVAL_US, "parallel interval offset")


def _metrics(rows, elapsed, workers):
    elapsed = _interval_us(elapsed)
    events = []
    total = 0
    started = 0
    for row in rows:
        window = row["process_wait_window"]
        if window is None:
            gate.require(row["state"] == "not_started_timeout", "observed process has no wait interval")
            continue
        gate.require(row["state"] != "not_started_timeout", "unstarted process claims wait interval")
        gate.fields(window, ("start_offset_us", "end_offset_us"))
        a, b = _interval_us(window["start_offset_us"]), _interval_us(window["end_offset_us"])
        gate.require(a <= b <= elapsed, "parallel process wait interval outside observation window")
        started += 1
        total += b-a
        if a != b:
            events.extend(((a, 1), (b, -1)))
    active = peak = union = overlap = 0
    previous = 0
    # Half-open intervals: aggregate elapsed area before applying all
    # starts/ends at the next time. Adjacent waits do not overlap.
    from itertools import groupby
    for instant, items in groupby(sorted(events), key=lambda item: item[0]):
        duration = instant-previous
        if active:
            union += duration
        if active >= 2:
            overlap += duration
        active += sum(delta for _, delta in items)
        gate.require(0 <= active <= workers, "parallel process waits exceed worker limit")
        peak = max(peak, active)
        previous = instant
    gate.require(active == 0 and union <= elapsed and overlap <= union <= total,
                 "parallel process wait accounting differs")
    return {
        "experiment_elapsed_us": elapsed, "started_process_count": started,
        "process_wait_us_sum": total, "process_wait_union_us": union,
        "overlapping_process_wait_us": overlap, "peak_overlapping_process_waits": peak,
    }


def _run_partition(root, reference, source, expected, key, commitment, group, worker_root,
                   base_env, origin, deadline, budget):
    index = group["shard"]
    label = "partition-%02d" % index
    scratch = worker_root / label
    scratch.mkdir(mode=0o700)
    env = dict(base_env, TMPDIR=str(scratch), TEMP=str(scratch), TMP=str(scratch))
    window = None

    def runner(command, cwd, run_env, seconds):
        nonlocal window
        start = (time.monotonic_ns()-origin)//1000
        state, status = serial._run(command, cwd, run_env, seconds)
        end = (time.monotonic_ns()-origin)//1000
        window = {"start_offset_us": start, "end_offset_us": end}
        return state, status

    def remaining():
        return (deadline-time.monotonic_ns())/1_000_000_000

    row, values = serial._run_one(reference, source, expected, key, commitment, root,
                                  label, group["paths"], env, remaining, runner=runner,
                                  max_retained_bytes=budget)
    row["process_wait_window"] = window
    return row, values


def _derive(repository, ctx, runs):
    p = ctx["manifest"]["payload"]
    source, count = p["checkout"]["source_commit"], p["requested_partition_count"]
    t, i, plan = ctx["timing"], ctx["identities"], ctx["plan"]
    timed, identities = [], []
    for index, (row, values) in enumerate(runs, 1):
        if values is not None:
            st, si = values[:2]
            timed.append((index, st, st["sha256"]))
            identities.append((index, si, si["sha256"]))
    observed = observation.capture(repository, source, t, t["sha256"], count,
                                   plan, plan["sha256"], timed, authorized=True)
    compared = compare.capture(repository, source, t, t["sha256"], count,
                               plan, plan["sha256"], i, i["sha256"], identities, authorized=True)
    matched = (len(runs) == count and all(row["profiles_reconciled"] for row, _ in runs)
               and observed["payload"]["all_observed_file_and_phase_denominators_match"]
               and compared["payload"]["all_observed_item_and_phase_comparisons_match"])
    return observed, compared, bool(matched)


def _members(rows):
    names = list(DERIVED)
    for row in rows:
        if row["state"] == "completed":
            names.extend(row["label"] + "/" + name for name in serial.PROFILE_NAMES)
    return sorted(names)


def capture(repository, baseline_directory, baseline_pin, key_file, directory,
            checkouts, workers, timeout_seconds, *, authorized=False):
    gate.require(authorized is True, "explicit trusted parallel test execution authorization required")
    reference = Path(repository).resolve(strict=True)
    baseline = Path(baseline_directory).resolve(strict=True)
    gate.require(not Path(baseline_directory).is_symlink(), "private baseline directory must not be a symlink")
    key, commitment = serial._external_key(reference, key_file)
    root = serial._output(directory, reference, key)
    _disjoint([reference, baseline, root.resolve(), key.resolve()])
    seconds = serial._seconds(timeout_seconds)
    ctx = _baseline(baseline, baseline_pin, reference)
    p = ctx["manifest"]["payload"]
    expected, count = p["checkout"], p["requested_partition_count"]
    source = expected["source_commit"]
    workers = _workers(workers, count)
    same(commitment, p["key_commitment"], "parallel identity key differs from sequential baseline")
    same("%d.%d" % sys.version_info[:2], p["python_version"], "parallel Python version differs from baseline")
    clones = _checkout_roster(checkouts, count, source, expected, reference, baseline, root, key)
    root.mkdir(mode=0o700)
    # Reserve room for both derived receipts and manifest. Each worker
    # must stay within its independent retained allocation before writing.
    budget = (serial.MAX_BYTES-2*gate.MAX_DOC_BYTES-verification.MAX_MANIFEST_BYTES)//count
    gate.require(budget > 0, "parallel retained workspace budget unavailable")
    with tempfile.TemporaryDirectory(prefix="issue160-parallel-", dir=str(root.parent)) as scratch:
        worker_root = Path(scratch)
        base_env = serial._environment(worker_root)
        origin = time.monotonic_ns()
        deadline = origin + seconds*1_000_000_000
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_run_partition, root, clones[group["shard"]], source, expected,
                                   key, commitment, group, worker_root, base_env, origin, deadline, budget)
                       for group in ctx["plan"]["payload"]["partitions"]]
            # Read results in plan order, not scheduler completion order.
            runs = [future.result() for future in futures]
        elapsed = (time.monotonic_ns()-origin)//1000
    rows = [row for row, _ in runs]
    metrics = _metrics(rows, elapsed, workers)
    # Check every checkout at the final boundary, including those whose
    # process could not start before the shared deadline.
    for clone in clones.values():
        _independent_clone(clone, source, expected)
    same(private.key_commitment(private.read_private_key(key)), commitment,
         "parallel identity key changed")
    latest = _baseline(baseline, baseline_pin, reference)
    same(latest["receipt"], ctx["receipt"], "sequential baseline changed during parallel experiment")
    observed, compared, matched = _derive(reference, ctx, runs)
    gate.write_json(root / DERIVED[0], observed)
    gate.write_json(root / DERIVED[1], compared)
    result = gate.seal(SCHEMA, {
        "sequential_manifest_sha256": baseline_pin,
        "sequential_verification_sha256": ctx["receipt"]["sha256"],
        "advisory_plan_sha256": ctx["plan"]["sha256"],
        "checkout": expected, "python_version": p["python_version"], "key_commitment": commitment,
        "partition_count": count, "independent_clone_count": count,
        "worker_limit": workers, "requested_process_timeout_seconds": seconds,
        "plugin_autoload_disabled": True, "runs": rows, "metrics": metrics,
        "historical_serial_baseline_wall_us": ctx["historical_serial_baseline_wall_us"],
        "historical_sequential_partition_wall_us_sum": ctx["historical_sequential_partition_wall_us_sum"],
        "timing_observation_sha256": observed["sha256"],
        "identity_comparison_sha256": compared["sha256"],
        "all_observed_parallel_profiles_match": matched,
        "members": serial._budget(root, _members(rows)),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(sum(row["size_bytes"] for row in result["payload"]["members"]) +
                 len(gate.canonical(result))+1 <= serial.MAX_BYTES, "parallel workspace exceeds aggregate budget")
    gate.write_json(root / MANIFEST, result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("repository", "baseline-directory", "baseline-manifest-sha256", "key-file", "directory"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--checkout", nargs=2, action="append", required=True, metavar=("INDEX", "PATH"))
    parser.add_argument("--workers", required=True, type=int)
    parser.add_argument("--timeout-seconds", required=True, type=int)
    parser.add_argument("--confirm-trusted-parallel-test-execution", required=True, action="store_true")
    a = parser.parse_args(argv)
    try:
        gate.require(len(a.checkout) <= MAX_PARTITIONS, "too many parallel checkouts")
        result = capture(a.repository, a.baseline_directory, a.baseline_manifest_sha256, a.key_file,
                         a.directory, [(int(index), path) for index, path in a.checkout], a.workers,
                         a.timeout_seconds, authorized=a.confirm_trusted_parallel_test_execution)
        print(result["sha256"])
        return 0 if result["payload"]["all_observed_parallel_profiles_match"] else 2
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private parallel rehearsal unavailable; no CI equivalence conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
