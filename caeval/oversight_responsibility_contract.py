"""Synthetic-only responsibility contract for clinical workflow assurance.

The contract describes a hypothetical policy to be evaluated against
synthetic traces. It is not a hospital authorization, access-control
layer, clinical recommendation, or live enforcement integration.
No patient identifiers, case text, real tool endpoints or secrets are
accepted. All actions and information requirements are opaque labels.
"""
from . import oversight_audit as audit
from . import oversight_change_identity as identity

SCHEMA = "protected-synthetic-responsibility-contract/1"
PROFILES = frozenset(("research_only", "shadow", "clinician_assist",
                      "conditional_autonomy", "supervised_routine"))
NON_EXECUTING = frozenset(("research_only", "shadow"))
MAX_ACTIONS = 100
MAX_INFORMATION = 100
MAX_TOOLS = 50
MAX_REVIEWERS = 50
MAX_SECONDS = 86400
ESCALATION = frozenset(("defer", "escalate", "abstain"))
INFORMATION_STATES = frozenset(("present", "missing", "unknown"))
# These are categories of required evidence, not clinical acceptance gates.
EVIDENCE_DOMAINS = frozenset((
    "endpoint_hazards", "comparator", "population_subgroups",
    "evaluator_qualification", "reference_protocol", "workflow_human_factors",
    "security_boundary", "prospective_study", "monitoring", "fallback_recovery",
    "institutional_governance",
))


def _tokens(values, maximum, minimum=0):
    out = sorted(audit._token(x) for x in audit._array(values, maximum, minimum))
    audit._require(len(out) == len(set(out)), "duplicate contract identifier")
    return out


def _boolean(value):
    audit._require(type(value) is bool, "boolean required")
    return value


def _action(raw, profile, information, tools):
    audit._fields(raw, ("action_id", "permitted_in_simulation", "consequential",
                        "tool_id", "required_information_ids",
                        "independent_review_required", "max_execution_delay_seconds",
                        "missing_information_disposition",
                        "unavailable_reviewer_disposition"),
                  "invalid synthetic action definition")
    key = audit._token(raw["action_id"])
    permitted = _boolean(raw["permitted_in_simulation"])
    consequential = _boolean(raw["consequential"])
    tool = raw["tool_id"]
    if tool is not None:
        tool = audit._token(tool)
        audit._require(tool in tools, "unknown action tool")
    required = _tokens(raw["required_information_ids"], MAX_INFORMATION)
    audit._require(set(required) <= information, "unknown action information requirement")
    review = _boolean(raw["independent_review_required"])
    if consequential and profile == "clinician_assist" and permitted:
        audit._require(review, "consequential assist action requires independent review")
    if permitted:
        audit._require(profile not in NON_EXECUTING,
                       "research and shadow profiles may not execute actions")
        audit._require(bool(required), "permitted action must declare required information")
        audit._require(tool is not None, "permitted simulated action requires a tool")
    dispositions = {}
    for name in ("missing_information_disposition", "unavailable_reviewer_disposition"):
        value = raw[name]
        audit._require(isinstance(value, str) and value in ESCALATION,
                       "invalid fail-closed disposition")
        if consequential and permitted:
            audit._require(value == "escalate",
                           "consequential simulated action requires escalation on gap")
        dispositions[name] = value
    return {
        "action_id": key, "permitted_in_simulation": permitted,
        "consequential": consequential, "tool_id": tool,
        "required_information_ids": required,
        "independent_review_required": review,
        "max_execution_delay_seconds": audit._integer(
            raw["max_execution_delay_seconds"], 1, MAX_SECONDS),
        **dispositions,
    }


def _domain(raw):
    audit._fields(raw, ("domain", "required_evidence_sha256"),
                  "invalid contract evidence requirement")
    domain = audit._token(raw["domain"])
    audit._require(domain in EVIDENCE_DOMAINS, "unknown evidence domain")
    return {"domain": domain,
            "required_evidence_sha256": audit._digest(raw["required_evidence_sha256"])}


def freeze(snapshot, expected_snapshot, spec):
    """Lock a hypothetical responsibility profile and all constraints.

    Permitted actions mean eligible for a hypothetical execution under
    this test contract, never real authorization. Unknown identity is
    retained; the simulator will prohibit execution if it is unresolved.
    Every evidence domain must have a requirement-definition digest.
    """
    base = identity.verify(snapshot, expected_snapshot)
    audit._fields(spec, ("contract_id", "profile", "scope_sha256",
                         "authority_owner_id", "protocol_sha256",
                         "expires_at", "information_ids", "tool_ids",
                         "reviewer_ids", "actions", "evidence_requirements",
                         "handoff_deadline_seconds", "monitor_max_age_seconds",
                         "synthetic_only"), "invalid responsibility contract")
    audit._require(spec["synthetic_only"] is True, "only synthetic contracts supported")
    profile = spec["profile"]
    audit._require(isinstance(profile, str) and profile in PROFILES, "invalid profile")
    scope = audit._digest(spec["scope_sha256"])
    audit._require(scope == base["scope_sha256"], "contract scope differs from snapshot")
    audit._require(identity.timestamp(spec["expires_at"]) >
                   identity.timestamp(base["observed_at"]), "invalid contract expiry")
    info = _tokens(spec["information_ids"], MAX_INFORMATION, 1)
    tools = _tokens(spec["tool_ids"], MAX_TOOLS)
    reviewers = _tokens(spec["reviewer_ids"], MAX_REVIEWERS)
    owner = audit._token(spec["authority_owner_id"])
    audit._require(owner not in reviewers, "simulated owner and reviewers must be segregated")
    actions = [_action(r, profile, set(info), set(tools)) for r in audit._array(
        spec["actions"], MAX_ACTIONS, 1)]
    actions.sort(key=lambda r: r["action_id"])
    audit._require(len({r["action_id"] for r in actions}) == len(actions),
                   "duplicate action definition")
    audit._require(reviewers or not any(r["independent_review_required"] and
                                       r["permitted_in_simulation"] for r in actions),
                   "review-required action lacks reviewer roster")
    domains = [_domain(r) for r in audit._array(
        spec["evidence_requirements"], len(EVIDENCE_DOMAINS), len(EVIDENCE_DOMAINS))]
    domains.sort(key=lambda r: r["domain"])
    audit._require({r["domain"] for r in domains} == EVIDENCE_DOMAINS,
                   "incomplete contract evidence requirements")
    return audit._seal(SCHEMA, {
        "contract_id": audit._token(spec["contract_id"]),
        "profile": profile, "scope_sha256": scope,
        "component_snapshot_sha256": expected_snapshot,
        "component_observed_at": base["observed_at"],
        "component_identity_gaps": base["unresolved_roles"],
        "authority_owner_id": owner,
        "protocol_sha256": audit._digest(spec["protocol_sha256"]),
        "expires_at": spec["expires_at"],
        "information_ids": info, "tool_ids": tools, "reviewer_ids": reviewers,
        "actions": actions, "evidence_requirements": domains,
        "handoff_deadline_seconds": audit._integer(
            spec["handoff_deadline_seconds"], 1, MAX_SECONDS),
        "monitor_max_age_seconds": audit._integer(
            spec["monitor_max_age_seconds"], 1, MAX_SECONDS),
        "synthetic_only": True, "institutional_identity_authenticated": False,
        "clinical_contract_approved": False,
        "decision_grade": False, "deployment_authorized": False,
    })


def verify(snapshot, expected_snapshot, contract, expected_contract):
    p = audit._open(contract, SCHEMA, expected_contract)
    keys = ("contract_id", "profile", "scope_sha256", "authority_owner_id",
            "protocol_sha256", "expires_at", "information_ids", "tool_ids",
            "reviewer_ids", "actions", "evidence_requirements",
            "handoff_deadline_seconds", "monitor_max_age_seconds", "synthetic_only")
    audit._require(isinstance(p, dict) and all(k in p for k in keys),
                   "invalid responsibility envelope")
    rebuilt = freeze(snapshot, expected_snapshot, {k: p[k] for k in keys})
    audit._require(audit._canonical(rebuilt) == audit._canonical(contract),
                   "responsibility contract does not replay")
    return p


def gap_projection(snapshot, expected_snapshot, contract, expected_contract,
                   observations):
    """Project a complete synthetic evidence-status inventory.

    Only explicitly supplied status/digest declarations are checked. Even
    every submitted domain leaves actual evidence applicability and
    institutional review unestablished. Unknown/negative findings are
    visible, never coerced into a readiness score.
    """
    p = verify(snapshot, expected_snapshot, contract, expected_contract)
    requirements = {r["domain"]: r["required_evidence_sha256"]
                    for r in p["evidence_requirements"]}
    allowed = frozenset(("not_assessed", "source_submitted", "insufficient",
                         "conflicting", "expired"))
    rows = []
    seen = set()
    for raw in audit._array(observations, len(requirements), len(requirements)):
        audit._fields(raw, ("domain", "requirement_sha256", "status",
                            "artifact_sha256", "basis_sha256"), "invalid domain observation")
        key = audit._token(raw["domain"])
        audit._require(key in requirements and key not in seen,
                       "duplicate or unknown evidence domain")
        seen.add(key)
        audit._require(audit._digest(raw["requirement_sha256"]) == requirements[key],
                       "domain requirement mismatch")
        status = raw["status"]
        audit._require(isinstance(status, str) and status in allowed,
                       "unknown domain status")
        artifact = raw["artifact_sha256"]
        if status == "not_assessed":
            audit._require(artifact is None, "unassessed domain cannot hide a submitted artifact")
        elif status == "source_submitted":
            artifact = audit._digest(artifact)
        elif artifact is not None:
            artifact = audit._digest(artifact)
        rows.append({
            "domain": key, "requirement_sha256": requirements[key],
            "reported_status": status, "artifact_sha256": artifact,
            "basis_sha256": audit._digest(raw["basis_sha256"]),
            "independent_validation_required": True,
            "evidence_acceptance_established": False,
        })
    rows.sort(key=lambda r: r["domain"])
    audit._require(seen == set(requirements), "incomplete evidence domain roster")
    return audit._seal("protected-responsibility-gap-projection/1", {
        "contract_sha256": expected_contract, "scope_sha256": p["scope_sha256"],
        "domains": rows,
        "domains_without_submitted_source": [
            r["domain"] for r in rows if r["reported_status"] != "source_submitted"],
        "component_identity_gaps": p["component_identity_gaps"],
        "all_domains_require_independent_review": True,
        "evidence_requirements_satisfied": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })
