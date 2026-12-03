"""Evidence-backed master capability matrix for the exact combined candidate.

Use the existing pinned private combined replay, canonical source audit,
capability inventory and master traceability. The matrix is a projection
of those native observations; it neither grades clinical safety nor
assigns test success to an individual requirement based on a CI job.
Selected anchors are not complete source coverage. Proposed owners and
workflows remain developer-proposed, not institutional commitments.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import sys

from . import issue160_capability_gate as cap
from . import issue160_citation_traceability as source
from . import issue160_combined_candidate_evidence as combined
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_master_review_order as order
from . import issue160_master_traceability as trace
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-native-capability-matrix/1"
ANCHOR_STATES = ("present", "missing", "wrong_type")
PATH_DISPOSITIONS = ("present_identical_to_reviewed_main", "present_changed_from_reviewed_main",
                     "present_only_on_candidate", "unavailable_on_candidate")
FLAGS = tuple(sorted(set(bundle.FLAGS) | set(trace.FLAGS) | set(cap.AUTHORITY) | {
    "live_main_head_verified",
    "individual_test_execution_verified",
    "source_anchor_semantics_verified",
    "requirements_fully_delivered",
    "all_code_reviewed",
    "requirement_maturity_established",
}))
LIMITATIONS = (
    "The main commit is the frozen reviewed base, not an assertion about the current main branch.",
    "Exact selected path presence or equality does not prove functionality, coverage or semantic equivalence.",
    "Exact dependency proposal path associations are navigation evidence, not proof of implementation ownership.",
    "CI job and archive states apply to the entire exact checkout; no per-requirement test execution is inferred.",
    "The matrix retains developer-proposed workflows, owners, prerequisites and remaining gaps.",
    "Every requirement remains open; software, scientific and institutional qualification are separate.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _index(rows, key):
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(ident not in result, "duplicate capability matrix subject")
        result[ident] = row
    return result


def _counts(values, categories):
    counts = Counter(values)
    gate.require(set(counts) <= set(categories), "unknown matrix state")
    return {key: counts[key] for key in categories}


def _disposition(row):
    if row["candidate_state"] != "present":
        return "unavailable_on_candidate"
    if row["base_state"] != "present":
        return "present_only_on_candidate"
    if row["base_entry"] == row["candidate_entry"]:
        return "present_identical_to_reviewed_main"
    return "present_changed_from_reviewed_main"


def _artifact_rows(base, candidate, spec):
    """Project exact selected source observations with one row per path.

    Shared paths remain one exact source object, while every capability
    and requirement retains its full explicit reference denominator.
    """
    bp, cp = base["payload"], candidate["payload"]
    b = _index(bp["requirements"], "id")
    c = _index(cp["requirements"], "id")
    spec_rows = _index(spec["requirements"], "id")
    same(sorted(b), sorted(c), "base/candidate capability roster differs")
    same(sorted(b), sorted(spec_rows), "capability spec roster differs")
    selected = {}
    capabilities_by_path = defaultdict(list)
    for ident in sorted(spec_rows):
        before, after = b[ident], c[ident]
        declared = spec_rows[ident]
        for field in ("stage", "requirement", "capability", "owner_role_proposed",
                      "remaining_gate", "gate_categories"):
            same(before[field], declared[field], "base capability metadata differs")
            same(after[field], declared[field], "candidate capability metadata differs")
        old, new = _index(before["artifacts"], "path"), _index(after["artifacts"], "path")
        expected = _index(declared["artifacts"], "path")
        same(sorted(old), sorted(new), "base/candidate selected artifact roster differs")
        same(sorted(old), sorted(expected), "selected artifact specification differs")
        for path in sorted(expected):
            a, z = old[path], new[path]
            same(a["kind"], expected[path]["kind"], "base artifact kind differs")
            same(z["kind"], expected[path]["kind"], "candidate artifact kind differs")
            record = {"path": path, "kind": a["kind"], "base_entry": a["entry"],
                      "candidate_entry": z["entry"], "base_state": a["state"],
                      "candidate_state": z["state"], "location": trace._location(a, z)}
            if path in selected:
                same(selected[path], record, "shared exact path observation differs")
            selected[path] = record
            capabilities_by_path[path].append(ident)
    same(len(selected), bp["unique_selected_artifact_count"], "base artifact count differs")
    same(len(selected), cp["unique_selected_artifact_count"], "candidate artifact count differs")
    return selected, capabilities_by_path


def _proposal_index(dependency, selected):
    """Associate exact path references only, without inferring file-prefix ownership."""
    p = dependency["payload"]
    branches = _index(p["branches"], "number")
    refs = defaultdict(list)
    selected_by_branch = {}
    total = 0
    for number, branch in sorted(branches.items()):
        paths = _index(branch["paths"], "path")
        same(len(paths), branch["changed_path_count"], "dependency proposal path count differs")
        total += len(paths)
        linked = []
        for path in sorted(set(paths) & set(selected)):
            row = paths[path]
            artifact = selected[path]
            same(row["main_entry"], artifact["base_entry"], "proposal and base artifact differ")
            same(row["candidate_entry"], artifact["candidate_entry"], "proposal and candidate artifact differ")
            refs[path].append({
                "dependency_pr": number,
                "head_commit": branch["head_commit"],
                "fork_commit": branch["fork_commit"],
                "change_kind": row["change_kind"],
                "main_state": row["main_state"],
                "candidate_state": row["candidate_state"],
                "proposed_entry": row["proposed_entry"],
            })
            linked.append(path)
        selected_by_branch[number] = linked
    same(total, p["source_reference_count"], "dependency proposal reference count differs")
    rows = [{
        "dependency_pr": number,
        "head_commit": branch["head_commit"],
        "fork_commit": branch["fork_commit"],
        "all_proposed_paths_match_candidate": branch["all_proposed_paths_match_candidate"],
        "all_proposed_paths_match_reviewed_main": branch["all_proposed_paths_match_main"],
        "changed_path_count": branch["changed_path_count"],
        "exact_selected_paths": selected_by_branch[number],
        "exact_selected_path_count": len(selected_by_branch[number]),
        "other_proposed_path_count": branch["changed_path_count"] - len(selected_by_branch[number]),
        "semantic_review_still_required": True,
    } for number, branch in sorted(branches.items())]
    return refs, rows


def _path_counts(paths, selected):
    rows = [selected[path] for path in paths]
    return {
        "selected_path_count": len(rows),
        "kind_counts": _counts((row["kind"] for row in rows), cap.KINDS),
        "base_state_counts": _counts((row["base_state"] for row in rows), ANCHOR_STATES),
        "candidate_state_counts": _counts((row["candidate_state"] for row in rows), ANCHOR_STATES),
        "disposition_counts": _counts((_disposition(row) for row in rows), PATH_DISPOSITIONS),
        "present_test_anchors": [row["path"] for row in rows
                                 if row["kind"] == "test" and row["candidate_state"] == "present"],
        "unavailable_anchors": [row["path"] for row in rows if row["candidate_state"] != "present"],
        "changed_present_anchors": [row["path"] for row in rows if _disposition(row) in (
            "present_changed_from_reviewed_main", "present_only_on_candidate")],
    }


def _gate_rows(categories):
    # These are retained obligations, not automatic readiness states.
    return [{"category": category, "qualification_established": False,
             "independent_review_required": True} for category in sorted(set(categories))]


def _capabilities(base, candidate, spec, selected, proposals, master):
    a = _index(base["payload"]["requirements"], "id")
    b = _index(candidate["payload"]["requirements"], "id")
    linked = defaultdict(list)
    for row in master["requirements"]:
        for ident in row["capabilities"]:
            linked[ident].append(row["id"])
    rows = []
    for row in spec["requirements"]:
        ident = row["id"]
        paths = [item["path"] for item in row["artifacts"]]
        counts = _path_counts(paths, selected)
        same(counts["base_state_counts"], a[ident]["artifact_counts"], "base capability denominator differs")
        same(counts["candidate_state_counts"], b[ident]["artifact_counts"], "candidate capability denominator differs")
        rows.append({
            "id": ident,
            "stage": row["stage"],
            "requirement": row["requirement"],
            "capability": row["capability"],
            "owner_role_proposed": row["owner_role_proposed"],
            "remaining_gate": row["remaining_gate"],
            "gate_categories": row["gate_categories"],
            "gate_obligations": _gate_rows(row["gate_categories"]),
            "base_source_state": a[ident]["state"],
            "candidate_source_state": b[ident]["state"],
            "selected_paths": paths,
            "linked_master_requirement_ids": sorted(linked[ident]),
            "exact_path_dependency_prs": sorted({ref["dependency_pr"] for path in paths for ref in proposals[path]}),
            **counts,
            "runtime_acceptance": "not_established_per_capability",
            "software_maturity": "not_established_by_selected_sources",
            "scientific_maturity": "not_established_by_selected_sources",
            "independent_review_required": True,
        })
    return rows


def _requirements(master, capabilities, selected, proposals):
    by_id = _index(master["requirements"], "id")
    caps = _index(capabilities, "id")
    wave_by_id = {ident: index for index, wave in enumerate(order._waves(by_id), 1) for ident in wave}
    rows = []
    requirements_by_path = defaultdict(list)
    for row in master["requirements"]:
        ident = row["id"]
        linked = [caps[key] for key in row["capabilities"]]
        paths = sorted({path for item in linked for path in item["selected_paths"]})
        same(paths, row["selected_paths"], "master selected anchor roster differs")
        counts = _path_counts(paths, selected)
        same(counts["present_test_anchors"], row["test_anchors_on_candidate"],
             "master present test anchor roster differs")
        same(_counts((selected[path]["location"] for path in paths), trace.LOCATIONS),
             row["source_location_counts"], "master selected location denominator differs")
        for path in paths:
            requirements_by_path[path].append(ident)
        categories = sorted({category for item in linked for category in item["gate_categories"]})
        rows.append({
            "id": ident,
            "section": row["section"],
            "text": row["text"],
            "mapping_kind": row["kind"],
            "owner_role_proposed": row["owner_role_proposed"],
            "workflow_proposed": row["workflow"],
            "remaining_gap": row["remaining_gap"],
            "prerequisites": row["prerequisites"],
            "review_wave": wave_by_id[ident],
            "linked_capability_ids": row["capabilities"],
            "linked_capability_count": len(linked),
            "source_state": row["source_state"],
            "selected_paths": paths,
            "exact_path_dependency_prs": sorted({ref["dependency_pr"] for path in paths for ref in proposals[path]}),
            "linked_gate_categories": categories,
            "linked_gate_obligations": _gate_rows(categories),
            **counts,
            "individual_test_execution": "not_established_by_combined_ci",
            "software_maturity": row["software_maturity"],
            "scientific_maturity": row["scientific_maturity"],
            "requirement_closed": False,
            "independent_review_required": True,
        })
    same(len(rows), master["requirement_count"], "master requirement count differs")
    same(sum(row["selected_path_count"] for row in rows), master["selected_artifact_reference_count"],
         "master path reference denominator differs")
    return rows, requirements_by_path


def _summaries(rows, key, categories=None):
    if categories is None:
        categories = sorted({row[key] for row in rows})
    groups = []
    for category in categories:
        members = [row for row in rows if row[key] == category]
        groups.append({
            "group": category,
            "requirement_ids": [row["id"] for row in members],
            "requirement_count": len(members),
            "source_state_counts": _counts((row["source_state"] for row in members), trace.ROW_STATES),
            "selected_path_reference_count": sum(row["selected_path_count"] for row in members),
            "closed_requirement_count": 0,
        })
    return groups


def _source_reports(repository, manifest, members, observed):
    identity, plan, plan_pin, prior, prior_pin, args = bundle._decode(
        members, manifest["payload"]["semantic_pins"])
    c = gate.open_envelope(observed, combined.REPORT, observed["sha256"])
    same(c["plan_sha256"], plan_pin, "combined plan differs")
    same(c["identity"], identity, "combined identity differs")
    same(prior_pin, observed["sha256"], "retained combined commitment differs")
    roster, roster_pin, extension, extension_pin = args[:4]
    baseline = args[6]
    ext = source.verify_extension(extension, extension_pin, *baseline)["payload"]
    source_report = source.capture(repository, roster, roster_pin, extension, extension_pin, *baseline)
    p = gate.open_envelope(source_report, source.REPORT, c["source"]["report_sha256"])
    same(p["master_traceability_sha256"], c["source"]["master_traceability_sha256"],
         "native master traceability commitment differs")
    same(p["dependency_report_sha256"], c["source"]["dependency_report_sha256"],
         "native dependency report commitment differs")
    master = gate.open_envelope(p["master_traceability"], trace.REPORT, p["master_traceability_sha256"])
    dependency = p["dependency_report"]
    d = gate.open_envelope(dependency, audit.REPORT, p["dependency_report_sha256"])
    for value, flags in ((p, source.FLAGS), (master, trace.FLAGS), (d, audit.FLAGS)):
        gate.require(all(value[key] is False for key in flags), "native source claims unestablished authority")
    same(master["base_commit"], identity["base_sha"], "matrix reviewed main differs")
    same(master["candidate_commit"], c["checkout_binding"]["source_candidate_commit"],
         "matrix candidate source differs")
    same(master["candidate_tree_sha256"], c["checkout_binding"]["checkout_complete_tree_sha256"],
         "matrix source tree differs from tested checkout")
    spec, spec_pin = ext["capability_spec"], ext["extended_capability_spec_sha256"]
    base = cap.capture(repository, master["base_commit"], spec, spec_pin)
    candidate = cap.capture(repository, master["candidate_commit"], spec, spec_pin)
    same(base["sha256"], master["base_snapshot_sha256"], "reviewed main capability snapshot differs")
    same(candidate["sha256"], master["candidate_snapshot_sha256"], "candidate capability snapshot differs")
    return c, p, master, dependency, spec, base, candidate


def _project(repository, manifest, members, native, manifest_pin, package_pin):
    n = gate.open_envelope(native, bundle.REPORT, native["sha256"])
    gate.require(n["native_assessment_recomputed"] is True and n["retained_observation_reproduced"] is True
                 and all(n[key] is False for key in bundle.FLAGS), "matrix requires retained native replay")
    observed = n["native_combined_observation"]
    same(n["native_combined_observation_sha256"], n["previous_combined_observation_sha256"],
         "retained native observation differs")
    c, source_payload, master, dependency, spec, base, candidate = _source_reports(
        repository, manifest, members, observed)
    selected, capability_refs = _artifact_rows(base, candidate, spec)
    proposals, branch_rows = _proposal_index(dependency, selected)
    capabilities = _capabilities(base, candidate, spec, selected, proposals, master)
    requirements, requirement_refs = _requirements(master, capabilities, selected, proposals)
    master_paths = _index(master["unique_selected_artifacts"], "path")
    same(sorted(master_paths), sorted(requirement_refs), "master selected unique path roster differs")
    for path in master_paths:
        same(master_paths[path], selected[path], "master selected artifact observation differs")
    missing = [row["id"] for row in requirements if row["source_state"] == "selected_anchors_unavailable"]
    unanchored = [row["id"] for row in requirements if row["source_state"] == "no_selected_source_anchors"]
    same(missing, c["source"]["master_requirements_with_unavailable_anchors"], "native missing requirement roster differs")
    same(unanchored, c["source"]["master_requirements_without_selected_anchors"], "native unanchored requirement roster differs")
    artifacts = [{
        **selected[path],
        "disposition": _disposition(selected[path]),
        "linked_capability_ids": sorted(capability_refs[path]),
        "linked_master_requirement_ids": sorted(requirement_refs[path]),
        "exact_dependency_proposals": proposals[path],
    } for path in sorted(selected)]
    result = gate.seal(SCHEMA, {
        "issue": 160,
        "manifest_sha256": manifest_pin,
        "package_sha256": package_pin,
        "native_replay_report_sha256": native["sha256"],
        "combined_observation_sha256": observed["sha256"],
        "combined_plan_sha256": c["plan_sha256"],
        "source_report_sha256": c["source"]["report_sha256"],
        "master_traceability_sha256": source_payload["master_traceability_sha256"],
        "dependency_report_sha256": source_payload["dependency_report_sha256"],
        "checklist_sha256": master["checklist_sha256"],
        "extended_mapping_sha256": master["mapping_sha256"],
        "extended_capability_spec_sha256": master["capability_spec_sha256"],
        "identity": c["identity"],
        "checkout_binding": c["checkout_binding"],
        "reviewed_main_snapshot_sha256": base["sha256"],
        "candidate_snapshot_sha256": candidate["sha256"],
        "reviewed_main_commit": master["base_commit"],
        "candidate_source_commit": master["candidate_commit"],
        "reviewed_main_complete_tree_sha256": master["base_tree_sha256"],
        "candidate_complete_tree_sha256": master["candidate_tree_sha256"],
        "mapping_scope_note": master["mapping_scope_note"],
        "capability_scope_note": spec["scope_note"],
        "requirements": requirements,
        "requirement_count": len(requirements),
        "requirement_source_state_counts": _counts((row["source_state"] for row in requirements), trace.ROW_STATES),
        "requirements_by_mapping_kind": _summaries(requirements, "mapping_kind", trace.KINDS),
        "requirements_by_section": _summaries(requirements, "section"),
        "requirements_by_proposed_owner": _summaries(requirements, "owner_role_proposed"),
        "review_waves": _summaries(requirements, "review_wave"),
        "missing_source_requirement_ids": missing,
        "unanchored_requirement_ids": unanchored,
        "capabilities": capabilities,
        "capability_count": len(capabilities),
        "capability_source_state_counts": _counts((row["candidate_source_state"] for row in capabilities), cap.STATES),
        "selected_artifacts": artifacts,
        "unique_selected_artifact_count": len(artifacts),
        "unique_selected_artifact_dispositions": _counts((row["disposition"] for row in artifacts), PATH_DISPOSITIONS),
        "capability_artifact_reference_count": sum(row["selected_path_count"] for row in capabilities),
        "master_artifact_reference_count": sum(row["selected_path_count"] for row in requirements),
        "dependency_proposals": branch_rows,
        "declared_dependency_count": len(branch_rows),
        "global_ci_observation": c["ci"],
        "global_release_payload_observation": c["release_payload"],
        "global_integration_blockers": c["integration_observation_blockers"],
        "global_reported_observation_complete": c["declared_source_and_ci_observations_complete"],
        "native_combined_observation_reproduced": True,
        "all_frozen_requirements_represented": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "capability matrix exceeds limit")
    return result


def capture(repository, raw, manifest_pin, package_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private matrix authorization required")
    same(bundle._sha(raw), gate._digest(package_pin), "private package byte digest differs")
    manifest, members = bundle.open_package(raw, manifest_pin, authorized=True)
    gate.require(bundle.OPTIONAL_REPORT in members, "matrix requires retained combined observation")
    native = bundle.replay(repository, raw, manifest_pin, authorized=True,
                           expected_package_sha256=package_pin)
    return _project(repository, manifest, members, native, manifest_pin, package_pin)


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private matrix authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "native capability matrix does not reproduce")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = p.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        raw = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
        inputs = (a.repository, raw, a.manifest_sha256, a.package_sha256)
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs,
                         authorized=a.confirm_private_custody))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0 if result["payload"]["global_reported_observation_complete"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Native capability matrix unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
