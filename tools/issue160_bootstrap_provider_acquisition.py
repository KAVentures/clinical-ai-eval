"""Initial read-only provider acquisition for an independently frozen bootstrap.

Unlike the native collection, this step requires no already constructed
source roster or release IDs. It never selects dependencies from discovery.
The original provider export and all exact response bytes are retained
privately, and the same request sequence reproduces offline.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_candidate_bootstrap as bootstrap
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_provider_collection as collection
from . import issue160_private_review_directory as private
from . import issue160_provider_roster as provider

SCHEMA = "issue160-bootstrap-provider-acquisition/1"
MANIFEST = "bootstrap-acquisition.json"
DERIVED = ("provider-export.json", "bootstrap-observation.json")
FLAGS = tuple(sorted(set(bootstrap.FLAGS) | set(collection.FLAGS)))
LIMITATIONS = (
    "Explicit independently frozen candidate and dependency boundaries precede the acquisition.",
    "Only fixed read-only provider and exact-attempt metadata endpoints are requested.",
    "Original provider responses are retained privately; no provider authenticity or listing atomicity is established.",
    "Provider or CI discrepancies cannot silently replace the frozen identities.",
    "The bootstrap observation is reproducible without a network request; local Git binding remains separate.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def collect(reader, plan, plan_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private bootstrap acquisition authorization required")
    spec = bootstrap.check_plan(plan, plan_pin)
    identity = spec["identity"]
    workflow = spec["workflow_id"]
    # Reuse the exact attempt and checkout checks, even though no native
    # source roster or release plan exists yet. The CI snapshot is retained
    # only as context, not a canonical acceptance observation.
    c = collection.Collector(reader)
    _, before = collection._ci_snapshot(c, "before", identity, workflow)
    checkout = collection._checkout(c, identity)
    exported = collection._provider_export(c, (row["number"] for row in spec["dependencies"]), identity)
    _, after = collection._ci_snapshot(c, "after", identity, workflow)
    export_pin = provider.export_pin(exported)
    observed = bootstrap.capture(plan, plan_pin, exported, export_pin, authorized=True)
    for name, value in (("provider-export.json", exported), ("bootstrap-observation.json", observed)):
        gate.require(name not in c.files, "unexpected bootstrap acquisition member")
        raw = gate.canonical(value) + b"\n"
        gate.require(len(raw) <= gate.MAX_DOC_BYTES, "derived bootstrap document exceeds limit")
        c.total += len(raw)
        gate.require(c.total <= collection.MAX_TOTAL, "bootstrap acquisition byte budget exceeded")
        c.files[name] = raw
    p = observed["payload"]
    delta = collection.exporter._delta(before, after)
    result = gate.seal(SCHEMA, {
        "bootstrap_plan_sha256": plan_pin, "identity": identity, "workflow_id": workflow,
        "checkout": checkout, "provider_export_sha256": export_pin,
        "bootstrap_observation_sha256": observed["sha256"],
        "proposal_available": p["proposal_available"], "proposal_blockers": p["proposal_blockers"],
        "unclassified_open_pr_count": p["unclassified_open_pr_count"],
        "canonical_provider_scope_blockers": p["canonical_provider_scope_blockers"],
        "ci_snapshot_delta": delta,
        "projected_ci_snapshots_identical": collection.exporter._stable(delta),
        "current_run_status": after["run"]["status"], "current_run_conclusion": after["run"]["conclusion"],
        "current_required_job_success_observed": all(row["required_success_observed"] for row in after["required_jobs"]),
        "request_count": len(c.requests), "requests": c.requests,
        "members": [{"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw)}
                    for name, raw in sorted(c.files.items())],
        "total_member_bytes": c.total, "local_git_binding_required": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) + 1 <= collection.MAX_MANIFEST,
                 "bootstrap acquisition manifest exceeds limit")
    return result, c.files


def prepare(directory, plan, plan_pin, *, reader=None, authorized=False,
            network_authorized=False, protected=(), timeout=collection.DEFAULT_TIMEOUT):
    gate.require(authorized is True and network_authorized is True,
                 "explicit private custody and network authorization required")
    bootstrap.check_plan(plan, plan_pin)
    root = private._location(directory, *protected)
    collection._timeout(timeout)
    result, files = collect(collection.GhReader(timeout) if reader is None else reader,
                            plan, plan_pin, authorized=True)
    collection._publish(root, result, files, manifest_name=MANIFEST)
    return result


def _inspect(directory, pin, plan, plan_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private bootstrap acquisition authorization required")
    value, files = collection._read(directory, pin, schema=SCHEMA, flags=FLAGS, manifest_name=MANIFEST)
    p = value["payload"]
    same(p["bootstrap_plan_sha256"], plan_pin, "bootstrap acquisition plan pin differs")
    reader = collection.RetainedReader(p["requests"], files)
    rebuilt, expected = collect(reader, plan, plan_pin, authorized=True)
    same(reader.position, len(reader.records), "unconsumed bootstrap acquisition request")
    same(rebuilt, value, "bootstrap acquisition does not reproduce")
    gate.require(files == expected, "bootstrap acquisition bytes do not reproduce")
    return rebuilt, expected


def inspect(directory, pin, plan, plan_pin, *, authorized=False):
    return _inspect(directory, pin, plan, plan_pin, authorized=authorized)[0]


def bind(repository, directory, pin, plan, plan_pin, *, authorized=False):
    """Use only the original independently verified acquisition bytes."""
    manifest, files = _inspect(directory, pin, plan, plan_pin, authorized=authorized)
    p = manifest["payload"]
    observed = bundle._json(files["bootstrap-observation.json"])
    exported = bundle._json(files["provider-export.json"])
    return bootstrap.bind(repository, observed, p["bootstrap_observation_sha256"],
                          plan, plan_pin, exported, p["provider_export_sha256"], authorized=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "inspect", "bind"))
    parser.add_argument("--plan", required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--repository")
    parser.add_argument("--output")
    parser.add_argument("--timeout-seconds", type=int, default=collection.DEFAULT_TIMEOUT)
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--confirm-network-get", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private bootstrap acquisition authorization required")
        plan = gate.read_json(args.plan)
        if args.action == "collect":
            gate.require(args.confirm_network_get and all(x is None for x in
                         (args.manifest_sha256, args.output, args.repository)),
                         "collect requires explicit network consent and new directory")
            value = prepare(args.directory, plan, args.plan_sha256, protected=(args.plan,),
                            authorized=True, network_authorized=True, timeout=args.timeout_seconds)
        else:
            gate.require(not args.confirm_network_get and args.manifest_sha256 and args.output,
                         "offline operation requires independent manifest pin and fresh output")
            gate.require(bool(args.repository) == (args.action == "bind"), "unexpected repository input")
            protected = (args.plan, args.directory) + ((args.repository,) if args.repository else ())
            target = bundle._target(args.output, *protected)
            if args.action == "inspect":
                value = inspect(args.directory, args.manifest_sha256, plan, args.plan_sha256, authorized=True)
            else:
                value = bind(args.repository, args.directory, args.manifest_sha256, plan,
                             args.plan_sha256, authorized=True)
            gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("bootstrap provider acquisition refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
