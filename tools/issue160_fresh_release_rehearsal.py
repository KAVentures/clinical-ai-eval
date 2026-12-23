"""Fresh, disposable wheelhouse custody and offline-install comparison.

The historical payload archive is a different observation from a freshly
built wheelhouse, even when selected source and wheel hashes agree.
This read-only verifier accepts neither historical release approval nor
original runner wheel bytes by inference. The caller prepares fresh
wheelhouses and stopped disposable installations separately.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_dependency_payload as dep
from . import issue160_independent_replay as independent
from . import issue160_install_record_audit as record
from . import issue160_integration_gate as gate
from . import issue160_payload_receipts as receipts
from . import issue160_private_combined_replay as private
from . import issue160_release_evidence as release
from . import issue160_release_payload as app
from . import issue160_wheelhouse_custody as custody
from . import offline_release

SPEC = "issue160-fresh-release-rehearsal-spec/1"
PLAN = "issue160-fresh-release-rehearsal-plan/1"
REPORT = "issue160-fresh-release-rehearsal/1"
PROFILES = receipts.PROFILES
KINDS = independent.KINDS
ROOTS = ("original_bundle", "restored_bundle", "original_installed", "restored_installed")
FLAGS = tuple(sorted(set(independent.FLAGS) | set(app.FLAGS) | set(dep.FLAGS) |
                     set(record.FLAGS) | set(custody.FLAGS) | {
                         "historical_original_wheelhouse_available",
                         "historical_release_ids_independently_approved",
                         "fresh_release_ids_independently_approved",
                         "historical_original_wheel_bytes_replayed",
                         "historical_full_ci_reproduced", "historical_runner_execution_reproduced",
                         "candidate_runtime_integrity_verified", "clinical_qualification_established",
                         "clinical_deployment_authorized",
                     }))
# Native custody's positive flag is not an approval and is not included
# in FLAGS: the new report has separately scoped fresh byte observations.
LIMITATIONS = (
    "Historical payload archive bytes are checked against the exact retained provider artifact identity and digest.",
    "Historical release IDs are receipt claims only; fresh release IDs are local rehearsal inputs, not independent approvals.",
    "The exact native source checkout and complete flat-tree commitment are checked before reading rehearsal inputs.",
    "Fresh custody archive, original and restored manifests and wheel bytes, and both stopped installations are inspected.",
    "Stable selected installed projections exclude the canonical unverified metadata and bytecode states; RECORD consistency is not authentication.",
    "Historical and fresh receipt projections are separately validated; only the release ID field is omitted for cross-build comparison.",
    "A difference between historical and fresh builds is retained, not repaired by substituting historical release IDs.",
    "Original historical wheelhouse bytes, durable custody, publisher and runner authenticity, full runtime and clinical qualification remain separate.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def normalize(spec):
    gate.fields(spec, ("schema", "ci_plan", "ci_plan_sha256", "historical_artifact_id",
                       "historical_archive_sha256", "checkout_complete_tree_sha256"))
    same(spec["schema"], SPEC, "unsupported fresh release rehearsal scope")
    plan = spec["ci_plan"]
    same(ci.pin_plan(plan), gate._digest(spec["ci_plan_sha256"]), "historical CI plan differs")
    same(plan["identity"]["repository"], "KAVentures/clinical-ai-eval", "wrong clinical AI repository")
    return {"schema": SPEC, "ci_plan": plan, "ci_plan_sha256": spec["ci_plan_sha256"],
            "historical_artifact_id": ci._id(spec["historical_artifact_id"]),
            "historical_archive_sha256": gate._digest(spec["historical_archive_sha256"]),
            "checkout_complete_tree_sha256": gate._digest(spec["checkout_complete_tree_sha256"])}


def freeze(spec, spec_pin, fresh):
    s = normalize(spec)
    same(gate.digest(s), gate._digest(spec_pin), "retained fresh release rehearsal specification differs")
    gate.fields(fresh, PROFILES)
    profiles = {}
    for profile in PROFILES:
        row = gate.fields(fresh[profile], ("release_id", "archive_sha256", "custody_report_sha256"))
        profiles[profile] = {key: gate._digest(value) for key, value in row.items()}
    for key in ("release_id", "archive_sha256", "custody_report_sha256"):
        gate.require(profiles["core"][key] != profiles["signing"][key],
                     "distinct fresh core and signing custody commitments required")
    return gate.seal(PLAN, {"spec": s, "spec_sha256": spec_pin, "fresh_profiles": profiles,
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(p["spec"], p["spec_sha256"], p["fresh_profiles"]), "fresh rehearsal plan differs")
    return p


def _roots(repository, profiles):
    gate.fields(profiles, PROFILES)
    root = independent._directory(repository)
    roots = [root]
    files = []
    normalized = {}
    for profile in PROFILES:
        row = gate.fields(profiles[profile], (*ROOTS, "archive"))
        current = {}
        for key in ROOTS:
            path = independent._directory(row[key])
            gate.require(not any(independent._overlaps(path, other) for other in roots),
                         "fresh rehearsal roots must be isolated")
            roots.append(path)
            current[key] = path
        archive = Path(row["archive"]).absolute()
        gate.require(archive.is_file() and not archive.is_symlink(), "regular custody archive required")
        archive = archive.resolve(strict=True)
        gate.require(archive not in files, "distinct custody archives required")
        files.append(archive)
        current["archive"] = archive
        normalized[profile] = current
    gate.require(not any(independent._overlaps(path, directory) for path in files for directory in roots),
                 "custody archives must be outside inspected roots")
    return root, normalized


def _historical(spec, artifacts, raw):
    identity = spec["ci_plan"]["identity"]
    metadata = release.artifact_metadata(artifacts, identity)
    same(metadata, {"artifact_id": spec["historical_artifact_id"], "name": release.artifact_name(identity),
                    "archive_sha256": spec["historical_archive_sha256"]},
         "historical artifact metadata differs from retained exact identity")
    docs = receipts.read_archive(raw, spec["historical_archive_sha256"])
    same(sorted(docs), sorted(receipts.REPORT_NAMES), "complete historical payload receipt roster required")
    source = identity["checkout_sha"]
    ids = {}
    for profile in PROFILES:
        a = gate.open_envelope(docs[profile + "-application.json"], app.SCHEMA,
                               docs[profile + "-application.json"]["sha256"])
        ids[profile] = gate._digest(a["release_id"])
    observed = receipts.assess(docs, source, ids)
    # The receipt IDs are self-reported claims; the assessor checks
    # their consistency, not approval. Retain any reported failure.
    for profile in PROFILES:
        a = receipts.validate_application(docs[profile + "-application.json"], source, ids[profile])
        d = receipts.validate_dependencies(docs[profile + "-dependencies.json"], source, ids[profile])
        same(a["source_tree_sha256"], spec["checkout_complete_tree_sha256"],
             "historical application receipt tree differs from native source pin")
        gate.require(all(a[k] is False for k in app.FLAGS) and all(d[k] is False for k in dep.FLAGS),
                     "historical payload claims unestablished authority")
    return docs, ids, observed


def _read_pair(repository, source, release_id, bundle, installed):
    manifest = offline_release.verify(bundle, release_id)
    same(manifest["source_commit"], source, "fresh manifest source differs")
    application = app.capture(repository, bundle, release_id, source, installed)
    dependencies = dep.capture(bundle, release_id, installed)
    pair = receipts.reconcile_pair(application, dependencies, source, release_id)
    d = receipts.validate_dependencies(dependencies, source, release_id)
    by_name = {row["wheel_filename"]: row for row in d["distributions"]}
    same(sorted(by_name), sorted(manifest["wheels"]), "fresh dependency wheel roster differs")
    for filename, row in by_name.items():
        expected = manifest["wheels"][filename]
        same([row["distribution"], row["version"], row["wheel_sha256"]],
             [expected["name"], expected["version"], expected["sha256"]],
             "fresh wheel distribution identity differs")
    same(d["target"], manifest["target"], "fresh target differs from manifest")
    ownership = record.audit(installed, dependencies, source, release_id)
    same(offline_release.verify(bundle, release_id), manifest, "fresh manifest or wheels changed during audit")
    return {"application": application, "dependencies": dependencies, "ownership": ownership,
            "manifest": manifest, "pair": pair}


def _roundtrip(repository, source, paths, pins):
    rid = pins["release_id"]
    archived = custody.inspect(paths["archive"], pins["archive_sha256"], rid)
    same(archived["sha256"], pins["custody_report_sha256"], "fresh custody report differs from retained commitment")
    p = archived["payload"]
    same(p["source_commit"], source, "fresh custody source differs")
    original = _read_pair(repository, source, rid, paths["original_bundle"], paths["original_installed"])
    restored = _read_pair(repository, source, rid, paths["restored_bundle"], paths["restored_installed"])
    same(original["manifest"], restored["manifest"], "restored manifest differs from fresh original")
    for name in ("original_bundle", "restored_bundle"):
        same(offline_release._copy_hash(paths[name] / offline_release.MANIFEST),
             p["manifest"], "fresh manifest byte digest differs from custody archive")
    same(original["manifest"]["wheels"], p["wheels"], "fresh wheel bytes differ from custody archive")
    comparisons = {}
    for kind in KINDS:
        comparisons[kind] = independent.compare_receipt(kind, original[kind], restored[kind], source, rid)
    def ownership(value):
        o = value["ownership"]["payload"]
        # Path-qualified blockers stay in native private reports. Expose
        # only their bounded state classes here.
        kinds = Counter(label.split(":", 1)[0] for label in o["blockers"])
        return {"report_sha256": value["ownership"]["sha256"], "record_row_count": o["record_row_count"],
                "selected_record_consistency_observed": o["selected_record_consistency_observed"],
                "blocker_count": len(o["blockers"]), "blocker_kind_counts": dict(sorted(kinds.items()))}
    summary = {"fresh_release_id_sha256": gate.digest(rid), "custody_report_sha256": archived["sha256"],
               "custody_archive_sha256": p["archive_sha256"], "custody_archive_bytes": p["archive_bytes"],
               "fresh_wheel_count": p["wheel_count"], "fresh_manifest_and_wheel_bytes_match": True,
               "original_ownership": ownership(original), "restored_ownership": ownership(restored),
               "original_to_restored_receipts": comparisons,
               "fresh_selected_roundtrip_matches": all(row["state"] in ("exact_receipt_reproduced",
                    "stable_projection_reproduced") and row["historical_selected_comparison_positive"] is True
                    and row["local_selected_comparison_positive"] is True for row in comparisons.values()),
               "fresh_selected_record_consistency": all(v["ownership"]["payload"]["selected_record_consistency_observed"]
                    for v in (original, restored))}
    return original, restored, summary


def _distribution_delta(left, right):
    a = {row["distribution"]: row for row in left}
    b = {row["distribution"]: row for row in right}
    gate.require(len(a) == len(left) and len(b) == len(right), "duplicate distribution identity")
    rows = []
    for name in sorted(a.keys() | b.keys()):
        old, new = a.get(name), b.get(name)
        state = "added" if old is None else "removed" if new is None else "exact" if old == new else "changed"
        rows.append({"distribution": name, "state": state,
                     "historical_version": None if old is None else old["version"],
                     "fresh_version": None if new is None else new["version"],
                     "historical_wheel_sha256": None if old is None else old["wheel_sha256"],
                     "fresh_wheel_sha256": None if new is None else new["wheel_sha256"]})
    return rows


def compare_builds(kind, old, new, source, old_id, new_id):
    """Compare separately validated scopes without inventing original bytes."""
    gate.require(kind in KINDS, "unknown payload receipt kind")
    validate = receipts.validate_application if kind == "application" else receipts.validate_dependencies
    left, right = validate(old, source, old_id), validate(new, source, new_id)
    a, b = independent.stable_projection(kind, left), independent.stable_projection(kind, right)
    # Only the release ID is excluded. Its equality is separately reported;
    # every selected wheel, source, stable installed and target field stays.
    del a["release_id"], b["release_id"]
    changed = sorted(key for key in a if gate.canonical(a[key]) != gate.canonical(b[key]))
    result = {"kind": kind, "historical_receipt_sha256": old["sha256"], "fresh_receipt_sha256": new["sha256"],
              "historical_release_claim_equals_fresh_id": old_id == new_id,
              "historical_selected_projection_sha256": gate.digest(a),
              "fresh_selected_projection_sha256": gate.digest(b),
              "changed_selected_projection_fields": changed,
              "selected_projection_agrees_excluding_release_id": not changed,
              "historical_selected_comparison_positive": independent._positive(kind, left),
              "fresh_selected_comparison_positive": independent._positive(kind, right),
              "historical_unverified_counts": independent._count_unverified(kind, left),
              "fresh_unverified_counts": independent._count_unverified(kind, right)}
    if kind == "application":
        result.update(source_rows_exact=left["source_rows"] == right["source_rows"],
                      application_wheel_sha256_exact=left["wheel_sha256"] == right["wheel_sha256"],
                      historical_application_wheel_sha256=left["wheel_sha256"],
                      fresh_application_wheel_sha256=right["wheel_sha256"])
    else:
        delta = _distribution_delta(left["distributions"], right["distributions"])
        result.update(target_exact=left["target"] == right["target"], distribution_delta=delta,
                      distribution_state_counts={state: sum(row["state"] == state for row in delta)
                                                 for state in ("added", "removed", "changed", "exact")})
    return result


def capture(repository, profiles, plan, plan_pin, artifacts, historical_raw, *, authorized=False, stopped=False):
    gate.require(authorized is True and stopped is True, "explicit private stopped rehearsal review required")
    p = check_plan(plan, plan_pin)
    spec = p["spec"]
    identity = spec["ci_plan"]["identity"]
    root, paths = _roots(repository, profiles)
    merge = independent.local_merge_identity(root, identity)
    git = gate.Git(root)
    tree = git.tree(identity["checkout_sha"])
    same(gate._tree_digest(tree), spec["checkout_complete_tree_sha256"], "fresh rehearsal native tree differs")
    docs, historical_ids, historical = _historical(spec, artifacts, historical_raw)
    source = identity["checkout_sha"]
    fresh_ids = {profile: p["fresh_profiles"][profile]["release_id"] for profile in PROFILES}
    original, restored, summaries, comparisons = {}, {}, {}, []
    for profile in PROFILES:
        a, b, summary = _roundtrip(root, source, paths[profile], p["fresh_profiles"][profile])
        summaries[profile] = summary
        for kind in KINDS:
            name = profile + "-" + kind + ".json"
            original[name], restored[name] = a[kind], b[kind]
            row = compare_builds(kind, docs[name], b[kind], source, historical_ids[profile], fresh_ids[profile])
            comparisons.append({"profile": profile, **row})
    before = receipts.assess(original, source, fresh_ids)
    after = receipts.assess(restored, source, fresh_ids)
    fresh_blockers = []
    for side, observed in (("original", before), ("restored", after)):
        fresh_blockers.extend(side + ":" + label for label in observed["payload"]["blockers"])
    for profile, summary in summaries.items():
        if not summary["fresh_selected_roundtrip_matches"]:
            fresh_blockers.append("selected_roundtrip_differs:" + profile)
        if not summary["fresh_selected_record_consistency"]:
            fresh_blockers.append("selected_record_consistency_not_established:" + profile)
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "spec_sha256": p["spec_sha256"], "historical_identity": identity,
        "native_merge_identity": merge, "checkout_complete_tree_sha256": spec["checkout_complete_tree_sha256"],
        "historical_artifact_id": spec["historical_artifact_id"],
        "historical_archive_sha256": spec["historical_archive_sha256"],
        "historical_payload_assessment_sha256": historical["sha256"],
        "historical_payload_blockers": historical["payload"]["blockers"],
        "fresh_original_payload_assessment_sha256": before["sha256"],
        "fresh_restored_payload_assessment_sha256": after["sha256"],
        "fresh_profiles": summaries, "historical_to_fresh_comparisons": comparisons,
        "fresh_rehearsal_blockers": fresh_blockers,
        "fresh_selected_custody_roundtrip_consistent": not fresh_blockers,
        "historical_selected_projections_matching_count": sum(row["selected_projection_agrees_excluding_release_id"]
                                                               for row in comparisons),
        "historical_selected_projection_comparison_count": len(comparisons),
        "historical_release_claims_are_not_approval": True, "fresh_runner_ids_are_not_independent_approval": True,
        "fresh_custody_bytes_reobserved": True, "fresh_selected_installed_bytes_reobserved": True,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "fresh rehearsal report exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False, stopped=False):
    gate.require(authorized is True and stopped is True, "explicit private stopped rehearsal review required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True, stopped=True)
    same(report, result, "fresh release rehearsal does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--confirm-stopped-disposable-installations", action="store_true")
    for name in ("spec", "spec-sha256", "fresh-pins", "plan", "plan-sha256", "repository", "profiles",
                 "artifact-metadata", "historical-archive", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private rehearsal authorization required")
        locations = (args.spec, args.fresh_pins, args.plan, args.repository, args.profiles, args.artifact_metadata,
                     args.historical_archive, args.report)
        protected = [value for value in locations if value is not None]
        if args.action == "freeze":
            gate.require(args.spec and args.spec_sha256 and args.fresh_pins and
                         all(x is None for x in (*locations[2:], args.plan_sha256, args.report_sha256))
                         and not args.confirm_stopped_disposable_installations, "freeze requires only retained plans and pins")
            result = freeze(gate.read_json(args.spec), args.spec_sha256, gate.read_json(args.fresh_pins))
        else:
            gate.require(args.confirm_stopped_disposable_installations and all(locations[2:7])
                         and args.plan_sha256 and all(x is None for x in (*locations[:2], args.spec_sha256)),
                         "capture and verify require stopped installations and exact retained inputs")
            profiles = gate.read_json(args.profiles)
            root, paths = _roots(args.repository, profiles)
            protected.extend(str(path) for row in paths.values() for path in row.values())
            private._target(args.output, *protected)
            values = (root, profiles, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.artifact_metadata), receipts.archive_bytes(args.historical_archive))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*values, authorized=True, stopped=True)
            else:
                gate.require(args.report and args.report_sha256, "retained fresh rehearsal report pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *values, authorized=True, stopped=True)
        gate.write_json(private._target(args.output, *protected), result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private fresh release rehearsal refused; no historical release conclusion", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
