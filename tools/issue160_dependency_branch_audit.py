"""Audit selected changes from pinned dependency PRs without closing or merging them.

Exact Git object comparisons are not semantic equivalence, test success or
approval to supersede a branch. No candidate code or remote Git is executed.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

if __package__:
    from . import issue160_integration_gate as gate
else:
    import issue160_integration_gate as gate

ROSTER = "issue160-dependency-branch-roster/1"
REPORT = "issue160-dependency-branch-audit/1"
REPOSITORY = "KAVentures/clinical-ai-eval"
MAX_BRANCHES = 128
MAX_REFERENCES = 120_000
STATES = ("matches_proposal", "matches_fork_base", "different_from_both")
FLAGS = ("semantic_equivalence_established", "full_integration_tests_verified",
         "external_review_verified", "supersession_authorized", "merge_authorized",
         "clinical_validation", "deployment_authorized")


def require(condition, message):
    gate.require(condition, message)


def same(a, b, message):
    require(gate.canonical(a) == gate.canonical(b), message)


def _text(value, limit):
    require(isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value
            and all(32 <= ord(ch) != 127 for ch in value), "bounded single-line text required")
    return value


def _number(value):
    require(type(value) is int and 0 < value <= 2**31 - 1, "invalid PR number")
    return value


def normalize(roster):
    gate.fields(roster, ("schema", "repository", "issue", "candidate_pr", "object_format",
                         "main_commit", "candidate_commit", "scope_note", "branches"))
    require(roster["schema"] == ROSTER and roster["repository"] == REPOSITORY
            and type(roster["issue"]) is int and roster["issue"] == 160, "wrong roster scope")
    fmt = roster["object_format"]
    require(fmt in ("sha1", "sha256"), "unsupported Git object format")
    candidate_pr = _number(roster["candidate_pr"])
    main = gate._oid(roster["main_commit"], fmt)
    candidate = gate._oid(roster["candidate_commit"], fmt)
    branches = roster["branches"]
    require(isinstance(branches, list) and 0 < len(branches) <= MAX_BRANCHES, "invalid branch roster")
    seen, rows = set(), []
    for row in branches:
        gate.fields(row, ("number", "title", "draft", "base_ref", "base_commit", "head_commit"))
        n = _number(row["number"])
        require(n != candidate_pr and n not in seen and type(row["draft"]) is bool,
                "duplicate, candidate or invalid dependency PR")
        seen.add(n)
        rows.append({"number": n, "title": _text(row["title"], 512), "draft": row["draft"],
                     "base_ref": _text(row["base_ref"], 512),
                     "base_commit": gate._oid(row["base_commit"], fmt),
                     "head_commit": gate._oid(row["head_commit"], fmt)})
    return {"schema": ROSTER, "repository": REPOSITORY, "issue": 160, "candidate_pr": candidate_pr,
            "object_format": fmt, "main_commit": main, "candidate_commit": candidate,
            "scope_note": _text(roster["scope_note"], 2000), "branches": sorted(rows, key=lambda x: x["number"])}


def pin_roster(roster):
    return gate.digest(normalize(roster))


def _merge_base(git, base, head):
    """Never choose arbitrarily among multiple merge bases."""
    raw = git._run("merge-base", "--all", git.commit(base), git.commit(head))
    try:
        values = raw.decode("ascii").splitlines()
    except UnicodeError as exc:
        raise gate.GateError("invalid merge-base output") from exc
    require(len(values) == 1, "dependency branch has ambiguous or unavailable merge base")
    result = git.commit(values[0])
    require(git.ancestor(result, base) and git.ancestor(result, head), "invalid merge base ancestry")
    return result


def _state(before, proposed, observed):
    require(before != proposed, "unchanged path is not a proposed change")
    if observed == proposed:
        return "matches_proposal"
    if observed == before:
        return "matches_fork_base"
    return "different_from_both"


def _counts(rows, key):
    counts = Counter(row[key] for row in rows)
    require(set(counts) <= set(STATES), "unexpected source comparison state")
    return {state: counts[state] for state in STATES}


def _delta(fork, head, main, candidate):
    rows = []
    for path in sorted(set(fork) | set(head)):
        before, proposal = fork.get(path), head.get(path)
        if before == proposal:
            continue
        on_main, on_candidate = main.get(path), candidate.get(path)
        rows.append({"path": path, "fork_entry": before, "proposed_entry": proposal,
                     "main_entry": on_main, "candidate_entry": on_candidate,
                     "change_kind": "added" if before is None else "removed" if proposal is None else "changed",
                     "main_state": _state(before, proposal, on_main),
                     "candidate_state": _state(before, proposal, on_candidate)})
    return rows


def _summarize(branch, fork, changes, git, main, candidate):
    main_counts, candidate_counts = _counts(changes, "main_state"), _counts(changes, "candidate_state")
    count = len(changes)
    head = branch["head_commit"]
    return {**branch, "fork_commit": fork, "fork_is_declared_base": fork == branch["base_commit"],
            "head_is_ancestor_of_main": git.ancestor(head, main),
            "head_is_ancestor_of_candidate": git.ancestor(head, candidate),
            "changed_path_count": count, "main_counts": main_counts, "candidate_counts": candidate_counts,
            "all_proposed_paths_match_main": bool(count) and main_counts["matches_proposal"] == count,
            "all_proposed_paths_match_candidate": bool(count) and candidate_counts["matches_proposal"] == count,
            "empty_proposal": count == 0, "paths": changes,
            "semantic_review_still_required": True, "supersession_authorized": False}


def _overlap(rows):
    """Detect overlapping proposals, not automatic merge conflicts.

    File/directory proposals can be incompatible even at distinct paths. Only
    proposed existing entries are considered for prefix overlap; deletions
    remain explicitly represented in the exact-path groups.
    """
    paths = defaultdict(list)
    for branch in rows:
        for change in branch["paths"]:
            paths[change["path"]].append({"number": branch["number"], "entry": change["proposed_entry"]})
    shared = []
    for path, refs in sorted(paths.items()):
        if len(refs) > 1:
            shared.append({"path": path, "proposals": refs,
                           "different_proposed_entries": len({gate.canonical(x["entry"]) for x in refs}) > 1})
    prefixes = []
    for path, refs in sorted(paths.items()):
        descendants = [x["number"] for x in refs if x["entry"] is not None]
        if not descendants:
            continue
        parts = path.split("/")
        for index in range(1, len(parts)):
            prefix = "/".join(parts[:index])
            ancestors = [x["number"] for x in paths.get(prefix, []) if x["entry"] is not None]
            if any(a != b for a in ancestors for b in descendants):
                prefixes.append({"prefix": prefix, "descendant": path,
                                 "prefix_proposing_prs": ancestors, "descendant_proposing_prs": descendants})
                require(len(prefixes) <= MAX_REFERENCES, "prefix overlap limit exceeded")
    return shared, prefixes


def capture(repository, roster, roster_pin):
    frozen = normalize(roster)
    same(gate.digest(frozen), gate._digest(roster_pin), "independent roster pin differs")
    git = gate.Git(repository)
    require(git.object_format == frozen["object_format"], "repository object format differs")
    main, candidate = (git.commit(frozen[key]) for key in ("main_commit", "candidate_commit"))
    require(git.ancestor(main, candidate), "candidate must descend from pinned main")
    # Cache only the two common large trees. Each branch's fork and head
    # are read sequentially to bound the number of retained full trees.
    main_tree, candidate_tree = git.tree(main), git.tree(candidate)
    rows, reference_count = [], 0
    for branch in frozen["branches"]:
        base, head = (git.commit(branch[key]) for key in ("base_commit", "head_commit"))
        fork = _merge_base(git, base, head)
        fork_tree, head_tree = git.tree(fork), git.tree(head)
        changes = _delta(fork_tree, head_tree, main_tree, candidate_tree)
        reference_count += len(changes)
        require(reference_count <= MAX_REFERENCES, "branch source reference limit exceeded")
        row = _summarize(branch, fork, changes, git, main, candidate)
        row.update(fork_tree_sha256=gate._tree_digest(fork_tree), head_tree_sha256=gate._tree_digest(head_tree))
        rows.append(row)
    return _report(frozen, roster_pin, main_tree, candidate_tree, rows)


def _report(frozen, roster_pin, main_tree, candidate_tree, rows):
    """Seal the canonical audit from native tree observations.

    Internal callers must obtain rows through exact Git reads and the
    canonical delta/summarizer; this is not a public metadata-only verifier.
    Sharing this projection preserves the existing receipt schema.
    """
    same([row["number"] for row in rows], [row["number"] for row in frozen["branches"]],
         "dependency branch report roster differs")
    reference_count = sum(row["changed_path_count"] for row in rows)
    require(reference_count <= MAX_REFERENCES, "branch source reference limit exceeded")
    shared, prefix = _overlap(rows)
    result = gate.seal(REPORT, {"issue": 160, "repository": REPOSITORY, "roster_sha256": roster_pin,
        "candidate_pr": frozen["candidate_pr"], "main_commit": frozen["main_commit"], "candidate_commit": frozen["candidate_commit"],
        "main_tree_sha256": gate._tree_digest(main_tree), "candidate_tree_sha256": gate._tree_digest(candidate_tree),
        "scope_note": frozen["scope_note"], "branch_count": len(rows), "source_reference_count": reference_count,
        "branches": rows, "shared_proposal_paths": shared, "file_directory_proposal_overlaps": prefix,
        "branches_with_all_proposed_paths_matching_candidate": sum(x["all_proposed_paths_match_candidate"] for x in rows),
        "branches_with_all_proposed_paths_matching_main": sum(x["all_proposed_paths_match_main"] for x in rows),
        "branches_with_empty_proposal": sum(x["empty_proposal"] for x in rows),
        "live_pr_roster_verified": False, "candidate_code_executed": False,
        **{flag: False for flag in FLAGS}})
    require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "dependency branch report exceeds limit")
    return result


def verify(report, report_pin, repository, roster, roster_pin):
    gate.open_envelope(report, REPORT, report_pin)
    result = capture(repository, roster, roster_pin)
    same(report, result, "dependency branch audit differs from pinned replay")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("pin-roster")
    p.add_argument("--roster", required=True)
    for action in ("capture", "verify"):
        p = commands.add_parser(action)
        for field in ("repository", "roster", "roster-sha256", "output"):
            p.add_argument("--" + field, required=True)
        if action == "verify":
            p.add_argument("--report", required=True)
            p.add_argument("--report-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        roster = gate.read_json(args.roster)
        if args.action == "pin-roster":
            print(pin_roster(roster))
            return 0
        root = Path(args.repository).resolve(strict=True)
        output = Path(args.output).resolve()
        require(output != root and root not in output.parents, "write outside reviewed repository")
        inputs = (args.repository, roster, args.roster_sha256)
        result = (verify(gate.read_json(args.report), args.report_sha256, *inputs)
                  if args.action == "verify" else capture(*inputs))
        gate.write_json(args.output, result)
        print(result["sha256"])
        return 0  # Receipt generation/replay only, even when branches differ.
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Dependency branch evidence unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
