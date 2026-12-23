"""Portable restricted research package and checkpoint-to-checkpoint replay.

This format carries the exact immutable batch plan, deduplicated inputs
and canonical analyzer results. It is not a signature, a public export,
a trust anchor, a database or a clinical evidence authority. Verify the
externally retained package digest and independently authorized source
custody before use. Native private-key workflows are excluded.
"""
from collections import Counter

from . import oversight_audit as audit
from . import oversight_replay_batch as batch

SCHEMA = "protected-replay-package/1"
PROGRESS_SCHEMA = "protected-replay-progress/1"
INDEX_SCHEMA = "protected-replay-restricted-index/1"
MAX_PACKAGE_BYTES = 100 * 1024 * 1024


def _pins(plan, expected_plan, inputs, expected_inputs, report, expected_report):
    return {
        "batch_plan_sha256": audit._digest(expected_plan),
        "batch_inputs_sha256": audit._digest(expected_inputs),
        "batch_report_sha256": audit._digest(expected_report),
        "plan_schema": plan["schema"], "inputs_schema": inputs["schema"],
        "report_schema": report["schema"],
    }


def _package(plan, expected_plan, inputs, expected_inputs, report, expected_report):
    package = audit._seal(SCHEMA, {
        "pins": _pins(plan, expected_plan, inputs, expected_inputs, report, expected_report),
        "plan": plan, "inputs": inputs, "report": report,
        "restricted_custodian_only": True, "publication_safe": False,
        "signature_present": False, "trusted_timestamp_present": False,
        "source_custody_independently_verified": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })
    audit._require(len(audit._canonical(package)) <= MAX_PACKAGE_BYTES,
                   "restricted replay package exceeds limit")
    return package


def build(plan, expected_plan, inputs, expected_inputs):
    report = batch.run(plan, expected_plan, inputs, expected_inputs)
    return _package(plan, expected_plan, inputs, expected_inputs, report, report["sha256"])


def verify(package, expected_package):
    """Recompute every available native report; verify exact package shape.

    Verification uses one separately retained package digest, which binds
    all inner pins. This proves neither authentic original custody nor
    trusted chronology. The caller must not trust a package's self-supplied
    digest as an independent pin.
    """
    audit._require(len(audit._canonical(package)) <= MAX_PACKAGE_BYTES,
                   "restricted replay package exceeds limit")
    p = audit._open(package, SCHEMA, expected_package)
    audit._require(isinstance(p, dict) and all(k in p for k in ("pins", "plan", "inputs", "report")),
                   "invalid replay package envelope")
    pins = audit._fields(p["pins"], ("batch_plan_sha256", "batch_inputs_sha256",
                                     "batch_report_sha256", "plan_schema",
                                     "inputs_schema", "report_schema"),
                         "invalid replay package pins")
    plan, inputs, report = p["plan"], p["inputs"], p["report"]
    ep, ei, er = (pins[k] for k in ("batch_plan_sha256", "batch_inputs_sha256",
                                  "batch_report_sha256"))
    batch.verify_report(plan, ep, inputs, ei, report, er)
    rebuilt = _package(plan, ep, inputs, ei, report, er)
    audit._require(audit._canonical(rebuilt) == audit._canonical(package),
                   "replay package does not reproduce")
    return p


def index(package, expected_package):
    """Restricted metadata-only view; never a publication-safe export.

    It deliberately omits input values, native result payloads and object
    identifiers. Job IDs, scope digests and study metadata may still be
    sensitive. No clinical rates, validity verdicts or composite score
    are invented from computational status.
    """
    p = verify(package, expected_package)
    plan, report = p["plan"]["payload"], p["report"]["payload"]
    rows = []
    for r in report["job_results"]:
        rows.append({
            "job_id": r["job_id"], "method_id": r["method_id"],
            "scope_basis_sha256": r["scope_basis_sha256"],
            "purpose_sha256": r["purpose_sha256"],
            "status": r["status"], "result_schema": r["result_schema"],
            "result_sha256": r["result_sha256"],
            "blocked_by": r["blocked_by"], "reason_code": r["reason_code"],
        })
    return audit._seal(INDEX_SCHEMA, {
        "package_sha256": expected_package, "batch_id": plan["batch_id"],
        "batch_plan_sha256": p["pins"]["batch_plan_sha256"],
        "batch_report_sha256": p["pins"]["batch_report_sha256"],
        "registry_sha256": plan["registry_sha256"],
        "job_count": report["job_count"], "job_status_counts": report["job_status_counts"],
        "job_index": rows, "all_jobs_recomputed": report["all_jobs_recomputed"],
        "native_input_values_included": False, "native_result_payloads_included": False,
        "scientific_success_inferred": False,
        "restricted_custodian_only": True, "publication_safe": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def _binding_changes(before, after):
    left = before["arguments"]
    right = after["arguments"]
    if left is None or right is None:
        return []
    return sorted(k for k in left if left[k] != right[k])


def _change(before, after, before_binding, after_binding):
    left, right = before["status"], after["status"]
    bindings_changed = before["input_binding_sha256"] != after["input_binding_sha256"]
    result_changed = before["result_sha256"] != after["result_sha256"]
    if left == right == "recomputed" and not bindings_changed:
        audit._require(not result_changed,
                       "same pinned native input produced differing verified result")
    if left != "recomputed" and right == "recomputed":
        transition = "newly_recomputed"
    elif left == "recomputed" and right != "recomputed":
        transition = "previous_computation_no_longer_available"
    elif left == right == "recomputed" and bindings_changed:
        transition = "recomputed_with_replaced_inputs"
    elif left != right:
        transition = "administrative_status_changed"
    elif bindings_changed:
        transition = "inputs_changed_without_recomputed_result"
    else:
        transition = "unchanged"
    return {
        "job_id": before["job_id"], "method_id": before["method_id"],
        "previous_status": left, "current_status": right,
        "transition": transition,
        "previous_input_binding_sha256": before["input_binding_sha256"],
        "current_input_binding_sha256": after["input_binding_sha256"],
        "input_binding_changed": bindings_changed,
        "changed_argument_names_when_both_ready": _binding_changes(before_binding, after_binding),
        "previous_result_sha256": before["result_sha256"],
        "current_result_sha256": after["result_sha256"],
        "result_digest_changed": result_changed,
        "previous_blocked_by": before["blocked_by"], "current_blocked_by": after["blocked_by"],
        "scientific_improvement_inferred": False,
    }


def compare(previous, expected_previous, current, expected_current):
    """Compare two independently pinned checkpoints of the SAME plan.

    The caller specifies order; chronology is not proved by digests. Both
    packages are independently recomputed. Replaced inputs are visible,
    not silently treated as a newly completed unchanged study. This is
    an administrative progress projection, not a change-impact analysis,
    claim migration, clinical noninferiority test or evidence renewal.
    """
    a = verify(previous, expected_previous)
    b = verify(current, expected_current)
    audit._require(a["pins"]["batch_plan_sha256"] == b["pins"]["batch_plan_sha256"],
                   "checkpoint comparison requires same frozen plan")
    audit._require(audit._canonical(a["plan"]) == audit._canonical(b["plan"]),
                   "checkpoint plan differs")
    before = {r["job_id"]: r for r in a["report"]["payload"]["job_results"]}
    after = {r["job_id"]: r for r in b["report"]["payload"]["job_results"]}
    previous_bindings = {r["job_id"]: r for r in a["inputs"]["payload"]["bindings"]}
    current_bindings = {r["job_id"]: r for r in b["inputs"]["payload"]["bindings"]}
    rows = [_change(before[key], after[key], previous_bindings[key], current_bindings[key])
            for key in a["plan"]["payload"]["execution_order"]]
    return audit._seal(PROGRESS_SCHEMA, {
        "previous_package_sha256": expected_previous, "current_package_sha256": expected_current,
        "batch_plan_sha256": a["pins"]["batch_plan_sha256"],
        "job_count": len(rows),
        "transition_counts": dict(sorted(Counter(r["transition"] for r in rows).items())),
        "job_transitions": rows,
        "previous_all_jobs_recomputed": a["report"]["payload"]["all_jobs_recomputed"],
        "current_all_jobs_recomputed": b["report"]["payload"]["all_jobs_recomputed"],
        "chronology_independently_verified": False,
        "previous_results_superseded_or_invalidated_automatically": False,
        "clinical_progress_inferred": False,
        "restricted_custodian_only": True, "publication_safe": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def verify_progress(previous, expected_previous, current, expected_current,
                    report, expected_report):
    audit._open(report, PROGRESS_SCHEMA, expected_report)
    rebuilt = compare(previous, expected_previous, current, expected_current)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "checkpoint progress report does not replay")
    return True
