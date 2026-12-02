"""Explicitly scoped source inspection for any frozen proposal path.

The existing preview engine accepts special path-task IDs only. This
adapter extends its exact, bounded blob reader to branch-only matching
paths as well, without inventing a new review task or reading an entire
repository. A plan binds each selected (dependency PR, path) reference
to the exact reconciliation view and its already frozen review context.
The plan and preview are private. Neither establishes semantic review.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle
from . import issue160_private_source_preview as preview

PLAN = "issue160-scoped-source-inspection-plan/1"
REPORT = "issue160-scoped-source-inspection/1"
MAX_SELECTED = preview.MAX_SELECTED_TASKS
MAX_REPORT_BYTES = preview.MAX_REPORT_BYTES
FLAGS = tuple(sorted(set(view.FLAGS) | set(preview.FLAGS) | {
    "source_inspection_completes_review",
    "new_review_tasks_created",
    "unselected_source_text_extracted_by_preview",
}))
LIMITATIONS = (
    "Preview extraction reads only explicitly selected ordinary Git blob objects; native evidence replay precedes it.",
    "Exact matching proposal paths can be inspected without creating new path tasks.",
    "A branch-only path remains within its original branch review context.",
    "Binary, symlink, gitlink, unsupported text and oversized content are not rendered.",
    "Preview text is sensitive; these outputs are private and not encrypted.",
    "Differences and exact entry equality do not establish clinical or semantic equivalence.",
    "No review task, requirement, dependency supersession, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(value, pin):
    p = gate.open_envelope(value, view.SCHEMA, pin)
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in view.FLAGS), "reconciliation authority differs")
    for key in ("native_provider_review_sha256", "review_journal_sha256", "matrix_sha256",
                "dependency_audit_sha256", "source_packet_sha256", "combined_observation_sha256"):
        gate._digest(p[key])
    return p


def _selection(value):
    gate.require(isinstance(value, list) and 1 <= len(value) <= MAX_SELECTED,
                 "bounded explicit proposal path selection required")
    result, seen = [], set()
    for row in value:
        gate.fields(row, ("dependency_pr", "path"))
        number, path = audit._number(row["dependency_pr"]), gate._path(row["path"])
        key = (number, path)
        gate.require(key not in seen, "duplicate selected proposal path")
        seen.add(key)
        result.append({"dependency_pr": number, "path": path})
    return result


def _path_index(p):
    rows = {}
    seen_branches = set()
    for branch in p["branches"]:
        number = audit._number(branch["dependency_pr"])
        gate.require(number not in seen_branches, "duplicate dependency proposal")
        seen_branches.add(number)
        same(len(branch["paths"]), branch["changed_path_count"], "proposal path count differs")
        for path in branch["paths"]:
            key = number, gate._path(path["path"])
            gate.require(key not in rows, "duplicate proposal path reference")
            rows[key] = branch, path
    same(len(seen_branches), p["branch_count"], "proposal branch count differs")
    same(len(rows), p["source_path_reference_count"], "proposal path reference count differs")
    return rows


def _subject(pin, branch, path):
    specific = path["specific_path_task"]
    summary = branch["branch_note_summary"] if specific is None else specific["note_summary"]
    source_id = branch["branch_source_task_id"] if specific is None else specific["source_task_id"]
    state = path["review_task_state"]
    same(state, view.PATH_TASK_STATES[1] if specific is None else view.PATH_TASK_STATES[0],
         "proposal task context differs")
    gate.require(summary["task_closed"] is False and summary["independent_review_required"] is True,
                 "proposal review context claims closure")
    context = {
        "dependency_pr": branch["dependency_pr"],
        "path": path["path"],
        "frozen_head_commit": branch["frozen_head_commit"],
        "fork_commit": branch["fork_commit"],
        "candidate_state": path["candidate_state"],
        "review_task_state": state,
        "source_task_id": gate._digest(source_id),
        "journal_task_id": gate._digest(summary["task_id"]),
        "path_observation_sha256": gate.digest(path),
        "branch_observation_sha256": gate.digest(branch),
    }
    return {"selection_id": gate.digest({"reconciliation_sha256": pin, **context}), **context}


def freeze(value, pin, selected, *, authorized=False):
    """Freeze metadata only. No Git content is read by this function."""
    gate.require(authorized is True, "explicit private source inspection authorization required")
    p = _header(value, pin)
    selected = _selection(selected)
    index = _path_index(p)
    rows = []
    for selection in selected:
        key = selection["dependency_pr"], selection["path"]
        gate.require(key in index, "selected path is not a frozen proposal reference")
        rows.append(_subject(pin, *index[key]))
    result = gate.seal(PLAN, {
        "reconciliation_sha256": pin,
        "identity": p["identity"],
        "candidate_source_commit": p["candidate_source_commit"],
        "native_provider_review_sha256": p["native_provider_review_sha256"],
        "review_journal_sha256": p["review_journal_sha256"],
        "dependency_audit_sha256": p["dependency_audit_sha256"],
        "source_packet_sha256": p["source_packet_sha256"],
        "selected_references": rows,
        "selected_reference_count": len(rows),
        "private_source_text_requested": True,
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "source inspection plan exceeds limit")
    return result


def _plan(plan, pin, value, value_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(p["reconciliation_sha256"], gate._digest(value_pin), "inspection reconciliation pin differs")
    gate.require(p["private_source_text_requested"] is True, "private source text not authorized")
    selected = [{"dependency_pr": row["dependency_pr"], "path": row["path"]}
                for row in p["selected_references"]]
    same(plan, freeze(value, value_pin, selected, authorized=True), "source inspection plan does not reproduce")
    return p


def _preview(subject, branch, path, reader):
    # Reuse the canonical blob reader and comparison logic. A synthetic
    # selection ID is not a source task ID: the original branch or path
    # review context remains explicitly attached and is never modified.
    sides = {
        "fork_entry": path["fork_entry"],
        "proposed_entry": path["proposed_entry"],
        "main_entry": path["reviewed_main_entry"],
        "candidate_entry": path["candidate_entry"],
    }
    specific = path["specific_path_task"]
    native = preview._preview({
        "task_id": subject["selection_id"],
        "dependency_pr": subject["dependency_pr"],
        "path": subject["path"],
        "candidate_state": path["candidate_state"],
        "review_reasons": [] if specific is None else specific["review_reasons"],
        **sides,
    }, reader)
    same(native.pop("task_id"), subject["selection_id"], "preview selection differs")
    return {
        **native,
        "selection_id": subject["selection_id"],
        "review_task_state": subject["review_task_state"],
        "source_task_id": subject["source_task_id"],
        "journal_task_id": subject["journal_task_id"],
        "path_observation_sha256": subject["path_observation_sha256"],
        "branch_observation_sha256": subject["branch_observation_sha256"],
        "selected_artifact": path["selected_artifact"],
        "new_review_task_created": False,
        "task_closed": False,
    }


def _project(repository, plan, plan_pin, value, value_pin):
    p = _plan(plan, plan_pin, value, value_pin)
    q = value["payload"]
    index = _path_index(q)
    reader = preview.BlobReader(gate.Git(repository))
    rows, size = [], 0
    for subject in p["selected_references"]:
        key = subject["dependency_pr"], subject["path"]
        branch, path = index[key]
        row = _preview(subject, branch, path, reader)
        size += len(gate.canonical(row))
        gate.require(size <= MAX_REPORT_BYTES, "source inspection output budget exceeded")
        rows.append(row)
    result = gate.seal(REPORT, {
        "inspection_plan_sha256": plan_pin,
        "reconciliation_sha256": value_pin,
        "identity": q["identity"],
        "candidate_source_commit": q["candidate_source_commit"],
        "native_provider_review_sha256": q["native_provider_review_sha256"],
        "review_journal_sha256": q["review_journal_sha256"],
        "dependency_audit_sha256": q["dependency_audit_sha256"],
        "source_packet_sha256": q["source_packet_sha256"],
        "selected_reference_count": len(rows),
        "selected_branch_only_reference_count": sum(row["review_task_state"] == view.PATH_TASK_STATES[1] for row in rows),
        "selected_specific_path_reference_count": sum(row["review_task_state"] == view.PATH_TASK_STATES[0] for row in rows),
        "unselected_reference_count": q["source_path_reference_count"] - len(rows),
        "total_source_path_reference_count": q["source_path_reference_count"],
        "unique_regular_blob_objects_considered": len(reader.cache),
        "unique_blob_bytes_read": reader.read_bytes,
        "previews": rows,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= min(MAX_REPORT_BYTES, gate.MAX_DOC_BYTES),
                 "source inspection output budget exceeded")
    return result


def capture(plan, plan_pin, value, value_pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source inspection authorization required")
    # Preflight the exact selected scope before expensive native replay
    # or any source-text extraction.
    _plan(plan, plan_pin, value, value_pin)
    checked = view.verify(value, value_pin, *inputs, authorized=True)
    repository = inputs[-1][0]
    return _project(repository, plan, plan_pin, checked, value_pin)


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source inspection authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(result, report, "source inspection does not reproduce")
    return result


def _common(command):
    for key in ("reconciliation", "reconciliation-sha256", "output"):
        command.add_argument("--" + key, required=True)
    command.add_argument("--confirm-private-custody", action="store_true", required=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("freeze")
    _common(init)
    init.add_argument("--selection", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        _common(command)
        for key in ("inspection-plan", "inspection-plan-sha256", "review", "review-sha256",
                    "plan", "plan-sha256", "events", "event-pins", "repository", "package",
                    "manifest-sha256", "package-sha256", "provider-plan", "provider-plan-sha256",
                    "provider-observation", "provider-observation-sha256", "provider-export",
                    "provider-export-sha256"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def cli_inputs(a):
    return (gate.read_json(a.inspection_plan), a.inspection_plan_sha256,
            gate.read_json(a.reconciliation), a.reconciliation_sha256, *view.cli_inputs(a))


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "freeze":
            out = bundle._target(a.output)
            result = freeze(gate.read_json(a.reconciliation), a.reconciliation_sha256,
                            gate.read_json(a.selection), authorized=a.confirm_private_custody)
        else:
            out = bundle._target(a.output, a.repository, a.events)
            inputs = cli_inputs(a)
            result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                      verify(gate.read_json(a.report), a.report_sha256, *inputs,
                             authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source inspection unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
