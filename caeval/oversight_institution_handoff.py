"""Exact buyer-plan binding for restricted protected research replay.

This is a supplementary research association, not a second safety-case
graph, clinical claim engine, study executor or authorization service.
The native buyer plan and selection contract remain authoritative.
A digest-bound association establishes only the declared relationship,
not the actual clinical equivalence of the source study and buyer scope.
"""
from collections import Counter

from . import oversight_audit as audit
from . import oversight_replay_package as replay

SCOPE_SCHEMA = "protected-native-buyer-scope-binding/1"
HANDOFF_SCHEMA = "protected-native-buyer-research-handoff/1"
MAX_SUITES = 100
MAX_JOBS = 60
MAX_METADATA_BYTES = 512 * 1024
STATUSES = frozenset(("recomputed", "inputs_pending",
                      "dependency_not_recomputed", "input_or_computation_rejected",
                      "result_size_limit"))


def _required(plan):
    """Project the existing native selection without changing its status."""
    selection = plan["plan"]["selection"]
    rows = selection["required_suites"]
    audit._require(isinstance(rows, list) and len(rows) <= MAX_SUITES,
                   "invalid native suite inventory")
    result = []
    for row in rows:
        key = audit._token(row["suite"])
        audit._require(type(row["implemented"]) is bool, "invalid native suite capability")
        result.append({
            "suite": key,
            "canonical_selection_status": "runnable_not_execution_verified"
            if row["implemented"] else "required_but_not_run",
        })
    result.sort(key=lambda r:r["suite"])
    audit._require(len({r["suite"] for r in result}) == len(result),
                   "duplicate native required suite")
    return result


def scope(plan, target_identity_sha256):
    """Build the exact scope commitment used when freezing a replay job.

    The caller must obtain the native plan from the trusted plan loader,
    not accept a browser-supplied plan object. The buyer plan ID is its
    canonical native digest. The additional target identity commitment
    is externally governed and does not attest the running target.
    No raw intended-use text, candidate name, patient data or credentials
    are copied into the handoff receipt.
    """
    audit._require(plan.get("schema") == "buyer-scope-preview/1" and
                   plan.get("definitions_current") is True,
                   "current native buyer plan required")
    plan_id = audit._digest(plan["plan_id"])
    selection = plan["plan"]["selection"]
    return audit._seal(SCOPE_SCHEMA, {
        "buyer_plan_id": plan_id,
        "buyer_scope_sha256": audit._hash("protected-native-buyer-scope/1", plan["buyer_scope"]),
        "native_selection_sha256": audit._hash("protected-native-selection/1", selection),
        "native_required_suites": _required(plan),
        "target_identity_sha256": audit._digest(target_identity_sha256),
        "target_runtime_identity_verified": False,
        "clinical_scope_equivalence_verified": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def _association_rows(index, mappings, scope_receipt):
    expected = {r["job_id"]: r for r in index["job_index"]}
    suites = {r["suite"] for r in scope_receipt["payload"]["native_required_suites"]}
    seen = set()
    rows = []
    for raw in audit._array(mappings, len(expected), len(expected)):
        audit._fields(raw, ("job_id", "related_suites", "association_basis_sha256"),
                      "invalid research association row")
        key = audit._token(raw["job_id"])
        audit._require(key in expected and key not in seen,
                       "unknown or duplicate research association job")
        seen.add(key)
        source = expected[key]
        audit._require(source["scope_basis_sha256"] == scope_receipt["sha256"],
                       "replay job was not locked to exact native buyer scope")
        related = sorted(audit._token(v) for v in audit._array(raw["related_suites"], MAX_SUITES))
        audit._require(len(related) == len(set(related)) and set(related) <= suites,
                       "unknown or duplicate native suite association")
        audit._require(source["status"] in STATUSES, "unknown replay computation status")
        rows.append({
            "job_id": key, "method_id": source["method_id"],
            "purpose_sha256": source["purpose_sha256"],
            "scope_basis_sha256": source["scope_basis_sha256"],
            "related_suites": related,
            "association_basis_sha256": audit._digest(raw["association_basis_sha256"]),
            "computation_status": source["status"],
            "result_schema": source["result_schema"], "result_sha256": source["result_sha256"],
            "canonical_requirement_satisfied": False,
            "clinical_scope_equivalence_verified": False,
        })
    audit._require(seen == set(expected), "incomplete research association roster")
    return sorted(rows, key=lambda r:r["job_id"])


def prepare(plan, target_identity_sha256, package, expected_package, mappings,
            custody_basis_sha256, *, source_bridge=None, source_bridge_pins=None):
    """Recompute a restricted package and project only metadata.

    All jobs, including pending and failed analyses and those with no
    related suite, must appear in the mapping. The caller supplies an
    independently retained package pin and externally governed custody
    basis. No package contents or raw native result payloads are copied
    into the resulting handoff. No association establishes a native
    suite execution receipt, qualification, maturity or approval.
    """
    binding = scope(plan, target_identity_sha256)
    idx = replay.index(package, expected_package)
    index = idx["payload"]
    rows = _association_rows(index, mappings, binding)
    metadata = {
        "buyer_plan_id": binding["payload"]["buyer_plan_id"],
        "scope_binding": binding, "package_sha256": expected_package,
        "batch_plan_sha256": index["batch_plan_sha256"],
        "batch_report_sha256": index["batch_report_sha256"],
        "registry_sha256": index["registry_sha256"],
        "custody_basis_sha256": audit._digest(custody_basis_sha256),
        "job_count": len(rows),
        "job_status_counts": dict(sorted(Counter(r["computation_status"] for r in rows).items())),
        "job_associations": rows,
        "package_recomputed_at_preparation": True,
        "native_input_values_stored": False, "native_result_payloads_stored": False,
        "scientific_success_inferred": False,
        "scope_equivalence_verified": False,
        "canonical_requirement_satisfied": False,
        "source_custody_independently_verified": False,
        "restricted_custodian_only": True, "publication_safe": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    }
    audit._require((source_bridge is None)==(source_bridge_pins is None),
                   "native study replay bridge and independent pins required together")
    if source_bridge is not None:
        from . import oversight_study_replay_bridge as bridge
        verified = bridge.index(source_bridge,source_bridge_pins)
        proof = verified["payload"]
        audit._require(proof["buyer_scope_sha256"]==binding["sha256"] and
                       proof["replay_package_sha256"]==expected_package and
                       source_bridge["payload"]["replay_package"]==package,
                       "native study replay bridge differs from exact buyer scope or package")
        audit._require(proof["mappings"]==_mapping_from(metadata),
                       "native study replay mappings differ from prospective protocol")
        audit._require(source_bridge["payload"]["lock"]["payload"]["protocol"]["payload"]
                       ["source_custody_basis_sha256"]==custody_basis_sha256,
                       "native study replay custody basis differs from prospective protocol")
        metadata["native_study_replay_provenance"] = verified
    from . import oversight_federation_replay_bridge as federation
    federation_index=federation.native_index(package,binding,rows,custody_basis_sha256)
    if federation_index is not None:
        audit._require(source_bridge is None,"native physician and federation bridge attachments must remain separate")
        metadata["signed_federation_replay_provenance"]=federation_index
    out = audit._seal(HANDOFF_SCHEMA,metadata)
    audit._require(len(audit._canonical(out)) <= MAX_METADATA_BYTES,
                   "research association metadata exceeds limit")
    return out


def _mapping_from(payload):
    return [{k:r[k] for k in ("job_id", "related_suites", "association_basis_sha256")}
            for r in payload["job_associations"]]


def reverify(plan, handoff, expected_handoff, package, expected_package, *,
             source_bridge=None, source_bridge_pins=None):
    """Recompute the original package and exact handoff from trusted inputs."""
    p = audit._open(handoff, HANDOFF_SCHEMA, expected_handoff)
    audit._require(p["package_sha256"] == audit._digest(expected_package),
                   "package pin differs from imported association")
    target = p["scope_binding"]["payload"]["target_identity_sha256"]
    stored = p.get("native_study_replay_provenance")
    audit._require((stored is None)==(source_bridge is None) and
                   (source_bridge is None)==(source_bridge_pins is None),
                   "native study provenance must be independently replayed without downgrade")
    if stored is not None:
        from . import oversight_study_replay_bridge as bridge
        proof = audit._open(stored,bridge.INDEX_SCHEMA,stored["sha256"])
        audit._require(bridge.pins(source_bridge_pins)==proof["independent_pins"],
                       "native study provenance pins differ from original association")
    rebuilt = prepare(plan, target, package, expected_package, _mapping_from(p),
                      p["custody_basis_sha256"],source_bridge=source_bridge,
                      source_bridge_pins=source_bridge_pins)
    audit._require(audit._canonical(rebuilt) == audit._canonical(handoff),
                   "institutional handoff does not replay")
    return True


def suite_projection(native_plan, handoffs):
    """List related research metadata without altering canonical selection.

    Native selection status is copied directly from the trusted native
    plan. No number of supplementary replay associations changes it.
    Multiple jobs can refer to the same original study; no statistical
    pooling, independent denominator or coverage percentage is claimed.
    """
    rows = _required(native_plan)
    grouped = {r["suite"]: [] for r in rows}
    from . import oversight_native_custody_holds as holds
    for item in handoffs:
        if item["association_status"] != "acknowledged_metadata_only" or holds.blocks_sharing(
                item.get("federation_custody_reviews",[])):
            continue
        for job in item["handoff"]["payload"]["job_associations"]:
            for key in job["related_suites"]:
                if key in grouped:
                    grouped[key].append({
                        "association_sha256": item["association_sha256"],
                        "job_id": job["job_id"], "method_id": job["method_id"],
                        "computation_status": job["computation_status"],
                        "result_sha256": job["result_sha256"],
                        "canonical_requirement_satisfied": False,
                    })
    for row in rows:
        row["supplementary_research_jobs"] = sorted(grouped[row["suite"]],
            key=lambda r:(r["association_sha256"], r["job_id"]))
        row["canonical_requirement_satisfied"] = False
        row["clinical_validation"] = False
    return rows
