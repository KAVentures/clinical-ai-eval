"""Verify retained parallel rehearsal observations without executing tests.

The recipient needs the independently pinned prior sequential workspace
and its exact reference checkout. The original worker clones and key are
not needed. Relative process wait windows are retained assertions:
their arithmetic is reproducible, but their measurement is not attested.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_integration_gate as gate
from . import issue160_local_rehearsal as serial
from . import issue160_local_rehearsal_verify as verification
from . import issue160_parallel_rehearsal as parallel
from . import issue160_private_combined_replay as bundle
from . import issue160_pytest_timing as timing

SCHEMA = "issue160-parallel-local-rehearsal-verification/1"


def same(a, b, message):
    serial.same(a, b, message)


def _header(value, pin):
    p = gate.open_envelope(value, parallel.SCHEMA, pin)
    gate.fields(p, ("sequential_manifest_sha256", "sequential_verification_sha256",
                    "advisory_plan_sha256", "checkout", "python_version", "key_commitment",
                    "partition_count", "independent_clone_count", "worker_limit",
                    "requested_process_timeout_seconds", "plugin_autoload_disabled", "runs", "metrics",
                    "historical_serial_baseline_wall_us", "historical_sequential_partition_wall_us_sum",
                    "timing_observation_sha256", "identity_comparison_sha256",
                    "all_observed_parallel_profiles_match", "members", "private_custody_required",
                    *parallel.FLAGS, "limitations"))
    for key in ("sequential_manifest_sha256", "sequential_verification_sha256", "advisory_plan_sha256",
                "key_commitment", "timing_observation_sha256", "identity_comparison_sha256"):
        gate._digest(p[key])
    count = p["partition_count"]
    workers = parallel._workers(p["worker_limit"], count)
    same(p["independent_clone_count"], count, "parallel clone denominator differs")
    serial._seconds(p["requested_process_timeout_seconds"])
    timing._version(p["python_version"])
    c = p["checkout"]
    gate.fields(c, ("source_commit", "source_tree_sha256", "object_format", "tracked_file_count",
                    "tracked_raw_byte_count"))
    gate._oid(c["source_commit"], c["object_format"])
    gate._digest(c["source_tree_sha256"])
    timing._integer(c["tracked_file_count"], gate.MAX_PATHS, "tracked file count")
    timing._integer(c["tracked_raw_byte_count"], serial.checkout.MAX_CHECKOUT_BYTES, "tracked byte count")
    gate.require(c["tracked_file_count"] > 0, "empty parallel checkout roster")
    gate.require(p["plugin_autoload_disabled"] is True and p["private_custody_required"] is True
                 and all(p[key] is False for key in parallel.FLAGS),
                 "parallel manifest claims unestablished authority")
    gate.require(type(p["all_observed_parallel_profiles_match"]) is bool, "invalid parallel comparison flag")
    same(p["limitations"], list(parallel.LIMITATIONS), "parallel limitations differ")
    timing._integer(p["historical_serial_baseline_wall_us"], timing.MAX_DURATION_US, "historical baseline time")
    timing._integer(p["historical_sequential_partition_wall_us_sum"], count*timing.MAX_DURATION_US,
                    "historical sequential partition time sum")
    rows = p["runs"]
    gate.require(isinstance(rows, list) and len(rows) == count, "parallel run roster differs")
    for index, row in enumerate(rows, 1):
        gate.require(isinstance(row, dict) and "process_wait_window" in row, "missing process wait observation")
        verification._run_row({key: value for key, value in row.items() if key != "process_wait_window"},
                              "partition-%02d" % index)
    metrics = p["metrics"]
    gate.fields(metrics, ("experiment_elapsed_us", "started_process_count", "process_wait_us_sum",
                          "process_wait_union_us", "overlapping_process_wait_us", "peak_overlapping_process_waits"))
    same(metrics, parallel._metrics(rows, metrics["experiment_elapsed_us"], workers),
         "parallel wait window accounting differs")
    names = parallel._members(rows)
    members = p["members"]
    gate.require(isinstance(members, list) and len(members) == len(names), "parallel member roster differs")
    for row in members:
        gate.fields(row, ("path", "size_bytes", "sha256"))
        gate.require(type(row["size_bytes"]) is int and 0 < row["size_bytes"] <= gate.MAX_DOC_BYTES+1,
                     "invalid parallel member size")
        gate._digest(row["sha256"])
    same([row["path"] for row in members], names, "parallel member paths differ")
    gate.require(sum(row["size_bytes"] for row in members)+len(gate.canonical(value))+1 <= serial.MAX_BYTES,
                 "parallel workspace exceeds aggregate budget")
    return p, names


def _check_baseline(p, ctx):
    manifest = ctx["manifest"]
    old = manifest["payload"]
    same(p["sequential_manifest_sha256"], manifest["sha256"], "parallel sequential manifest pin differs")
    same(p["sequential_verification_sha256"], ctx["receipt"]["sha256"], "parallel baseline verification differs")
    same(p["advisory_plan_sha256"], ctx["plan"]["sha256"], "parallel advisory plan differs")
    same(p["partition_count"], old["requested_partition_count"], "parallel partition count differs")
    for key in ("checkout", "python_version", "key_commitment"):
        same(p[key], old[key], "parallel baseline scope differs")
    for key in ("historical_serial_baseline_wall_us", "historical_sequential_partition_wall_us_sum"):
        same(p[key], ctx[key], "parallel historical time observation differs")


def _project(repository, root, value, p, ctx):
    _check_baseline(p, ctx)
    runs = []
    for row in p["runs"]:
        run = {key: item for key, item in row.items() if key != "process_wait_window"}
        values = verification._replay_run(root, run, p)
        runs.append((row, values))
    observed, compared, matched = parallel._derive(repository, ctx, runs)
    same(p["timing_observation_sha256"], observed["sha256"], "parallel timing observation pin differs")
    same(p["identity_comparison_sha256"], compared["sha256"], "parallel identity comparison pin differs")
    for name, result in zip(parallel.DERIVED, (observed, compared)):
        raw = bundle._read_regular(root / name, gate.MAX_DOC_BYTES)
        same(serial._json(raw), result, "parallel derived observation does not reproduce")
    same(p["all_observed_parallel_profiles_match"], matched, "parallel overall observation flag differs")
    return gate.seal(SCHEMA, {
        "parallel_manifest_sha256": value["sha256"],
        "sequential_manifest_sha256": p["sequential_manifest_sha256"],
        "sequential_verification_sha256": p["sequential_verification_sha256"],
        "checkout": p["checkout"],
        "retained_members_reproduced": True, "sequential_baseline_reproduced": True,
        "derived_observations_reproduced": True, "wait_interval_arithmetic_reproduced": True,
        "all_observed_parallel_profiles_match": matched,
        "metrics": p["metrics"],
        "original_worker_clones_inspected_by_recipient": False,
        "original_wait_measurement_authenticated": False,
        "test_execution_repeated": False, "private_key_authenticated": False,
        "private_custody_required": True, **dict.fromkeys(parallel.FLAGS, False),
        "limitations": list(parallel.LIMITATIONS),
    })


def verify(directory, pin, repository, baseline_directory, baseline_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private parallel rehearsal custody authorization required")
    root, baseline = Path(directory), Path(baseline_directory)
    gate.require(root.is_dir() and not root.is_symlink() and baseline.is_dir() and not baseline.is_symlink(),
                 "private parallel and sequential workspace directories required")
    parallel._disjoint([root.resolve(strict=True), baseline.resolve(strict=True),
                        Path(repository).resolve(strict=True)])
    value = serial._json(bundle._read_regular(root / parallel.MANIFEST, verification.MAX_MANIFEST_BYTES))
    p, names = _header(value, pin)
    same(p["sequential_manifest_sha256"], baseline_pin, "independent sequential pin differs")
    verification._roster(root, names, manifest=parallel.MANIFEST)
    same(serial._budget(root, names), p["members"], "parallel member commitments differ")
    ctx = parallel._baseline(baseline, baseline_pin, repository)
    result = _project(repository, root, value, p, ctx)
    verification._roster(root, names, manifest=parallel.MANIFEST)
    same(serial._budget(root, names), p["members"], "parallel members changed during replay")
    same(serial._json(bundle._read_regular(root / parallel.MANIFEST, verification.MAX_MANIFEST_BYTES)),
         value, "parallel manifest changed during replay")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("directory", "manifest-sha256", "repository", "baseline-directory",
                "baseline-manifest-sha256", "output"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--confirm-private-custody", required=True, action="store_true")
    a = parser.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository, a.directory, a.baseline_directory)
        result = verify(a.directory, a.manifest_sha256, a.repository, a.baseline_directory,
                        a.baseline_manifest_sha256, authorized=a.confirm_private_custody)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private parallel rehearsal verification unavailable; no execution equivalence conclusion.",
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
