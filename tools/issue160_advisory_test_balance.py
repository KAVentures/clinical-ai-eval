"""Plan advisory whole-file test balancing from one pinned timing profile.

This tool does not run pytest, change CI requirements, or certify that
the observed selection was exhaustive. Keep the existing serial full
suite until independent testing establishes that partitioned execution
preserves collection, outcomes, shared fixtures and release gates.
"""
from __future__ import annotations

import argparse
import heapq
from pathlib import PurePosixPath
import sys

from . import issue160_integration_gate as gate
from . import issue160_pytest_timing as timing
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-advisory-test-balance/1"
MAX_SHARDS = 32
FLAGS = tuple(sorted(set(timing.FLAGS) | {
    "parallel_execution_performed",
    "full_suite_replacement_authorized",
    "independent_shard_execution_established",
    "timing_source_execution_attested",
    "selection_equivalence_established",
    "performance_improvement_measured",
}))
LIMITATIONS = (
    "This is an advisory partition of an observed successful serial selection, not a CI execution manifest.",
    "The source commit label and every observed file path are bound to an exact local Git object tree.",
    "A filename matching pytest's default patterns is only a discovery candidate, not proof it contains collected tests.",
    "Files absent from the observed selection remain visible as unobserved discovery candidates.",
    "The longest-processing-time heuristic uses observed per-file summed phase durations, not future runner wall time.",
    "Session setup, collection, shared fixtures, caches, runner capacity and contention may change after partitioning.",
    "No tests are executed, no selected-file outcome is asserted and no full integration requirement is waived.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _shard_count(value):
    gate.require(type(value) is int and 1 <= value <= MAX_SHARDS, "invalid advisory shard count")
    return value


def _complete(p):
    gate.require(p["collection_finished"] is True and p["pytest_exit_status"] == 0
                 and p["deselected_item_count"] == 0 and p["collection_error_report_count"] == 0,
                 "advisory planning requires successful observed collection and execution without deselection")
    gate.require(p["unlocated"] == timing._empty(None), "unlocated items or phase reports prevent advisory planning")
    gate.require(p["files"] and p["collected_item_count"] > 0, "observed nonempty file selection required")
    for row in p["files"]:
        n = row["collected_item_count"]
        counts = row["phase_report_counts"]
        gate.require(n > 0 and counts["setup"] == counts["teardown"] == n and counts["call"] <= n,
                     "observed file phase reports do not reconcile with collected items")
    # This does not detect every repeated run or deselection mechanism.
    # In particular, a successful explicit subset can have no deselections.
    # Never label this as a full-suite profile.


def _discovery_candidate(path, entry):
    name = PurePosixPath(path).name
    return (path.startswith("tests_unit/") and path.endswith(".py")
            and (name.startswith("test_") or name.endswith("_test.py"))
            and entry["type"] == "blob" and entry["mode"] in ("100644", "100755"))


def _observed_files(p, tree):
    files = []
    for row in p["files"]:
        path = row["path"]
        entry = tree.get(path)
        gate.require(entry is not None and entry["type"] == "blob"
                     and entry["mode"] in ("100644", "100755"),
                     "observed timing file not a tracked regular source blob")
        files.append({
            "path": path,
            "source_entry": entry,
            "collected_item_count": row["collected_item_count"],
            "phase_report_counts": row["phase_report_counts"],
            "phase_duration_us": row["phase_duration_us"],
            "observed_weight_us": sum(row["phase_duration_us"].values()),
        })
    return files


def _allocate(files, count):
    """Stable LPT allocation, with collected counts and shard ID as tie-breaks."""
    groups = [[] for _ in range(count)]
    queue = [(0, 0, index) for index in range(count)]
    heapq.heapify(queue)
    ordered = sorted(files, key=lambda row: (-row["observed_weight_us"], -row["collected_item_count"], row["path"]))
    for row in ordered:
        weight, items, index = heapq.heappop(queue)
        groups[index].append(row)
        heapq.heappush(queue, (weight + row["observed_weight_us"],
                               items + row["collected_item_count"], index))
    rows = []
    for index, group in enumerate(groups, 1):
        # Execution ordering is not prescribed. A lexical path roster
        # makes the partition deterministic and easy to compare.
        group = sorted(group, key=lambda row: row["path"])
        rows.append({
            "shard": index,
            "file_count": len(group),
            "collected_item_count": sum(row["collected_item_count"] for row in group),
            "observed_weight_us": sum(row["observed_weight_us"] for row in group),
            "paths": [row["path"] for row in group],
        })
    return rows


def capture(repository, source_commit, value, pin, shard_count, *, authorized=False):
    gate.require(authorized is True, "explicit private timing plan authorization required")
    count = _shard_count(shard_count)
    p = timing.validate(value, pin)
    _complete(p)
    same(p["source_commit_label"], timing._source(source_commit), "timing source commit label differs")
    gate.require(source_commit is not None, "exact source commit required for timing plan")
    gate.require(count <= len(p["files"]), "advisory shard count exceeds observed files")
    git = gate.Git(repository)
    commit = git.commit(source_commit)
    tree = git.tree(commit)
    files = _observed_files(p, tree)
    observed = {row["path"] for row in files}
    candidates = sorted(path for path, entry in tree.items() if _discovery_candidate(path, entry))
    unobserved = sorted(set(candidates) - observed)
    outside_default = sorted(observed - set(candidates))
    groups = _allocate(files, count)
    same(sorted(path for group in groups for path in group["paths"]), sorted(observed),
         "advisory partition does not preserve exact observed file roster")
    gate.require(all(group["file_count"] > 0 for group in groups), "empty advisory partition")
    weight = sum(row["observed_weight_us"] for row in files)
    same(weight, p["summed_phase_duration_us"], "advisory total timing weight differs")
    same(sum(group["observed_weight_us"] for group in groups), weight, "advisory shard weights differ")
    same(sum(group["collected_item_count"] for group in groups), p["collected_item_count"],
         "advisory shard collected denominator differs")
    largest = max(row["observed_weight_us"] for row in files)
    lower = max(largest, (weight + count - 1) // count)
    maximum = max(group["observed_weight_us"] for group in groups)
    gate.require(lower <= maximum <= weight, "advisory partition bound differs")
    result = gate.seal(SCHEMA, {
        "timing_profile_sha256": pin,
        "source_commit": commit,
        "source_tree_sha256": gate._tree_digest(tree),
        "object_format": git.object_format,
        "python_version": p["python_version"],
        "observed_file_count": len(files),
        "observed_collected_item_count": p["collected_item_count"],
        "observed_session_wall_us": p["session_wall_us"],
        "observed_summed_phase_duration_us": weight,
        "default_discovery_candidate_count": len(candidates),
        "unobserved_default_discovery_candidates": unobserved,
        "observed_paths_outside_default_patterns": outside_default,
        "largest_observed_file_weight_us": largest,
        "idealized_lower_bound_us": lower,
        "largest_partition_weight_us": maximum,
        "partition_count": count,
        "partition_heuristic": "longest_observed_file_first",
        "files": files,
        "partitions": groups,
        "private_custody_required": True,
        "advisory_only": True,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "advisory plan exceeds document budget")
    return result


def verify(report, report_pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private timing plan authorization required")
    gate.open_envelope(report, SCHEMA, report_pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "advisory timing plan does not reproduce")
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "source-commit", "timing-profile", "timing-profile-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--shards", required=True, type=int)
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
        if action == "verify":
            command.add_argument("--plan", required=True)
            command.add_argument("--plan-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        inputs = (a.repository, a.source_commit, gate.read_json(a.timing_profile),
                  a.timing_profile_sha256, a.shards)
        auth = a.confirm_private_custody
        value = (capture(*inputs, authorized=auth) if a.action == "capture" else
                 verify(gate.read_json(a.plan), a.plan_sha256, *inputs, authorized=auth))
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private advisory timing plan unavailable; no CI equivalence conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
