"""Complete dependency reconciliation navigation from native issue 160 evidence.

This adapter joins the existing provider review, exact Git dependency
audit, master capability matrix and append-only manual review journal.
Every changed path in every declared proposal remains represented,
including matching paths with no special path-review task. It does not
modify source, adjudicate semantic equivalence, or authorize supersession.
Private note text and self-declared reviewer labels are not exported.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_integration_review_brief as brief
from . import issue160_native_capability_matrix as matrix
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_notes as notes
from . import issue160_source_review_packets as packets

SCHEMA = "issue160-native-source-reconciliation-view/1"
PATH_TASK_STATES = ("specific_path_review_required", "branch_review_only")
NOTE_STATES = ("no_notes", "notes_recorded", "all_notes_withdrawn")
FLAGS = (
    "semantic_equivalence_established",
    "dependency_supersession_authorized",
    "provider_export_authenticated",
    "reviewer_identity_authenticated",
    "review_completion_established",
    "clinical_validation",
    "merge_authorized",
    "deployment_authorized",
)
LIMITATIONS = (
    "Each path is an exact changed-path reference in one frozen dependency proposal.",
    "Exact matching Git entries are not proof of semantic equivalence or complete functionality.",
    "A branch without special path tasks still requires independent branch review.",
    "Exact selected artifact links are path equality only; other changes are not necessarily irrelevant.",
    "Notes retain commitments and counts, not private text or reviewer labels; they do not close tasks.",
    "Provider observations describe retained metadata, not necessarily the live PR roster.",
    "Shared or prefix-overlapping proposals do not establish an actual merge conflict.",
    "No review, requirement, dependency supersession, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _index(rows, key):
    gate.require(isinstance(rows, list), "bounded reconciliation row roster required")
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(ident not in result, "duplicate reconciliation row identity")
        result[ident] = row
    return result


def _note_summary(row):
    """Keep note state and exact commitments, but not reviewer labels."""
    state = row["manual_note_state"]
    gate.require(state in NOTE_STATES, "invalid note state")
    for key in ("note_count", "active_note_count", "active_observation_count",
                "active_followup_count", "active_disagreement_count"):
        gate.require(type(row[key]) is int and row[key] >= 0, "invalid note denominator")
    same(row["note_count"], len(row["note_sha256"]), "note denominator differs")
    same(row["active_note_count"], len(row["active_note_sha256"]), "active note denominator differs")
    same(row["active_note_count"], sum(row[key] for key in (
        "active_observation_count", "active_followup_count", "active_disagreement_count")),
         "active note outcome denominator differs")
    same(state, "notes_recorded" if row["active_note_count"] else
         "all_notes_withdrawn" if row["note_count"] else "no_notes", "note state differs")
    gate.require(row["task_closed"] is False and row["review_completion_established"] is False
                 and row["independent_review_required"] is True, "note claims unestablished authority")
    return {
        "task_id": row["task_id"],
        "role_proposed": row["role_proposed"],
        "manual_note_state": state,
        "note_count": row["note_count"],
        "active_note_count": row["active_note_count"],
        "active_observation_count": row["active_observation_count"],
        "active_followup_count": row["active_followup_count"],
        "active_disagreement_count": row["active_disagreement_count"],
        "note_sha256": row["note_sha256"],
        "active_note_sha256": row["active_note_sha256"],
        "withdrawn_note_sha256": row["withdrawn_note_sha256"],
        "task_closed": False,
        "independent_review_required": True,
    }


def _note_index(journal):
    source, other = {}, []
    p = journal["payload"]
    same(len(p["task_notes"]), p["task_count"], "journal task count differs")
    for row in p["task_notes"]:
        kind, subject = row["kind"], row["subject"]
        if kind in ("dependency_branch", "dependency_path"):
            ident = subject["source_task_id"]
            gate._digest(ident)
            gate.require(ident not in source, "duplicate source review note subject")
            source[ident] = row
        else:
            other.append({"kind": kind, "subject": subject,
                          "note_summary": _note_summary(row)})
    return source, other


def _components(packet):
    tasks = _index(packet["path_review_tasks"], "task_id")
    membership = {}
    for row in packet["path_navigation_components"]:
        same(len(row["task_ids"]), row["task_count"], "component task denominator differs")
        for ident in row["task_ids"]:
            gate.require(ident in tasks and ident not in membership,
                         "path task has missing or repeated component membership")
            membership[ident] = row["component_id"]
    same(sorted(membership), sorted(tasks), "component task roster differs")
    return membership


def _selected(path, change, number, selected):
    if path not in selected:
        return None
    row = selected[path]
    same(row["base_entry"], change["main_entry"], "selected and audited base entries differ")
    same(row["candidate_entry"], change["candidate_entry"], "selected and audited candidate entries differ")
    refs = [ref for ref in row["exact_dependency_proposals"] if ref["dependency_pr"] == number]
    gate.require(len(refs) == 1, "selected exact dependency reference differs")
    for key in ("change_kind", "main_state", "candidate_state", "proposed_entry"):
        same(refs[0][key], change[key], "selected proposal observation differs")
    return {
        "kind": row["kind"],
        "candidate_source_state": row["candidate_state"],
        "source_disposition": row["disposition"],
        "linked_capability_ids": row["linked_capability_ids"],
        "linked_master_requirement_ids": row["linked_master_requirement_ids"],
    }


def _path_row(number, change, source, selected, source_notes, membership):
    path = change["path"]
    gate.require(change["candidate_state"] in audit.STATES and change["main_state"] in audit.STATES,
                 "unexpected source observation state")
    before, proposed = change["fork_entry"], change["proposed_entry"]
    same(change["main_state"], audit._state(before, proposed, change["main_entry"]),
         "reviewed main state differs from exact entry comparison")
    same(change["candidate_state"], audit._state(before, proposed, change["candidate_entry"]),
         "candidate state differs from exact entry comparison")
    same(change["change_kind"], "added" if before is None else "removed" if proposed is None else "changed",
         "change kind differs from exact entries")
    task = None
    if source is not None:
        for key in ("path", "change_kind", "fork_entry", "proposed_entry", "main_entry",
                    "candidate_entry", "main_state", "candidate_state"):
            same(source[key], change[key], "path packet differs from audited source")
        same(source["dependency_pr"], number, "path packet dependency differs")
        ident = source["task_id"]
        row = source_notes[ident]
        same(row["source_context_sha256"], gate.digest(source), "path journal context differs")
        same(row["subject"]["dependency_pr"], number, "path journal branch differs")
        same(row["subject"]["path"], path, "path journal subject differs")
        task = {
            "source_task_id": ident,
            "navigation_component_id": membership[ident],
            "review_reasons": source["review_reasons"],
            "shared_path_observations": source["shared_path_observations"],
            "prefix_observations": source["prefix_observations"],
            "note_summary": _note_summary(row),
        }
    else:
        gate.require(change["candidate_state"] == "matches_proposal",
                     "unmatched proposal path lacks specific task")
    return {
        "path": path,
        "change_kind": change["change_kind"],
        "fork_entry": change["fork_entry"],
        "proposed_entry": change["proposed_entry"],
        "reviewed_main_entry": change["main_entry"],
        "candidate_entry": change["candidate_entry"],
        "reviewed_main_state": change["main_state"],
        "candidate_state": change["candidate_state"],
        "selected_artifact": _selected(path, change, number, selected),
        "review_task_state": PATH_TASK_STATES[0] if task is not None else PATH_TASK_STATES[1],
        "specific_path_task": task,
        "semantic_review_still_required": True,
    }


def _branch_row(branch, source, provider, matrix_branch, selected, path_tasks, source_notes, membership):
    number = branch["number"]
    for row in (source, provider, matrix_branch):
        same(row["dependency_pr"], number, "dependency identity differs")
    for row in (source, matrix_branch):
        same(row["head_commit"], branch["head_commit"], "dependency head differs")
        same(row["fork_commit"], branch["fork_commit"], "dependency fork differs")
        same(row["changed_path_count"], branch["changed_path_count"], "dependency changed-path count differs")
        same(row["all_proposed_paths_match_candidate"], branch["all_proposed_paths_match_candidate"],
             "dependency proposal observation differs")
    same(provider["frozen_head"], branch["head_commit"], "provider frozen dependency head differs")
    same(provider["candidate_exact_proposal_observed"], branch["all_proposed_paths_match_candidate"],
         "provider source association differs")
    same(provider["branch_review_task_id"], source["branch_review_task_id"], "branch task differs")
    branch_note = source_notes[source["branch_review_task_id"]]
    same(branch_note["source_context_sha256"], gate.digest(source), "branch journal context differs")
    same(branch_note["subject"]["dependency_pr"], number, "branch journal subject differs")
    changes = _index(branch["paths"], "path")
    rows = [_path_row(number, change, path_tasks.get((number, path)), selected, source_notes, membership)
            for path, change in sorted(changes.items())]
    same(len(rows), branch["changed_path_count"], "dependency path denominator differs")
    exact = [row["path"] for row in rows if row["selected_artifact"] is not None]
    same(exact, matrix_branch["exact_selected_paths"], "selected branch path roster differs")
    same(len(exact), matrix_branch["exact_selected_path_count"], "selected path denominator differs")
    specific = [row["specific_path_task"] for row in rows if row["specific_path_task"] is not None]
    same(sorted(row["source_task_id"] for row in specific), sorted(source["path_review_task_ids"]),
         "branch path task roster differs")
    same(sorted(source["path_review_task_ids"]), sorted(provider["path_review_task_ids"]),
         "provider path task roster differs")
    same(len(specific), source["path_review_task_count"], "branch path task denominator differs")
    same(len(rows) - len(specific), source["matching_paths_without_specific_path_task"],
         "branch-only matching path denominator differs")
    candidate_counts = Counter(row["candidate_state"] for row in rows)
    main_counts = Counter(row["reviewed_main_state"] for row in rows)
    same({key: candidate_counts[key] for key in audit.STATES}, branch["candidate_counts"],
         "candidate path-state denominator differs")
    same({key: main_counts[key] for key in audit.STATES}, branch["main_counts"],
         "reviewed main path-state denominator differs")
    same(branch["candidate_counts"], provider["candidate_counts"], "provider candidate counts differ")
    return {
        "dependency_pr": number,
        "title": branch["title"],
        "frozen_draft": branch["draft"],
        "frozen_base_ref": branch["base_ref"],
        "frozen_base_commit": branch["base_commit"],
        "frozen_head_commit": branch["head_commit"],
        "fork_commit": branch["fork_commit"],
        "head_is_ancestor_of_reviewed_main": branch["head_is_ancestor_of_main"],
        "head_is_ancestor_of_candidate": branch["head_is_ancestor_of_candidate"],
        "observed_provider_head": provider["observed_head"],
        "observed_provider_state": provider["observed_state"],
        "observed_provider_merged": provider["observed_merged"],
        "provider_exact_metadata_observed": provider["provider_exact_metadata_observed"],
        "provider_metadata_blockers": provider["provider_metadata_blockers"],
        "empty_proposal": branch["empty_proposal"],
        "all_proposed_paths_match_candidate": branch["all_proposed_paths_match_candidate"],
        "all_proposed_paths_match_reviewed_main": branch["all_proposed_paths_match_main"],
        "changed_path_count": len(rows),
        "candidate_path_state_counts": branch["candidate_counts"],
        "reviewed_main_path_state_counts": branch["main_counts"],
        "selected_path_count": len(exact),
        "other_path_count": len(rows) - len(exact),
        "specific_path_task_count": len(specific),
        "branch_only_path_count": len(rows) - len(specific),
        "branch_source_task_id": source["branch_review_task_id"],
        "branch_note_summary": _note_summary(branch_note),
        "paths": rows,
        "independent_review_required": True,
        "semantic_equivalence_established": False,
        "supersession_authorized": False,
    }


def _project(value, journal, matrix_value, source_report):
    """Private adapter over already independently replayed canonical inputs."""
    p = value["payload"]
    j = journal["payload"]
    m = matrix_value["payload"]
    a = source_report["payload"]
    packet = gate.open_envelope(p["derived_source_packet"], packets.SCHEMA, p["derived_source_packet_sha256"])
    q = gate.open_envelope(p["derived_integration_brief"], brief.SCHEMA, p["derived_integration_brief_sha256"])
    same(j["native_provider_review_sha256"], value["sha256"], "journal review pin differs")
    for row in (j, m, q):
        same(row["identity"], p["identity"], "reconciliation candidate identity differs")
    same(m["combined_observation_sha256"], p["combined_observation_sha256"], "matrix native pin differs")
    same(m["package_sha256"], p["package_sha256"], "matrix package pin differs")
    same(m["manifest_sha256"], p["manifest_sha256"], "matrix manifest pin differs")
    same(source_report["sha256"], p["derived_dependency_audit_sha256"], "audited source pin differs")
    same(source_report["sha256"], m["dependency_report_sha256"], "matrix audited source pin differs")
    same(a["candidate_commit"], m["candidate_source_commit"], "candidate source differs")
    same(a["main_commit"], m["reviewed_main_commit"], "reviewed main source differs")
    same(a["candidate_tree_sha256"], m["candidate_complete_tree_sha256"], "candidate source tree differs")
    same(a["main_tree_sha256"], m["reviewed_main_complete_tree_sha256"], "reviewed main tree differs")
    same(a["roster_sha256"], q["source_roster_sha256"], "frozen source roster differs")
    same(a["source_reference_count"], packet["source_reference_count"], "source reference count differs")
    branches = _index(a["branches"], "number")
    source_branches = _index(packet["branch_review_packets"], "dependency_pr")
    provider_branches = _index(q["dependency_reviews"], "dependency_pr")
    matrix_branches = _index(m["dependency_proposals"], "dependency_pr")
    for rows in (source_branches, provider_branches, matrix_branches):
        same(sorted(branches), sorted(rows), "dependency review roster differs")
    same(len(branches), a["branch_count"], "audit branch denominator differs")
    same(len(branches), m["declared_dependency_count"], "matrix branch denominator differs")
    selected = _index(m["selected_artifacts"], "path")
    source_notes, other_tasks = _note_index(journal)
    membership = _components(packet)
    path_tasks = {}
    for row in packet["path_review_tasks"]:
        key = (row["dependency_pr"], row["path"])
        gate.require(key not in path_tasks and key[0] in branches, "invalid source path task key")
        path_tasks[key] = row
    expected_notes = {row["branch_review_task_id"] for row in source_branches.values()} | {
        row["task_id"] for row in path_tasks.values()}
    same(sorted(source_notes), sorted(expected_notes), "source journal task roster differs")
    rows = [_branch_row(branch, source_branches[n], provider_branches[n], matrix_branches[n],
                        selected, path_tasks, source_notes, membership)
            for n, branch in sorted(branches.items())]
    references = sum(row["changed_path_count"] for row in rows)
    same(references, a["source_reference_count"], "source reference denominator differs")
    same(sum(row["specific_path_task_count"] for row in rows), len(path_tasks),
         "source path task denominator differs")
    same(len(path_tasks), packet["path_review_task_count"], "source packet task count differs")
    same(len(source_notes) + len(other_tasks), j["task_count"], "journal navigation denominator differs")
    path_refs = defaultdict(list)
    for branch in rows:
        for path in branch["paths"]:
            path_refs[path["path"]].append(branch["dependency_pr"])
    counts = Counter(path["candidate_state"] for row in rows for path in row["paths"])
    result = gate.seal(SCHEMA, {
        "identity": p["identity"],
        "native_provider_review_sha256": value["sha256"],
        "review_journal_sha256": journal["sha256"],
        "review_plan_sha256": j["plan_sha256"],
        "review_event_sha256": j["event_sha256"],
        "matrix_sha256": matrix_value["sha256"],
        "dependency_audit_sha256": source_report["sha256"],
        "source_packet_sha256": p["derived_source_packet_sha256"],
        "combined_observation_sha256": p["combined_observation_sha256"],
        "provider_observation_sha256": p["provider_observation_sha256"],
        "reviewed_main_commit": a["main_commit"],
        "candidate_source_commit": a["candidate_commit"],
        "branch_count": len(rows),
        "source_path_reference_count": references,
        "unique_changed_path_count": len(path_refs),
        "candidate_path_reference_state_counts": {state: counts[state] for state in audit.STATES},
        "selected_path_reference_count": sum(row["selected_path_count"] for row in rows),
        "other_path_reference_count": sum(row["other_path_count"] for row in rows),
        "specific_path_task_count": len(path_tasks),
        "branch_only_path_count": references - len(path_tasks),
        "source_review_task_count": len(source_notes),
        "other_review_task_count": len(other_tasks),
        "journal_task_count": j["task_count"],
        "journal_event_count": j["event_count"],
        "tasks_with_active_notes": j["tasks_with_active_notes"],
        "tasks_with_active_disagreement": j["tasks_with_active_disagreement"],
        "branches": rows,
        "unique_changed_paths": [{"path": path, "dependency_prs": numbers}
                                 for path, numbers in sorted(path_refs.items())],
        "navigation_components": packet["path_navigation_components"],
        "other_review_tasks": other_tasks,
        "observed_blockers": q["observed_blockers"],
        "unclassified_open_pr_numbers": q["unclassified_open_pr_numbers"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "source reconciliation view exceeds limit")
    return result


def _capture_components(plan, plan_pin, value, value_pin, events, event_pins, native_inputs, *, authorized=False):
    """Replay the original note chain and underlying exact source/provider evidence."""
    gate.require(authorized is True, "explicit private reconciliation authorization required")
    journal = notes.capture(plan, plan_pin, value, value_pin, events, event_pins,
                            native_inputs, authorized=True)
    repository, raw, manifest_pin, package_pin = native_inputs[:4]
    matrix_value = matrix.capture(repository, raw, manifest_pin, package_pin, authorized=True)
    manifest, members = bundle.open_package(raw, manifest_pin, authorized=True)
    roster = bundle._json(members["roster.json"])
    roster_pin = manifest["payload"]["semantic_pins"]["dependency_roster_sha256"]
    source_report = audit.capture(repository, roster, roster_pin)
    return _project(value, journal, matrix_value, source_report), roster, roster_pin, source_report


def capture(plan, plan_pin, value, value_pin, events, event_pins, native_inputs, *, authorized=False):
    return _capture_components(plan, plan_pin, value, value_pin, events, event_pins,
                               native_inputs, authorized=authorized)[0]


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private reconciliation authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(result, report, "source reconciliation view does not reproduce")
    return result


def parser(*, table_choices=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if table_choices is not None:
            command.add_argument("--table", required=True, choices=table_choices)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def cli_inputs(a):
    plan = gate.read_json(a.plan)
    value = gate.read_json(a.review)
    pins = gate.read_json(a.event_pins)
    events = notes._read_events(a.events, pins)
    return (plan, a.plan_sha256, value, a.review_sha256, events, pins, notes._native_inputs(a))


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        out = bundle._target(a.output, a.repository, a.events)
        inputs = cli_inputs(a)
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs,
                         authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source reconciliation view unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
