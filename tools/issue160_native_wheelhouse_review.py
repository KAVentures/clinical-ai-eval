"""Independently replay approved wheelhouse and source bytes, without installation.

The existing full installed-runtime replay requires stopped installations.
This companion deliberately does not: it can independently re-observe
approved wheel bytes, source-to-wheel correspondence and dependency wheel
contents before any install. It retains differences from historical
CI receipts rather than treating a matching manifest as execution evidence.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_dependency_payload as dep
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_payload_receipts as receipts
from . import issue160_private_combined_replay as bundle
from . import issue160_release_evidence as release
from . import issue160_release_payload as app
from . import offline_release

PLAN = "issue160-native-wheelhouse-review-plan/1"
REPORT = "issue160-native-wheelhouse-review/1"
PROFILES = receipts.PROFILES
APP_FIELDS = ("release_id", "source_commit", "source_tree_sha256", "wheel_filename",
              "wheel_sha256", "source_rows", "source_payload_matches")
DEP_FIELDS = ("release_id", "source_commit", "target", "distributions", "non_site_scheme_members")
STATES = ("exact", "changed", "local_only", "historical_only")
FLAGS = tuple(sorted(set(bundle.FLAGS) | set(independent.FLAGS) | set(app.FLAGS) | set(dep.FLAGS) | {
    "historical_installed_bytes_reproduced", "candidate_code_executed",
    "wheelhouse_provenance_authenticated", "release_authorization_established",
    "clinical_qualification_established",
}))
LIMITATIONS = (
    "Independently supplied approved release IDs are checked against the exact native package plan.",
    "Original wheelhouse manifests, wheel contents and local Git source are independently observed without installing or importing candidate code.",
    "Historical payload receipts are validated against the original native package and compared only on source and approved wheel scope.",
    "A missing historical receipt is not a measured zero or a successful reproduction.",
    "Installed files, generated metadata, startup hooks, runtime behavior and original runner identity are not independently replayed.",
    "The verifier requires a compatible trusted local review interpreter; this is not a cross-target wheel compatibility guarantee.",
    "Exact source and wheel bytes do not establish clinical qualification or software supply-chain safety.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(manifest_pin, package_pin, release_ids):
    gate.fields(release_ids, PROFILES)
    ids = {profile: gate._digest(release_ids[profile]) for profile in PROFILES}
    gate.require(ids["core"] != ids["signing"], "distinct independently retained release pins required")
    return gate.seal(PLAN, {"native_manifest_sha256": gate._digest(manifest_pin),
                            "native_package_sha256": gate._digest(package_pin),
                            "independently_supplied_release_ids": ids,
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("native_manifest_sha256", "native_package_sha256", "independently_supplied_release_ids",
                    "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["native_manifest_sha256"], p["native_package_sha256"],
                       p["independently_supplied_release_ids"]), "wheelhouse review plan differs")
    return p


def _roots(repository, profiles):
    gate.fields(profiles, PROFILES)
    root = independent._directory(repository)
    result = {"repository": root}
    for profile in PROFILES:
        directory = independent._directory(profiles[profile])
        gate.require(not any(independent._overlaps(directory, old) for old in result.values()),
                     "wheelhouse review roots must be distinct and nonoverlapping")
        result[profile] = directory
    return result


def _index(rows, key, maximum):
    gate.require(isinstance(rows, list) and len(rows) <= maximum, "bounded wheel review row roster required")
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(isinstance(ident, str) and ident not in result, "duplicate wheel review identity")
        result[ident] = row
    return result


def _delta(historical, local, key, maximum):
    a = _index(historical, key, maximum)
    b = _index(local, key, maximum)
    identities = sorted(set(a) | set(b))
    gate.require(len(identities) <= maximum, "wheel review row union exceeds limit")
    rows = []
    counts = dict.fromkeys(STATES, 0)
    for ident in identities:
        before, after = a.get(ident), b.get(ident)
        state = ("local_only" if before is None else "historical_only" if after is None else
                 "exact" if before == after else "changed")
        counts[state] += 1
        if state != "exact":
            fields = None if before is None or after is None else sorted(
                k for k in set(before) | set(after) if k not in before or k not in after
                or gate.canonical(before[k]) != gate.canonical(after[k]))
            rows.append({key: ident, "state": state, "changed_fields_if_retained": fields,
                         "historical_row_sha256": None if before is None else gate.digest(before),
                         "local_row_sha256": None if after is None else gate.digest(after)})
    return {"historical_row_count": len(a), "local_row_count": len(b), "union_row_count": len(identities),
            "state_counts": counts, "nonmatching_rows": rows,
            "all_rows_exact": counts["exact"] == len(identities)}


def _local(repository, directory, source, release_id):
    # Read original approved wheel bytes through the canonical native
    # manifest and payload verifiers. No executable wheel entry point,
    # setup code or Python import from the approved release is used.
    manifest = offline_release.verify(directory, release_id)
    same(manifest["source_commit"], source, "approved wheelhouse source differs")
    application = app.capture(repository, directory, release_id, source)
    dependencies = dep.capture(directory, release_id)
    a = receipts.validate_application(application, source, release_id)
    d = receipts.validate_dependencies(dependencies, source, release_id)
    gate.require(a["installed_rows"] is None and d["installed_rows"] is None and d["installed_roots"] is None,
                 "wheelhouse-only review must not claim installed observations")
    gate.require(all(a[k] is False for k in app.FLAGS) and all(d[k] is False for k in dep.FLAGS),
                 "wheelhouse-only receipt claims unestablished authority")
    pair = receipts.reconcile_pair(application, dependencies, source, release_id)
    # Bind the fresh dependency distribution inventory back to the exact
    # approved manifest, not just the release ID string in the report.
    manifest_rows = manifest["wheels"]
    distribution_rows = _index(d["distributions"], "wheel_filename", dep.MAX_WHEELS)
    same(sorted(manifest_rows), sorted(distribution_rows), "approved wheelhouse distribution roster differs")
    for filename, row in distribution_rows.items():
        record = manifest_rows[filename]
        same(row["distribution"], record["name"], "approved wheel distribution name differs")
        same(row["version"], record["version"], "approved wheel distribution version differs")
        same(row["wheel_sha256"], record["sha256"], "approved wheel distribution digest differs")
    same(manifest["target"], d["target"], "approved wheelhouse target differs")
    # Repeat the canonical byte verification at the observation boundary.
    same(offline_release.verify(directory, release_id), manifest, "approved wheelhouse changed during review")
    return {"manifest": manifest, "application": application, "dependencies": dependencies, "pair": pair}


def _projection(value, keys):
    return {key: value[key] for key in keys}


def _comparison(profile, kind, historical, local, source, release_id):
    keys = APP_FIELDS if kind == "application" else DEP_FIELDS
    validator = receipts.validate_application if kind == "application" else receipts.validate_dependencies
    local_payload = validator(local, source, release_id)
    new = _projection(local_payload, keys)
    row = {
        "profile": profile, "kind": kind, "historical_receipt_available": historical is not None,
        "historical_receipt_sha256": None, "local_receipt_sha256": local["sha256"],
        "historical_source_wheel_projection_sha256": None, "local_source_wheel_projection_sha256": gate.digest(new),
        "projection_field_changes": None, "row_delta": None, "exact_historical_source_wheel_match": None,
        "historical_installed_observation_available": None, "installed_bytes_independently_replayed": False,
    }
    if historical is None:
        return row
    old_payload = validator(historical, source, release_id)
    flags = app.FLAGS if kind == "application" else dep.FLAGS
    gate.require(all(old_payload[flag] is False for flag in flags), "historical receipt claims unestablished authority")
    old = _projection(old_payload, keys)
    differences = [key for key in keys if gate.canonical(old[key]) != gate.canonical(new[key])]
    delta = (_delta(old["source_rows"], new["source_rows"], "path", app.MAX_FILES * 2)
             if kind == "application" else
             _delta(old["distributions"], new["distributions"], "wheel_filename", dep.MAX_WHEELS * 2))
    row.update(historical_receipt_sha256=historical["sha256"],
               historical_source_wheel_projection_sha256=gate.digest(old),
               projection_field_changes=differences, row_delta=delta,
               exact_historical_source_wheel_match=not differences,
               historical_installed_observation_available=old_payload["installed_rows"] is not None)
    return row


def capture(repository, profiles, plan, plan_pin, raw, *, authorized=False):
    gate.require(authorized is True, "explicit private wheelhouse review authorization required")
    p = check_plan(plan, plan_pin)
    roots = _roots(repository, profiles)
    mp, pp = p["native_manifest_sha256"], p["native_package_sha256"]
    same(bundle._sha(raw), pp, "native package byte digest differs")
    manifest, members = bundle.open_package(raw, mp, authorized=True)
    identity = manifest["payload"]["identity"]
    combined_plan = bundle._json(members["combined-plan.json"])["payload"]
    ids = p["independently_supplied_release_ids"]
    same({profile: combined_plan[profile + "_release_id"] for profile in PROFILES}, ids,
         "independently supplied wheelhouse pins differ from native package plan")
    historical = bundle.replay(roots["repository"], raw, mp, authorized=True, expected_package_sha256=pp)
    h = historical["payload"]
    same(h["identity"], identity, "native replay identity differs")
    source = identity["checkout_sha"]
    merge = independent.local_merge_identity(roots["repository"], identity)
    artifacts = bundle._json(members["artifacts.json"])
    archive = members.get("payload.zip")
    docs = {}
    if archive is not None:
        meta = release.artifact_metadata(artifacts, identity)
        gate.require(meta is not None, "historical payload archive lacks exact provider metadata")
        docs = receipts.read_archive(archive, meta["archive_sha256"])
    old = receipts.assess(docs, source, ids)
    local, rows, summaries, blockers = {}, [], [], []
    for profile in PROFILES:
        value = _local(roots["repository"], roots[profile], source, ids[profile])
        local[profile] = value
        pair = value["pair"]
        rows.extend(_comparison(profile, kind, docs.get(profile + "-" + kind + ".json"),
                                value[kind], source, ids[profile]) for kind in ("application", "dependencies"))
        if pair["source_payload_matches"] is not True:
            blockers.append("local_source_payload_mismatch:" + profile)
        summaries.append({
            "profile": profile, "release_id": ids[profile], "approved_manifest_sha256": gate.digest(value["manifest"]),
            "application_wheel_sha256": pair["application_wheel_sha256"],
            "source_tree_sha256": pair["source_tree_sha256"], "target": pair["target"],
            "approved_distribution_count": len(pair["distributions"]),
            "distributions": pair["distributions"],
            "source_payload_matches": pair["source_payload_matches"],
            "local_application_receipt_sha256": value["application"]["sha256"],
            "local_dependency_receipt_sha256": value["dependencies"]["sha256"],
            "installed_application_matches": None, "installed_dependency_matches": None,
        })
    # Reuse the canonical paired profile assessor. It enforces distinct
    # signing/core releases, exact application wheel/target association,
    # and preserves any dependency differences. Installed-availability
    # blockers are expected in this intentionally wheelhouse-only review.
    local_docs = {profile + "-" + kind + ".json": local[profile][kind]
                  for profile in PROFILES for kind in ("application", "dependencies")}
    local_consistency = receipts.assess(local_docs, source, ids)
    lc = local_consistency["payload"]
    for blocker in lc["blockers"]:
        if not (blocker.endswith(":installed_application_matches:not_established")
                or blocker.endswith(":installed_dependency_matches:not_established")):
            blockers.append("local_payload:" + blocker)
    for row in rows:
        scope = row["profile"] + ":" + row["kind"]
        if not row["historical_receipt_available"]:
            blockers.append("historical_receipt_unavailable:" + scope)
        elif row["exact_historical_source_wheel_match"] is not True:
            blockers.append("historical_source_wheel_projection_differs:" + scope)
    native = h["native_combined_observation"]["payload"]
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "native_manifest_sha256": mp, "native_package_sha256": pp,
        "native_replay_sha256": historical["sha256"], "native_combined_observation_sha256": h["native_combined_observation_sha256"],
        "identity": identity, "local_merge": merge, "release_ids": ids,
        "profile_summaries": summaries, "comparisons": rows,
        "historical_payload_consistency_sha256": old["sha256"],
        "local_wheelhouse_consistency_sha256": local_consistency["sha256"],
        "local_profile_distribution_differences": lc["distribution_differences"],
        "historical_payload_blockers": old["payload"]["blockers"],
        "local_payload_blockers_including_expected_installed_absence": lc["blockers"],
        "native_observation_blockers": native["integration_observation_blockers"],
        "wheelhouse_review_blockers": sorted(set(blockers)),
        "all_selected_source_wheel_observations_exact": not blockers,
        "historical_receipt_count": len(docs), "comparison_count": len(rows),
        "exact_historical_comparison_count": sum(row["exact_historical_source_wheel_match"] is True for row in rows),
        "missing_historical_comparison_count": sum(not row["historical_receipt_available"] for row in rows),
        "native_package_replayed": True, "approved_wheelhouse_bytes_replayed": True,
        "local_source_and_wheel_observations_recomputed": True,
        "installed_runtime_replay_required_separately": True,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "wheelhouse review exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private wheelhouse review authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "native wheelhouse review does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("native-manifest-sha256", "native-package-sha256", "core-release-id", "signing-release-id",
                 "repository", "core-wheelhouse", "signing-wheelhouse", "package", "plan", "plan-sha256",
                 "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private wheelhouse review authorization required")
        locations = (args.repository, args.core_wheelhouse, args.signing_wheelhouse, args.package, args.plan, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        pins = (args.native_manifest_sha256, args.native_package_sha256, args.core_release_id, args.signing_release_id)
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in (*locations, args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained package and release pins")
            result = freeze(pins[0], pins[1], {"core": pins[2], "signing": pins[3]})
        else:
            gate.require(all(x is None for x in pins) and all(locations[:5]) and args.plan_sha256,
                         "capture and verify require exact plan, native package, local Git and both wheelhouses")
            raw = bundle._read_regular(args.package, bundle.MAX_PACKAGE)
            inputs = (args.repository, {"core": args.core_wheelhouse, "signing": args.signing_wheelhouse},
                      gate.read_json(args.plan), args.plan_sha256, raw)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained wheelhouse report pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print("private native wheelhouse review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
