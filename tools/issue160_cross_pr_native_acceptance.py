"""Independently replay native source/CI packages for two distinct candidate PRs.

This Stage A adapter joins the canonical private combined replay and exact
cross-PR source handoff. A prior candidate's successful test, release
receipt or source observation is never substituted for the current one.
The source-only handoff remains usable without any CI package.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_candidate_continuity as continuity
from . import issue160_ci_evidence as ci
from . import issue160_combined_candidate_evidence as combined
from . import issue160_cross_pr_source_handoff as handoff
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-cross-pr-native-acceptance-plan/1"
REPORT = "issue160-cross-pr-native-acceptance/1"
MAX_PAIR_BYTES = 2 * bundle.MAX_PACKAGE
MAX_PLAN_BYTES = 32 * 1024
DESCRIPTOR_FIELDS = (
    "identity", "package_sha256", "manifest_sha256", "combined_plan_sha256",
    "combined_observation_sha256", "dependency_roster_sha256", "source_candidate_commit",
)
FLAGS = tuple(sorted((set(bundle.FLAGS) | set(handoff.FLAGS) | set(continuity.FLAGS)) - {
    "previous_assessment_independently_replayed", "current_assessment_independently_replayed",
} | {
    "historical_ci_transferred", "historical_release_receipt_transferred",
    "current_release_authorized", "current_review_completed",
    "historical_blocker_independently_resolved", "provider_chronology_authenticated",
}))
LIMITATIONS = (
    "Both independently pinned private packages must reproduce their retained native combined observations.",
    "The canonical native release evidence accepts main-target PRs only; this tool does not relax that identity contract.",
    "Both source audit commitments and complete tested source trees must match the independently retained cross-PR handoff.",
    "Different PRs require distinct workflow run identities even when their checkout trees match.",
    "Equal job names, outcome counts, artifact commitments or release IDs do not authorize reuse of historical evidence.",
    "Disappearing blockers are no longer observed in the supplied report, not independently resolved.",
    "Provider authenticity, clinical qualification, full runtime integrity and external approval remain unestablished.",
    "The comparison is privately retained, not an instruction to merge, close dependencies or deploy.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _descriptor(value):
    gate.fields(value, DESCRIPTOR_FIELDS)
    ident = ci._identity_fields(value["identity"])
    source = ci._oid(value["source_candidate_commit"])
    gate.require(source in (ident["head_sha"], ident["checkout_sha"]),
                 "source candidate is neither exact head nor tested checkout")
    return {"identity": ident, **{
        key: gate._digest(value[key]) for key in DESCRIPTOR_FIELDS
        if key not in ("identity", "source_candidate_commit")
    }, "source_candidate_commit": source}


def _scope(previous, current):
    a, b = previous["identity"], current["identity"]
    same(a["repository"].casefold(), b["repository"].casefold(), "different repositories")
    same(a["repository_id"], b["repository_id"], "different repository IDs")
    same(a["repository"].casefold(), audit.REPOSITORY.casefold(), "outside issue-160 repository")
    gate.require(a["pr_number"] != b["pr_number"], "distinct PR identities required")
    gate.require(a["run_id"] != b["run_id"], "different PRs cannot share one workflow run identity")
    for key in ("package_sha256", "manifest_sha256", "combined_plan_sha256",
                "combined_observation_sha256", "dependency_roster_sha256"):
        gate.require(previous[key] != current[key], "distinct candidate commitments required")


def freeze(previous, current, handoff_pin):
    a, b = _descriptor(previous), _descriptor(current)
    _scope(a, b)
    value = gate.seal(PLAN, {
        "previous": a, "current": b, "handoff_sha256": gate._digest(handoff_pin),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(value)) <= MAX_PLAN_BYTES, "comparison plan exceeds limit")
    return value


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("previous", "current", "handoff_sha256", "private_custody_required",
                    *FLAGS, "limitations"))
    same(value, freeze(p["previous"], p["current"], p["handoff_sha256"]),
         "native comparison plan does not reproduce")
    return p


def _package(raw, manifest_pin, package_pin):
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= bundle.MAX_PACKAGE,
                 "bounded private native package required")
    same(bundle._sha(raw), gate._digest(package_pin), "native package byte digest differs")
    manifest, members = bundle.open_package(raw, manifest_pin, authorized=True)
    m = manifest["payload"]
    pins = m["semantic_pins"]
    gate.require(bundle.OPTIONAL_REPORT in members and pins["combined_observation_sha256"] is not None,
                 "native comparison requires a retained combined observation")
    native_plan = bundle._json(members["combined-plan.json"])
    cp = combined._header(native_plan, pins["combined_plan_sha256"])
    retained = bundle._json(members[bundle.OPTIONAL_REPORT])
    rp = gate.open_envelope(retained, combined.REPORT, pins["combined_observation_sha256"])
    same(m["identity"], cp["identity"], "package and plan candidate identity differ")
    same(rp["identity"], cp["identity"], "retained and plan candidate identity differ")
    same(rp["plan_sha256"], pins["combined_plan_sha256"], "retained native plan differs")
    same(cp["dependency_roster_sha256"], pins["dependency_roster_sha256"], "native roster pin differs")
    roster = handoff._pinned(bundle._json(members["roster.json"]), pins["dependency_roster_sha256"])
    same(roster["candidate_pr"], cp["identity"]["pr_number"], "package roster PR differs")
    same(roster["main_commit"], cp["identity"]["base_sha"], "package roster base differs")
    same(roster["candidate_commit"], cp["source_candidate_commit"], "package source candidate differs")
    descriptor = _descriptor({
        "identity": m["identity"], "package_sha256": package_pin, "manifest_sha256": manifest_pin,
        "combined_plan_sha256": pins["combined_plan_sha256"],
        "combined_observation_sha256": pins["combined_observation_sha256"],
        "dependency_roster_sha256": pins["dependency_roster_sha256"],
        "source_candidate_commit": cp["source_candidate_commit"],
    })
    return descriptor, roster


def describe(raw, manifest_pin, package_pin, *, authorized=False):
    """Metadata preflight only; the resulting descriptor is not native replay."""
    gate.require(authorized is True, "explicit private comparison custody authorization required")
    return _package(raw, manifest_pin, package_pin)[0]


def _handoff_header(value, pin, a, b):
    p = gate.open_envelope(value, handoff.SCHEMA, pin)
    gate.require(isinstance(p, dict) and all(key in p for key in
                 ("repository", "issue", "previous", "current", *handoff.FLAGS)),
                 "invalid retained source handoff header")
    same(p["repository"], audit.REPOSITORY, "handoff repository differs")
    same(p["issue"], 160, "handoff issue differs")
    gate.require(all(p[key] is False for key in handoff.FLAGS),
                 "handoff claims unestablished authority")
    for key, desc in (("previous", a), ("current", b)):
        row = p[key]
        gate.fields(row, ("pr", "roster_sha256", "audit_sha256", "main_commit",
                          "candidate_commit", "candidate_tree_sha256"))
        for field in ("audit_sha256", "candidate_tree_sha256"):
            gate._digest(row[field])
        same(row["pr"], desc["identity"]["pr_number"], "handoff PR identity differs")
        same(row["roster_sha256"], desc["dependency_roster_sha256"], "handoff roster pin differs")
        same(row["main_commit"], desc["identity"]["base_sha"], "handoff main commit differs")
        same(row["candidate_commit"], desc["source_candidate_commit"], "handoff source commit differs")
    return p


def _preflight(plan, plan_pin, value, previous_raw, current_raw):
    p = check_plan(plan, plan_pin)
    gate.require(isinstance(previous_raw, bytes) and isinstance(current_raw, bytes)
                 and 0 < len(previous_raw) + len(current_raw) <= MAX_PAIR_BYTES,
                 "native comparison pair exceeds byte budget")
    _handoff_header(value, p["handoff_sha256"], p["previous"], p["current"])
    descriptors, rosters = [], []
    for key, raw in (("previous", previous_raw), ("current", current_raw)):
        row = p[key]
        desc, roster = _package(raw, row["manifest_sha256"], row["package_sha256"])
        same(desc, row, "package descriptor differs from independently pinned plan")
        descriptors.append(desc)
        rosters.append(roster)
    return p, descriptors, rosters


def _native(repository, raw, desc, source):
    receipt = bundle.replay(repository, raw, desc["manifest_sha256"], authorized=True,
                            expected_package_sha256=desc["package_sha256"])
    p = gate.open_envelope(receipt, bundle.REPORT, receipt["sha256"])
    gate.require(p["native_assessment_recomputed"] is True and p["retained_observation_reproduced"] is True
                 and p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in bundle.FLAGS), "native replay authority or state differs")
    for key in ("identity", "package_sha256", "manifest_sha256", "combined_plan_sha256"):
        same(p[key], desc[key], "native replay descriptor differs")
    same(p["previous_combined_observation_sha256"], desc["combined_observation_sha256"],
         "native retained observation pin differs")
    same(p["native_combined_observation_sha256"], desc["combined_observation_sha256"],
         "native combined observation pin differs")
    observed = p["native_combined_observation"]
    result = continuity._snapshot(repository, observed, desc["combined_observation_sha256"])
    cp = observed["payload"]
    same(cp["source"]["dependency_report_sha256"], source["audit_sha256"],
         "native dependency report differs from source handoff")
    same(result["checkout_binding"]["source_candidate_commit"], source["candidate_commit"],
         "native source commit differs from handoff")
    same(result["checkout_binding"]["checkout_complete_tree_sha256"], source["candidate_tree_sha256"],
         "native tested tree differs from handoff source tree")
    same(p["reported_observation_complete"], result["observed_complete"], "native observation state differs")
    return {
        "descriptor": desc, "native_replay_sha256": receipt["sha256"],
        "native_observation_sha256": result["report_sha256"],
        "source_audit_sha256": source["audit_sha256"],
        "source_tree_sha256": source["candidate_tree_sha256"],
        "native_snapshot": result, "supplied_archives": p["supplied_archives"],
        "ci_export_provenance_replayed": p["ci_export_provenance_replayed"],
        "ci_export_observation_sha256": p["ci_export_observation_sha256"],
        "retained_native_observation_reproduced": True,
        "independent_review_required": True,
    }


def _comparison(old, new):
    a, b = old["native_snapshot"], new["native_snapshot"]
    i, j = a["identity"], b["identity"]
    return {
        "same_head_commit": i["head_sha"] == j["head_sha"],
        "same_base_commit": i["base_sha"] == j["base_sha"],
        "same_checkout_commit": i["checkout_sha"] == j["checkout_sha"],
        "same_checkout_tree": i["checkout_tree_sha"] == j["checkout_tree_sha"],
        "same_source_tree": old["source_tree_sha256"] == new["source_tree_sha256"],
        "same_core_release_id": a["core_release_id"] == b["core_release_id"],
        "same_signing_release_id": a["signing_release_id"] == b["signing_release_id"],
        "previous_workflow": a["workflow"], "current_workflow": b["workflow"],
        "job_changes": continuity._changes(a["jobs"], b["jobs"]),
        "citation_step_changes": continuity._changes(a["citation_steps"], b["citation_steps"]),
        "payload_step_changes": continuity._changes(a["payload_steps"], b["payload_steps"]),
        "archive_report_changes": continuity._changes(a["archive_report_pins"], b["archive_report_pins"]),
        "supplied_archive_delta": continuity._delta(old["supplied_archives"], new["supplied_archives"]),
        "blocker_delta": continuity._delta(a["blockers"], b["blockers"]),
        "missing_source_anchor_delta": continuity._delta(a["source"]["missing_anchors"],
                                                         b["source"]["missing_anchors"]),
        "unanchored_requirement_delta": continuity._delta(a["source"]["unanchored_requirements"],
                                                          b["source"]["unanchored_requirements"]),
        "dependency_review_delta": continuity._delta(a["source"]["dependencies_requiring_review"],
                                                     b["source"]["dependencies_requiring_review"]),
    }


def _capture_preflight(repository, plan_pin, value, previous_raw, current_raw, preflight):
    """Internal projection after exact plan and package preflight."""
    p, descriptors, rosters = preflight
    a, b = descriptors
    first, second = rosters
    native_handoff = handoff.verify(value, p["handoff_sha256"], repository,
                                    first, a["dependency_roster_sha256"],
                                    second, b["dependency_roster_sha256"], authorized=True)
    h = native_handoff["payload"]
    old = _native(repository, previous_raw, a, h["previous"])
    new = _native(repository, current_raw, b, h["current"])
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "handoff_sha256": p["handoff_sha256"],
        "previous": old, "current": new, "comparison": _comparison(old, new),
        "candidate_relation": h["candidate_relation"], "main_relation": h["main_relation"],
        "candidate_changed_path_count": h["candidate_delta"]["changed_path_count"],
        "native_source_handoff_reproduced": True,
        "previous_assessment_independently_replayed": True,
        "current_assessment_independently_replayed": True,
        "current_observation_complete": new["native_snapshot"]["observed_complete"],
        "current_blockers": new["native_snapshot"]["blockers"],
        "new_pr_exact_review_required": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "native comparison report exceeds limit")
    return result


def capture(repository, plan, plan_pin, value, previous_raw, current_raw, *, authorized=False):
    gate.require(authorized is True, "explicit private comparison custody authorization required")
    preflight = _preflight(plan, plan_pin, value, previous_raw, current_raw)
    return _capture_preflight(repository, plan_pin, value, previous_raw, current_raw, preflight)


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private comparison custody authorization required")
    gate.open_envelope(report, REPORT, pin)
    expected = capture(*inputs, authorized=True)
    same(report, expected, "cross-PR native acceptance does not reproduce")
    return expected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--previous-package", required=True)
    parser.add_argument("--current-package", required=True)
    parser.add_argument("--previous-manifest-sha256")
    parser.add_argument("--previous-package-sha256")
    parser.add_argument("--current-manifest-sha256")
    parser.add_argument("--current-package-sha256")
    parser.add_argument("--handoff", required=True)
    parser.add_argument("--handoff-sha256")
    parser.add_argument("--plan")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private comparison custody authorization required")
        protected = [args.repository, args.previous_package, args.current_package, args.handoff]
        if args.plan is not None:
            protected.append(args.plan)
        if args.report is not None:
            protected.append(args.report)
        target = bundle._target(args.output, *protected)
        value = gate.read_json(args.handoff)
        previous = bundle._read_regular(args.previous_package, min(bundle.MAX_PACKAGE, MAX_PAIR_BYTES))
        current = bundle._read_regular(args.current_package, min(bundle.MAX_PACKAGE, MAX_PAIR_BYTES-len(previous)))
        pins = (args.previous_manifest_sha256, args.previous_package_sha256,
                args.current_manifest_sha256, args.current_package_sha256, args.handoff_sha256)
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in
                         (args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only independently retained input pins")
            a = describe(previous, pins[0], pins[1], authorized=True)
            b = describe(current, pins[2], pins[3], authorized=True)
            result = freeze(a, b, pins[4])
            _handoff_header(value, pins[4], a, b)
        else:
            gate.require(all(x is None for x in pins) and args.plan and args.plan_sha256,
                         "capture and verify require an exact plan and no replacement pins")
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256, value, previous, current)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verify requires independent report pin")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError):
        print("cross-PR native acceptance refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
