"""Bootstrap the exact CI and source roster from independently frozen scope.

The operator specifies the candidate and every declared dependency's
immutable boundary before examining the retained provider export. A
moved or missing dependency is never substituted into the roster.
The canonical provider observation and local source audit remain
separate. No automatic discovery, approval, merge or release action.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_ci_evidence as ci
from . import issue160_dependency_branch_audit as audit
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_provider_roster as provider

SPEC = "issue160-candidate-bootstrap-spec/1"
PLAN = "issue160-candidate-bootstrap-plan/1"
REPORT = "issue160-candidate-bootstrap-observation/1"
BOUND = "issue160-candidate-bootstrap-local-binding/1"
MAX_SPEC = 128 * 1024
FLAGS = tuple(sorted(set(audit.FLAGS) | set(provider.FLAGS) | {
    "scope_independently_approved", "provider_request_provenance_authenticated",
    "dependency_relevance_established", "source_semantic_preservation_established",
    "release_ids_approved", "full_repository_ci_independently_reproduced",
    "historical_ci_transferred", "clinical_qualification_established",
}))
LIMITATIONS = (
    "Candidate identity and dependency boundaries are operator-supplied independent commitments.",
    "Provider exports are historical retained observations, not live/authenticated metadata.",
    "Only exact consistently observed declared PRs may populate the proposed native roster.",
    "Unclassified open PRs remain outside the declared roster and require independent scope review.",
    "A provider disagreement never changes the independently frozen source boundary.",
    "Local binding reads exact Git objects and reproduces the source audit; it does not execute candidate code.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)
STATES = ("exact_declared_boundary_observed", "boundary_differs", "metadata_incomplete")


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _ref(value):
    return provider._ref(value)


def _boundary(value):
    gate.fields(value, ("number", "base_ref", "base_sha", "head_ref", "head_sha"))
    number = audit._number(value["number"])
    a, b = gate._oid(value["base_sha"], "sha1"), gate._oid(value["head_sha"], "sha1")
    base_ref, head_ref = _ref(value["base_ref"]), _ref(value["head_ref"])
    gate.require(base_ref != head_ref and a != b, "empty or self-referential dependency boundary")
    return {"number": number, "base_ref": base_ref, "base_sha": a, "head_ref": head_ref, "head_sha": b}


def normalize(spec):
    gate.fields(spec, ("schema", "identity", "workflow_id", "candidate_head_ref",
                       "source_commit_mode", "scope_note", "dependencies"))
    same(spec["schema"], SPEC, "wrong bootstrap specification schema")
    identity = ci._identity_fields(spec["identity"])
    same(identity["repository"], audit.REPOSITORY, "bootstrap repository differs")
    workflow = ci._id(spec["workflow_id"])
    head_ref = _ref(spec["candidate_head_ref"])
    gate.require(head_ref != "main", "distinct candidate head branch required")
    mode = spec["source_commit_mode"]
    gate.require(mode in ("head", "checkout"), "explicit source commit mode required")
    note = audit._text(spec["scope_note"], 2000)
    rows = spec["dependencies"]
    gate.require(isinstance(rows, list) and 0 < len(rows) <= audit.MAX_BRANCHES,
                 "bounded explicit dependency roster required")
    result, numbers = [], set()
    for raw in rows:
        row = _boundary(raw)
        n = row["number"]
        gate.require(n != identity["pr_number"] and n not in numbers,
                     "candidate or duplicate dependency PR")
        # A dependency may have the same head ref as another PR, if the
        # exact provider records really do. Do not equate PR numbers with refs.
        # The candidate's own head cannot be a separate dependency ref.
        gate.require(row["head_ref"] != head_ref, "candidate head branch reused as dependency")
        numbers.add(n)
        result.append(row)
    normalized = {
        "schema": SPEC, "identity": identity, "workflow_id": workflow,
        "candidate_head_ref": head_ref, "source_commit_mode": mode, "scope_note": note,
        "dependencies": sorted(result, key=lambda row: row["number"]),
    }
    gate.require(len(gate.canonical(normalized)) <= MAX_SPEC, "bootstrap specification exceeds limit")
    return normalized


def freeze(spec):
    normalized = normalize(spec)
    return gate.seal(PLAN, {"spec": normalized, "spec_sha256": gate.digest(normalized),
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("spec", "spec_sha256", "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["spec"]), "bootstrap plan differs")
    return p["spec"]


def _scope(export, export_pin, spec):
    same(provider.export_pin(export), gate._digest(export_pin), "independent provider export pin differs")
    identity = spec["identity"]
    repo = provider._repo(export["repository"])
    same(repo, {"id": identity["repository_id"], "full_name": identity["repository"]},
         "bootstrap repository ID differs")
    before = provider._snapshot(export["before"], repo)
    after = provider._snapshot(export["after"], repo)
    numbers = {row["number"] for row in spec["dependencies"]}
    all_numbers = set(before["rows"]) | set(after["rows"]) | numbers | {identity["pr_number"]}
    details = provider._details(export["details"], repo, all_numbers)
    provider._consistent_ids(before["rows"], after["rows"], details)
    observations = {n: provider._match_detail(n, before["rows"], after["rows"], details)
                    for n in sorted(all_numbers)}
    return repo, before, after, numbers, observations


def _metadata(row, frozen, repo):
    if row is None:
        return None, None
    actual = {"base_ref": row["base"]["ref"], "base_sha": row["base"]["sha"],
              "head_ref": row["head"]["ref"], "head_sha": row["head"]["sha"]}
    changed = [key for key, value in actual.items() if value != frozen[key]]
    external = row["head"]["repository"] is None or not provider._same_repo(row["head"]["repository"], repo)
    return changed, external


def _dependency(frozen, observation, repo):
    detail = observation["detail"]
    changes, external = _metadata(detail, frozen, repo)
    reasons = list(observation["collection_blockers"])
    if not observation["listed_before"] or not observation["listed_after"]:
        reasons.append("dependency_not_in_both_open_listings")
    if detail is not None and detail["state"] != "open":
        reasons.append("dependency_not_open")
    if external:
        reasons.append("dependency_head_repository_differs_or_unavailable")
    if not observation["observed_open_consistently"] or external:
        state = "metadata_incomplete"
    elif changes:
        state = "boundary_differs"
    else:
        state = "exact_declared_boundary_observed"
    reasons.extend("frozen_boundary_differs:" + name for name in changes or ())
    return {
        "number": frozen["number"], "frozen_boundary": frozen, "state": state,
        "changed_fields_if_detail_available": changes, "observation": observation,
        "blockers": sorted(set(reasons)), "independent_review_required": True,
        "historical_approval_transferred": False,
    }


def _candidate(spec, observation, repo):
    identity = spec["identity"]
    canonical = provider._candidate(identity, observation)
    blockers = list(canonical["blockers"])
    detail = observation["detail"]
    if detail is not None:
        if detail["head"]["ref"] != spec["candidate_head_ref"]:
            blockers.append("candidate_head_ref_differs")
        if detail["head"]["repository"] is None or not provider._same_repo(detail["head"]["repository"], repo):
            blockers.append("candidate_head_repository_differs_or_unavailable")
        if detail["merged"]:
            blockers.append("candidate_already_merged")
    return {"number": identity["pr_number"], "observation": observation,
            "blockers": sorted(set(blockers)), "exact_candidate_identity_observed": not blockers}


def _propose(spec, rows):
    identity = spec["identity"]
    # Reconstruct only from exact independently declared boundary
    # commitments. Title/draft are the observed provider metadata.
    branches = []
    for row in rows:
        gate.require(row["state"] == "exact_declared_boundary_observed" and not row["blockers"],
                     "inexact declared dependency cannot populate roster")
        frozen, detail = row["frozen_boundary"], row["observation"]["detail"]
        branches.append({"number": frozen["number"], "title": detail["title"], "draft": detail["draft"],
                         "base_ref": frozen["base_ref"], "base_commit": frozen["base_sha"],
                         "head_commit": frozen["head_sha"]})
    source = identity["head_sha"] if spec["source_commit_mode"] == "head" else identity["checkout_sha"]
    return audit.normalize({"schema": audit.ROSTER, "repository": audit.REPOSITORY, "issue": 160,
                            "candidate_pr": identity["pr_number"], "object_format": "sha1",
                            "main_commit": identity["base_sha"], "candidate_commit": source,
                            "scope_note": spec["scope_note"], "branches": branches})


def capture(plan, plan_pin, export, export_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private candidate bootstrap authorization required")
    spec = check_plan(plan, plan_pin)
    identity = spec["identity"]
    repo, before, after, declared, observed = _scope(export, export_pin, spec)
    rows = [_dependency(row, observed[row["number"]], repo) for row in spec["dependencies"]]
    candidate = _candidate(spec, observed[identity["pr_number"]], repo)
    unclassified = [observed[n] for n in sorted(set(observed) - declared - {identity["pr_number"]})]
    blockers = []
    for side, snap in (("before", before), ("after", after)):
        if snap["main_commit"] != identity["base_sha"]:
            blockers.append("main_base_differs:" + side)
    blockers.extend("candidate:" + label for label in candidate["blockers"])
    blockers.extend("dependency:%d:%s" % (row["number"], label)
                    for row in rows for label in row["blockers"])
    # Scope discovery is not permission to add a dependency. An otherwise
    # exact proposal may still be useful, with unclassified subjects and
    # collection instability retained in the canonical provider report.
    roster = core = provider_plan = provider_report = None
    roster_pin = core_pin = None
    if not blockers:
        roster = _propose(spec, rows)
        roster_pin = audit.pin_roster(roster)
        core = {"schema": ci.PLAN, "identity": identity, "workflow_id": spec["workflow_id"]}
        core_pin = ci.pin_plan(core)
        provider_plan = provider.freeze(roster, roster_pin, identity)
        provider_report = provider.assess(provider_plan, provider_plan["sha256"],
                                          roster, roster_pin, export, export_pin)
    counts = Counter(row["state"] for row in rows)
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "spec_sha256": gate.digest(spec), "provider_export_sha256": export_pin,
        "identity": identity, "workflow_id": spec["workflow_id"], "candidate": candidate,
        "before_main_commit": before["main_commit"], "after_main_commit": after["main_commit"],
        "before_open_pr_numbers": before["order"], "after_open_pr_numbers": after["order"],
        "listing_changes": provider._listing_changes(before, after),
        "declared_dependency_count": len(rows), "declared_dependency_rows": rows,
        "dependency_state_counts": {state: counts[state] for state in STATES},
        "unclassified_open_prs": unclassified, "unclassified_open_pr_count": len(unclassified),
        "proposal_blockers": blockers, "proposal_available": roster is not None,
        "source_roster_proposal": roster, "source_roster_proposal_sha256": roster_pin,
        "core_ci_plan_proposal": core, "core_ci_plan_proposal_sha256": core_pin,
        "canonical_provider_plan": provider_plan, "canonical_provider_observation": provider_report,
        "canonical_provider_scope_blockers": None if provider_report is None else provider_report["payload"]["blockers"],
        "local_git_binding_required": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "bootstrap observation exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private candidate bootstrap authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "candidate bootstrap observation does not reproduce")
    return result


def bind(repository, report, pin, plan, plan_pin, export, export_pin, *, authorized=False):
    """Independently replay the retained provider observation and exact local objects."""
    gate.require(authorized is True, "explicit private candidate bootstrap authorization required")
    p = verify(report, pin, plan, plan_pin, export, export_pin, authorized=True)["payload"]
    gate.require(p["proposal_available"], "exact native proposal unavailable")
    identity = p["identity"]
    checkout = independent.local_merge_identity(repository, identity)
    roster = p["source_roster_proposal"]
    git = gate.Git(repository)
    head_tree = git.tree(identity["head_sha"])
    merge_tree = git.tree(identity["checkout_sha"])
    same(merge_tree, git.tree(roster["candidate_commit"]), "source proposal is not the exact checkout tree")
    audited = audit.capture(repository, roster, p["source_roster_proposal_sha256"])
    source = audited["payload"]
    same(source["candidate_tree_sha256"], gate._tree_digest(merge_tree), "source audit tree differs")
    result = gate.seal(BOUND, {
        "bootstrap_plan_sha256": plan_pin, "bootstrap_observation_sha256": pin,
        "provider_export_sha256": export_pin, "identity": identity, "checkout_identity": checkout,
        "source_roster": roster, "source_roster_sha256": p["source_roster_proposal_sha256"],
        "core_ci_plan": p["core_ci_plan_proposal"], "core_ci_plan_sha256": p["core_ci_plan_proposal_sha256"],
        "source_audit_sha256": audited["sha256"], "source_audit": audited,
        "head_and_checkout_trees_identical": head_tree == merge_tree,
        "checkout_complete_tree_sha256": gate._tree_digest(merge_tree),
        "canonical_provider_plan_sha256": p["canonical_provider_plan"]["sha256"],
        "canonical_provider_observation_sha256": p["canonical_provider_observation"]["sha256"],
        "canonical_provider_scope_blockers": p["canonical_provider_scope_blockers"],
        "unclassified_open_pr_count": p["unclassified_open_pr_count"],
        "local_git_objects_replayed": True, "source_audit_replayed": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "bootstrap local binding exceeds limit")
    return result


def verify_binding(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private candidate bootstrap authorization required")
    gate.open_envelope(value, BOUND, pin)
    result = bind(*inputs, authorized=True)
    same(value, result, "candidate bootstrap local binding does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify", "bind", "verify-binding"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("spec", "plan", "plan-sha256", "provider-export", "provider-export-sha256",
                 "report", "report-sha256", "repository", "binding", "binding-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private candidate bootstrap authorization required")
        protected = [x for x in (args.spec, args.plan, args.provider_export, args.report,
                                  args.repository, args.binding) if x is not None]
        target = bundle._target(args.output, *protected)
        if args.action == "freeze":
            gate.require(args.spec and all(x is None for x in
                         (args.plan, args.plan_sha256, args.provider_export, args.provider_export_sha256,
                          args.report, args.report_sha256, args.repository, args.binding, args.binding_sha256)),
                         "freeze requires only exact independent specification")
            result = freeze(gate.read_json(args.spec))
        else:
            gate.require(args.spec is None and args.plan and args.plan_sha256
                         and args.provider_export and args.provider_export_sha256,
                         "operation requires exact plan and provider export")
            inputs = (gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.provider_export), args.provider_export_sha256)
            if args.action == "capture":
                gate.require(all(x is None for x in (args.report, args.report_sha256, args.repository,
                                                      args.binding, args.binding_sha256)), "unexpected capture inputs")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained bootstrap observation required")
                report = gate.read_json(args.report)
                if args.action == "verify":
                    gate.require(all(x is None for x in (args.repository, args.binding, args.binding_sha256)),
                                 "unexpected local binding inputs")
                    result = verify(report, args.report_sha256, *inputs, authorized=True)
                else:
                    gate.require(args.repository, "trusted local Git repository required")
                    local = (args.repository, report, args.report_sha256, *inputs)
                    if args.action == "bind":
                        gate.require(args.binding is None and args.binding_sha256 is None,
                                     "bind does not accept existing binding")
                        result = bind(*local, authorized=True)
                    else:
                        gate.require(args.binding and args.binding_sha256, "independently retained binding required")
                        result = verify_binding(gate.read_json(args.binding), args.binding_sha256, *local,
                                                authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("candidate bootstrap refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
