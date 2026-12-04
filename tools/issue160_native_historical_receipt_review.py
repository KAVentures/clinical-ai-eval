"""Review the exact historical CI archives against native Git source.

This is deliberately not a combined release acceptance package: the
independently approved original core and signing release IDs are not
available. Native receipt parsers may observe self-reported claims,
but these claims never become operator approval or a release plan.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_checkout_tree_receipts as receipts
from . import issue160_ci_pytest_matrix as tested
from . import issue160_dependency_branch_audit as audit
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_payload_receipts as payload
from . import issue160_private_combined_replay as bundle
from . import issue160_private_provider_collection as collection
from . import issue160_release_evidence as release
from . import issue160_release_pin_reconciliation as pins

PLAN = "issue160-native-historical-receipt-plan/1"
REPORT = "issue160-native-historical-receipt-review/1"
ARCHIVES = ("original.zip", "citation.zip", "payload.zip", *("pytest-" + v + ".zip" for v in tested.VERSIONS))
FLAGS = tuple(sorted(set(receipts.FLAGS) | set(pins.FLAGS) | set(audit.FLAGS) | {
    "release_ids_independently_approved", "original_runner_authenticity_established",
    "full_ci_independently_executed", "independent_clinical_review_completed",
    "original_wheelhouse_bytes_replayed",
}))
LIMITATIONS = (
    "The canonical original private collection replays and all six independently retained archive byte commitments match.",
    "Exact native merge parent and tree associations and the independently pinned source audit reproduce.",
    "The canonical native installed/citation/payload parsers validate the observed release identity claims.",
    "Original release identity claims are not independently approved release IDs, and no canonical release plan is exported.",
    "The native application and minimized pytest source associations reproduce on exact original Git objects.",
    "Provider scope blockers, unavailable or unsuccessful execution observations remain distinct from receipt integrity.",
    "No original wheelhouse, original runner, raw JUnit execution, semantic review, clinical qualification or merge approval is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(collection_pin, ci_pin, roster_pin, native_audit_pin, archive_pins):
    gate.fields(archive_pins, ARCHIVES)
    values = {name: gate._digest(archive_pins[name]) for name in ARCHIVES}
    return gate.seal(PLAN, {"collection_sha256": gate._digest(collection_pin),
                            "core_ci_plan_sha256": gate._digest(ci_pin),
                            "source_roster_sha256": gate._digest(roster_pin),
                            "native_audit_sha256": gate._digest(native_audit_pin),
                            "independent_archive_sha256": values, "private_custody_required": True,
                            **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


PIN_FIELDS = ("collection_sha256", "core_ci_plan_sha256", "source_roster_sha256", "native_audit_sha256")


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(*(p[key] for key in PIN_FIELDS), p["independent_archive_sha256"]),
         "historical receipt review plan differs")
    return p


def capture(repository, directory, plan, plan_pin, ci_plan, roster, *, authorized=False):
    gate.require(authorized is True, "explicit private historical receipt review authorization required")
    p = check_plan(plan, plan_pin)
    identity, frozen = collection._scope(ci_plan, p["core_ci_plan_sha256"], roster, p["source_roster_sha256"])
    same(frozen["candidate_commit"], identity["checkout_sha"], "native receipt review must use exact checkout source")
    git = gate.Git(repository)
    gate.require(git._run("rev-parse", "--is-shallow-repository") == b"false\n",
                 "complete non-shallow local history required")
    merge = independent.local_merge_identity(repository, identity)
    observed = audit.capture(repository, roster, p["source_roster_sha256"])
    same(observed["sha256"], p["native_audit_sha256"], "independently retained native source audit differs")
    tree = git.tree(identity["checkout_sha"])
    tree_pin = gate._tree_digest(tree)
    same(tree_pin, observed["payload"]["candidate_tree_sha256"], "native receipt checkout tree differs")
    # Check every independently retained archive commitment before the
    # native release claims are interpreted. No receipt-derived pin may
    # replace a missing or incorrect independently retained archive pin.
    retained, files = collection._inspect_files(directory, p["collection_sha256"], ci_plan,
        p["core_ci_plan_sha256"], roster, p["source_roster_sha256"], authorized=True)
    for name in ARCHIVES:
        gate.require(name in files, "independently pinned original archive unavailable")
        same(bundle._sha(files[name]), p["independent_archive_sha256"][name],
             "original archive differs from independent historical byte pin")
    claims, native_files, after = pins._observation(directory, p["collection_sha256"], ci_plan,
         p["core_ci_plan_sha256"], roster, p["source_roster_sha256"])
    gate.require(all(native_files[name] == files[name] for name in ARCHIVES),
                 "original archive bytes changed during review")
    q = claims["payload"]
    same(q["identity"], identity, "historical release claims identity differs")
    metadata = release.artifact_metadata(after["artifacts"], identity)
    gate.require(metadata is not None, "original payload archive metadata unavailable")
    docs = payload.read_archive(files["payload.zip"], metadata["archive_sha256"])
    apps, sources = receipts._app_rows(tree, tree_pin, identity, docs)
    tests, paths = receipts._test_rows(tree, tree_pin, identity, files, after["artifacts"], after["jobs"])
    # The compact report deliberately excludes raw source, observed release
    # IDs, test names and original provider response contents.
    apps = [{k: v for k, v in row.items() if k != "observed_release_id"} for row in apps]
    blockers = list(q["identity_reconciliation_blockers"])
    blockers.extend("original_ci:" + label for label in q["original_ci_observation_blockers"])
    for row in apps:
        if row["source_roster_matches_pinned_tree"] is not True:
            blockers.append("application_source_roster_unavailable:" + row["profile"])
        if row["reported_source_payload_matches"] is not True:
            blockers.append("application_source_payload_not_matched:" + row["profile"])
    for row in tests:
        if row["tree_and_path_roster_match"] is not True:
            blockers.append("pytest_tree_receipt_unavailable:" + row["python_version"])
        if row["reported_job_success"] is not True:
            blockers.append("pytest_job_success_not_observed:" + row["python_version"])
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "collection_sha256": p["collection_sha256"], "identity": identity,
        "native_audit_sha256": observed["sha256"], "native_merge_identity": merge,
        "checkout_complete_tree_sha256": tree_pin, "checkout_leaf_path_count": len(tree),
        "original_archive_count": len(ARCHIVES), "independent_archive_sha256": p["independent_archive_sha256"],
        "original_archive_byte_count": sum(len(files[name]) for name in ARCHIVES),
        "original_collection_replayed": True, "all_independent_archive_pins_matched": True,
        "native_release_claim_observation_sha256": claims["sha256"],
        "observed_release_claim_count": q["observed_claim_count"],
        "release_profile_state_counts": q["profile_state_counts"],
        "all_release_claims_complete_and_consistent": q["all_release_claims_complete_and_consistent"],
        "application_source_path_count": len(sources), "application_source_roster_sha256": gate.digest(sources),
        "tracked_test_path_count": len(paths), "tracked_test_path_roster_sha256": gate.digest(paths),
        "application_receipts": apps, "pytest_receipts": tests,
        "application_receipts_reconciled_count": sum(row["source_roster_matches_pinned_tree"] is True for row in apps),
        "pytest_receipts_reconciled_count": sum(row["tree_and_path_roster_match"] is True for row in tests),
        "reported_all_required_job_success": retained["payload"]["current_required_job_success_observed"],
        "provider_scope_blocker_count": len(q["provider_scope_blockers"]),
        "provider_scope_blockers_remain": bool(q["provider_scope_blockers"]),
        "receipt_review_blockers": blockers,
        "all_selected_native_receipts_reconciled": not blockers,
        "independent_release_approval_required_separately": True,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "historical receipt review exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private historical receipt review authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "native historical receipt review does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for field in PIN_FIELDS:
        parser.add_argument("--" + field.replace("_", "-"))
    for name in ("archive-pins", "repository", "collection", "ci-plan", "roster", "plan", "plan-sha256",
                 "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private historical receipt review authorization required")
        locations = (args.archive_pins, args.repository, args.collection, args.ci_plan, args.roster, args.plan, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        pins = [getattr(args, field) for field in PIN_FIELDS]
        if args.action == "freeze":
            gate.require(all(pins) and args.archive_pins and
                         all(x is None for x in (*locations[1:], args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained archive and native source pins")
            result = freeze(*pins, gate.read_json(args.archive_pins))
        else:
            gate.require(all(x is None for x in pins) and args.archive_pins is None and
                         all(locations[1:6]) and args.plan_sha256,
                         "capture and verify require original native collection and local Git")
            inputs = (args.repository, args.collection, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.ci_plan), gate.read_json(args.roster))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained historical review pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private native historical receipt review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
