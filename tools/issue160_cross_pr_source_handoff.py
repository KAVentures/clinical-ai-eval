"""Exact source handoff between DISTINCT issue-160 integration PRs.

Same-PR roster refresh is handled by issue160_dependency_roster_transition.
A new PR is a new review identity even when its commit is identical.
This read-only operator tool never carries CI or review approval forward.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_dependency_roster_transition as transition
from . import issue160_integration_gate as gate

SCHEMA = "issue160-cross-pr-source-handoff/1"
MAX_REFERENCES = audit.MAX_REFERENCES
FLAGS = tuple(sorted(set(audit.FLAGS) | {
    "live_pr_roster_verified", "historical_ci_transferred",
    "historical_review_transferred", "dependency_closure_authorized",
    "source_scope_independently_approved", "candidate_code_executed",
    "previous_candidate_superseded", "requirements_closed",
}))
LIMITATIONS = (
    "Both rosters are independently pinned historical operator inputs, not live provider state.",
    "The canonical dependency audits are reproduced separately for each PR.",
    "Candidate ancestry and exact Git entry equality do not establish semantic preservation.",
    "A prior candidate listed as a current dependency remains an independent review obligation.",
    "Missing proposal rows and empty proposals are not evidence of preservation or closure.",
    "A distinct PR requires new exact CI, source review, and independent governance.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _pinned(roster, pin):
    result = audit.normalize(roster)
    same(audit.pin_roster(result), gate._digest(pin), "independent roster pin differs")
    return result


def _entry_state(path, tree, proposal):
    return audit._state(proposal["fork_entry"], proposal["proposed_entry"], tree.get(path))


def _projection(branch, before_tree, after_tree):
    if branch is None:
        return None
    before, after = Counter(), Counter()
    changes = Counter()
    changed = []
    for row in branch["paths"]:
        path = row["path"]
        old = _entry_state(path, before_tree, row)
        new = _entry_state(path, after_tree, row)
        before[old] += 1
        after[new] += 1
        changes[(old, new)] += 1
        if before_tree.get(path) != after_tree.get(path):
            changed.append({
                "path": path, "before_entry": before_tree.get(path),
                "after_entry": after_tree.get(path),
                "before_state": old, "after_state": new,
                "fork_entry": row["fork_entry"], "proposed_entry": row["proposed_entry"],
            })
    count = branch["changed_path_count"]
    gate.require(sum(before.values()) == sum(after.values()) == count,
                 "proposal denominator differs")
    return {
        "fork_commit": branch["fork_commit"],
        "head_commit": branch["head_commit"],
        "proposal_path_count": count,
        "empty_proposal": count == 0,
        "before_counts": {state: before[state] for state in audit.STATES},
        "after_counts": {state: after[state] for state in audit.STATES},
        "state_transitions": [
            {"before": old, "after": new, "count": changes[(old, new)]}
            for old in audit.STATES for new in audit.STATES
        ],
        "before_all_nonempty_paths_match": count > 0 and before["matches_proposal"] == count,
        "after_all_nonempty_paths_match": count > 0 and after["matches_proposal"] == count,
        "lost_exact_matches": sum(changes[("matches_proposal", x)]
                                  for x in audit.STATES if x != "matches_proposal"),
        "gained_exact_matches": sum(changes[(x, "matches_proposal")]
                                    for x in audit.STATES if x != "matches_proposal"),
        "changed_candidate_entries": changed,
        "unchanged_candidate_entry_count": count - len(changed),
    }


def _delta(before, after):
    paths = sorted(set(before) | set(after))
    gate.require(len(paths) <= gate.MAX_PATHS, "candidate union path limit exceeded")
    rows = []
    kinds = Counter()
    for path in paths:
        a, b = before.get(path), after.get(path)
        if a == b:
            continue
        kind = "added" if a is None else "removed" if b is None else "changed"
        kinds[kind] += 1
        rows.append({"path": path, "kind": kind, "before_entry": a, "after_entry": b})
    return {
        "union_path_count": len(paths), "unchanged_path_count": len(paths) - len(rows),
        "changed_path_count": len(rows),
        "counts": {kind: kinds[kind] for kind in ("added", "removed", "changed")},
        "paths": rows,
    }


def _capture_components(repository, previous, previous_pin, current, current_pin, *, authorized=False):
    """Return the handoff and the exact native audits used to construct it."""
    gate.require(authorized is True, "explicit private source custody authorization required")
    old, new = _pinned(previous, previous_pin), _pinned(current, current_pin)
    gate.require(old["candidate_pr"] != new["candidate_pr"],
                 "use canonical same-PR transition for the same PR")
    same(old["object_format"], new["object_format"], "object format differs")
    # Reject excessive proposal rosters using the same canonical bounded audit.
    first = audit.capture(repository, old, previous_pin)
    second = audit.capture(repository, new, current_pin)
    a, b = first["payload"], second["payload"]
    gate.require(a["source_reference_count"] + b["source_reference_count"] <= MAX_REFERENCES,
                 "cross-PR aggregate proposal reference limit exceeded")
    git = gate.Git(repository)
    before, after = git.tree(old["candidate_commit"]), git.tree(new["candidate_commit"])
    same(gate._tree_digest(before), a["candidate_tree_sha256"], "previous candidate tree differs")
    same(gate._tree_digest(after), b["candidate_tree_sha256"], "current candidate tree differs")
    earlier = {row["number"]: row for row in a["branches"]}
    later = {row["number"]: row for row in b["branches"]}
    rows = []
    states = Counter()
    for number in sorted(set(earlier) | set(later)):
        x, y = earlier.get(number), later.get(number)
        state = "retained" if x is not None and y is not None else (
            "previous_only" if x is not None else "current_only")
        states[state] += 1
        xp, yp = _projection(x, before, after), _projection(y, before, after)
        if xp is not None:
            same(xp["before_counts"], x["candidate_counts"], "previous audit counts differ")
        if yp is not None:
            same(yp["after_counts"], y["candidate_counts"], "current audit counts differ")
        rows.append({
            "number": number, "roster_state": state,
            "is_previous_candidate": number == old["candidate_pr"],
            "is_current_candidate": number == new["candidate_pr"],
            "previous_proposal": xp, "current_proposal": yp,
            "previous_head_ancestor_of_current_candidate": (
                git.ancestor(x["head_commit"], new["candidate_commit"]) if x is not None else None),
            "current_head_ancestor_of_previous_candidate": (
                git.ancestor(y["head_commit"], old["candidate_commit"]) if y is not None else None),
            "independent_review_required": True, "dependency_closed": False,
        })
    payload = {
        "repository": audit.REPOSITORY, "issue": 160,
        "previous": {"pr": old["candidate_pr"], "roster_sha256": previous_pin,
                     "audit_sha256": first["sha256"], "main_commit": old["main_commit"],
                     "candidate_commit": old["candidate_commit"],
                     "candidate_tree_sha256": a["candidate_tree_sha256"]},
        "current": {"pr": new["candidate_pr"], "roster_sha256": current_pin,
                    "audit_sha256": second["sha256"], "main_commit": new["main_commit"],
                    "candidate_commit": new["candidate_commit"],
                    "candidate_tree_sha256": b["candidate_tree_sha256"]},
        "candidate_relation": transition._relation(git, old["candidate_commit"], new["candidate_commit"]),
        "main_relation": transition._relation(git, old["main_commit"], new["main_commit"]),
        "candidate_delta": _delta(before, after),
        "previous_dependency_count": len(earlier), "current_dependency_count": len(later),
        "dependency_union_count": len(rows),
        "roster_counts": {key: states[key] for key in ("retained", "previous_only", "current_only")},
        "previous_candidate_listed_as_current_dependency": old["candidate_pr"] in later,
        "current_candidate_listed_as_previous_dependency": new["candidate_pr"] in earlier,
        "dependencies": rows, "private_custody_required": True,
        "new_pr_exact_review_required": True,
        **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    }
    receipt = gate.seal(SCHEMA, payload)
    gate.require(len(gate.canonical(receipt)) < gate.MAX_DOC_BYTES, "handoff receipt exceeds limit")
    return receipt, first, second


def capture(repository, previous, previous_pin, current, current_pin, *, authorized=False):
    return _capture_components(repository, previous, previous_pin, current, current_pin,
                               authorized=authorized)[0]


def verify(receipt, pin, repository, previous, previous_pin, current, current_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private source custody authorization required")
    gate.open_envelope(receipt, SCHEMA, pin)
    expected = capture(repository, previous, previous_pin, current, current_pin, authorized=True)
    same(receipt, expected, "cross-PR source handoff does not reproduce")
    return expected


def _output(path, repository):
    target = Path(path)
    repo = Path(repository).resolve(strict=True)
    parent = target.parent.resolve(strict=True)
    gate.require(parent != repo and repo not in parent.parents,
                 "private handoff output must be outside the repository")
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--previous-roster", required=True)
    parser.add_argument("--previous-roster-sha256", required=True)
    parser.add_argument("--current-roster", required=True)
    parser.add_argument("--current-roster-sha256", required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private source custody authorization required")
        target = _output(args.output, args.repository)
        inputs = (args.repository, gate.read_json(args.previous_roster),
                  args.previous_roster_sha256, gate.read_json(args.current_roster),
                  args.current_roster_sha256)
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None,
                         "capture does not accept a report")
            value = capture(*inputs, authorized=True)
        else:
            gate.require(args.report is not None and args.report_sha256 is not None,
                         "verify requires independently pinned report")
            value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError) as exc:
        # Avoid echoing raw source or private paths.
        print("cross-PR source handoff refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
