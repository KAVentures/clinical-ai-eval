"""Bounded historical detached reference transport consistency.

A sequence is ordered by the operator, not by an authenticated clock.
Reuse the native detached inspection and historical pair checks; add
cross-checkpoint identity consistency and externally anchored prefix
replay. No individual labels or predictions are reconstructed.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_retained_detached_pair as pair
from . import citation_retained_study_export as export

REPORT = "citation-retained-detached-history/1"
CHECKPOINT = "citation-retained-detached-history-checkpoint/1"
REFERENCE_PROJECTION = "citation-retained-detached-history-reference-projection/1"
ATTACHMENT_PROJECTION = "citation-retained-detached-history-attachment-projection/1"
MAX_SNAPSHOTS = 12
MAX_HISTORY_BYTES = 192 * 1024 * 1024
MAX_REFERENCE_COMMITMENTS = 100_000

FALSE_FLAGS = (
    "original_bundles_independently_replayed",
    "individual_predictions_independently_replayed",
    "individual_reference_transitions_reconstructed",
    "chronological_order_independently_verified",
    "history_completeness_independently_verified",
    "qualification_and_external_pooled",
    "previous_reference_superseded",
    "latest_reference_selected_as_truth",
    "actual_provider_execution_verified",
    "clinical_validation",
    "decision_grade",
    "deployment_authorized",
)
LIMITATIONS = (
    "Snapshot order is declared by the operator; no timestamps or completeness are authenticated.",
    "Each detached transport is inspected using the original native structural and arithmetic checks.",
    "Adjacent native pair comparisons preserve frozen commitments and aggregate prediction and route margins.",
    "Revisited reference commitments must retain the same disclosed child projections within each response cell.",
    "A caller-retained checkpoint pin anchors only the declared prefix ending at that checkpoint.",
    "Repeated snapshots and reference commitments are not independent encounters or fresh clinical evidence.",
    "Original locked inputs and native scientific replay remain necessary; no clinical authority is established.",
)


def _pins(index_pins):
    return [qual.digest(pin) for pin in qual.array(index_pins, MAX_SNAPSHOTS, 1)]


def _anchor(anchor, count):
    if anchor is None:
        return None
    qual.fields(anchor, ("position", "checkpoint_sha256"), "invalid detached history anchor")
    return {
        "position": qual.integer(anchor["position"], 1, count),
        "checkpoint_sha256": qual.digest(anchor["checkpoint_sha256"]),
    }


def _snapshot_parts(item):
    qual.require(isinstance(item, (list, tuple)) and len(item) == 3,
                 "invalid detached history snapshot")
    return item


def _reference_key(partition, row):
    return (partition, row["unit_id"], row["arm_id"],
            row["reference_status"], row["reference_report_sha256"])


def _reference_projection(row, supplemental):
    result = {
        "child_receipt_pins": pair._select(row, pair.CHILD_PINS),
        "integrity_projection": None,
    }
    if supplemental is not None:
        # The native pair adapter checks exactly these fields when two
        # adjacent snapshots preserve the same reference commitment.
        result["integrity_projection"] = pair._select(
            supplemental, ("reference_counts", "events"))
    return qual.hash_value(REFERENCE_PROJECTION, result)


def _remember_references(scope, files, remembered):
    """Check all appearances, not just adjacent equal reference pins.

    Keys are scoped to a response cell and partition. The same opaque
    reference pin is not evidence that labels in other cells coincide.
    A missing reference status stays explicit even when its pin is null.
    Only hashes of disclosed projections survive between iterations.
    """
    views = pair._view_index(scope, files["original_report"]["payload"])
    supplement = files.get("group_integrity")
    integrity = None
    if supplement is not None:
        integrity = pair._view_index(scope, supplement["payload"])
        qual.require(set(integrity) == set(views), "detached history integrity partition roster differs")
    checked = repeated = 0
    for partition, view in views.items():
        rows = export._cell_index(view["children"])
        related = None
        if integrity is not None:
            related = export._cell_index(integrity[partition]["cells"])
            qual.require(set(related) == set(rows), "detached history integrity response roster differs")
        for cell, row in rows.items():
            key = _reference_key(partition, row)
            projection = _reference_projection(row, None if related is None else related[cell])
            checked += 1
            if key in remembered:
                qual.require(remembered[key] == projection,
                             "revisited detached cell reference has different child projection")
                repeated += 1
            else:
                qual.require(len(remembered) < MAX_REFERENCE_COMMITMENTS,
                             "detached history reference commitment budget exceeded")
                remembered[key] = projection
    return checked, repeated


def _attachment_signature(payload):
    return (payload["study_result_sha256"],
            qual.hash_value(ATTACHMENT_PROJECTION, payload["entries"]))


def _check_revisited_attachment(payload, attachments, results):
    attachment = payload["reference_attachment_sha256"]
    result = payload["study_result_sha256"]
    signature = _attachment_signature(payload)
    if attachment in attachments:
        qual.require(attachments[attachment] == signature,
                     "revisited detached attachment has different result or member commitments")
    if result in results:
        qual.require(results[result] == attachment,
                     "revisited detached result binds different reference attachment")
    return attachment in attachments


def _checkpoint(position, prior, index, pair_receipt, checked, repeated, attachment_revisited):
    p = index["payload"]
    return qual.seal(CHECKPOINT, {
        "position": position,
        "previous_checkpoint_sha256": prior,
        "index_sha256": index["sha256"],
        "reference_attachment_sha256": p["reference_attachment_sha256"],
        "study_result_sha256": p["study_result_sha256"],
        "native_pair_inspection_sha256": None if pair_receipt is None else pair_receipt["sha256"],
        "cell_reference_commitments_checked": checked,
        "revisited_cell_reference_commitments": repeated,
        "attachment_commitment_revisited": attachment_revisited,
    })


def _receipt_header(receipt, receipt_pin, pins, anchor):
    """Verify the declared sequence before opening any supplied directory."""
    p = qual.open_envelope(receipt, REPORT, receipt_pin)
    qual.require(p["index_sha256s"] == pins, "detached history receipt belongs to different index sequence")
    qual.require(p["snapshot_count"] == len(pins) and type(p["snapshot_count"]) is int,
                 "detached history receipt snapshot count differs")
    qual.require(p["expected_anchor"] == anchor, "detached history receipt anchor differs")
    qual.require(p["anchor_pin_matched"] is (anchor is not None),
                 "detached history receipt anchor status differs")
    for flag in FALSE_FLAGS:
        qual.require(p[flag] is False, "detached history receipt claims unestablished authority")
    checkpoints = qual.array(p["checkpoint_sha256s"], len(pins), len(pins))
    for pin in checkpoints:
        qual.digest(pin)
    qual.require(p["latest_checkpoint_sha256"] == checkpoints[-1],
                 "detached history receipt head differs")
    if anchor is not None:
        qual.require(checkpoints[anchor["position"] - 1] == anchor["checkpoint_sha256"],
                     "detached history receipt differs from retained anchor")
    return checkpoints


def _assemble(index_pins, load_verified, *, anchor=None, expected_checkpoints=None):
    """Internal composition over an inspected snapshot loader.

    The native CLI loader validates the index on its descriptor before
    opening members, and fully inspects the exact transport. The public
    in-memory adapter also uses export.inspect for every snapshot.
    Only two full snapshots are needed for adjacent comparisons.
    """
    pins = _pins(index_pins)
    anchor = _anchor(anchor, len(pins))
    attachments, results, remembered = {}, {}, {}
    checkpoints = []
    checkpoint_pins = []
    previous_index = previous_files = None
    first = None
    total_bytes = total_checks = total_revisited = 0
    for position, pin in enumerate(pins, 1):
        header = []

        def validate(index):
            qual.require(not header, "detached history loader supplied multiple index headers")
            p, _ = export._index_header(index, pin)
            if previous_index is not None:
                pair.preflight_indexes(previous_index, pins[position - 2], index, pin)
            size = p["aggregate_canonical_receipt_bytes"] + len(qual.canonical(index))
            qual.require(total_bytes + size <= MAX_HISTORY_BYTES,
                         "aggregate detached history transport budget exceeded")
            revisited = _check_revisited_attachment(p, attachments, results)
            header.append((index["sha256"], size, revisited))

        index, files = load_verified(position - 1, pin, validate)
        qual.require(len(header) == 1 and header[0][0] == index["sha256"] == pin,
                     "detached history loader did not inspect the requested index")
        _, size, revisited = header[0]
        total_bytes += size
        p = index["payload"]
        scope = p["scope"]
        comparison = None
        if previous_index is None:
            first = {"scope": scope, "input_manifest_sha256": p["input_manifest_sha256"],
                     "prepared_sha256": p["prepared_sha256"],
                     "pre_reference_lock_sha256": files["pre_reference_lock"]["sha256"]}
        else:
            comparison = pair._inspect_verified(previous_index, previous_files, index, files)
        checked, repeated = _remember_references(scope, files, remembered)
        total_checks += checked
        total_revisited += repeated
        checkpoint = _checkpoint(position, checkpoint_pins[-1] if checkpoint_pins else None,
                                 index, comparison, checked, repeated, revisited)
        checkpoint_pin = checkpoint["sha256"]
        if anchor is not None and anchor["position"] == position:
            qual.require(checkpoint_pin == anchor["checkpoint_sha256"],
                         "detached history differs from independently retained checkpoint")
        if expected_checkpoints is not None:
            qual.require(checkpoint_pin == expected_checkpoints[position - 1],
                         "detached history checkpoint does not replay")
        attachments[p["reference_attachment_sha256"]] = _attachment_signature(p)
        results[p["study_result_sha256"]] = p["reference_attachment_sha256"]
        checkpoints.append(checkpoint)
        checkpoint_pins.append(checkpoint_pin)
        previous_index, previous_files = index, files

    qual.require(total_checks - total_revisited == len(remembered),
                 "detached history reference commitment denominator differs")
    return qual.seal(REPORT, {
        **first,
        "snapshot_count": len(pins),
        "index_sha256s": pins,
        "distinct_index_count": len(set(pins)),
        "distinct_reference_attachment_count": len(attachments),
        "revisited_reference_attachment_count": len(pins) - len(attachments),
        "native_adjacent_pair_inspection_count": len(pins) - 1,
        "aggregate_canonical_transport_bytes": total_bytes,
        "cell_reference_commitment_observations": total_checks,
        "distinct_cell_reference_commitments": len(remembered),
        "revisited_cell_reference_commitment_observations": total_revisited,
        "checkpoint_sha256s": checkpoint_pins,
        "latest_checkpoint_sha256": checkpoint_pins[-1],
        "checkpoints": checkpoints,
        "expected_anchor": anchor,
        "anchor_pin_matched": anchor is not None,
        "all_supplied_detached_transports_inspected": True,
        "fixed_native_receipts_and_aggregate_margins_preserved": True,
        "revisited_reference_projections_consistent": True,
        **{flag: False for flag in FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": list(LIMITATIONS),
    })


def _memory_loader(snapshots):
    rows = [_snapshot_parts(item) for item in qual.array(snapshots, MAX_SNAPSHOTS, 1)]
    pins = _pins([row[1] for row in rows])

    def load(position, pin, validate):
        index, retained_pin, files = rows[position]
        qual.require(retained_pin == pin, "detached history snapshot pin differs")
        validate(index)
        export.inspect(index, pin, files)
        return index, files
    return pins, load


def inspect(snapshots, *, anchor=None):
    """Inspect an ordered list of (index, independently retained pin, files)."""
    pins, load = _memory_loader(snapshots)
    return _assemble(pins, load, anchor=anchor)


def verify(snapshots, receipt, receipt_pin, *, anchor=None):
    """Replay all native inspections and match an independently pinned history."""
    pins, load = _memory_loader(snapshots)
    anchor = _anchor(anchor, len(pins))
    expected = _receipt_header(receipt, receipt_pin, pins, anchor)
    actual = _assemble(pins, load, anchor=anchor, expected_checkpoints=expected)
    pair._equal(actual, receipt, "detached history receipt does not replay")
    return actual
