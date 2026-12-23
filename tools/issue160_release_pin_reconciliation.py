"""Inspect and reconcile exact release IDs from a private retained CI collection.

Observed receipt claims are not independently approved release IDs. The
first operation replays collection custody and validates every supplied
receipt without selecting an approval. A separate frozen operator plan
must supply both independently retained IDs. Only an exact, complete,
consistent observation can generate a canonical citation CI plan.
Neither action authenticates the runner, authorizes release or executes
candidate code.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_ci_evidence as ci
from . import issue160_ci_provider_export as exporter
from . import issue160_citation_ci_evidence as citation
from . import issue160_integration_gate as gate
from . import issue160_payload_receipts as payload
from . import issue160_private_combined_replay as bundle
from . import issue160_private_provider_collection as collection
from . import issue160_release_evidence as release

OBSERVATION = "issue160-release-pin-observation/1"
PLAN = "issue160-release-pin-reconciliation-plan/1"
REPORT = "issue160-release-pin-reconciliation/1"
PROFILES = payload.PROFILES
ORIGINS = ("installed_signing", "citation_core", *payload.REPORT_NAMES)
STATES = ("consistent_complete", "consistent_incomplete", "conflicting", "not_observed")
FLAGS = tuple(sorted(set(collection.FLAGS) | set(exporter.FLAGS) | set(release.FLAGS) | {
    "release_ids_independently_approved_by_software", "release_ids_inferred_as_approval",
    "wheelhouse_bytes_independently_reproduced", "release_identity_attested",
    "clinical_qualification_established", "historical_release_approval_transferred",
}))
LIMITATIONS = (
    "Release IDs observed in retained receipts are untrusted claims, not independent approvals.",
    "Original provider collection and exact archive byte commitments reproduce; this is not historical runner attestation.",
    "Every supplied original, citation and application/dependency receipt is validated by its native bounded parser.",
    "Missing claims, within-profile disagreement and core/signing ID collisions remain explicit.",
    "Only stable CI metadata and complete consistent claims matching independently supplied operator pins can yield a canonical citation plan.",
    "The canonical plan is an evidence input, not approval of software, wheelhouse or clinical deployment.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _origin(origin, profile, artifact_member, archive_pin, report=None, claim=None):
    if report is None:
        gate.require(claim is None, "absent receipt cannot assert a release identity")
    else:
        gate.require(isinstance(report, dict) and isinstance(claim, dict), "bounded native receipt required")
        gate._digest(report["sha256"])
        gate._digest(claim["release_id"])
        gate._oid(claim["source_commit"], "sha1")
    return {
        "origin": origin, "profile": profile, "artifact_member": artifact_member,
        "archive_sha256": archive_pin, "receipt_sha256": None if report is None else report["sha256"],
        "observed_release_id": None if claim is None else claim["release_id"],
        "observed_source_commit": None if claim is None else claim["source_commit"],
        "observed_version": None if claim is None else claim.get("version"),
        "receipt_available": report is not None, "independent_approval_established": False,
    }


def _retained(directory, collection_pin, ci_plan, ci_pin, roster, roster_pin):
    identity = ci._pinned(ci_plan, ci_pin)
    captured, files = collection._inspect_files(directory, collection_pin, ci_plan, ci_pin,
                                                roster, roster_pin, authorized=True)
    p = captured["payload"]
    same(p["identity"], identity, "collection and release observation identities differ")
    raw = bundle._json(files["ci-export-input.json"])
    same(exporter.input_pin(raw), p["ci_export_input_sha256"], "collection CI export commitment differs")
    before = exporter._snapshot(raw["before"], identity, ci_plan["workflow_id"])
    after = exporter._snapshot(raw["after"], identity, ci_plan["workflow_id"])
    delta = exporter._delta(before, after)
    same(delta, p["ci_snapshot_delta"], "retained collection snapshot delta differs")
    stable = exporter._stable(delta)
    same(stable, p["projected_ci_snapshots_identical"], "retained snapshot stability differs")
    return identity, p, files, after, stable


def _archive(files, artifacts, identity, member, getter):
    raw = files.get(member)
    if raw is None:
        return None, None
    linked = getter(artifacts, identity)
    gate.require(linked is not None, "retained archive lacks exact provider metadata")
    digest = linked["archive_sha256"]
    same(bundle._sha(raw), digest, "retained archive digest differs")
    return raw, digest


def _claims(identity, ci_plan, ci_pin, files, after):
    artifacts, jobs, run = (after[key] for key in ("artifacts", "jobs", "run"))
    original, original_pin = _archive(files, artifacts, identity, "original.zip", ci._artifact)
    new, new_pin = _archive(files, artifacts, identity, "citation.zip", citation._artifact)
    compared, compared_pin = _archive(files, artifacts, identity, "payload.zip", release.artifact_metadata)
    # The canonical original assessor checks the native stage receipts,
    # exact attempt identity, custody manifest and artifact metadata.
    # It also distinguishes a present but failed execution from absence.
    original_observation = ci.assess(ci_plan, ci_pin, run, jobs, artifacts, original)
    old_report = old_claim = None
    if original is not None:
        docs, _ = ci._read_archive(original, original_pin)
        old_report = docs["report.json"]
        old_claim = ci._report_payload(old_report, identity)
        same(old_claim["release_id"], original_observation["payload"]["installed"]["release_id"],
             "original native release claim differs")
    citation_report = citation_claim = None
    if new is not None:
        docs = citation._archive(new, new_pin)
        citation_report = docs["report.json"]
        expected = citation.make_manifest(identity, citation_report)
        same(docs["manifest.json"], expected, "citation custody manifest differs")
        citation_claim = citation.acceptance.validate(citation_report, citation_report["sha256"])
    rows = [
        _origin("installed_signing", "signing", "original.zip", original_pin, old_report, old_claim),
        _origin("citation_core", "core", "citation.zip", new_pin, citation_report, citation_claim),
    ]
    documents = {} if compared is None else payload.read_archive(compared, compared_pin)
    for name in payload.REPORT_NAMES:
        profile = name.split("-", 1)[0]
        report = documents.get(name)
        claim = None
        if report is not None:
            # Read a claimed ID from the sealed receipt, not from its
            # filename, then validate the entire native receipt against
            # the exact checkout. This is intentionally a self-reported
            # claim check, never independent ID approval.
            schema, validate = ((payload.app.SCHEMA, payload.validate_application) if name.endswith("-application.json")
                                else (payload.dep.SCHEMA, payload.validate_dependencies))
            header = gate.open_envelope(report, schema, report["sha256"])
            observed = gate._digest(header["release_id"])
            claim = validate(report, identity["checkout_sha"], observed)
            flags = payload.app.FLAGS if name.endswith("-application.json") else payload.dep.FLAGS
            gate.require(all(claim[flag] is False for flag in flags), "payload receipt claims unestablished authority")
        rows.append(_origin(name, profile, "payload.zip", compared_pin, report, claim))
    same([row["origin"] for row in rows], list(ORIGINS), "release claim roster differs")
    # Validate intra-profile paired semantics even before approval, but
    # never silently choose one of two disagreeing release IDs.
    pair_observations = []
    for profile in PROFILES:
        a, d = (documents.get(profile + suffix) for suffix in ("-application.json", "-dependencies.json"))
        pair = None
        state = "receipt_missing"
        if a is not None and d is not None:
            if a["payload"]["release_id"] != d["payload"]["release_id"]:
                state = "release_id_conflict"
            else:
                pair = payload.reconcile_pair(a, d, identity["checkout_sha"], a["payload"]["release_id"])
                state = "pair_reconciled"
        pair_observations.append({"profile": profile, "state": state, "pair": pair})
    return rows, original_observation, pair_observations


def _profile(rows, profile):
    scoped = [row for row in rows if row["profile"] == profile]
    gate.require(len(scoped) == 3, "release claim profile denominator differs")
    ids = sorted({row["observed_release_id"] for row in scoped if row["receipt_available"]})
    observed = sum(row["receipt_available"] for row in scoped)
    state = ("not_observed" if observed == 0 else "conflicting" if len(ids) != 1
             else "consistent_complete" if observed == len(scoped) else "consistent_incomplete")
    return {
        "profile": profile, "state": state, "expected_claim_count": len(scoped), "observed_claim_count": observed,
        "missing_origins": [row["origin"] for row in scoped if not row["receipt_available"]],
        "distinct_observed_release_ids": ids,
        "single_observed_release_id": ids[0] if len(ids) == 1 else None,
        "independent_approval_established": False,
    }


def _observation(directory, collection_pin, ci_plan, ci_pin, roster, roster_pin):
    identity, retained, files, after, stable = _retained(directory, collection_pin, ci_plan, ci_pin, roster, roster_pin)
    rows, original, pairs = _claims(identity, ci_plan, ci_pin, files, after)
    profiles = [_profile(rows, profile) for profile in PROFILES]
    left, right = profiles
    collision = (left["single_observed_release_id"] is not None and
                 left["single_observed_release_id"] == right["single_observed_release_id"])
    versions = sorted({row["observed_version"] for row in rows if row["observed_version"] is not None})
    blockers = []
    if not stable:
        blockers.append("retained_ci_snapshots_differ")
    for row in profiles:
        if row["state"] != "consistent_complete":
            blockers.append("profile_release_claims_" + row["state"] + ":" + row["profile"])
    if collision:
        blockers.append("core_and_signing_release_ids_collide")
    if len(versions) > 1:
        blockers.append("installed_and_citation_versions_differ")
    # A consistent ID does not imply a successful acceptance. These
    # blockers are separate from release identity reconciliation.
    original_blockers = original["payload"]["blockers"]
    result = gate.seal(OBSERVATION, {
        "collection_sha256": collection_pin, "core_ci_plan_sha256": ci_pin,
        "source_roster_sha256": roster_pin, "identity": identity,
        "ci_export_input_sha256": retained["ci_export_input_sha256"],
        "projected_ci_snapshots_identical": stable, "claims": rows, "claim_count": len(rows),
        "observed_claim_count": sum(row["receipt_available"] for row in rows),
        "profiles": profiles, "profile_state_counts": {state: sum(row["state"] == state for row in profiles)
                                                        for state in STATES},
        "core_and_signing_release_ids_collide": collision,
        "observed_versions": versions, "payload_pair_observations": pairs,
        "original_ci_observation_sha256": original["sha256"],
        "original_ci_observation_blockers": original_blockers,
        "provider_scope_blockers": retained["provider_scope_blockers"],
        "identity_reconciliation_blockers": blockers,
        "all_release_claims_complete_and_consistent": not blockers,
        "independently_supplied_operator_pins_required": True,
        "original_collection_replayed": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "release observation exceeds limit")
    return result, files, after


def observe(directory, collection_pin, ci_plan, ci_pin, roster, roster_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private release observation authorization required")
    return _observation(directory, collection_pin, ci_plan, ci_pin, roster, roster_pin)[0]


def verify_observation(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private release observation authorization required")
    gate.open_envelope(value, OBSERVATION, pin)
    result = observe(*inputs, authorized=True)
    same(value, result, "release pin observation does not reproduce")
    return result


def freeze(collection_pin, observation_pin, core_ci_plan_pin, roster_pin, release_ids):
    """Freeze separate operator pins, never derive them from the observation."""
    gate.fields(release_ids, PROFILES)
    ids = {profile: gate._digest(release_ids[profile]) for profile in PROFILES}
    gate.require(ids["core"] != ids["signing"], "distinct independently retained release pins required")
    return gate.seal(PLAN, {
        "collection_sha256": gate._digest(collection_pin), "observation_sha256": gate._digest(observation_pin),
        "core_ci_plan_sha256": gate._digest(core_ci_plan_pin), "source_roster_sha256": gate._digest(roster_pin),
        "operator_supplied_release_ids": ids, "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("collection_sha256", "observation_sha256", "core_ci_plan_sha256", "source_roster_sha256",
                    "operator_supplied_release_ids", "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["collection_sha256"], p["observation_sha256"], p["core_ci_plan_sha256"],
                       p["source_roster_sha256"], p["operator_supplied_release_ids"]),
         "release pin reconciliation plan differs")
    return p


def reconcile(plan, plan_pin, retained_observation, directory, ci_plan, roster, *, authorized=False):
    gate.require(authorized is True, "explicit private release reconciliation authorization required")
    p = check_plan(plan, plan_pin)
    gate.open_envelope(retained_observation, OBSERVATION, p["observation_sha256"])
    current, files, after = _observation(directory, p["collection_sha256"], ci_plan, p["core_ci_plan_sha256"],
                                         roster, p["source_roster_sha256"])
    same(retained_observation, current, "retained release pin observation does not reproduce")
    q = current["payload"]
    ids = p["operator_supplied_release_ids"]
    mismatches = []
    for row in q["claims"]:
        if row["receipt_available"] and row["observed_release_id"] != ids[row["profile"]]:
            mismatches.append({"origin": row["origin"], "profile": row["profile"],
                               "expected_release_id": ids[row["profile"]],
                               "observed_release_id": row["observed_release_id"]})
    blockers = list(q["identity_reconciliation_blockers"])
    blockers.extend("operator_release_pin_mismatch:" + row["origin"] for row in mismatches)
    proposed = citation_report = release_report = None
    if not blockers:
        proposed = {"schema": citation.PLAN, "ci_plan": ci_plan,
                    "core_release_id": ids["core"], "signing_release_id": ids["signing"]}
        cp = citation.pin_plan(proposed)
        run, jobs, artifacts = (after[key] for key in ("run", "jobs", "artifacts"))
        citation_report = citation.assess(proposed, cp, run, jobs, artifacts,
                                          files["original.zip"], files["citation.zip"])
        release_plan = release.freeze(ci_plan, p["core_ci_plan_sha256"], ids)
        release_report = release.assess(release_plan, release_plan["sha256"], run, jobs, artifacts,
                                       files["original.zip"], files["payload.zip"])
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "collection_sha256": p["collection_sha256"],
        "observation_sha256": p["observation_sha256"], "identity": q["identity"],
        "core_ci_plan_sha256": p["core_ci_plan_sha256"], "source_roster_sha256": p["source_roster_sha256"],
        "operator_supplied_release_ids": ids, "observed_claim_count": q["observed_claim_count"],
        "claim_mismatches": mismatches, "identity_reconciliation_blockers": blockers,
        "canonical_citation_ci_plan_available": proposed is not None,
        "canonical_citation_ci_plan": proposed,
        "canonical_citation_ci_plan_sha256": None if proposed is None else citation.pin_plan(proposed),
        "canonical_citation_observation_sha256": None if citation_report is None else citation_report["sha256"],
        "canonical_release_observation_sha256": None if release_report is None else release_report["sha256"],
        "canonical_citation_blockers": None if citation_report is None else citation_report["payload"]["blockers"],
        "canonical_release_blockers": None if release_report is None else release_report["payload"]["blockers"],
        "provider_scope_blockers": q["provider_scope_blockers"],
        "original_collection_replayed": True, "observed_release_claims_replayed": True,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "release pin reconciliation exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private release reconciliation authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = reconcile(*inputs, authorized=True)
    same(report, result, "release pin reconciliation does not reproduce")
    return result


def export_plan(report, report_pin, *inputs, authorized=False):
    p = verify(report, report_pin, *inputs, authorized=authorized)["payload"]
    gate.require(p["canonical_citation_ci_plan_available"], "exact citation CI plan unavailable")
    value = p["canonical_citation_ci_plan"]
    same(citation.pin_plan(value), p["canonical_citation_ci_plan_sha256"], "citation plan commitment differs")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("observe", "verify-observation", "freeze", "reconcile", "verify", "export-plan"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("collection", "collection-sha256", "ci-plan", "ci-plan-sha256", "roster", "roster-sha256",
                 "observation", "observation-sha256", "core-release-id", "signing-release-id",
                 "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private release reconciliation authorization required")
        protected = [x for x in (args.collection, args.ci_plan, args.roster, args.observation, args.plan, args.report)
                     if x is not None]
        target = bundle._target(args.output, *protected)
        if args.action == "freeze":
            gate.require(all((args.collection_sha256, args.observation_sha256, args.ci_plan_sha256,
                              args.roster_sha256, args.core_release_id, args.signing_release_id))
                         and not protected and all(x is None for x in (args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained input pins and both operator release IDs")
            result = freeze(args.collection_sha256, args.observation_sha256, args.ci_plan_sha256,
                            args.roster_sha256, {"core": args.core_release_id, "signing": args.signing_release_id})
            pin = result["sha256"]
        elif args.action in ("observe", "verify-observation"):
            gate.require(all((args.collection, args.collection_sha256, args.ci_plan, args.ci_plan_sha256,
                              args.roster, args.roster_sha256)) and
                         all(x is None for x in (args.core_release_id, args.signing_release_id, args.plan,
                                                 args.plan_sha256, args.report, args.report_sha256)),
                         "observation requires exact collection and native source/CI inputs")
            inputs = (args.collection, args.collection_sha256, gate.read_json(args.ci_plan), args.ci_plan_sha256,
                      gate.read_json(args.roster), args.roster_sha256)
            if args.action == "observe":
                gate.require(args.observation is None and args.observation_sha256 is None,
                             "observe does not accept a retained observation")
                result = observe(*inputs, authorized=True)
            else:
                gate.require(args.observation and args.observation_sha256, "retained observation required")
                result = verify_observation(gate.read_json(args.observation), args.observation_sha256,
                                            *inputs, authorized=True)
            pin = result["sha256"]
        else:
            gate.require(all((args.collection, args.ci_plan, args.roster, args.observation, args.plan, args.plan_sha256))
                         and all(x is None for x in (args.collection_sha256, args.ci_plan_sha256, args.roster_sha256,
                                                     args.observation_sha256, args.core_release_id, args.signing_release_id)),
                         "reconciliation requires exact independently frozen plan and original inputs")
            inputs = (gate.read_json(args.plan), args.plan_sha256, gate.read_json(args.observation), args.collection,
                      gate.read_json(args.ci_plan), gate.read_json(args.roster))
            if args.action == "reconcile":
                gate.require(args.report is None and args.report_sha256 is None, "reconcile does not accept a report")
                result = reconcile(*inputs, authorized=True)
                pin = result["sha256"]
            else:
                gate.require(args.report and args.report_sha256, "independent reconciliation report pin required")
                retained = gate.read_json(args.report)
                if args.action == "verify":
                    result = verify(retained, args.report_sha256, *inputs, authorized=True)
                    pin = result["sha256"]
                else:
                    result = export_plan(retained, args.report_sha256, *inputs, authorized=True)
                    pin = citation.pin_plan(result)
        gate.write_json(target, result)
        print(pin)
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("private release pin reconciliation refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
