"""Read-only transition accounting for refreshed issue-160 dependency rosters.

Compare two independently retained canonical dependency rosters, not live
provider claims. Use the existing exact Git audit and its path-state
classification. A forward dependency tip can be absent from candidate
ancestry while its exact delta is present. Neither fact proves semantic
preservation. Removed dependencies are visible, never automatically
closed. No source code, Git hooks or remote provider requests execute.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-dependency-roster-transition/1"
RELATIONS = ("identical", "forward", "rewound", "diverged")
ROSTER_STATES = ("retained", "newly_listed", "no_longer_listed")
PROPOSAL_STATES = ("unchanged", "new", "withdrawn", "changed_fork",
                   "changed_proposal", "changed_fork_and_proposal", "no_proposal")
TIP_STATES = ("matches_current_tip", "matches_previous_tip", "different_from_both")
REASONS = ("tip_entry_changed", "proposal_changed", "candidate_entry_changed",
           "main_entry_changed")
FLAGS = tuple(sorted(set(audit.FLAGS) | {
    "live_pr_roster_verified", "candidate_code_executed",
    "dependency_removed_from_review", "previous_ci_success_carried_forward",
    "source_preservation_established", "independent_review_completed",
    "requirements_closed",
}))
LIMITATIONS = (
    "Both rosters are operator-retained exact snapshots; no current provider state is queried.",
    "Commit ancestry is not source preservation. Exact path entries are compared using the canonical Git source audit.",
    "Tip deltas compare previous and current head trees, independently of their fork-relative proposals.",
    "A tip delta matched by the candidate does not establish that the dependency's entire proposal is preserved.",
    "Changed fork or base, rewritten history, new and omitted dependencies require independent review.",
    "An omitted dependency is not closed or superseded. No historical test success is carried forward.",
    "An unchanged or empty delta is not a review conclusion. All requirements remain open.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _pinned(roster, pin):
    value = audit.normalize(roster)
    same(gate.digest(value), gate._digest(pin), "independent dependency roster pin differs")
    return value


def _relation(git, old, new):
    if old == new:
        return "identical"
    if git.ancestor(old, new):
        return "forward"
    if git.ancestor(new, old):
        return "rewound"
    return "diverged"


def _root(git, value, cache):
    main, candidate = (git.commit(value[key]) for key in ("main_commit", "candidate_commit"))
    gate.require(git.ancestor(main, candidate), "candidate must descend from its pinned main")
    for oid in (main, candidate):
        if oid not in cache:
            cache[oid] = git.tree(oid)
    return {
        "main_commit": main,
        "candidate_commit": candidate,
        "main_tree_sha256": gate._tree_digest(cache[main]),
        "candidate_tree_sha256": gate._tree_digest(cache[candidate]),
        "main_tree_path_count": len(cache[main]),
        "candidate_tree_path_count": len(cache[candidate]),
    }


def _branch(git, row, roots, cache, local_cache, include_audit):
    if row is None:
        return None, None, None, None
    base, head = (git.commit(row[key]) for key in ("base_commit", "head_commit"))
    fork = audit._merge_base(git, base, head)
    # Only the main/candidate trees are shared across branches. Per-branch
    # head/fork trees are discarded after the transition is projected.
    def read(oid):
        if oid in cache:
            return cache[oid]
        if oid not in local_cache:
            local_cache[oid] = git.tree(oid)
        return local_cache[oid]

    f, h = read(fork), read(head)
    snapshot = {
        **row,
        "fork_commit": fork,
        "fork_tree_sha256": gate._tree_digest(f),
        "head_tree_sha256": gate._tree_digest(h),
        "fork_is_declared_base": fork == base,
        "head_is_ancestor_of_main": git.ancestor(head, roots["main_commit"]),
        "head_is_ancestor_of_candidate": git.ancestor(head, roots["candidate_commit"]),
        "fork_path_count": len(f),
        "head_path_count": len(h),
    }
    audit_row = None
    if include_audit:
        changes = audit._delta(f, h, cache[roots["main_commit"]], cache[roots["candidate_commit"]])
        audit_row = audit._summarize(row, fork, changes, git, roots["main_commit"], roots["candidate_commit"])
        audit_row.update(fork_tree_sha256=snapshot["fork_tree_sha256"],
                         head_tree_sha256=snapshot["head_tree_sha256"])
    return snapshot, f, h, audit_row


def _proposal(fork, head, path):
    if fork is None:
        return None
    before, after = fork.get(path), head.get(path)
    if before == after:
        return None
    return {"fork_entry": before, "proposed_entry": after}


def _proposal_state(old, new):
    if old is None:
        return "no_proposal" if new is None else "new"
    if new is None:
        return "withdrawn"
    if old == new:
        return "unchanged"
    fork_changed = old["fork_entry"] != new["fork_entry"]
    proposal_changed = old["proposed_entry"] != new["proposed_entry"]
    if fork_changed and proposal_changed:
        return "changed_fork_and_proposal"
    return "changed_fork" if fork_changed else "changed_proposal"


def _state(proposal, observed):
    if proposal is None:
        return None
    return audit._state(proposal["fork_entry"], proposal["proposed_entry"], observed)


def _tip_state(before, after, observed):
    state = audit._state(before, after, observed)
    return {"matches_proposal": "matches_current_tip", "matches_fork_base": "matches_previous_tip",
            "different_from_both": "different_from_both"}[state]


def _changed_paths(fork, head):
    if fork is None:
        return set()
    return {path for path in set(fork) | set(head) if fork.get(path) != head.get(path)}


def _counts(counter, states):
    gate.require(set(counter) <= set(states), "unsupported dependency transition state")
    return {state: counter[state] for state in states}


def _path_rows(old_fork, old_head, new_fork, new_head, old_main, old_candidate,
               new_main, new_candidate, remaining):
    old_paths = _changed_paths(old_fork, old_head)
    new_paths = _changed_paths(new_fork, new_head)
    tip_paths = (_changed_paths(old_head, new_head)
                 if old_head is not None and new_head is not None else set())
    paths = old_paths | new_paths | tip_paths
    gate.require(len(paths) <= remaining, "dependency transition source reference limit exceeded")
    proposal_counts = Counter()
    previous_counts, current_counts = Counter(), Counter()
    previous_on_current, current_on_previous = Counter(), Counter()
    tip_on_main, tip_on_candidate, tip_on_previous_candidate = Counter(), Counter(), Counter()
    reason_counts = Counter()
    rows = []
    for path in sorted(paths):
        old = _proposal(old_fork, old_head, path)
        new = _proposal(new_fork, new_head, path)
        change = _proposal_state(old, new)
        proposal_counts[change] += 1
        previous_main, current_main = old_main.get(path), new_main.get(path)
        previous_candidate, current_candidate = old_candidate.get(path), new_candidate.get(path)
        old_state = _state(old, previous_candidate)
        new_state = _state(new, current_candidate)
        old_now = _state(old, current_candidate)
        new_before = _state(new, previous_candidate)
        if old is not None:
            previous_counts[old_state] += 1
            previous_on_current[old_now] += 1
        if new is not None:
            current_counts[new_state] += 1
            current_on_previous[new_before] += 1
        tip = None
        reasons = []
        if path in tip_paths:
            before, after = old_head.get(path), new_head.get(path)
            tip = {
                "previous_tip_entry": before,
                "current_tip_entry": after,
                "change_kind": "added" if before is None else "removed" if after is None else "changed",
                "previous_candidate_state": _tip_state(before, after, previous_candidate),
                "current_main_state": _tip_state(before, after, current_main),
                "current_candidate_state": _tip_state(before, after, current_candidate),
            }
            tip_on_previous_candidate[tip["previous_candidate_state"]] += 1
            tip_on_main[tip["current_main_state"]] += 1
            tip_on_candidate[tip["current_candidate_state"]] += 1
            reasons.append("tip_entry_changed")
        if change not in ("unchanged", "no_proposal"):
            reasons.append("proposal_changed")
        if previous_candidate != current_candidate:
            reasons.append("candidate_entry_changed")
        if previous_main != current_main:
            reasons.append("main_entry_changed")
        if not reasons:
            # Counts still include every relevant proposal path. Only
            # changed observations need expanded navigation rows.
            continue
        reason_counts.update(reasons)
        rows.append({
            "path": path,
            "reasons": reasons,
            "proposal_transition": change,
            "previous_proposal": old,
            "current_proposal": new,
            "previous_main_entry": previous_main,
            "current_main_entry": current_main,
            "previous_candidate_entry": previous_candidate,
            "current_candidate_entry": current_candidate,
            "previous_proposal_on_previous_candidate": old_state,
            "previous_proposal_on_current_candidate": old_now,
            "current_proposal_on_previous_candidate": new_before,
            "current_proposal_on_current_candidate": new_state,
            "tip_delta": tip,
            "semantic_review_still_required": True,
        })
    # Explicitly distinguish an unavailable tip comparison (no old/new
    # branch) from an observed empty delta.
    tip_available = old_head is not None and new_head is not None
    return {
        "relevant_path_count": len(paths),
        "expanded_changed_path_count": len(rows),
        "unchanged_observation_path_count": len(paths) - len(rows),
        "previous_proposed_path_count": len(old_paths),
        "current_proposed_path_count": len(new_paths),
        "proposal_transition_counts": _counts(proposal_counts, PROPOSAL_STATES),
        "previous_proposal_on_previous_candidate_counts": _counts(previous_counts, audit.STATES),
        "previous_proposal_on_current_candidate_counts": _counts(previous_on_current, audit.STATES),
        "current_proposal_on_previous_candidate_counts": _counts(current_on_previous, audit.STATES),
        "current_proposal_on_current_candidate_counts": _counts(current_counts, audit.STATES),
        "tip_delta_available": tip_available,
        "tip_delta_path_count": len(tip_paths) if tip_available else None,
        "tip_delta_on_previous_candidate_counts": _counts(tip_on_previous_candidate, TIP_STATES) if tip_available else None,
        "tip_delta_on_current_main_counts": _counts(tip_on_main, TIP_STATES) if tip_available else None,
        "tip_delta_on_current_candidate_counts": _counts(tip_on_candidate, TIP_STATES) if tip_available else None,
        "all_nonempty_tip_delta_paths_match_current_candidate": bool(tip_paths) and
            tip_on_candidate["matches_current_tip"] == len(tip_paths),
        "all_nonempty_current_proposed_paths_match_candidate": bool(new_paths) and
            current_counts["matches_proposal"] == len(new_paths),
        "expanded_path_reason_counts": _counts(reason_counts, REASONS),
        "changed_paths": rows,
    }


def _branch_transition(git, number, before, after, previous, current, cache, remaining, include_audits):
    # At most four distinct fork/head trees per branch pair are retained.
    # This cache is not shared across unrelated dependencies.
    local_cache = {}
    old, of, oh, old_audit = _branch(git, before, previous, cache, local_cache, include_audits)
    new, nf, nh, new_audit = _branch(git, after, current, cache, local_cache, include_audits)
    state = "newly_listed" if old is None else "no_longer_listed" if new is None else "retained"
    metadata = None if state != "retained" else [
        key for key in ("title", "draft", "base_ref", "base_commit", "head_commit")
        if old[key] != new[key]]
    relations = {}
    for key in ("base_commit", "fork_commit", "head_commit"):
        relations[key] = None if state != "retained" else _relation(git, old[key], new[key])
    paths = _path_rows(of, oh, nf, nh, cache[previous["main_commit"]],
                       cache[previous["candidate_commit"]], cache[current["main_commit"]],
                       cache[current["candidate_commit"]], remaining)
    row = {
        "number": number,
        "roster_state": state,
        "previous": old,
        "current": new,
        "changed_roster_fields": metadata,
        "base_relation": relations["base_commit"],
        "fork_relation": relations["fork_commit"],
        "head_relation": relations["head_commit"],
        **paths,
        "independent_review_required": True,
        "supersession_authorized": False,
        "dependency_closed": False,
    }
    return row, old_audit, new_audit


def _capture(repository, previous_roster, previous_pin, current_roster, current_pin, *, include_audits):
    previous, current = _pinned(previous_roster, previous_pin), _pinned(current_roster, current_pin)
    for key in ("schema", "repository", "issue", "candidate_pr", "object_format"):
        same(previous[key], current[key], "dependency roster transition scope differs")
    old_index = {row["number"]: row for row in previous["branches"]}
    new_index = {row["number"]: row for row in current["branches"]}
    numbers = sorted(set(old_index) | set(new_index))
    gate.require(len(numbers) <= 2 * audit.MAX_BRANCHES, "dependency transition branch limit exceeded")
    git = gate.Git(repository)
    same(git.object_format, previous["object_format"], "repository object format differs")
    cache = {}
    old_root, new_root = _root(git, previous, cache), _root(git, current, cache)
    rows, old_rows, new_rows, total = [], [], [], 0
    for number in numbers:
        row, old_audit, new_audit = _branch_transition(git, number, old_index.get(number), new_index.get(number),
                                 old_root, new_root, cache, audit.MAX_REFERENCES - total, include_audits)
        if old_audit is not None:
            old_rows.append(old_audit)
        if new_audit is not None:
            new_rows.append(new_audit)
        total += row["relevant_path_count"]
        gate.require(total <= audit.MAX_REFERENCES, "dependency transition source reference limit exceeded")
        rows.append(row)
    states = Counter(row["roster_state"] for row in rows)
    retained = [row for row in rows if row["roster_state"] == "retained"]
    head_relations = Counter(row["head_relation"] for row in retained)
    result = gate.seal(SCHEMA, {
        "issue": current["issue"],
        "repository": current["repository"],
        "candidate_pr": current["candidate_pr"],
        "object_format": current["object_format"],
        "previous_roster_sha256": previous_pin,
        "current_roster_sha256": current_pin,
        "previous_scope_note": previous["scope_note"],
        "current_scope_note": current["scope_note"],
        "previous": old_root,
        "current": new_root,
        "main_relation": _relation(git, old_root["main_commit"], new_root["main_commit"]),
        "candidate_relation": _relation(git, old_root["candidate_commit"], new_root["candidate_commit"]),
        "previous_branch_count": len(old_index),
        "current_branch_count": len(new_index),
        "distinct_branch_count": len(rows),
        "roster_state_counts": _counts(states, ROSTER_STATES),
        "retained_head_relation_counts": _counts(head_relations, RELATIONS),
        "newly_listed_pr_numbers": [row["number"] for row in rows if row["roster_state"] == "newly_listed"],
        "no_longer_listed_pr_numbers": [row["number"] for row in rows if row["roster_state"] == "no_longer_listed"],
        "rewound_or_diverged_head_pr_numbers": [row["number"] for row in retained
                                                 if row["head_relation"] in ("rewound", "diverged")],
        "forward_head_pr_numbers": [row["number"] for row in retained if row["head_relation"] == "forward"],
        "nonempty_tip_delta_matching_candidate_pr_numbers": [row["number"] for row in retained
            if row["all_nonempty_tip_delta_paths_match_current_candidate"]],
        "relevant_source_reference_count": total,
        "expanded_changed_source_reference_count": sum(row["expanded_changed_path_count"] for row in rows),
        "unchanged_observation_reference_count": sum(row["unchanged_observation_path_count"] for row in rows),
        "branches": rows,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_dependency_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "dependency transition exceeds document budget")
    if not include_audits:
        return result
    old_source = audit._report(previous, previous_pin, cache[old_root["main_commit"]],
                               cache[old_root["candidate_commit"]], old_rows)
    new_source = audit._report(current, current_pin, cache[new_root["main_commit"]],
                               cache[new_root["candidate_commit"]], new_rows)
    return result, old_source, new_source


def capture(repository, previous_roster, previous_pin, current_roster, current_pin):
    return _capture(repository, previous_roster, previous_pin, current_roster, current_pin,
                    include_audits=False)


def capture_components(repository, previous_roster, previous_pin, current_roster, current_pin):
    """Return identical canonical audit receipts and transition from one native tree pass."""
    return _capture(repository, previous_roster, previous_pin, current_roster, current_pin,
                    include_audits=True)


def verify(value, pin, *inputs):
    gate.open_envelope(value, SCHEMA, pin)
    result = capture(*inputs)
    same(value, result, "dependency roster transition does not reproduce")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "previous-roster", "previous-roster-sha256",
                    "current-roster", "current-roster-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = p.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        inputs = (a.repository, gate.read_json(a.previous_roster), a.previous_roster_sha256,
                  gate.read_json(a.current_roster), a.current_roster_sha256)
        value = (capture(*inputs) if a.action == "capture" else
                 verify(gate.read_json(a.report), a.report_sha256, *inputs))
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Dependency roster transition unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
