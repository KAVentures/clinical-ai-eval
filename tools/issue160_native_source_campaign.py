"""Run a frozen two-candidate native source audit and stack consolidation.

This operator utility deliberately uses the existing canonical native
Git audit instead of interpreting provider ancestry metadata. It emits
a small source-free summary for engineering review; the complete
native reports are reproduced in memory, not exported to CI logs.
No checkout, remote fetch, candidate import, merge or approval occurs.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_stack_consolidation as stack

SPEC = "issue160-native-source-campaign-spec/1"
PLAN = "issue160-native-source-campaign-plan/1"
REPORT = "issue160-native-source-campaign/1"
FLAGS = tuple(sorted(set(audit.FLAGS) | set(stack.FLAGS) | {
    "live_provider_scope_authenticated", "clinical_qualification_established",
    "independent_semantic_review_completed", "all_original_prs_resolved",
    "original_ci_artifacts_verified", "candidate_code_executed",
}))
LIMITATIONS = (
    "Frozen scope labels and historical PR identities are operator declarations, not live provider authentication.",
    "Exact native merge parent and tree associations and every declared dependency audit independently reproduce.",
    "The source-only summary does not copy file paths, source bytes, PR titles or original audit rows.",
    "Shared references are compared only for identical frozen branch boundaries and exact fork/proposal entries.",
    "Full native source audits and stack reports can be independently regenerated from the original frozen plans and Git objects.",
    "Exact source equality or forward ancestry is not semantic preservation, test success or approval to supersede.",
    "No review, requirement, merge, release, deployment or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _target(row):
    gate.fields(row, ("pr_number", "base_ref", "head_ref", "base_sha", "head_sha",
                      "checkout_sha", "checkout_tree_sha"))
    n = audit._number(row["pr_number"])
    base_ref, head_ref = stack._ref(row["base_ref"]), stack._ref(row["head_ref"])
    base, head, checkout, tree = (gate._oid(row[k], "sha1") for k in
                                 ("base_sha", "head_sha", "checkout_sha", "checkout_tree_sha"))
    gate.require(base_ref == "main" and head_ref != "main" and len({base, head, checkout}) == 3,
                 "distinct main-target checkout required")
    return {"pr_number": n, "base_ref": base_ref, "head_ref": head_ref,
            "base_sha": base, "head_sha": head, "checkout_sha": checkout, "checkout_tree_sha": tree}


def normalize(value):
    gate.fields(value, ("schema", "repository", "issue", "candidates", "stack"))
    same(value["schema"], SPEC, "unsupported source campaign specification")
    same(value["repository"], audit.REPOSITORY, "wrong campaign repository")
    same(value["issue"], 160, "wrong campaign issue")
    gate.require(isinstance(value["candidates"], list) and len(value["candidates"]) == 2,
                 "exact old and new main-target candidates required")
    candidates = []
    for row in value["candidates"]:
        gate.fields(row, ("target", "roster"))
        t, roster = _target(row["target"]), audit.normalize(row["roster"])
        same(roster["object_format"], "sha1", "campaign requires SHA-1 repository")
        same(roster["candidate_pr"], t["pr_number"], "candidate roster PR differs")
        same(roster["main_commit"], t["base_sha"], "candidate roster main differs")
        same(roster["candidate_commit"], t["checkout_sha"], "candidate roster must target exact checkout")
        candidates.append({"target": t, "roster": roster})
    old, new = candidates
    a, b = old["target"], new["target"]
    gate.require(a["pr_number"] < b["pr_number"] and a["head_sha"] != b["head_sha"]
                 and a["checkout_sha"] != b["checkout_sha"], "distinct ordered candidate identities required")
    s = stack.normalize(value["stack"])
    same(s["target"], b, "stack target differs from newer candidate")
    first = s["stack"][0]
    for key in ("pr_number", "base_ref", "head_ref", "base_sha", "head_sha"):
        same(first[key], a[key], "stack first boundary differs from previous candidate")
    prior = {row["number"]: row for row in old["roster"]["branches"]}
    current = {row["number"]: row for row in new["roster"]["branches"]}
    gate.require(not set(prior) & {row["pr_number"] for row in s["stack"]}, "stack overlaps earlier dependency scope")
    # Every old dependency must retain the exact historical declaration.
    # This is not a refresh or a live provider roster.
    for n, row in prior.items():
        gate.require(n in current, "new campaign omits historical dependency")
        same(row, current[n], "historical dependency boundary or metadata differs")
    extra = {row["pr_number"]: row for row in s["stack"]}
    gate.require(set(current) == set(prior) | set(extra), "new campaign dependency roster differs from exact stack union")
    for n, row in extra.items():
        declared = current[n]
        same(declared["base_ref"], row["base_ref"], "stack dependency base ref differs")
        same(declared["base_commit"], row["base_sha"], "stack dependency base commit differs")
        same(declared["head_commit"], row["head_sha"], "stack dependency head commit differs")
    return {"schema": SPEC, "repository": audit.REPOSITORY, "issue": 160,
            "candidates": candidates, "stack": s}


def freeze(value, spec_pin):
    normalized = normalize(value)
    same(gate.digest(normalized), gate._digest(spec_pin), "independently retained campaign specification differs")
    return gate.seal(PLAN, {"spec": normalized, "spec_sha256": spec_pin,
                            "roster_sha256": [audit.pin_roster(row["roster"]) for row in normalized["candidates"]],
                            "stack_plan_sha256": stack.freeze(normalized["stack"])["sha256"],
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(p["spec"], p["spec_sha256"]), "native source campaign plan differs")
    return p


def _native(repository, candidate, roster_pin):
    t, roster = candidate["target"], candidate["roster"]
    git = gate.Git(repository)
    gate.require(git.object_format == "sha1", "campaign requires SHA-1 repository")
    gate.require(git._run("rev-parse", "--is-shallow-repository") == b"false\n",
                 "complete non-shallow local history required")
    merge = independent.local_merge_identity(repository, t)
    # Capture and independently replay canonical native evidence.
    observed = audit.capture(repository, roster, roster_pin)
    audit.verify(observed, observed["sha256"], repository, roster, roster_pin)
    p = observed["payload"]
    same(p["candidate_commit"], merge["commit"], "native audit checkout differs")
    tree = git.tree(t["checkout_sha"])
    same(gate._tree_digest(tree), p["candidate_tree_sha256"], "native audit checkout tree differs")
    head = git.tree(t["head_sha"])
    return observed, {"target": t, "merge_identity": merge,
                      "head_tree_equals_checkout_tree": head == tree,
                      "head_complete_tree_sha256": gate._tree_digest(head),
                      "checkout_complete_tree_sha256": p["candidate_tree_sha256"],
                      "native_audit_sha256": observed["sha256"], "source_roster_sha256": roster_pin,
                      "checkout_leaf_path_count": len(tree)}


def _summary(report, identity):
    p = report["payload"]
    counts = Counter()
    unique, nonmatching = set(), set()
    rows = []
    for branch in p["branches"]:
        counts.update(branch["candidate_counts"])
        for path in branch["paths"]:
            unique.add(path["path"])
            if path["candidate_state"] != "matches_proposal":
                nonmatching.add(path["path"])
        rows.append({"dependency_pr": branch["number"], "declared_base_commit": branch["base_commit"],
                     "head_commit": branch["head_commit"], "fork_commit": branch["fork_commit"],
                     "head_is_ancestor_of_main": branch["head_is_ancestor_of_main"],
                     "head_is_ancestor_of_candidate": branch["head_is_ancestor_of_candidate"],
                     "proposal_reference_count": branch["changed_path_count"],
                     "candidate_state_counts": branch["candidate_counts"],
                     "semantic_review_required": True})
    same(sum(counts.values()), p["source_reference_count"], "native summary reference denominator differs")
    return {**identity, "dependency_count": p["branch_count"],
            "proposal_reference_count": p["source_reference_count"],
            "unique_proposal_path_count": len(unique), "unique_nonmatching_path_count": len(nonmatching),
            "candidate_state_counts": {state: counts[state] for state in audit.STATES},
            "branch_summaries": rows, "native_audit_reproduced": True}


def _shared(old, new):
    a, b = old["payload"], new["payload"]
    new_branches = {row["number"]: row for row in b["branches"]}
    transitions = Counter()
    changed_entry = unchanged_entry = 0
    exact_to_nonexact = nonexact_to_exact = 0
    for branch in a["branches"]:
        current = new_branches[branch["number"]]
        for key in (*audit.ROSTER_FIELDS, "fork_commit"):
            same(branch[key], current[key], "shared native branch boundary differs")
        old_paths = {row["path"]: row for row in branch["paths"]}
        new_paths = {row["path"]: row for row in current["paths"]}
        same(sorted(old_paths), sorted(new_paths), "shared native proposal path roster differs")
        for path in sorted(old_paths):
            x, y = old_paths[path], new_paths[path]
            for key in ("fork_entry", "proposed_entry", "change_kind"):
                same(x[key], y[key], "shared native immutable proposal differs")
            before, after = x["candidate_state"], y["candidate_state"]
            transitions[(before, after)] += 1
            changed_entry += x["candidate_entry"] != y["candidate_entry"]
            unchanged_entry += x["candidate_entry"] == y["candidate_entry"]
            exact_to_nonexact += before == "matches_proposal" and after != "matches_proposal"
            nonexact_to_exact += before != "matches_proposal" and after == "matches_proposal"
    same(sum(transitions.values()), a["source_reference_count"], "shared proposal denominator differs")
    same(changed_entry + unchanged_entry, a["source_reference_count"], "shared entry denominator differs")
    return {"shared_reference_count": a["source_reference_count"],
            "new_dependency_reference_count": b["source_reference_count"] - a["source_reference_count"],
            "shared_candidate_entry_changed_count": changed_entry,
            "shared_candidate_entry_unchanged_count": unchanged_entry,
            "exact_to_nonexact_reference_count": exact_to_nonexact,
            "nonexact_to_exact_reference_count": nonexact_to_exact,
            "state_transitions": [{"previous": x, "current": y, "count": transitions[(x, y)]}
                                  for x in audit.STATES for y in audit.STATES],
            "historical_review_transferred": False}


def capture(repositories, plan, plan_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private source campaign authorization required")
    p = check_plan(plan, plan_pin)
    s = p["spec"]
    keys = [str(row["target"]["pr_number"]) for row in s["candidates"]]
    gate.fields(repositories, keys)
    observed = [_native(repositories[key], candidate, pin) for key, candidate, pin in
                zip(keys, s["candidates"], p["roster_sha256"])]
    old, new = observed
    sp = stack.freeze(s["stack"])
    same(sp["sha256"], p["stack_plan_sha256"], "stack campaign plan differs")
    consolidated = stack.capture(repositories[keys[1]], sp, sp["sha256"], authorized=True)
    stack.verify(consolidated, consolidated["sha256"], repositories[keys[1]], sp, sp["sha256"], authorized=True)
    c = consolidated["payload"]
    same(c["proposed_checkout_complete_tree_sha256"], new[1]["checkout_complete_tree_sha256"],
         "native stack checkout and candidate audit differ")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "spec_sha256": p["spec_sha256"],
        "previous": _summary(*old), "current": _summary(*new),
        "shared_proposals": _shared(old[0], new[0]),
        "native_stack": {"report_sha256": consolidated["sha256"], "plan_sha256": sp["sha256"],
                         "stack_boundary_count": c["stack_boundary_count"],
                         "main_base_unchanged": c["main_base_unchanged"],
                         "proposed_checkout_tree_equals_stack_tip": c["proposed_checkout_tree_equals_stack_tip"],
                         "transition_reference_count": c["transition_reference_count"],
                         "transition_summaries": [{k: row[k] for k in
                             ("transition_kind", "stack_pr_number", "before_commit", "after_commit",
                              "changed_path_count", "change_kind_counts")} for row in c["transitions"]],
                         "stack_net_state_counts": c["stack_net_state_counts"],
                         "checkout_comparison_state_counts": c["checkout_comparison_state_counts"],
                         "native_stack_reproduced": True},
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "source campaign summary exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source campaign authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "native source campaign does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("spec", "spec-sha256", "plan", "plan-sha256", "previous-repository",
                 "current-repository", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private source campaign authorization required")
        locations = (args.spec, args.plan, args.previous_repository, args.current_repository, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        if args.action == "freeze":
            gate.require(args.spec and args.spec_sha256 and all(x is None for x in
                         (*locations[1:], args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained campaign specification")
            result = freeze(gate.read_json(args.spec), args.spec_sha256)
        else:
            gate.require(args.spec is None and args.spec_sha256 is None and args.plan and args.plan_sha256
                         and args.previous_repository and args.current_repository,
                         "exact frozen plan and both original local repositories required")
            plan = gate.read_json(args.plan)
            p = check_plan(plan, args.plan_sha256)
            keys = [str(row["target"]["pr_number"]) for row in p["spec"]["candidates"]]
            repositories = dict(zip(keys, (args.previous_repository, args.current_repository)))
            inputs = (repositories, plan, args.plan_sha256)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained source campaign pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private native source campaign refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
