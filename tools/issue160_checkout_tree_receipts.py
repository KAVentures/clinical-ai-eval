"""Bind exact CI receipts to a cryptographically reconstructed checkout tree.

This companion uses the native payload and minimized pytest validators
on the complete tree represented by an independently pinned Git tree
OID. It is not a substitute for native local Git replay: the association
of that OID with the actual merge commit and ancestry, original runner,
blob contents and independent release approval remain separate.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_ci_evidence as ci
from . import issue160_ci_provider_export as exporter
from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as capability
from . import issue160_payload_receipts as payload
from . import issue160_private_combined_replay as bundle
from . import issue160_private_provider_collection as collection
from . import issue160_provider_tree_proof as proof
from . import issue160_release_evidence as release

PLAN = "issue160-checkout-tree-receipt-plan/1"
REPORT = "issue160-checkout-tree-receipt-review/1"
FLAGS = tuple(sorted(set(collection.FLAGS) | set(proof.FLAGS) | {
    "original_wheel_bytes_independently_read", "independent_release_approval_established",
    "full_repository_ci_independently_replayed", "complete_test_coverage_established",
    "raw_junit_independently_replayed", "source_blob_contents_verified",
}))
LIMITATIONS = (
    "The independently retained core CI plan binds the expected checkout tree OID.",
    "The complete recursive export reproduces that OID using native Git tree serialization.",
    "The original private provider collection and exact archive bytes independently reproduce.",
    "Application source roster/blob IDs and minimized pytest denominators are compared with the reconstructed flat tree.",
    "Release IDs in payload receipts are validated as claims, not used as independent release approvals.",
    "The native local commit, ancestry, wheelhouse, installed-runtime and original JUnit replay remain separate.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(collection_pin, core_ci_plan_pin, roster_pin, tree_export_pin, tree_proof_pin):
    return gate.seal(PLAN, {
        "collection_sha256": gate._digest(collection_pin), "core_ci_plan_sha256": gate._digest(core_ci_plan_pin),
        "source_roster_sha256": gate._digest(roster_pin), "tree_export_sha256": gate._digest(tree_export_pin),
        "tree_proof_sha256": gate._digest(tree_proof_pin), "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


PIN_FIELDS = ("collection_sha256", "core_ci_plan_sha256", "source_roster_sha256", "tree_export_sha256",
              "tree_proof_sha256")


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, (*PIN_FIELDS, "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(*(p[key] for key in PIN_FIELDS)), "checkout tree receipt plan differs")
    return p


def _paths(tree):
    paths = {}
    for path, entry in sorted(tree.items()):
        if path.startswith("tests_unit/") and path.endswith(".py"):
            paths[path] = capability._artifact_status(entry)
            gate.require(len(paths) <= tested.junit.cap_test_limit(), "tracked test path roster exceeds limit")
    gate.require(bool(paths), "no tracked test source paths observed")
    return paths


def _app_rows(tree, tree_pin, identity, documents):
    expected = payload.app.expected_sources(tree)
    rows = []
    for profile in payload.PROFILES:
        document = documents.get(profile + "-application.json")
        if document is None:
            rows.append({"profile": profile, "receipt_available": False, "receipt_sha256": None,
                         "observed_release_id": None, "source_path_count": None,
                         "source_roster_sha256": None, "source_roster_matches_pinned_tree": None,
                         "reported_source_payload_matches": None, "reported_installed_payload_matches": None})
            continue
        claim = gate.open_envelope(document, payload.app.SCHEMA, document["sha256"])
        observed_id = gate._digest(claim["release_id"])
        checked = payload.validate_application(document, identity["checkout_sha"], observed_id)
        gate.require(all(checked[flag] is False for flag in payload.app.FLAGS),
                     "application receipt claims unestablished authority")
        same(checked["source_tree_sha256"], tree_pin, "application receipt complete tree differs")
        declared = {row["path"]: row["source"] for row in checked["source_rows"] if row["source"] is not None}
        same(declared, expected, "application receipt source roster or blob IDs differ from pinned tree")
        rows.append({"profile": profile, "receipt_available": True, "receipt_sha256": document["sha256"],
                     "observed_release_id": observed_id, "source_path_count": len(expected),
                     "source_roster_sha256": gate.digest(expected), "source_roster_matches_pinned_tree": True,
                     "reported_source_payload_matches": checked["source_payload_matches"],
                     "reported_installed_payload_matches": checked["installed_stable_payload_matches"]})
    return rows, expected


def _test_rows(tree, tree_pin, identity, files, artifacts, jobs):
    paths = _paths(tree)
    states = {row["name"]: row for row in ci._jobs(jobs, identity)}
    rows = []
    for version in tested.VERSIONS:
        job = states[tested.job_name(version)]
        raw = files.get("pytest-" + version + ".zip")
        metadata = tested._metadata(artifacts, identity, version)
        row = {"python_version": version, "job_name": tested.job_name(version),
               "reported_job_success": job["required_success_observed"],
               "artifact_metadata_available": metadata is not None,
               "archive_available": raw is not None, "archive_sha256": None, "receipt_sha256": None,
               "tree_and_path_roster_match": None, "report_format": None, "reported_case_count": None,
               "reported_outcome_counts": None, "event_kind_outcome_counts": None,
               "selected_test_paths_with_reported_cases": None, "selected_test_paths_without_reported_cases": None,
               "test_execution_independently_verified": False}
        if raw is not None:
            gate.require(metadata is not None, "retained pytest archive lacks exact provider metadata")
            receipt = tested._archive(raw, metadata["archive_sha256"])
            observed = tested._receipt(receipt, identity, version, tree_pin, paths)
            summary = observed["summary"]
            row.update(archive_sha256=metadata["archive_sha256"], receipt_sha256=receipt["sha256"],
                       tree_and_path_roster_match=True, report_format=tested.receipt_format(observed),
                       reported_case_count=summary["reported_case_count"],
                       reported_outcome_counts=summary["reported_outcome_counts"],
                       event_kind_outcome_counts=observed.get("event_kind_outcome_counts"),
                       selected_test_paths_with_reported_cases=summary["selected_test_paths_with_reported_cases"],
                       selected_test_paths_without_reported_cases=summary["selected_test_paths_without_reported_cases"])
        rows.append(row)
    return rows, paths


def capture(directory, plan, plan_pin, ci_plan, roster, tree_export, tree_proof, *, authorized=False):
    gate.require(authorized is True, "explicit private checkout tree receipt authorization required")
    p = check_plan(plan, plan_pin)
    identity = ci._pinned(ci_plan, p["core_ci_plan_sha256"])
    gate.open_envelope(tree_proof, proof.SCHEMA, p["tree_proof_sha256"])
    rebuilt, tree = proof.reconstruct(tree_export, identity["checkout_tree_sha"], input_pin=p["tree_export_sha256"])
    same(rebuilt, tree_proof, "retained checkout tree proof does not reproduce")
    tree_pin = rebuilt["payload"]["complete_flat_tree_sha256"]
    retained, files = collection._inspect_files(directory, p["collection_sha256"], ci_plan,
                                                p["core_ci_plan_sha256"], roster, p["source_roster_sha256"],
                                                authorized=True)
    observed = retained["payload"]
    same(observed["identity"], identity, "retained collection identity differs")
    export = bundle._json(files["ci-export-input.json"])
    same(exporter.input_pin(export), observed["ci_export_input_sha256"], "retained CI export differs")
    after = exporter._snapshot(export["after"], identity, ci_plan["workflow_id"])
    artifacts, jobs = after["artifacts"], after["jobs"]
    raw = files.get("payload.zip")
    docs = {}
    if raw is not None:
        metadata = release.artifact_metadata(artifacts, identity)
        gate.require(metadata is not None, "retained payload lacks exact provider metadata")
        docs = payload.read_archive(raw, metadata["archive_sha256"])
    apps, sources = _app_rows(tree, tree_pin, identity, docs)
    # Validate all supplied dependency receipts too; this is deliberately
    # not a release approval nor a comparison of dependency wheels to Git.
    for profile in payload.PROFILES:
        name = profile + "-dependencies.json"
        if name in docs:
            claim = gate.open_envelope(docs[name], payload.dep.SCHEMA, docs[name]["sha256"])
            checked = payload.validate_dependencies(docs[name], identity["checkout_sha"], gate._digest(claim["release_id"]))
            gate.require(all(checked[key] is False for key in payload.dep.FLAGS),
                         "dependency receipt claims unestablished authority")
    tests, paths = _test_rows(tree, tree_pin, identity, files, artifacts, jobs)
    blockers = []
    if not observed["projected_ci_snapshots_identical"]:
        blockers.append("retained_ci_snapshots_differ")
    for row in apps:
        if not row["receipt_available"]:
            blockers.append("application_receipt_unavailable:" + row["profile"])
        elif row["reported_source_payload_matches"] is not True:
            blockers.append("reported_source_payload_mismatch:" + row["profile"])
    for row in tests:
        if not row["archive_available"]:
            blockers.append("pytest_receipt_unavailable:" + row["python_version"])
        if not row["reported_job_success"]:
            blockers.append("pytest_job_success_not_observed:" + row["python_version"])
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "collection_sha256": p["collection_sha256"], "tree_proof_sha256": p["tree_proof_sha256"],
        "identity": identity, "checkout_tree_oid": identity["checkout_tree_sha"],
        "checkout_complete_tree_sha256": tree_pin, "checkout_leaf_path_count": len(tree),
        "application_source_path_count": len(sources), "application_source_roster_sha256": gate.digest(sources),
        "tracked_test_path_count": len(paths), "tracked_test_path_roster_sha256": gate.digest(paths),
        "application_receipts": apps, "pytest_receipts": tests,
        "application_receipts_reconciled_count": sum(row["source_roster_matches_pinned_tree"] is True for row in apps),
        "pytest_receipts_reconciled_count": sum(row["tree_and_path_roster_match"] is True for row in tests),
        "ci_snapshot_stable": observed["projected_ci_snapshots_identical"],
        "provider_scope_blockers": observed["provider_scope_blockers"],
        "checkout_tree_receipt_blockers": blockers,
        "all_selected_checkout_tree_receipts_reconciled": not blockers,
        "original_collection_replayed": True, "tree_object_hashes_reproduced": True,
        "native_commit_and_ancestry_binding_required_separately": True,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "checkout tree receipt review exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private checkout tree receipt authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "checkout tree receipt review does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in PIN_FIELDS:
        parser.add_argument("--" + name.replace("_", "-"))
    for name in ("collection", "ci-plan", "roster", "tree-export", "tree-proof", "plan", "plan-sha256",
                 "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private checkout tree receipt authorization required")
        locations = (args.collection, args.ci_plan, args.roster, args.tree_export, args.tree_proof, args.plan, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        pins = [getattr(args, name) for name in PIN_FIELDS]
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in (*locations, args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained input pins")
            result = freeze(*pins)
        else:
            gate.require(all(x is None for x in pins) and all(locations[:6]) and args.plan_sha256,
                         "capture and verify require exact original collection, tree and proof")
            inputs = (args.collection, gate.read_json(args.plan), args.plan_sha256, gate.read_json(args.ci_plan),
                      gate.read_json(args.roster), gate.read_json(args.tree_export), gate.read_json(args.tree_proof))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained checkout tree review pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private checkout tree receipt review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
