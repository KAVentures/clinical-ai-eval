"""Private directory custody for complete distinct-candidate acceptance replay.

This is an operator convenience layer over the canonical cross-PR provider
review. It binds exact member bytes in an independently retained manifest
without copying packages, extracting ZIP paths or executing candidate code.
Byte custody inspection is deliberately separate from native replay.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_cross_pr_native_acceptance as native
from . import issue160_cross_pr_provider_review as review
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

MANIFEST = "issue160-cross-pr-acceptance-dossier-manifest/1"
CUSTODY = "issue160-cross-pr-acceptance-dossier-custody/1"
REPLAY = "issue160-cross-pr-acceptance-dossier-replay/1"
NATIVE_PLAN = "native-plan.json"
ACCEPTANCE = "native-acceptance.json"
HANDOFF = "source-handoff.json"
PROVIDER_PLAN = "provider-review-plan.json"
PROVIDER_REPORT = "provider-review.json"
PREVIOUS_PACKAGE = "previous-package.zip"
CURRENT_PACKAGE = "current-package.zip"
PROVIDER_NAMES = tuple(
    side + "-provider-" + member + ".json"
    for side in ("previous", "current") for member in ("plan", "observation", "export")
)
PACKAGES = (PREVIOUS_PACKAGE, CURRENT_PACKAGE)
JSON_NAMES = (NATIVE_PLAN, ACCEPTANCE, HANDOFF, PROVIDER_PLAN, PROVIDER_REPORT, *PROVIDER_NAMES)
NAMES = tuple(sorted((*JSON_NAMES, *PACKAGES)))
LIMITS = {**dict.fromkeys(JSON_NAMES, gate.MAX_DOC_BYTES),
          **dict.fromkeys(PACKAGES, bundle.MAX_PACKAGE)}
MAX_MANIFEST_BYTES = 64 * 1024
MAX_BYTES = native.MAX_PAIR_BYTES + review.MAX_PROVIDER_BYTES + 5 * gate.MAX_DOC_BYTES
FLAGS = tuple(sorted(set(review.FLAGS) | {
    "directory_authorship_authenticated", "directory_safe_to_disclose",
    "original_provider_access_repeated", "candidate_code_executed",
    "historical_evidence_transferred",
}))
LIMITATIONS = (
    "This dossier binds exact bytes in a private fixed-roster directory; it does not authenticate authorship.",
    "The independently retained provider plan and review pins remain the semantic trust anchors.",
    "Custody inspection checks byte and pin consistency, not native source or CI replay.",
    "Full replay recomputes both native packages, source handoff and canonical provider observations.",
    "The retained input bytes, not any later filesystem state, are the replay inputs.",
    "The directory is not encrypted by this tool and must remain in restricted custody.",
    "No review, clinical qualification, supersession, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _members(data):
    gate.require(isinstance(data, dict) and set(data) == set(NAMES),
                 "exact private dossier member roster required")
    total = package_bytes = provider_bytes = 0
    rows = []
    for name in NAMES:
        raw = data[name]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= LIMITS[name],
                     "invalid dossier member byte size")
        total += len(raw)
        if name in PACKAGES:
            package_bytes += len(raw)
        elif name in PROVIDER_NAMES:
            provider_bytes += len(raw)
        gate.require(total <= MAX_BYTES and package_bytes <= native.MAX_PAIR_BYTES
                     and provider_bytes <= review.MAX_PROVIDER_BYTES,
                     "private dossier aggregate byte budget exceeded")
        rows.append({"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw)})
    return rows


def _semantic_header(data, plan_pin, report_pin):
    # The outer pins are independent. Native plan, handoff, package and
    # provider member pins are all linked by those canonical documents.
    docs = {name: bundle._json(data[name]) for name in JSON_NAMES}
    plan = docs[PROVIDER_PLAN]
    report = docs[PROVIDER_REPORT]
    p = review.check_plan(plan, plan_pin)
    r = gate.open_envelope(report, review.REPORT, report_pin)
    gate.require(isinstance(r, dict) and all(key in r for key in
                 ("plan_sha256", "native_plan_sha256", "native_acceptance_sha256",
                  "private_custody_required", "independent_review_required",
                  "closed_requirement_count", *review.FLAGS)), "invalid dossier review header")
    gate.require(r["private_custody_required"] is True and r["independent_review_required"] is True
                 and type(r["closed_requirement_count"]) is int and r["closed_requirement_count"] == 0
                 and all(r[key] is False for key in review.FLAGS),
                 "retained dossier review claims unestablished authority")
    same(r["plan_sha256"], plan_pin, "retained dossier review plan differs")
    same(r["native_plan_sha256"], p["native_plan_sha256"], "retained native plan differs")
    same(r["native_acceptance_sha256"], p["native_acceptance_sha256"], "retained native acceptance differs")
    native_plan = native.check_plan(docs[NATIVE_PLAN], p["native_plan_sha256"])
    gate.open_envelope(docs[ACCEPTANCE], native.REPORT, p["native_acceptance_sha256"])
    native._handoff_header(docs[HANDOFF], native_plan["handoff_sha256"],
                           native_plan["previous"], native_plan["current"])
    for side, name in (("previous", PREVIOUS_PACKAGE), ("current", CURRENT_PACKAGE)):
        desc = native_plan[side]
        same(bundle._sha(data[name]), desc["package_sha256"], "dossier native package bytes differ")
        pins = p[side + "_provider"]
        provider_plan, observation, export = [
            docs[side + "-provider-" + member + ".json"]
            for member in ("plan", "observation", "export")]
        a = gate.open_envelope(provider_plan, review.provider.PLAN, pins["plan_sha256"])
        b = gate.open_envelope(observation, review.provider.REPORT, pins["observation_sha256"])
        gate.require(isinstance(a, dict) and "identity" in a and isinstance(b, dict) and "identity" in b,
                     "invalid dossier provider identity header")
        same(a["identity"], desc["identity"], "dossier provider plan identity differs")
        same(b["identity"], desc["identity"], "dossier provider observation identity differs")
        same(review.provider.export_pin(export), pins["export_sha256"], "dossier provider export differs")
    return docs, native_plan


def build(data, provider_plan_pin, provider_report_pin, *, authorized=False):
    """Seal exact bytes after metadata preflight, without native source replay."""
    gate.require(authorized is True, "explicit private dossier custody authorization required")
    members = _members(data)
    _, p = _semantic_header(data, provider_plan_pin, provider_report_pin)
    value = gate.seal(MANIFEST, {
        "provider_review_plan_sha256": gate._digest(provider_plan_pin),
        "provider_review_sha256": gate._digest(provider_report_pin),
        "previous_identity": p["previous"]["identity"],
        "current_identity": p["current"]["identity"],
        "members": members, "private_custody_required": True, "encrypted_by_tool": False,
        "native_replay_performed": False, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(value)) <= MAX_MANIFEST_BYTES, "dossier manifest exceeds limit")
    return value


def _manifest(value, pin):
    p = gate.open_envelope(value, MANIFEST, pin)
    gate.fields(p, ("provider_review_plan_sha256", "provider_review_sha256", "previous_identity",
                    "current_identity", "members", "private_custody_required", "encrypted_by_tool",
                    "native_replay_performed", *FLAGS, "limitations"))
    for name in ("provider_review_plan_sha256", "provider_review_sha256"):
        gate._digest(p[name])
    a, b = [native.ci._identity_fields(p[key]) for key in ("previous_identity", "current_identity")]
    same(a["repository"].casefold(), b["repository"].casefold(), "dossier repository differs")
    same(a["repository_id"], b["repository_id"], "dossier repository ID differs")
    same(a["repository"].casefold(), native.audit.REPOSITORY.casefold(), "dossier repository outside issue 160")
    gate.require(a["pr_number"] != b["pr_number"] and a["run_id"] != b["run_id"],
                 "dossier requires distinct PR and workflow identities")
    gate.require(p["private_custody_required"] is True and p["encrypted_by_tool"] is False
                 and p["native_replay_performed"] is False and all(p[k] is False for k in FLAGS),
                 "dossier manifest claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "dossier limitations differ")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) == len(NAMES), "invalid dossier member roster")
    names = []
    total = package_bytes = provider_bytes = 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name, size = row["name"], row["size_bytes"]
        gate.require(isinstance(name, str) and name in LIMITS, "unexpected dossier member")
        names.append(name)
        gate.require(type(size) is int and 0 < size <= LIMITS[name], "invalid dossier member size")
        gate._digest(row["sha256"])
        total += size
        if name in PACKAGES:
            package_bytes += size
        elif name in PROVIDER_NAMES:
            provider_bytes += size
    same(names, list(NAMES), "dossier member order or roster differs")
    gate.require(total <= MAX_BYTES and package_bytes <= native.MAX_PAIR_BYTES
                 and provider_bytes <= review.MAX_PROVIDER_BYTES, "dossier aggregate budget exceeded")
    gate.require(len(gate.canonical(value)) <= MAX_MANIFEST_BYTES, "dossier manifest exceeds limit")
    return p


def _read_directory(path, expected=None):
    root = Path(path)
    gate.require(root.is_dir() and not root.is_symlink(), "private dossier directory required")
    same(sorted(x.name for x in root.iterdir()), list(NAMES), "private dossier directory roster differs")
    data = {}
    total = package_bytes = provider_bytes = 0
    for name in NAMES:
        maximum = min(LIMITS[name], MAX_BYTES-total)
        if name in PACKAGES:
            maximum = min(maximum, native.MAX_PAIR_BYTES-package_bytes)
        elif name in PROVIDER_NAMES:
            maximum = min(maximum, review.MAX_PROVIDER_BYTES-provider_bytes)
        if expected is not None:
            maximum = min(maximum, expected[name]["size_bytes"])
        raw = bundle._read_regular(root / name, maximum)
        if expected is not None:
            same(len(raw), expected[name]["size_bytes"], "dossier member byte size differs")
            same(bundle._sha(raw), expected[name]["sha256"], "dossier member byte digest differs")
        total += len(raw)
        if name in PACKAGES:
            package_bytes += len(raw)
        elif name in PROVIDER_NAMES:
            provider_bytes += len(raw)
        data[name] = raw
    same(sorted(x.name for x in root.iterdir()), list(NAMES), "dossier directory changed during read")
    return data


def capture(directory, provider_plan_pin, provider_report_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private dossier custody authorization required")
    return build(_read_directory(directory), provider_plan_pin, provider_report_pin, authorized=True)


def _open(directory, manifest, pin, provider_plan_pin, provider_report_pin):
    p = _manifest(manifest, pin)
    same(p["provider_review_plan_sha256"], gate._digest(provider_plan_pin), "independent review plan pin differs")
    same(p["provider_review_sha256"], gate._digest(provider_report_pin), "independent review report pin differs")
    data = _read_directory(directory, {row["name"]: row for row in p["members"]})
    same(build(data, provider_plan_pin, provider_report_pin, authorized=True), manifest,
         "dossier manifest does not reproduce")
    return data


def inspect_custody(directory, manifest, pin, provider_plan_pin, provider_report_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private dossier custody authorization required")
    data = _open(directory, manifest, pin, provider_plan_pin, provider_report_pin)
    return gate.seal(CUSTODY, {
        "manifest_sha256": pin, "provider_review_plan_sha256": provider_plan_pin,
        "provider_review_sha256": provider_report_pin, "member_count": len(data),
        "retained_bytes_match": True, "native_replay_performed": False,
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def replay(repository, directory, manifest, pin, provider_plan_pin, provider_report_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private dossier custody authorization required")
    data = _open(directory, manifest, pin, provider_plan_pin, provider_report_pin)
    docs = {name: bundle._json(data[name]) for name in JSON_NAMES}
    previous, current = [tuple(docs[side + "-provider-" + member + ".json"]
                               for member in ("plan", "observation", "export"))
                         for side in ("previous", "current")]
    actual = review.verify(docs[PROVIDER_REPORT], provider_report_pin, repository,
                           docs[PROVIDER_PLAN], provider_plan_pin, docs[NATIVE_PLAN],
                           docs[ACCEPTANCE], docs[HANDOFF], data[PREVIOUS_PACKAGE],
                           data[CURRENT_PACKAGE], previous, current, authorized=True)
    p = actual["payload"]
    result = gate.seal(REPLAY, {
        "manifest_sha256": pin, "provider_review_plan_sha256": provider_plan_pin,
        "provider_review_sha256": actual["sha256"], "member_count": len(data),
        "previous_identity": p["previous"]["identity"], "current_identity": p["current"]["identity"],
        "native_acceptance_sha256": p["native_acceptance_sha256"],
        "source_handoff_sha256": p["source_handoff_sha256"],
        "current_blocker_count": p["current_blocker_count"],
        "current_blockers": p["current"]["observed_blockers"],
        "no_reported_current_combined_or_provider_blockers": p["no_reported_current_combined_or_provider_blockers"],
        "retained_bytes_match": True, "native_replay_performed": True,
        "retained_provider_review_reproduced": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "dossier replay exceeds limit")
    return result


def verify(report, report_pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private dossier custody authorization required")
    gate.open_envelope(report, REPLAY, report_pin)
    result = replay(*inputs, authorized=True)
    same(report, result, "dossier native replay does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "inspect", "replay", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--provider-plan-sha256", required=True)
    parser.add_argument("--provider-report-sha256", required=True)
    parser.add_argument("--manifest")
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private dossier custody authorization required")
        protected = [args.repository, args.directory] + [x for x in (args.manifest, args.report) if x is not None]
        target = bundle._target(args.output, *protected)
        pins = (args.provider_plan_sha256, args.provider_report_sha256)
        if args.action == "capture":
            gate.require(all(x is None for x in (args.manifest, args.manifest_sha256, args.report, args.report_sha256)),
                         "capture does not accept existing manifest or report")
            value = capture(args.directory, *pins, authorized=True)
        else:
            gate.require(args.manifest and args.manifest_sha256, "independent dossier manifest pin required")
            manifest = gate.read_json(args.manifest)
            inputs = (args.directory, manifest, args.manifest_sha256, *pins)
            if args.action == "verify":
                gate.require(args.report and args.report_sha256, "independent replay report pin required")
                value = verify(gate.read_json(args.report), args.report_sha256,
                               args.repository, *inputs, authorized=True)
            else:
                gate.require(args.report is None and args.report_sha256 is None, "unexpected report input")
                value = (inspect_custody(*inputs, authorized=True) if args.action == "inspect"
                         else replay(args.repository, *inputs, authorized=True))
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError):
        print("cross-PR private acceptance dossier refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
