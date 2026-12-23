"""Reconcile a frozen partial native receipt review with the completed attempt.

This does not replay the earlier temporary collection, which is unavailable.
The earlier minimized envelope is independently pinned. The current complete
native report is independently replayed from the exact complete collection
and native Git history. Earlier and current provider scope are not interchangeable.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_ci_evidence as ci
from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_dependency_branch_audit as audit
from . import issue160_native_historical_receipt_review as historical
from . import issue160_native_partial_receipt_review as partial
from . import issue160_private_combined_replay as private
from . import issue160_release_pin_reconciliation as pins

PLAN = "issue160-partial-full-receipt-transition-plan/1"
REPORT = "issue160-partial-full-receipt-transition/1"
ARCHIVES = historical.ARCHIVES
FLAGS = tuple(sorted(set(partial.FLAGS) | set(historical.FLAGS) | {
    "prior_raw_collection_replayed", "provider_scope_resolution_established",
    "full_ci_independently_reproduced", "independent_review_completed",
}))
LIMITATIONS = (
    "Earlier minimized native partial receipt envelope is independently pinned; its original raw collection is not replayed.",
    "Current complete six-archive native review is independently replayed against original Git history and current private collection.",
    "All earlier selected artifact IDs and byte digests must match the independently retained complete artifact roster.",
    "All selected original application and pytest receipt commitments and source denominators remain exact.",
    "Previously unselected receipt observations are distinct from earlier absent or zero-test observations.",
    "Full workflow status, receipt integrity and provider scope blockers are distinct; a provider blocker count change is not resolution evidence.",
    "Original release identity claims, wheelhouse, independent clinical/security review and merge authorization remain separate.",
)
COMMON = ("identity", "native_audit_sha256", "native_merge_identity", "checkout_complete_tree_sha256",
          "checkout_leaf_path_count", "application_source_path_count", "application_source_roster_sha256",
          "tracked_test_path_count", "tracked_test_path_roster_sha256")
SELECTED_TEST_FIELDS = ("python_version", "job_name", "archive_sha256", "receipt_sha256",
    "report_format", "reported_case_count", "reported_outcome_counts", "event_kind_outcome_counts",
    "tree_and_path_roster_match", "selected_test_paths_with_reported_cases",
    "selected_test_paths_without_reported_cases")


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def normalize_spec(value):
    gate.fields(value, ("ci_plan", "ci_plan_sha256", "source_roster_sha256",
                        "native_audit_sha256", "selected_archives"))
    plan = value["ci_plan"]
    same(ci.pin_plan(plan), gate._digest(value["ci_plan_sha256"]), "complete CI plan pin differs")
    same(plan["identity"]["repository"], audit.REPOSITORY, "wrong historical repository")
    rows = value["selected_archives"]
    gate.fields(rows, ARCHIVES)
    out, seen = {}, set()
    for name in ARCHIVES:
        row = gate.fields(rows[name], ("artifact_id", "archive_sha256"))
        ident = partial._artifact_id(row["artifact_id"])
        gate.require(ident not in seen, "duplicate original artifact ID")
        seen.add(ident)
        out[name] = {"artifact_id": ident, "archive_sha256": gate._digest(row["archive_sha256"])}
    return {"ci_plan": plan, "ci_plan_sha256": value["ci_plan_sha256"],
            "source_roster_sha256": gate._digest(value["source_roster_sha256"]),
            "native_audit_sha256": gate._digest(value["native_audit_sha256"]),
            "selected_archives": out}


def _partial(value, pin, spec):
    p = gate.open_envelope(value, partial.REPORT, pin)
    gate.require(all(p[key] is False for key in partial.FLAGS), "earlier partial report claims unestablished authority")
    gate.require(p["closed_requirement_count"] == 0 and p["private_custody_required"] is True
                 and p["full_original_receipt_review_required_separately"] is True,
                 "earlier partial report lacks required review boundaries")
    same(p["identity"], spec["ci_plan"]["identity"], "prior original CI identity differs")
    same(p["native_audit_sha256"], spec["native_audit_sha256"], "prior native source audit differs")
    selected = partial.normalize_selection(p["selected_archives"])
    same({name: spec["selected_archives"][name] for name in selected}, selected,
         "prior selected artifact commitment differs from complete roster")
    missing = [name for name in ARCHIVES if name not in selected]
    same(p["unselected_archives"], missing, "prior unselected roster differs")
    same(p["selected_archive_count"], len(selected), "prior selected archive denominator differs")
    gate.require(p["selected_archive_pins_matched"] is True and p["original_collection_replayed"] is True,
                 "prior original partial bytes not observed")
    gate.require(p["selected_partial_receipts_reconciled"] is True
                 and p["selected_receipt_review_blockers"] == [],
                 "prior selected receipt review not positive")
    same(p["application_receipts_reconciled_count"], 2, "prior application receipt denominator differs")
    n = len(selected)-len(partial.BASE)
    same(p["selected_pytest_environment_count"], n, "prior selected pytest denominator differs")
    same(p["selected_pytest_receipts_reconciled_count"], n, "prior reconciled pytest denominator differs")
    gate.require(p["all_release_claims_complete_and_consistent"] is True and p["observed_release_claim_count"] == 6,
                 "prior release claims not complete")
    _test_index(p["pytest_receipts"], selected)
    _app_index(p["application_receipts"])
    return p


def freeze(prior, prior_pin, spec, spec_pin):
    s = normalize_spec(spec)
    same(gate.digest(s), gate._digest(spec_pin), "complete original specification pin differs")
    p = _partial(prior, prior_pin, s)
    return gate.seal(PLAN, {"prior_report_sha256": prior_pin, "complete_spec": s,
        "complete_spec_sha256": spec_pin, "prior_selected_archives": p["selected_archives"],
        "newly_selected_archives": p["unselected_archives"], "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(value, pin, prior):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(prior, p["prior_report_sha256"], p["complete_spec"], p["complete_spec_sha256"]),
         "partial-to-complete transition plan differs")
    return p


def _app_index(rows):
    gate.require(isinstance(rows, list) and len(rows) == 2, "two application observations required")
    result = {}
    for row in rows:
        profile = row["profile"]
        gate.require(profile in ("core", "signing") and profile not in result, "invalid application profile")
        gate.require(row["receipt_available"] is True and row["source_roster_matches_pinned_tree"] is True,
                     "application receipt source association unavailable")
        gate._digest(row["receipt_sha256"])
        result[profile] = row
    return result


def _test_index(rows, selected):
    gate.require(isinstance(rows, list) and len(rows) == len(tested.VERSIONS),
                 "exact Python environment roster required")
    result = {}
    for row in rows:
        version = row["python_version"]
        gate.require(version in tested.VERSIONS and version not in result, "duplicate or unknown Python environment")
        same(row["job_name"], tested.job_name(version), "Python job name differs")
        name = "pytest-" + version + ".zip"
        chosen = name in selected
        if "selected_for_native_receipt_replay" in row:
            same(row["selected_for_native_receipt_replay"], chosen, "earlier pytest selection differs")
        if chosen:
            gate.require(row["archive_available"] is True and row["artifact_metadata_available"] is True
                         and row["tree_and_path_roster_match"] is True,
                         "selected pytest receipt unavailable")
            same(row["archive_sha256"], selected[name]["archive_sha256"], "pytest archive commitment differs")
            gate._digest(row["receipt_sha256"])
            gate.require(type(row["reported_case_count"]) is int and row["reported_case_count"] >= 0,
                         "invalid selected pytest denominator")
        else:
            for field in ("archive_sha256", "receipt_sha256", "reported_case_count", "reported_outcome_counts",
                          "tree_and_path_roster_match", "selected_test_paths_with_reported_cases",
                          "selected_test_paths_without_reported_cases"):
                same(row[field], None, "unselected environment was interpreted")
            same(row["archive_available"], False, "unselected archive was interpreted")
        result[version] = row
    return result


def _complete(repository, directory, full_plan, full_report, full_pin, spec, ci_plan, roster):
    same(ci_plan, spec["ci_plan"], "supplied complete CI plan differs")
    same(audit.pin_roster(roster), spec["source_roster_sha256"], "supplied native roster differs")
    fp = historical.check_plan(full_plan, full_plan["sha256"])
    for key in ("core_ci_plan_sha256", "source_roster_sha256", "native_audit_sha256"):
        expected = spec["ci_plan_sha256"] if key == "core_ci_plan_sha256" else spec[key]
        same(fp[key], expected, "complete historical review plan differs: " + key)
    same(fp["independent_archive_sha256"], {k: v["archive_sha256"] for k, v in spec["selected_archives"].items()},
         "complete historical archive pins differ")
    replayed = historical.verify(full_report, full_pin, repository, directory, full_plan,
                                  full_plan["sha256"], ci_plan, roster, authorized=True)
    identity, retained, files, after, stable = pins._retained(directory, fp["collection_sha256"], ci_plan,
        fp["core_ci_plan_sha256"], roster, fp["source_roster_sha256"])
    same(identity, ci_plan["identity"], "complete collection identity differs")
    selected = partial._selected_files(spec["selected_archives"], files, after["artifacts"], identity)
    same(set(selected) == set(ARCHIVES), True, "complete original archive roster differs")
    same(retained["current_required_job_success_observed"], replayed["payload"]["reported_all_required_job_success"],
         "complete native job status differs from retained collection")
    return replayed["payload"], stable


def capture(repository, directory, plan, plan_pin, prior, full_plan, full_report, full_pin,
            ci_plan, roster, *, authorized=False):
    gate.require(authorized is True, "explicit private transition review authorization required")
    p = check_plan(plan, plan_pin, prior)
    spec = p["complete_spec"]
    a = _partial(prior, p["prior_report_sha256"], spec)
    b, stable = _complete(repository, directory, full_plan, full_report, full_pin, spec, ci_plan, roster)
    for field in COMMON:
        same(a[field], b[field], "same-attempt native source or roster changed: " + field)
    gate.require(b["all_independent_archive_pins_matched"] is True and b["original_archive_count"] == len(ARCHIVES)
                 and b["original_collection_replayed"] is True, "complete native archive observation not established")
    gate.require(all(b[key] is False for key in historical.FLAGS), "complete review claims unestablished authority")
    gate.require(a["collection_sha256"] != b["collection_sha256"], "distinct collection observations required")
    old_apps, new_apps = _app_index(a["application_receipts"]), _app_index(b["application_receipts"])
    app_rows = []
    for profile in ("core", "signing"):
        same(old_apps[profile], new_apps[profile], "earlier application receipt changed")
        app_rows.append({"profile": profile, "receipt_sha256": new_apps[profile]["receipt_sha256"],
                         "exact_earlier_receipt_preserved": True})
    old_tests = _test_index(a["pytest_receipts"], p["prior_selected_archives"])
    new_tests = _test_index(b["pytest_receipts"], spec["selected_archives"])
    test_rows = []
    for version in tested.VERSIONS:
        x, y = old_tests[version], new_tests[version]
        selected = "pytest-" + version + ".zip" in p["prior_selected_archives"]
        if selected:
            same({key: x[key] for key in SELECTED_TEST_FIELDS},
                 {key: y[key] for key in SELECTED_TEST_FIELDS}, "earlier selected pytest receipt changed")
        test_rows.append({"python_version": version, "previously_selected": selected,
            "state": "earlier_selected_receipt_preserved" if selected else "newly_selected_receipt_reconciled",
            "previous_job_success_observed": x["reported_job_success"],
            "current_job_success_observed": y["reported_job_success"],
            "previous_reported_case_count": x["reported_case_count"],
            "current_reported_case_count": y["reported_case_count"],
            "current_receipt_sha256": y["receipt_sha256"],
            "current_archive_sha256": y["archive_sha256"],
            "current_outcome_counts": y["reported_outcome_counts"],
            "current_event_kind_outcome_counts": y["event_kind_outcome_counts"]})
    blockers = list(b["receipt_review_blockers"])
    if not stable:
        blockers.append("current_collection_snapshots_differ")
    if not b["reported_all_required_job_success"]:
        blockers.append("current_full_ci_success_not_observed")
    if not b["all_release_claims_complete_and_consistent"]:
        blockers.append("current_release_claims_inconsistent")
    return gate.seal(REPORT, {"plan_sha256": plan_pin, "prior_report_sha256": p["prior_report_sha256"],
        "current_full_report_sha256": full_pin, "current_full_plan_sha256": full_plan["sha256"],
        "identity": b["identity"], "native_audit_sha256": b["native_audit_sha256"],
        "checkout_complete_tree_sha256": b["checkout_complete_tree_sha256"],
        "previous_collection_sha256": a["collection_sha256"], "current_collection_sha256": b["collection_sha256"],
        "prior_selected_archive_count": a["selected_archive_count"], "current_selected_archive_count": b["original_archive_count"],
        "preserved_archive_count": len(p["prior_selected_archives"]),
        "newly_selected_archive_count": len(p["newly_selected_archives"]),
        "all_earlier_selected_archive_commitments_preserved": True,
        "all_complete_archive_ids_and_byte_pins_matched": True,
        "application_receipts": app_rows, "pytest_receipts": test_rows,
        "previous_reported_all_required_job_success": a["reported_all_required_job_success"],
        "current_reported_all_required_job_success": b["reported_all_required_job_success"],
        "previous_full_ci_blockers": a["original_full_ci_observation_blockers"],
        "current_native_receipt_blockers": b["receipt_review_blockers"],
        "previous_provider_scope_blocker_count": a["provider_scope_blocker_count"],
        "current_provider_scope_blocker_count": b["provider_scope_blocker_count"],
        "current_provider_scope_blockers_remain": b["provider_scope_blockers_remain"],
        "provider_scope_count_delta_not_resolution": True,
        "complete_selected_native_transition_observed": not blockers,
        "transition_blockers": blockers,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def verify(value, pin, *inputs, authorized=False):
    gate.open_envelope(value, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(value, result, "partial-to-complete transition does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for name in ("prior", "prior-sha256", "spec", "spec-sha256", "plan", "plan-sha256",
                 "repository", "collection", "full-plan", "full-report", "full-report-sha256",
                 "ci-plan", "roster", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody and args.prior, "explicit private transition review required")
        locations = (args.prior, args.spec, args.plan, args.repository, args.collection, args.full_plan,
                     args.full_report, args.ci_plan, args.roster, args.report)
        output = private._target(args.output, *[x for x in locations if x is not None])
        prior = gate.read_json(args.prior)
        if args.action == "freeze":
            gate.require(args.prior_sha256 and args.spec and args.spec_sha256
                         and all(x is None for x in (*locations[2:], args.plan_sha256,
                                                     args.full_report_sha256, args.report_sha256)),
                         "freeze requires only prior and complete specification pins")
            result = freeze(prior, args.prior_sha256, gate.read_json(args.spec), args.spec_sha256)
        else:
            gate.require(all(locations[2:9]) and args.plan_sha256 and args.full_report_sha256
                         and all(x is None for x in (args.prior_sha256, args.spec, args.spec_sha256)),
                         "capture requires exact native complete review and earlier retained envelope")
            values = (args.repository, args.collection, gate.read_json(args.plan), args.plan_sha256, prior,
                      gate.read_json(args.full_plan), gate.read_json(args.full_report), args.full_report_sha256,
                      gate.read_json(args.ci_plan), gate.read_json(args.roster))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*values, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained transition report and pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *values, authorized=True)
        gate.write_json(output, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private partial-to-complete native receipt transition refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
