"""Explicit cross-PR handoff for a frozen combined integration successor.

This adapter complements, rather than weakens, the same-PR continuity
contract. Two independently pinned CI plans name exact PR/run/attempt
identities; the successor must preserve ancestry of both head and main.
Synthetic merge commits are independently checked, not assumed to be
ancestors of each other. No historical success is transferred.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_candidate_continuity as continuity
from . import issue160_ci_evidence as ci
from . import issue160_combined_candidate_evidence as combined
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-candidate-successor-plan/1"
SOURCE = "issue160-candidate-successor-source/1"
REPORT = "issue160-candidate-successor-observation/1"
MAX_CHANGED_PATHS = 30_000
MAX_TREE_REFERENCES = 6 * gate.MAX_PATHS
MAX_TREE_CANONICAL_BYTES = 192 * 1024 * 1024
ROLES = ("previous_base", "previous_head", "previous_checkout",
         "successor_base", "successor_head", "successor_checkout")
SIDES = ("base", "head", "checkout")
DELTA_KINDS = ("unchanged", "added", "removed", "changed")
FLAGS = tuple(sorted(set(continuity.FLAGS) | {
    "successor_review_completed", "successor_ci_independently_reproduced",
    "provider_pr_transition_authenticated", "dependency_supersession_authorized",
    "merge_authorized", "all_previous_behavior_preserved",
}))
LIMITATIONS = (
    "The two exact CI plans must be independently retained and designate distinct PRs and workflow runs in one repository.",
    "Native Git objects establish parent order, exact trees and head/base ancestry, not provider authenticity or semantic preservation.",
    "The synthetic merge commits are separately checked; their ancestry is not a requirement for a successor PR.",
    "Changed source entries and head/checkout differences remain visible; even identical bytes cannot prove equivalent behavior.",
    "Each supplied combined assessment is checked against its own exact PR/run/attempt identity and local checkout.",
    "Absent assessments remain unavailable; older green jobs, archives and approvals are never credited to the successor.",
    "Underlying CI exports, native archives, source assessments and governance decisions still require independent review.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _plans(previous, previous_pin, successor, successor_pin):
    same(ci.pin_plan(previous), gate._digest(previous_pin), "previous independent CI plan pin differs")
    same(ci.pin_plan(successor), gate._digest(successor_pin), "successor independent CI plan pin differs")
    old, new = previous["identity"], successor["identity"]
    same(old["repository_id"], new["repository_id"], "successor repository ID differs")
    same(old["repository"].casefold(), new["repository"].casefold(), "successor repository differs")
    same(previous["workflow_id"], successor["workflow_id"], "successor workflow differs")
    gate.require(old["pr_number"] != new["pr_number"], "explicit distinct successor PR required")
    gate.require(old["run_id"] != new["run_id"], "distinct workflow run required for successor PR")
    return old, new


def freeze(previous, previous_pin, successor, successor_pin, *, authorized=False):
    """Freeze the operator's designation; no Git/provider reads or approval."""
    gate.require(authorized is True, "explicit private successor handoff authorization required")
    old, new = _plans(previous, previous_pin, successor, successor_pin)
    return gate.seal(PLAN, {
        "previous_ci_plan_sha256": previous_pin, "successor_ci_plan_sha256": successor_pin,
        "previous_identity": dict(old), "successor_identity": dict(new),
        "workflow_id": previous["workflow_id"], "private_custody_required": True,
        "successor_designation_observed": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


def _preflight(plan, plan_pin, previous, previous_pin, successor, successor_pin):
    p = gate.open_envelope(plan, PLAN, plan_pin)
    expected = freeze(previous, previous_pin, successor, successor_pin, authorized=True)
    same(plan, expected, "successor handoff plan does not reproduce")
    return p


def _native(repository, p):
    old, new = p["previous_identity"], p["successor_identity"]
    git = gate.Git(repository)
    gate.require(git.object_format == "sha1", "exact Git SHA-1 successor objects required")
    for identity in (old, new):
        for field in ("base_sha", "head_sha", "checkout_sha"):
            git.commit(identity[field])
        independent.local_merge_identity(repository, identity)
    for field in ("base_sha", "head_sha"):
        gate.require(git.ancestor(old[field], new[field]), "successor " + field + " is not forward")
    commits = {role: identity[side + "_sha"]
               for prefix, identity in (("previous", old), ("successor", new))
               for side in SIDES for role in (prefix + "_" + side,)}
    trees, cache, count, size = {}, {}, 0, 0
    for role, commit in commits.items():
        if commit not in cache:
            tree = git.tree(commit)
            count += len(tree)
            size += len(gate.canonical(tree))
            gate.require(count <= MAX_TREE_REFERENCES and size <= MAX_TREE_CANONICAL_BYTES,
                         "successor tree observation budget exceeded")
            cache[commit] = tree
        trees[role] = cache[commit]
    summaries = {role: {
        "commit": commits[role], "complete_tree_sha256": gate._tree_digest(trees[role]),
        "path_count": len(trees[role]),
    } for role in ROLES}
    return git, trees, summaries


def _kind(before, after):
    return ("unchanged" if before == after else "added" if before is None else
            "removed" if after is None else "changed")


def _source_rows(trees):
    # Include every temporal change and every head/checkout difference,
    # even if the same merge-only discrepancy appears at both endpoints.
    # This is exact flat-entry accounting, not rename or merge inference.
    paths = sorted(set().union(*(set(tree) for tree in trees.values())))
    rows = []
    counts = {side: dict.fromkeys(DELTA_KINDS, 0) for side in SIDES}
    classifications = Counter()
    for path in paths:
        entries = {role: trees[role].get(path) for role in ROLES}
        delta = {side: _kind(entries["previous_" + side], entries["successor_" + side])
                 for side in SIDES}
        for side in SIDES:
            counts[side][delta[side]] += 1
        old_diff = entries["previous_head"] != entries["previous_checkout"]
        new_diff = entries["successor_head"] != entries["successor_checkout"]
        changed = [side for side in SIDES if delta[side] != "unchanged"]
        if not changed and not old_diff and not new_diff:
            continue
        category = "+".join(changed) if changed else "head_checkout_difference_only"
        classifications[category] += 1
        gate.require(len(rows) < MAX_CHANGED_PATHS, "successor changed source path budget exceeded")
        rows.append({
            "path": path, "entries": entries, "delta_kinds": delta,
            "changed_scopes": changed, "classification": category,
            "previous_head_checkout_differ": old_diff,
            "successor_head_checkout_differ": new_diff,
            "checkout_change_without_head_or_base_change": changed == ["checkout"],
            "source_review_required": True,
        })
    for side in SIDES:
        gate.require(sum(counts[side].values()) == len(paths), "successor path accounting differs")
        gate.require(counts[side]["added"] - counts[side]["removed"] ==
                     len(trees["successor_" + side]) - len(trees["previous_" + side]),
                     "successor tree path denominator differs")
    return rows, counts, dict(sorted(classifications.items())), len(paths)


def capture_source(repository, plan, plan_pin, previous, previous_pin, successor, successor_pin,
                   *, authorized=False):
    gate.require(authorized is True, "explicit private successor source authorization required")
    p = _preflight(plan, plan_pin, previous, previous_pin, successor, successor_pin)
    git, trees, summaries = _native(repository, p)
    rows, counts, categories, total = _source_rows(trees)
    old, new = p["previous_identity"], p["successor_identity"]
    result = gate.seal(SOURCE, {
        "handoff_plan_sha256": plan_pin,
        "previous_identity": old, "successor_identity": new,
        "trees": summaries, "head_relation": continuity._relation(git, old["head_sha"], new["head_sha"]),
        "base_relation": continuity._relation(git, old["base_sha"], new["base_sha"]),
        "checkout_relation": continuity._relation(git, old["checkout_sha"], new["checkout_sha"]),
        "same_checkout_tree": trees["previous_checkout"] == trees["successor_checkout"],
        "previous_head_tree_equals_checkout": trees["previous_head"] == trees["previous_checkout"],
        "successor_head_tree_equals_checkout": trees["successor_head"] == trees["successor_checkout"],
        "union_path_count": total, "review_path_count": len(rows),
        "omitted_unchanged_path_count": total - len(rows),
        "delta_counts_by_scope": counts, "review_path_classification_counts": categories,
        "checkout_only_change_paths": [row["path"] for row in rows
                                       if row["checkout_change_without_head_or_base_change"]],
        "previous_head_checkout_difference_paths": [row["path"] for row in rows
                                                    if row["previous_head_checkout_differ"]],
        "successor_head_checkout_difference_paths": [row["path"] for row in rows
                                                     if row["successor_head_checkout_differ"]],
        "paths": rows, "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "successor source receipt exceeds budget")
    return result


def verify_source(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private successor source authorization required")
    gate.open_envelope(value, SOURCE, pin)
    actual = capture_source(*inputs, authorized=True)
    same(value, actual, "successor source receipt does not reproduce")
    return actual


def _assessment(repository, report, pin, expected):
    gate.require((report is None) == (pin is None), "assessment and independent pin must be supplied together")
    if report is None:
        return None
    # Check the retained identity before invoking the native continuity
    # snapshot, which also verifies its complete checkout binding.
    payload = gate.open_envelope(report, combined.REPORT, pin)
    same(ci._identity_fields(payload["identity"]), expected, "assessment does not belong to frozen PR attempt")
    return continuity._snapshot(repository, report, pin)


def _observation_delta(old, new):
    if old is None or new is None:
        return None
    return {
        "blocker_delta": continuity._delta(old["blockers"], new["blockers"]),
        "missing_source_anchor_delta": continuity._delta(old["source"]["missing_anchors"],
                                                         new["source"]["missing_anchors"]),
        "unanchored_requirement_delta": continuity._delta(old["source"]["unanchored_requirements"],
                                                           new["source"]["unanchored_requirements"]),
        "dependency_review_delta": continuity._delta(old["source"]["dependencies_requiring_review"],
                                                      new["source"]["dependencies_requiring_review"]),
        "job_changes": continuity._changes(old["jobs"], new["jobs"]),
        "citation_step_changes": continuity._changes(old["citation_steps"], new["citation_steps"]),
        "payload_step_changes": continuity._changes(old["payload_steps"], new["payload_steps"]),
        "archive_report_changes": continuity._changes(old["archive_report_pins"], new["archive_report_pins"]),
        "same_core_release": old["core_release_id"] == new["core_release_id"],
        "same_signing_release": old["signing_release_id"] == new["signing_release_id"],
    }


def observe(repository, plan, plan_pin, previous, previous_pin, successor, successor_pin,
            source, source_pin, old_report=None, old_pin=None, new_report=None, new_pin=None,
            *, authorized=False):
    gate.require(authorized is True, "explicit private successor observation authorization required")
    p = _preflight(plan, plan_pin, previous, previous_pin, successor, successor_pin)
    # Scope mistakes must fail before the full native tree replay.
    for value, pin, field in ((old_report, old_pin, "previous_identity"),
                              (new_report, new_pin, "successor_identity")):
        gate.require((value is None) == (pin is None), "assessment and independent pin must be supplied together")
        if value is not None:
            payload = gate.open_envelope(value, combined.REPORT, pin)
            same(ci._identity_fields(payload["identity"]), p[field],
                 "assessment does not belong to frozen PR attempt")
    verified = verify_source(source, source_pin, repository, plan, plan_pin, previous,
                             previous_pin, successor, successor_pin, authorized=True)
    old = _assessment(repository, old_report, old_pin, p["previous_identity"])
    new = _assessment(repository, new_report, new_pin, p["successor_identity"])
    s = verified["payload"]
    for row, role in ((old, "previous_checkout"), (new, "successor_checkout")):
        if row is not None:
            same(row["checkout_binding"]["checkout_complete_tree_sha256"],
                 s["trees"][role]["complete_tree_sha256"], "assessment/source checkout differs")
    blockers = (None if new is None else new["blockers"])
    result = gate.seal(REPORT, {
        "handoff_plan_sha256": plan_pin, "source_receipt_sha256": source_pin,
        "previous_identity": p["previous_identity"], "successor_identity": p["successor_identity"],
        "previous_assessment_sha256": old_pin, "successor_assessment_sha256": new_pin,
        "previous_assessment": old, "successor_assessment": new,
        "source_review_path_count": s["review_path_count"],
        "same_checkout_tree": s["same_checkout_tree"],
        "observed_transition": _observation_delta(old, new),
        "successor_assessment_state": ("not_supplied" if new is None else
                                       "observed_complete" if new["observed_complete"] else "observed_incomplete"),
        "successor_observed_blockers": blockers,
        "successor_observation_complete": bool(new is not None and new["observed_complete"]),
        "fresh_successor_evidence_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "successor observation exceeds budget")
    return result


def verify_observation(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private successor observation authorization required")
    gate.open_envelope(value, REPORT, pin)
    actual = observe(*inputs, authorized=True)
    same(value, actual, "successor observation does not reproduce")
    return actual


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    for action in ("freeze", "source", "verify-source", "observe", "verify-observation"):
        command = commands.add_parser(action)
        for key in ("previous-ci-plan", "previous-ci-plan-sha256", "successor-ci-plan",
                    "successor-ci-plan-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
        if action != "freeze":
            for key in ("repository", "handoff-plan", "handoff-plan-sha256"):
                command.add_argument("--" + key, required=True)
        if action in ("verify-source", "observe", "verify-observation"):
            for key in ("source", "source-sha256"):
                command.add_argument("--" + key, required=True)
        if action in ("observe", "verify-observation"):
            for key in ("previous-assessment", "previous-assessment-sha256",
                        "successor-assessment", "successor-assessment-sha256"):
                command.add_argument("--" + key)
        if action == "verify-observation":
            command.add_argument("--observation", required=True)
            command.add_argument("--observation-sha256", required=True)
    return p


def _optional(path, pin):
    gate.require((path is None) == (pin is None), "optional assessment and pin must be supplied together")
    return (None, None) if path is None else (gate.read_json(path), pin)


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        plans = (gate.read_json(a.previous_ci_plan), a.previous_ci_plan_sha256,
                 gate.read_json(a.successor_ci_plan), a.successor_ci_plan_sha256)
        auth = a.confirm_private_custody
        if a.action == "freeze":
            value = freeze(*plans, authorized=auth)
            target = a.output
        else:
            target = bundle._target(a.output, a.repository)
            inputs = (a.repository, gate.read_json(a.handoff_plan), a.handoff_plan_sha256, *plans)
            if a.action == "source":
                value = capture_source(*inputs, authorized=auth)
            elif a.action == "verify-source":
                value = verify_source(gate.read_json(a.source), a.source_sha256, *inputs, authorized=auth)
            else:
                inputs = (*inputs, gate.read_json(a.source), a.source_sha256,
                          *_optional(a.previous_assessment, a.previous_assessment_sha256),
                          *_optional(a.successor_assessment, a.successor_assessment_sha256))
                value = (observe(*inputs, authorized=auth) if a.action == "observe" else
                         verify_observation(gate.read_json(a.observation), a.observation_sha256, *inputs,
                                            authorized=auth))
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private successor handoff unavailable; no merge or CI authority established.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
