"""Inspect retained local focused rerun receipts without executing test code.

Checks the independently retained receipt and plan digests, exact Git
source commitments and minimized outcome denominators. The recorded local
invocation is not authenticated. Compare with the matching original Python
minor version only, and only compare outcome counts of like report formats.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys

from . import issue160_changed_test_rerun_plan as selection
from . import issue160_ci_pytest_matrix as tested
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_local_focused_test_rerun as rerun
from . import issue160_native_changed_test_evidence as changed
from . import issue160_private_combined_replay as bundle
from . import issue160_pytest_event_junit as events
from . import issue160_retained_pytest_report as junit

SCHEMA = "issue160-local-focused-rerun-inspection/1"
FLAGS = tuple(sorted(set(rerun.FLAGS) | {
    "local_invocation_independently_authenticated",
    "local_test_execution_replayed",
    "raw_event_report_independently_replayed",
    "local_rerun_supersedes_original_ci",
    "regression_cause_established",
}))
LIMITATIONS = (
    "Receipt inspection checks retained commitments and pinned Git source bytes, not execution authenticity.",
    "The retained original changed-test report is checked by digest, not fully replayed.",
    "Original CI and local observations remain separate; a matching Python minor does not establish an identical environment.",
    "Only like outcome-event formats permit descriptive count differences; no matched testcase comparison is established.",
    "No review, requirement, regression-cause, coverage, merge or deployment conclusion is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _python_minor(version):
    gate.require(isinstance(version, str) and re.fullmatch(r"[1-9][0-9]{0,2}[.][0-9]{1,3}[.][0-9]{1,4}", version),
                 "invalid retained interpreter version")
    minor = ".".join(version.split(".")[:2])
    return minor if minor in tested.VERSIONS else None


def _header(receipt, pin, plan, plan_pin, report, report_pin):
    p = gate.open_envelope(receipt, rerun.SCHEMA, pin)
    gate.fields(p, ("identity", "candidate_tree_sha256", "changed_test_report_sha256",
                    "rerun_plan_sha256", "selected_paths", "selected_path_count",
                    "selected_source_commitments", "python_version", "timeout_seconds",
                    "execution_state", "process_exit_code", "local_process_invoked",
                    "selected_checkout_rechecked_after_invocation", "event_observation",
                    "original_ci_evidence_unchanged", "raw_event_report_included",
                    "stdout_stderr_retained", "private_custody_required",
                    "independent_review_required", "closed_requirement_count", "closed_task_count",
                    *rerun.FLAGS, "limitations"))
    selection.verify(plan, plan_pin, report, report_pin, authorized=True)
    q = plan["payload"]
    same(p["identity"], q["identity"], "local receipt identity differs")
    same(p["candidate_tree_sha256"], q["candidate_tree_sha256"], "local receipt tree differs")
    same(p["rerun_plan_sha256"], plan_pin, "local receipt plan differs")
    same(p["changed_test_report_sha256"], report_pin, "local receipt changed-test report differs")
    same(p["selected_paths"], q["selected_paths"], "local receipt selection differs")
    same(p["selected_path_count"], q["selection_count"], "local receipt selection count differs")
    gate.require(all(p[key] is False for key in (*rerun.FLAGS, "raw_event_report_included",
                                                 "stdout_stderr_retained"))
                 and all(p[key] is True for key in ("local_process_invoked",
                                                     "selected_checkout_rechecked_after_invocation",
                                                     "original_ci_evidence_unchanged",
                                                     "private_custody_required",
                                                     "independent_review_required"))
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "local receipt claims unestablished authority or custody")
    same(p["limitations"], list(rerun.LIMITATIONS), "local receipt limitations differ")
    _python_minor(p["python_version"])
    rerun._timeout(p["timeout_seconds"])
    state, status, observation = p["execution_state"], p["process_exit_code"], p["event_observation"]
    gate.require(state in rerun.STATES, "invalid local execution state")
    if state == "timed_out":
        gate.require(status is None and observation is None, "timeout claims completed outcome")
    else:
        gate.require(type(status) is int and -65535 <= status <= 65535, "invalid local exit code")
        if status == 0:
            gate.require(observation is not None, "successful local exit lacks outcome evidence")
    if observation is not None:
        gate.fields(observation, ("report_format", "raw_event_report_sha256",
                                  "raw_event_report_size_bytes", "event_kind_outcome_counts", "summary"))
        same(observation["report_format"], events.FORMAT, "invalid local report format")
        gate._digest(observation["raw_event_report_sha256"])
        size = observation["raw_event_report_size_bytes"]
        gate.require(type(size) is int and 0 < size <= junit.MAX_XML_BYTES, "invalid raw report size")
        summary = tested._projection(observation["summary"], dict.fromkeys(p["selected_paths"], "present"))
        tested._event_counts(observation["event_kind_outcome_counts"], summary)
        if status == 0:
            counts = summary["reported_outcome_counts"]
            gate.require(summary["reported_case_count"] > 0 and not counts["failed"] and not counts["error"],
                         "successful local exit contradicts outcomes")
    sources = p["selected_source_commitments"]
    gate.require(isinstance(sources, list) and len(sources) == p["selected_path_count"],
                 "selected source commitments differ")
    same([row["path"] for row in sources], p["selected_paths"], "selected source roster differs")
    total = 0
    for row in sources:
        gate.fields(row, ("path", "git_entry", "size_bytes", "source_sha256"))
        entry = gate._entry(row["git_entry"], "sha1")
        gate.require(entry is not None and entry["mode"] in ("100644", "100755"),
                     "selected source is not an ordinary Git blob")
        size = row["size_bytes"]
        gate.require(type(size) is int and 0 <= size <= rerun.MAX_TEST_SOURCE_BYTES,
                     "invalid selected source size")
        total += size
        gate.require(total <= rerun.MAX_TOTAL_TEST_SOURCE_BYTES, "aggregate selected test source budget exceeded")
        gate._digest(row["source_sha256"])
    return p


def _source(repository, p):
    """Read pinned Git objects only. No current worktree or execution needed."""
    git = gate.Git(repository)
    independent.local_merge_identity(repository, p["identity"])
    tree = git.tree(p["identity"]["checkout_sha"])
    same(gate._tree_digest(tree), p["candidate_tree_sha256"], "pinned rerun tree differs")
    for row in p["selected_source_commitments"]:
        entry = tree.get(row["path"])
        same(row["git_entry"], entry, "retained source Git entry differs")
        size = git._run("cat-file", "-s", entry["oid"])
        try:
            count = int(size.decode("ascii").strip())
        except (ValueError, UnicodeError) as exc:
            raise gate.GateError("invalid pinned Git blob size") from exc
        same(count, row["size_bytes"], "retained source size differs")
        raw = git._run("cat-file", "blob", entry["oid"])
        same(len(raw), count, "pinned source size differs")
        same(hashlib.sha256(raw).hexdigest(), row["source_sha256"], "retained source bytes differ")
        oid = hashlib.sha1(b"blob " + str(count).encode("ascii") + b"\0" + raw).hexdigest()
        same(oid, entry["oid"], "pinned source Git object digest differs")


def _comparison(p, report):
    version = _python_minor(p["python_version"])
    original = {row["path"]: row for row in report["payload"]["changed_test_paths"]}
    observation = p["event_observation"]
    local = {} if observation is None else {row["path"]: row for row in observation["summary"]["selected_test_paths"]}
    rows = []
    for path in p["selected_paths"]:
        source = original[path]
        old = next((row for row in source["environments"] if row["python_version"] == version), None)
        new = local.get(path)
        old_counts = None if old is None else old["reported_outcome_counts"]
        new_counts = None if new is None else new["reported_outcome_counts"]
        if old is None:
            state = "no_matching_ci_python_minor"
        elif old_counts is None:
            state = "original_path_outcomes_unavailable"
        elif new_counts is None:
            state = "local_path_outcomes_unavailable"
        elif old["report_format"] != observation["report_format"]:
            state = "different_report_denominators"
        else:
            state = "descriptive_outcome_counts_comparable"
        delta = ({key: new_counts[key] - old_counts[key] for key in junit.STATUSES}
                 if state == "descriptive_outcome_counts_comparable" else None)
        rows.append({
            "path": path,
            "original_ci_python_version": version,
            "original_ci_path_state": None if old is None else old["path_observation_state"],
            "original_ci_report_format": None if old is None else old["report_format"],
            "original_ci_job_required_success_observed": None if old is None else old["job_required_success_observed"],
            "original_ci_reported_outcome_counts": old_counts,
            "local_reported_outcome_counts": new_counts,
            "local_path_state": None if new is None else changed._state(new_counts),
            "comparison_state": state,
            "local_minus_original_outcome_counts": delta,
            "review_context_task_ids": source["review_context_task_ids"],
            "same_testcases_established": False,
            "review_task_closed": False,
        })
    return version, rows


def inspect(repository, receipt, pin, plan, plan_pin, report, report_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private local receipt inspection authorization required")
    p = _header(receipt, pin, plan, plan_pin, report, report_pin)
    _source(repository, p)
    version, rows = _comparison(p, report)
    result = gate.seal(SCHEMA, {
        "identity": p["identity"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "local_rerun_sha256": pin,
        "rerun_plan_sha256": plan_pin,
        "changed_test_report_sha256": report_pin,
        "local_python_version": p["python_version"],
        "matching_original_python_minor": version,
        "execution_state_reported": p["execution_state"],
        "process_exit_code_reported": p["process_exit_code"],
        "pinned_source_commitments_reproduced": True,
        "minimized_outcome_denominators_checked": p["event_observation"] is not None,
        "selected_path_count": len(rows),
        "paths": rows,
        "original_ci_evidence_unchanged": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "local receipt inspection exceeds budget")
    return result


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private local receipt inspection authorization required")
    gate.open_envelope(value, SCHEMA, pin)
    rebuilt = inspect(*inputs, authorized=True)
    same(value, rebuilt, "local receipt inspection does not reproduce")
    return rebuilt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("inspect", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "receipt", "receipt-sha256", "plan", "plan-sha256",
                    "report", "report-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--inspection", required=True)
            command.add_argument("--inspection-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        inputs = (a.repository, gate.read_json(a.receipt), a.receipt_sha256,
                  gate.read_json(a.plan), a.plan_sha256, gate.read_json(a.report), a.report_sha256)
        value = (inspect(*inputs, authorized=a.confirm_private_custody) if a.action == "inspect" else
                 verify(gate.read_json(a.inspection), a.inspection_sha256, *inputs,
                        authorized=a.confirm_private_custody))
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local rerun inspection unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
