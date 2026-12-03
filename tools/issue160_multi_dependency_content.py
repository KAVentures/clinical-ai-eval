"""Read-only multi-dependency exact Git content accounting for issue 160.

Extend the existing two-branch integration gate and dependency audit to a
frozen roster. A conservative automatic proposal never selects among
divergent entries or silently overwrites changes in reviewed main.
Explicit resolution specifications describe intended exact entries and
independently retained review-basis digests; they do not prove review,
semantic equivalence, or authorization. No Git reference is mutated.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-multi-dependency-content-plan/1"
RESOLUTIONS = "issue160-multi-dependency-content-resolutions/1"
REPORT = "issue160-multi-dependency-content-check/1"
PATH_STATES = (
    "main_already_matches_proposal",
    "automatic_exact_proposal",
    "divergent_proposed_entries",
    "reviewed_main_differs_from_fork",
)
DIFFERENCE_STATES = (
    "unresolved_proposal_path",
    "unresolved_file_directory_conflict",
    "missing_candidate_path",
    "unexpected_candidate_path",
    "candidate_entry_differs",
)
FLAGS = tuple(sorted(set(audit.FLAGS) | {
    "external_review_verified_by_software", "candidate_code_executed",
    "ci_passed", "security_review_verified", "live_pr_roster_verified",
    "all_functionality_preserved", "clinical_qualification_established",
}))
LIMITATIONS = (
    "The plan compares exact changed entries relative to each dependency's own pinned fork.",
    "An automatic entry is proposed only when all proposals agree and reviewed main is that entry or matches every relevant fork.",
    "Divergent proposals and incompatible file/directory entries require explicit reviewed resolution specifications.",
    "Candidate changes outside the exact proposed tree require explicit integration-edit specifications.",
    "Resolution basis digests are recorded but are not authenticated or validated as external review.",
    "Exact source content and ancestry do not establish semantic preservation or test execution.",
    "This check covers only the declared frozen roster, not the current provider's open PRs.",
    "No review, supersession, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _flags():
    return {key: False for key in FLAGS}


def _bounded(value, message):
    gate.require(len(gate.canonical(value)) <= gate.MAX_DOC_BYTES, message)
    return value


def _index(rows, fmt, main, candidate):
    """Index all exact changed-path references while retaining per-PR forks."""
    refs = defaultdict(list)
    seen_branches = set()
    count = 0
    for branch in rows:
        number = audit._number(branch["number"])
        gate.require(number not in seen_branches, "duplicate audited branch")
        seen_branches.add(number)
        seen_paths = set()
        same(len(branch["paths"]), branch["changed_path_count"], "audited branch path count differs")
        for path in branch["paths"]:
            name = gate._path(path["path"])
            gate.require(name not in seen_paths, "duplicate audited branch path")
            seen_paths.add(name)
            before = gate._entry(path["fork_entry"], fmt)
            proposed = gate._entry(path["proposed_entry"], fmt)
            gate.require(before != proposed, "unchanged audited proposal path")
            same(path["main_entry"], main.get(name), "audited reviewed main entry differs")
            same(path["candidate_entry"], candidate.get(name), "audited candidate entry differs")
            same(path["main_state"], audit._state(before, proposed, main.get(name)), "audited main state differs")
            same(path["candidate_state"], audit._state(before, proposed, candidate.get(name)),
                 "audited candidate state differs")
            refs[name].append({
                "dependency_pr": number,
                "fork_commit": branch["fork_commit"],
                "head_commit": branch["head_commit"],
                "fork_entry": before,
                "proposed_entry": proposed,
                "main_state": path["main_state"],
                "candidate_state": path["candidate_state"],
            })
            count += 1
            gate.require(count <= audit.MAX_REFERENCES, "proposal reference budget exceeded")
    return refs, count


def _automatic_path(main_entry, refs):
    """Never infer order or precedence from PR number or stack ancestry."""
    proposals = {gate.canonical(ref["proposed_entry"]) for ref in refs}
    if len(proposals) != 1:
        return "divergent_proposed_entries", main_entry
    proposed = refs[0]["proposed_entry"]
    if main_entry == proposed:
        return "main_already_matches_proposal", proposed
    if all(ref["fork_entry"] == main_entry for ref in refs):
        return "automatic_exact_proposal", proposed
    return "reviewed_main_differs_from_fork", main_entry


def _set_entry(tree, path, entry):
    if entry is None:
        tree.pop(path, None)
    else:
        tree[path] = entry


def _prefixes(tree):
    rows = set()
    for pair in gate._paths(tree):
        rows.add(pair)
        gate.require(len(rows) <= audit.MAX_REFERENCES, "proposed tree prefix-conflict budget exceeded")
    return [{"file": a, "descendant": b} for a, b in sorted(rows)]


def _projection(main, candidate, source, fmt):
    refs, count = _index(source["branches"], fmt, main, candidate)
    same(count, source["source_reference_count"], "audited reference count differs")
    same(len(source["branches"]), source["branch_count"], "audited branch count differs")
    provisional = dict(main)
    rows, unresolved = [], set()
    for path, proposals in sorted(refs.items()):
        proposals.sort(key=lambda row: row["dependency_pr"])
        state, selected = _automatic_path(main.get(path), proposals)
        if state in PATH_STATES[2:]:
            unresolved.add(path)
        else:
            _set_entry(provisional, path, selected)
        rows.append({
            "path": path,
            "state": state,
            "reviewed_main_entry": main.get(path),
            "candidate_entry": candidate.get(path),
            "provisional_entry": selected,
            "proposal_reference_count": len(proposals),
            "proposal_references": proposals,
            "explicit_path_resolution_required": state in PATH_STATES[2:],
        })
    # Detect conflicts in the provisional flat tree, including unchanged
    # main paths. Both endpoints must be explicitly accounted for.
    conflicts = _prefixes(provisional)
    conflict_paths = {row[key] for row in conflicts for key in ("file", "descendant")}
    required = unresolved | conflict_paths
    gate.require(len(provisional) <= gate.MAX_PATHS, "provisional Git tree path limit exceeded")
    counts = Counter(row["state"] for row in rows)
    # Include every actual candidate delta, including integration-only
    # additions, modifications and deletions outside the proposal paths.
    outside = []
    for path in sorted(set(main) | set(candidate)):
        if path not in refs and main.get(path) != candidate.get(path):
            outside.append({
                "path": path,
                "reviewed_main_entry": main.get(path),
                "candidate_entry": candidate.get(path),
                "change_kind": "added" if path not in main else "removed" if path not in candidate else "changed",
                "explicit_integration_edit_required": True,
            })
    return {
        "proposal_paths": rows,
        "proposal_path_count": len(rows),
        "proposal_reference_count": count,
        "proposal_path_state_counts": {state: counts[state] for state in PATH_STATES},
        "unresolved_proposal_paths": sorted(unresolved),
        "provisional_file_directory_conflicts": conflicts,
        "required_resolution_paths": sorted(required),
        "outside_proposal_candidate_changes": outside,
        "outside_proposal_candidate_change_count": len(outside),
        "provisional_tree_sha256": gate._tree_digest(provisional),
        "provisional_tree_path_count": len(provisional),
        "automatic_exact_tree_available": not required,
        "automatic_exact_tree_sha256": gate._tree_digest(provisional) if not required else None,
    }, provisional


def _from_replayed_audit(repository, roster, roster_pin, retained, retained_pin):
    """Internal adapter: caller must already have independently replayed this audit."""
    source = gate.open_envelope(retained, audit.REPORT, retained_pin)
    normalized = audit.normalize(roster)
    same(audit.pin_roster(normalized), roster_pin, "source roster pin differs")
    same(source["roster_sha256"], roster_pin, "audited source roster differs")
    same(source["candidate_commit"], normalized["candidate_commit"], "audited candidate differs")
    same(source["main_commit"], normalized["main_commit"], "audited main differs")
    same(source["candidate_pr"], normalized["candidate_pr"], "audited candidate PR differs")
    gate.require(all(source[key] is False for key in audit.FLAGS), "audited source claims authority")
    git = gate.Git(repository)
    fmt = normalized["object_format"]
    same(git.object_format, fmt, "repository object format differs")
    main = git.tree(normalized["main_commit"])
    candidate = git.tree(normalized["candidate_commit"])
    same(gate._tree_digest(main), source["main_tree_sha256"], "reviewed main tree differs")
    same(gate._tree_digest(candidate), source["candidate_tree_sha256"], "candidate tree differs")
    projection, provisional = _projection(main, candidate, source, fmt)
    result = gate.seal(PLAN, {
        "roster_sha256": roster_pin,
        "dependency_audit_sha256": retained_pin,
        "repository": source["repository"],
        "candidate_pr": source["candidate_pr"],
        "object_format": fmt,
        "reviewed_main_commit": source["main_commit"],
        "candidate_commit": source["candidate_commit"],
        "reviewed_main_tree_sha256": source["main_tree_sha256"],
        "candidate_tree_sha256": source["candidate_tree_sha256"],
        "reviewed_main_path_count": len(main),
        "candidate_path_count": len(candidate),
        "dependency_branch_count": source["branch_count"],
        "dependencies": [{
            "dependency_pr": row["number"],
            "fork_commit": row["fork_commit"],
            "head_commit": row["head_commit"],
            "changed_path_count": row["changed_path_count"],
            "head_is_ancestor_of_candidate": row["head_is_ancestor_of_candidate"],
            "all_proposed_paths_match_candidate": row["all_proposed_paths_match_candidate"],
        } for row in source["branches"]],
        **projection,
        **_flags(),
        "limitations": list(LIMITATIONS),
    })
    return _bounded(result, "multi-dependency plan exceeds document budget"), provisional, candidate


def _native(repository, roster, roster_pin, retained, retained_pin):
    checked = audit.verify(retained, retained_pin, repository, roster, roster_pin)
    return _from_replayed_audit(repository, roster, roster_pin, checked, retained_pin)


def freeze(repository, roster, roster_pin, retained, retained_pin):
    return _native(repository, roster, roster_pin, retained, retained_pin)[0]


def _replay(plan, pin, repository, roster, roster_pin, retained, retained_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(p["roster_sha256"], gate._digest(roster_pin), "plan roster pin differs")
    same(p["dependency_audit_sha256"], gate._digest(retained_pin), "plan audit pin differs")
    rebuilt, provisional, candidate = _native(repository, roster, roster_pin, retained, retained_pin)
    same(rebuilt, plan, "multi-dependency plan does not reproduce")
    return p, provisional, candidate


def verify_plan(plan, pin, *inputs):
    _replay(plan, pin, *inputs)
    return plan


def _resolution_rows(p, provisional, spec):
    gate.fields(spec, ("rows",))
    rows = spec["rows"]
    gate.require(isinstance(rows, list) and len(rows) <= gate.MAX_RESOLUTIONS,
                 "resolution specification exceeds row budget")
    required = set(p["required_resolution_paths"])
    expected = dict(provisional)
    seen, out = set(), []
    for row in rows:
        gate.fields(row, ("path", "expected", "basis_sha256"))
        path = gate._path(row["path"])
        gate.require(path not in seen, "duplicate resolution path")
        seen.add(path)
        selected = gate._entry(row["expected"], p["object_format"])
        if path not in required:
            gate.require(selected != provisional.get(path), "redundant integration-edit specification")
        _set_entry(expected, path, selected)
        out.append({
            "path": path,
            "expected": selected,
            "basis_sha256": gate._digest(row["basis_sha256"]),
            "kind": "required_source_resolution" if path in required else "explicit_integration_edit",
        })
    gate.require(required <= seen, "every required source resolution path must be specified")
    gate.require(len(expected) <= gate.MAX_PATHS, "resolved tree path limit exceeded")
    gate.require(not _prefixes(expected), "resolution does not define a valid flat Git tree")
    return sorted(out, key=lambda row: row["path"]), expected


def _freeze_resolutions(p, plan_pin, provisional, spec):
    rows, expected = _resolution_rows(p, provisional, spec)
    result = gate.seal(RESOLUTIONS, {
        "plan_sha256": plan_pin,
        "roster_sha256": p["roster_sha256"],
        "dependency_audit_sha256": p["dependency_audit_sha256"],
        "candidate_commit": p["candidate_commit"],
        "rows": rows,
        "required_resolution_count": sum(row["kind"] == "required_source_resolution" for row in rows),
        "explicit_integration_edit_count": sum(row["kind"] == "explicit_integration_edit" for row in rows),
        "expected_tree_sha256": gate._tree_digest(expected),
        "expected_tree_path_count": len(expected),
        **_flags(),
        "limitations": list(LIMITATIONS),
    })
    return _bounded(result, "multi-dependency resolution exceeds document budget"), expected


def freeze_resolutions(plan, pin, spec, *inputs):
    p, provisional, _ = _replay(plan, pin, *inputs)
    return _freeze_resolutions(p, pin, provisional, spec)[0]


def _replay_resolutions(value, pin, p, plan_pin, provisional):
    q = gate.open_envelope(value, RESOLUTIONS, pin)
    same(q["plan_sha256"], plan_pin, "resolutions belong to another plan")
    spec = {"rows": [{key: row[key] for key in ("path", "expected", "basis_sha256")} for row in q["rows"]]}
    rebuilt, expected = _freeze_resolutions(p, plan_pin, provisional, spec)
    same(value, rebuilt, "multi-dependency resolutions do not reproduce")
    return expected, q


def _differences(expected, actual, unresolved, conflicts):
    conflict_paths = {row[key] for row in conflicts for key in ("file", "descendant")}
    rows = []
    for path in sorted(set(expected) | set(actual) | unresolved | conflict_paths):
        want, have = expected.get(path), actual.get(path)
        if path in unresolved:
            state = "unresolved_proposal_path"
        elif path in conflict_paths:
            state = "unresolved_file_directory_conflict"
        elif want == have:
            continue
        elif want is None:
            state = "unexpected_candidate_path"
        elif have is None:
            state = "missing_candidate_path"
        else:
            state = "candidate_entry_differs"
        rows.append({"path": path, "state": state, "expected": want, "actual": have})
    return rows


def _check_replayed(plan, pin, provisional, candidate, *, resolutions=None, resolutions_pin=None):
    """Internal exact comparison; inputs come from the same native replay."""
    p = gate.open_envelope(plan, PLAN, pin)
    same(gate._tree_digest(provisional), p["provisional_tree_sha256"], "provisional tree differs")
    same(gate._tree_digest(candidate), p["candidate_tree_sha256"], "candidate tree differs")
    gate.require((resolutions is None) == (resolutions_pin is None), "resolution and independent pin required together")
    expected, unresolved = provisional, set(p["unresolved_proposal_paths"])
    required = list(p["required_resolution_paths"])
    conflicts = p["provisional_file_directory_conflicts"]
    resolution_count = edit_count = 0
    if resolutions is not None:
        expected, q = _replay_resolutions(resolutions, resolutions_pin, p, pin, provisional)
        resolution_count, edit_count = q["required_resolution_count"], q["explicit_integration_edit_count"]
        unresolved, required, conflicts = set(), [], []
    rows = _differences(expected, candidate, unresolved, conflicts)
    exact = not required and not rows and not conflicts
    counts = Counter(row["state"] for row in rows)
    ancestry = all(row["head_is_ancestor_of_candidate"] for row in p["dependencies"])
    result = gate.seal(REPORT, {
        "plan_sha256": pin,
        "resolutions_sha256": resolutions_pin,
        "roster_sha256": p["roster_sha256"],
        "dependency_audit_sha256": p["dependency_audit_sha256"],
        "candidate_commit": p["candidate_commit"],
        "reviewed_main_commit": p["reviewed_main_commit"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "expected_tree_sha256": gate._tree_digest(expected) if not required else None,
        "candidate_path_count": len(candidate),
        "expected_path_count": len(expected) if not required else None,
        "remaining_required_resolution_paths": required,
        "remaining_file_directory_conflicts": conflicts,
        "required_resolutions_specified": resolution_count,
        "explicit_integration_edits_specified": edit_count,
        "difference_count": len(rows),
        "difference_state_counts": {state: counts[state] for state in DIFFERENCE_STATES},
        "differences": rows,
        "all_declared_dependency_heads_ancestors": ancestry,
        "exact_candidate_content_accounted_for": exact,
        "exact_content_and_all_dependency_ancestry_observed": exact and ancestry,
        **_flags(),
        "limitations": list(LIMITATIONS),
    })
    return _bounded(result, "multi-dependency check exceeds document budget")


def check(plan, pin, *inputs, resolutions=None, resolutions_pin=None):
    """Check the exact frozen candidate against all accounted source entries."""
    gate.require((resolutions is None) == (resolutions_pin is None), "resolution and independent pin required together")
    _, provisional, candidate = _replay(plan, pin, *inputs)
    return _check_replayed(plan, pin, provisional, candidate, resolutions=resolutions, resolutions_pin=resolutions_pin)


def verify(report, report_pin, plan, pin, *inputs, resolutions=None, resolutions_pin=None):
    gate.open_envelope(report, REPORT, report_pin)
    rebuilt = check(plan, pin, *inputs, resolutions=resolutions, resolutions_pin=resolutions_pin)
    same(report, rebuilt, "multi-dependency content check does not reproduce")
    return rebuilt


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("freeze", "verify-plan", "freeze-resolutions", "check", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "roster", "roster-sha256", "audit", "audit-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action != "freeze":
            command.add_argument("--plan", required=True)
            command.add_argument("--plan-sha256", required=True)
        if action == "freeze-resolutions":
            command.add_argument("--spec", required=True)
        if action in ("check", "verify"):
            command.add_argument("--resolutions")
            command.add_argument("--resolutions-sha256")
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        out = bundle._target(a.output, a.repository)
        inputs = (a.repository, gate.read_json(a.roster), a.roster_sha256,
                  gate.read_json(a.audit), a.audit_sha256)
        if a.action == "freeze":
            result = freeze(*inputs)
        else:
            plan = gate.read_json(a.plan)
            if a.action == "verify-plan":
                result = verify_plan(plan, a.plan_sha256, *inputs)
            elif a.action == "freeze-resolutions":
                result = freeze_resolutions(plan, a.plan_sha256, gate.read_json(a.spec), *inputs)
            else:
                resolutions = gate.read_json(a.resolutions) if a.resolutions is not None else None
                kwargs = dict(resolutions=resolutions, resolutions_pin=a.resolutions_sha256)
                if a.action == "verify":
                    result = verify(gate.read_json(a.report), a.report_sha256,
                                    plan, a.plan_sha256, *inputs, **kwargs)
                else:
                    result = check(plan, a.plan_sha256, *inputs, **kwargs)
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Multi-dependency content accounting unavailable; no merge conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
