"""Bounded independent third-reader review with exact canonical assembly.

These packets contain no primary decisions, no selection by disagreement,
and no proposed replacement reference. The manifest partitions every
original third-reader task. Partial batches remain absent as a third
reader in the existing replication calculation.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_review_batches as common
from . import citation_third_reader as third

MANIFEST = "citation-third-reader-batch-manifest/1"
PACKET = "citation-third-reader-batch-packet/1"
SUBMISSION = "citation-third-reader-batch-submission/1"
RECEIPT = "citation-third-reader-batch-assembly/1"


def _projection(payload, pin, start, stop, index):
    return dict(common._projection(payload, pin, start, stop, index),
                design_sha256=payload["design_sha256"])


def _packet(payload, pin, start, stop, index, budget):
    value = qual.seal(PACKET, _projection(payload, pin, start, stop, index))
    qual.require(len(qual.canonical(value)) <= budget, "third-reader batch exceeds byte budget")
    return value


def _build(plan, plan_pin, design, design_pin, role, max_tasks, max_bytes):
    common._limits(max_tasks, max_bytes)
    payload = third._packet_payload(plan, plan_pin, design, design_pin, role)
    pin = qual._packet_pin(payload, third.PACKET)
    ranges = common._ranges(payload, pin, max_tasks, max_bytes, _projection, PACKET)
    rows = []
    for index, (start, stop) in enumerate(ranges):
        packet = _packet(payload, pin, start, stop, index, max_bytes)
        rows.append({"batch_index": index, "task_start": start, "task_stop": stop,
                     "task_count": stop-start, "packet_sha256": packet["sha256"],
                     "encoded_bytes": len(qual.canonical(packet))})
    manifest = qual.seal(MANIFEST, {
        "plan_sha256": plan_pin, "design_sha256": design_pin,
        "canonical_packet_sha256": pin, "role": role, "reviewer": payload["reviewer"],
        "max_tasks_per_batch": max_tasks, "max_encoded_bytes_per_batch": max_bytes,
        "planned_task_count": len(payload["tasks"]), "batches": rows, "research_only": True,
    })
    return manifest, payload


def freeze(plan, plan_pin, design, design_pin, role, max_tasks=64, max_bytes=8*1024*1024):
    return _build(plan, plan_pin, design, design_pin, role, max_tasks, max_bytes)[0]


def _open(plan, plan_pin, design, design_pin, manifest, manifest_pin):
    p = qual.open_envelope(manifest, MANIFEST, manifest_pin)
    qual.fields(p, ("plan_sha256", "design_sha256", "canonical_packet_sha256", "role",
                    "reviewer", "max_tasks_per_batch", "max_encoded_bytes_per_batch",
                    "planned_task_count", "batches", "research_only"))
    rebuilt, payload = _build(plan, plan_pin, design, design_pin, p["role"],
                              p["max_tasks_per_batch"], p["max_encoded_bytes_per_batch"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(manifest),
                 "third-reader batch manifest does not replay")
    return p, payload


def _issued(p, payload, index):
    index = qual.integer(index, 0, len(p["batches"])-1)
    row = p["batches"][index]
    out = _packet(payload, p["canonical_packet_sha256"], row["task_start"], row["task_stop"],
                  index, p["max_encoded_bytes_per_batch"])
    qual.require(out["sha256"] == row["packet_sha256"], "third-reader batch commitment differs")
    return out


def packet(plan, plan_pin, design, design_pin, manifest, manifest_pin, index):
    p, payload = _open(plan, plan_pin, design, design_pin, manifest, manifest_pin)
    return _issued(p, payload, index)


def _submission(p, manifest_pin, issued, rows):
    value = issued["payload"]
    ordered = common._validate_rows(p["role"], value["tasks"], rows)
    return qual.seal(SUBMISSION, {
        "plan_sha256": p["plan_sha256"], "design_sha256": p["design_sha256"],
        "manifest_sha256": manifest_pin, "canonical_packet_sha256": p["canonical_packet_sha256"],
        "batch_index": value["batch_index"], "batch_packet_sha256": issued["sha256"],
        "reviewer": p["reviewer"], "role": p["role"], "rows": ordered,
    })


def submit(plan, plan_pin, design, design_pin, manifest, manifest_pin, index, batch_pin, rows):
    p, payload = _open(plan, plan_pin, design, design_pin, manifest, manifest_pin)
    issued = _issued(p, payload, index)
    qual.require(issued["sha256"] == qual.digest(batch_pin), "third-reader batch pin differs")
    return _submission(p, manifest_pin, issued, rows)


def assemble(plan, plan_pin, design, design_pin, manifest, manifest_pin, items):
    """Only complete batches can contribute the original third-reader submission."""
    p, payload = _open(plan, plan_pin, design, design_pin, manifest, manifest_pin)
    indexed = {}
    for item in qual.array(items, common.MAX_BATCHES):
        qual.fields(item, ("submission", "submission_sha256"))
        receipt = item["submission"]
        value = qual.open_envelope(receipt, SUBMISSION, item["submission_sha256"])
        qual.fields(value, ("plan_sha256", "design_sha256", "manifest_sha256",
                            "canonical_packet_sha256", "batch_index", "batch_packet_sha256",
                            "reviewer", "role", "rows"))
        index = qual.integer(value["batch_index"], 0, len(p["batches"])-1)
        qual.require(index not in indexed, "duplicate third-reader batch submission")
        issued = _issued(p, payload, index)
        rebuilt = _submission(p, manifest_pin, issued, value["rows"])
        qual.require(qual.canonical(rebuilt) == qual.canonical(receipt),
                     "third-reader batch submission does not replay")
        indexed[index] = rebuilt
    missing = sorted(set(range(len(p["batches"]))) - set(indexed))
    submission = None
    if not missing:
        rows = [row for index in sorted(indexed) for row in indexed[index]["payload"]["rows"]]
        submission = third.submit(plan, plan_pin, design, design_pin, p["role"],
                                  p["reviewer"], p["canonical_packet_sha256"], rows)
    result = qual.seal(RECEIPT, {
        "plan_sha256": plan_pin, "design_sha256": design_pin,
        "manifest_sha256": manifest_pin, "canonical_packet_sha256": p["canonical_packet_sha256"],
        "role": p["role"], "reviewer": p["reviewer"],
        "planned_batch_count": len(p["batches"]), "submitted_batch_count": len(indexed),
        "planned_task_count": p["planned_task_count"],
        "submitted_task_count": sum(len(item["payload"]["rows"]) for item in indexed.values()),
        "missing_batch_indices": missing, "complete_batch_roster": not missing,
        "batch_submission_sha256s": [indexed[i]["sha256"] for i in sorted(indexed)],
        "canonical_submission_sha256": None if submission is None else submission["sha256"],
        "primary_reference_changed": False, "reviewer_identity_authenticated": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })
    return {"receipt": result, "submission": submission}


def verify(plan, plan_pin, design, design_pin, manifest, manifest_pin, items,
           receipt, receipt_pin, submission, submission_pin):
    qual.open_envelope(receipt, RECEIPT, receipt_pin)
    result = assemble(plan, plan_pin, design, design_pin, manifest, manifest_pin, items)
    qual.require(qual.canonical(result["receipt"]) == qual.canonical(receipt),
                 "third-reader batch assembly does not replay")
    if result["submission"] is None:
        qual.require(submission is None and submission_pin is None,
                     "incomplete third-reader assembly cannot claim canonical submission")
    else:
        qual.open_envelope(submission, third.SUBMISSION, submission_pin)
        qual.require(qual.canonical(result["submission"]) == qual.canonical(submission),
                     "third-reader canonical submission differs")
    return result


def replication(plan, plan_pin, design, design_pin, primary, reference, reference_pin,
                assemblies):
    """Replay distinct third-reader manifests and derive the original replication.

    Each supplied assembly may be partial, but no partial reader can enter
    the canonical report. A role without an assembly remains absent.
    """
    seen = set()
    submissions, details = [], []
    for item in qual.array(assemblies, 2):
        qual.fields(item, ("manifest", "manifest_sha256", "batch_submissions",
                           "receipt", "receipt_sha256", "submission", "submission_sha256"))
        result = verify(plan, plan_pin, design, design_pin, item["manifest"], item["manifest_sha256"],
                        item["batch_submissions"], item["receipt"], item["receipt_sha256"],
                        item["submission"], item["submission_sha256"])
        p = result["receipt"]["payload"]
        role = p["role"]
        qual.require(role not in seen, "duplicate third-reader batch role")
        seen.add(role)
        details.append({"role": role, "manifest_sha256": p["manifest_sha256"],
                        "assembly_receipt_sha256": result["receipt"]["sha256"],
                        "missing_batch_indices": p["missing_batch_indices"],
                        "planned_task_count": p["planned_task_count"],
                        "submitted_task_count": p["submitted_task_count"],
                        "complete_batch_roster": p["complete_batch_roster"]})
        if result["submission"] is not None:
            submission = result["submission"]
            submissions.append({"submission": submission, "submission_sha256": submission["sha256"]})
    submissions.sort(key=lambda item: item["submission"]["payload"]["role"])
    original = third.report(plan, plan_pin, design, design_pin, primary, reference, reference_pin, submissions)
    return {"report": original, "submissions": submissions,
            "batch_details": sorted(details, key=lambda row: row["role"])}
