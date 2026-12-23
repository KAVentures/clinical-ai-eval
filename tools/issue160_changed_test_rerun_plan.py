"""Plan explicit focused reruns of changed test files.

This planner consumes a retained, independently pinned changed-test report.
It does not replay the native provider evidence; use the original changed-test
verify command for that. It selects no files automatically: suggestions are
descriptive categories, and each actual rerun file requires an operator choice.
A focused rerun cannot replace the original full CI attempt.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_native_changed_test_evidence as changed
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-changed-test-rerun-plan/1"
WORKLIST = "issue160-changed-test-rerun-worklist/1"
MAX_SELECTION = 128
MAX_REASON_BYTES = 1024
REVIEW_STATES = (
    "source_unavailable",
    "adverse_outcomes_observed",
    "missing_or_zero_observations",
    "skipped_outcomes_observed",
    "global_job_not_successful",
    "passing_observations_only",
)
FLAGS = tuple(sorted(set(changed.FLAGS) | {
    "native_changed_test_report_replayed",
    "rerun_executed",
    "rerun_selection_approved_by_software",
    "original_ci_superseded",
}))
LIMITATIONS = (
    "The retained changed-test report is checked against an independently supplied digest, not replayed from its original inputs.",
    "Review categories describe recorded observations; they do not rank clinical risk.",
    "Each selected test file and reason must be explicitly supplied by the operator.",
    "Only exact present regular test paths can be selected; absent or wrong-type source remains a separate obligation.",
    "Focused execution of selected files is not complete test selection or a substitute for full CI.",
    "No review task, requirement, merge, or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _path(value):
    path = gate._path(value)
    gate.require(changed._is_test_path(path), "exact tests_unit Python path required")
    # Pytest interprets double-colon syntax as a node selector. The plan
    # accepts complete file paths only, never node expressions.
    gate.require("::" not in path, "pytest node selector is not a file path")
    return path


def _reason(value):
    gate.require(isinstance(value, str) and value.strip() == value and bool(value),
                 "nonempty trimmed operator reason required")
    gate.require(len(value.encode("utf-8")) <= MAX_REASON_BYTES
                 and not any(ord(c) < 32 or ord(c) == 127 for c in value),
                 "operator reason exceeds bounds or contains controls")
    return value


def _ids(values):
    gate.require(isinstance(values, list), "task ID roster required")
    ids = [gate._digest(value) for value in values]
    gate.require(len(ids) == len(set(ids)) and ids == sorted(ids), "invalid ordered task roster")
    return ids


def _observation(row, env, source):
    same(row["python_version"], env["python_version"], "path environment identity differs")
    for key in ("receipt_state", "receipt_sha256", "report_format"):
        same(row[key], env[key], "path receipt commitment differs")
    for a, b in (("job_status", "status"), ("job_conclusion", "conclusion"),
                 ("job_required_success_observed", "required_success_observed")):
        same(row[a], env["job"][b], "path job observation differs")
    counts = row["reported_outcome_counts"]
    state = row["path_observation_state"]
    gate.require(state in changed.PATH_STATES, "unsupported changed-test state")
    if row["receipt_state"] != "receipt_reconciled":
        expected = "receipt_not_available"
    elif source == "missing":
        expected = "path_not_tracked_in_checkout"
    elif source == "wrong_type":
        expected = "tracked_path_wrong_type"
    else:
        gate.require(counts is not None, "tracked path counts unavailable in retained receipt")
        expected = changed._state(tested._counts(counts))
    same(state, expected, "path outcome state differs")
    tracked = row["receipt_state"] == "receipt_reconciled" and source != "missing"
    same(row["tracked_path_receipt_row_observed"], tracked, "path receipt association differs")
    if tracked:
        counts = tested._counts(counts)
        same(row["reported_outcome_count"], sum(counts.values()), "path outcome denominator differs")
    else:
        gate.require(counts is None and row["reported_outcome_count"] is None,
                     "unavailable path claims observed outcomes")
    gate.require(row["test_execution_independently_reproduced"] is False
                 and row["implementation_coverage_established"] is False,
                 "path claims unestablished authority")
    return {
        "python_version": row["python_version"],
        "receipt_state": row["receipt_state"],
        "report_format": row["report_format"],
        "path_observation_state": state,
        "reported_outcome_counts": counts,
        "job_required_success_observed": row["job_required_success_observed"],
    }


def _category(source, observations):
    states = {row["path_observation_state"] for row in observations}
    if source != "present":
        return "source_unavailable"
    if "adverse_outcomes_reported" in states:
        return "adverse_outcomes_observed"
    if states & {"receipt_not_available", "zero_reported_outcomes", "path_not_tracked_in_checkout"}:
        return "missing_or_zero_observations"
    if states & {"only_skipped_outcomes_reported", "passing_and_skipped_outcomes_reported"}:
        return "skipped_outcomes_observed"
    if any(not row["job_required_success_observed"] for row in observations):
        return "global_job_not_successful"
    return "passing_observations_only"


def _source(report, pin):
    p = gate.open_envelope(report, changed.SCHEMA, pin)
    gate.require(all(p[key] is False for key in changed.FLAGS)
                 and p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "changed-test report claims unestablished authority")
    identity = ci._identity_fields(p["identity"])
    same(identity, p["identity"], "changed-test identity differs")
    gate._digest(p["candidate_tree_sha256"])
    gate.require(p["candidate_source_commit"] in (identity["checkout_sha"], identity["head_sha"]),
                 "changed-test source commit differs from checkout identity")
    rows = p["changed_test_paths"]
    gate.require(isinstance(rows, list) and len(rows) <= gate.MAX_PATHS, "bounded changed-test roster required")
    same(len(rows), p["changed_test_path_count"], "changed-test path denominator differs")
    env = p["environments"]
    same([row["python_version"] for row in env], list(tested.VERSIONS), "environment roster differs")
    same(len(env), p["environment_count"], "environment denominator differs")
    for item in env:
        gate.require(item["receipt_state"] in tested.STATES, "invalid environment receipt state")
        if item["receipt_state"] == "receipt_reconciled":
            gate._digest(item["receipt_sha256"])
            gate.require(item["report_format"] in (tested.LEGACY_FORMAT, tested.events.FORMAT),
                         "invalid retained report format")
        else:
            gate.require(item["receipt_sha256"] is None and item["report_format"] is None,
                         "missing receipt claims evidence commitment")
        gate.require(type(item["job"]["required_success_observed"]) is bool,
                     "invalid job observation")
    work = []
    seen = set()
    for row in rows:
        path = _path(row["path"])
        gate.require(path not in seen, "duplicate changed-test path")
        seen.add(path)
        source = row["candidate_source_state"]
        gate.require(source in ("present", "missing", "wrong_type"), "invalid test source state")
        same([item["python_version"] for item in row["environments"]], list(tested.VERSIONS),
             "path environment roster differs")
        observations = [_observation(item, e, source) for item, e in zip(row["environments"], env)]
        context = _ids(row["review_context_task_ids"])
        direct = _ids(row["direct_source_journal_task_ids"])
        gate.require(set(direct) <= set(context), "direct task missing from review context")
        gate.require(row["review_task_closed"] is False and row["requirement_test_success_established"] is False,
                     "changed-test path claims review completion")
        category = _category(source, observations)
        work.append({
            "path": path,
            "source_state": source,
            "review_category": category,
            "selectable_for_focused_rerun": source == "present",
            "whole_tree_accounting_state": row["whole_tree_accounting_state"],
            "remaining_required_resolution": row["remaining_required_resolution"],
            "candidate_difference": row["candidate_difference"],
            "linked_master_requirement_ids": row["linked_master_requirement_ids"],
            "review_context_task_ids": context,
            "environments": observations,
            "test_execution_verified": False,
        })
    same([row["path"] for row in work], sorted(seen), "changed-test path order differs")
    return p, identity, work


def worklist(report, pin, *, authorized=False):
    gate.require(authorized is True, "explicit private rerun planning authorization required")
    p, identity, rows = _source(report, pin)
    return gate.seal(WORKLIST, {
        "changed_test_report_sha256": pin,
        "identity": identity,
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "changed_test_path_count": len(rows),
        "selectable_test_path_count": sum(row["selectable_for_focused_rerun"] for row in rows),
        "review_category_counts": {key: sum(row["review_category"] == key for row in rows)
                                   for key in REVIEW_STATES},
        "paths": rows,
        "global_pytest_blockers": p["supplemental_pytest_blockers"],
        "integration_blockers": p["observed_integration_blockers"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })


def freeze(report, pin, spec, *, authorized=False):
    gate.require(authorized is True, "explicit private rerun planning authorization required")
    value = worklist(report, pin, authorized=True)
    p = value["payload"]
    gate.fields(spec, ("selections",))
    rows = spec["selections"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_SELECTION,
                 "bounded nonempty explicit selection required")
    by_path = {row["path"]: row for row in p["paths"]}
    selected = {}
    for row in rows:
        gate.fields(row, ("path", "reason"))
        path = _path(row["path"])
        gate.require(path not in selected, "duplicate explicit selection")
        gate.require(path in by_path and by_path[path]["selectable_for_focused_rerun"],
                     "selected path is not a present changed test file")
        selected[path] = {
            "path": path,
            "operator_reason": _reason(row["reason"]),
            "review_category": by_path[path]["review_category"],
            "review_context_task_ids": by_path[path]["review_context_task_ids"],
        }
    selection = [selected[path] for path in sorted(selected)]
    result = gate.seal(PLAN, {
        "changed_test_report_sha256": pin,
        "worklist_sha256": value["sha256"],
        "identity": p["identity"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "selection_count": len(selection),
        "selections": selection,
        "selected_paths": sorted(selected),
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "rerun plan exceeds document budget")
    return result


def verify(plan, plan_pin, report, pin, *, authorized=False):
    gate.require(authorized is True, "explicit private rerun planning authorization required")
    p = gate.open_envelope(plan, PLAN, plan_pin)
    same(p["changed_test_report_sha256"], pin, "rerun plan report pin differs")
    spec = {"selections": [{"path": row["path"], "reason": row["operator_reason"]}
                           for row in p["selections"]]}
    rebuilt = freeze(report, pin, spec, authorized=True)
    same(rebuilt, plan, "focused rerun plan does not reproduce")
    return rebuilt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("worklist", "freeze", "verify"):
        command = sub.add_parser(action)
        for key in ("report", "report-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "freeze":
            command.add_argument("--spec", required=True)
        if action == "verify":
            command.add_argument("--plan", required=True)
            command.add_argument("--plan-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        # Never overwrite an input; gate.write_json is exclusive.
        report = gate.read_json(a.report)
        if a.action == "worklist":
            result = worklist(report, a.report_sha256, authorized=a.confirm_private_custody)
        elif a.action == "freeze":
            result = freeze(report, a.report_sha256, gate.read_json(a.spec), authorized=a.confirm_private_custody)
        else:
            result = verify(gate.read_json(a.plan), a.plan_sha256, report, a.report_sha256,
                            authorized=a.confirm_private_custody)
        gate.write_json(Path(a.output), result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private focused rerun planning unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
