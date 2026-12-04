"""Publish independently replayed bootstrap plans for the native collector.

No plan is exported from a blocked bootstrap or mismatched local checkout.
The export preserves the original semantic pins and canonical documents;
unclassified scope blockers remain visible. This is a private handoff,
not approval of the source roster or execution identity.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_bootstrap_provider_acquisition as acquisition
from . import issue160_candidate_bootstrap as bootstrap
from . import issue160_ci_evidence as ci
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_provider_collection as collection
from . import issue160_private_review_directory as private
from . import issue160_provider_roster as provider

SCHEMA = "issue160-private-bootstrap-handoff/1"
MANIFEST = "handoff.json"
FIXED = ("bootstrap-binding.json", "core-ci-plan.json", "provider-export.json",
         "provider-observation.json", "provider-plan.json", "source-audit.json", "source-roster.json")
FLAGS = tuple(sorted(set(acquisition.FLAGS) | {"handoff_author_authenticated",
                                               "source_roster_independently_approved"}))
LIMITATIONS = (
    "The acquisition and local Git binding independently reproduce before publication.",
    "All native documents retain their canonical semantic commitments and exact exported bytes.",
    "Unclassified or otherwise unresolved provider scope remains visible and is not approved.",
    "The handoff is a private operational input set, not actual release or clinical assurance.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _json(value):
    return gate.canonical(value) + b"\n"


def build(repository, acquisition_directory, acquisition_pin, plan, plan_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private bootstrap handoff authorization required")
    acquired, raw = acquisition._inspect(acquisition_directory, acquisition_pin,
                                        plan, plan_pin, authorized=True)
    a = acquired["payload"]
    observed = bundle._json(raw["bootstrap-observation.json"])
    exported = bundle._json(raw["provider-export.json"])
    bound = bootstrap.bind(repository, observed, a["bootstrap_observation_sha256"], plan, plan_pin,
                           exported, a["provider_export_sha256"], authorized=True)
    p = bound["payload"]
    original = observed["payload"]
    roster, rp = p["source_roster"], p["source_roster_sha256"]
    core, cp = p["core_ci_plan"], p["core_ci_plan_sha256"]
    same(audit.pin_roster(roster), rp, "bound source roster pin differs")
    same(ci.pin_plan(core), cp, "bound core CI plan pin differs")
    pp, pr = original["canonical_provider_plan"], original["canonical_provider_observation"]
    same(pp["sha256"], p["canonical_provider_plan_sha256"], "bound provider plan pin differs")
    same(pr["sha256"], p["canonical_provider_observation_sha256"], "bound provider observation pin differs")
    provider.verify(pr, pr["sha256"], pp, pp["sha256"], roster, rp,
                    exported, a["provider_export_sha256"])
    files = {
        "bootstrap-binding.json": _json(bound), "core-ci-plan.json": _json(core),
        "provider-export.json": raw["provider-export.json"], "provider-observation.json": _json(pr),
        "provider-plan.json": _json(pp), "source-audit.json": _json(p["source_audit"]),
        "source-roster.json": _json(roster),
    }
    same(sorted(files), sorted(FIXED), "bootstrap handoff roster differs")
    total = sum(len(data) for data in files.values())
    gate.require(total <= collection.MAX_TOTAL and all(0 < len(data) <= gate.MAX_DOC_BYTES
                 for data in files.values()), "bootstrap handoff exceeds byte budget")
    result = gate.seal(SCHEMA, {
        "bootstrap_acquisition_sha256": acquisition_pin, "bootstrap_plan_sha256": plan_pin,
        "bootstrap_binding_sha256": bound["sha256"], "identity": p["identity"],
        "source_roster_sha256": rp, "core_ci_plan_sha256": cp,
        "source_audit_sha256": p["source_audit_sha256"], "provider_export_sha256": a["provider_export_sha256"],
        "provider_plan_sha256": pp["sha256"], "provider_observation_sha256": pr["sha256"],
        "provider_scope_blockers": p["canonical_provider_scope_blockers"],
        "unclassified_open_pr_count": p["unclassified_open_pr_count"],
        "acquisition_replayed": True, "local_git_binding_replayed": True,
        "members": [{"name": name, "size_bytes": len(data), "sha256": bundle._sha(data)}
                    for name, data in sorted(files.items())],
        "total_member_bytes": total, "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(_json(result)) <= collection.MAX_MANIFEST, "handoff manifest exceeds limit")
    return result, files


def prepare(directory, *inputs, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private bootstrap handoff authorization required")
    root = private._location(directory, inputs[0], inputs[1], *protected)
    value, files = build(*inputs, authorized=True)
    collection._publish(root, value, files, manifest_name=MANIFEST)
    return value


def verify(directory, pin, *inputs, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private bootstrap handoff authorization required")
    root = private._location(directory, inputs[0], inputs[1], *protected, existing=True)
    value, retained = collection._read(root, pin, schema=SCHEMA, flags=FLAGS, manifest_name=MANIFEST)
    same(sorted(retained), sorted(FIXED), "bootstrap handoff roster differs")
    result, files = build(*inputs, authorized=True)
    same(value, result, "bootstrap handoff does not reproduce")
    gate.require(retained == files, "bootstrap handoff bytes do not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--acquisition", required=True)
    parser.add_argument("--acquisition-sha256", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--output")
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private bootstrap handoff authorization required")
        inputs = (args.repository, args.acquisition, args.acquisition_sha256,
                  gate.read_json(args.plan), args.plan_sha256)
        if args.action == "prepare":
            gate.require(args.manifest_sha256 is None and args.output is None, "prepare requires new directory")
            value = prepare(args.directory, *inputs, protected=(args.plan,), authorized=True)
        else:
            gate.require(args.manifest_sha256 and args.output, "verify requires independent manifest pin and fresh output")
            target = bundle._target(args.output, args.directory, args.repository, args.acquisition, args.plan)
            value = verify(args.directory, args.manifest_sha256, *inputs, protected=(args.plan,), authorized=True)
            gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("private bootstrap handoff refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
