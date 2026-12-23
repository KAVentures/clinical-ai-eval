"""Join whole-tree content accounting to the existing native review workflow.

The source audit accounts for each declared proposal separately. The
multi-dependency gate additionally accounts for every exact candidate
tree entry, including changes outside the frozen dependency roster.
This adapter links its unresolved paths and differences to existing
branch/path review tasks and the independent review journal. It does
not create or resolve tasks, choose resolution entries or approve edits.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_multi_dependency_content as content
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-native-content-accounting-view/1"
FLAGS = tuple(sorted(set(content.FLAGS) | set(view.FLAGS) | {
    "resolution_basis_independently_validated",
    "note_digest_establishes_approval",
    "new_review_tasks_created",
}))
LIMITATIONS = (
    "This view replays the original native provider review, note journal and exact dependency source audit.",
    "Whole-tree accounting includes proposed paths, incompatible prefix endpoints and candidate-only changes.",
    "Existing task links are exact source-reference links; an outside-proposal path may have no specific source task.",
    "A basis digest can match a retained active note commitment without proving that the note approves a resolution.",
    "Withdrawn or unrecognized basis digests remain distinguishable; no basis is implicitly approved.",
    "Resolution choices must be explicitly supplied; the tool never fills a resolution specification from candidate contents.",
    "Exact tree accounting, ancestry, note counts and task links do not establish clinical or semantic equivalence.",
    "No review task, requirement, dependency supersession, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _native_inputs(note_inputs):
    repository, raw, manifest_pin, package_pin = note_inputs[-1][:4]
    manifest, members = bundle.open_package(raw, manifest_pin, authorized=True)
    roster = bundle._json(members["roster.json"])
    pin = manifest["payload"]["semantic_pins"]["dependency_roster_sha256"]
    retained = audit.capture(repository, roster, pin)
    return repository, roster, pin, retained, retained["sha256"]


def _note_summary(row):
    gate.require(row["task_closed"] is False and row["independent_review_required"] is True,
                 "review task claims unestablished authority")
    return {
        "journal_task_id": gate._digest(row["task_id"]),
        "manual_note_state": row["manual_note_state"],
        "note_count": row["note_count"],
        "active_note_count": row["active_note_count"],
        "active_disagreement_count": row["active_disagreement_count"],
        "active_followup_count": row["active_followup_count"],
        "active_note_sha256": row["active_note_sha256"],
        "withdrawn_note_sha256": row["withdrawn_note_sha256"],
        "task_closed": False,
    }


def _task_index(p):
    tasks, references = {}, defaultdict(list)

    def add(summary, kind):
        row = _note_summary(summary)
        ident = row["journal_task_id"]
        gate.require(ident not in tasks, "duplicate journal task identity")
        tasks[ident] = {**row, "kind": kind}
        return ident

    for branch in p["branches"]:
        number = branch["dependency_pr"]
        branch_id = add(branch["branch_note_summary"], "dependency_branch")
        for path in branch["paths"]:
            specific = path["specific_path_task"]
            ident = branch_id if specific is None else add(specific["note_summary"], "dependency_path")
            references[path["path"]].append({
                "dependency_pr": number,
                "fork_entry": path["fork_entry"],
                "proposed_entry": path["proposed_entry"],
                "main_entry": path["reviewed_main_entry"],
                "candidate_entry": path["candidate_entry"],
                "candidate_state": path["candidate_state"],
                "reviewed_main_state": path["reviewed_main_state"],
                "review_task_state": path["review_task_state"],
                "journal_task_id": ident,
                "branch_journal_task_id": branch_id,
                "linked_requirements": [] if path["selected_artifact"] is None else
                path["selected_artifact"]["linked_master_requirement_ids"],
            })
    independent = None
    for row in p["other_review_tasks"]:
        ident = add(row["note_summary"], row["kind"])
        if row["kind"] == "independent_review" and row["subject"]["review_scope"] == "native_replay_review":
            gate.require(independent is None, "duplicate native replay review task")
            independent = ident
    gate.require(independent is not None, "native replay review obligation missing")
    same(len(tasks), p["journal_task_count"], "journal task roster differs")
    same(sum(len(rows) for rows in references.values()), p["source_path_reference_count"],
         "reconciliation source reference denominator differs")
    return tasks, references, independent


def _basis_index(tasks):
    active, withdrawn = {}, {}
    for ident, task in tasks.items():
        for key, index in (("active_note_sha256", active), ("withdrawn_note_sha256", withdrawn)):
            for pin in task[key]:
                gate.require(pin not in index, "duplicate retained note commitment")
                index[gate._digest(pin)] = ident
    gate.require(not set(active) & set(withdrawn), "note commitment is both active and withdrawn")
    return active, withdrawn


def _basis(row, linked, active, withdrawn):
    if row is None:
        return None
    digest = row["basis_sha256"]
    ident = active.get(digest) or withdrawn.get(digest)
    if ident is None:
        state = "not_a_retained_note_commitment"
    elif digest in withdrawn:
        state = "withdrawn_note_commitment"
    elif ident in linked:
        state = "active_note_on_linked_task"
    else:
        state = "active_note_on_other_task"
    return {
        "basis_sha256": digest,
        "retained_note_state": state,
        "journal_task_id": ident,
        "basis_approval_established": False,
    }


def _paths(p, q, reconciliation, resolutions):
    tasks, references, independent = _task_index(reconciliation)
    active, withdrawn = _basis_index(tasks)
    proposals = {row["path"]: row for row in p["proposal_paths"]}
    outside = {row["path"]: row for row in p["outside_proposal_candidate_changes"]}
    diffs = {row["path"]: row for row in q["differences"]}
    specified = {} if resolutions is None else {row["path"]: row for row in resolutions["payload"]["rows"]}
    required = set(p["required_resolution_paths"])
    pending = set(q["remaining_required_resolution_paths"])
    same(sorted(proposals), sorted(references), "native proposal path roster differs")
    same(len(proposals), p["proposal_path_count"], "proposal path count differs")
    same(len(outside), p["outside_proposal_candidate_change_count"], "outside proposal change count differs")
    same(len(diffs), q["difference_count"], "candidate difference count differs")
    overlap = defaultdict(set)
    for conflict in p["provisional_file_directory_conflicts"]:
        a, b = conflict["file"], conflict["descendant"]
        overlap[a].add(b)
        overlap[b].add(a)
    rows = []
    for path in sorted(set(proposals) | set(outside) | set(diffs) | set(specified) | required):
        proposal = proposals.get(path)
        outside_row = outside.get(path)
        difference = diffs.get(path)
        chosen = specified.get(path)
        refs = references.get(path, [])
        if proposal is not None:
            same(len(refs), proposal["proposal_reference_count"], "native proposal reference count differs")
            by_pr = {ref["dependency_pr"]: ref for ref in refs}
            same(sorted(by_pr), [ref["dependency_pr"] for ref in proposal["proposal_references"]],
                 "native proposal reference roster differs")
            for ref in proposal["proposal_references"]:
                observed = by_pr[ref["dependency_pr"]]
                for key in ("fork_entry", "proposed_entry", "candidate_state"):
                    same(observed[key], ref[key], "native proposal source reference differs")
                same(observed["reviewed_main_state"], ref["main_state"], "native proposal main state differs")
                same(observed["main_entry"], proposal["reviewed_main_entry"], "native proposal main entry differs")
                same(observed["candidate_entry"], proposal["candidate_entry"], "native proposal candidate entry differs")
        linked = {ref["journal_task_id"] for ref in refs}
        # Prefix-related tasks remain visible, even for an unchanged
        # reviewed-main endpoint with no direct proposal reference.
        neighbors = sorted(overlap[path])
        related = {ref["journal_task_id"] for other in neighbors for ref in references.get(other, [])}
        context = sorted(linked | related | {independent})
        if path in pending:
            state = "explicit_resolution_required"
        elif difference is not None:
            state = "candidate_content_differs"
        elif chosen is not None:
            state = "explicit_specification_matches_candidate"
        else:
            state = "exact_proposal_or_main_entry_observed"
        rows.append({
            "path": path,
            "accounting_state": state,
            "proposal_state": None if proposal is None else proposal["state"],
            "proposal_reference_count": len(refs),
            "proposal_references": refs,
            "outside_proposal_candidate_change": outside_row,
            "required_resolution_in_frozen_plan": path in required,
            "remaining_required_resolution": path in pending,
            "prefix_conflict_related_paths": neighbors,
            "candidate_difference": difference,
            "explicit_specification": chosen,
            "basis_observation": _basis(chosen, set(context), active, withdrawn),
            "direct_source_journal_task_ids": sorted(linked),
            "prefix_related_journal_task_ids": sorted(related),
            "independent_native_review_task_id": independent,
            "review_context_task_ids": context,
            "review_task_closed": False,
        })
    # Each source reference is retained exactly once in path navigation;
    # task summaries remain a unique separate table to avoid double count.
    same(sum(row["proposal_reference_count"] for row in rows), p["proposal_reference_count"],
         "accounting reference denominator differs")
    same(sum(row["remaining_required_resolution"] for row in rows), len(pending),
         "remaining resolution denominator differs")
    same(sum(row["candidate_difference"] is not None for row in rows), q["difference_count"],
         "accounting difference denominator differs")
    used = {ident for row in rows for ident in row["review_context_task_ids"]}
    return rows, [tasks[ident] for ident in sorted(used)], independent


def _project(reconciliation, plan, checked, resolutions):
    v, p, q = (item["payload"] for item in (reconciliation, plan, checked))
    same(v["dependency_audit_sha256"], p["dependency_audit_sha256"], "content audit pin differs")
    same(v["candidate_source_commit"], p["candidate_commit"], "content candidate differs")
    same(v["reviewed_main_commit"], p["reviewed_main_commit"], "content reviewed main differs")
    same(v["identity"]["pr_number"], p["candidate_pr"], "content candidate PR differs")
    same(v["branch_count"], p["dependency_branch_count"], "content branch denominator differs")
    same(v["source_path_reference_count"], p["proposal_reference_count"], "content reference denominator differs")
    same(v["unique_changed_path_count"], p["proposal_path_count"], "content unique proposal path count differs")
    same(q["plan_sha256"], plan["sha256"], "content check plan pin differs")
    same(q["resolutions_sha256"], None if resolutions is None else resolutions["sha256"], "content check resolution pin differs")
    rows, tasks, independent = _paths(p, q, v, resolutions)
    result = gate.seal(SCHEMA, {
        "identity": v["identity"],
        "native_provider_review_sha256": v["native_provider_review_sha256"],
        "reconciliation_sha256": reconciliation["sha256"],
        "review_journal_sha256": v["review_journal_sha256"],
        "dependency_audit_sha256": v["dependency_audit_sha256"],
        "content_plan_sha256": plan["sha256"],
        "content_check_sha256": checked["sha256"],
        "resolutions_sha256": q["resolutions_sha256"],
        "candidate_source_commit": p["candidate_commit"],
        "reviewed_main_commit": p["reviewed_main_commit"],
        "candidate_tree_sha256": q["candidate_tree_sha256"],
        "expected_tree_sha256": q["expected_tree_sha256"],
        "candidate_path_count": q["candidate_path_count"],
        "expected_path_count": q["expected_path_count"],
        "proposal_path_count": p["proposal_path_count"],
        "proposal_reference_count": p["proposal_reference_count"],
        "outside_proposal_candidate_change_count": p["outside_proposal_candidate_change_count"],
        "required_resolution_path_count": len(p["required_resolution_paths"]),
        "remaining_required_resolution_count": len(q["remaining_required_resolution_paths"]),
        "candidate_difference_count": q["difference_count"],
        "exact_candidate_content_accounted_for": q["exact_candidate_content_accounted_for"],
        "all_declared_dependency_heads_ancestors": q["all_declared_dependency_heads_ancestors"],
        "accounted_navigation_path_count": len(rows),
        "navigation_paths": rows,
        "linked_distinct_journal_task_count": len(tasks),
        "linked_journal_tasks": tasks,
        "independent_native_review_task_id": independent,
        "observed_blockers": v["observed_blockers"],
        "unclassified_open_pr_numbers": v["unclassified_open_pr_numbers"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "native content accounting view exceeds budget")
    return result


def capture_components(*note_inputs, resolutions=None, resolutions_pin=None, authorized=False):
    """Return canonical components for one complete private export."""
    gate.require(authorized is True, "explicit private content accounting authorization required")
    gate.require((resolutions is None) == (resolutions_pin is None), "resolution and independent pin required together")
    reconciliation, roster, roster_pin, retained = view._capture_components(*note_inputs, authorized=True)
    repository = note_inputs[-1][0]
    plan, provisional, candidate = content._from_replayed_audit(
        repository, roster, roster_pin, retained, retained["sha256"])
    checked = content._check_replayed(plan, plan["sha256"], provisional, candidate,
                                     resolutions=resolutions, resolutions_pin=resolutions_pin)
    return reconciliation, plan, checked, _project(reconciliation, plan, checked, resolutions)


def capture(*note_inputs, resolutions=None, resolutions_pin=None, authorized=False):
    return capture_components(*note_inputs, resolutions=resolutions, resolutions_pin=resolutions_pin,
                              authorized=authorized)[-1]


def verify(report, pin, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private content accounting authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True, **kwargs)
    same(report, result, "native content accounting view does not reproduce")
    return result


def parser(*, formats=None, archives_required=False):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if formats is not None:
            command.add_argument("--format", required=True, choices=formats)
        if archives_required:
            command.add_argument("--archives", required=True)
        command.add_argument("--resolutions")
        command.add_argument("--resolutions-sha256")
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository, a.events)
        inputs = view.cli_inputs(a)
        kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                      resolutions_pin=a.resolutions_sha256, authorized=a.confirm_private_custody)
        result = (capture(*inputs, **kwargs) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs, **kwargs))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private native content accounting unavailable; no merge conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
