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
    validate_compact(result, result["sha256"])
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


def _counter(value, states):
    gate.fields(value, states)
    gate.require(all(type(value[key]) is int and value[key] >= 0 for key in states),
                 "invalid retained transition denominator")
    return Counter(value)


BRANCH_TRANSITION_FIELDS = (
    "number", "roster_state", "previous", "current", "changed_roster_fields",
    "base_relation", "fork_relation", "head_relation", "relevant_path_count",
    "expanded_changed_path_count", "unchanged_observation_path_count",
    "previous_proposed_path_count", "current_proposed_path_count",
    "proposal_transition_counts", "previous_proposal_on_previous_candidate_counts",
    "previous_proposal_on_current_candidate_counts",
    "current_proposal_on_previous_candidate_counts",
    "current_proposal_on_current_candidate_counts", "tip_delta_available",
    "tip_delta_path_count", "tip_delta_on_previous_candidate_counts",
    "tip_delta_on_current_main_counts", "tip_delta_on_current_candidate_counts",
    "all_nonempty_tip_delta_paths_match_current_candidate",
    "all_nonempty_current_proposed_paths_match_candidate",
    "expanded_path_reason_counts", "changed_paths", "independent_review_required",
    "supersession_authorized", "dependency_closed",
)
TRANSITION_PATH_FIELDS = (
    "path", "reasons", "proposal_transition", "previous_proposal", "current_proposal",
    "previous_main_entry", "current_main_entry", "previous_candidate_entry",
    "current_candidate_entry", "previous_proposal_on_previous_candidate",
    "previous_proposal_on_current_candidate", "current_proposal_on_previous_candidate",
    "current_proposal_on_current_candidate", "tip_delta", "semantic_review_still_required",
)
TIP_FIELDS = ("previous_tip_entry", "current_tip_entry", "change_kind",
              "previous_candidate_state", "current_main_state", "current_candidate_state")


def _validate_compact_branch(row):
    """Check compact changed rows and the exact omitted-unchanged denominator.

    This is a retained consistency check, not a local Git replay. An
    omitted row must represent an unchanged proposal and unchanged
    candidate and main entries; all four proposal-state residuals agree.
    """
    gate.fields(row, BRANCH_TRANSITION_FIELDS)
    for key in ("relevant_path_count", "expanded_changed_path_count",
                "unchanged_observation_path_count", "previous_proposed_path_count",
                "current_proposed_path_count"):
        gate.require(type(row[key]) is int and row[key] >= 0, "invalid retained transition denominator")
    expanded = row["changed_paths"]
    gate.require(isinstance(expanded, list) and len(expanded) == row["expanded_changed_path_count"],
                 "expanded transition denominator differs")
    omitted = row["unchanged_observation_path_count"]
    same(len(expanded) + omitted, row["relevant_path_count"], "transition path denominator differs")
    paths = [gate._path(item["path"]) for item in expanded]
    same(paths, sorted(set(paths)), "transition expanded path roster differs")
    proposals, reasons = Counter({"unchanged": omitted}), Counter()
    keys = ("previous_proposal_on_previous_candidate", "previous_proposal_on_current_candidate",
            "current_proposal_on_previous_candidate", "current_proposal_on_current_candidate")
    observed = {key: Counter() for key in keys}
    tips = {key: Counter() for key in ("previous_candidate_state", "current_main_state", "current_candidate_state")}
    for item in expanded:
        gate.fields(item, TRANSITION_PATH_FIELDS)
        before, after = item["previous_proposal"], item["current_proposal"]
        change = _proposal_state(before, after)
        same(item["proposal_transition"], change, "retained proposal transition differs")
        proposals[change] += 1
        expected = []
        tip = item["tip_delta"]
        if tip is not None:
            gate.fields(tip, TIP_FIELDS)
            a, z = tip["previous_tip_entry"], tip["current_tip_entry"]
            same(tip["change_kind"], "added" if a is None else "removed" if z is None else "changed",
                 "retained tip change kind differs")
            for key, entry in (("previous_candidate_state", item["previous_candidate_entry"]),
                               ("current_main_state", item["current_main_entry"]),
                               ("current_candidate_state", item["current_candidate_entry"])):
                state = _tip_state(a, z, entry)
                same(tip[key], state, "retained tip path state differs")
                tips[key][state] += 1
            expected.append("tip_entry_changed")
        if change not in ("unchanged", "no_proposal"):
            expected.append("proposal_changed")
        if item["previous_candidate_entry"] != item["current_candidate_entry"]:
            expected.append("candidate_entry_changed")
        if item["previous_main_entry"] != item["current_main_entry"]:
            expected.append("main_entry_changed")
        gate.require(expected, "expanded transition path has no changed observation")
        same(item["reasons"], expected, "retained transition path reasons differ")
        reasons.update(expected)
        states = (_state(before, item["previous_candidate_entry"]),
                  _state(before, item["current_candidate_entry"]),
                  _state(after, item["previous_candidate_entry"]),
                  _state(after, item["current_candidate_entry"]))
        for key, state in zip(keys, states):
            same(item[key], state, "retained proposal path state differs")
            if state is not None:
                observed[key][state] += 1
        gate.require(item["semantic_review_still_required"] is True,
                     "retained transition path claims completed review")
    same(_counts(_counter(row["proposal_transition_counts"], PROPOSAL_STATES), PROPOSAL_STATES),
         _counts(proposals, PROPOSAL_STATES),
         "proposal transition denominator differs")
    same(_counts(_counter(row["expanded_path_reason_counts"], REASONS), REASONS),
         _counts(reasons, REASONS),
         "transition path reason denominator differs")
    residuals = []
    for key in keys:
        total = _counter(row[key + "_counts"], audit.STATES)
        expected_count = row["previous_proposed_path_count"] if key.startswith("previous") else row["current_proposed_path_count"]
        same(sum(total.values()), expected_count, "proposal observation denominator differs")
        residual = {state: total[state] - observed[key][state] for state in audit.STATES}
        gate.require(all(value >= 0 for value in residual.values()) and sum(residual.values()) == omitted,
                     "retained unchanged observation denominator differs")
        residuals.append(residual)
    gate.require(all(item == residuals[0] for item in residuals),
                 "omitted unchanged proposal observations disagree")
    available = row["previous"] is not None and row["current"] is not None
    same(row["tip_delta_available"], available, "tip comparison availability differs")
    tip_count = sum(tips["current_candidate_state"].values())
    same(row["tip_delta_path_count"], tip_count if available else None, "tip delta denominator differs")
    gate.require(available or tip_count == 0, "unavailable tip comparison claims changed paths")
    for key, counter in tips.items():
        name = "tip_delta_on_" + key.removesuffix("_state") + "_counts"
        same(row[name], _counts(counter, TIP_STATES) if available else None, "tip delta state counts differ")
    same(row["all_nonempty_tip_delta_paths_match_current_candidate"],
         tip_count > 0 and tips["current_candidate_state"]["matches_current_tip"] == tip_count,
         "tip preservation observation differs")
    current = row["current_proposed_path_count"]
    same(row["all_nonempty_current_proposed_paths_match_candidate"],
         current > 0 and row["current_proposal_on_current_candidate_counts"]["matches_proposal"] == current,
         "whole proposal preservation observation differs")
    gate.require(row["independent_review_required"] is True and row["supersession_authorized"] is False
                 and row["dependency_closed"] is False, "transition branch claims authority")


ROOT_FIELDS = ("main_commit", "candidate_commit", "main_tree_sha256", "candidate_tree_sha256",
               "main_tree_path_count", "candidate_tree_path_count")
SNAPSHOT_FIELDS = (*audit.ROSTER_FIELDS, "fork_commit", "fork_tree_sha256", "head_tree_sha256",
                   "fork_is_declared_base", "head_is_ancestor_of_main",
                   "head_is_ancestor_of_candidate", "fork_path_count", "head_path_count")
TRANSITION_FIELDS = (
    "issue", "repository", "candidate_pr", "object_format", "previous_roster_sha256",
    "current_roster_sha256", "previous_scope_note", "current_scope_note", "previous", "current",
    "main_relation", "candidate_relation", "previous_branch_count", "current_branch_count",
    "distinct_branch_count", "roster_state_counts", "retained_head_relation_counts",
    "newly_listed_pr_numbers", "no_longer_listed_pr_numbers",
    "rewound_or_diverged_head_pr_numbers", "forward_head_pr_numbers",
    "nonempty_tip_delta_matching_candidate_pr_numbers", "relevant_source_reference_count",
    "expanded_changed_source_reference_count", "unchanged_observation_reference_count",
    "branches", "independent_review_required", "closed_requirement_count",
    "closed_dependency_count", *FLAGS, "limitations",
)


def _scope_header(p, observed):
    gate.fields(p, TRANSITION_FIELDS)
    same(p["limitations"], list(LIMITATIONS), "retained transition limitations differ")
    fmt = p["object_format"]
    same(fmt, observed.object_format, "retained transition object format differs")
    for side in ("previous", "current"):
        roots = p[side]
        gate.fields(roots, ROOT_FIELDS)
        for key in ("main", "candidate"):
            observed.tree(roots[key + "_commit"], roots[key + "_tree_sha256"], roots[key + "_tree_path_count"])
        observed.ancestry.assertion(roots["main_commit"], roots["candidate_commit"], True)
        snapshots = []
        for row in p["branches"]:
            snapshot = row[side]
            if snapshot is None:
                continue
            gate.fields(snapshot, SNAPSHOT_FIELDS)
            same(snapshot["number"], row["number"], "retained branch snapshot number differs")
            for key in ("fork", "head"):
                observed.tree(snapshot[key + "_commit"], snapshot[key + "_tree_sha256"], snapshot[key + "_path_count"])
            same(snapshot["fork_is_declared_base"], snapshot["fork_commit"] == snapshot["base_commit"],
                 "retained snapshot fork equality differs")
            for key in ("head_is_ancestor_of_main", "head_is_ancestor_of_candidate"):
                gate.require(type(snapshot[key]) is bool, "invalid retained branch ancestry flag")
            gate.require(snapshot["head_commit"] != roots["main_commit"] or snapshot["head_is_ancestor_of_main"],
                         "retained snapshot identical main/head lacks ancestry")
            gate.require(snapshot["head_commit"] != roots["candidate_commit"] or snapshot["head_is_ancestor_of_candidate"],
                         "retained snapshot identical candidate/head lacks ancestry")
            gate.require(not snapshot["head_is_ancestor_of_main"] or snapshot["head_is_ancestor_of_candidate"],
                         "retained snapshot main ancestry inconsistent")
            observed.ancestry.merge_base(snapshot["base_commit"], snapshot["head_commit"], snapshot["fork_commit"])
            observed.ancestry.assertion(snapshot["head_commit"], roots["main_commit"], snapshot["head_is_ancestor_of_main"])
            observed.ancestry.assertion(snapshot["head_commit"], roots["candidate_commit"], snapshot["head_is_ancestor_of_candidate"])
            snapshots.append({key: snapshot[key] for key in audit.ROSTER_FIELDS})
        reconstructed = audit.normalize({
            "schema": audit.ROSTER, "issue": p["issue"], "repository": p["repository"],
            "candidate_pr": p["candidate_pr"], "object_format": fmt,
            "main_commit": roots["main_commit"], "candidate_commit": roots["candidate_commit"],
            "scope_note": p[side + "_scope_note"], "branches": snapshots,
        })
        same(audit.pin_roster(reconstructed), p[side + "_roster_sha256"],
             "retained transition roster commitment differs")
    for key in ("main", "candidate"):
        observed.ancestry.relation(p["previous"][key + "_commit"], p["current"][key + "_commit"], p[key + "_relation"])


def _observe_path_entries(row, p, observed):
    before, after = row["previous"], row["current"]
    expected = "newly_listed" if before is None else "no_longer_listed" if after is None else "retained"
    gate.require(before is not None or after is not None, "retained transition branch absent in both scopes")
    same(row["roster_state"], expected, "retained branch membership differs")
    if expected == "retained":
        metadata = [key for key in ("title", "draft", "base_ref", "base_commit", "head_commit")
                    if before[key] != after[key]]
        same(row["changed_roster_fields"], metadata, "retained changed roster fields differ")
        for key in ("base", "fork", "head"):
            observed.ancestry.relation(before[key + "_commit"], after[key + "_commit"], row[key + "_relation"])
    else:
        for key in ("changed_roster_fields", "base_relation", "fork_relation", "head_relation"):
            gate.require(row[key] is None, "unavailable branch comparison has relation")
    tip_paths = []
    for item in row["changed_paths"]:
        path = item["path"]
        for side in ("previous", "current"):
            roots, branch = p[side], row[side]
            for key in ("main", "candidate"):
                observed.entry(roots[key + "_commit"], path, item[side + "_" + key + "_entry"])
            proposal = item[side + "_proposal"]
            if proposal is not None:
                gate.require(branch is not None, "absent dependency claims proposed path")
                gate.fields(proposal, ("fork_entry", "proposed_entry"))
                observed.entry(branch["fork_commit"], path, proposal["fork_entry"])
                observed.entry(branch["head_commit"], path, proposal["proposed_entry"])
        tip = item["tip_delta"]
        if tip is not None:
            tip_paths.append(path)
            gate.require(before is not None and after is not None, "absent dependency claims tip change")
            observed.entry(before["head_commit"], path, tip["previous_tip_entry"])
            observed.entry(after["head_commit"], path, tip["current_tip_entry"])
            for side, branch, key in (("previous", before, "previous_tip_entry"), ("current", after, "current_tip_entry")):
                # A non-proposed path has equal fork and head entries.
                if item[side + "_proposal"] is None:
                    observed.entry(branch["fork_commit"], path, tip[key])
        elif before is not None and after is not None:
            a, z = item["previous_proposal"], item["current_proposal"]
            if a is not None or z is not None:
                entry = a["proposed_entry"] if a is not None else z["proposed_entry"]
                for branch, proposal in ((before, a), (after, z)):
                    observed.entry(branch["head_commit"], path, entry)
                    if proposal is None:
                        observed.entry(branch["fork_commit"], path, entry)
    if before is not None and after is not None:
        observed.delta(before["head_commit"], after["head_commit"], tip_paths)


def validate_compact(value, pin, *, observed=None):
    """Validate retained internal denominators without asserting native reproduction."""
    p = gate.open_envelope(value, SCHEMA, pin)
    rows = p["branches"]
    gate.require(isinstance(rows, list) and 0 < len(rows) <= 2 * audit.MAX_BRANCHES,
                 "invalid retained transition branch roster")
    numbers = [audit._number(row["number"]) for row in rows]
    same(numbers, sorted(set(numbers)), "retained transition branch order differs")
    local = observed is None
    if local:
        observed = audit.RetainedEntries(p["object_format"], maximum=8 * audit.MAX_REFERENCES)
    _scope_header(p, observed)
    for row in rows:
        _validate_compact_branch(row)
        _observe_path_entries(row, p, observed)
    states = Counter(row["roster_state"] for row in rows)
    retained = [row for row in rows if row["roster_state"] == "retained"]
    same(p["roster_state_counts"], _counts(states, ROSTER_STATES), "transition roster states differ")
    same(p["retained_head_relation_counts"],
         _counts(Counter(row["head_relation"] for row in retained), RELATIONS),
         "transition retained head states differ")
    same(p["previous_branch_count"], sum(row["previous"] is not None for row in rows),
         "previous transition branch denominator differs")
    same(p["current_branch_count"], sum(row["current"] is not None for row in rows),
         "current transition branch denominator differs")
    same(p["distinct_branch_count"], len(rows), "transition branch denominator differs")
    for field, selected in (
        ("newly_listed_pr_numbers", [row["number"] for row in rows if row["roster_state"] == "newly_listed"]),
        ("no_longer_listed_pr_numbers", [row["number"] for row in rows if row["roster_state"] == "no_longer_listed"]),
        ("forward_head_pr_numbers", [row["number"] for row in retained if row["head_relation"] == "forward"]),
        ("rewound_or_diverged_head_pr_numbers", [row["number"] for row in retained
                                                  if row["head_relation"] in ("rewound", "diverged")]),
        ("nonempty_tip_delta_matching_candidate_pr_numbers", [row["number"] for row in retained
             if row["all_nonempty_tip_delta_paths_match_current_candidate"]]),
    ):
        same(p[field], selected, "retained transition branch selection differs")
    for key, field in (("relevant_source_reference_count", "relevant_path_count"),
                       ("expanded_changed_source_reference_count", "expanded_changed_path_count"),
                       ("unchanged_observation_reference_count", "unchanged_observation_path_count")):
        same(p[key], sum(row[field] for row in rows), "transition source denominator differs")
    gate.require(p["relevant_source_reference_count"] <= audit.MAX_REFERENCES,
                 "retained transition source reference limit exceeded")
    gate.require(all(p[key] is False for key in FLAGS) and p["independent_review_required"] is True
                 and type(p["closed_dependency_count"]) is int and p["closed_dependency_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "retained transition claims authority")
    if local:
        observed.finish()
    return p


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
