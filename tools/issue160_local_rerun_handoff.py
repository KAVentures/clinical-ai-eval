"""Bind local focused-test observations to the existing private review handoff.

The original changed-test evidence, local receipt and journal are retained
independently. A supplement contains only explicitly selected path/task
associations. Its review response is an ordinary canonical handoff response,
not a new journal format. A later journal or different evidence requires a
new supplement and reviewer response. No test is executed by this module.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_local_rerun_inspection as inspect
from . import issue160_local_focused_test_rerun as rerun
from . import issue160_retained_pytest_report as junit
from . import issue160_pytest_event_junit as events
from . import issue160_native_changed_test_evidence as changed
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_handoff as handoff
from . import issue160_private_review_notes as notes
from . import issue160_private_review_snapshot as snapshot

SCHEMA = "issue160-local-rerun-handoff-supplement/1"
MAX_ASSOCIATIONS = 128
MAX_SUPPLEMENT_BYTES = 4 * 1024 * 1024
FLAGS = tuple(sorted(set(inspect.FLAGS) | set(handoff.FLAGS) | {
    "local_test_results_authenticated",
    "journal_mutated",
    "supplement_establishes_approval",
    "test_evidence_establishes_task_completion",
}))
LIMITATIONS = (
    "Only explicitly selected path/task associations are included.",
    "The changed-test report and original journal are independently reproduced from native retained inputs.",
    "The local receipt inspection reproduces source commitments and retained denominator checks, not test execution.",
    "A local observation does not replace the original CI result or establish coverage, clinical validity or approval.",
    "The recipient's response is an ordinary canonical review handoff response with explicit test-observation commitments.",
    "Reviewer labels and response text are self-declared; external evidence and independence are not authenticated.",
    "A stale journal, changed inspection or altered association requires a fresh supplement and response.",
    "No review task, requirement, source resolution, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _selection(values):
    gate.require(isinstance(values, list) and 1 <= len(values) <= MAX_ASSOCIATIONS,
                 "bounded explicit path/task association selection required")
    result, seen = [], set()
    for row in values:
        gate.fields(row, ("path", "task_id"))
        path = gate._path(row["path"])
        gate.require(changed._is_test_path(path), "exact changed test path required")
        ident = gate._digest(row["task_id"])
        key = (path, ident)
        gate.require(key not in seen, "duplicate explicit path/task association")
        seen.add(key)
        result.append({"path": path, "task_id": ident})
    return sorted(result, key=lambda row: (row["path"], row["task_id"]))


def _row_id(inspection_pin, path_pin, path, task_id):
    return gate.digest({
        "inspection_sha256": inspection_pin,
        "inspection_path_sha256": path_pin,
        "path": path,
        "task_id": task_id,
    })


def _path_rows(value, pin):
    p = gate.open_envelope(value, inspect.SCHEMA, pin)
    gate.require(all(p[key] is False for key in inspect.FLAGS)
                 and p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and p["pinned_source_commitments_reproduced"] is True
                 and p["original_ci_evidence_unchanged"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "local inspection claims unestablished authority")
    rows = p["paths"]
    gate.require(isinstance(rows, list) and len(rows) == p["selected_path_count"],
                 "local inspection path denominator differs")
    index = {}
    for row in rows:
        path = gate._path(row["path"])
        gate.require(changed._is_test_path(path) and path not in index,
                     "invalid duplicate local inspection path")
        gate.require(row["review_task_closed"] is False and row["same_testcases_established"] is False,
                     "local inspection path claims unestablished authority")
        ids = row["review_context_task_ids"]
        gate.require(isinstance(ids, list) and ids == sorted(set(ids)), "invalid review context task roster")
        for ident in ids:
            gate._digest(ident)
        index[path] = row
    same(list(index), sorted(index), "local inspection path order differs")
    return p, index


def _project(h, hpin, local, local_pin, report, report_pin, selections):
    p, _ = handoff._handoff(h, hpin)
    q, paths = _path_rows(local, local_pin)
    c = gate.open_envelope(report, changed.SCHEMA, report_pin)
    same(p["identity"], q["identity"], "local inspection handoff identity differs")
    same(c["identity"], q["identity"], "changed-test inspection identity differs")
    same(q["changed_test_report_sha256"], report_pin, "inspection changed-test report differs")
    same(c["review_journal_sha256"], p["journal_sha256"], "changed-test journal is stale")
    same(c["native_provider_review_sha256"], p["native_provider_review_sha256"], "changed-test review pin differs")
    same(c["candidate_tree_sha256"], q["candidate_tree_sha256"], "changed-test candidate tree differs")
    original = {row["path"]: row for row in c["changed_test_paths"]}
    same(len(original), c["changed_test_path_count"], "changed-test path roster differs")
    tasks = set(p["selected_task_ids"])
    chosen = _selection(selections)
    out = []
    for row in chosen:
        path, ident = row["path"], row["task_id"]
        gate.require(path in paths and path in original, "selected path is not a retained rerun path")
        observed = paths[path]
        same(observed["review_context_task_ids"], original[path]["review_context_task_ids"],
             "rerun path review context differs")
        gate.require(ident in tasks and ident in observed["review_context_task_ids"],
                     "selected path/task association is outside the handoff or evidence context")
        path_pin = gate.digest(observed)
        out.append({
            "association_id": _row_id(local_pin, path_pin, path, ident),
            "path": path,
            "task_id": ident,
            "inspection_path_sha256": path_pin,
            "comparison_state": observed["comparison_state"],
            "original_ci_python_version": observed["original_ci_python_version"],
            "original_ci_report_format": observed["original_ci_report_format"],
            "original_ci_path_state": observed["original_ci_path_state"],
            "local_path_state": observed["local_path_state"],
            "original_ci_job_required_success_observed": observed["original_ci_job_required_success_observed"],
            "original_ci_reported_outcome_counts": observed["original_ci_reported_outcome_counts"],
            "local_reported_outcome_counts": observed["local_reported_outcome_counts"],
            "local_minus_original_outcome_counts": observed["local_minus_original_outcome_counts"],
            "same_testcases_established": False,
            "task_closed": False,
        })
    result = gate.seal(SCHEMA, {
        "handoff_sha256": hpin,
        "journal_sha256": p["journal_sha256"],
        "journal_plan_sha256": p["plan_sha256"],
        "native_provider_review_sha256": p["native_provider_review_sha256"],
        "identity": p["identity"],
        "candidate_tree_sha256": q["candidate_tree_sha256"],
        "changed_test_report_sha256": report_pin,
        "local_rerun_sha256": q["local_rerun_sha256"],
        "rerun_plan_sha256": q["rerun_plan_sha256"],
        "inspection_sha256": local_pin,
        "local_python_version": q["local_python_version"],
        "matching_original_python_minor": q["matching_original_python_minor"],
        "execution_state_reported": q["execution_state_reported"],
        "process_exit_code_reported": q["process_exit_code_reported"],
        "selection_count": len(out),
        "distinct_selected_path_count": len({row["path"] for row in out}),
        "distinct_selected_task_count": len({row["task_id"] for row in out}),
        "associations": out,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= MAX_SUPPLEMENT_BYTES, "local handoff supplement exceeds budget")
    return result


def capture(h, hpin, local, local_pin, receipt, receipt_pin, rerun_plan, rerun_plan_pin,
            report, report_pin, journal, journal_pin, selections, archives, note_inputs, *,
            resolutions=None, resolutions_pin=None, authorized=False):
    """Reproduce native evidence and the existing handoff before creating a supplement."""
    gate.require(authorized is True, "explicit private local handoff authorization required")
    result = _project(h, hpin, local, local_pin, report, report_pin, selections)
    p, _, _ = _header(result, result["sha256"], h, hpin)
    same(p["journal_sha256"], journal_pin, "local supplement journal advanced or differs")
    same(p["local_rerun_sha256"], receipt_pin, "local supplement receipt pin differs")
    same(p["rerun_plan_sha256"], rerun_plan_pin, "local supplement rerun plan differs")
    changed._archives_preflight(archives)
    gate.require((resolutions is None) == (resolutions_pin is None), "resolution and independent pin required together")
    j = handoff._note_header(journal, journal_pin)
    same(p["identity"], j["identity"], "local supplement journal identity differs")
    same(p["journal_plan_sha256"], j["plan_sha256"], "local supplement journal plan differs")
    same(p["native_provider_review_sha256"], j["native_provider_review_sha256"], "local supplement native review differs")
    # Replay the local receipt without executing code and then independently
    # reproduce the original changed-test evidence and native journal.
    repository = note_inputs[-1][0]
    inspect.verify(local, local_pin, repository, receipt, receipt_pin, rerun_plan, rerun_plan_pin,
                   report, report_pin, authorized=True)
    changed.verify(report, report_pin, archives, *note_inputs, resolutions=resolutions,
                   resolutions_pin=resolutions_pin, authorized=True)
    hp = h["payload"]
    handoff.verify(h, hpin, journal, journal_pin, hp["selected_task_ids"], hp["intended_reviewer_label"],
                   note_inputs, authorized=True)
    return result


def verify(value, pin, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private local handoff authorization required")
    gate.open_envelope(value, SCHEMA, pin)
    result = capture(*inputs, authorized=True, **kwargs)
    same(value, result, "local handoff supplement does not reproduce")
    return result


def _retained_outcomes(p, row):
    """Check only the supplied compact metadata; native replay stays mandatory."""
    original = row["original_ci_reported_outcome_counts"]
    local = row["local_reported_outcome_counts"]
    delta = row["local_minus_original_outcome_counts"]
    if original is not None:
        original = tested._counts(original)
    if local is not None:
        local = tested._counts(local)
    gate.require(row["local_path_state"] == (None if local is None else changed._state(local)),
                 "supplement local outcome state differs")
    minor = p["matching_original_python_minor"]
    same(row["original_ci_python_version"], minor, "association original Python minor differs")
    fmt = row["original_ci_report_format"]
    state = row["comparison_state"]
    if minor is None:
        gate.require(original is None and fmt is None and row["original_ci_path_state"] is None
                     and row["original_ci_job_required_success_observed"] is None,
                     "unmatched Python version claims original outcomes")
        expected = "no_matching_ci_python_minor"
    else:
        gate.require(type(row["original_ci_job_required_success_observed"]) is bool,
                     "invalid original job observation")
        source = row["original_ci_path_state"]
        gate.require(source in changed.PATH_STATES, "invalid original path observation")
        if original is None:
            gate.require(source in ("receipt_not_available", "path_not_tracked_in_checkout") and
                         (fmt is None if source == "receipt_not_available" else fmt in (tested.LEGACY_FORMAT, events.FORMAT)),
                         "unavailable original outcomes contradict path state")
            expected = "original_path_outcomes_unavailable"
        else:
            gate.require(fmt in (tested.LEGACY_FORMAT, events.FORMAT), "invalid original report denominator")
            same(source, changed._state(original), "supplement original outcome state differs")
            if local is None:
                expected = "local_path_outcomes_unavailable"
            else:
                expected = ("descriptive_outcome_counts_comparable" if fmt == events.FORMAT else
                            "different_report_denominators")
    same(state, expected, "supplement comparison state differs")
    if state == "descriptive_outcome_counts_comparable":
        gate.fields(delta, junit.STATUSES)
        gate.require(all(type(delta[key]) is int for key in junit.STATUSES),
                     "invalid descriptive outcome differences")
        same(delta, {key: local[key] - original[key] for key in junit.STATUSES},
             "supplement descriptive outcome differences differ")
    else:
        gate.require(delta is None, "incomparable outcomes claim descriptive differences")
    if p["execution_state_reported"] == "timed_out":
        gate.require(local is None, "timed out local invocation claims retained outcomes")


def _header(value, pin, h, hpin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.require(len(gate.canonical(value)) <= MAX_SUPPLEMENT_BYTES, "local handoff supplement exceeds budget")
    gate.fields(p, ("handoff_sha256", "journal_sha256", "journal_plan_sha256",
                    "native_provider_review_sha256", "identity", "candidate_tree_sha256",
                    "changed_test_report_sha256", "local_rerun_sha256", "rerun_plan_sha256",
                    "inspection_sha256", "local_python_version", "matching_original_python_minor",
                    "execution_state_reported", "process_exit_code_reported", "selection_count",
                    "distinct_selected_path_count", "distinct_selected_task_count", "associations",
                    "private_custody_required", "independent_review_required",
                    "closed_requirement_count", "closed_task_count", *FLAGS, "limitations"))
    q, reviewer = handoff._handoff(h, hpin)
    same(p["handoff_sha256"], hpin, "supplement belongs to another handoff")
    for a, b in (("journal_sha256", "journal_sha256"), ("journal_plan_sha256", "plan_sha256"),
                 ("native_provider_review_sha256", "native_provider_review_sha256"), ("identity", "identity")):
        same(p[a], q[b], "supplement handoff scope differs")
    for key in ("candidate_tree_sha256", "changed_test_report_sha256", "local_rerun_sha256",
                "rerun_plan_sha256", "inspection_sha256"):
        gate._digest(p[key])
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and all(p[key] is False for key in FLAGS), "supplement claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "supplement limitations differ")
    same(p["matching_original_python_minor"], inspect._python_minor(p["local_python_version"]),
         "retained Python minor comparison differs")
    state, status = p["execution_state_reported"], p["process_exit_code_reported"]
    gate.require(state in rerun.STATES and ((state == "completed" and type(status) is int)
                 or (state == "timed_out" and status is None)), "invalid retained local execution state")
    rows = p["associations"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_ASSOCIATIONS, "bounded association roster required")
    selected = _selection([{"path": row["path"], "task_id": row["task_id"]} for row in rows])
    same([{"path": row["path"], "task_id": row["task_id"]} for row in rows], selected,
         "supplement association order differs")
    same(len(rows), p["selection_count"], "supplement association count differs")
    same(len({row["path"] for row in rows}), p["distinct_selected_path_count"], "supplement path count differs")
    same(len({row["task_id"] for row in rows}), p["distinct_selected_task_count"], "supplement task count differs")
    index = {}
    for row in rows:
        gate.fields(row, ("association_id", "path", "task_id", "inspection_path_sha256",
                          "comparison_state", "original_ci_python_version", "original_ci_report_format",
                          "original_ci_path_state", "local_path_state",
                          "original_ci_job_required_success_observed", "original_ci_reported_outcome_counts",
                          "local_reported_outcome_counts", "local_minus_original_outcome_counts",
                          "same_testcases_established", "task_closed"))
        ident = gate._digest(row["association_id"])
        path_pin = gate._digest(row["inspection_path_sha256"])
        same(ident, _row_id(p["inspection_sha256"], path_pin, row["path"], row["task_id"]),
             "supplement association commitment differs")
        gate.require(ident not in index and row["task_id"] in q["selected_task_ids"],
                     "invalid selected association")
        gate.require(row["task_closed"] is False and row["same_testcases_established"] is False,
                     "association claims unestablished authority")
        _retained_outcomes(p, row)
        index[ident] = row
    return p, reviewer, index


def seal_response(value, pin, h, hpin, reviewer, observations, *, authorized=False):
    """Generate an ordinary handoff response with explicitly bound test observations.

    Metadata-only operation. Native replay is required again by propose_import.
    """
    gate.require(authorized is True, "explicit private local response authorization required")
    p, expected, index = _header(value, pin, h, hpin)
    same(notes._reviewer(reviewer), expected, "response reviewer label differs")
    gate.require(isinstance(observations, list) and 1 <= len(observations) <= handoff.MAX_RESPONSES,
                 "bounded explicit local review observations required")
    rows = []
    for row in observations:
        gate.fields(row, ("task_id", "association_ids", "action", "note",
                          "additional_evidence_references", "responds_to_event_sha256"))
        task = gate._digest(row["task_id"])
        ids = row["association_ids"]
        gate.require(isinstance(ids, list) and 1 <= len(ids) <= notes.MAX_EVIDENCE_PER_EVENT - 2,
                     "bounded explicit association references required")
        ids = [gate._digest(ident) for ident in ids]
        gate.require(len(ids) == len(set(ids)) and set(ids) <= set(index), "invalid local response association")
        gate.require(all(index[ident]["task_id"] == task for ident in ids), "local response crosses journal tasks")
        evidence = [{"kind": "test_observation", "sha256": digest} for digest in
                    [pin, p["inspection_sha256"], *ids]]
        evidence = notes._evidence([*evidence, *notes._evidence(row["additional_evidence_references"])])
        rows.append({"task_id": task, "action": row["action"], "note": row["note"],
                     "evidence_references": evidence, "responds_to_event_sha256": row["responds_to_event_sha256"]})
    return handoff.seal_response(h, hpin, reviewer, rows, authorized=True)


def _binding_inputs(inputs):
    h, hpin, local, local_pin, receipt, receipt_pin, rerun_plan, rerun_plan_pin, report, report_pin, journal, journal_pin, selections, archives, note_inputs = inputs
    return h, hpin, journal, journal_pin, note_inputs


def propose_import(value, pin, response, response_pin, reviewer, observations, *inputs,
                   authorized=False, **kwargs):
    """Verify the supplement and response, then reuse the existing import format."""
    gate.require(authorized is True, "explicit private local note import authorization required")
    h, hpin, journal, journal_pin, note_inputs = _binding_inputs(inputs)
    p = _header(value, pin, h, hpin)[0]
    same(p["journal_sha256"], journal_pin, "local response journal advanced or differs")
    gate.open_envelope(response, handoff.RESPONSE, response_pin)
    same(response, seal_response(value, pin, h, hpin, reviewer, observations, authorized=True),
         "local handoff response does not reproduce")
    verify(value, pin, *inputs, authorized=True, **kwargs)
    return handoff.propose_import(h, hpin, response, response_pin, journal, journal_pin,
                                  note_inputs, authorized=True)


def verify_import(proposal, proposal_pin, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private local note import authorization required")
    gate.open_envelope(proposal, handoff.IMPORT, proposal_pin)
    result = propose_import(*inputs, authorized=True, **kwargs)
    same(proposal, result, "local handoff import does not reproduce")
    return result


def prepare_snapshot(proposal, proposal_pin, value, pin, response, response_pin,
                     reviewer, observations, *inputs, authorized=False, **kwargs):
    """Return canonical candidate snapshot components without modifying the journal."""
    gate.require(authorized is True, "explicit private local snapshot authorization required")
    verify_import(proposal, proposal_pin, value, pin, response, response_pin,
                  reviewer, observations, *inputs, authorized=True, **kwargs)
    h, hpin, journal, journal_pin, note_inputs = _binding_inputs(inputs)
    return snapshot.from_handoff(proposal, proposal_pin, h, hpin, response, response_pin,
                                 journal, journal_pin, note_inputs, authorized=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify", "seal-response", "propose-import", "verify-import", "prepare-snapshot", "verify-snapshot"):
        command = sub.add_parser(action)
        for key in ("handoff", "handoff-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action != "capture":
            for key in ("supplement", "supplement-sha256"):
                command.add_argument("--" + key, required=True)
        if action in ("seal-response", "propose-import", "verify-import", "prepare-snapshot", "verify-snapshot"):
            for key in ("reviewer", "response-input"):
                command.add_argument("--" + key, required=True)
        if action in ("propose-import", "verify-import", "prepare-snapshot", "verify-snapshot"):
            for key in ("response", "response-sha256"):
                command.add_argument("--" + key, required=True)
        if action in ("verify-import", "prepare-snapshot", "verify-snapshot"):
            for key in ("proposal", "proposal-sha256"):
                command.add_argument("--" + key, required=True)
        if action in ("prepare-snapshot", "verify-snapshot"):
            command.add_argument("--candidate-directory", required=True)
        if action == "verify-snapshot":
            command.add_argument("--snapshot", required=True)
            command.add_argument("--snapshot-sha256", required=True)
        if action != "seal-response":
            for key in ("inspection", "inspection-sha256", "receipt", "receipt-sha256",
                        "rerun-plan", "rerun-plan-sha256", "changed-test-report", "changed-test-report-sha256",
                        "journal", "journal-sha256", "selection", "archives",
                        "review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                        "repository", "package", "manifest-sha256", "package-sha256",
                        "provider-plan", "provider-plan-sha256", "provider-observation",
                        "provider-observation-sha256", "provider-export", "provider-export-sha256"):
                command.add_argument("--" + key, required=True)
            command.add_argument("--resolutions")
            command.add_argument("--resolutions-sha256")
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def _cli_inputs(a, h):
    return (h, a.handoff_sha256, gate.read_json(a.inspection), a.inspection_sha256,
            gate.read_json(a.receipt), a.receipt_sha256, gate.read_json(a.rerun_plan), a.rerun_plan_sha256,
            gate.read_json(a.changed_test_report), a.changed_test_report_sha256,
            gate.read_json(a.journal), a.journal_sha256, gate.read_json(a.selection),
            tested._read_archives(a.archives), view.cli_inputs(a))


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        protected = () if a.action == "seal-response" else (a.repository, a.events, a.archives)
        if a.action == "verify-snapshot":
            protected = (*protected, a.candidate_directory)
        target = bundle._target(a.output, *protected)
        if a.action == "prepare-snapshot":
            candidate = snapshot._new_directory(a.candidate_directory, a.repository, a.events, a.archives)
            resolved, receipt_path = candidate.resolve(), Path(target).resolve()
            gate.require(receipt_path != resolved and resolved not in receipt_path.parents
                         and receipt_path not in resolved.parents,
                         "snapshot receipt must be outside candidate directory")
        h = gate.read_json(a.handoff)
        if a.action == "seal-response":
            result = seal_response(gate.read_json(a.supplement), a.supplement_sha256,
                                   h, a.handoff_sha256, a.reviewer, gate.read_json(a.response_input),
                                   authorized=a.confirm_private_custody)
        else:
            inputs = _cli_inputs(a, h)
            kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                          resolutions_pin=a.resolutions_sha256, authorized=a.confirm_private_custody)
            if a.action == "capture":
                result = capture(*inputs, **kwargs)
            else:
                value = gate.read_json(a.supplement)
                if a.action == "verify":
                    result = verify(value, a.supplement_sha256, *inputs, **kwargs)
                else:
                    response = (value, a.supplement_sha256, gate.read_json(a.response), a.response_sha256,
                                a.reviewer, gate.read_json(a.response_input), *inputs)
                    if a.action == "propose-import":
                        result = propose_import(*response, **kwargs)
                    elif a.action == "verify-import":
                        result = verify_import(gate.read_json(a.proposal), a.proposal_sha256, *response, **kwargs)
                    else:
                        # Candidate-directory writes happen only after the supplement,
                        # ordinary response and native import independently reproduce.
                        computed = prepare_snapshot(gate.read_json(a.proposal), a.proposal_sha256,
                                                    *response, **kwargs)
                        result, events_ = computed
                        if a.action == "prepare-snapshot":
                            snapshot.write_candidate(a.candidate_directory, result, events_,
                                                     a.repository, a.events, a.archives,
                                                     authorized=a.confirm_private_custody)
                        else:
                            result = snapshot.verify_candidate(gate.read_json(a.snapshot), a.snapshot_sha256,
                                                               a.candidate_directory, computed,
                                                               authorized=a.confirm_private_custody)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local rerun handoff unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
