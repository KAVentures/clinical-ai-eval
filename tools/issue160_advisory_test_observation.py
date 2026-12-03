"""Assess observed shard timing profiles against a pinned advisory plan.

The file and phase denominators are deliberately narrower than test
identity, outcomes or full integration equivalence. Equal denominators
cannot prove that the same tests were selected or passed. This module
does not run, schedule or authorize shard execution.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_advisory_test_balance as balance
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_pytest_timing as timing

SCHEMA = "issue160-advisory-test-balance-observation/1"
MAX_SUPPLIED_PROFILE_BYTES = 64 * 1024 * 1024
MAX_SUPPLIED_FILE_REFERENCES = 2 * timing.MAX_FILES
FLAGS = tuple(sorted(set(balance.FLAGS) | {
    "actual_parallel_wall_time_measured",
    "speedup_established",
    "same_test_identities_established",
    "same_test_outcomes_established",
}))
LIMITATIONS = (
    "Each supplied profile is validated against its independent pin and the exact advisory source/environment label.",
    "Missing profiles remain unavailable. A failed, incomplete, deselected or unlocated observation cannot establish matching denominators.",
    "File membership, collected item counts and phase report counts are checked separately; no test identity or outcome equivalence follows.",
    "The maximum observed shard session time is not measured parallel wall time and ignores scheduling, setup and runner contention.",
    "No duration comparison is treated as a measured speedup or an authorization to replace the full CI suite.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _index(rows, key):
    out = {}
    for row in rows:
        item = row[key]
        gate.require(item not in out, "duplicate advisory observation index")
        out[item] = row
    return out


def _profile_roster(plan, supplied):
    gate.require(isinstance(supplied, (list, tuple)) and len(supplied) <= plan["partition_count"],
                 "invalid shard profile roster")
    result = {}
    total_bytes = total_files = 0
    for item in supplied:
        gate.require(isinstance(item, (list, tuple)) and len(item) == 3,
                     "invalid shard profile entry")
        index, value, pin = item
        gate.require(type(index) is int and 1 <= index <= plan["partition_count"] and index not in result,
                     "invalid or duplicate shard index")
        p = timing.validate(value, pin)
        total_bytes += len(gate.canonical(value))
        total_files += len(p["files"])
        gate.require(total_bytes <= MAX_SUPPLIED_PROFILE_BYTES and
                     total_files <= MAX_SUPPLIED_FILE_REFERENCES,
                     "aggregate supplied timing profile budget exceeded")
        same(p["source_commit_label"], plan["source_commit"], "shard profile source differs")
        same(p["python_version"], plan["python_version"], "shard profile environment differs")
        result[index] = (pin, p)
    return result


def _file(expected, observed):
    matched = expected["collected_item_count"] == observed["collected_item_count"]
    phases = expected["phase_report_counts"] == observed["phase_report_counts"]
    return {
        "path": expected["path"],
        "expected_collected_item_count": expected["collected_item_count"],
        "observed_collected_item_count": observed["collected_item_count"],
        "collected_item_count_matches": matched,
        "expected_phase_report_counts": expected["phase_report_counts"],
        "observed_phase_report_counts": observed["phase_report_counts"],
        "phase_report_counts_match": phases,
        "expected_phase_duration_us": expected["phase_duration_us"],
        "observed_phase_duration_us": observed["phase_duration_us"],
        "phase_duration_delta_us": (
            {phase: observed["phase_duration_us"][phase] - expected["phase_duration_us"][phase]
             for phase in timing.PHASES} if matched and phases else None),
    }


def _row(partition, expected_files, observation):
    index = partition["shard"]
    expected = partition["paths"]
    if observation is None:
        return {
            "shard": index, "profile_sha256": None, "profile_state": "not_supplied",
            "expected_paths": expected, "observed_paths": None,
            "missing_expected_paths": None, "unexpected_paths": None,
            "expected_collected_item_count": partition["collected_item_count"],
            "observed_collected_item_count": None,
            "expected_weight_us": partition["observed_weight_us"],
            "observed_summed_phase_duration_us": None, "observed_session_wall_us": None,
            "pytest_exit_status": None, "collection_finished": None,
            "deselected_item_count": None, "collection_error_report_count": None,
            "unlocated": None, "file_observations": [],
            "blockers": ["profile_not_supplied"],
            "observed_file_and_phase_denominators_match": False,
        }
    pin, p = observation
    observed = _index(p["files"], "path")
    missing, extra = sorted(set(expected) - set(observed)), sorted(set(observed) - set(expected))
    rows = [_file(expected_files[path], observed[path]) for path in expected if path in observed]
    blockers = []
    if not p["collection_finished"]:
        blockers.append("collection_not_finished")
    if p["pytest_exit_status"] != 0:
        blockers.append("nonzero_pytest_exit_status")
    if p["deselected_item_count"]:
        blockers.append("deselection_observed")
    if p["collection_error_report_count"]:
        blockers.append("collection_errors_observed")
    if p["unlocated"] != timing._empty(None):
        blockers.append("unlocated_observations")
    if missing:
        blockers.append("missing_expected_files")
    if extra:
        blockers.append("unexpected_files")
    if any(not row["collected_item_count_matches"] for row in rows):
        blockers.append("file_collected_item_count_differs")
    if any(not row["phase_report_counts_match"] for row in rows):
        blockers.append("file_phase_report_counts_differ")
    if p["collected_item_count"] != partition["collected_item_count"]:
        blockers.append("partition_collected_item_count_differs")
    return {
        "shard": index, "profile_sha256": pin, "profile_state": "supplied",
        "expected_paths": expected, "observed_paths": sorted(observed),
        "missing_expected_paths": missing, "unexpected_paths": extra,
        "expected_collected_item_count": partition["collected_item_count"],
        "observed_collected_item_count": p["collected_item_count"],
        "expected_weight_us": partition["observed_weight_us"],
        "observed_summed_phase_duration_us": p["summed_phase_duration_us"],
        "observed_session_wall_us": p["session_wall_us"],
        "pytest_exit_status": p["pytest_exit_status"], "collection_finished": p["collection_finished"],
        "deselected_item_count": p["deselected_item_count"],
        "collection_error_report_count": p["collection_error_report_count"],
        "unlocated": p["unlocated"], "file_observations": rows, "blockers": blockers,
        "observed_file_and_phase_denominators_match": not blockers,
    }


def capture(repository, source_commit, baseline, baseline_pin, shard_count, plan, plan_pin,
            supplied, *, authorized=False):
    gate.require(authorized is True, "explicit private timing observation authorization required")
    verified = balance.verify(plan, plan_pin, repository, source_commit, baseline, baseline_pin,
                              shard_count, authorized=True)
    p = verified["payload"]
    observations = _profile_roster(p, supplied)
    files = _index(p["files"], "path")
    rows = [_row(partition, files, observations.get(partition["shard"])) for partition in p["partitions"]]
    available = [row for row in rows if row["profile_state"] == "supplied"]
    matched = [row["shard"] for row in rows if row["observed_file_and_phase_denominators_match"]]
    complete = len(matched) == len(rows)
    coverage = {}
    for row in available:
        for path in row["observed_paths"]:
            coverage.setdefault(path, []).append(row["shard"])
    duplicate = [{"path": path, "shards": indices} for path, indices in sorted(coverage.items()) if len(indices) > 1]
    result = gate.seal(SCHEMA, {
        "timing_profile_sha256": baseline_pin,
        "advisory_plan_sha256": plan_pin,
        "source_commit": p["source_commit"],
        "source_tree_sha256": p["source_tree_sha256"],
        "python_version": p["python_version"],
        "expected_partition_count": len(rows),
        "supplied_profile_count": len(available),
        "missing_profile_shards": [row["shard"] for row in rows if row["profile_state"] == "not_supplied"],
        "matching_denominator_shards": matched,
        "all_observed_file_and_phase_denominators_match": complete,
        "duplicate_observed_file_paths": duplicate,
        "expected_collected_item_count": p["observed_collected_item_count"],
        "observed_collected_item_count_sum": sum(row["observed_collected_item_count"] for row in available),
        "baseline_session_wall_us": p["observed_session_wall_us"],
        "baseline_summed_phase_duration_us": p["observed_summed_phase_duration_us"],
        "observed_supplied_shard_wall_us_sum": sum(row["observed_session_wall_us"] for row in available),
        "observed_supplied_shard_phase_us_sum": sum(row["observed_summed_phase_duration_us"] for row in available),
        "maximum_observed_shard_session_wall_us_if_denominators_match": (
            max(row["observed_session_wall_us"] for row in available) if complete else None),
        "shards": rows,
        "private_custody_required": True,
        "advisory_only": True,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "advisory timing observation exceeds document budget")
    return result


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private timing observation authorization required")
    gate.open_envelope(value, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(value, result, "advisory timing observation does not reproduce")
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "source-commit", "timing-profile", "timing-profile-sha256",
                    "plan", "plan-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--shards", required=True, type=int)
        command.add_argument("--shard-profile", action="append", nargs=3, default=[],
                             metavar=("INDEX", "FILE", "SHA256"))
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
        if action == "verify":
            command.add_argument("--observation", required=True)
            command.add_argument("--observation-sha256", required=True)
    return p


def _read_supplied(rows):
    gate.require(len(rows) <= balance.MAX_SHARDS, "too many supplied shard profiles")
    total = 0
    supplied = []
    for index, path, pin in rows:
        remaining = MAX_SUPPLIED_PROFILE_BYTES - total
        gate.require(remaining > 0, "aggregate supplied timing profile budget exceeded")
        raw = bundle._read_regular(path, min(timing.MAX_PROFILE_BYTES + 1, remaining))
        total += len(raw)
        supplied.append((int(index), bundle._json(raw), pin))
    return supplied


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        supplied = _read_supplied(a.shard_profile)
        inputs = (a.repository, a.source_commit, gate.read_json(a.timing_profile),
                  a.timing_profile_sha256, a.shards, gate.read_json(a.plan), a.plan_sha256, supplied)
        auth = a.confirm_private_custody
        value = (capture(*inputs, authorized=auth) if a.action == "capture" else
                 verify(gate.read_json(a.observation), a.observation_sha256, *inputs, authorized=auth))
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private advisory timing observation unavailable; no CI equivalence conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
