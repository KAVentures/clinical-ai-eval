"""Export deterministic advisory reconciliation tables from native evidence.

CSV is a navigation view, never an input to the source audit or review
journal. Reuse the private review directory's scalar/formula guard.
The same changed path may occur in multiple proposals; each reference
retains its own branch and source task identity.
"""
from __future__ import annotations

import hashlib
import sys

from . import issue160_integration_gate as gate
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory

TABLES = ("branches", "paths", "tasks", "components", "requirement-links", "unique-paths")


def _notes(row):
    return (row["task_id"], row["manual_note_state"], row["note_count"],
            row["active_note_count"], row["active_observation_count"],
            row["active_followup_count"], row["active_disagreement_count"])


NOTE_HEADERS = ("journal_task_id", "manual_note_state", "retained_note_events",
                "active_notes", "active_observations", "active_followups", "active_disagreements")


def _entry(entry):
    if entry is None:
        return (None, None, None)
    return (entry["mode"], entry["type"], entry["oid"])


def _entry_headers(prefix):
    return tuple(prefix + "_" + suffix for suffix in ("mode", "type", "git_oid"))


def _branch_rows(p):
    for row in p["branches"]:
        counts = row["candidate_path_state_counts"]
        yield (
            row["dependency_pr"], row["title"], row["frozen_draft"],
            row["frozen_base_ref"], row["frozen_base_commit"], row["frozen_head_commit"],
            row["fork_commit"], row["head_is_ancestor_of_reviewed_main"], row["head_is_ancestor_of_candidate"],
            row["observed_provider_head"], row["observed_provider_state"], row["observed_provider_merged"],
            row["provider_exact_metadata_observed"], directory._join(row["provider_metadata_blockers"]),
            row["empty_proposal"], row["all_proposed_paths_match_candidate"], row["all_proposed_paths_match_reviewed_main"],
            row["changed_path_count"], counts["matches_proposal"], counts["matches_fork_base"],
            counts["different_from_both"], row["selected_path_count"], row["other_path_count"],
            row["specific_path_task_count"], row["branch_only_path_count"],
            row["branch_source_task_id"], *_notes(row["branch_note_summary"]), False, False,
        )


def _branches(p):
    rows = list(_branch_rows(p))
    view.same(len(rows), p["branch_count"], "export branch denominator differs")
    return directory._csv((
        "dependency_pr", "title", "frozen_draft", "frozen_base_ref", "frozen_base_commit",
        "frozen_head_commit", "fork_commit", "head_ancestor_of_reviewed_main", "head_ancestor_of_candidate",
        "observed_provider_head", "observed_provider_state", "observed_provider_merged",
        "provider_exact_metadata_observed", "provider_metadata_blockers", "empty_proposal",
        "all_proposed_paths_match_candidate", "all_proposed_paths_match_reviewed_main",
        "changed_path_references", "matches_proposal", "matches_fork_base", "different_from_both",
        "selected_path_references", "other_path_references", "specific_path_tasks", "branch_only_paths",
        "branch_source_task_id", *NOTE_HEADERS, "semantic_equivalence_established", "supersession_authorized",
    ), rows)


def _path_rows(p):
    for branch in p["branches"]:
        for row in branch["paths"]:
            selected = row["selected_artifact"] or {}
            specific = row["specific_path_task"]
            yield (
                branch["dependency_pr"], row["path"], row["change_kind"], row["reviewed_main_state"],
                row["candidate_state"], *_entry(row["fork_entry"]), *_entry(row["proposed_entry"]),
                *_entry(row["reviewed_main_entry"]), *_entry(row["candidate_entry"]),
                row["selected_artifact"] is not None, selected.get("kind"), selected.get("candidate_source_state"),
                selected.get("source_disposition"), directory._join(selected.get("linked_capability_ids", [])),
                directory._join(selected.get("linked_master_requirement_ids", [])),
                row["review_task_state"], branch["branch_note_summary"]["task_id"],
                None if specific is None else specific["source_task_id"],
                None if specific is None else specific["navigation_component_id"],
                None if specific is None else directory._join(specific["review_reasons"]),
                *((None,) * len(NOTE_HEADERS) if specific is None else _notes(specific["note_summary"])),
                row["semantic_review_still_required"],
            )


def _paths(p):
    rows = list(_path_rows(p))
    view.same(len(rows), p["source_path_reference_count"], "export path denominator differs")
    view.same(len({(row[0], row[1]) for row in rows}), len(rows), "duplicate exported proposal path")
    return directory._csv((
        "dependency_pr", "path", "change_kind", "reviewed_main_state", "candidate_state",
        *_entry_headers("fork"), *_entry_headers("proposed"), *_entry_headers("reviewed_main"),
        *_entry_headers("candidate"), "selected_artifact", "artifact_kind", "candidate_source_state",
        "source_disposition", "linked_capabilities", "linked_requirements",
        "review_task_state", "branch_journal_task_id", "specific_source_task_id",
        "navigation_component_id", "review_reasons", *NOTE_HEADERS, "semantic_review_still_required",
    ), rows)


def _task_rows(p):
    for branch in p["branches"]:
        yield ("dependency_branch", branch["dependency_pr"], None, None, None, None,
               None, branch["branch_source_task_id"], None, *_notes(branch["branch_note_summary"]),
               branch["branch_note_summary"]["role_proposed"], False)
        for row in branch["paths"]:
            task = row["specific_path_task"]
            if task is None:
                continue
            yield ("dependency_path", branch["dependency_pr"], row["path"], None, None, None,
                   None, task["source_task_id"], task["navigation_component_id"], *_notes(task["note_summary"]),
                   task["note_summary"]["role_proposed"], False)
    for row in p["other_review_tasks"]:
        subject = row["subject"]
        note = row["note_summary"]
        yield (row["kind"], None, None, subject.get("origin"), subject.get("label"),
               subject.get("requirement_or_anchor_id"), subject.get("review_scope"),
               None, None, *_notes(note), note["role_proposed"], False)


def _tasks(p):
    rows = list(_task_rows(p))
    view.same(len(rows), p["journal_task_count"], "export journal task denominator differs")
    view.same(len({row[9] for row in rows}), len(rows), "duplicate exported journal task")
    return directory._csv((
        "kind", "dependency_pr", "path", "blocker_origin", "blocker_label",
        "requirement_or_anchor_id", "independent_review_scope", "source_task_id",
        "navigation_component_id", *NOTE_HEADERS, "proposed_role", "task_closed",
    ), rows)


def _components(p):
    tasks = {}
    for branch in p["branches"]:
        for path in branch["paths"]:
            task = path["specific_path_task"]
            if task is not None:
                tasks[task["source_task_id"]] = (branch["dependency_pr"], path["path"], task)
    rows = []
    for component in p["navigation_components"]:
        for ident in component["task_ids"]:
            number, path, task = tasks[ident]
            rows.append((component["component_id"], component["task_count"], number, path, ident,
                         task["note_summary"]["task_id"], component["contains_shared_path"],
                         component["contains_prefix_overlap"], False))
    view.same(len(rows), p["specific_path_task_count"], "export component membership denominator differs")
    view.same(len({row[4] for row in rows}), len(rows), "duplicate exported component task")
    return directory._csv((
        "component_id", "component_task_count", "dependency_pr", "path", "source_task_id",
        "journal_task_id", "shared_proposal_path", "prefix_overlap", "merge_conflict_established",
    ), rows)


def _requirements(p):
    """Normalized exact path-to-requirement links, not inferred dependencies."""
    rows = []
    for branch in p["branches"]:
        for path in branch["paths"]:
            item = path["selected_artifact"]
            if item is None:
                continue
            for ident in item["linked_master_requirement_ids"]:
                rows.append((branch["dependency_pr"], path["path"], ident, item["kind"],
                             path["candidate_state"], item["candidate_source_state"]))
    view.same(len({row[:3] for row in rows}), len(rows), "duplicate exported requirement link")
    return directory._csv(("dependency_pr", "path", "requirement_id", "artifact_kind",
                           "candidate_proposal_state", "candidate_source_state"), rows)


def _unique_paths(p):
    rows = [(row["path"], len(row["dependency_prs"]), directory._join(row["dependency_prs"]))
            for row in p["unique_changed_paths"]]
    view.same(len(rows), p["unique_changed_path_count"], "export unique path denominator differs")
    view.same(sum(row[1] for row in rows), p["source_path_reference_count"], "export path reference denominator differs")
    return directory._csv(("path", "proposing_dependency_count", "proposing_dependency_prs"), rows)


def _render(report, table):
    p = report["payload"]
    renderers = {"branches": _branches, "paths": _paths, "tasks": _tasks,
                 "components": _components, "requirement-links": _requirements, "unique-paths": _unique_paths}
    gate.require(table in renderers, "unsupported reconciliation table")
    return renderers[table](p)


def capture(table, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private reconciliation export authorization required")
    gate.require(table in TABLES, "unsupported reconciliation table")
    return _render(view.capture(*inputs, authorized=True), table)


def verify(retained, pin, table, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private reconciliation export authorization required")
    gate.require(isinstance(retained, bytes) and 0 < len(retained) <= directory.MAX_CSV_BYTES,
                 "bounded reconciliation CSV required")
    gate.require(hashlib.sha256(retained).hexdigest() == gate._digest(pin), "retained CSV byte digest differs")
    result = capture(table, *inputs, authorized=True)
    gate.require(result == retained, "source reconciliation CSV does not reproduce")
    return result


def main(argv=None):
    parser = view.parser()
    # Add an identical table selection to the existing native input
    # subcommands. The rest of the argument contract remains unchanged.
    for action in parser._subparsers._group_actions[0].choices.values():
        action.add_argument("--table", required=True, choices=TABLES)
    a = parser.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository, a.events)
        inputs = view.cli_inputs(a)
        result = (capture(a.table, *inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(bundle._read_regular(a.report, directory.MAX_CSV_BYTES), a.report_sha256,
                         a.table, *inputs, authorized=a.confirm_private_custody))
        bundle._write_private(target, result)
        print(hashlib.sha256(result).hexdigest())
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source reconciliation CSV unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
