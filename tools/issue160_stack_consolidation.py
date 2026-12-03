"""Read-only exact source accounting for promoting a frozen integration stack.

The ordinary cross-PR native acceptance verifier intentionally accepts
main-target candidates only. This separate preparation tool accounts for
the intermediate stacked PR boundaries, original and proposed main base,
proposed head and exact merge checkout. No provider or CI authenticity,
semantic preservation, branch closure or promotion is established.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

SPEC = "issue160-stack-consolidation-spec/1"
PLAN = "issue160-stack-consolidation-plan/1"
REPORT = "issue160-stack-consolidation/1"
MAX_STACK = 16
MAX_TREE_REFERENCES = 1_000_000
MAX_DELTA_REFERENCES = 160_000
MAX_PLAN_BYTES = 64 * 1024
KINDS = ("added", "removed", "changed")
NET_STATES = ("stack_net_change", "stack_changed_then_returned", "outside_stack_delta")
CHECKOUT_STATES = ("matches_frozen_stack_tip", "matches_current_main_only",
                   "matches_original_main_only", "different_from_all_three")
FLAGS = (
    "provider_metadata_authenticated", "stack_prs_independently_reviewed",
    "all_stack_changes_semantically_preserved", "main_changes_semantically_preserved",
    "merge_resolution_approved", "full_integration_ci_verified",
    "historical_ci_transferred", "historical_review_transferred",
    "main_target_candidate_promoted", "supersession_authorized",
    "requirements_closed", "merge_authorized", "deployment_authorized",
    "clinical_qualification_established",
)
LIMITATIONS = (
    "Stack PR numbers and ref labels are independently retained operator declarations, not authenticated provider data.",
    "All declared base and head commits and the proposed main-target merge checkout are read from exact local Git objects.",
    "Each intermediate stack delta, main drift, extra head delta and checkout delta is retained separately.",
    "A path changed and returned to its original exact entry remains a historical review subject.",
    "Exact Git entries, ancestry and equal complete trees do not establish semantic preservation or test equivalence.",
    "A proposed merge checkout is not proof of actual provider execution or receipt custody.",
    "The proposed main-target candidate requires fresh native source, CI and provider evidence.",
    "No review, requirement, merge, deployment, promotion or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _number(value):
    return audit._number(value)


def _ref(value):
    gate.require(isinstance(value, str) and 0 < len(value) <= 256
                 and value == value.strip()
                 and not any(ord(ch) < 33 or ord(ch) > 126 for ch in value),
                 "bounded exact branch label required")
    # These are labels, never passed to Git as revision expressions.
    gate.require(not value.startswith(("-", "/")) and not value.endswith(("/", "."))
                 and ".." not in value and "@{" not in value
                 and not any(ch in value for ch in "~^:?*[\\"),
                 "unsafe branch label")
    return value


def _oid(value):
    return gate._oid(value, "sha1")


def normalize(spec):
    gate.fields(spec, ("schema", "repository", "issue", "stack", "target"))
    same(spec["schema"], SPEC, "unsupported stack consolidation spec")
    same(spec["repository"], audit.REPOSITORY, "wrong repository")
    gate.require(type(spec["issue"]) is int and spec["issue"] == 160, "wrong issue")
    rows = spec["stack"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_STACK, "bounded ordered stack required")
    numbers, refs = set(), set()
    normalized = []
    previous = None
    for row in rows:
        gate.fields(row, ("pr_number", "base_pr_number", "base_ref", "head_ref", "base_sha", "head_sha"))
        n = _number(row["pr_number"])
        base_ref, head_ref = _ref(row["base_ref"]), _ref(row["head_ref"])
        base, head = _oid(row["base_sha"]), _oid(row["head_sha"])
        gate.require(n not in numbers and head_ref not in refs and head_ref != "main"
                     and base != head, "duplicate or empty stack boundary")
        if previous is None:
            gate.require(row["base_pr_number"] is None and base_ref == "main",
                         "first stack boundary must target main")
        else:
            same(row["base_pr_number"], previous["pr_number"], "stack base PR differs")
            same(base_ref, previous["head_ref"], "stack base branch differs")
            same(base, previous["head_sha"], "stack base commit differs")
        current = {"pr_number": n, "base_pr_number": row["base_pr_number"], "base_ref": base_ref,
                   "head_ref": head_ref, "base_sha": base, "head_sha": head}
        normalized.append(current)
        numbers.add(n)
        refs.add(head_ref)
        previous = current
    target = spec["target"]
    gate.fields(target, ("pr_number", "base_ref", "head_ref", "base_sha", "head_sha",
                         "checkout_sha", "checkout_tree_sha"))
    n = _number(target["pr_number"])
    base_ref, head_ref = _ref(target["base_ref"]), _ref(target["head_ref"])
    base, head, checkout, tree = (_oid(target[key]) for key in
                                  ("base_sha", "head_sha", "checkout_sha", "checkout_tree_sha"))
    gate.require(n not in numbers and base_ref == "main" and head_ref not in refs
                 and head_ref != "main" and len({base, head, checkout}) == 3,
                 "distinct new main-target candidate required")
    value = {"schema": SPEC, "repository": audit.REPOSITORY, "issue": 160,
             "stack": normalized, "target": {"pr_number": n, "base_ref": base_ref,
                 "head_ref": head_ref, "base_sha": base, "head_sha": head,
                 "checkout_sha": checkout, "checkout_tree_sha": tree}}
    gate.require(len(gate.canonical(value)) <= MAX_PLAN_BYTES, "stack specification exceeds limit")
    return value


def freeze(spec):
    normalized = normalize(spec)
    return gate.seal(PLAN, {"spec": normalized, "spec_sha256": gate.digest(normalized),
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("spec", "spec_sha256", "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["spec"]), "stack consolidation plan differs")
    return p["spec"]


def _tree(git, commit, cache, budget):
    if commit not in cache:
        entries = git.tree(commit)
        budget[0] += len(entries)
        gate.require(budget[0] <= MAX_TREE_REFERENCES, "aggregate stack tree budget exceeded")
        cache[commit] = entries
    return cache[commit]


def _transition(before, after):
    paths = sorted(set(before) | set(after))
    gate.require(len(paths) <= gate.MAX_PATHS, "stack transition path union exceeds limit")
    result = {}
    counts = Counter()
    for path in paths:
        a, b = before.get(path), after.get(path)
        if a == b:
            continue
        kind = "added" if a is None else "removed" if b is None else "changed"
        counts[kind] += 1
        result[path] = {"kind": kind, "before_entry": a, "after_entry": b}
    return result, {"union_path_count": len(paths), "unchanged_path_count": len(paths)-len(result),
                    "changed_path_count": len(result),
                    "change_kind_counts": {kind: counts[kind] for kind in KINDS}}


def _transition_id(plan_pin, kind, number, before, after):
    return gate.digest({"plan_sha256": plan_pin, "transition_kind": kind,
                        "stack_pr_number": number, "before_commit": before, "after_commit": after})


def _add_transition(plan_pin, kind, number, before, after, cache, changes, transitions, budget):
    delta, summary = _transition(cache[before], cache[after])
    budget[0] += len(delta)
    gate.require(budget[0] <= MAX_DELTA_REFERENCES, "aggregate stack delta reference budget exceeded")
    ident = _transition_id(plan_pin, kind, number, before, after)
    for path, row in delta.items():
        changes[path].append({"transition_id": ident, "transition_kind": kind, "stack_pr_number": number, **row})
    transitions.append({"transition_id": ident, "transition_kind": kind, "stack_pr_number": number,
                        "before_commit": before, "after_commit": after,
                        "before_complete_tree_sha256": gate._tree_digest(cache[before]),
                        "after_complete_tree_sha256": gate._tree_digest(cache[after]), **summary})


def _checkout_state(a, tip, main, observed):
    if observed == tip:
        return "matches_frozen_stack_tip"
    if observed == main:
        return "matches_current_main_only"
    if observed == a:
        return "matches_original_main_only"
    return "different_from_all_three"


def _path_rows(changes, original, tip, main, head, checkout):
    result = []
    counts, checkout_counts = Counter(), Counter()
    for path, refs in sorted(changes.items()):
        a, t, m, h, c = (tree.get(path) for tree in (original, tip, main, head, checkout))
        stack_refs = [row for row in refs if row["transition_kind"] == "stack_boundary"]
        net = "stack_net_change" if a != t else "stack_changed_then_returned" if stack_refs else "outside_stack_delta"
        gate.require(a == t or bool(stack_refs), "net stack change missing from boundary history")
        state = _checkout_state(a, t, m, c)
        counts[net] += 1
        checkout_counts[state] += 1
        result.append({
            "path": path, "original_main_entry": a, "frozen_stack_tip_entry": t,
            "current_main_entry": m, "proposed_head_entry": h, "proposed_checkout_entry": c,
            "stack_net_state": net, "checkout_comparison_state": state,
            "stack_boundary_reference_count": len(stack_refs), "transition_reference_count": len(refs),
            "transition_references": refs,
            "main_changed_since_original_base": a != m,
            "proposed_head_differs_from_stack_tip": h != t,
            "proposed_checkout_differs_from_head": c != h,
            "main_and_stack_changed_to_distinct_entries": a != t and a != m and t != m,
            "stack_net_change_not_exactly_present_in_checkout": a != t and c != t,
            "current_main_change_not_exactly_present_in_checkout": a != m and c != m,
            "independent_review_required": True, "semantic_preservation_established": False,
        })
    return result, counts, checkout_counts


def _summary(rows):
    return {
        "unique_navigation_path_count": len(rows),
        "unique_stack_changed_path_count": sum(row["stack_boundary_reference_count"] > 0 for row in rows),
        "stack_net_changed_path_count": sum(row["stack_net_state"] == "stack_net_change" for row in rows),
        "stack_changed_then_returned_path_count": sum(row["stack_net_state"] == "stack_changed_then_returned" for row in rows),
        "stack_net_change_not_exactly_present_in_checkout_count": sum(
            row["stack_net_change_not_exactly_present_in_checkout"] for row in rows),
        "main_change_not_exactly_present_in_checkout_count": sum(
            row["current_main_change_not_exactly_present_in_checkout"] for row in rows),
        "main_and_stack_changed_to_distinct_entries_count": sum(
            row["main_and_stack_changed_to_distinct_entries"] for row in rows),
        "paths_changed_only_outside_stack": sum(row["stack_net_state"] == "outside_stack_delta" for row in rows),
        "extra_head_changed_path_count": sum(row["proposed_head_differs_from_stack_tip"] for row in rows),
        "checkout_changed_path_count": sum(row["proposed_checkout_differs_from_head"] for row in rows),
    }


def capture(repository, plan, plan_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private stack consolidation authorization required")
    spec = check_plan(plan, plan_pin)
    stack, target = spec["stack"], spec["target"]
    original, tip = stack[0]["base_sha"], stack[-1]["head_sha"]
    main, head, checkout = target["base_sha"], target["head_sha"], target["checkout_sha"]
    git = gate.Git(repository)
    gate.require(git.object_format == "sha1", "GitHub source stack requires SHA-1")
    for row in stack:
        gate.require(git.ancestor(row["base_sha"], row["head_sha"]), "stack boundary is not forward ancestry")
    gate.require(git.ancestor(original, main), "proposed main base rewound or diverged from frozen main")
    gate.require(git.ancestor(tip, head), "proposed candidate head does not contain frozen stack tip")
    local = independent.local_merge_identity(repository, target)
    same(local["parents"], [main, head], "proposed checkout parents differ")
    cache, tree_budget = {}, [0]
    for commit in (original, *(row["head_sha"] for row in stack), main, head, checkout):
        _tree(git, commit, cache, tree_budget)
    changes, transitions, delta_budget = defaultdict(list), [], [0]
    for row in stack:
        _add_transition(plan_pin, "stack_boundary", row["pr_number"], row["base_sha"], row["head_sha"],
                        cache, changes, transitions, delta_budget)
    for kind, a, b in (("main_drift", original, main), ("extra_head", tip, head), ("merge_checkout", head, checkout)):
        _add_transition(plan_pin, kind, None, a, b, cache, changes, transitions, delta_budget)
    gate.require(len(changes) <= gate.MAX_PATHS, "unique stack navigation path budget exceeded")
    rows, counts, checkout_counts = _path_rows(changes, cache[original], cache[tip], cache[main], cache[head], cache[checkout])
    summary = _summary(rows)
    same(sum(row["transition_reference_count"] for row in rows), delta_budget[0], "stack delta denominator differs")
    same(sum(row["changed_path_count"] for row in transitions), delta_budget[0], "transition delta denominator differs")
    same(sum(row["stack_boundary_reference_count"] for row in rows),
         sum(row["changed_path_count"] for row in transitions if row["transition_kind"] == "stack_boundary"),
         "stack reference denominator differs")
    same(sum(counts.values()), len(rows), "stack net state denominator differs")
    same(sum(checkout_counts.values()), len(rows), "checkout state denominator differs")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "spec_sha256": gate.digest(spec), "repository": audit.REPOSITORY, "issue": 160,
        "stack": stack, "target": target, "original_main_commit": original, "frozen_stack_tip_commit": tip,
        "proposed_checkout_identity": local, "stack_boundary_count": len(stack),
        "main_base_unchanged": original == main, "proposed_head_equals_stack_tip": tip == head,
        "proposed_head_tree_equals_stack_tip": cache[head] == cache[tip],
        "proposed_checkout_tree_equals_stack_tip": cache[checkout] == cache[tip],
        "original_main_complete_tree_sha256": gate._tree_digest(cache[original]),
        "frozen_stack_tip_complete_tree_sha256": gate._tree_digest(cache[tip]),
        "current_main_complete_tree_sha256": gate._tree_digest(cache[main]),
        "proposed_head_complete_tree_sha256": gate._tree_digest(cache[head]),
        "proposed_checkout_complete_tree_sha256": gate._tree_digest(cache[checkout]),
        "unique_commit_tree_count": len(cache), "aggregate_tree_entry_reference_count": tree_budget[0],
        "transition_count": len(transitions), "transition_reference_count": delta_budget[0],
        "transitions": transitions, "paths": rows, **summary,
        "stack_net_state_counts": {state: counts[state] for state in NET_STATES},
        "checkout_comparison_state_counts": {state: checkout_counts[state] for state in CHECKOUT_STATES},
        "exact_local_git_observations_reproduced": True, "fresh_main_target_native_evidence_required": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) < gate.MAX_DOC_BYTES, "stack consolidation report exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private stack consolidation authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "stack consolidation does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("spec", "repository", "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private stack consolidation authorization required")
        protected = [x for x in (args.spec, args.repository, args.plan, args.report) if x is not None]
        target = bundle._target(args.output, *protected)
        if args.action == "freeze":
            gate.require(args.spec and all(x is None for x in
                         (args.repository, args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only the independently retained stack specification")
            result = freeze(gate.read_json(args.spec))
        else:
            gate.require(args.spec is None and args.repository and args.plan and args.plan_sha256,
                         "capture and verify require exact plan and local repository")
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verify requires independent report pin")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("stack consolidation refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
