"""Immutable multi-study research replay plan, input inventory and report.

The batch is NOT the canonical clinical claim graph. It provides a single
restricted offline entry point for the existing protected research methods.
A complete roster of jobs remains present even when inputs or dependencies
are missing, invalid or computationally unsupported. Job dependency order
is administrative, not a proof of clinical or statistical dependence.
No automatic selection, pooling, multiplicity adjustment across jobs,
patient action or deployment approval is performed.
"""
from collections import Counter
import heapq
import re

from . import oversight_audit as audit
from . import oversight_replay_registry as registry

PLAN_SCHEMA = "protected-replay-batch-plan/1"
INPUT_SCHEMA = "protected-replay-batch-inputs/1"
REPORT_SCHEMA = "protected-replay-batch-report/1"
OBJECT_DOMAIN = "protected-replay-object/1"
MAX_JOBS = 60
MAX_OBJECTS = 600
MAX_OBJECT_BYTES = 16 * 1024 * 1024
MAX_BUNDLE_BYTES = 64 * 1024 * 1024
MAX_RESULT_BYTES = 24 * 1024 * 1024
MAX_NODES = 800000
MAX_DEPTH = 48
MAX_STRING = 4096
MAX_INT = 10 ** 4000
SECRET_FIELDS = frozenset(("key_hex", "private_key", "private_key_hex",
                           "api_key", "authorization", "password",
                           "access_token", "refresh_token", "client_secret",
                           "secret", "credential", "credentials"))
FIELD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")


def _safe_object(value):
    """Bound JSON structure and reject recognizable direct secret fields.

    This is not a DLP or deidentification engine. The operator must
    independently verify that every opaque source object is permitted
    for the intended restricted research custody. Hashes and pseudonyms
    may remain sensitive. We reject floats to preserve exact replay
    and avoid ambiguities across serializers.
    """
    stack = [(value, 0)]
    nodes = 0
    while stack:
        item, depth = stack.pop()
        nodes += 1
        audit._require(nodes <= MAX_NODES and depth <= MAX_DEPTH,
                       "replay object structural limit exceeded")
        if item is None or type(item) is bool:
            continue
        if type(item) is int:
            audit._require(-MAX_INT < item < MAX_INT, "oversized replay integer")
            continue
        if isinstance(item, str):
            audit._require(len(item) <= MAX_STRING, "oversized replay string")
            continue
        if isinstance(item, list):
            audit._require(len(item) <= MAX_NODES-nodes, "oversized replay array")
            stack.extend((v, depth+1) for v in item)
            continue
        if isinstance(item, dict):
            audit._require(len(item) <= MAX_NODES-nodes, "oversized replay mapping")
            for key, child in item.items():
                audit._require(isinstance(key, str) and FIELD_NAME.fullmatch(key),
                               "unsupported replay field name")
                audit._require(key.lower() not in SECRET_FIELDS,
                               "direct secret fields prohibited in replay objects")
                stack.append((child, depth+1))
            continue
        raise audit.AuditError("replay objects require exact JSON values")
    encoded = audit._canonical(value)
    audit._require(len(encoded) <= MAX_OBJECT_BYTES, "oversized replay object")
    return encoded


def object_digest(value):
    _safe_object(value)
    return audit._hash(OBJECT_DOMAIN, value)


def _job(raw):
    audit._fields(raw, ("job_id", "method_id", "purpose_sha256",
                        "scope_basis_sha256", "depends_on"), "invalid replay job")
    key = audit._token(raw["job_id"])
    method = registry.get(raw["method_id"])
    deps = sorted(audit._token(v) for v in audit._array(raw["depends_on"], MAX_JOBS))
    audit._require(len(deps) == len(set(deps)) and key not in deps,
                   "duplicate or self dependency")
    return {
        "job_id": key, "method_id": method.method_id,
        "purpose_sha256": audit._digest(raw["purpose_sha256"]),
        "scope_basis_sha256": audit._digest(raw["scope_basis_sha256"]),
        "depends_on": deps,
    }


def _order(jobs):
    """Stable topological ordering with explicit cycle rejection."""
    index = {r["job_id"]: r for r in jobs}
    remaining = {key: len(r["depends_on"]) for key, r in index.items()}
    successors = {key: [] for key in index}
    for key, row in index.items():
        for dep in row["depends_on"]:
            audit._require(dep in index, "unknown replay dependency")
            successors[dep].append(key)
    ready = [key for key, count in remaining.items() if not count]
    heapq.heapify(ready)
    ordered = []
    while ready:
        key = heapq.heappop(ready)
        ordered.append(key)
        for child in successors[key]:
            remaining[child] -= 1
            if remaining[child] == 0:
                heapq.heappush(ready, child)
    audit._require(len(ordered) == len(jobs), "cyclic replay dependencies")
    return ordered


def freeze(spec):
    """Freeze the full replay job roster before collecting results."""
    audit._fields(spec, ("batch_id", "programme_protocol_sha256",
                         "runtime_basis_sha256", "source_custody_basis_sha256",
                         "jobs", "research_only"), "invalid replay batch specification")
    audit._require(spec["research_only"] is True, "only research replay supported")
    jobs = [_job(row) for row in audit._array(spec["jobs"], MAX_JOBS, 1)]
    jobs.sort(key=lambda r: r["job_id"])
    audit._require(len({r["job_id"] for r in jobs}) == len(jobs), "duplicate replay job")
    return audit._seal(PLAN_SCHEMA, {
        "batch_id": audit._token(spec["batch_id"]),
        "programme_protocol_sha256": audit._digest(spec["programme_protocol_sha256"]),
        "runtime_basis_sha256": audit._digest(spec["runtime_basis_sha256"]),
        "source_custody_basis_sha256": audit._digest(spec["source_custody_basis_sha256"]),
        "registry_sha256": registry.inventory(registry.for_jobs(jobs))["sha256"], "jobs": jobs,
        "execution_order": _order(jobs),
        "research_only": True, "cross_job_statistical_inference": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def verify_plan(plan, expected_plan):
    p = audit._open(plan, PLAN_SCHEMA, expected_plan)
    fields = ("batch_id", "programme_protocol_sha256", "runtime_basis_sha256",
              "source_custody_basis_sha256", "jobs", "research_only")
    audit._require(isinstance(p, dict) and all(k in p for k in fields),
                   "invalid replay plan envelope")
    rebuilt = freeze({k: p[k] for k in fields})
    audit._require(audit._canonical(rebuilt) == audit._canonical(plan),
                   "replay plan does not reproduce under current registry")
    return p


def freeze_inputs(plan, expected_plan, bindings, objects):
    """Bind the complete input state; all submitted objects must be used.

    Binding rows are explicit for every planned job. A pending job has
    null arguments and a non-null opaque reason commitment. A ready
    job maps every canonical argument name to an object digest, with a
    null reason. The actual values are content-addressed and shared by
    digest; no filesystem paths or arbitrary callables are dereferenced.
    The input receipt must be independently pinned by the custodian.
    """
    p = verify_plan(plan, expected_plan)
    index = {r["job_id"]: r for r in p["jobs"]}
    by_digest = {}
    byte_count = 0
    for raw in audit._array(objects, MAX_OBJECTS):
        audit._fields(raw, ("sha256", "value"), "invalid replay input object")
        expected = audit._digest(raw["sha256"])
        data = _safe_object(raw["value"])
        audit._require(audit._hash(OBJECT_DOMAIN, raw["value"]) == expected,
                       "replay input object digest mismatch")
        audit._require(expected not in by_digest, "duplicate replay input object")
        byte_count += len(data)
        audit._require(byte_count <= MAX_BUNDLE_BYTES, "replay input bundle exceeds limit")
        by_digest[expected] = raw["value"]
    rows = []
    seen = set()
    used = set()
    for raw in audit._array(bindings, len(index), len(index)):
        audit._fields(raw, ("job_id", "arguments", "pending_reason_sha256"),
                      "invalid replay job input binding")
        key = audit._token(raw["job_id"])
        audit._require(key in index and key not in seen, "unknown or duplicate binding")
        seen.add(key)
        if raw["arguments"] is None:
            reason = audit._digest(raw["pending_reason_sha256"])
            args = None
        else:
            audit._require(raw["pending_reason_sha256"] is None, "ready job has pending reason")
            reason = None
            method = registry.get(index[key]["method_id"])
            args = audit._fields(raw["arguments"], method.arguments,
                                 "replay argument binding roster mismatch")
            args = {k: audit._digest(v) for k, v in args.items()}
            audit._require(set(args.values()) <= set(by_digest), "unresolved replay object digest")
            used.update(args.values())
        rows.append({"job_id": key, "arguments": args, "pending_reason_sha256": reason})
    audit._require(seen == set(index), "missing replay binding")
    audit._require(used == set(by_digest), "unreferenced object in replay bundle")
    return audit._seal(INPUT_SCHEMA, {
        "batch_plan_sha256": expected_plan,
        "bindings": sorted(rows, key=lambda r:r["job_id"]),
        "objects": [{"sha256": key, "value": by_digest[key]} for key in sorted(by_digest)],
        "object_count": len(by_digest), "canonical_object_bytes": byte_count,
        "restricted_custodian_only": True, "publication_safe": False,
        "source_custody_independently_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def prepare_inputs(plan, expected_plan, job_arguments):
    """Deduplicate ordinary job argument documents into the exact manifest.

    This convenience function does not independently establish a digest
    pin. The returned receipt must be retained by the approved custodian.
    It cannot accept paths, invoke a caller-supplied method or resolve
    additional values outside the supplied argument document.
    """
    p = verify_plan(plan, expected_plan)
    expected = {r["job_id"]: r for r in p["jobs"]}
    objects = {}
    bindings = []
    seen = set()
    for raw in audit._array(job_arguments, len(expected), len(expected)):
        audit._fields(raw, ("job_id", "arguments", "pending_reason_sha256"),
                      "invalid replay argument document")
        key = audit._token(raw["job_id"])
        audit._require(key in expected and key not in seen, "unknown or duplicate job argument")
        seen.add(key)
        if raw["arguments"] is None:
            bindings.append(dict(raw))
            continue
        audit._require(raw["pending_reason_sha256"] is None, "ready job has pending reason")
        names = registry.get(expected[key]["method_id"]).arguments
        args = audit._fields(raw["arguments"], names, "unexpected replay argument roster")
        mapped = {}
        for name in names:
            value = args[name]
            digest = object_digest(value)
            if digest in objects:
                audit._require(audit._canonical(objects[digest]) == audit._canonical(value),
                               "replay digest collision")
            else:
                objects[digest] = value
            mapped[name] = digest
        bindings.append({"job_id": key, "arguments": mapped, "pending_reason_sha256": None})
    return freeze_inputs(plan, expected_plan, bindings, [
        {"sha256": key, "value": value} for key, value in objects.items()])

def verify_inputs(plan, expected_plan, inputs, expected_inputs):
    p = audit._open(inputs, INPUT_SCHEMA, expected_inputs)
    audit._require(isinstance(p, dict) and "bindings" in p and "objects" in p,
                   "invalid replay input manifest")
    rebuilt = freeze_inputs(plan, expected_plan, p["bindings"], p["objects"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(inputs),
                   "replay input inventory does not reproduce")
    return p


def _result_row(job, status, *, input_sha=None, report=None, blocked=(), reason=None):
    return {
        **job, "status": status, "input_binding_sha256": input_sha,
        "result_schema": registry.get(job["method_id"]).schema,
        "result_sha256": report["sha256"] if report is not None else None,
        "result": report, "blocked_by": list(blocked), "reason_code": reason,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    }


def run(plan, expected_plan, inputs, expected_inputs):
    """Replay the locked roster, retaining all pending/blocked/rejected jobs.

    The report is deterministic; it has no wall clock, arbitrary exception
    message, or runtime-generated source identifier. Known validation errors
    become rejected input records. Unexpected exceptions abort the entire
    replay, rather than being silently reclassified as scientific failures.
    A successful computation is not a favorable result or clinical decision.
    """
    p = verify_plan(plan, expected_plan)
    v = verify_inputs(plan, expected_plan, inputs, expected_inputs)
    jobs = {r["job_id"]: r for r in p["jobs"]}
    bindings = {r["job_id"]: r for r in v["bindings"]}
    objects = {r["sha256"]: r["value"] for r in v["objects"]}
    results = {}
    bytes_used = 0
    for key in p["execution_order"]:
        job, bound = jobs[key], bindings[key]
        pin = audit._hash("protected-replay-binding/1", bound)
        if bound["arguments"] is None:
            row = _result_row(job, "inputs_pending", input_sha=pin,
                              reason="declared_inputs_not_available")
        else:
            blocked = sorted(dep for dep in job["depends_on"]
                             if results[dep]["status"] != "recomputed")
            if blocked:
                row = _result_row(job, "dependency_not_recomputed", input_sha=pin,
                                  blocked=blocked, reason="administrative_prerequisite_incomplete")
            else:
                args = {name: objects[digest] for name, digest in bound["arguments"].items()}
                try:
                    # Do not let a native computation modify the object
                    # inventory used by subsequent jobs. Canonical roundtrip
                    # is also a bounded exact JSON copy.
                    import json
                    args = json.loads(audit._canonical(args))
                    report = registry.analyze(job["method_id"], args)
                except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError):
                    row = _result_row(job, "input_or_computation_rejected", input_sha=pin,
                                      reason="canonical_analyzer_rejected_input")
                else:
                    # Output content may itself be large. Keep the whole
                    # batch bounded; never silently truncate a report.
                    size = len(audit._canonical(report))
                    if bytes_used + size > MAX_RESULT_BYTES:
                        row = _result_row(job, "result_size_limit", input_sha=pin,
                                          reason="restricted_result_budget_exceeded")
                    else:
                        bytes_used += size
                        row = _result_row(job, "recomputed", input_sha=pin, report=report)
        results[key] = row
    ordered = [results[key] for key in p["execution_order"]]
    counts = Counter(r["status"] for r in ordered)
    return audit._seal(REPORT_SCHEMA, {
        "batch_plan_sha256": expected_plan, "batch_inputs_sha256": expected_inputs,
        "registry_sha256": p["registry_sha256"],
        "runtime_basis_sha256": p["runtime_basis_sha256"],
        "job_count": len(ordered), "job_status_counts": dict(sorted(counts.items())),
        "job_results": ordered, "all_jobs_recomputed": counts["recomputed"] == len(ordered),
        "canonical_result_bytes": bytes_used,
        "computational_success_is_scientific_success": False,
        "cross_job_statistical_inference": False,
        "runtime_environment_independently_verified": False,
        "source_custody_independently_verified": False,
        "restricted_custodian_only": True, "publication_safe": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def verify_report(plan, expected_plan, inputs, expected_inputs, report, expected_report):
    audit._open(report, REPORT_SCHEMA, expected_report)
    rebuilt = run(plan, expected_plan, inputs, expected_inputs)
    audit._require(audit._canonical(rebuilt) == audit._canonical(report),
                   "batch report does not replay")
    return True
