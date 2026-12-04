"""Review exact dependency proposal entries from pinned recursive Git trees.

This is a non-native comparison companion for reviewers without a clone.
It reconstructs all explicitly committed tree-object IDs and applies the
existing native source delta classifier. The commit-to-tree associations
and fork commits are independent reviewer declarations, not authenticated
ancestry evidence. It does not emit a canonical native source audit.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_provider_tree_proof as proof

PLAN = "issue160-provider-source-tree-review-plan/1"
REPORT = "issue160-provider-source-tree-review/1"
MAX_COMMITS = 3 * audit.MAX_BRANCHES + 2
MAX_AGGREGATE_TREE_BYTES = 192 * 1024 * 1024
MAX_AGGREGATE_LEAVES = 1_000_000
FLAGS = tuple(sorted(set(audit.FLAGS) | set(proof.FLAGS) | {
    "declared_fork_commits_independently_verified",
    "all_dependencies_independently_reviewed",
    "candidate_contains_all_dependency_heads",
    "provider_commit_metadata_authenticated",
    "native_dependency_audit_reproduced",
    "requirements_closed",
    "historical_review_transferred",
}))
LIMITATIONS = (
    "All commit-to-tree associations and proposed fork identities are independently retained declarations.",
    "Every distinct pinned recursive Git tree is reconstructed and its root and directory hashes verified.",
    "The canonical native source path delta classifier is reused, without creating a native audit.",
    "Exact entry matches, overlapping proposals, and paths with differences are reported with their separate denominators.",
    "A fork equal to a declared base does not establish that it is the actual unique merge base.",
    "Native Git objects, commit ancestry, source preservation semantics and independent review remain separate.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _normalize_forks(rows, roster):
    gate.require(isinstance(rows, list) and len(rows) == len(roster["branches"]),
                 "exact declared dependency fork roster required")
    result = {}
    for row in rows:
        gate.fields(row, ("dependency_pr", "fork_commit"))
        number = audit._number(row["dependency_pr"])
        gate.require(number not in result, "duplicate declared dependency fork")
        result[number] = gate._oid(row["fork_commit"], "sha1")
    same(sorted(result), [row["number"] for row in roster["branches"]], "declared fork roster differs")
    return [{"dependency_pr": n, "fork_commit": result[n]} for n in sorted(result)]


def _normalize_bindings(rows, roster, forks):
    required = {roster["main_commit"], roster["candidate_commit"]}
    for row in roster["branches"]:
        required.update((row["base_commit"], row["head_commit"]))
    required.update(row["fork_commit"] for row in forks)
    gate.require(isinstance(rows, list) and len(rows) == len(required) <= MAX_COMMITS,
                 "exact commit-to-tree binding roster required")
    result, roots = {}, {}
    for row in rows:
        gate.fields(row, ("commit", "root_tree_oid", "tree_export_sha256"))
        commit = gate._oid(row["commit"], "sha1")
        root = gate._oid(row["root_tree_oid"], "sha1")
        pin = gate._digest(row["tree_export_sha256"])
        gate.require(commit not in result, "duplicate commit-to-tree binding")
        if root in roots:
            same(pin, roots[root], "same root tree has conflicting export commitments")
        roots[root] = pin
        result[commit] = {"commit": commit, "root_tree_oid": root, "tree_export_sha256": pin}
    same(sorted(result), sorted(required), "commit-to-tree binding roster differs")
    return [result[commit] for commit in sorted(result)]


def freeze(roster, roster_pin, forks, bindings):
    frozen = audit.normalize(roster)
    same(audit.pin_roster(frozen), gate._digest(roster_pin), "independent native roster pin differs")
    same(frozen["object_format"], "sha1", "provider recursive tree proof requires SHA-1")
    normalized_forks = _normalize_forks(forks, frozen)
    normalized_bindings = _normalize_bindings(bindings, frozen, normalized_forks)
    return gate.seal(PLAN, {"source_roster_sha256": roster_pin, "forks": normalized_forks,
                            "commit_tree_bindings": normalized_bindings,
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def check_plan(value, pin, roster):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("source_roster_sha256", "forks", "commit_tree_bindings",
                    "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(roster, p["source_roster_sha256"], p["forks"], p["commit_tree_bindings"]),
         "provider source tree review plan differs")
    return p


def _trees(p, exports):
    bindings = {row["commit"]: row for row in p["commit_tree_bindings"]}
    roots = {row["root_tree_oid"]: row["tree_export_sha256"] for row in bindings.values()}
    gate.require(isinstance(exports, dict), "original tree exports keyed by root OID required")
    same(sorted(exports), sorted(roots), "exact retained root tree export roster differs")
    leaves, reports, total_bytes, total_leaves = {}, {}, 0, 0
    for root, pin in sorted(roots.items()):
        value = exports[root]
        total_bytes += len(gate.canonical(value))
        gate.require(total_bytes <= MAX_AGGREGATE_TREE_BYTES, "aggregate provider tree export budget exceeded")
        report, tree = proof.reconstruct(value, root, input_pin=pin)
        total_leaves += len(tree)
        gate.require(total_leaves <= MAX_AGGREGATE_LEAVES, "aggregate provider tree leaf budget exceeded")
        leaves[root] = tree
        reports[root] = report
    return bindings, leaves, reports, total_bytes, total_leaves


def capture(plan, plan_pin, roster, exports, *, authorized=False):
    gate.require(authorized is True, "explicit private provider source review authorization required")
    p = check_plan(plan, plan_pin, roster)
    frozen = audit.normalize(roster)
    bindings, trees, reports, total_bytes, total_leaves = _trees(p, exports)
    forks = {row["dependency_pr"]: row["fork_commit"] for row in p["forks"]}
    main, candidate = frozen["main_commit"], frozen["candidate_commit"]

    def tree(commit):
        return trees[bindings[commit]["root_tree_oid"]]

    def digest(commit):
        return reports[bindings[commit]["root_tree_oid"]]["payload"]["complete_flat_tree_sha256"]

    main_tree, candidate_tree = tree(main), tree(candidate)
    rows, reference_count = [], 0
    for branch in frozen["branches"]:
        fork, head = forks[branch["number"]], branch["head_commit"]
        changes = audit._delta(tree(fork), tree(head), main_tree, candidate_tree)
        reference_count += len(changes)
        gate.require(reference_count <= audit.MAX_REFERENCES, "provider source proposal reference budget exceeded")
        main_counts, candidate_counts = audit._counts(changes, "main_state"), audit._counts(changes, "candidate_state")
        count = len(changes)
        same(sum(main_counts.values()), count, "provider main path denominator differs")
        same(sum(candidate_counts.values()), count, "provider candidate path denominator differs")
        rows.append({
            **branch, "declared_fork_commit": fork, "declared_fork_equals_declared_base": fork == branch["base_commit"],
            "declared_base_tree_sha256": digest(branch["base_commit"]), "declared_fork_tree_sha256": digest(fork),
            "head_tree_sha256": digest(head),
            "head_ancestry_of_main": None, "head_ancestry_of_candidate": None,
            "changed_path_count": count, "main_counts": main_counts, "candidate_counts": candidate_counts,
            "all_nonempty_proposed_entries_match_main": count > 0 and main_counts["matches_proposal"] == count,
            "all_nonempty_proposed_entries_match_candidate": count > 0 and candidate_counts["matches_proposal"] == count,
            "empty_proposal": count == 0, "paths": changes,
            "semantic_review_still_required": True, "native_fork_and_ancestry_review_required": True,
            "supersession_authorized": False,
        })
    shared, prefix = audit._overlap(rows)
    totals = Counter({state: 0 for state in audit.STATES})
    for row in rows:
        totals.update(row["candidate_counts"])
    same(sum(totals.values()), reference_count, "aggregate proposal reference denominator differs")
    union_paths = sorted({row["path"] for branch in rows for row in branch["paths"]})
    gate.require(len(union_paths) <= gate.MAX_PATHS, "provider source proposal path union exceeds limit")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "source_roster_sha256": p["source_roster_sha256"],
        "repository": frozen["repository"], "issue": frozen["issue"], "candidate_pr": frozen["candidate_pr"],
        "main_commit": main, "candidate_commit": candidate,
        "main_tree_sha256": digest(main), "candidate_tree_sha256": digest(candidate),
        "commit_tree_bindings": p["commit_tree_bindings"],
        "tree_proofs": [{"root_tree_oid": root, "tree_proof_sha256": report["sha256"],
                         "complete_flat_tree_sha256": report["payload"]["complete_flat_tree_sha256"],
                         "leaf_path_count": report["payload"]["leaf_path_count"]}
                        for root, report in sorted(reports.items())],
        "commit_binding_count": len(bindings), "distinct_root_tree_count": len(trees),
        "aggregate_export_bytes": total_bytes, "aggregate_leaf_path_references": total_leaves,
        "branch_count": len(rows), "branches": rows,
        "proposal_reference_count": reference_count, "unique_proposal_path_count": len(union_paths),
        "candidate_proposal_reference_state_counts": {state: totals[state] for state in audit.STATES},
        "branches_with_nonempty_exact_proposals": sum(row["all_nonempty_proposed_entries_match_candidate"] for row in rows),
        "branches_with_empty_proposals": sum(row["empty_proposal"] for row in rows),
        "shared_proposal_paths": shared, "file_directory_proposal_overlaps": prefix,
        "all_declared_root_tree_objects_reproduced": True,
        "native_commit_ancestry_and_fork_replay_required": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "provider source tree review exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private provider source review authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "provider source tree review does not reproduce")
    return result


def _read_exports(directory, p):
    from pathlib import Path
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private tree export directory required")
    roots = sorted({row["root_tree_oid"] for row in p["commit_tree_bindings"]})
    names = [oid + ".json" for oid in roots]
    same(sorted(item.name for item in root.iterdir()), names, "tree export directory roster differs")
    values, total = {}, 0
    for oid in roots:
        raw = bundle._read_regular(root / (oid + ".json"), min(proof.MAX_BYTES, MAX_AGGREGATE_TREE_BYTES-total))
        total += len(raw)
        gate.require(total <= MAX_AGGREGATE_TREE_BYTES, "aggregate tree export input budget exceeded")
        values[oid] = bundle._json(raw)
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--roster", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("roster-sha256", "forks", "bindings", "exports", "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private provider source review authorization required")
        locations = (args.roster, args.forks, args.bindings, args.exports, args.plan, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        roster = gate.read_json(args.roster)
        if args.action == "freeze":
            gate.require(args.roster_sha256 and args.forks and args.bindings and
                         all(x is None for x in (args.exports, args.plan, args.plan_sha256,
                                                 args.report, args.report_sha256)),
                         "freeze requires only independently retained roster, fork and binding inputs")
            result = freeze(roster, args.roster_sha256, gate.read_json(args.forks), gate.read_json(args.bindings))
        else:
            gate.require(args.exports and args.plan and args.plan_sha256 and
                         all(x is None for x in (args.roster_sha256, args.forks, args.bindings)),
                         "capture and verify require exact plan and original tree exports")
            plan = gate.read_json(args.plan)
            p = check_plan(plan, args.plan_sha256, roster)
            inputs = (plan, args.plan_sha256, roster, _read_exports(args.exports, p))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained source tree review pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private provider source tree review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
