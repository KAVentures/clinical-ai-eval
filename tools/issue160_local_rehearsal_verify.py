"""Verify the exact retained local rehearsal workspace without running tests.

A verified receipt establishes internal consistency and source-bound
reproduction of the derived observations. It does not authenticate the
original subprocess, timing, identity key, or clinical validity.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_advisory_test_balance as balance
from . import issue160_advisory_test_observation as observation
from . import issue160_integration_gate as gate
from . import issue160_local_rehearsal as rehearsal
from . import issue160_private_combined_replay as bundle
from . import issue160_private_test_comparison as compare
from . import issue160_pytest_timing as timing
from . import issue160_rehearsal_checkout as checkout

SCHEMA = "issue160-local-rehearsal-verification/1"
MAX_MANIFEST_BYTES = 256 * 1024
BASE_FIELDS = ("label", "state", "exit_status", "profiles_reconciled")
COMPLETE_FIELDS = (*BASE_FIELDS, "timing_sha256", "identity_sha256", "reconciliation_sha256")
DERIVED = ("plan.json", "timing-observation.json", "identity-comparison.json")
STATES = ("completed", "profiles_unavailable", "timeout", "not_started_timeout")
PLANNING = ("planned", "baseline_profiles_unavailable", "baseline_not_reconciled",
            "partition_count_exceeds_observed_files")


def same(a, b, message):
    rehearsal.same(a, b, message)


def _run_row(row, label):
    gate.require(isinstance(row, dict), "invalid rehearsal run row")
    gate.require(row.get("state") in STATES, "unsupported rehearsal run state")
    complete = row["state"] == "completed"
    gate.fields(row, COMPLETE_FIELDS if complete else BASE_FIELDS)
    same(row["label"], label, "rehearsal run order differs")
    gate.require(type(row["profiles_reconciled"]) is bool, "invalid rehearsal reconciliation flag")
    if row["state"] in ("timeout", "not_started_timeout"):
        gate.require(row["exit_status"] is None, "timeout claims process exit status")
    else:
        status = row["exit_status"]
        gate.require(type(status) is int and -255 <= status <= 255, "invalid observed process status")
    if complete:
        gate.require(0 <= row["exit_status"] <= 255, "complete run has invalid exit status")
        for field in COMPLETE_FIELDS[len(BASE_FIELDS):]:
            gate._digest(row[field])
    else:
        gate.require(row["profiles_reconciled"] is False, "unavailable profiles claim reconciliation")


def _header(value, pin):
    p = gate.open_envelope(value, rehearsal.SCHEMA, pin)
    gate.fields(p, ("checkout", "python_version", "key_commitment", "requested_partition_count",
                    "requested_process_timeout_seconds", "plugin_autoload_disabled", "runs",
                    "planning_state", "plan_sha256", "timing_observation_sha256",
                    "identity_comparison_sha256", "all_observed_rehearsal_profiles_match",
                    "members", "private_custody_required", *rehearsal.FLAGS, "limitations"))
    c = p["checkout"]
    gate.fields(c, ("source_commit", "source_tree_sha256", "object_format", "tracked_file_count",
                    "tracked_raw_byte_count"))
    gate.require(c["object_format"] in ("sha1", "sha256"), "invalid rehearsal object format")
    gate._oid(c["source_commit"], c["object_format"])
    gate._digest(c["source_tree_sha256"])
    timing._integer(c["tracked_file_count"], gate.MAX_PATHS, "tracked file count")
    timing._integer(c["tracked_raw_byte_count"], checkout.MAX_CHECKOUT_BYTES, "tracked raw byte count")
    gate.require(c["tracked_file_count"] > 0, "empty retained rehearsal source tree")
    timing._version(p["python_version"])
    gate._digest(p["key_commitment"])
    count = balance._shard_count(p["requested_partition_count"])
    rehearsal._seconds(p["requested_process_timeout_seconds"])
    gate.require(p["plugin_autoload_disabled"] is True and p["private_custody_required"] is True
                 and all(p[key] is False for key in rehearsal.FLAGS),
                 "rehearsal manifest claims unestablished authority")
    gate.require(type(p["all_observed_rehearsal_profiles_match"]) is bool,
                 "invalid overall observation flag")
    same(p["limitations"], list(rehearsal.LIMITATIONS), "rehearsal limitations differ")
    gate.require(p["planning_state"] in PLANNING, "invalid rehearsal planning state")
    rows = p["runs"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= count+1, "invalid rehearsal run roster")
    names = []
    for index, row in enumerate(rows):
        label = "baseline" if index == 0 else "partition-%02d" % index
        _run_row(row, label)
        if row["state"] == "completed":
            names.extend(label + "/" + name for name in rehearsal.PROFILE_NAMES)
        if row["state"] in ("timeout", "not_started_timeout"):
            gate.require(index == len(rows)-1, "rehearsal continues after timeout")
    planned = p["planning_state"] == "planned"
    if planned:
        gate.require(rows[0]["profiles_reconciled"], "planned rehearsal lacks reconciled baseline")
        for field in ("plan_sha256", "timing_observation_sha256", "identity_comparison_sha256"):
            gate._digest(p[field])
        gate.require(len(rows) == count+1 or rows[-1]["state"] in ("timeout", "not_started_timeout"),
                     "missing rehearsal runs without timeout")
        names.extend(DERIVED)
    else:
        gate.require(len(rows) == 1, "unplanned rehearsal claims partition executions")
        gate.require(all(p[key] is None for key in ("plan_sha256", "timing_observation_sha256",
                                                    "identity_comparison_sha256")),
                     "unplanned rehearsal claims derived receipts")
    members = p["members"]
    gate.require(isinstance(members, list) and len(members) == len(names), "rehearsal member roster differs")
    for row in members:
        gate.fields(row, ("path", "size_bytes", "sha256"))
        gate.require(type(row["size_bytes"]) is int and 0 < row["size_bytes"] <= gate.MAX_DOC_BYTES+1,
                     "invalid rehearsal member size")
        gate._digest(row["sha256"])
    same([row["path"] for row in members], sorted(names), "rehearsal member paths differ")
    gate.require(sum(row["size_bytes"] for row in members) + len(gate.canonical(value))+1 <= rehearsal.MAX_BYTES,
                 "rehearsal workspace exceeds aggregate budget")
    return p, names


def _roster(root, names, *, manifest=rehearsal.MANIFEST):
    # Inspect the directory itself; do not allow uncommitted scratch,
    # symlinks, extra files or alternate source artifacts.
    gate.require(root.is_dir() and not root.is_symlink(), "private rehearsal directory required")
    top, nested = set(), {}
    for name in names:
        parts = name.split("/")
        if len(parts) == 1:
            top.add(name)
        else:
            directory, member = parts
            nested.setdefault(directory, set()).add(member)
            top.add(directory)
    top.add(manifest)
    actual = set()
    for entry in root.iterdir():
        gate.require(entry.name in top and not entry.is_symlink(), "unexpected rehearsal workspace member")
        actual.add(entry.name)
        if entry.name in nested:
            gate.require(entry.is_dir(), "expected rehearsal run directory")
            children = set()
            for child in entry.iterdir():
                gate.require(child.name in nested[entry.name] and child.is_file() and not child.is_symlink(),
                             "unexpected rehearsal run member")
                children.add(child.name)
            same(sorted(children), sorted(nested[entry.name]), "incomplete rehearsal run member roster")
        else:
            gate.require(entry.is_file(), "expected rehearsal workspace file")
    same(sorted(actual), sorted(top), "incomplete rehearsal workspace")


def _replay_run(root, row, p):
    if row["state"] != "completed":
        return None
    directory = root / row["label"]
    t, i, receipt, _ = rehearsal._read_profiles(directory, p["checkout"]["source_commit"],
                                               p["key_commitment"], row["exit_status"], p["python_version"])
    retained = rehearsal._json(bundle._read_regular(directory / "reconciliation.json", gate.MAX_DOC_BYTES+1))
    same(retained, receipt, "rehearsal cross-profile reconciliation differs")
    for key, value in (("timing_sha256", t), ("identity_sha256", i),
                       ("reconciliation_sha256", receipt)):
        same(row[key], value["sha256"], "rehearsal run receipt pin differs")
    same(row["profiles_reconciled"], receipt["payload"]["observed_profile_counts_reconcile"],
         "rehearsal run reconciliation flag differs")
    return t, i


def _project(repository, root, value, p):
    before = p["checkout"]
    source, count = before["source_commit"], p["requested_partition_count"]
    same(checkout.verify(repository, source), before, "rehearsal native checkout does not reproduce")
    rows = p["runs"]
    baseline = _replay_run(root, rows[0], p)
    expected_state = "baseline_profiles_unavailable" if baseline is None else "baseline_not_reconciled"
    if baseline is not None and rows[0]["profiles_reconciled"]:
        expected_state = ("partition_count_exceeds_observed_files"
                          if count > len(baseline[0]["payload"]["files"]) else "planned")
    same(p["planning_state"], expected_state, "rehearsal planning state differs")
    matched = False
    if expected_state == "planned":
        t, i = baseline
        plan = rehearsal._json(bundle._read_regular(root / "plan.json", gate.MAX_DOC_BYTES+1))
        balance.verify(plan, p["plan_sha256"], repository, source, t, t["sha256"], count, authorized=True)
        timed, identities = [], []
        for index, row in enumerate(rows[1:], 1):
            values = _replay_run(root, row, p)
            if values is not None:
                st, si = values
                timed.append((index, st, st["sha256"]))
                identities.append((index, si, si["sha256"]))
        timing_result = rehearsal._json(bundle._read_regular(root / "timing-observation.json", gate.MAX_DOC_BYTES+1))
        identity_result = rehearsal._json(bundle._read_regular(root / "identity-comparison.json", gate.MAX_DOC_BYTES+1))
        observation.verify(timing_result, p["timing_observation_sha256"], repository, source, t,
                           t["sha256"], count, plan, plan["sha256"], timed, authorized=True)
        compare.verify(identity_result, p["identity_comparison_sha256"], repository, source, t,
                       t["sha256"], count, plan, plan["sha256"], i, i["sha256"], identities, authorized=True)
        matched = (len(rows) == count+1 and all(row["profiles_reconciled"] for row in rows)
                   and timing_result["payload"]["all_observed_file_and_phase_denominators_match"]
                   and identity_result["payload"]["all_observed_item_and_phase_comparisons_match"])
    same(p["all_observed_rehearsal_profiles_match"], matched, "overall rehearsal match flag differs")
    return gate.seal(SCHEMA, {
        "rehearsal_manifest_sha256": value["sha256"], "checkout": before,
        "retained_members_reproduced": True, "native_checkout_reproduced": True,
        "derived_observations_reproduced": True, "planning_state": expected_state,
        "observed_run_count": len(rows),
        "all_observed_rehearsal_profiles_match": matched,
        "test_execution_repeated": False, "original_process_status_authenticated": False,
        "private_key_authenticated": False, "private_custody_required": True,
        **dict.fromkeys(rehearsal.FLAGS, False),
        "limitations": list(rehearsal.LIMITATIONS),
    })


def verify(directory, pin, repository, *, authorized=False):
    gate.require(authorized is True, "explicit private rehearsal custody authorization required")
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private rehearsal directory required")
    value = rehearsal._json(bundle._read_regular(root / rehearsal.MANIFEST, MAX_MANIFEST_BYTES))
    p, names = _header(value, pin)
    _roster(root, names)
    same(rehearsal._budget(root, names), p["members"], "rehearsal member commitments differ")
    result = _project(repository, root, value, p)
    # Detect accidental changes across replay boundaries.
    _roster(root, names)
    same(rehearsal._budget(root, names), p["members"], "rehearsal members changed during replay")
    same(rehearsal._json(bundle._read_regular(root / rehearsal.MANIFEST, MAX_MANIFEST_BYTES)),
         value, "rehearsal manifest changed during replay")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("directory", "manifest-sha256", "repository", "output"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--confirm-private-custody", required=True, action="store_true")
    a = parser.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository, a.directory)
        result = verify(a.directory, a.manifest_sha256, a.repository, authorized=a.confirm_private_custody)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private rehearsal verification unavailable; no execution equivalence conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
