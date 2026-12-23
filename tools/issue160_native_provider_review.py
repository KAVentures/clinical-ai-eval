"""Replay the private native candidate and associate exact dependency scope review.

This is a convenience adapter over the canonical package, provider roster,
source audit, source packets and integration brief. Derived local receipts
are not new independent trust anchors. The independently retained private
package and provider export/plan/report pins are required. No source text,
credentials, execution of candidate code, provider requests or writes are
performed. Human review of source and clinical scope remains necessary.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_combined_candidate_evidence as combined
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_integration_review_brief as brief
from . import issue160_private_combined_replay as bundle
from . import issue160_provider_roster as provider
from . import issue160_source_review_packets as packets

SCHEMA = "issue160-native-provider-review/1"
FLAGS = tuple(sorted(set(bundle.FLAGS) | set(brief.FLAGS) | {
    "provider_query_provenance_authenticated",
    "live_provider_state_verified",
    "source_text_exported",
    "human_review_completed",
    "requirements_closed",
}))
LIMITATIONS = (
    "Native candidate receipts and retained provider observations are replayed from their pinned inputs.",
    "Derived local source-audit, source-packet and integration-brief commitments are not additional independently retained trust anchors.",
    "Two retained provider listings cannot establish an exhaustive or atomic live PR roster.",
    "A source proposal match is not semantic equivalence, clinical qualification or supersession approval.",
    "No path review, merge, issue closure or deployment authorization is performed.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _provider_preflight(manifest, members, plan, plan_pin, value, value_pin, export, export_pin):
    """Refuse cross-candidate provider metadata before native Git replay."""
    m = manifest["payload"]
    pins = m["semantic_pins"]
    roster_pin = pins["dependency_roster_sha256"]
    roster = bundle._json(members["roster.json"])
    combined_plan = bundle._json(members["combined-plan.json"])
    combined_pin = pins["combined_plan_sha256"]
    native = combined._header(combined_plan, combined_pin)
    p = provider.check_plan(plan, plan_pin, roster, roster_pin)
    v = gate.open_envelope(value, provider.REPORT, value_pin)
    same(m["identity"], native["identity"], "package and combined plan identity differ")
    same(p["identity"], native["identity"], "provider plan identity differs from private package")
    same(v["identity"], native["identity"], "provider observation identity differs from private package")
    same(v["plan_sha256"], plan_pin, "provider observation belongs to different plan")
    same(v["roster_sha256"], roster_pin, "provider observation belongs to different roster")
    same(v["provider_export_sha256"], export_pin, "provider observation export pin differs")
    same(provider.export_pin(export), gate._digest(export_pin), "provider export pin differs")
    gate.require(all(v[key] is False for key in provider.FLAGS), "provider observation claims unestablished authority")
    return roster, roster_pin, combined_plan, combined_pin


def capture(repository, raw, manifest_pin, package_pin, provider_plan, provider_plan_pin,
            provider_value, provider_pin, provider_export, export_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private package authorization required")
    same(bundle._sha(raw), gate._digest(package_pin), "private package byte digest differs")
    manifest, members = bundle.open_package(raw, manifest_pin, authorized=True)
    gate.require(bundle.OPTIONAL_REPORT in members, "provider review requires retained native observation")
    roster, roster_pin, combined_plan, combined_pin = _provider_preflight(
        manifest, members, provider_plan, provider_plan_pin, provider_value, provider_pin,
        provider_export, export_pin)
    # Verify the provider receipt before inspecting local source. Stable
    # or unstable metadata may be a valid observation; a forged receipt
    # must not be used, even if its claimed blocker list is empty.
    provider_checked = provider.verify(provider_value, provider_pin, provider_plan, provider_plan_pin,
                                       roster, roster_pin, provider_export, export_pin)
    native = bundle.replay(repository, raw, manifest_pin, authorized=True,
                           expected_package_sha256=package_pin)
    n = gate.open_envelope(native, bundle.REPORT, native["sha256"])
    gate.require(n["native_assessment_recomputed"] is True and n["retained_observation_reproduced"] is True
                 and all(n[key] is False for key in bundle.FLAGS), "native replay state or authority differs")
    combined_value = n["native_combined_observation"]
    combined_value_pin = n["native_combined_observation_sha256"]
    same(n["previous_combined_observation_sha256"], combined_value_pin, "retained native observation pin differs")
    same(n["combined_plan_sha256"], combined_pin, "native replay plan differs")
    c = gate.open_envelope(combined_value, combined.REPORT, combined_value_pin)
    same(c["identity"], provider_checked["payload"]["identity"], "replayed provider and candidate scope differ")
    # Derive a source audit from immutable local Git; the original native
    # candidate already commits its exact digest. The packet is a fresh
    # projection, not a purported externally approved source decision.
    source = audit.capture(repository, roster, roster_pin)
    same(source["sha256"], c["source"]["dependency_report_sha256"],
         "derived dependency audit differs from native combined commitment")
    packet = packets.capture(repository, source, source["sha256"], roster, roster_pin)
    result_brief = brief.capture(
        repository, combined_plan, combined_pin, combined_value, combined_value_pin,
        roster, roster_pin, provider_plan, provider_plan_pin, provider_checked, provider_pin,
        provider_export, export_pin, source, source["sha256"], packet, packet["sha256"])
    q = gate.open_envelope(result_brief, brief.SCHEMA, result_brief["sha256"])
    same(q["combined_observation_sha256"], combined_value_pin, "review brief native observation differs")
    same(q["provider_observation_sha256"], provider_pin, "review brief provider observation differs")
    same(q["source_packet_sha256"], packet["sha256"], "review brief source packet differs")
    same(q["identity"], c["identity"], "review brief candidate identity differs")
    gate.require(all(q[key] is False for key in brief.FLAGS), "review brief claims unestablished authority")
    result = gate.seal(SCHEMA, {
        "manifest_sha256": manifest_pin,
        "package_sha256": package_pin,
        "native_replay_report_sha256": native["sha256"],
        "combined_observation_sha256": combined_value_pin,
        "combined_plan_sha256": combined_pin,
        "provider_plan_sha256": provider_plan_pin,
        "provider_export_sha256": export_pin,
        "provider_observation_sha256": provider_pin,
        "derived_dependency_audit_sha256": source["sha256"],
        "derived_source_packet_sha256": packet["sha256"],
        "derived_integration_brief_sha256": result_brief["sha256"],
        "identity": c["identity"],
        "native_combined_assessment_recomputed": True,
        "retained_native_combined_observation_reproduced": True,
        "retained_provider_observation_reproduced": True,
        "derived_dependency_audit_matches_native_commitment": True,
        "derived_source_packet": packet,
        "derived_integration_brief": result_brief,
        "observed_blockers": q["observed_blockers"],
        "no_reported_combined_or_provider_blockers": q["no_reported_combined_or_provider_blockers"],
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "native provider review exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private package authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "native provider review does not reproduce")
    return result


def parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256",
                    "provider-observation", "provider-observation-sha256",
                    "provider-export", "provider-export-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return parser


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        for key in ("manifest_sha256", "package_sha256", "provider_plan_sha256",
                    "provider_observation_sha256", "provider_export_sha256"):
            gate._digest(getattr(a, key))
        raw = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
        inputs = (a.repository, raw, a.manifest_sha256, a.package_sha256,
                  gate.read_json(a.provider_plan), a.provider_plan_sha256,
                  gate.read_json(a.provider_observation), a.provider_observation_sha256,
                  gate.read_json(a.provider_export), a.provider_export_sha256)
        result = (capture(*inputs, authorized=a.confirm_private_custody)
                  if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs,
                         authorized=a.confirm_private_custody))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0 if result["payload"]["no_reported_combined_or_provider_blockers"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Native provider review unavailable; no merge conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
