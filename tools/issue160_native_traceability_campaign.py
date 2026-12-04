"""Reproduce the canonical frozen master source inventory on both candidates.

This is source evidence only: 98 checklist rows and their existing
curated capability map remain separate from software acceptance,
scientific qualification, security review and institutional governance.
The original native source campaign pin must independently reproduce.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_capability_gate as cap
from . import issue160_citation_traceability as citation
from . import issue160_integration_gate as gate
from . import issue160_master_review_order as ordering
from . import issue160_master_traceability as master
from . import issue160_native_source_campaign as campaign
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-native-traceability-campaign-plan/1"
REPORT = "issue160-native-traceability-campaign/1"
FLAGS = tuple(sorted(set(campaign.FLAGS) | set(citation.FLAGS) | set(master.FLAGS) |
                     set(ordering.FLAGS) | set(cap.AUTHORITY) | {
                         "all_requirements_implemented", "all_software_functionality_verified",
                         "all_source_anchors_semantically_approved", "test_execution_replayed",
                         "master_mapping_independently_approved",
                     }))
LIMITATIONS = (
    "The original source campaign and exact source tree associations independently reproduce.",
    "The original canonical checklist, mapping and capability spec are pinned separately; their citation extension reproduces.",
    "All frozen requirement and capability rows are retained as source observations, not clinical or software maturity claims.",
    "Changed selected source, missing anchors and review dependencies are projected through the original review-order engine.",
    "Full tree changes outside selected anchors remain visible; unchanged selected sources do not prove behavioral equivalence.",
    "No review, requirement, merge, release, deployment or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(source_plan_pin, source_report_pin, checklist_pin, mapping_pin, capability_pin):
    return gate.seal(PLAN, {"source_plan_sha256": gate._digest(source_plan_pin),
                            "source_campaign_sha256": gate._digest(source_report_pin),
                            "checklist_sha256": gate._digest(checklist_pin),
                            "baseline_mapping_sha256": gate._digest(mapping_pin),
                            "baseline_capability_spec_sha256": gate._digest(capability_pin),
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


PIN_FIELDS = ("source_plan_sha256", "source_campaign_sha256", "checklist_sha256",
              "baseline_mapping_sha256", "baseline_capability_spec_sha256")


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(*(p[key] for key in PIN_FIELDS)), "traceability campaign plan differs")
    return p


def _baseline(p, documents):
    gate.require(isinstance(documents, (tuple, list)) and len(documents) == 3,
                 "exact original checklist, mapping and capability specification required")
    checklist, mapping, spec = documents
    baseline = (checklist, p["checklist_sha256"], mapping, p["baseline_mapping_sha256"],
                spec, p["baseline_capability_spec_sha256"])
    extension = citation.extend(*baseline)
    citation.verify_extension(extension, extension["sha256"], *baseline)
    return baseline, extension


def _native(repository, target, roster, roster_pin, baseline, extension, source_summary):
    observation = citation.capture(repository, roster, roster_pin, extension, extension["sha256"], *baseline)
    citation.verify(observation, observation["sha256"], repository, roster, roster_pin,
                    extension, extension["sha256"], *baseline)
    p = observation["payload"]
    same(p["dependency_report_sha256"], source_summary["native_audit_sha256"],
         "traceability dependency audit differs from original native source campaign")
    same(p["candidate_commit"], target["checkout_sha"], "traceability candidate checkout differs")
    same(p["candidate_tree_sha256"], source_summary["checkout_complete_tree_sha256"],
         "traceability candidate tree differs from original native audit")
    ext = extension["payload"]
    snapshot = cap.capture(repository, target["checkout_sha"], ext["capability_spec"],
                           ext["extended_capability_spec_sha256"])
    cap.verify(repository, snapshot, snapshot["sha256"], ext["capability_spec"],
               ext["extended_capability_spec_sha256"])
    same(snapshot["sha256"], p["master_traceability"]["payload"]["candidate_snapshot_sha256"],
         "traceability capability snapshot differs")
    return observation, snapshot


def _summary(observation, snapshot):
    p = observation["payload"]
    m, c = p["master_traceability"]["payload"], snapshot["payload"]
    requirements, capabilities = [], []
    for row in m["requirements"]:
        requirements.append({"id": row["id"], "kind": row["kind"], "source_state": row["source_state"],
                             "linked_capability_count": len(row["linked_capabilities"]),
                             "selected_anchor_count": len(row["selected_paths"]),
                             "present_test_anchor_count": len(row["test_anchors_on_candidate"]),
                             "source_location_counts": row["source_location_counts"],
                             "software_maturity_established": False, "scientific_maturity_established": False,
                             "requirement_closed": False})
    for row in c["requirements"]:
        artifacts = row["artifacts"]
        counts = Counter(item["state"] for item in artifacts)
        capabilities.append({"id": row["id"], "stage": row["stage"], "source_state": row["state"],
                             "selected_anchor_count": len(artifacts),
                             "present_anchor_count": counts["present"],
                             "unavailable_anchor_count": len(artifacts) - counts["present"],
                             "gate_categories": row["gate_categories"], "independent_review_required": True})
    same(len(requirements), m["requirement_count"], "master requirement denominator differs")
    same(sum(row["selected_anchor_count"] for row in requirements), m["selected_artifact_reference_count"],
         "master artifact reference denominator differs")
    unique = m["unique_selected_artifacts"]
    return {"combined_source_observation_sha256": observation["sha256"],
            "master_traceability_sha256": p["master_traceability_sha256"],
            "capability_snapshot_sha256": snapshot["sha256"],
            "candidate_commit": p["candidate_commit"], "candidate_complete_tree_sha256": p["candidate_tree_sha256"],
            "requirement_count": m["requirement_count"], "capability_count": len(capabilities),
            "mapping_kind_counts": m["mapping_kind_counts"], "requirement_source_state_counts": m["source_state_counts"],
            "capability_source_state_counts": {state: sum(row["source_state"] == state for row in capabilities)
                                                for state in cap.STATES},
            "unique_master_selected_anchor_count": len(unique),
            "unique_master_selected_anchors_unavailable": sum(row["candidate_state"] != "present" for row in unique),
            "master_selected_anchor_reference_count": m["selected_artifact_reference_count"],
            "requirements": requirements, "capabilities": capabilities,
            "master_traceability_reproduced": True, "capability_snapshot_reproduced": True}


def _comparison(old, new, repositories, keys, targets):
    a, b = old["payload"]["master_traceability"], new["payload"]["master_traceability"]
    projected = ordering._observations(a, b)
    rows = [{"id": row["id"], "wave": row["wave"], "kind": row["kind"],
             "changed_base_anchor_count": len(row["changed_base_anchors"]),
             "changed_candidate_anchor_count": len(row["changed_candidate_anchors"]),
             "unavailable_candidate_anchor_count": len(row["unavailable_candidate_anchors"]),
             "affected_prerequisites": row["affected_prerequisites"],
             "direct_selected_source_review_needed": row["direct_selected_source_review_needed"],
             "transitive_prerequisite_review_needed": row["transitive_prerequisite_review_needed"],
             "selected_source_review_needed": row["selected_source_review_needed"],
             "requirement_review_still_open": True} for row in projected["requirements"]]
    before, after = [gate.Git(repositories[key]).tree(target["checkout_sha"])
                     for key, target in zip(keys, targets)]
    same(gate._tree_digest(before), a["payload"]["candidate_tree_sha256"], "previous complete tree differs")
    same(gate._tree_digest(after), b["payload"]["candidate_tree_sha256"], "current complete tree differs")
    paths = sorted(set(before) | set(after))
    gate.require(len(paths) <= gate.MAX_PATHS, "complete candidate path union exceeds limit")
    changed = {path for path in paths if before.get(path) != after.get(path)}
    selected = {row["path"] for row in projected["selected_artifacts"]}
    selected_changed = {row["path"] for row in projected["selected_artifacts"]
                        if row["candidate_change"] not in ("unchanged", "missing_both")}
    same(changed & selected, selected_changed, "master selected changes differ from complete tree")
    return {"review_waves": projected["review_waves"], "requirements": rows,
            "open_requirement_count": projected["open_requirement_count"],
            "selected_source_review_needed_count": projected["selected_source_review_needed_count"],
            "base_selected_source_change_counts": projected["base_selected_source_change_counts"],
            "candidate_selected_source_change_counts": projected["candidate_selected_source_change_counts"],
            "complete_tree_changed": projected["candidate_complete_tree_changed"],
            "complete_candidate_delta_count": len(changed),
            "selected_master_candidate_delta_count": len(selected_changed),
            "candidate_delta_outside_selected_master_anchors_count": len(changed - selected),
            "all_source_review_still_required": True}


def capture(repositories, plan, plan_pin, source_plan, documents, *, authorized=False):
    gate.require(authorized is True, "explicit private traceability campaign authorization required")
    p = check_plan(plan, plan_pin)
    sp = campaign.check_plan(source_plan, p["source_plan_sha256"])
    baseline, extension = _baseline(p, documents)
    observed = campaign.capture(repositories, source_plan, p["source_plan_sha256"], authorized=True)
    same(observed["sha256"], p["source_campaign_sha256"], "original native source campaign pin differs")
    s = observed["payload"]
    candidates = sp["spec"]["candidates"]
    keys = [str(row["target"]["pr_number"]) for row in candidates]
    results = [_native(repositories[key], row["target"], row["roster"], pin, baseline, extension, summary)
               for key, row, pin, summary in zip(keys, candidates, sp["roster_sha256"], (s["previous"], s["current"]))]
    old, new = results
    result = gate.seal(REPORT, {"plan_sha256": plan_pin, "source_campaign_sha256": observed["sha256"],
                                "checklist_sha256": p["checklist_sha256"],
                                "baseline_mapping_sha256": p["baseline_mapping_sha256"],
                                "baseline_capability_spec_sha256": p["baseline_capability_spec_sha256"],
                                "citation_extension_sha256": extension["sha256"],
                                "extended_mapping_sha256": extension["payload"]["extended_mapping_sha256"],
                                "extended_capability_spec_sha256": extension["payload"]["extended_capability_spec_sha256"],
                                "previous": _summary(*old), "current": _summary(*new),
                                "comparison": _comparison(old[0], new[0], repositories, keys,
                                                          [row["target"] for row in candidates]),
                                "private_custody_required": True, "independent_review_required": True,
                                "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
                                "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "traceability campaign summary exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private traceability campaign authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "traceability campaign does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for field in PIN_FIELDS:
        parser.add_argument("--" + field.replace("_", "-"))
    for name in ("source-plan", "checklist", "mapping", "capability-spec", "previous-repository",
                 "current-repository", "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private traceability campaign authorization required")
        locations = (args.source_plan, args.checklist, args.mapping, args.capability_spec, args.previous_repository,
                     args.current_repository, args.plan, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        pins = [getattr(args, field) for field in PIN_FIELDS]
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in (*locations, args.plan_sha256, args.report_sha256)),
                         "freeze requires only independently retained source and baseline pins")
            result = freeze(*pins)
        else:
            gate.require(all(x is None for x in pins) and all(locations[:7]) and args.plan_sha256,
                         "capture and verify require original source campaign and baseline documents")
            plan, source_plan = gate.read_json(args.plan), gate.read_json(args.source_plan)
            p = check_plan(plan, args.plan_sha256)
            sp = campaign.check_plan(source_plan, p["source_plan_sha256"])
            keys = [str(row["target"]["pr_number"]) for row in sp["spec"]["candidates"]]
            repositories = dict(zip(keys, (args.previous_repository, args.current_repository)))
            documents = tuple(gate.read_json(path) for path in locations[1:4])
            inputs = (repositories, plan, args.plan_sha256, source_plan, documents)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained traceability campaign pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private native traceability campaign refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
