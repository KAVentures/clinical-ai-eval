"""Compare private pytest item observations for a pinned advisory partition.

No test execution or scheduling occurs here. Exact item HMAC rosters
and ordinary phase observations are compared; aggregated subtest counts
do not establish individual subtest equivalence. A source label and
a shared key commitment do not authenticate the recorded executions.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_advisory_test_balance as balance
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_pytest_private_identity as private
from . import issue160_pytest_timing as timing

SCHEMA = "issue160-private-test-identity-comparison/1"
MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_INPUT_ITEMS = 2 * private.MAX_ITEMS
FLAGS = tuple(sorted(set(balance.FLAGS) | set(private.FLAGS) | {
    "same_test_semantics_established", "individual_subtest_outcomes_equivalent",
    "full_ci_replacement_authorized", "speedup_established",
    "execution_environment_equivalence_established",
}))
LIMITATIONS = (
    "The independently pinned private profiles contain keyed pytest identities, not raw test names.",
    "Exact observed item identities, file membership and ordinary phase observations are compared.",
    "Subtest counts by outcome and xfail-marker presence are compared, not individual subtest identities.",
    "Equal observations do not authenticate execution, source bytes used at runtime, or semantic test equivalence.",
    "Missing, incomplete, failed, deselected or inconsistent profiles remain explicit blockers.",
    "No full-suite replacement, performance improvement or clinical qualification is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _index(rows):
    return {row["identity_hmac_sha256"]: row for row in rows}


def _blockers(p):
    blockers = []
    if not p["collection_finished"]:
        blockers.append("collection_not_finished")
    if p["deselected_item_count"]:
        blockers.append("deselection_observed")
    if p["collection_error_report_count"]:
        blockers.append("collection_errors_observed")
    if p["pytest_exit_status"] != 0:
        blockers.append("nonzero_pytest_exit_status")
    for row in p["items"]:
        phases = row["phases"]
        setup, call, teardown = (phases[key] for key in private.PHASES)
        if (setup is None or teardown is None or
                (setup["outcome"] == "passed" and call is None)):
            blockers.append("incomplete_item_phase_observation")
            break
    if any(phase is not None and phase["outcome"] == "failed"
           for row in p["items"] for phase in row["phases"].values()):
        blockers.append("failed_ordinary_phase_observed")
    if any(p["subtest_outcome_counts"]["failed"].values()):
        blockers.append("failed_subtest_observed")
    return blockers


def _file_denominators(p):
    result = {}
    for row in p["items"]:
        path = row["path"]
        counts = result.setdefault(path, {"collected_item_count": 0,
                                         "phase_report_counts": dict.fromkeys(private.PHASES, 0)})
        counts["collected_item_count"] += 1
        for phase in private.PHASES:
            counts["phase_report_counts"][phase] += row["phases"][phase] is not None
    return result


def _scope(p, source, version, commitment):
    same(p["source_commit_label"], source, "private identity source differs")
    same(p["python_version"], version, "private identity Python environment differs")
    same(p["key_commitment"], commitment, "private identity key commitment differs")


def _baseline(value, pin, plan):
    p = private.validate(value, pin)
    _scope(p, plan["source_commit"], plan["python_version"], p["key_commitment"])
    gate.require(not _blockers(p), "baseline private identity observation incomplete or unsuccessful")
    expected = {row["path"]: {key: row[key] for key in ("collected_item_count", "phase_report_counts")}
                for row in plan["files"]}
    same(_file_denominators(p), expected, "baseline identity and timing denominators differ")
    return p


def _supplied(values, plan, baseline, baseline_value):
    gate.require(isinstance(values, (tuple, list)) and len(values) <= plan["partition_count"],
                 "invalid private shard identity roster")
    result = {}
    total_bytes = len(gate.canonical(baseline_value))
    total_items = baseline["collected_item_count"]
    for entry in values:
        gate.require(isinstance(entry, (list, tuple)) and len(entry) == 3,
                     "invalid private shard identity entry")
        index, value, pin = entry
        gate.require(type(index) is int and 1 <= index <= plan["partition_count"] and index not in result,
                     "invalid or duplicate private shard index")
        p = private.validate(value, pin)
        _scope(p, plan["source_commit"], plan["python_version"], baseline["key_commitment"])
        total_bytes += len(gate.canonical(value))
        total_items += p["collected_item_count"]
        gate.require(total_bytes <= MAX_INPUT_BYTES and total_items <= MAX_INPUT_ITEMS,
                     "aggregate private identity input budget exceeded")
        result[index] = (pin, p)
    return result


def _compare_item(old, new):
    reasons = []
    if old["path"] != new["path"]:
        reasons.append("file_path_differs")
    phases = [phase for phase in private.PHASES if old["phases"][phase] != new["phases"][phase]]
    if phases:
        reasons.append("ordinary_phase_observations_differ")
    if old["subtest_counts"] != new["subtest_counts"]:
        reasons.append("subtest_outcome_counts_differ")
    if not reasons:
        return None
    return {
        "identity_hmac_sha256": old["identity_hmac_sha256"],
        "previous_path": old["path"], "observed_path": new["path"],
        "reasons": reasons, "differing_phases": phases,
        "previous_phases": old["phases"], "observed_phases": new["phases"],
        "previous_subtest_counts": old["subtest_counts"], "observed_subtest_counts": new["subtest_counts"],
    }


def _row(partition, expected, observation):
    index = partition["shard"]
    if observation is None:
        return {
            "shard": index, "profile_sha256": None, "profile_state": "not_supplied",
            "expected_item_count": len(expected), "observed_item_count": None,
            "missing_identity_hmacs": None, "unexpected_identity_hmacs": None,
            "matching_observed_item_count": None, "changed_item_observations": [],
            "blockers": ["profile_not_supplied"],
            "observed_item_and_phase_comparison_matches": False,
        }
    pin, p = observation
    observed = _index(p["items"])
    missing = sorted(set(expected) - set(observed))
    extra = sorted(set(observed) - set(expected))
    changed = []
    for token in sorted(set(expected) & set(observed)):
        result = _compare_item(expected[token], observed[token])
        if result is not None:
            changed.append(result)
    blockers = _blockers(p)
    if missing:
        blockers.append("expected_identity_missing")
    if extra:
        blockers.append("unexpected_identity_observed")
    if changed:
        blockers.append("item_observations_differ")
    return {
        "shard": index, "profile_sha256": pin, "profile_state": "supplied",
        "expected_item_count": len(expected), "observed_item_count": len(observed),
        "missing_identity_hmacs": missing, "unexpected_identity_hmacs": extra,
        "matching_observed_item_count": len(expected) - len(missing) - len(changed),
        "changed_item_observations": changed, "blockers": blockers,
        "observed_item_and_phase_comparison_matches": not blockers,
    }


def capture(repository, source_commit, timing_value, timing_pin, shard_count, plan, plan_pin,
            baseline_value, baseline_pin, supplied, *, authorized=False):
    gate.require(authorized is True, "explicit private identity comparison authorization required")
    verified = balance.verify(plan, plan_pin, repository, source_commit, timing_value, timing_pin,
                              shard_count, authorized=True)
    p = verified["payload"]
    baseline = _baseline(baseline_value, baseline_pin, p)
    observations = _supplied(supplied, p, baseline, baseline_value)
    by_path = {}
    for row in baseline["items"]:
        by_path.setdefault(row["path"], {})[row["identity_hmac_sha256"]] = row
    rows, seen = [], set()
    for partition in p["partitions"]:
        expected = {token: row for path in partition["paths"] for token, row in by_path[path].items()}
        gate.require(not (seen & set(expected)), "advisory identity roster overlaps")
        seen.update(expected)
        same(len(expected), partition["collected_item_count"], "advisory identity denominator differs")
        rows.append(_row(partition, expected, observations.get(partition["shard"])))
    same(sorted(seen), sorted(_index(baseline["items"])), "advisory identity roster incomplete")
    coverage = {}
    for index, (_, observed) in sorted(observations.items()):
        for row in observed["items"]:
            coverage.setdefault(row["identity_hmac_sha256"], []).append(index)
    duplicates = [{"identity_hmac_sha256": token, "shards": indices}
                  for token, indices in sorted(coverage.items()) if len(indices) > 1]
    matches = [row["shard"] for row in rows if row["observed_item_and_phase_comparison_matches"]]
    result = gate.seal(SCHEMA, {
        "advisory_plan_sha256": plan_pin, "timing_profile_sha256": timing_pin,
        "baseline_identity_profile_sha256": baseline_pin,
        "source_commit": p["source_commit"], "source_tree_sha256": p["source_tree_sha256"],
        "python_version": p["python_version"], "key_commitment": baseline["key_commitment"],
        "expected_partition_count": len(rows), "supplied_profile_count": len(observations),
        "expected_item_count": len(seen), "distinct_observed_item_count": len(coverage),
        "observed_item_reference_count": sum(len(indices) for indices in coverage.values()),
        "duplicate_observed_identities": duplicates,
        "missing_profile_shards": [row["shard"] for row in rows if row["profile_state"] == "not_supplied"],
        "matching_observation_shards": matches,
        "all_observed_item_and_phase_comparisons_match": len(matches) == len(rows) and not duplicates,
        "shards": rows, "private_custody_required": True, "advisory_only": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "private identity comparison exceeds budget")
    return result


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private identity comparison authorization required")
    gate.open_envelope(value, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(result, value, "private identity comparison does not reproduce")
    return result


def _read_inputs(rows, baseline_size):
    gate.require(len(rows) <= balance.MAX_SHARDS, "too many private shard profiles")
    total, values = baseline_size, []
    for index, path, pin in rows:
        remaining = MAX_INPUT_BYTES - total
        gate.require(remaining > 0, "aggregate private identity input budget exceeded")
        raw = bundle._read_regular(path, remaining)
        total += len(raw)
        values.append((int(index), bundle._json(raw), pin))
    return values


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = commands.add_parser(action)
        for key in ("repository", "source-commit", "timing-profile", "timing-profile-sha256",
                    "plan", "plan-sha256", "baseline-identities", "baseline-identities-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--shards", required=True, type=int)
        command.add_argument("--shard-identities", nargs=3, action="append", default=[],
                             metavar=("INDEX", "FILE", "SHA256"))
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
        if action == "verify":
            command.add_argument("--comparison", required=True)
            command.add_argument("--comparison-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        raw = bundle._read_regular(a.baseline_identities, MAX_INPUT_BYTES)
        baseline = bundle._json(raw)
        inputs = (a.repository, a.source_commit, gate.read_json(a.timing_profile),
                  a.timing_profile_sha256, a.shards, gate.read_json(a.plan), a.plan_sha256,
                  baseline, a.baseline_identities_sha256, _read_inputs(a.shard_identities, len(raw)))
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(gate.read_json(a.comparison), a.comparison_sha256, *inputs,
                         authorized=a.confirm_private_custody))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private identity comparison unavailable; no CI equivalence conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
