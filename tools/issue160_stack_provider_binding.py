"""Fresh provider roster review for a proposed main-target stack candidate.

The original stack source and fresh native package must independently
reproduce. The canonical provider observation is assessed against that
same native roster and candidate. This joins exact identities; provider
metadata does not establish semantic preservation or authority.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_cross_pr_native_acceptance as native
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_provider_roster as provider
from . import issue160_stack_native_binding as binding

PLAN = "issue160-stack-provider-binding-plan/1"
REPORT = "issue160-stack-provider-binding/1"
ROLES = ("declared_dependency", "unclassified_open", "not_observed")
STATES = ("exact_frozen_metadata_observed", "frozen_metadata_differs",
          "incomplete_or_inconsistent_metadata", "not_observed")
FLAGS = tuple(sorted(set(binding.FLAGS) | set(provider.FLAGS) | {
    "live_provider_scope_authenticated", "stack_provider_scope_approved",
    "historical_provider_approval_transferred", "all_stack_prs_independently_reviewed",
    "all_unclassified_prs_approved", "stack_dependency_closure_authorized",
}))
LIMITATIONS = (
    "The stack source report and fresh main-target native package independently reproduce.",
    "The provider plan, observation and export independently reproduce against the same candidate and declared native roster.",
    "Provider observations describe retained historical listings and details, not live/authenticated metadata.",
    "An undeclared stack PR remains visible whether it is open and unclassified, missing or omitted.",
    "A provider head differing from a frozen stack head is a separate observation, not a replacement source anchor.",
    "Matching source and provider metadata never establishes semantic preservation or clinical qualification.",
    "No review, requirement, merge, deployment, promotion or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(binding_plan_pin, binding_report_pin, provider_plan_pin, provider_report_pin, export_pin):
    return gate.seal(PLAN, {
        "binding_plan_sha256": gate._digest(binding_plan_pin),
        "binding_report_sha256": gate._digest(binding_report_pin),
        "provider_plan_sha256": gate._digest(provider_plan_pin),
        "provider_report_sha256": gate._digest(provider_report_pin),
        "provider_export_sha256": gate._digest(export_pin),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


PIN_FIELDS = ("binding_plan_sha256", "binding_report_sha256", "provider_plan_sha256",
              "provider_report_sha256", "provider_export_sha256")


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, (*PIN_FIELDS, "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(*(p[key] for key in PIN_FIELDS)), "stack provider binding plan differs")
    return p


def _provider_snapshot(report):
    p = report["payload"]
    rows = {}
    for dep in p["declared_dependencies"]:
        n = dep["number"]
        gate.require(n not in rows, "duplicate provider dependency")
        rows[n] = {"role": "declared_dependency", "observation": dep["observation"],
                   "scope_blockers": dep["blockers"]}
    for row in p["unclassified_open_prs"]:
        n = row["number"]
        gate.require(n not in rows, "duplicate unclassified provider PR")
        rows[n] = {"role": "unclassified_open", "observation": row,
                   "scope_blockers": row["collection_blockers"] + ["unclassified_open_pr"]}
    gate.require(len(rows) <= provider.MAX_DETAILS, "provider scope exceeds limit")
    return rows


def _frozen_differences(frozen, observed):
    if observed is None:
        return None
    actual = {"base_ref": observed["base"]["ref"], "base_sha": observed["base"]["sha"],
              "head_ref": observed["head"]["ref"], "head_sha": observed["head"]["sha"]}
    return [key for key in ("base_ref", "base_sha", "head_ref", "head_sha") if actual[key] != frozen[key]]


def _scope_rows(frozen_rows, provider_report):
    observed = _provider_snapshot(provider_report)
    rows = []
    roles, states = Counter(), Counter()
    seen = set()
    for item in frozen_rows:
        n, frozen = item["pr_number"], item["frozen_boundary"]
        gate.require(n not in seen, "duplicate frozen stack PR")
        seen.add(n)
        row = observed.get(n)
        declared = item["native_declared_boundary"] is not None
        role = "not_observed" if row is None else row["role"]
        same(role == "declared_dependency", declared, "provider and native declared stack scope differs")
        if row is None:
            state = "not_observed"
            detail = before = after = None
            changes = None
        else:
            obs = row["observation"]
            same(obs["number"], n, "provider observation number differs")
            before, after, detail = (obs[key] for key in ("before", "after", "detail"))
            changes = _frozen_differences(frozen, detail)
            if not obs["observed_open_consistently"] or detail is None:
                state = "incomplete_or_inconsistent_metadata"
            elif changes:
                state = "frozen_metadata_differs"
            else:
                state = "exact_frozen_metadata_observed"
        roles[role] += 1
        states[state] += 1
        rows.append({
            "pr_number": n, "frozen_boundary": frozen, "native_scope_state": item["state"],
            "provider_role": role, "provider_frozen_metadata_state": state,
            "changed_frozen_fields_if_detail_available": changes,
            "provider_metadata_available": {"before": before is not None, "after": after is not None,
                                            "detail": detail is not None},
            "provider_detail": detail,
            "provider_scope_blockers": None if row is None else row["scope_blockers"],
            "independent_review_required": True, "historical_obligation_resolved": False,
        })
    return rows, {key: roles[key] for key in ROLES}, {key: states[key] for key in STATES}


def capture(repository, plan, plan_pin, binding_plan, binding_report, stack_plan, stack_report, raw,
            provider_plan, provider_report, provider_export, *, authorized=False):
    gate.require(authorized is True, "explicit private stack provider binding authorization required")
    p = check_plan(plan, plan_pin)
    bp = binding.check_plan(binding_plan, p["binding_plan_sha256"], stack_plan, stack_report)
    br = gate.open_envelope(binding_report, binding.REPORT, p["binding_report_sha256"])
    same(br["plan_sha256"], p["binding_plan_sha256"], "retained stack native binding plan differs")
    same(br["target_descriptor"], bp["target_descriptor"], "retained target descriptor differs")
    desc, roster = native._package(raw, bp["target_descriptor"]["manifest_sha256"],
                                  bp["target_descriptor"]["package_sha256"])
    same(desc, bp["target_descriptor"], "native package descriptor differs")
    # Verify original retained provider evidence before expensive source replay.
    verified_provider = provider.verify(provider_report, p["provider_report_sha256"],
                                        provider_plan, p["provider_plan_sha256"],
                                        roster, desc["dependency_roster_sha256"],
                                        provider_export, p["provider_export_sha256"])
    v = verified_provider["payload"]
    same(v["identity"], desc["identity"], "provider candidate identity differs")
    same(v["roster_sha256"], desc["dependency_roster_sha256"], "provider roster differs")
    verified = binding.verify(binding_report, p["binding_report_sha256"], repository, binding_plan,
                              p["binding_plan_sha256"], stack_plan, stack_report, raw, authorized=True)
    b = verified["payload"]
    rows, roles, states = _scope_rows(b["stack_scope_rows"], verified_provider)
    same(len(rows), b["stack_boundary_count"], "frozen stack provider denominator differs")
    same(sum(roles.values()), len(rows), "provider role denominator differs")
    same(sum(states.values()), len(rows), "provider metadata denominator differs")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "stack_native_binding_sha256": p["binding_report_sha256"],
        "stack_report_sha256": b["stack_report_sha256"], "target_descriptor": desc,
        "provider_plan_sha256": p["provider_plan_sha256"],
        "provider_report_sha256": p["provider_report_sha256"],
        "provider_export_sha256": p["provider_export_sha256"],
        "stack_boundary_count": len(rows), "stack_provider_rows": rows,
        "stack_provider_role_counts": roles, "stack_provider_frozen_metadata_state_counts": states,
        "current_native_observation_complete": b["native_observation_complete"],
        "native_observation_blockers": b["native_observation_blockers"],
        "stack_scope_observation_blockers": b["stack_scope_observation_blockers"],
        "stack_source_exact_entry_review_obligations": b["stack_source_exact_entry_review_obligations"],
        "provider_metadata_blockers": v["blockers"],
        "unclassified_open_pr_numbers": [row["number"] for row in v["unclassified_open_prs"]],
        "provider_collection_blockers": v["collection_blockers"],
        "declared_scope_metadata_matches_observed_export": v["declared_scope_metadata_matches_observed_export"],
        "provider_candidate_exact_identity_observed": v["candidate"]["exact_candidate_identity_observed"],
        "fresh_native_binding_replayed": True, "canonical_provider_observation_replayed": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "stack provider binding report exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private stack provider binding authorization required")
    gate.open_envelope(report, REPORT, pin)
    value = capture(*inputs, authorized=True)
    same(report, value, "stack provider binding does not reproduce")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("repository", "binding-plan", "binding-report", "stack-plan", "stack-report",
                 "package", "provider-plan", "provider-report", "provider-export",
                 "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    for name in PIN_FIELDS:
        parser.add_argument("--" + name.replace("_", "-"))
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private stack provider binding authorization required")
        locations = (args.repository, args.binding_plan, args.binding_report, args.stack_plan,
                     args.stack_report, args.package, args.provider_plan, args.provider_report, args.provider_export)
        target = bundle._target(args.output, *[x for x in (*locations, args.plan, args.report) if x is not None])
        pins = [getattr(args, name) for name in PIN_FIELDS]
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in (*locations, args.plan, args.plan_sha256,
                                                               args.report, args.report_sha256)),
                         "freeze requires only independently retained input pins")
            result = freeze(*pins)
        else:
            gate.require(all(locations) and args.plan and args.plan_sha256 and all(x is None for x in pins),
                         "capture and verify require complete original private inputs")
            raw = bundle._read_regular(args.package, bundle.MAX_PACKAGE)
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.binding_plan), gate.read_json(args.binding_report),
                      gate.read_json(args.stack_plan), gate.read_json(args.stack_report), raw,
                      gate.read_json(args.provider_plan), gate.read_json(args.provider_report),
                      gate.read_json(args.provider_export))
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
        print("stack provider binding refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
