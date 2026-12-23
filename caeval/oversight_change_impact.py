"""Read-only dependency-aware retest planning.

A research sidecar for native claim, manifest and version reassessment
services. No clinical claim, institutional state or authorization is modified.
"""
from collections import defaultdict, deque

from . import oversight_audit as audit
from . import oversight_change_identity as identity

INVENTORY_SCHEMA = "protected-change-evidence-inventory/1"
REPORT_SCHEMA = "protected-change-impact-report/1"
MAX_NODES = 800
MAX_EDGES = 8000
RETEST_TYPES = {
    "historical_fact": (),
    "measurement_method": ("method_replay", "independent_method_review"),
    "evaluator_qualification": ("untouched_evaluator_qualification",),
    "clinical_study": ("fresh_independent_reference_study",),
    "clinical_claim": ("scope_specific_claim_reassessment",),
    "workflow_validation": ("workflow_and_fallback_rehearsal",),
    "security_validation": ("security_boundary_retest",),
    "monitor_validation": ("monitor_coverage_and_failure_retest",),
    "governance_record": ("authorized_governance_review",),
}
FULL_DEPENDENCY = frozenset(RETEST_TYPES) - {"historical_fact", "measurement_method"}
METHOD_REQUIRED = frozenset(("clinical_endpoint", "reference_protocol",
                             "sampling_protocol", "scoring_implementation"))
STATES = frozenset(("available", "unavailable", "conflicting", "withdrawn"))
GROUP_RETEST = {
    "model": ("target_identity_verification", "matched_and_fresh_target_retest"),
    "application": ("end_to_end_application_retest",),
    "prompt": ("matched_and_fresh_target_retest",),
    "runtime": ("runtime_behavior_retest",),
    "retrieval": ("retrieval_and_grounding_retest",),
    "tools": ("tool_permission_and_failure_retest",),
    "pipeline": ("pipeline_and_data_integrity_retest",),
    "policy": ("policy_escalation_and_fallback_retest",),
    "workflow": ("workflow_and_human_factors_retest",),
    "population": ("target_population_external_validation",),
    "clinical_definition": ("clinical_reference_and_endpoint_review",),
    "reference": ("independent_reference_requalification",),
    "evaluator": ("untouched_evaluator_qualification",),
    "study": ("study_protocol_and_reproducibility_review",),
    "monitoring": ("monitor_coverage_and_failure_retest",),
}


def _node(raw, baseline_scope):
    audit._fields(raw, ("evidence_id", "kind", "artifact_sha256", "scope_sha256",
                        "state", "recorded_at", "expires_at", "component_roles",
                        "parents", "dependency_basis_sha256"), "invalid evidence row")
    key = audit._token(raw["evidence_id"])
    kind, state = raw["kind"], raw["state"]
    audit._require(isinstance(kind, str) and kind in RETEST_TYPES and
                   isinstance(state, str) and state in STATES, "invalid evidence state or kind")
    digest = raw["artifact_sha256"]
    if state != "unavailable" or digest is not None:
        digest = audit._digest(digest)
    scope = audit._digest(raw["scope_sha256"])
    audit._require(scope == baseline_scope, "evidence belongs to another scope")
    created = identity.timestamp(raw["recorded_at"])
    expiry = raw["expires_at"]
    if expiry is not None:
        audit._require(identity.timestamp(expiry) > created, "invalid evidence expiry")
    roles = sorted(audit._token(r) for r in audit._array(
        raw["component_roles"], len(identity.ROLES)))
    audit._require(len(set(roles)) == len(roles) and set(roles) <= identity.ROLES,
                   "unknown or duplicate component dependency")
    if kind == "measurement_method":
        audit._require(METHOD_REQUIRED <= set(roles), "mandatory method roles omitted")
    parents = sorted(audit._token(r) for r in audit._array(raw["parents"], MAX_NODES))
    audit._require(key not in parents and len(set(parents)) == len(parents),
                   "self or duplicate evidence dependency")
    return {"evidence_id": key, "kind": kind, "artifact_sha256": digest,
            "scope_sha256": scope, "state": state, "recorded_at": raw["recorded_at"],
            "expires_at": expiry, "component_roles": roles, "parents": parents,
            "dependency_basis_sha256": audit._digest(raw["dependency_basis_sha256"])}


def _topology(nodes):
    by_id = {r["evidence_id"]: r for r in nodes}
    indegree = {key: 0 for key in by_id}
    children = defaultdict(list)
    edges = 0
    for row in nodes:
        key = row["evidence_id"]
        for parent in row["parents"]:
            audit._require(parent in by_id, "missing evidence dependency")
            audit._require(identity.timestamp(by_id[parent]["recorded_at"]) <=
                           identity.timestamp(row["recorded_at"]),
                           "dependency recorded after child evidence")
            indegree[key] += 1
            children[parent].append(key)
            edges += 1
            audit._require(edges <= MAX_EDGES, "evidence edge limit exceeded")
    queue = deque(sorted(key for key, n in indegree.items() if not n))
    order = []
    while queue:
        key = queue.popleft()
        order.append(key)
        for child in sorted(children[key]):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    audit._require(len(order) == len(nodes), "cyclic evidence dependency")
    return order, edges


def freeze_inventory(baseline, expected_baseline, spec):
    """Bind the complete declared roster; external completeness is unverified."""
    base = identity.verify(baseline, expected_baseline)
    audit._fields(spec, ("inventory_id", "roster_sha256", "expected_evidence_ids",
                         "evidence"), "invalid inventory")
    roster = sorted(audit._token(x) for x in audit._array(
        spec["expected_evidence_ids"], MAX_NODES, 1))
    audit._require(len(set(roster)) == len(roster), "duplicate evidence roster ID")
    nodes = [_node(r, base["scope_sha256"]) for r in audit._array(
        spec["evidence"], len(roster), len(roster))]
    nodes.sort(key=lambda r: r["evidence_id"])
    audit._require([r["evidence_id"] for r in nodes] == roster,
                   "evidence inventory does not equal frozen roster")
    as_of = identity.timestamp(base["observed_at"])
    audit._require(all(identity.timestamp(r["recorded_at"]) <= as_of for r in nodes),
                   "baseline inventory contains future evidence")
    order, edges = _topology(nodes)
    return audit._seal(INVENTORY_SCHEMA, {
        "inventory_id": audit._token(spec["inventory_id"]),
        "baseline_sha256": expected_baseline,
        "baseline_scope_sha256": base["scope_sha256"],
        "roster_sha256": audit._digest(spec["roster_sha256"]),
        "expected_evidence_ids": roster, "evidence": nodes,
        "dependency_topological_order": order, "edge_count": edges,
        "external_roster_completeness_verified": False,
        "declared_dependencies_independently_validated": False,
        "decision_grade": False,
    })


def verify_inventory(baseline, expected_baseline, inventory, expected_inventory):
    p = audit._open(inventory, INVENTORY_SCHEMA, expected_inventory)
    fields = ("inventory_id", "roster_sha256", "expected_evidence_ids", "evidence")
    audit._require(isinstance(p, dict) and all(k in p for k in fields), "invalid inventory")
    rebuilt = freeze_inventory(baseline, expected_baseline, {k: p[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(inventory),
                   "evidence inventory does not replay")
    return p


def _reasons(row, change, candidate_time, parents):
    kind = row["kind"]
    relevant = identity.ROLES if kind in FULL_DEPENDENCY else set(row["component_roles"])
    changed = sorted(relevant & set(change["potentially_material_roles"]))
    unresolved = sorted(relevant & set(change["unresolved_identity_roles"]))
    groups = sorted({identity.ROLE_GROUPS[r] for r in changed})
    parent_blockers = sorted(key for key, parent in parents.items()
                             if parent["current_applicability_unresolved"])
    reasons = []
    if row["state"] != "available":
        reasons.append("source_" + row["state"])
    if row["expires_at"] is not None and candidate_time >= identity.timestamp(row["expires_at"]):
        reasons.append("evidence_expired")
    if change["scope_changed"] and kind != "historical_fact":
        reasons.append("candidate_scope_changed")
    if changed:
        reasons.append("component_dependency_changed_or_unresolved")
    if unresolved:
        reasons.append("component_identity_unresolved")
    if parent_blockers:
        reasons.append("upstream_evidence_requires_review")
    if kind == "historical_fact":
        status = "historical_source_requires_review" if reasons else "historical_record_retained"
    elif reasons:
        status = "fresh_assessment_or_review_required"
    else:
        status = "no_detected_dependency_change_review_still_required"
    return {
        "evidence_id": row["evidence_id"], "kind": kind,
        "baseline_artifact_sha256": row["artifact_sha256"],
        "baseline_state": row["state"], "baseline_scope_sha256": row["scope_sha256"],
        "recorded_at": row["recorded_at"], "expires_at": row["expires_at"],
        "declared_component_roles": row["component_roles"],
        "effective_component_roles": sorted(relevant),
        "conservative_all_component_dependency": kind in FULL_DEPENDENCY,
        "changed_or_unresolved_roles": changed, "unresolved_identity_roles": unresolved,
        "affected_change_groups": groups, "upstream_blocker_ids": parent_blockers,
        "reason_codes": reasons, "administrative_status": status,
        "current_applicability_unresolved": bool(reasons),
        "historical_record_preserved": True,
        "clinical_claim_transferred": False, "current_applicability_established": False,
        "decision_grade": False,
    }


def _obligation(kind, ids, group, reasons, candidate_sha, inventory_sha, candidate_scope):
    basis = {
        "retest_kind": kind, "affected_evidence_ids": sorted(ids),
        "change_group": group, "reason_codes": sorted(reasons),
        "candidate_sha256": candidate_sha, "candidate_scope_sha256": candidate_scope,
        "inventory_sha256": inventory_sha,
    }
    return {"obligation_id": audit._hash("protected-change-retest-obligation/1", basis),
            **basis, "operator_review_required": True,
            "automatic_execution_authorized": False,
            "clinical_completion_established": False}


def analyze(baseline, expected_baseline, candidate, expected_candidate,
            inventory, expected_inventory):
    """Propagate blockers in dependency order, preserving all history.

    Clinical and operational evidence conservatively depends on every
    component. Narrow method dependencies cannot establish equivalence.
    An unmapped material change also produces retest obligations.
    """
    base = identity.verify(baseline, expected_baseline)
    new = identity.verify(candidate, expected_candidate)
    locked = verify_inventory(baseline, expected_baseline, inventory, expected_inventory)
    delta = identity.compare(baseline, expected_baseline, candidate, expected_candidate)
    change = delta["payload"]
    nodes = {r["evidence_id"]: r for r in locked["evidence"]}
    order, _ = _topology(locked["evidence"])
    as_of = identity.timestamp(new["observed_at"])
    results, obligations = {}, {}

    def add(kind, key, group, reasons):
        obj = obligations.setdefault((kind, group), (set(), set()))
        if key is not None:
            obj[0].add(key)
        obj[1].update(reasons)

    for key in order:
        row = nodes[key]
        result = _reasons(row, change, as_of, {p: results[p] for p in row["parents"]})
        results[key] = result
        if result["current_applicability_unresolved"]:
            kinds = ("historical_source_integrity_review",) if row["kind"] == (
                "historical_fact") else RETEST_TYPES[row["kind"]]
            for kind in kinds:
                add(kind, key, None, result["reason_codes"])
        for group in result["affected_change_groups"]:
            for kind in GROUP_RETEST[group]:
                add(kind, key, group, result["reason_codes"])
    for group in change["potentially_material_groups"]:
        for kind in GROUP_RETEST[group]:
            if (kind, group) not in obligations:
                add(kind, None, group, ["unmapped_material_component_change"])
    if change["scope_changed"]:
        add("candidate_scope_and_protocol_review", None, None, ["candidate_scope_changed"])
    add("independent_inventory_and_applicability_review", None, None,
        ["external_observation_and_dependency_completeness_unverified"])
    out = [_obligation(kind, keys, group, reasons, expected_candidate,
                       expected_inventory, new["scope_sha256"])
           for (kind, group), (keys, reasons) in sorted(
               obligations.items(), key=lambda item: (item[0][0], item[0][1] or ""))]
    sorted_rows = [results[key] for key in sorted(results)]
    affected = sum(r["current_applicability_unresolved"] for r in sorted_rows)
    return audit._seal(REPORT_SCHEMA, {
        "baseline_sha256": expected_baseline, "candidate_sha256": expected_candidate,
        "inventory_sha256": expected_inventory,
        "baseline_scope_sha256": base["scope_sha256"],
        "candidate_scope_sha256": new["scope_sha256"], "as_of": new["observed_at"],
        "component_delta": delta, "evidence_inventory_count": len(nodes),
        "evidence_requiring_fresh_review_count": affected,
        "evidence_without_detected_blocker_count": len(nodes) - affected,
        "evidence_impact": sorted_rows, "retest_obligations": out,
        "obligation_count": len(out), "all_historical_records_retained": True,
        "historical_facts_reusable_as_current_claims": False,
        "material_changes_may_require_fresh_untouched_cases": True,
        "source_artifacts_independently_verified": False,
        "clinical_evidence_transferred": False, "clinical_validation": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def verify_report(baseline, expected_baseline, candidate, expected_candidate,
                  inventory, expected_inventory, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = analyze(baseline, expected_baseline, candidate, expected_candidate,
                      inventory, expected_inventory)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "change impact report does not replay")
    return True
