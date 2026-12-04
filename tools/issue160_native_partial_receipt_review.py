"""Native receipt review while a frozen candidate's matrix is incomplete.

Only separately retained artifact identities and archive digests may enter
the selected native replay. A later appearing archive is reported as an
unselected observation, never promoted into the frozen scope. The complete
historical review remains a separate six-archive operation.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_checkout_tree_receipts as receipts
from . import issue160_ci_pytest_matrix as tested
from . import issue160_dependency_branch_audit as audit
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_native_historical_receipt_review as historical
from . import issue160_payload_receipts as payload
from . import issue160_private_combined_replay as private
from . import issue160_private_provider_collection as collection
from . import issue160_release_evidence as release
from . import issue160_release_pin_reconciliation as pins

PLAN = "issue160-native-partial-receipt-plan/1"
REPORT = "issue160-native-partial-receipt-review/1"
BASE = ("original.zip", "citation.zip", "payload.zip")
ARCHIVES = historical.ARCHIVES
FLAGS = tuple(sorted(set(historical.FLAGS) | {
    "complete_original_archive_scope_replayed", "unselected_archive_receipts_replayed",
    "full_ci_accepted", "full_original_receipt_review_completed",
}))
LIMITATIONS = (
    "Only explicitly selected original artifact IDs and independently retained byte digests enter the frozen partial review.",
    "All three original installed/citation/payload archives are required; at least one original pytest environment is unselected.",
    "The canonical original private collection, exact native merge identity and independent source audit reproduce.",
    "Later available or unselected pytest archives are not interpreted by this selected receipt review.",
    "Native receipt consistency, job success and original release identity claims remain distinct.",
    "A partial review never establishes a complete matrix, full original receipt replay, independent release approval or clinical qualification.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _artifact_id(value):
    gate.require(type(value) is int and 0 < value < 2**63, "invalid original artifact ID")
    return value


def normalize_selection(value):
    gate.require(isinstance(value, dict) and set(BASE) <= set(value) < set(ARCHIVES),
                 "proper partial original archive roster required")
    rows, seen = {}, set()
    for name in ARCHIVES:
        if name not in value:
            continue
        row = gate.fields(value[name], ("artifact_id", "archive_sha256"))
        ident = _artifact_id(row["artifact_id"])
        gate.require(ident not in seen, "duplicate original artifact ID")
        seen.add(ident)
        rows[name] = {"artifact_id": ident, "archive_sha256": gate._digest(row["archive_sha256"])}
    return rows


PIN_FIELDS = ("collection_sha256", "core_ci_plan_sha256", "source_roster_sha256", "native_audit_sha256")


def freeze(collection_pin, ci_pin, roster_pin, native_audit_pin, selection):
    rows = normalize_selection(selection)
    return gate.seal(PLAN, {"collection_sha256": gate._digest(collection_pin),
        "core_ci_plan_sha256": gate._digest(ci_pin), "source_roster_sha256": gate._digest(roster_pin),
        "native_audit_sha256": gate._digest(native_audit_pin), "selected_archives": rows,
        "unselected_archives": [name for name in ARCHIVES if name not in rows],
        "private_custody_required": True, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(*(p[key] for key in PIN_FIELDS), p["selected_archives"]),
         "partial original receipt plan differs")
    return p


def _selected_files(selection, files, artifacts, identity):
    specs = {name: getter for name, _, _, getter in collection._artifact_specs(identity)}
    selected = {}
    for name, expected in selection.items():
        metadata = specs[name](artifacts, identity)
        gate.require(metadata is not None, "selected original artifact metadata unavailable")
        same({k: metadata[k] for k in ("artifact_id", "archive_sha256")}, expected,
             "selected artifact identity differs from retained commitment")
        gate.require(name in files, "selected original archive bytes unavailable")
        same(private._sha(files[name]), expected["archive_sha256"],
             "selected original archive bytes differ from retained commitment")
        selected[name] = files[name]
    return selected


def capture(repository, directory, plan, plan_pin, ci_plan, roster, *, authorized=False):
    gate.require(authorized is True, "explicit private partial receipt review authorization required")
    p = check_plan(plan, plan_pin)
    identity, frozen = collection._scope(ci_plan, p["core_ci_plan_sha256"], roster, p["source_roster_sha256"])
    same(frozen["candidate_commit"], identity["checkout_sha"], "partial review requires exact checkout source")
    git = gate.Git(repository)
    gate.require(git._run("rev-parse", "--is-shallow-repository") == b"false\n", "complete native history required")
    merge = independent.local_merge_identity(repository, identity)
    source = audit.capture(repository, roster, p["source_roster_sha256"])
    same(source["sha256"], p["native_audit_sha256"], "independently retained native source audit differs")
    tree = git.tree(identity["checkout_sha"])
    tree_pin = gate._tree_digest(tree)
    same(tree_pin, source["payload"]["candidate_tree_sha256"], "native checkout tree differs")
    retained, files = collection._inspect_files(directory, p["collection_sha256"], ci_plan,
        p["core_ci_plan_sha256"], roster, p["source_roster_sha256"], authorized=True)
    # Obtain canonical native CI snapshot before release-claim interpretation.
    _, retained_payload, raw_files, after, stable = pins._retained(directory, p["collection_sha256"],
        ci_plan, p["core_ci_plan_sha256"], roster, p["source_roster_sha256"])
    same(retained["payload"], retained_payload, "private collection changed during review")
    selected = _selected_files(p["selected_archives"], files, after["artifacts"], identity)
    gate.require(all(raw_files[name] == raw for name, raw in selected.items()),
                 "selected archive changed during review")
    # The canonical release claim parser only consumes the three BASE
    # archives. It never interprets pytest archives outside this scope.
    claims, native_files, native_after = pins._observation(directory, p["collection_sha256"], ci_plan,
        p["core_ci_plan_sha256"], roster, p["source_roster_sha256"])
    gate.require(all(native_files[name] == selected[name] for name in BASE),
                 "base archive changed during claim interpretation")
    same(native_after, after, "original CI snapshot changed during claim interpretation")
    q = claims["payload"]
    metadata = release.artifact_metadata(after["artifacts"], identity)
    docs = payload.read_archive(selected["payload.zip"], metadata["archive_sha256"])
    apps, sources = receipts._app_rows(tree, tree_pin, identity, docs)
    tests, paths = receipts._test_rows(tree, tree_pin, identity, selected, after["artifacts"], after["jobs"])
    apps = [{k: v for k, v in row.items() if k != "observed_release_id"} for row in apps]
    blockers = list(q["identity_reconciliation_blockers"])
    # Keep the canonical full-CI blockers verbatim in a separate field.
    # Only overall workflow completion and explicitly unselected pytest
    # job completion are outside the selected receipt reconciliation.
    original_ci_blockers = list(q["original_ci_observation_blockers"])
    outside_selected = {"workflow_success_not_observed"}
    outside_selected.update("required_job_success_not_observed:" + tested.job_name(version)
        for version in tested.VERSIONS if "pytest-" + version + ".zip" not in selected)
    blockers.extend("original_ci:" + label for label in original_ci_blockers if label not in outside_selected)
    for row in apps:
        if row["source_roster_matches_pinned_tree"] is not True:
            blockers.append("application_source_roster_unavailable:" + row["profile"])
        if row["reported_source_payload_matches"] is not True:
            blockers.append("application_source_payload_not_matched:" + row["profile"])
    environments = []
    for row in tests:
        member = "pytest-" + row["python_version"] + ".zip"
        chosen = member in selected
        if chosen:
            if row["tree_and_path_roster_match"] is not True:
                blockers.append("selected_pytest_receipt_unavailable:" + row["python_version"])
            if row["reported_job_success"] is not True:
                blockers.append("selected_pytest_job_success_not_observed:" + row["python_version"])
        else:
            gate.require(row["archive_available"] is False and row["receipt_sha256"] is None,
                         "unselected archive entered selected replay")
        environments.append({**row, "selected_for_native_receipt_replay": chosen,
            "original_archive_present_in_collection": member in files,
            "unselected_archive_present_but_not_replayed": not chosen and member in files})
    if not stable:
        blockers.append("retained_ci_snapshots_differ")
    result = gate.seal(REPORT, {"plan_sha256": plan_pin, "collection_sha256": p["collection_sha256"],
        "identity": identity, "native_audit_sha256": source["sha256"], "native_merge_identity": merge,
        "checkout_complete_tree_sha256": tree_pin, "checkout_leaf_path_count": len(tree),
        "selected_archive_count": len(selected), "selected_archive_byte_count": sum(map(len, selected.values())),
        "selected_archives": p["selected_archives"], "unselected_archives": p["unselected_archives"],
        "selected_archive_pins_matched": True, "original_collection_replayed": True,
        "native_release_claim_observation_sha256": claims["sha256"],
        "observed_release_claim_count": q["observed_claim_count"],
        "all_release_claims_complete_and_consistent": q["all_release_claims_complete_and_consistent"],
        "application_source_path_count": len(sources), "application_source_roster_sha256": gate.digest(sources),
        "tracked_test_path_count": len(paths), "tracked_test_path_roster_sha256": gate.digest(paths),
        "application_receipts": apps, "pytest_receipts": environments,
        "application_receipts_reconciled_count": sum(row["source_roster_matches_pinned_tree"] is True for row in apps),
        "selected_pytest_environment_count": sum(row["selected_for_native_receipt_replay"] for row in environments),
        "selected_pytest_receipts_reconciled_count": sum(row["tree_and_path_roster_match"] is True for row in environments),
        "reported_all_required_job_success": retained_payload["current_required_job_success_observed"],
        "provider_scope_blocker_count": len(q["provider_scope_blockers"]),
        "provider_scope_blockers_remain": bool(q["provider_scope_blockers"]),
        "original_full_ci_observation_blockers": original_ci_blockers,
        "selected_receipt_review_blockers": blockers,
        "selected_partial_receipts_reconciled": not blockers,
        "full_original_receipt_review_required_separately": True,
        "independent_release_approval_required_separately": True,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "partial review exceeds report budget")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private partial receipt review authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "native partial receipt review does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for field in PIN_FIELDS:
        parser.add_argument("--" + field.replace("_", "-"))
    for name in ("selection", "repository", "collection", "ci-plan", "roster", "plan", "plan-sha256",
                 "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private partial review authorization required")
        locations = (args.selection, args.repository, args.collection, args.ci_plan, args.roster, args.plan, args.report)
        output = private._target(args.output, *[x for x in locations if x is not None])
        supplied = [getattr(args, field) for field in PIN_FIELDS]
        if args.action == "freeze":
            gate.require(all(supplied) and args.selection and
                         all(x is None for x in (*locations[1:], args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained partial archive identities and source pins")
            result = freeze(*supplied, gate.read_json(args.selection))
        else:
            gate.require(all(x is None for x in supplied) and args.selection is None
                         and all(locations[1:6]) and args.plan_sha256, "exact original collection and plan required")
            inputs = (args.repository, args.collection, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.ci_plan), gate.read_json(args.roster))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained partial report and pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(output, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private native partial receipt review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
