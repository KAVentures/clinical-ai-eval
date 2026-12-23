"""Reconcile raw Git commit proofs with independently pinned source-tree review.

Use verified raw commit bytes to bind each declared commit to its actual
root tree. Require the exact ancestry/fork query roster, not cherry-picked
positive observations. Complete reachable histories can resolve graph
questions; a negative head-ancestry result is not proof of lost content.
No native source audit or semantic review approval is synthesized.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_provider_source_tree_review as source
from . import issue160_raw_commit_proof as commits

PLAN = "issue160-source-commit-binding-plan/1"
REPORT = "issue160-source-commit-binding/1"
FLAGS = tuple(sorted(set(source.FLAGS) | set(commits.FLAGS) | {
    "source_tree_review_approved", "original_dependency_semantics_preserved",
    "dependency_supersession_authorized", "all_candidate_code_reviewed",
}))
# The binding independently establishes the raw commit/tree association
# and graph questions, not an authenticated provider, author or review.
LIMITATIONS = (
    "Every declared commit-to-tree association is checked against an original rehashed raw commit body.",
    "All required graph queries are frozen from the source plan, without selecting only favorable results.",
    "Incomplete reachable histories leave negative ancestry and merge-base queries unknown.",
    "A head outside candidate ancestry can have exact matching proposal entries; neither observation grants supersession.",
    "Original source-tree proof, raw commit objects and all query results reproduce independently.",
    "Native Git replay, semantic review, approved release and clinical qualification remain separate.",
)
STATES = ("declared_unique_fork_matches", "declared_fork_differs", "multiple_merge_bases",
          "no_common_ancestor", "unknown_incomplete_history")


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def queries(roster):
    frozen = audit.normalize(roster)
    main, candidate = frozen["main_commit"], frozen["candidate_commit"]
    result, seen = [], set()

    def add(kind, left, right):
        key = kind, left, right
        if key not in seen:
            seen.add(key)
            result.append({"kind": kind, "left": left, "right": right})

    add("ancestor", main, candidate)
    for row in frozen["branches"]:
        head = row["head_commit"]
        add("merge_base", row["base_commit"], head)
        add("ancestor", head, main)
        add("ancestor", head, candidate)
    gate.require(len(result) <= commits.MAX_QUERIES, "source graph query roster exceeds limit")
    return result


def freeze(roster, source_plan, source_plan_pin, commit_plan, commit_plan_pin):
    sp = source.check_plan(source_plan, source_plan_pin, roster)
    cp = commits.check_plan(commit_plan, commit_plan_pin)
    expected = queries(roster)
    same(cp["queries"], expected, "exact source graph query roster required")
    needed = {row["commit"] for row in sp["commit_tree_bindings"]}
    supplied = {row["commit_oid"] for row in cp["commit_commitments"]}
    gate.require(needed <= supplied, "raw commit plan omits declared tree binding endpoint")
    return gate.seal(PLAN, {"source_roster_sha256": sp["source_roster_sha256"],
                            "source_plan_sha256": source_plan_pin, "commit_plan_sha256": commit_plan_pin,
                            "required_commit_count": len(needed), "required_queries": expected,
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def _plan(plan, pin, roster, source_plan, source_plan_pin, commit_plan, commit_plan_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(plan, freeze(roster, source_plan, source_plan_pin, commit_plan, commit_plan_pin),
         "source commit binding plan differs")
    return p


def _fork(row, expected):
    bases = row["merge_base_oids"]
    if bases is None:
        return "unknown_incomplete_history"
    if not bases:
        return "no_common_ancestor"
    if len(bases) > 1:
        return "multiple_merge_bases"
    return "declared_unique_fork_matches" if bases[0] == expected else "declared_fork_differs"


def capture(plan, plan_pin, roster, source_plan, source_plan_pin, exports, commit_plan, commit_plan_pin,
            objects, *, authorized=False):
    gate.require(authorized is True, "explicit private source commit binding authorization required")
    p = _plan(plan, plan_pin, roster, source_plan, source_plan_pin, commit_plan, commit_plan_pin)
    frozen = audit.normalize(roster)
    source_report = source.capture(source_plan, source_plan_pin, roster, exports, authorized=True)
    raw_report = commits.capture(commit_plan, commit_plan_pin, objects, authorized=True)
    s, c = source_report["payload"], raw_report["payload"]
    raw = {row["commit_oid"]: row for row in c["commits"]}
    associations = []
    for row in s["commit_tree_bindings"]:
        original = raw[row["commit"]]
        same(row["root_tree_oid"], original["root_tree_oid"], "declared commit tree contradicts original raw commit")
        associations.append({"commit": row["commit"], "root_tree_oid": row["root_tree_oid"],
                             "raw_body_sha256": original["raw_body_sha256"],
                             "tree_export_sha256": row["tree_export_sha256"],
                             "ordered_parent_oids": original["ordered_parent_oids"]})
    same(len(associations), p["required_commit_count"], "source commit association count differs")
    query_index = {(row["kind"], row["left"], row["right"]): row for row in c["queries"]}
    same(list(query_index), [(row["kind"], row["left"], row["right"]) for row in p["required_queries"]],
         "source graph query results differ")
    main, candidate = frozen["main_commit"], frozen["candidate_commit"]
    main_row = query_index[("ancestor", main, candidate)]
    blockers = []
    if main_row["ancestor"] is not True:
        blockers.append("main_ancestry_not_proven" if main_row["ancestor"] is None else "candidate_not_descended_from_main")
    source_rows = {row["number"]: row for row in s["branches"]}
    rows = []
    for branch in frozen["branches"]:
        n, head = branch["number"], branch["head_commit"]
        source_row = source_rows[n]
        fork = query_index[("merge_base", branch["base_commit"], head)]
        on_main = query_index[("ancestor", head, main)]
        on_candidate = query_index[("ancestor", head, candidate)]
        state = _fork(fork, source_row["declared_fork_commit"])
        if state != "declared_unique_fork_matches":
            blockers.append("dependency:%d:%s" % (n, state))
        for label, relation in (("main", on_main), ("candidate", on_candidate)):
            if relation["ancestor"] is None:
                blockers.append("dependency:%d:head_ancestry_unknown:%s" % (n, label))
        rows.append({"dependency_pr": n, "declared_fork_commit": source_row["declared_fork_commit"],
                     "head_commit": head, "fork_state": state, "fork_query": fork,
                     "head_ancestry_of_main": on_main, "head_ancestry_of_candidate": on_candidate,
                     "changed_path_count": source_row["changed_path_count"],
                     "candidate_counts": source_row["candidate_counts"],
                     "all_nonempty_proposed_entries_match_candidate": source_row["all_nonempty_proposed_entries_match_candidate"],
                     "exact_proposal_match_without_candidate_ancestry": (
                         source_row["all_nonempty_proposed_entries_match_candidate"] and on_candidate["ancestor"] is False),
                     "native_git_and_semantic_review_required": True, "supersession_authorized": False})
    states = Counter(row["fork_state"] for row in rows)
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "source_plan_sha256": source_plan_pin, "commit_plan_sha256": commit_plan_pin,
        "source_roster_sha256": p["source_roster_sha256"],
        "source_tree_review_sha256": source_report["sha256"], "raw_commit_proof_sha256": raw_report["sha256"],
        "candidate_pr": frozen["candidate_pr"], "main_commit": main, "candidate_commit": candidate,
        "candidate_tree_sha256": s["candidate_tree_sha256"], "commit_tree_associations": associations,
        "declared_commit_association_count": len(associations), "original_raw_commit_count": c["commit_count"],
        "main_ancestry_query": main_row, "dependency_graph_rows": rows,
        "fork_state_counts": {state: states[state] for state in STATES},
        "graph_review_blockers": blockers,
        "all_declared_commit_tree_associations_reproduced": True,
        "all_required_graph_questions_resolved_as_declared": not blockers,
        "source_proposal_reference_count": s["proposal_reference_count"],
        "source_proposal_state_counts": s["candidate_proposal_reference_state_counts"],
        "native_git_replay_required": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "source commit binding exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source commit binding authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "source commit binding does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("queries", "freeze", "capture", "verify"))
    parser.add_argument("--roster", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("source-plan", "source-plan-sha256", "commit-plan", "commit-plan-sha256", "exports",
                 "objects", "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private source commit binding authorization required")
        locations = (args.roster, args.source_plan, args.commit_plan, args.exports, args.objects, args.plan, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        roster = gate.read_json(args.roster)
        if args.action == "queries":
            gate.require(all(x is None for x in (*locations[1:], args.source_plan_sha256, args.commit_plan_sha256,
                                                 args.plan_sha256, args.report_sha256)),
                         "queries requires only declared source roster")
            value = queries(roster)
            pin = gate.digest(value)
        else:
            gate.require(args.source_plan and args.source_plan_sha256 and args.commit_plan and args.commit_plan_sha256,
                         "exact source and raw commit plans required")
            sp, cp = gate.read_json(args.source_plan), gate.read_json(args.commit_plan)
            spp, cpp = args.source_plan_sha256, args.commit_plan_sha256
            if args.action == "freeze":
                gate.require(all(x is None for x in (*locations[3:], args.plan_sha256, args.report_sha256)),
                             "freeze requires only independently retained source and commit plans")
                value = freeze(roster, sp, spp, cp, cpp)
            else:
                gate.require(args.exports and args.objects and args.plan and args.plan_sha256,
                             "original tree exports and raw commit bodies required")
                plan = gate.read_json(args.plan)
                _plan(plan, args.plan_sha256, roster, sp, spp, cp, cpp)
                inputs = (plan, args.plan_sha256, roster, sp, spp,
                          source._read_exports(args.exports, source.check_plan(sp, spp, roster)),
                          cp, cpp, commits._read_objects(args.objects, commits.check_plan(cp, cpp)))
                if args.action == "capture":
                    gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                    value = capture(*inputs, authorized=True)
                else:
                    gate.require(args.report and args.report_sha256, "retained source commit binding required")
                    value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
            pin = value["sha256"]
        gate.write_json(target, value)
        print(pin)
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private source commit binding refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
