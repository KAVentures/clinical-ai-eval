"""Shared evaluator presentation and retained-attempt replay.

Used by controlled citation probes and matched cohorts. A presentation
lock binds packet layout and limits, not actual provider dispatch or
clinical validity. Only the canonical evaluator decoder and comparison
output formats are used.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_artifacts as artifacts
from . import citation_evaluator_batches as batches

PRESENTATION = "controlled-citation-evaluator-presentation/1"


def _presentation(rows, models):
    """Prespecify one exact presentation contract per declared evaluator.

    The presentation changes the evidence visible to the evaluator in a
    single call. A full-packet result and a batched result are not
    automatically interchangeable estimands. Legacy designs without this
    optional roster remain descriptive and explicitly unlocked.
    """
    out = {}
    for row in qual.array(rows, ev.MAX_EVALUATORS):
        qual.fields(row, ("evaluator_id", "mode", "max_tasks", "max_bytes",
                          "presentation_basis_sha256"))
        ident = qual.token(row["evaluator_id"])
        qual.require(ident not in out, "duplicate evaluator presentation")
        out[ident] = row
    qual.require(set(out) == set(models), "presentation must cover exact evaluator roster")
    for row in out.values():
        qual.digest(row["presentation_basis_sha256"])
        qual.require(row["mode"] in ("full", "batched"), "unknown evaluator presentation")
        if row["mode"] == "full":
            qual.require(row["max_tasks"] is None and row["max_bytes"] is None,
                         "full presentation cannot specify batch limits")
        else:
            batches.limits._limits(row["max_tasks"], row["max_bytes"])
    return out


def _presentation_plan(plan, comparison, roster):
    """Derive exact expected packet or manifest pins, even for missing outputs."""
    entries = []
    for ident, row in sorted(roster.items()):
        entry = {"evaluator_id": ident, "mode": row["mode"],
                 "packet_sha256": None, "manifest_sha256": None,
                 "planned_batch_count": None}
        if row["mode"] == "full":
            packet = ev.evaluator_packet(plan, plan["sha256"], comparison,
                                         comparison["sha256"], ident)
            entry["packet_sha256"] = packet["sha256"]
        else:
            manifest = batches.freeze(plan, plan["sha256"], comparison, comparison["sha256"],
                                      ident, row["max_tasks"], row["max_bytes"])
            entry.update(manifest_sha256=manifest["sha256"],
                         packet_sha256=manifest["payload"]["canonical_packet_sha256"],
                         planned_batch_count=len(manifest["payload"]["batches"]))
        entries.append(entry)
    return qual.seal(PRESENTATION, {
        "plan_sha256": plan["sha256"], "comparison_sha256": comparison["sha256"],
        "expected_presentations": entries, "actual_dispatch_verified": False,
        "prospective_registration_independently_verified": False,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def _check_presentation(inventory, presentation):
    if presentation is None:
        return
    expected = {r["evaluator_id"]: r for r in presentation["payload"]["expected_presentations"]}
    for ident, row in inventory.items():
        spec = expected[ident]
        if spec["mode"] == "full":
            qual.require("manifest" not in row, "evaluator presentation differs from locked full mode")
            qual.require(row["packet_sha256"] == spec["packet_sha256"],
                         "evaluator packet differs from locked presentation")
        else:
            qual.require("manifest" in row, "evaluator presentation differs from locked batch mode")
            qual.require(row["manifest_sha256"] == spec["manifest_sha256"],
                         "evaluator manifest differs from locked presentation")


def _attempt_inventory(rows, models):
    out = {}
    for row in qual.array(rows, ev.MAX_EVALUATORS):
        qual.require(isinstance(row, dict), "invalid evaluator inventory")
        if "manifest" in row:
            qual.fields(row, ("evaluator_id", "manifest", "manifest_sha256", "batch_attempts"))
        else:
            qual.fields(row, ("evaluator_id", "packet_sha256", "attempts"))
        ident = qual.token(row["evaluator_id"])
        qual.require(ident in models and ident not in out, "unknown or duplicate controlled evaluator")
        out[ident] = row
    return out


def _attempt_bytes(rows):
    total = 0
    for attempt in qual.array(rows, ev.MAX_TASKS):
        qual.require(isinstance(attempt, dict), "invalid retained attempt")
        if attempt.get("attempt_status") == "returned":
            total += len(artifacts._raw_text(attempt.get("raw_response")))
    return total


def _outputs(plan, comparison, rows, models, budget, presentation=None):
    """Decode exact retained attempts through the existing canonical decoder."""
    by_model = _attempt_inventory(rows, models)
    _check_presentation(by_model, presentation)
    outputs, receipts = [], []
    total_bytes = 0
    for ident, row in sorted(by_model.items()):
        if "manifest" in row:
            manifest = row["manifest"]
            m = qual.open_envelope(manifest, batches.MANIFEST, row["manifest_sha256"])
            qual.require(m.get("evaluator_id") == ident, "controlled batch evaluator differs")
            for item in qual.array(row["batch_attempts"], batches.limits.MAX_BATCHES):
                qual.fields(item, ("batch_index", "batch_packet_sha256", "attempts"))
                total_bytes += _attempt_bytes(item["attempts"])
                qual.require(total_bytes <= budget, "controlled screening raw artifact budget exceeded")
            result = batches.replay(plan, plan["sha256"], comparison, comparison["sha256"],
                                    manifest, row["manifest_sha256"], row["batch_attempts"])
        else:
            total_bytes += _attempt_bytes(row["attempts"])
            qual.require(total_bytes <= budget, "controlled screening raw artifact budget exceeded")
            result = artifacts.replay(plan, plan["sha256"], comparison, comparison["sha256"],
                                      ident, row["packet_sha256"], row["attempts"])
        output = result["output"]
        receipt = result["receipt"]
        outputs.append({"output": output, "output_sha256": output["sha256"]})
        record = {
            "evaluator_id": ident, "output_sha256": output["sha256"],
            "artifact_receipt_sha256": receipt["sha256"],
            "parse_state_counts": receipt["payload"]["parse_state_counts"],
        }
        if "manifest" in row:
            record.update(manifest_sha256=row["manifest_sha256"],
                          complete_batch_attempt_roster=receipt["payload"]["complete_batch_attempt_roster"],
                          missing_batch_indices=receipt["payload"]["missing_batch_indices"])
        receipts.append(record)
    return outputs, receipts, total_bytes


