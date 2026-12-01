"""Produce path-level integration review packets from a replayed dependency audit.

This is a navigation aid for the existing source-preservation gate. Each
proposal retains its own fork and head, even when multiple PRs propose the
same path. No code is executed, no merge conflict is inferred from overlap,
and neither exact source equality nor a review packet authorizes closure.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate

SCHEMA = "issue160-source-review-packets/1"
MAX_TASKS = audit.MAX_REFERENCES
FLAGS = tuple(sorted(set(audit.FLAGS) | {
    "live_pr_roster_verified",
    "candidate_code_executed",
    "independent_review_completed",
    "source_differences_resolved",
    "automatic_conflict_resolution_performed",
    "requirements_closed",
}))
LIMITATIONS = (
    "Packets are projections of the independently replayed canonical Git source audit.",
    "An exact object match is not semantic equivalence, test success or independent approval.",
    "A path shared by proposals is not necessarily a Git merge conflict.",
    "Each dependency retains its own fork, proposed entry and candidate observation.",
    "Matching proposals and empty proposals still require independent review.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _path_task_id(audit_pin, number, path):
    return gate.digest({"audit_sha256": gate._digest(audit_pin),
                        "number": audit._number(number), "path": gate._path(path)})


def _branch_task_id(audit_pin, number):
    return gate.digest({"audit_sha256": gate._digest(audit_pin),
                        "number": audit._number(number), "kind": "branch_review"})


def _index(rows, key):
    out = {}
    for row in rows:
        ident = row[key]
        gate.require(ident not in out, "duplicate source review index entry")
        out[ident] = row
    return out


def _overlap_index(payload, branches):
    """Associate exact-path and prefix observations without collapsing PRs."""
    exact, prefixes = defaultdict(list), defaultdict(list)
    for row in payload["shared_proposal_paths"]:
        path = gate._path(row["path"])
        numbers = []
        for proposal in row["proposals"]:
            n = proposal["number"]
            gate.require(n in branches and path in branches[n]["paths"],
                         "shared proposal lacks source path")
            same(proposal["entry"], branches[n]["paths"][path]["proposed_entry"],
                 "shared proposal entry differs")
            numbers.append(n)
        gate.require(len(set(numbers)) == len(numbers) and len(numbers) > 1,
                     "invalid shared proposal roster")
        same(row["different_proposed_entries"],
             len({gate.canonical(p["entry"]) for p in row["proposals"]}) > 1,
             "shared proposal difference flag differs")
        for n in numbers:
            exact[(n, path)].append({
                "path": path, "other_proposing_prs": sorted(set(numbers) - {n}),
                "different_proposed_entries": row["different_proposed_entries"],
            })
    for row in payload["file_directory_proposal_overlaps"]:
        prefix, descendant = gate._path(row["prefix"]), gate._path(row["descendant"])
        gate.require(descendant.startswith(prefix + "/"), "invalid proposal prefix relation")
        ancestors, children = row["prefix_proposing_prs"], row["descendant_proposing_prs"]
        for numbers, path in ((ancestors, prefix), (children, descendant)):
            gate.require(len(numbers) == len(set(numbers)) and bool(numbers),
                         "invalid prefix overlap roster")
            for n in numbers:
                gate.require(n in branches and path in branches[n]["paths"] and
                             branches[n]["paths"][path]["proposed_entry"] is not None,
                             "prefix proposal lacks existing proposed entry")
        for n in ancestors:
            others = sorted(set(children) - {n})
            if others:
                prefixes[(n, prefix)].append({
                    "path": prefix, "other_path": descendant, "other_proposing_prs": others,
                    "relation": "prefix_of_other_proposal",
                })
        for n in children:
            others = sorted(set(ancestors) - {n})
            if others:
                prefixes[(n, descendant)].append({
                    "path": descendant, "other_path": prefix, "other_proposing_prs": others,
                    "relation": "descendant_of_other_proposal",
                })
    return exact, prefixes


def _path_task(report_pin, branch, path, exact, prefixes):
    change = branch["paths"][path]
    n = branch["number"]
    shared, prefix = exact.get((n, path), []), prefixes.get((n, path), [])
    state = change["candidate_state"]
    gate.require(state in audit.STATES, "unexpected candidate source state")
    reasons = []
    if state == "matches_fork_base":
        reasons.append("candidate_matches_fork_instead_of_proposal")
    elif state == "different_from_both":
        reasons.append("candidate_differs_from_fork_and_proposal")
    if shared:
        reasons.append("shared_proposal_path")
    if any(row["different_proposed_entries"] for row in shared):
        reasons.append("different_entries_proposed_at_same_path")
    if prefix:
        reasons.append("file_directory_proposal_overlap")
    if not reasons:
        return None
    return {
        "task_id": _path_task_id(report_pin, n, path),
        "dependency_pr": n,
        "path": path,
        "fork_commit": branch["fork_commit"],
        "declared_base_commit": branch["base_commit"],
        "head_commit": branch["head_commit"],
        "change_kind": change["change_kind"],
        "fork_entry": change["fork_entry"],
        "proposed_entry": change["proposed_entry"],
        "main_entry": change["main_entry"],
        "candidate_entry": change["candidate_entry"],
        "main_state": change["main_state"],
        "candidate_state": state,
        "review_reasons": reasons,
        "shared_path_observations": shared,
        "prefix_observations": prefix,
        "role_proposed": "source integration reviewer",
        "manual_review_required": True,
        "semantically_resolved": False,
        "source_changed": False,
    }


def _components(tasks):
    """Group linked tasks by exact path and prefix overlap for manual navigation.

    Use a union-find rather than a quadratic all-pairs comparison. Distinct
    PR proposals remain individual tasks within each connected component.
    """
    by_key = {(row["dependency_pr"], row["path"]): row for row in tasks}
    parent = {key: key for key in by_key}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def join(a, b):
        gate.require(a in parent and b in parent, "overlap task missing from navigation component")
        a, b = find(a), find(b)
        if a != b:
            parent[max(a, b)] = min(a, b)

    for key, row in by_key.items():
        for obs in row["shared_path_observations"]:
            for number in obs["other_proposing_prs"]:
                join(key, (number, row["path"]))
        for obs in row["prefix_observations"]:
            for number in obs["other_proposing_prs"]:
                join(key, (number, obs["other_path"]))
    groups = defaultdict(list)
    for key in sorted(by_key):
        groups[find(key)].append(by_key[key])
    result = []
    for _, rows in sorted(groups.items()):
        identifiers = sorted(row["task_id"] for row in rows)
        result.append({
            "component_id": gate.digest({"task_ids": identifiers}),
            "task_ids": identifiers,
            "paths": sorted({row["path"] for row in rows}),
            "dependency_prs": sorted({row["dependency_pr"] for row in rows}),
            "task_count": len(rows),
            "contains_shared_path": any(row["shared_path_observations"] for row in rows),
            "contains_prefix_overlap": any(row["prefix_observations"] for row in rows),
            "manual_review_required": True,
            "merge_conflict_established": False,
        })
    return result


def _branch_packet(report_pin, branch, rows):
    selected_paths = {row["path"] for row in rows}
    return {
        "branch_review_task_id": _branch_task_id(report_pin, branch["number"]),
        "dependency_pr": branch["number"],
        "title": branch["title"],
        "draft": branch["draft"],
        "declared_base_ref": branch["base_ref"],
        "declared_base_commit": branch["base_commit"],
        "fork_commit": branch["fork_commit"],
        "head_commit": branch["head_commit"],
        "head_is_ancestor_of_main": branch["head_is_ancestor_of_main"],
        "head_is_ancestor_of_candidate": branch["head_is_ancestor_of_candidate"],
        "changed_path_count": branch["changed_path_count"],
        "main_counts": branch["main_counts"],
        "candidate_counts": branch["candidate_counts"],
        "all_proposed_paths_match_candidate": branch["all_proposed_paths_match_candidate"],
        "empty_proposal": branch["empty_proposal"],
        "path_review_task_ids": [row["task_id"] for row in rows],
        "path_review_task_count": len(rows),
        "matching_paths_without_specific_path_task": sum(
            change["candidate_state"] == "matches_proposal" and
            change["path"] not in selected_paths
            for change in branch["paths"].values()),
        "manual_branch_review_required": True,
        "semantic_review_still_required": True,
        "supersession_authorized": False,
    }


def _project(value):
    """Internal projection only; callers must first replay the source audit."""
    p = value["payload"]
    report_pin = value["sha256"]
    branches = {}
    count = 0
    for branch in p["branches"]:
        n = branch["number"]
        gate.require(n not in branches, "duplicate dependency branch")
        paths = _index(branch["paths"], "path")
        same(len(paths), branch["changed_path_count"], "dependency path count differs")
        count += len(paths)
        branches[n] = dict(branch, paths=paths)
    same(count, p["source_reference_count"], "dependency source reference count differs")
    same(len(branches), p["branch_count"], "dependency branch count differs")
    exact, prefixes = _overlap_index(p, branches)
    tasks = []
    for n, branch in sorted(branches.items()):
        for path in sorted(branch["paths"]):
            task = _path_task(report_pin, branch, path, exact, prefixes)
            if task is not None:
                tasks.append(task)
                gate.require(len(tasks) <= MAX_TASKS, "source review task budget exceeded")
    gate.require(len({r["task_id"] for r in tasks}) == len(tasks), "duplicate source task commitment")
    by_branch = defaultdict(list)
    for task in tasks:
        by_branch[task["dependency_pr"]].append(task)
    branch_packets = [_branch_packet(report_pin, branch, by_branch[n]) for n, branch in sorted(branches.items())]
    groups = _components(tasks)
    same(sum(row["task_count"] for row in groups), len(tasks), "navigation component task count differs")
    same(sum(row["path_review_task_count"] for row in branch_packets), len(tasks), "branch task count differs")
    result = gate.seal(SCHEMA, {
        "audit_sha256": report_pin,
        "roster_sha256": p["roster_sha256"],
        "repository": p["repository"],
        "issue": p["issue"],
        "candidate_pr": p["candidate_pr"],
        "main_commit": p["main_commit"],
        "candidate_commit": p["candidate_commit"],
        "main_tree_sha256": p["main_tree_sha256"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "branch_review_packets": branch_packets,
        "branch_review_count": len(branch_packets),
        "path_review_tasks": tasks,
        "path_review_task_count": len(tasks),
        "path_navigation_components": groups,
        "navigation_component_count": len(groups),
        "source_reference_count": count,
        "matched_paths_without_specific_path_task": sum(
            row["matching_paths_without_specific_path_task"] for row in branch_packets),
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "source review packet exceeds limit")
    return result


def capture(repository, retained, retained_pin, roster, roster_pin):
    """Replay the actual immutable Git objects before producing packets."""
    value = audit.verify(retained, retained_pin, repository, roster, roster_pin)
    return _project(value)


def verify(report, pin, *inputs):
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs)
    same(result, report, "source review packet does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "audit", "audit-sha256", "roster", "roster-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            for key in ("report", "report-sha256"):
                command.add_argument("--" + key, required=True)
    a = parser.parse_args(argv)
    try:
        root = Path(a.repository).resolve(strict=True)
        out = Path(a.output)
        gate.require(not out.exists() and not out.is_symlink() and out.parent.is_dir(),
                     "new source review packet output required")
        resolved = out.resolve()
        gate.require(resolved != root and root not in resolved.parents,
                     "write packet outside reviewed repository")
        inputs = (a.repository, gate.read_json(a.audit), a.audit_sha256,
                  gate.read_json(a.roster), a.roster_sha256)
        result = (capture(*inputs) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Source review packets unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
