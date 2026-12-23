"""Citation research extension of the canonical issue #160 source map.

This is a release-engineering adapter over the existing protected-lane
capability and master traceability gates. It extends an independently
retained baseline, never replaces its requirements or closes a gate.
All source observations use the original Git-object readers. No
candidate code, clinical evidence, provider calls or remote Git runs.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__:
    from . import issue160_capability_gate as cap
    from . import issue160_integration_gate as gate
    from . import issue160_master_traceability as trace
    from . import issue160_dependency_branch_audit as audit
else:
    import issue160_capability_gate as cap
    import issue160_integration_gate as gate
    import issue160_master_traceability as trace
    import issue160_dependency_branch_audit as audit

EXTENSION = "issue160-citation-capability-extension/1"
REPORT = "issue160-citation-combined-source-observation/1"
FLAGS = (
    "all_requirements_implemented", "full_integration_tests_verified",
    "semantic_equivalence_established", "independent_source_review_established",
    "clinical_validation", "scientific_maturity_established",
    "external_governance_established", "release_authorized",
    "merge_authorized", "supersession_authorized", "deployment_authorized",
)
LIMITATIONS = (
    "This developer-proposed extension preserves every canonical baseline capability and checklist row.",
    "Selected paths are source anchors, not proof of correct clinical behavior or semantic coverage.",
    "Candidate observations use the original exact Git capability and dependency audit services.",
    "Every earlier requirement, process gate and external dependency remains open.",
    "No live PR completeness, passing CI, independent review or clinical qualification is established.",
)
OWNER = "Citation research integration maintainer"
SCOPE_NOTE = (
    "Combined source-anchor map including detached citation research. "
    "Developer-proposed and not independent qualification or release authorization. "
    "Original protected-audit and institutional capability rows are preserved."
)
MAP_NOTE = (
    "Supplement the exact retained master checklist mapping with citation research source anchors. "
    "Existing row kinds, prerequisites, owner roles, workflows and remaining gaps are preserved; "
    "all clinical and external review gates remain open."
)


def _paths(modules, tests, documents, tools=()):
    paths = ["caeval/" + name + ".py" for name in modules]
    paths.extend("tests_unit/test_" + name + ".py" for name in tests)
    paths.extend("docs/" + name + ".md" for name in documents)
    paths.extend("tools/" + name + ".py" for name in tools)
    return [{"path": name, "kind": cap._kind(name)} for name in paths]


def _row(ident, stage, requirement, capability, remaining, categories, modules, tests, documents, tools=()):
    return {
        "id": ident, "stage": stage, "requirement": requirement,
        "capability": capability, "owner_role_proposed": OWNER,
        "remaining_gate": remaining, "gate_categories": list(categories),
        "artifacts": _paths(modules, tests, documents, tools),
    }


# Curated, narrow anchors from the citation-applicability development
# lane and its dependent integration branches. This is intentionally not
# an assertion that the whole citation evaluation family is runnable.
ADDITIONS = (
    _row("citation-applicability-research", "C", "§3, §6 / evidence-aware evaluator research",
         "Locked citation applicability and independent reference research",
         "Run exact combined CI and independently review endpoint definition, source authorization, reviewer independence, applicability and external replication.",
         ("runtime_acceptance", "clinical_study", "research_method_review", "external_governance"),
         ("citation_applicability", "citation_applicability_cohort", "citation_applicability_custody",
          "citation_applicability_dossier", "citation_reviewer_agreement", "citation_source_catalog",
          "citation_third_reader", "citation_third_reader_batches", "citation_review_batches"),
         ("citation_applicability", "citation_applicability_cohort", "citation_applicability_custody",
          "citation_applicability_dossier", "citation_reviewer_agreement", "citation_source_catalog",
          "citation_third_reader", "citation_third_reader_batches", "citation_review_batches"),
         ("CITATION_APPLICABILITY_QUALIFICATION", "CITATION_QUALIFICATION_CUSTODY_AND_LINEAGE",
          "CITATION_THIRD_READER_BATCHES")),
    _row("citation-controlled-source-handoff", "B", "§2, §6 / source lineage and controlled evidence handoff",
         "Controlled citation applicability bridge and source provenance",
         "Verify actual source ownership, permission, scope applicability and native institutional authorization independently; a source digest is not clinical evidence.",
         ("runtime_acceptance", "independent_security_review", "research_method_review", "external_governance"),
         ("citation_controlled_bridge", "citation_controlled_handoff", "citation_controlled_institution",
          "citation_controlled_provenance", "citation_controlled_screening"),
         ("citation_controlled_bridge", "citation_controlled_handoff", "citation_controlled_institution",
          "citation_controlled_provenance", "citation_controlled_screening", "citation_controlled_presentation"),
         ("CONTROLLED_CITATION_APPLICABILITY_BRIDGE",)),
    _row("citation-evaluator-presentation", "C", "§3 / evaluator identity and fixed evidence presentation",
         "Paired evaluator, batch and presentation commitments",
         "Independently qualify evaluator operating characteristics, common-mode errors, presentation effects and real execution provenance; no automated judge self-qualification.",
         ("runtime_acceptance", "clinical_study", "research_method_review"),
         ("citation_evaluator_artifacts", "citation_evaluator_batches", "citation_evaluator_comparison",
          "citation_evaluator_paired", "citation_evaluator_presentation", "citation_evaluator_version_monitor"),
         ("citation_evaluator_artifacts", "citation_evaluator_batches", "citation_evaluator_comparison",
          "citation_evaluator_paired", "citation_evaluator_version_monitor"),
         ("CITATION_EVALUATOR_AND_REFERENCE_RESEARCH", "CITATION_EVALUATOR_BATCHES")),
    _row("citation-protected-reference-cohorts", "C", "§3, §4 / separated matched and protected reference cohorts",
         "Matched and protected retained evaluator and policy research",
         "Independently verify prospectivity, separation, case-group independence, clinical labels, missingness and statistical interpretation on untouched external cohorts.",
         ("runtime_acceptance", "clinical_study", "research_method_review", "external_governance"),
         ("citation_evaluator_cohort", "citation_evaluator_cohort_retained",
          "citation_protected_policy_cohort", "citation_protected_retained_cohort",
          "citation_research_separation", "citation_screening_policy"),
         ("citation_evaluator_cohort", "citation_evaluator_cohort_retained",
          "citation_protected_policy_cohort", "citation_protected_retained_cohort",
          "citation_research_separation", "citation_screening_policy"),
         ("CITATION_RETAINED_EVALUATOR_COHORT", "CITATION_RESEARCH_CONTROLS")),
    _row("citation-native-retained-study", "B", "§2 / pinned study lifecycle and source lineage",
         "Retained native citation study bundle and original scientific replay",
         "Reproduce the exact native scientific inputs on independently approved data; preserve required component failure, source lineage and private custody without claiming clinical truth.",
         ("runtime_acceptance", "integration_review", "clinical_study", "independent_security_review"),
         ("citation_retained_study_bundle", "citation_retained_study_bundle_cli",
          "citation_retained_source_lineage", "citation_retained_execution",
          "citation_retained_group_integrity", "citation_retained_group_routing",
          "citation_retained_cohort_handoff", "citation_retained_handoff_dependency"),
         ("citation_retained_study_bundle", "citation_retained_study_bundle_cli",
          "citation_retained_source_lineage", "citation_retained_execution",
          "citation_retained_group_integrity", "citation_retained_group_routing",
          "citation_retained_cohort_handoff", "citation_retained_handoff_dependency"),
         ("CITATION_RETAINED_STUDY_BUNDLE", "CITATION_RETAINED_INTEGRITY_AND_LINEAGE",
          "CITATION_BATCHED_REVIEW_AND_RETAINED_EXECUTION")),
    _row("citation-detached-custody", "B", "§2, §10 / restricted detached transport and private filesystem",
         "Exact detached indexes and role-bound native metadata validation",
         "Re-run descriptor-bound race, symlink, permission, roster and resource tests on supported platforms. Independent privacy/security review and actual hospital approval remain necessary.",
         ("runtime_acceptance", "independent_security_review", "integration_review", "external_governance"),
         ("citation_private_directory", "citation_retained_study_export",
          "citation_retained_detached_schema", "citation_retained_detached_lock",
          "citation_retained_detached_aggregates", "citation_retained_detached_lineage_details",
          "citation_retained_detached_supplements"),
         ("citation_private_directory", "citation_private_metadata", "citation_private_publication",
          "citation_indexed_member_validation", "citation_indexed_publication_completion",
          "citation_retained_study_export", "citation_retained_detached_index_projection",
          "citation_retained_detached_schema", "citation_retained_detached_ordered_reader"),
         ("CITATION_PRIVATE_DIRECTORY_HARDENING", "CITATION_RETAINED_STUDY_BUNDLE")),
    _row("citation-reference-revision", "F", "§8 / fixed reference revision and dependency review",
         "Native reference change, investigation and lifecycle monitoring",
         "Review affected claims through native governance; preserve past evidence and independent pins. Reference change does not establish improved clinical truth or transferred qualification.",
         ("runtime_acceptance", "research_method_review", "clinical_study", "integration_review"),
         ("citation_retained_reference_revision", "citation_retained_cohort_monitor",
          "citation_retained_bundle_investigation", "citation_retained_bundle_lifecycle",
          "citation_retained_investigation_worklist", "citation_retained_monitor_history"),
         ("citation_retained_reference_revision", "citation_retained_cohort_monitor",
          "citation_retained_bundle_investigation", "citation_retained_bundle_lifecycle",
          "citation_retained_investigation_worklist", "citation_retained_monitor_history",
          "citation_retained_adapter_preflight", "citation_retained_core_preflight"),
         ("CITATION_RETAINED_HANDOFF_AND_REFERENCE_REVISION",
          "CITATION_RETAINED_BUNDLE_INVESTIGATION_AND_LIFECYCLE", "CITATION_RETAINED_LIFECYCLE_MONITORING")),
    _row("citation-detached-history", "F", "§2, §8 / declared ordered reference history",
         "Independent pinned history and prefix structural checks",
         "Retain external checkpoint anchors and independently reproduce native source transports. Declared order and digest equality are not authenticated chronology or independent encounters.",
         ("runtime_acceptance", "research_method_review", "integration_review"),
         ("citation_retained_detached_pair", "citation_retained_detached_history",
          "citation_retained_detached_history_cli", "citation_retained_detached_history_structure"),
         ("citation_retained_detached_pair", "citation_retained_pair_header_preflight",
          "citation_retained_detached_history", "citation_retained_detached_history_structure"),
         ("CITATION_HISTORICAL_DETACHED_SEQUENCE", "CITATION_HISTORICAL_INDEX_PREFLIGHT")),
    _row("citation-transition-count-bounds", "D", "§4 / reference uncertainty and count constraint diagnostics",
         "Marginal transition bounds, aggregate consistency and exact native comparison",
         "Independently review mathematical assumptions, numerical and resource limits, and empirical relevance. Integer bounds are not clinical confidence intervals, task assignments or population risk.",
         ("runtime_acceptance", "research_method_review", "clinical_study"),
         ("citation_retained_detached_revision_bounds", "citation_retained_detached_revision_sensitivity",
          "citation_retained_detached_sensitivity_structure", "citation_retained_detached_transport_constraints",
          "citation_retained_detached_joint_diagnostic", "citation_retained_detached_sensitivity_history",
          "citation_retained_detached_native_revision_comparison"),
         ("citation_retained_detached_revision_bounds", "citation_retained_detached_revision_sensitivity",
          "citation_retained_detached_sensitivity_structure", "citation_retained_detached_transport_constraints",
          "citation_retained_detached_joint_diagnostic", "citation_retained_detached_sensitivity_history",
          "citation_retained_detached_native_revision_comparison", "citation_retained_native_matrix_regression"),
         ("CITATION_DETACHED_HISTORY_DIAGNOSTICS", "CITATION_DETACHED_AGGREGATE_CONSISTENCY")),
    _row("citation-integrated-dossier", "F", "§2, §8, §10 / independently reproducible detached dossier",
         "Frozen source intake, selected metadata replay and historical continuity",
         "Verify both canonical source and dossier replay in combined CI, independent pin retention, selection changes and lifecycle scope; no original scientific replay or clinical claim transfer from metadata alone.",
         ("runtime_acceptance", "integration_review", "independent_security_review", "research_method_review"),
         ("citation_retained_detached_workflow_plan", "citation_retained_detached_workflow",
          "citation_retained_detached_workflow_cli", "citation_retained_detached_workflow_intake",
          "citation_retained_detached_workflow_intake_cli", "citation_retained_detached_workflow_continuity",
          "citation_retained_detached_workflow_continuity_cli"),
         ("citation_retained_detached_workflow", "citation_retained_detached_workflow_cli",
          "citation_retained_detached_workflow_intake", "citation_retained_detached_workflow_intake_cli",
          "citation_retained_detached_workflow_continuity", "citation_retained_detached_workflow_continuity_cli",
          "citation_retained_workflow_replay_header"),
         ("CITATION_DETACHED_INTEGRATED_DOSSIER", "CITATION_DETACHED_WORKFLOW_INTAKE",
          "CITATION_DETACHED_DOSSIER_CONTINUITY")),
    _row("citation-restricted-review", "H", "§10 / local reviewer presentation and interface contract",
         "Restricted structured aggregate and human-readable dossier review",
         "Run exact combined installed and synthetic acceptance. Browser, scoped agent access, accessibility, independent security review and clinical usability remain separate gates.",
         ("runtime_acceptance", "integration_review", "independent_security_review", "external_governance"),
         ("citation_retained_detached_workflow_review", "citation_retained_detached_workflow_review_brief",
          "citation_retained_detached_workflow_review_cli", "citation_retained_detached_workflow_capabilities",
          "citation_retained_detached_workflow_capabilities_cli"),
         ("citation_retained_detached_workflow_review", "citation_retained_detached_workflow_review_brief",
          "citation_retained_detached_workflow_review_cli", "citation_retained_detached_workflow_capabilities",
          "citation_retained_detached_workflow_integration", "issue160_citation_wheel_acceptance",
          "issue160_citation_ci_evidence"),
         ("CITATION_DETACHED_DOSSIER_REVIEW", "ISSUE160_CITATION_WHEEL_ACCEPTANCE"),
         ("issue160_citation_wheel_acceptance", "issue160_citation_ci_evidence")),
    _row("citation-combined-source-traceability", "A", "§12 A, §13 / preserve both development lanes",
         "Canonical source-map extension and dependency preservation review",
         "Use independently retained exact source pins, complete Git history, full combined CI and independent semantic review. No supersession or main merge follows automatically from this report.",
         ("integration_review", "runtime_acceptance", "independent_security_review"),
         (), ("issue160_citation_traceability",),
         ("ISSUE160_CITATION_COMBINED_TRACEABILITY",),
         ("issue160_citation_traceability",)),
)

# Supplemental links to the original frozen checklist. Existing link
# rosters are never removed, and original row kinds remain unchanged.
# A missing or changed checklist ID refuses rather than silently mapping
# to a different requirement after the epic changes.
LINKS = {
    "r002": ("citation-combined-source-traceability", "citation-restricted-review"),
    "r007": ("citation-native-retained-study", "citation-controlled-source-handoff"),
    "r009": ("citation-evaluator-presentation", "citation-controlled-source-handoff"),
    "r010": ("citation-applicability-research", "citation-native-retained-study"),
    "r013": ("citation-detached-custody", "citation-detached-history", "citation-native-retained-study"),
    "r014": ("citation-reference-revision", "citation-integrated-dossier"),
    "r015": ("citation-protected-reference-cohorts", "citation-restricted-review"),
    "r016": ("citation-integrated-dossier", "citation-restricted-review"),
    "r018": ("citation-applicability-research", "citation-protected-reference-cohorts"),
    "r020": ("citation-evaluator-presentation", "citation-protected-reference-cohorts"),
    "r021": ("citation-protected-reference-cohorts",),
    "r022": ("citation-applicability-research", "citation-evaluator-presentation"),
    "r029": ("citation-transition-count-bounds",),
    "r035": ("citation-transition-count-bounds",),
    "r036": ("citation-transition-count-bounds", "citation-restricted-review"),
    "r045": ("citation-applicability-research", "citation-controlled-source-handoff"),
    "r052": ("citation-native-retained-study", "citation-combined-source-traceability"),
    "r060": ("citation-reference-revision", "citation-detached-history"),
    "r065": ("citation-integrated-dossier", "citation-detached-history"),
    "r075": ("citation-reference-revision", "citation-integrated-dossier"),
    "r079": ("citation-restricted-review",),
    "r081": ("citation-restricted-review",),
    "r082": ("citation-detached-custody", "citation-restricted-review"),
    "r089": ("citation-native-retained-study", "citation-integrated-dossier"),
    "r092": ("citation-applicability-research", "citation-native-retained-study"),
    "r093": ("citation-detached-custody", "citation-transition-count-bounds"),
    "r094": ("citation-combined-source-traceability", "citation-restricted-review"),
    "r097": ("citation-combined-source-traceability",),
}


def _same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _deny(payload):
    for flag in FLAGS:
        gate.require(payload[flag] is False, "combined source receipt claims unestablished authority")


def _baseline(checklist, checklist_pin, mapping, mapping_pin, spec, spec_pin):
    original = trace._pinned_checklist(checklist, checklist_pin)
    before = cap._pinned_spec(spec, spec_pin)
    old = trace.normalize_map(mapping, original, checklist_pin, before, spec_pin)
    gate.require(gate.digest(old) == gate._digest(mapping_pin), "baseline mapping pin differs")
    return original, old, before


def _extend_spec(before):
    old = {row["id"]: row for row in before["requirements"]}
    added = {row["id"]: row for row in ADDITIONS}
    gate.require(len(added) == len(ADDITIONS) and not set(old) & set(added),
                 "citation extension collides with existing capability")
    result = cap.normalize_spec({
        "schema": cap.SPEC, "issue": 160, "scope_note": SCOPE_NOTE,
        "requirements": [*before["requirements"], *ADDITIONS],
    })
    observed = {row["id"]: row for row in result["requirements"]}
    for ident, row in old.items():
        _same(observed[ident], row, "baseline capability row changed")
    gate.require(set(observed) == set(old) | set(added), "extended capability roster differs")
    return result


def _extend_map(original, old, before, after, checklist_pin):
    known = {row["id"] for row in old["rows"]}
    added = {row["id"] for row in ADDITIONS}
    gate.require(set(LINKS) <= known and set().union(*(set(x) for x in LINKS.values())) == added,
                 "citation checklist or capability link roster differs")
    result = []
    for row in old["rows"]:
        extra = LINKS.get(row["id"], ())
        gate.require(not extra or row["kind"] != "unmapped_gap",
                     "extension cannot silently promote an unmapped requirement")
        gate.require(len(set(extra)) == len(extra) and not set(extra) & set(row["capabilities"]),
                     "duplicate citation mapping link")
        result.append({**row, "capabilities": sorted([*row["capabilities"], *extra])})
    normalized = trace.normalize_map({
        "schema": trace.MAPPING, "checklist_sha256": checklist_pin,
        "capability_spec_sha256": cap.pin_spec(after), "scope_note": MAP_NOTE, "rows": result,
    }, original, checklist_pin, after, cap.pin_spec(after))
    rows = {r["id"]: r for r in normalized["rows"]}
    for row in old["rows"]:
        observed = rows[row["id"]]
        for field in row:
            if field != "capabilities":
                _same(observed[field], row[field], "baseline requirement field changed")
        gate.require(set(row["capabilities"]) <= set(observed["capabilities"]),
                     "baseline capability link lost")
    return normalized


def extend(checklist, checklist_pin, mapping, mapping_pin, spec, spec_pin):
    original, old, before = _baseline(checklist, checklist_pin, mapping, mapping_pin, spec, spec_pin)
    after = _extend_spec(before)
    new = _extend_map(original, old, before, after, checklist_pin)
    result = gate.seal(EXTENSION, {
        "checklist_sha256": checklist_pin,
        "baseline_mapping_sha256": mapping_pin,
        "baseline_capability_spec_sha256": spec_pin,
        "extended_mapping_sha256": gate.digest(new),
        "extended_capability_spec_sha256": cap.pin_spec(after),
        "baseline_capability_count": len(before["requirements"]),
        "added_capability_count": len(ADDITIONS),
        "extended_capability_count": len(after["requirements"]),
        "master_requirement_count": len(original["requirements"]),
        "supplemented_requirement_count": len(LINKS),
        "added_capability_ids": sorted(row["id"] for row in ADDITIONS),
        "supplemental_links": [{"requirement_id": key, "capability_ids": sorted(value)}
                               for key, value in sorted(LINKS.items())],
        "capability_spec": after, "requirement_map": new,
        "baseline_rows_and_remaining_gates_preserved": True,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "extension document exceeds limit")
    return result


def verify_extension(receipt, pin, *baseline):
    p = gate.open_envelope(receipt, EXTENSION, pin)
    _deny(p)
    observed = extend(*baseline)
    _same(observed, receipt, "citation extension does not reproduce")
    return observed


def _roster(roster, pin):
    p = audit.normalize(roster)
    gate.require(gate.digest(p) == gate._digest(pin), "combined dependency roster pin differs")
    return p


def _source_summary(dependency):
    rows = []
    for item in dependency["payload"]["branches"]:
        counts = item["candidate_counts"]
        rows.append({
            "number": item["number"],
            "head_commit": item["head_commit"],
            "head_is_ancestor_of_candidate": item["head_is_ancestor_of_candidate"],
            "changed_path_count": item["changed_path_count"],
            "candidate_counts": counts,
            "all_proposed_paths_match_candidate": item["all_proposed_paths_match_candidate"],
            "source_review_needed": not item["all_proposed_paths_match_candidate"],
            "semantic_review_still_required": True,
        })
    return rows


def capture(repository, roster, roster_pin, extension, extension_pin, *baseline):
    """Compose the canonical source observations on one exact candidate.

    The complete native reports remain included. A mismatch or missing
    anchor is an adverse observation, not an omitted row or a passing
    integration verdict.
    """
    ext = verify_extension(extension, extension_pin, *baseline)["payload"]
    frozen = _roster(roster, roster_pin)
    original, checklist_pin = baseline[:2]
    base = frozen["main_commit"]
    candidate = frozen["candidate_commit"]
    dependency = audit.capture(repository, roster, roster_pin)
    master = trace.capture(
        repository, base, candidate, original, checklist_pin,
        ext["requirement_map"], ext["extended_mapping_sha256"],
        ext["capability_spec"], ext["extended_capability_spec_sha256"])
    dp, mp = dependency["payload"], master["payload"]
    for field in ("candidate_commit", "candidate_tree_sha256"):
        _same(dp[field], mp[field], "combined source observations disagree")
    _same(dp["main_commit"], mp["base_commit"], "combined main observation differs")
    _same(dp["main_tree_sha256"], mp["base_tree_sha256"], "combined main tree differs")
    rows = _source_summary(dependency)
    missing = [row["id"] for row in mp["requirements"]
               if row["source_state"] == "selected_anchors_unavailable"]
    different = [row["number"] for row in rows if row["source_review_needed"]]
    result = gate.seal(REPORT, {
        "extension_sha256": extension_pin,
        "dependency_roster_sha256": roster_pin,
        "main_commit": base, "candidate_commit": candidate,
        "candidate_tree_sha256": dp["candidate_tree_sha256"],
        "dependency_report_sha256": dependency["sha256"],
        "master_traceability_sha256": master["sha256"],
        "dependency_branches": rows,
        "dependency_prs_requiring_source_review": different,
        "master_requirements_with_unavailable_anchors": missing,
        "all_declared_branch_proposals_match_candidate": not different,
        "all_selected_requirement_anchors_available": not missing and all(
            row["source_state"] != "no_selected_source_anchors" for row in mp["requirements"]),
        "closed_requirement_count": 0,
        "dependency_report": dependency,
        "master_traceability": master,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "combined source observation exceeds limit")
    return result


def verify(report, pin, repository, roster, roster_pin, extension, extension_pin, *baseline):
    p = gate.open_envelope(report, REPORT, pin)
    _deny(p)
    gate.require(p["extension_sha256"] == gate._digest(extension_pin) and
                 p["dependency_roster_sha256"] == gate._digest(roster_pin),
                 "combined receipt belongs to different retained inputs")
    observed = capture(repository, roster, roster_pin, extension, extension_pin, *baseline)
    _same(observed, report, "combined source observation does not reproduce")
    return observed


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("extend", "verify-extension", "capture", "verify"):
        command = sub.add_parser(action)
        for name in ("checklist", "checklist-sha256", "mapping", "mapping-sha256", "spec", "spec-sha256", "output"):
            command.add_argument("--" + name, required=True)
        if action != "extend":
            for name in ("extension", "extension-sha256"):
                command.add_argument("--" + name, required=True)
        if action in ("capture", "verify"):
            for name in ("repository", "roster", "roster-sha256"):
                command.add_argument("--" + name, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def _execute(a):
    for value in (a.checklist_sha256, a.mapping_sha256, a.spec_sha256):
        gate._digest(value)
    output = Path(a.output).resolve()
    gate.require(not Path(a.output).exists() and not Path(a.output).is_symlink(), "new output file required")
    if a.action in ("capture", "verify"):
        root = Path(a.repository).resolve(strict=True)
        gate.require(root != output and root not in output.parents, "write outside reviewed repository")
        gate._digest(a.roster_sha256)
    if a.action != "extend":
        gate._digest(a.extension_sha256)
    if a.action == "verify":
        gate._digest(a.report_sha256)
    baseline = (gate.read_json(a.checklist), a.checklist_sha256,
                gate.read_json(a.mapping), a.mapping_sha256, gate.read_json(a.spec), a.spec_sha256)
    if a.action == "extend":
        return extend(*baseline)
    extension = gate.read_json(a.extension)
    if a.action == "verify-extension":
        return verify_extension(extension, a.extension_sha256, *baseline)
    args = (a.repository, gate.read_json(a.roster), a.roster_sha256, extension, a.extension_sha256, *baseline)
    if a.action == "capture":
        return capture(*args)
    return verify(gate.read_json(a.report), a.report_sha256, *args)


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        gate.write_json(a.output, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Combined citation source evidence unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
