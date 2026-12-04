"""Private cross-PR review navigation from native Git audit replay.

A previous path may disappear from a current proposal, while its source
and review obligation remain relevant. Link both independent task
contexts without migrating notes, attesting semantic equivalence, or
accepting the current proposal. Candidate-only changes remain visible.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_cross_pr_source_handoff as handoff
from . import issue160_integration_gate as gate
from . import issue160_source_review_packets as packets

SCHEMA = "issue160-cross-pr-review-worklist/1"
MAX_ROWS = 120_000
ROSTER_STATES = ("retained", "previous_only", "current_only")
LINK_STATES = ("specific_path_task", "branch_review_only",
               "outside_proposal_branch_review", "dependency_not_listed")
PROPOSAL_STATES = ("same_entries", "changed_fork", "changed_proposed_entry",
                   "changed_fork_and_proposed_entry", "previous_only", "current_only")
TASK_STATES = ("both_specific", "previous_specific_only", "current_specific_only",
               "neither_specific")
FLAGS = tuple(sorted(set(handoff.FLAGS) | set(packets.FLAGS) | {
    "historical_notes_transferred", "historical_task_resolution_transferred",
    "current_review_completed", "candidate_only_changes_independently_reviewed",
    "review_scope_approved",
}))
LIMITATIONS = (
    "This worklist replays the native exact cross-PR source handoff and canonical source review packets.",
    "Every prior and current proposal path is included, not only special path-review tasks.",
    "Task IDs belong to their exact separate source-audit contexts; a linked subject is not a migrated task.",
    "A branch-level link outside a proposal is navigation only, not a path-specific review.",
    "Candidate changes outside all declared proposals are visible as separate unreviewed navigation subjects.",
    "No path, branch, candidate, requirement, CI gate or clinical claim is closed.",
    "Source names and object commitments are private; no reviewer text or actual source bytes are included.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _index(rows, key):
    result = {}
    for row in rows:
        ident = row[key] if isinstance(key, str) else key(row)
        gate.require(ident not in result, "duplicate worklist index key")
        result[ident] = row
    return result


def _context(value, packet_value):
    p, q = value["payload"], packet_value["payload"]
    same(value["sha256"], q["audit_sha256"], "source packet audit identity differs")
    for field in ("candidate_pr", "candidate_commit", "main_commit",
                  "candidate_tree_sha256", "main_tree_sha256", "roster_sha256"):
        same(p[field], q[field], "source packet scope differs")
    branches = _index(p["branches"], "number")
    branch_packets = _index(q["branch_review_packets"], "dependency_pr")
    same(sorted(branches), sorted(branch_packets), "source packet branch roster differs")
    path_tasks = _index(q["path_review_tasks"], lambda row: (row["dependency_pr"], row["path"]))
    all_paths = {}
    for n, branch in branches.items():
        paths = _index(branch["paths"], "path")
        same(len(paths), branch["changed_path_count"], "source proposal path count differs")
        all_paths[n] = paths
        bp = branch_packets[n]
        same(bp["branch_review_task_id"], packets._branch_task_id(value["sha256"], n),
             "branch task identity differs")
        for field in ("changed_path_count", "fork_commit", "head_commit", "candidate_counts"):
            same(bp[field], branch[field], "branch packet context differs")
    seen = defaultdict(list)
    for (n, path), task in path_tasks.items():
        gate.require(n in all_paths and path in all_paths[n], "source task outside proposal")
        same(task["task_id"], packets._path_task_id(value["sha256"], n, path),
             "path task identity differs")
        change = all_paths[n][path]
        for field in ("candidate_state", "main_state", "fork_entry", "proposed_entry",
                      "candidate_entry", "main_entry"):
            same(task[field], change[field], "source task observation differs")
        seen[n].append(task["task_id"])
    for n, bp in branch_packets.items():
        same(sorted(seen[n]), sorted(bp["path_review_task_ids"]), "branch task membership differs")
    same(sum(len(paths) for paths in all_paths.values()), p["source_reference_count"],
         "source reference denominator differs")
    return {"branches": branches, "paths": all_paths, "branch_packets": branch_packets,
            "path_tasks": path_tasks, "audit_sha256": value["sha256"],
            "packet_sha256": packet_value["sha256"]}


def _link(context, number, path):
    branch = context["branch_packets"].get(number)
    if branch is None:
        return {"state": "dependency_not_listed", "branch_task_id": None,
                "path_task_id": None, "path_task_context_sha256": None, "reasons": []}
    branch_task = branch["branch_review_task_id"]
    change = context["paths"][number].get(path)
    if change is None:
        return {"state": "outside_proposal_branch_review", "branch_task_id": branch_task,
                "path_task_id": None, "path_task_context_sha256": None, "reasons": []}
    task = context["path_tasks"].get((number, path))
    if task is None:
        return {"state": "branch_review_only", "branch_task_id": branch_task,
                "path_task_id": None, "path_task_context_sha256": None, "reasons": []}
    return {"state": "specific_path_task", "branch_task_id": branch_task,
            "path_task_id": task["task_id"], "path_task_context_sha256": gate.digest(task),
            "reasons": task["review_reasons"]}


def _source(change):
    if change is None:
        return None
    return {field: change[field] for field in ("change_kind", "fork_entry", "proposed_entry",
                                               "main_entry", "candidate_entry", "main_state",
                                               "candidate_state")}


def _proposal_state(before, after):
    if before is None:
        gate.require(after is not None, "path absent from both proposals")
        return "current_only"
    if after is None:
        return "previous_only"
    fork = before["fork_entry"] != after["fork_entry"]
    proposal = before["proposed_entry"] != after["proposed_entry"]
    if fork and proposal:
        return "changed_fork_and_proposed_entry"
    if fork:
        return "changed_fork"
    if proposal:
        return "changed_proposed_entry"
    return "same_entries"


def _task_state(before, after):
    a, b = before["path_task_id"] is not None, after["path_task_id"] is not None
    return ("both_specific" if a and b else "previous_specific_only" if a
            else "current_specific_only" if b else "neither_specific")


def _counts(counter, states):
    gate.require(set(counter) <= set(states), "unexpected worklist state")
    return {state: counter[state] for state in states}


def _row_id(pin, kind, number, path):
    return gate.digest({"handoff_sha256": gate._digest(pin), "kind": kind,
                        "dependency_pr": number, "path": path})


def _branch_link(context, n):
    branch = context["branch_packets"].get(n)
    if branch is None:
        return None
    return {"branch_task_id": branch["branch_review_task_id"],
            "branch_task_context_sha256": gate.digest(branch),
            "declared_base_commit": branch["declared_base_commit"],
            "fork_commit": branch["fork_commit"],
            "head_commit": branch["head_commit"],
            "proposal_path_count": branch["changed_path_count"],
            "specific_path_task_count": branch["path_review_task_count"],
            "candidate_counts": branch["candidate_counts"],
            "empty_proposal": branch["empty_proposal"]}


def _branch_row(pin, n, old, new, delta, remaining):
    a, b = old["paths"].get(n, {}), new["paths"].get(n, {})
    union = sorted(set(a) | set(b))
    gate.require(len(union) <= remaining, "worklist proposal row budget exceeded")
    proposal_counts, tasks, old_links, new_links = Counter(), Counter(), Counter(), Counter()
    rows = []
    for path in union:
        before, after = a.get(path), b.get(path)
        x, y = _link(old, n, path), _link(new, n, path)
        state, task_state = _proposal_state(before, after), _task_state(x, y)
        proposal_counts[state] += 1
        tasks[task_state] += 1
        old_links[x["state"]] += 1
        new_links[y["state"]] += 1
        change = delta.get(path)
        if change is not None:
            if before is not None:
                same(before["candidate_entry"], change["before_entry"],
                     "previous proposal candidate entry differs")
            if after is not None:
                same(after["candidate_entry"], change["after_entry"],
                     "current proposal candidate entry differs")
        elif before is not None and after is not None:
            same(before["candidate_entry"], after["candidate_entry"],
                 "unchanged candidate entry differs")
        rows.append({
            "row_id": _row_id(pin, "proposal", n, path),
            "dependency_pr": n, "path": path,
            "previous_proposal": _source(before), "current_proposal": _source(after),
            "proposal_state": state, "task_link_state": task_state,
            "previous_link": x, "current_link": y,
            "candidate_delta_row_id": (
                _row_id(pin, "candidate_delta", None, path) if change is not None else None),
            "independent_review_required": True, "historical_resolution_transferred": False,
        })
    before, after = _branch_link(old, n), _branch_link(new, n)
    roster_state = ("retained" if before is not None and after is not None else
                    "previous_only" if before is not None else "current_only")
    gate.require(before is not None or after is not None, "empty branch subject")
    same(len(a), before["proposal_path_count"] if before is not None else 0,
         "previous proposal count differs")
    same(len(b), after["proposal_path_count"] if after is not None else 0,
         "current proposal count differs")
    same(sum(tasks.values()), len(union), "task union denominator differs")
    same(old_links["specific_path_task"], before["specific_path_task_count"] if before else 0,
         "previous specific task count differs")
    same(new_links["specific_path_task"], after["specific_path_task_count"] if after else 0,
         "current specific task count differs")
    return {
        "row_id": _row_id(pin, "branch", n, None), "dependency_pr": n,
        "roster_state": roster_state,
        "previous": before, "current": after,
        "union_path_count": len(union),
        "previous_path_count": len(a), "current_path_count": len(b),
        "proposal_state_counts": _counts(proposal_counts, PROPOSAL_STATES),
        "task_link_counts": _counts(tasks, TASK_STATES),
        "previous_link_counts": _counts(old_links, LINK_STATES),
        "current_link_counts": _counts(new_links, LINK_STATES),
        "paths": rows, "independent_branch_review_required": True,
        "dependency_closed": False,
    }


def _candidate_delta_rows(pin, delta, proposal_refs):
    rows = []
    for path, change in sorted(delta.items()):
        refs = sorted(proposal_refs.get(path, []), key=lambda x: x["dependency_pr"])
        rows.append({
            "row_id": _row_id(pin, "candidate_delta", None, path),
            "path": path, "change_kind": change["kind"],
            "previous_entry": change["before_entry"], "current_entry": change["after_entry"],
            "proposal_links": refs,
            "proposal_reference_count": len(refs),
            "outside_all_declared_proposals": not refs,
            "independent_review_required": True,
            "review_completed": False,
        })
    return rows


def _project(value, previous_audit, current_audit, previous_packets, current_packets):
    p = value["payload"]
    old, new = _context(previous_audit, previous_packets), _context(current_audit, current_packets)
    same(old["audit_sha256"], p["previous"]["audit_sha256"], "previous native audit differs")
    same(new["audit_sha256"], p["current"]["audit_sha256"], "current native audit differs")
    delta = _index(p["candidate_delta"]["paths"], "path")
    same(len(delta), p["candidate_delta"]["changed_path_count"], "candidate delta count differs")
    remaining = MAX_ROWS - len(delta)
    gate.require(remaining >= 0, "worklist candidate delta budget exceeded")
    branches, refs = [], defaultdict(list)
    roster_counts, proposal_counts, task_counts = Counter(), Counter(), Counter()
    old_links, new_links = Counter(), Counter()
    numbers = sorted(set(old["branches"]) | set(new["branches"]))
    gate.require(len(numbers) <= remaining, "worklist branch budget exceeded")
    remaining -= len(numbers)
    for n in numbers:
        row = _branch_row(value["sha256"], n, old, new, delta, remaining)
        remaining -= row["union_path_count"]
        roster_counts[row["roster_state"]] += 1
        proposal_counts.update(row["proposal_state_counts"])
        task_counts.update(row["task_link_counts"])
        old_links.update(row["previous_link_counts"])
        new_links.update(row["current_link_counts"])
        for path in row["paths"]:
            if path["candidate_delta_row_id"] is not None:
                refs[path["path"]].append({
                    "dependency_pr": n, "proposal_row_id": path["row_id"],
                    "previous_proposal_present": path["previous_proposal"] is not None,
                    "current_proposal_present": path["current_proposal"] is not None,
                })
        branches.append(row)
    same(_counts(roster_counts, ROSTER_STATES), p["roster_counts"], "handoff branch roster differs")
    changes = _candidate_delta_rows(value["sha256"], delta, refs)
    union_count = sum(row["union_path_count"] for row in branches)
    same(sum(proposal_counts.values()), union_count, "proposal state denominator differs")
    same(sum(task_counts.values()), union_count, "task state denominator differs")
    same(sum(old_links.values()), union_count, "previous link denominator differs")
    same(sum(new_links.values()), union_count, "current link denominator differs")
    same(sum(row["previous_path_count"] for row in branches),
         previous_audit["payload"]["source_reference_count"], "previous source coverage differs")
    same(sum(row["current_path_count"] for row in branches),
         current_audit["payload"]["source_reference_count"], "current source coverage differs")
    ids = [row["row_id"] for row in branches] + [path["row_id"] for row in branches
                                               for path in row["paths"]] + [row["row_id"] for row in changes]
    gate.require(len(ids) == len(set(ids)), "duplicate worklist row identity")
    report = gate.seal(SCHEMA, {
        "repository": p["repository"], "issue": p["issue"],
        "handoff_sha256": value["sha256"], "previous": p["previous"], "current": p["current"],
        "previous_source_packets_sha256": old["packet_sha256"],
        "current_source_packets_sha256": new["packet_sha256"],
        "branch_count": len(branches), "proposal_union_path_reference_count": union_count,
        "candidate_delta_count": len(changes),
        "candidate_delta_outside_all_proposals_count": sum(row["outside_all_declared_proposals"]
                                                           for row in changes),
        "roster_counts": _counts(roster_counts, ROSTER_STATES),
        "proposal_state_counts": _counts(proposal_counts, PROPOSAL_STATES),
        "task_link_counts": _counts(task_counts, TASK_STATES),
        "previous_link_counts": _counts(old_links, LINK_STATES),
        "current_link_counts": _counts(new_links, LINK_STATES),
        "branches": branches, "candidate_changes": changes,
        "private_custody_required": True, "independent_review_required": True,
        "closed_dependency_count": 0, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(report)) < gate.MAX_DOC_BYTES, "worklist document exceeds limit")
    return report


def capture(value, pin, repository, previous, previous_pin, current, current_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private review custody authorization required")
    gate.open_envelope(value, handoff.SCHEMA, pin)
    expected, old, new = handoff._capture_components(repository, previous, previous_pin, current,
                                                     current_pin, authorized=True)
    same(value, expected, "cross-PR source handoff does not reproduce")
    return _project(expected, old, new, packets._project(old), packets._project(new))


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private review custody authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    actual = capture(*inputs, authorized=True)
    same(report, actual, "cross-PR review worklist does not reproduce")
    return actual


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--previous-roster", required=True)
    parser.add_argument("--previous-roster-sha256", required=True)
    parser.add_argument("--current-roster", required=True)
    parser.add_argument("--current-roster-sha256", required=True)
    parser.add_argument("--handoff", required=True)
    parser.add_argument("--handoff-sha256", required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private review custody authorization required")
        output = handoff._output(args.output, args.repository)
        inputs = (gate.read_json(args.handoff), args.handoff_sha256, args.repository,
                  gate.read_json(args.previous_roster), args.previous_roster_sha256,
                  gate.read_json(args.current_roster), args.current_roster_sha256)
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
            value = capture(*inputs, authorized=True)
        else:
            gate.require(args.report and args.report_sha256, "verify requires independently pinned report")
            value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(output, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError):
        print("cross-PR review worklist refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
