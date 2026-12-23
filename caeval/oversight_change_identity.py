"""Opaque component observation inventory, not runtime attestation."""
from datetime import datetime, timezone

from . import oversight_audit as audit

SCHEMA = "protected-component-identity/1"
DELTA_SCHEMA = "protected-component-identity-delta/1"
ROLE_GROUPS = {
    "target_model_revision": "model",
    "application_build": "application",
    "system_prompt": "prompt",
    "runtime_decoding": "runtime",
    "retrieval_corpus": "retrieval",
    "retrieval_index": "retrieval",
    "tool_inventory": "tools",
    "tool_permissions": "tools",
    "preprocessing": "pipeline",
    "postprocessing": "pipeline",
    "fallback_behavior": "policy",
    "safety_policy": "policy",
    "clinical_workflow": "workflow",
    "user_interface": "workflow",
    "population_definition": "population",
    "site_setting": "population",
    "language": "population",
    "modality": "population",
    "clinical_endpoint": "clinical_definition",
    "comparator": "clinical_definition",
    "clinical_guidelines": "clinical_definition",
    "reference_protocol": "reference",
    "reference_roster": "reference",
    "evaluator_model_revision": "evaluator",
    "evaluator_prompt": "evaluator",
    "evaluator_runtime": "evaluator",
    "evaluator_qualification": "evaluator",
    "sampling_protocol": "study",
    "cohort_manifest": "study",
    "scoring_implementation": "study",
    "monitoring_configuration": "monitoring",
}
ROLES = frozenset(ROLE_GROUPS)
OPTIONAL = frozenset((
    "retrieval_corpus", "retrieval_index", "tool_inventory",
    "tool_permissions", "preprocessing", "postprocessing",
    "user_interface", "fallback_behavior", "monitoring_configuration",
))
STATES = frozenset(("observed", "declared", "unknown", "not_applicable"))
UNRESOLVED = frozenset(("declared", "unknown"))
EQUAL = frozenset(("content_and_observation_equal",
                   "content_equal_observation_changed", "absence_basis_equal"))


def timestamp(value):
    """Require canonical UTC seconds, never use an implicit clock."""
    audit._require(isinstance(value, str) and len(value) == 20 and
                   value.endswith("Z"), "invalid UTC timestamp")
    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError):
        raise audit.AuditError("invalid UTC timestamp") from None
    audit._require(dt.strftime("%Y-%m-%dT%H:%M:%SZ") == value,
                   "noncanonical UTC timestamp")
    return dt.replace(tzinfo=timezone.utc)


def _component(raw):
    audit._fields(raw, ("role", "state", "content_sha256", "source_sha256"),
                  "invalid component observation")
    role = audit._token(raw["role"])
    state = raw["state"]
    audit._require(role in ROLES and isinstance(state, str) and state in STATES,
                   "unknown component role or state")
    content, source = raw["content_sha256"], raw["source_sha256"]
    if state == "unknown":
        audit._require(content is None, "unknown component claims content")
        if source is not None:
            source = audit._digest(source)
    elif state == "not_applicable":
        audit._require(role in OPTIONAL and content is None,
                       "only optional components may be absent")
        source = audit._digest(source)
    else:
        content, source = audit._digest(content), audit._digest(source)
    return {"role": role, "state": state, "content_sha256": content,
            "source_sha256": source}


def freeze(spec):
    """Lock all roles; observed means supplied by custodian, not authenticated.

    Multi-instance roles must represent a complete content-addressed bundle.
    A declared provider alias never establishes identity. An optional absent
    feature requires an explicit basis digest rather than a missing slot.
    """
    audit._fields(spec, ("snapshot_id", "scope_sha256", "observed_at",
                         "observer_id", "components"), "invalid snapshot")
    timestamp(spec["observed_at"])
    rows = [_component(row) for row in audit._array(
        spec["components"], len(ROLES), len(ROLES))]
    rows.sort(key=lambda r: r["role"])
    by_role = {r["role"]: r for r in rows}
    audit._require(set(by_role) == ROLES, "incomplete or duplicate roles")
    for left, right in (("retrieval_corpus", "retrieval_index"),
                        ("tool_inventory", "tool_permissions")):
        x, y = by_role[left]["state"], by_role[right]["state"]
        audit._require(not ((x == "not_applicable" and y in ("observed", "declared"))
                           or (y == "not_applicable" and x in ("observed", "declared"))),
                       "inconsistent optional component inventory")
    inventory = {r["role"]: {
        "state": r["state"], "content_sha256": r["content_sha256"],
        "absence_basis_sha256": r["source_sha256"]
        if r["state"] == "not_applicable" else None,
    } for r in rows}
    return audit._seal(SCHEMA, {
        "snapshot_id": audit._token(spec["snapshot_id"]),
        "scope_sha256": audit._digest(spec["scope_sha256"]),
        "observed_at": spec["observed_at"],
        "observer_id": audit._token(spec["observer_id"]),
        "components": rows,
        "component_content_inventory_sha256": audit._hash(
            "protected-component-content-inventory/1", inventory),
        "unresolved_roles": [r["role"] for r in rows if r["state"] in UNRESOLVED],
        "observation_authenticity_verified": False,
        "runtime_attestation_verified": False,
        "decision_grade": False,
    })


def verify(snapshot, expected):
    p = audit._open(snapshot, SCHEMA, expected)
    fields = ("snapshot_id", "scope_sha256", "observed_at",
              "observer_id", "components")
    audit._require(isinstance(p, dict) and all(k in p for k in fields),
                   "invalid component snapshot payload")
    rebuilt = freeze({k: p[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(snapshot),
                   "component snapshot does not replay")
    return p


def _classify(before, after):
    x, y = before["state"], after["state"]
    if x in UNRESOLVED or y in UNRESOLVED:
        return "identity_unresolved"
    if x != y:
        return "applicability_changed"
    if x == "not_applicable":
        return ("absence_basis_equal" if before["source_sha256"] ==
                after["source_sha256"] else "absence_basis_changed")
    if before["content_sha256"] != after["content_sha256"]:
        return "content_changed"
    if before["source_sha256"] != after["source_sha256"]:
        return "content_equal_observation_changed"
    return "content_and_observation_equal"


def compare(baseline, expected_baseline, candidate, expected_candidate):
    """Project exact observed identity deltas, never semantic equivalence."""
    old, new = verify(baseline, expected_baseline), verify(candidate, expected_candidate)
    audit._require(timestamp(new["observed_at"]) >= timestamp(old["observed_at"]),
                   "candidate observation predates baseline")
    a = {r["role"]: r for r in old["components"]}
    b = {r["role"]: r for r in new["components"]}
    changes = []
    for role in sorted(ROLES):
        status = _classify(a[role], b[role])
        changes.append({
            "role": role, "change_group": ROLE_GROUPS[role],
            "baseline": a[role], "candidate": b[role],
            "status": status, "potentially_material": status not in EQUAL,
        })
    material = [r["role"] for r in changes if r["potentially_material"]]
    unresolved = [r["role"] for r in changes if r["status"] == "identity_unresolved"]
    scope_changed = old["scope_sha256"] != new["scope_sha256"]
    return audit._seal(DELTA_SCHEMA, {
        "baseline_sha256": expected_baseline,
        "candidate_sha256": expected_candidate,
        "baseline_scope_sha256": old["scope_sha256"],
        "candidate_scope_sha256": new["scope_sha256"],
        "baseline_observed_at": old["observed_at"],
        "candidate_observed_at": new["observed_at"],
        "scope_changed": scope_changed,
        "component_deltas": changes,
        "potentially_material_roles": material,
        "unresolved_identity_roles": unresolved,
        "potentially_material_groups": sorted({
            r["change_group"] for r in changes if r["potentially_material"]}),
        "identity_inventory_equal_without_declared_gaps": not scope_changed and not material,
        "semantic_equivalence_established": False,
        "noninterference_established": False,
        "clinical_evidence_transferred": False,
        "decision_grade": False,
        "deployment_authorized": False,
    })


def verify_delta(baseline, expected_baseline, candidate, expected_candidate,
                 delta, expected_delta):
    audit._open(delta, DELTA_SCHEMA, expected_delta)
    rebuilt = compare(baseline, expected_baseline, candidate, expected_candidate)
    audit._require(audit._canonical(rebuilt) == audit._canonical(delta),
                   "component delta does not replay")
    return True
