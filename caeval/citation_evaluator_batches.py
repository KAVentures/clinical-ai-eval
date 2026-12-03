"""Bounded evaluator packets and independently retained batch attempts.

The original logical evaluator packet and frozen output schema remain
unchanged. Batch responses must bind the exact issued physical batch, not
merely the logical packet. Missing batches become unavailable outputs;
their missingness is separately retained, never silently replaced by
a declared execution attempt. No external model is contacted.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_artifacts as artifacts
from . import citation_review_batches as limits

MANIFEST = "citation-evaluator-batch-manifest/1"
BATCH = "citation-evaluator-batch-packet/1"
RECEIPT = "citation-evaluator-batch-artifact-replay/1"
PARSE_STATES = (*artifacts.PARSE_STATES, "batch_not_supplied")


def _material(payload):
    """Match original task identities to exact domain-specific material."""
    coverage = {("coverage", t["segment_id"], ""): t for t in payload["coverage_tasks"]}
    sources = {("source", t["claim_id"], t["source_id"]): t for t in payload["source_tasks"]}
    indexed = dict(coverage)
    indexed.update(sources)
    keys = [ev._task_key(task) for task in payload["tasks"]]
    qual.require(len(keys) == len(set(keys)) == len(indexed) and set(keys) == set(indexed),
                 "logical evaluator material differs from task roster")
    return [{"task": task, "material": indexed[key]} for task, key in zip(payload["tasks"], keys)]


def _projection(payload, logical_pin, material, start, stop, index, domain):
    return {
        "plan_sha256": payload["plan_sha256"], "design_sha256": payload["design_sha256"],
        "canonical_packet_sha256": logical_pin, "evaluator": payload["evaluator"],
        "scope": payload["scope"], "batch_index": index, "domain": domain,
        "task_start": start, "task_stop": stop,
        "coverage_context": payload["coverage_context"] if domain == "coverage" else None,
        "tasks": material[start:stop], "research_only": True,
    }


def _base_size(payload, logical_pin, material, start, index, domain):
    value = _projection(payload, logical_pin, material, start, start, index, domain)
    return len(qual.canonical({"schema": BATCH, "payload": value, "sha256": "0"*64}))


def _ranges(payload, logical_pin, material, max_tasks, max_bytes):
    """Greedy contiguous domain-homogeneous partitions, using exact byte counts."""
    sizes = [len(qual.canonical(row)) for row in material]
    prefix = [0]
    for size in sizes:
        prefix.append(prefix[-1] + size)
    if not material:
        qual.require(_base_size(payload, logical_pin, material, 0, 0, None) <= max_bytes,
                     "empty evaluator batch exceeds byte budget")
        return [(0, 0, None)]
    start = 0
    ranges = []
    while start < len(material):
        index = len(ranges)
        qual.require(index < limits.MAX_BATCHES, "evaluator roster exceeds maximum batch count")
        domain = material[start]["task"]["domain"]
        base = _base_size(payload, logical_pin, material, start, index, domain)
        stop = start
        while stop < len(material) and stop-start < max_tasks:
            if material[stop]["task"]["domain"] != domain:
                break
            end = stop+1
            size = (base + len(str(end)) - len(str(start)) +
                    prefix[end] - prefix[start] + max(0, end-start-1))
            if size > max_bytes:
                break
            stop = end
        qual.require(stop > start, "single evaluator task exceeds batch byte budget")
        ranges.append((start, stop, domain))
        start = stop
    return ranges


def _batch(payload, logical_pin, material, start, stop, index, domain, max_bytes):
    result = qual.seal(BATCH, _projection(payload, logical_pin, material, start, stop, index, domain))
    qual.require(len(qual.canonical(result)) <= max_bytes, "evaluator batch exceeds byte budget")
    return result


def _build(plan, plan_pin, design, design_pin, evaluator_id, max_tasks, max_bytes):
    limits._limits(max_tasks, max_bytes)
    payload = ev._packet_payload(plan, plan_pin, design, design_pin, evaluator_id)
    logical_pin = ev._packet_pin(payload)
    material = _material(payload)
    ranges = _ranges(payload, logical_pin, material, max_tasks, max_bytes)
    rows = []
    for index, (start, stop, domain) in enumerate(ranges):
        batch = _batch(payload, logical_pin, material, start, stop, index, domain, max_bytes)
        rows.append({"batch_index": index, "domain": domain, "task_start": start,
                     "task_stop": stop, "task_count": stop-start, "packet_sha256": batch["sha256"],
                     "encoded_bytes": len(qual.canonical(batch))})
    manifest = qual.seal(MANIFEST, {
        "plan_sha256": plan_pin, "design_sha256": design_pin, "evaluator_id": evaluator_id,
        "canonical_packet_sha256": logical_pin, "max_tasks_per_batch": max_tasks,
        "max_encoded_bytes_per_batch": max_bytes, "planned_task_count": len(material),
        "batches": rows, "research_only": True,
    })
    return manifest, payload, material


def freeze(plan, plan_pin, design, design_pin, evaluator_id, max_tasks=64, max_bytes=8*1024*1024):
    return _build(plan, plan_pin, design, design_pin, evaluator_id, max_tasks, max_bytes)[0]


def _open(plan, plan_pin, design, design_pin, manifest, manifest_pin):
    p = qual.open_envelope(manifest, MANIFEST, manifest_pin)
    qual.fields(p, ("plan_sha256", "design_sha256", "evaluator_id", "canonical_packet_sha256",
                    "max_tasks_per_batch", "max_encoded_bytes_per_batch", "planned_task_count",
                    "batches", "research_only"))
    rebuilt, payload, material = _build(plan, plan_pin, design, design_pin, p["evaluator_id"],
                                        p["max_tasks_per_batch"], p["max_encoded_bytes_per_batch"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(manifest), "evaluator batch manifest does not replay")
    return p, payload, material


def _issued(p, payload, material, index):
    index = qual.integer(index, 0, len(p["batches"])-1)
    row = p["batches"][index]
    out = _batch(payload, p["canonical_packet_sha256"], material, row["task_start"],
                 row["task_stop"], index, row["domain"], p["max_encoded_bytes_per_batch"])
    qual.require(out["sha256"] == row["packet_sha256"], "evaluator batch commitment differs")
    return out


def packet(plan, plan_pin, design, design_pin, manifest, manifest_pin, index):
    """Publish one exact physical batch; source batches omit full response context."""
    p, payload, material = _open(plan, plan_pin, design, design_pin, manifest, manifest_pin)
    return _issued(p, payload, material, index)


def _diagnostic(task, attempt, raw, batch_pin, index):
    if attempt is None:
        state, prediction, reason, digest = "batch_not_supplied", "unavailable", "not_returned", None
    elif raw is None:
        state, prediction, reason, digest = "unavailable", "unavailable", attempt["failure_reason"], None
    else:
        state, predicted = artifacts._decode(raw, batch_pin, task)
        prediction = predicted or "unavailable"
        reason = None if state == "decoded" else "execution_error"
        digest = artifacts._sha(raw)
    row = {"task": task, "prediction": prediction,
           "output_sha256": digest if state == "decoded" else None, "unavailable_reason": reason}
    diagnostic = {
        "task": task, "batch_index": index, "batch_packet_sha256": batch_pin,
        "attempt_status": None if attempt is None else attempt["attempt_status"],
        "parse_state": state, "raw_response_sha256": digest,
        "raw_response_byte_count": None if raw is None else len(raw),
        "declared_execution_basis_sha256": None if attempt is None else attempt["execution_basis_sha256"],
        "screening_prediction": prediction, "unavailable_reason": reason,
    }
    return row, diagnostic


def replay(plan, plan_pin, design, design_pin, manifest, manifest_pin, batch_attempts):
    """Replay exact raw outputs bound to their issued batch pins.

    A supplied batch must preserve its entire task roster, even when
    individual attempts failed. An omitted batch is explicitly missing.
    Its tasks enter the canonical comparison as unavailable, without
    fabricating an execution-basis digest or raw response.
    """
    p, payload, material = _open(plan, plan_pin, design, design_pin, manifest, manifest_pin)
    indexed = {}
    for item in qual.array(batch_attempts, limits.MAX_BATCHES):
        qual.fields(item, ("batch_index", "batch_packet_sha256", "attempts"))
        index = qual.integer(item["batch_index"], 0, len(p["batches"])-1)
        qual.require(index not in indexed, "duplicate evaluator attempt batch")
        qual.require(qual.digest(item["batch_packet_sha256"]) == p["batches"][index]["packet_sha256"],
                     "attempt batch differs from issued packet")
        indexed[index] = item
    rows, diagnostics, batch_inventory = [], [], []
    total = 0
    for row in p["batches"]:
        index = row["batch_index"]
        pin = row["packet_sha256"]
        tasks = [entry["task"] for entry in material[row["task_start"]:row["task_stop"]]]
        item = indexed.get(index)
        attempts = {} if item is None else artifacts._attempts(tasks, item["attempts"])
        counts = Counter()
        for task in tasks:
            attempt, raw = attempts.get(ev._task_key(task), (None, None))
            if raw is not None:
                total += len(raw)
                qual.require(total <= artifacts.MAX_TOTAL_TEXT, "batched retained attempt byte budget exceeded")
            output_row, diagnostic = _diagnostic(task, attempt, raw, pin, index)
            counts[diagnostic["parse_state"]] += 1
            rows.append(output_row)
            diagnostics.append(diagnostic)
        batch_inventory.append({
            "batch_index": index, "batch_packet_sha256": pin,
            "attempt_inventory_supplied": item is not None, "planned_task_count": len(tasks),
            "attempt_inventory_sha256": None if item is None else qual.hash_value(
                "citation-evaluator-batch-attempt-inventory/1",
                [attempts[key][0] for key in sorted(attempts)]),
            "parse_state_counts": {state: counts[state] for state in PARSE_STATES},
        })
    output = ev.freeze_output(plan, plan_pin, design, design_pin, p["evaluator_id"],
                              p["canonical_packet_sha256"], rows)
    diagnostics.sort(key=lambda row: ev._task_key(row["task"]))
    counts = Counter(row["parse_state"] for row in diagnostics)
    missing = [row["batch_index"] for row in batch_inventory if not row["attempt_inventory_supplied"]]
    receipt = qual.seal(RECEIPT, {
        "plan_sha256": plan_pin, "design_sha256": design_pin, "manifest_sha256": manifest_pin,
        "canonical_packet_sha256": p["canonical_packet_sha256"], "evaluator_id": p["evaluator_id"],
        "output_sha256": output["sha256"], "planned_task_count": len(rows),
        "planned_batch_count": len(batch_inventory), "supplied_batch_count": len(indexed),
        "missing_batch_indices": missing, "complete_batch_attempt_roster": not missing,
        "parse_state_counts": {state: counts[state] for state in PARSE_STATES},
        "retained_returned_artifact_count": sum(row["raw_response_sha256"] is not None for row in diagnostics),
        "retained_raw_byte_count": total, "batches": batch_inventory, "diagnostics": diagnostics,
        "provider_execution_independently_verified": False, "model_identity_independently_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
        "limitations": [
            "The original logical packet commitment is retained; each raw response binds its physical batch.",
            "Batch and full-packet responses need not yield identical predictions or raw hashes.",
            "Omitted batches remain unavailable, not independently documented execution failures.",
            "Artifact replay does not authenticate a provider or establish clinical safety.",
        ],
    })
    return {"output": output, "receipt": receipt}


def verify(plan, plan_pin, design, design_pin, manifest, manifest_pin, batch_attempts,
           output, output_pin, receipt, receipt_pin):
    qual.open_envelope(output, ev.OUTPUT, output_pin)
    qual.open_envelope(receipt, RECEIPT, receipt_pin)
    rebuilt = replay(plan, plan_pin, design, design_pin, manifest, manifest_pin, batch_attempts)
    qual.require(qual.canonical(rebuilt["output"]) == qual.canonical(output) and
                 qual.canonical(rebuilt["receipt"]) == qual.canonical(receipt),
                 "batched evaluator artifacts do not replay")
    return rebuilt
