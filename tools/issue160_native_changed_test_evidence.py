"""Associate exact changed test paths with retained CI outcome-event evidence.

This is an advisory join over the existing native whole-tree accounting
view and minimized CI test matrix. It does not execute tests, infer
test-to-implementation coverage, assign clinical efficacy or authorize
merge. Missing archives, absent source paths and zero associated events
remain distinct. A changed path shared by several dependency proposals
is counted once in each environment's path-level event denominator.
"""
from __future__ import annotations

from collections import Counter
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_native_content_accounting_view as accounting
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle
from . import issue160_retained_pytest_report as junit

SCHEMA = "issue160-native-changed-test-evidence/1"
PATH_STATES = (
    "receipt_not_available",
    "path_not_tracked_in_checkout",
    "tracked_path_wrong_type",
    "zero_reported_outcomes",
    "adverse_outcomes_reported",
    "only_skipped_outcomes_reported",
    "passing_and_skipped_outcomes_reported",
    "passing_outcomes_reported",
)
FLAGS = tuple(sorted(set(accounting.FLAGS) | set(tested.FLAGS) | {
    "implementation_test_coverage_established",
    "all_changed_paths_tested",
    "unique_test_execution_count_established",
    "changed_test_paths_qualified",
    "test_selection_complete",
}))
LIMITATIONS = (
    "Only exact changed tests_unit/*.py paths in the whole-tree accounting navigation are included.",
    "Exact source path associations are not inferred from test names, implementation names or requirements.",
    "A receipt may report testcase elements or outcome events; these denominators are not interchangeable.",
    "Counts are never summed across Python versions or repeated proposal references.",
    "An unavailable receipt or absent tracked path is not a zero reported outcome count.",
    "An exact file association does not establish that the current test source was executed independently or tests cover a given implementation.",
    "A passing path observation does not override adverse or unavailable global job evidence.",
    "No review task, requirement, source resolution, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _index(rows, key, *, count=None):
    if count is not None:
        same(len(rows), count, "changed-test roster denominator differs")
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(ident not in result, "duplicate changed-test source identity")
        result[ident] = row
    return result


def _is_test_path(path):
    return path.startswith("tests_unit/") and path.endswith(".py")


def _counts(value):
    return tested._counts(value)


def _subtract(total, selected):
    result = {key: total[key] - selected[key] for key in junit.STATUSES}
    gate.require(all(count >= 0 for count in result.values()), "changed test counts exceed global denominator")
    return result


def _environment_index(observation, paths):
    p = observation["payload"]
    rows = p["environments"]
    same([row["python_version"] for row in rows], list(tested.VERSIONS),
         "changed-test environment roster differs")
    same(len(rows), p["environment_count"], "changed-test environment count differs")
    summaries = {}
    for env in rows:
        receipt = env["receipt"]
        if receipt is None:
            gate.require(env["state"] in ("archive_not_supplied", "not_observed"),
                         "unavailable receipt observation differs")
            summaries[env["python_version"]] = None
        else:
            gate.require(env["state"] == "receipt_reconciled", "available receipt state differs")
            summary = tested._projection(receipt["summary"], paths)
            summaries[env["python_version"]] = _index(
                summary["selected_test_paths"], "path", count=len(paths))
    return rows, summaries


def _state(counts):
    if counts["failed"] or counts["error"]:
        return "adverse_outcomes_reported"
    if not sum(counts.values()):
        return "zero_reported_outcomes"
    if not counts["passed"]:
        return "only_skipped_outcomes_reported"
    if counts["skipped"]:
        return "passing_and_skipped_outcomes_reported"
    return "passing_outcomes_reported"


def _path_environment(path, source_state, env, index):
    version = env["python_version"]
    receipt = env["receipt"]
    observed = None if index is None else index.get(path)
    if index is None:
        state = "receipt_not_available"
    elif source_state == "missing":
        gate.require(observed is None, "absent tracked path has receipt row")
        state = "path_not_tracked_in_checkout"
    else:
        gate.require(observed is not None, "tracked changed test path omitted from receipt")
        same(observed["candidate_source_state"], source_state, "changed test source state differs")
        state = "tracked_path_wrong_type" if source_state == "wrong_type" else _state(
            _counts(observed["reported_outcome_counts"]))
    return {
        "python_version": version,
        "receipt_state": env["state"],
        "report_format": tested.receipt_format(receipt),
        "receipt_sha256": None if receipt is None else receipt["receipt_sha256"],
        "job_status": env["job"]["status"],
        "job_conclusion": env["job"]["conclusion"],
        "job_required_success_observed": env["job"]["required_success_observed"],
        "path_observation_state": state,
        "tracked_path_receipt_row_observed": observed is not None,
        "reported_outcome_counts": None if observed is None else observed["reported_outcome_counts"],
        "reported_outcome_count": None if observed is None else observed["reported_case_count"],
        "test_execution_independently_reproduced": False,
        "implementation_coverage_established": False,
    }


def _rows(content, capability, environments, summaries, paths):
    c = content["payload"]
    m = capability["payload"]
    nav = _index(c["navigation_paths"], "path", count=c["accounted_navigation_path_count"])
    selected = _index(m["selected_artifacts"], "path", count=m["unique_selected_artifact_count"])
    rows = []
    for path in sorted(nav):
        if not _is_test_path(path):
            continue
        row = nav[path]
        source = paths.get(path, "missing")
        gate.require(source in ("missing", "present", "wrong_type"), "invalid changed test source state")
        artifact = selected.get(path)
        # Exact selected artifact relationships only; no inferred links.
        test_anchor = artifact is not None and artifact["kind"] == "test"
        if test_anchor:
            same(artifact["candidate_state"], source, "selected changed test source state differs")
        references = row["proposal_references"]
        same(len(references), row["proposal_reference_count"], "changed test proposal denominator differs")
        numbers = [ref["dependency_pr"] for ref in references]
        gate.require(len(numbers) == len(set(numbers)), "duplicate changed test proposal reference")
        rows.append({
            "path": path,
            "candidate_source_state": source,
            "whole_tree_accounting_state": row["accounting_state"],
            "proposal_reference_count": len(references),
            "proposing_dependency_prs": numbers,
            "outside_proposal_candidate_change": row["outside_proposal_candidate_change"] is not None,
            "remaining_required_resolution": row["remaining_required_resolution"],
            "candidate_difference": row["candidate_difference"] is not None,
            "explicit_specification": row["explicit_specification"] is not None,
            "selected_test_anchor": test_anchor,
            "linked_master_requirement_ids": artifact["linked_master_requirement_ids"] if test_anchor else [],
            "direct_source_journal_task_ids": row["direct_source_journal_task_ids"],
            "review_context_task_ids": row["review_context_task_ids"],
            "environments": [_path_environment(path, source, env, summaries[env["python_version"]])
                             for env in environments],
            "requirement_test_success_established": False,
            "review_task_closed": False,
        })
    return rows


def _environment_totals(rows, environments):
    result = []
    for index, env in enumerate(environments):
        version = env["python_version"]
        observations = [row["environments"][index] for row in rows]
        same([row["python_version"] for row in observations], [version] * len(rows),
             "changed test environment order differs")
        state_counts = Counter(row["path_observation_state"] for row in observations)
        gate.require(set(state_counts) <= set(PATH_STATES), "unsupported changed test observation")
        receipt = env["receipt"]
        if receipt is None:
            gate.require(all(row["reported_outcome_counts"] is None for row in observations),
                         "unavailable receipt claims path outcomes")
            total = associated = remainder = None
        else:
            total = _counts(receipt["summary"]["reported_outcome_counts"])
            associated = tested._sum(row["reported_outcome_counts"] for row in observations
                                     if row["reported_outcome_counts"] is not None)
            remainder = _subtract(total, associated)
        result.append({
            "python_version": version,
            "receipt_state": env["state"],
            "report_format": tested.receipt_format(receipt),
            "receipt_sha256": None if receipt is None else receipt["receipt_sha256"],
            "job": env["job"],
            "steps": env["steps"],
            "changed_test_path_count": len(rows),
            "path_observation_state_counts": {state: state_counts[state] for state in PATH_STATES},
            "changed_test_paths_with_available_receipt_rows": sum(
                row["tracked_path_receipt_row_observed"] for row in observations),
            "changed_test_paths_with_nonzero_outcomes": sum(
                row["reported_outcome_count"] is not None and row["reported_outcome_count"] > 0
                for row in observations),
            "global_reported_outcome_counts": total,
            "unique_changed_path_associated_outcome_counts": associated,
            "remaining_global_outcome_counts": remainder,
            "test_execution_independently_reproduced": False,
        })
    return result


def _project(content, capability, observation, paths):
    c = gate.open_envelope(content, accounting.SCHEMA, content["sha256"])
    m = gate.open_envelope(capability, matrix.SCHEMA, capability["sha256"])
    t = gate.open_envelope(observation, tested.REPORT, observation["sha256"])
    for row, flags in ((c, accounting.FLAGS), (m, matrix.FLAGS), (t, tested.FLAGS)):
        gate.require(all(row[key] is False for key in flags), "changed-test input claims unestablished authority")
    same(c["identity"], m["identity"], "changed-test candidate identity differs")
    same(t["identity"], m["identity"], "changed-test environment identity differs")
    same(t["matrix_sha256"], capability["sha256"], "changed-test matrix pin differs")
    same(t["combined_observation_sha256"], m["combined_observation_sha256"], "changed-test native observation differs")
    same(c["dependency_audit_sha256"], m["dependency_report_sha256"], "changed-test source audit differs")
    same(c["candidate_source_commit"], m["candidate_source_commit"], "changed-test candidate source differs")
    same(c["candidate_tree_sha256"], t["checkout_complete_tree_sha256"], "changed-test checkout tree differs")
    same(c["candidate_tree_sha256"], m["candidate_complete_tree_sha256"], "changed-test matrix tree differs")
    same(gate.digest(paths), t["tracked_test_path_roster_sha256"], "changed-test tracked path roster differs")
    same(len(paths), t["tracked_test_path_count"], "changed-test tracked path count differs")
    environments, summaries = _environment_index(observation, paths)
    rows = _rows(content, capability, environments, summaries, paths)
    totals = _environment_totals(rows, environments)
    result = gate.seal(SCHEMA, {
        "identity": c["identity"],
        "content_accounting_sha256": content["sha256"],
        "capability_matrix_sha256": capability["sha256"],
        "pytest_matrix_sha256": observation["sha256"],
        "native_provider_review_sha256": c["native_provider_review_sha256"],
        "review_journal_sha256": c["review_journal_sha256"],
        "dependency_audit_sha256": c["dependency_audit_sha256"],
        "content_plan_sha256": c["content_plan_sha256"],
        "content_check_sha256": c["content_check_sha256"],
        "resolutions_sha256": c["resolutions_sha256"],
        "candidate_source_commit": c["candidate_source_commit"],
        "candidate_tree_sha256": c["candidate_tree_sha256"],
        "tracked_test_path_count": len(paths),
        "accounted_navigation_path_count": c["accounted_navigation_path_count"],
        "changed_test_path_count": len(rows),
        "non_test_navigation_path_count": c["accounted_navigation_path_count"] - len(rows),
        "changed_test_proposal_reference_count": sum(row["proposal_reference_count"] for row in rows),
        "changed_selected_test_anchor_count": sum(row["selected_test_anchor"] for row in rows),
        "changed_other_test_path_count": sum(not row["selected_test_anchor"] for row in rows),
        "changed_test_source_state_counts": {
            state: sum(row["candidate_source_state"] == state for row in rows)
            for state in ("present", "missing", "wrong_type")},
        "changed_test_paths": rows,
        "environment_count": len(totals),
        "environments": totals,
        "supplemental_pytest_blockers": t["supplemental_observation_blockers"],
        "all_declared_environment_receipts_reconciled": t["all_declared_environment_receipts_reconciled"],
        "all_declared_environment_jobs_report_success": t["all_declared_environment_jobs_report_success"],
        "observed_integration_blockers": c["observed_blockers"],
        "unclassified_open_pr_numbers": c["unclassified_open_pr_numbers"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "changed-test evidence exceeds document budget")
    return result


def _archives_preflight(archives):
    gate.require(isinstance(archives, dict) and set(archives) <= set(tested.VERSIONS),
                 "unknown pytest archive environment")
    total = 0
    for data in archives.values():
        gate.require(isinstance(data, bytes) and 0 < len(data) <= tested.MAX_ARCHIVE_BYTES,
                     "invalid bounded pytest archive bytes")
        total += len(data)
        gate.require(total <= tested.MAX_TOTAL_ARCHIVE_BYTES, "pytest archive budget exceeded")


def capture(archives, *note_inputs, resolutions=None, resolutions_pin=None, authorized=False):
    gate.require(authorized is True, "explicit private changed-test evidence authorization required")
    _archives_preflight(archives)
    gate.require((resolutions is None) == (resolutions_pin is None), "resolution and independent pin required together")
    native = note_inputs[-1][:4]
    capability = matrix.capture(*native, authorized=True)
    observed = tested.capture(capability, capability["sha256"], native, archives, authorized=True)
    content = accounting.capture(*note_inputs, resolutions=resolutions, resolutions_pin=resolutions_pin, authorized=True)
    tree, paths = tested._checkout(native[0], observed["payload"]["identity"])
    same(tree, observed["payload"]["checkout_complete_tree_sha256"], "changed-test checkout differs")
    return _project(content, capability, observed, paths)


def verify(report, pin, archives, *note_inputs, resolutions=None, resolutions_pin=None, authorized=False):
    gate.require(authorized is True, "explicit private changed-test evidence authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(archives, *note_inputs, resolutions=resolutions, resolutions_pin=resolutions_pin, authorized=True)
    same(report, result, "native changed-test evidence does not reproduce")
    return result


def parser(*, formats=None):
    p = accounting.parser(formats=formats)
    # Reuse the canonical native review CLI contract, with an explicit
    # supplemental archive directory required for both actions.
    for command in p._subparsers._group_actions[0].choices.values():
        command.add_argument("--archives", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        out = bundle._target(a.output, a.repository, a.events, a.archives)
        inputs = view.cli_inputs(a)
        archives = tested._read_archives(a.archives)
        kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                      resolutions_pin=a.resolutions_sha256, authorized=a.confirm_private_custody)
        result = (capture(archives, *inputs, **kwargs) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, archives, *inputs, **kwargs))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private changed-test evidence unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
