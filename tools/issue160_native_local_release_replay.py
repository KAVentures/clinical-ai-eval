"""Join exact private native replay to independent selected installed-byte replay.

Use stopped, separately approved installations and a trusted local reviewer
toolchain. The existing independent release replay reads immutable Git,
approved wheels and selected installed payloads; it never runs the
candidate. This adapter does not replace those validators or treat selected
byte agreement as full runtime integrity or scientific qualification.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_combined_candidate_evidence as combined
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_release_evidence as release

SCHEMA = "issue160-native-and-local-release-replay/1"
FLAGS = tuple(sorted(set(bundle.FLAGS) | set(independent.FLAGS) | {
    "installed_runtime_executed",
    "full_runtime_integrity_verified",
    "installation_state_independently_authenticated",
    "requirements_closed",
}))
LIMITATIONS = (
    "A retained combined observation must reproduce from exact independently pinned private inputs.",
    "The canonical independent replay compares separate approved local wheels and selected installed bytes.",
    "The original runner bytes and original runner identity are not independently observed.",
    "Installer metadata, bytecode, bootstrap roots and non-site scheme content retain their native limitations.",
    "No candidate execution, clinical qualification, external approval, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _assert_native(value, identity, plan_pin):
    p = gate.open_envelope(value, bundle.REPORT, value["sha256"])
    same(p["identity"], identity, "native replay identity differs")
    same(p["combined_plan_sha256"], plan_pin, "native replay plan differs")
    gate.require(p["native_assessment_recomputed"] is True and p["retained_observation_reproduced"] is True,
                 "local replay requires a retained independently pinned combined observation")
    same(p["previous_combined_observation_sha256"], p["native_combined_observation_sha256"],
         "native retained observation pin differs")
    gate.require(all(p[key] is False for key in bundle.FLAGS), "native replay claims unestablished authority")
    return p


def _release_inputs(members, manifest, native):
    """Reconstruct the native legacy release subassessment from the same package.

    The legacy report is derived, not an additional independently retained
    trust anchor. Its digest must exactly match the canonical combined
    observation's nested release summary. No historical green status is
    imported from any other workflow attempt.
    """
    identity, plan, plan_pin, prior, prior_pin, args = bundle._decode(
        members, manifest["payload"]["semantic_pins"])
    p = _assert_native(native, identity, plan_pin)
    c = gate.open_envelope(p["native_combined_observation"], combined.REPORT,
                           p["native_combined_observation_sha256"])
    same(c["identity"], identity, "native combined identity differs")
    same(c["plan_sha256"], plan_pin, "native combined plan differs")
    same(prior_pin, p["native_combined_observation_sha256"], "private retained combined pin differs")
    gate.require(all(c[key] is False for key in combined.FLAGS), "combined observation claims unestablished authority")
    ci_plan = bundle._json(members["ci-plan.json"])
    releases = {"core": c["core_release_id"], "signing": c["signing_release_id"]}
    legacy_plan = release.freeze(ci_plan["ci_plan"], ci.pin_plan(ci_plan["ci_plan"]), releases)
    inputs = (legacy_plan, legacy_plan["sha256"], bundle._json(members["run.json"]),
              bundle._json(members["jobs.json"]), bundle._json(members["artifacts.json"]),
              members.get("original.zip"), members.get("payload.zip"))
    legacy = release.assess(*inputs)
    q = gate.open_envelope(legacy, release.REPORT, legacy["sha256"])
    same(q["identity"], identity, "legacy release identity differs")
    same(q["release_ids"], releases, "legacy release IDs differ")
    same(legacy["sha256"], c["release_payload"]["report_sha256"], "combined release subassessment differs")
    same(q["original_ci_report"]["sha256"], c["ci"]["original_ci_evidence_sha256"],
         "combined original CI subassessment differs")
    consistency = q["payload_consistency_report"]
    same(None if consistency is None else consistency["sha256"],
         c["release_payload"]["payload_consistency_sha256"], "combined payload consistency differs")
    return c, releases, legacy, inputs


def capture(repository, profiles, raw, manifest_pin, package_pin, *,
            authorized=False, stopped=False):
    """Replay the native package, then inspect separate approved local bytes."""
    gate.require(authorized is True, "explicit private package authorization required")
    gate.require(stopped is True, "explicit stopped installations confirmation required")
    roots = independent.local_roots(repository, profiles)
    same(bundle._sha(raw), gate._digest(package_pin), "private package byte digest differs")
    manifest, members = bundle.open_package(raw, manifest_pin, authorized=True)
    gate.require(bundle.OPTIONAL_REPORT in members, "local replay requires retained combined observation")
    native = bundle.replay(roots["repository"], raw, manifest_pin, authorized=True,
                           expected_package_sha256=package_pin)
    c, releases, legacy, inputs = _release_inputs(members, manifest, native)
    local = independent.capture(roots["repository"], profiles, legacy, legacy["sha256"], *inputs)
    p = gate.open_envelope(local, independent.SCHEMA, local["sha256"])
    same(p["identity"], c["identity"], "local independent replay identity differs")
    same(p["release_ids"], releases, "local independent replay release scope differs")
    same(p["combined_report_sha256"], legacy["sha256"], "local independent replay historical report differs")
    same(p["combined_plan_sha256"], inputs[1], "local independent replay historical plan differs")
    same(p["local_merge"]["commit"], c["checkout_binding"]["checkout_commit"], "local tested merge differs")
    same(p["local_merge"]["tree"], c["checkout_binding"]["checkout_tree_git_oid"], "local tested tree differs")
    same(p["local_merge"]["parents"], c["checkout_binding"]["ordered_checkout_parents"],
         "local tested merge parents differ")
    gate.require(p["local_source_and_selected_installed_comparisons_executed"] is True and
                 all(p[key] is False for key in independent.FLAGS), "local replay state or authority differs")
    blockers = (
        [{"origin": "native_combined", "label": item} for item in c["integration_observation_blockers"]]
        + [{"origin": "independent_local_payload", "label": item} for item in p["blockers"]]
    )
    result = gate.seal(SCHEMA, {
        "manifest_sha256": manifest_pin,
        "package_sha256": package_pin,
        "identity": c["identity"],
        "release_ids": releases,
        "native_replay_report_sha256": native["sha256"],
        "retained_combined_observation_sha256": native["payload"]["native_combined_observation_sha256"],
        "derived_legacy_release_report_sha256": legacy["sha256"],
        "independent_selected_payload_replay_sha256": local["sha256"],
        "native_combined_observation": native["payload"]["native_combined_observation"],
        "independent_selected_payload_replay": local,
        "native_assessment_recomputed": True,
        "retained_native_observation_reproduced": True,
        "local_selected_payload_comparisons_executed": True,
        "stopped_installations_operator_confirmed": True,
        "reported_native_observation_complete": c["declared_source_and_ci_observations_complete"],
        "reported_independent_local_and_historical_observation_complete":
            p["required_local_and_historical_evidence_observed"],
        "observed_blockers": blockers,
        "no_reported_native_or_local_blockers": not blockers,
        "independent_review_required": True,
        "private_custody_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "native and local replay exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False, stopped=False):
    gate.require(authorized is True and stopped is True, "explicit private stopped replay authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True, stopped=True)
    same(result, report, "native and local replay does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "core-bundle", "core-installed", "signing-bundle", "signing-installed",
                    "package", "manifest-sha256", "package-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        command.add_argument("--confirm-stopped-installations", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        profiles = {profile: {kind: getattr(a, profile + "_" + kind) for kind in ("bundle", "installed")}
                    for profile in independent.PROFILES}
        roots = independent.local_roots(a.repository, profiles)
        target = bundle._target(a.output, *roots.values())
        raw = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
        inputs = (a.repository, profiles, raw, a.manifest_sha256, a.package_sha256)
        options = {"authorized": a.confirm_private_custody, "stopped": a.confirm_stopped_installations}
        result = (capture(*inputs, **options) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs, **options))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0 if result["payload"]["no_reported_native_or_local_blockers"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Native and local replay unavailable or inconsistent; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
