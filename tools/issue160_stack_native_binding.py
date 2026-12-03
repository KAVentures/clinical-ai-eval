"""Bind exact stack consolidation to a fresh main-target native candidate.

The source-only plan and report remain independently pinned. A new
candidate's native package must reproduce against the exact target
PR, base, head, checkout and checkout tree. Every original stack
boundary remains visible as a separately declared scope obligation.
No missing or advanced dependency is silently accepted as preserved.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_cross_pr_native_acceptance as native
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_stack_consolidation as stack

PLAN = "issue160-stack-native-binding-plan/1"
REPORT = "issue160-stack-native-binding/1"
STATES = ("exact_declared_boundary", "declared_boundary_changed", "not_declared")
FLAGS = tuple(sorted(set(stack.FLAGS) | set(native.FLAGS) | {
    "frozen_stack_roster_independently_approved",
    "all_original_prs_resolved",
    "all_source_review_obligations_closed",
    "native_package_author_authenticated",
    "provider_live_scope_verified",
    "stack_promotion_authorized",
}))
LIMITATIONS = (
    "The source stack report and new candidate native package are separately retained and independently replayed.",
    "The target must have its own exact main-target identity and native combined observation.",
    "Every frozen stack PR is compared with its separately declared native dependency scope.",
    "Missing or changed declarations remain explicit review obligations, not automatic preservation failures or approvals.",
    "Equal tree entries, ancestry and successful synthetic acceptance do not establish semantic preservation or clinical qualification.",
    "No review, requirement, merge, deployment, promotion or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _target(desc, target):
    identity = desc["identity"]
    for field in ("pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha"):
        same(identity[field], target[field], "native target candidate identity differs: " + field)
    gate.require(desc["source_candidate_commit"] in (target["head_sha"], target["checkout_sha"]),
                 "native source candidate is outside target identity")


def freeze(stack_plan, stack_plan_pin, stack_report, stack_report_pin, descriptor):
    spec = stack.check_plan(stack_plan, stack_plan_pin)
    p = gate.open_envelope(stack_report, stack.REPORT, stack_report_pin)
    same(p["plan_sha256"], stack_plan_pin, "retained stack plan differs")
    same(p["spec_sha256"], gate.digest(spec), "retained stack specification differs")
    same(p["target"], spec["target"], "retained stack target differs")
    same(p["stack"], spec["stack"], "retained frozen stack differs")
    gate.require(p["exact_local_git_observations_reproduced"] is True
                 and p["fresh_main_target_native_evidence_required"] is True
                 and p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_dependency_count"]) is int and p["closed_dependency_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in stack.FLAGS), "retained source stack claims authority")
    desc = native._descriptor(descriptor)
    _target(desc, spec["target"])
    return gate.seal(PLAN, {"stack_plan_sha256": stack_plan_pin, "stack_report_sha256": stack_report_pin,
                            "target_descriptor": desc, "private_custody_required": True,
                            **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(value, pin, stack_plan, stack_report):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("stack_plan_sha256", "stack_report_sha256", "target_descriptor",
                    "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(stack_plan, p["stack_plan_sha256"], stack_report, p["stack_report_sha256"],
                       p["target_descriptor"]), "stack native binding plan differs")
    return p


def _scope(frozen, roster, source_audit):
    declared = {row["number"]: row for row in roster["branches"]}
    observed = {row["number"]: row for row in source_audit["payload"]["branches"]}
    same(sorted(declared), sorted(observed), "native source audit declared branch roster differs")
    rows = []
    counts = Counter()
    for item in frozen:
        number = item["pr_number"]
        row = declared.get(number)
        obs = observed.get(number)
        if row is None:
            state, fields = "not_declared", None
        else:
            fields = [key for key, actual in (
                ("base_ref", item["base_ref"]), ("base_commit", item["base_sha"]),
                ("head_commit", item["head_sha"])) if row[key] != actual]
            state = "exact_declared_boundary" if not fields else "declared_boundary_changed"
            for key in ("base_ref", "base_commit", "head_commit"):
                # The canonical audit preserves exact declared values.
                same(row[key], obs["declared_base_ref" if key == "base_ref" else
                                   "declared_base_commit" if key == "base_commit" else key],
                     "native audit declared boundary differs")
        counts[state] += 1
        rows.append({
            "pr_number": number, "frozen_boundary": item, "native_declared_boundary": row,
            "state": state, "changed_frozen_fields": fields,
            "native_source_observation": None if obs is None else {
                "head_is_ancestor_of_candidate": obs["head_is_ancestor_of_candidate"],
                "changed_path_count": obs["changed_path_count"],
                "candidate_counts": obs["candidate_counts"],
            },
            "independent_review_required": True, "historical_obligation_resolved": False,
        })
    same(sum(counts.values()), len(frozen), "stack dependency denominator differs")
    return rows, {state: counts[state] for state in STATES}, sorted(set(declared) - {r["pr_number"] for r in frozen})


def capture(repository, plan, plan_pin, stack_plan, stack_report, raw, *, authorized=False):
    gate.require(authorized is True, "explicit private stack native binding authorization required")
    p = check_plan(plan, plan_pin, stack_plan, stack_report)
    expected = p["target_descriptor"]
    desc, roster = native._package(raw, expected["manifest_sha256"], expected["package_sha256"])
    same(desc, expected, "native package descriptor differs")
    s = stack.verify(stack_report, p["stack_report_sha256"], repository, stack_plan,
                     p["stack_plan_sha256"], authorized=True)["payload"]
    _target(desc, s["target"])
    audited = audit.capture(repository, roster, desc["dependency_roster_sha256"])
    a = audited["payload"]
    same(a["candidate_tree_sha256"], s["proposed_checkout_complete_tree_sha256"],
         "native source tree differs from proposed merge checkout")
    same(roster["candidate_commit"], desc["source_candidate_commit"], "native roster source commit differs")
    source = {"audit_sha256": audited["sha256"], "candidate_commit": roster["candidate_commit"],
              "candidate_tree_sha256": a["candidate_tree_sha256"]}
    replay = native._native(repository, raw, desc, source)
    same(replay["native_snapshot"]["identity"], desc["identity"], "native replay identity differs")
    rows, counts, additional = _scope(s["stack"], roster, audited)
    blockers = replay["native_snapshot"]["blockers"]
    scope_blockers = ["stack_pr_not_declared:" + str(row["pr_number"]) if row["state"] == "not_declared"
                      else "stack_pr_declared_boundary_changed:" + str(row["pr_number"])
                      for row in rows if row["state"] != "exact_declared_boundary"]
    source_review = ["stack_net_change_not_exactly_present_in_checkout:" + row["path"] for row in s["paths"]
                     if row["stack_net_change_not_exactly_present_in_checkout"]]
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "stack_plan_sha256": p["stack_plan_sha256"],
        "stack_report_sha256": p["stack_report_sha256"], "target_descriptor": desc,
        "native_replay_sha256": replay["native_replay_sha256"],
        "native_observation_sha256": replay["native_observation_sha256"],
        "source_audit_sha256": audited["sha256"],
        "proposed_checkout_complete_tree_sha256": s["proposed_checkout_complete_tree_sha256"],
        "stack_boundary_count": len(rows), "stack_scope_state_counts": counts,
        "stack_scope_rows": rows, "additional_declared_dependency_prs": additional,
        "stack_net_changed_path_count": s["stack_net_changed_path_count"],
        "stack_changed_then_returned_path_count": s["stack_changed_then_returned_path_count"],
        "stack_net_change_not_exactly_present_in_checkout_count": len(source_review),
        "native_observation_blockers": blockers, "stack_scope_observation_blockers": scope_blockers,
        "stack_source_exact_entry_review_obligations": source_review,
        "native_observation_complete": replay["native_snapshot"]["observed_complete"],
        "all_frozen_stack_boundaries_declared_exactly": not scope_blockers,
        "stack_source_replayed": True, "target_native_package_replayed": True,
        "independent_review_required": True, "private_custody_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "stack native binding report exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private stack native binding authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "stack native binding does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--stack-plan", required=True)
    parser.add_argument("--stack-report", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("stack-plan-sha256", "stack-report-sha256", "manifest-sha256", "package-sha256",
                 "repository", "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private stack native binding authorization required")
        protected = [x for x in (args.stack_plan, args.stack_report, args.package, args.repository,
                                  args.plan, args.report) if x is not None]
        target = bundle._target(args.output, *protected)
        sp, sr = gate.read_json(args.stack_plan), gate.read_json(args.stack_report)
        raw = bundle._read_regular(args.package, bundle.MAX_PACKAGE)
        pins = (args.stack_plan_sha256, args.stack_report_sha256, args.manifest_sha256, args.package_sha256)
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in
                         (args.repository, args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only independently retained source and package pins")
            desc = native.describe(raw, args.manifest_sha256, args.package_sha256, authorized=True)
            result = freeze(sp, args.stack_plan_sha256, sr, args.stack_report_sha256, desc)
        else:
            gate.require(args.repository and args.plan and args.plan_sha256 and all(x is None for x in pins),
                         "capture and verify require exact plan and original local evidence")
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256, sp, sr, raw)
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
        print("stack native binding refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
