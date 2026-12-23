"""Strict structural inspection of a retained detached history receipt.

The original history engine is the sole native replay authority. This
module validates a pinned receipt's disclosed chain, exact counters,
and authority boundaries without any transport members. A self-consistent
receipt is not proof that its declared native inspections happened.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_retained_detached_history as history

SCHEMA = "citation-retained-detached-history-structure/1"
REPORT_FIELDS = (
    "scope", "input_manifest_sha256", "prepared_sha256",
    "pre_reference_lock_sha256", "snapshot_count", "index_sha256s",
    "distinct_index_count", "distinct_reference_attachment_count",
    "revisited_reference_attachment_count", "native_adjacent_pair_inspection_count",
    "aggregate_canonical_transport_bytes", "cell_reference_commitment_observations",
    "distinct_cell_reference_commitments", "revisited_cell_reference_commitment_observations",
    "checkpoint_sha256s", "latest_checkpoint_sha256", "checkpoints",
    "expected_anchor", "anchor_pin_matched",
    "all_supplied_detached_transports_inspected",
    "fixed_native_receipts_and_aggregate_margins_preserved",
    "revisited_reference_projections_consistent",
    *history.FALSE_FLAGS, "classification", "limitations",
)
CHECKPOINT_FIELDS = (
    "position", "previous_checkpoint_sha256", "index_sha256",
    "reference_attachment_sha256", "study_result_sha256",
    "native_pair_inspection_sha256", "cell_reference_commitments_checked",
    "revisited_cell_reference_commitments", "attachment_commitment_revisited",
)
DECLARED_TRUE = (
    "all_supplied_detached_transports_inspected",
    "fixed_native_receipts_and_aggregate_margins_preserved",
    "revisited_reference_projections_consistent",
)


def _require_equal(actual, expected, message):
    # JSON equality distinguishes bool from integer unlike Python ==.
    qual.require(qual.canonical(actual) == qual.canonical(expected), message)


def _same_count(value, expected, message):
    qual.require(type(value) is int and value == expected, message)


def _read_header(receipt, pin):
    p = qual.open_envelope(receipt, history.REPORT, pin)
    qual.fields(p, REPORT_FIELDS, "detached history report field roster differs")
    qual.require(p["scope"] in ("matched", "protected"), "invalid detached history scope")
    for field in ("input_manifest_sha256", "prepared_sha256", "pre_reference_lock_sha256"):
        qual.digest(p[field])
    for flag in history.FALSE_FLAGS:
        qual.require(p[flag] is False, "detached history receipt claims unestablished authority")
    for flag in DECLARED_TRUE:
        qual.require(p[flag] is True, "detached history receipt omits required declaration")
    qual.require(p["classification"] == "restricted_research_metadata",
                 "invalid detached history classification")
    _require_equal(p["limitations"], list(history.LIMITATIONS), "detached history limitations differ")
    pins = history._pins(p["index_sha256s"])
    n = len(pins)
    _same_count(p["snapshot_count"], n, "detached history snapshot count differs")
    anchor = history._anchor(p["expected_anchor"], n)
    _require_equal(p["expected_anchor"], anchor, "invalid declared history anchor")
    qual.require(p["anchor_pin_matched"] is (anchor is not None),
                 "detached history anchor status differs")
    checkpoints = qual.array(p["checkpoints"], n, n)
    checkpoint_pins = [qual.digest(x) for x in qual.array(p["checkpoint_sha256s"], n, n)]
    qual.require(len(set(checkpoint_pins)) == n, "detached history checkpoint pin reused")
    qual.require(p["latest_checkpoint_sha256"] == checkpoint_pins[-1],
                 "detached history checkpoint head differs")
    if anchor is not None:
        qual.require(checkpoint_pins[anchor["position"] - 1] == anchor["checkpoint_sha256"],
                     "detached history declared anchor differs")
    qual.integer(p["aggregate_canonical_transport_bytes"], n, history.MAX_HISTORY_BYTES)
    return p, pins, checkpoints, checkpoint_pins, anchor


def _remember(mapping, key, value, message):
    if key in mapping:
        qual.require(mapping[key] == value, message)
        return True
    mapping[key] = value
    return False


def _checkpoint_payload(checkpoint, pin, position, index_pin, previous_pin):
    p = qual.open_envelope(checkpoint, history.CHECKPOINT, pin)
    qual.fields(p, CHECKPOINT_FIELDS, "detached history checkpoint field roster differs")
    _same_count(p["position"], position, "detached history checkpoint position differs")
    qual.require(p["index_sha256"] == index_pin and p["previous_checkpoint_sha256"] == previous_pin,
                 "detached history checkpoint association differs")
    attachment = qual.digest(p["reference_attachment_sha256"])
    result = qual.digest(p["study_result_sha256"])
    if position == 1:
        qual.require(p["native_pair_inspection_sha256"] is None,
                     "initial detached history checkpoint claims native pair")
    else:
        qual.digest(p["native_pair_inspection_sha256"])
    checked = qual.integer(p["cell_reference_commitments_checked"], 0, history.MAX_REFERENCE_COMMITMENTS)
    repeated = qual.integer(p["revisited_cell_reference_commitments"], 0, checked)
    qual.require(type(p["attachment_commitment_revisited"]) is bool,
                 "invalid detached history attachment recurrence flag")
    return p, attachment, result, checked, repeated


def _chain(p, pins, checkpoints, checkpoint_pins):
    indexes, attachments, results, pairs = {}, {}, {}, {}
    total = revisited = distinct = 0
    previous_index = previous_checkpoint = None
    fixed_cells = None
    for i, (index_pin, checkpoint, checkpoint_pin) in enumerate(
            zip(pins, checkpoints, checkpoint_pins), 1):
        row, attachment, result, checked, repeated = _checkpoint_payload(
            checkpoint, checkpoint_pin, i, index_pin, previous_checkpoint)
        # One frozen study has the same response-cell roster at every
        # snapshot, even if reference evidence is unavailable.
        if fixed_cells is None:
            fixed_cells = checked
        qual.require(checked == fixed_cells, "detached history fixed cell count differs")
        seen_index = _remember(indexes, index_pin, (attachment, result),
                               "revisited index has inconsistent attachment or result")
        seen_attachment = _remember(attachments, attachment, result,
                                    "revisited attachment has inconsistent result")
        _remember(results, result, attachment, "revisited result has inconsistent attachment")
        qual.require(row["attachment_commitment_revisited"] is seen_attachment,
                     "detached history attachment recurrence differs")
        if i == 1:
            qual.require(repeated == 0, "initial history checkpoint has recurrent cell commitments")
        if seen_index or seen_attachment:
            qual.require(repeated == checked, "revisited snapshot does not preserve all cell commitments")
        # Only previously seen distinct commitments can recur.
        qual.require(repeated <= distinct, "detached history recurrent cell count exceeds prior inventory")
        if previous_index is not None:
            key = previous_index, index_pin
            pair_pin = row["native_pair_inspection_sha256"]
            _remember(pairs, key, pair_pin, "revisited ordered pair has inconsistent native inspection")
        total += checked
        revisited += repeated
        distinct += checked - repeated
        qual.require(distinct <= history.MAX_REFERENCE_COMMITMENTS,
                     "detached history reference commitment budget exceeded")
        previous_index, previous_checkpoint = index_pin, checkpoint_pin

    for key, value in (
        ("distinct_index_count", len(indexes)),
        ("distinct_reference_attachment_count", len(attachments)),
        ("revisited_reference_attachment_count", len(pins) - len(attachments)),
        ("native_adjacent_pair_inspection_count", len(pins) - 1),
        ("cell_reference_commitment_observations", total),
        ("distinct_cell_reference_commitments", distinct),
        ("revisited_cell_reference_commitment_observations", revisited),
    ):
        _same_count(p[key], value, "detached history aggregate counter differs: " + key)
    return {
        "fixed_response_cell_count": fixed_cells,
        "distinct_index_count": len(indexes),
        "distinct_reference_attachment_count": len(attachments),
        "distinct_ordered_native_pair_count": len(pairs),
        "cell_reference_commitment_observations": total,
        "distinct_cell_reference_commitments": distinct,
        "revisited_cell_reference_commitment_observations": revisited,
    }


def inspect(receipt, receipt_pin, *, expected_checkpoint=None):
    """Inspect disclosed structure, optionally matching an external checkpoint.

    The report's own anchor declaration is not treated as an external
    pin. A caller may independently supply a checkpoint position/digest.
    Even that confirms only the pinned chain, not original native replay.
    """
    p, pins, checkpoints, checkpoint_pins, declared = _read_header(receipt, receipt_pin)
    external = history._anchor(expected_checkpoint, len(pins))
    if external is not None:
        qual.require(checkpoint_pins[external["position"] - 1] == external["checkpoint_sha256"],
                     "detached structure differs from independently retained checkpoint")
    counts = _chain(p, pins, checkpoints, checkpoint_pins)
    return qual.seal(SCHEMA, {
        "history_sha256": receipt_pin,
        "scope": p["scope"],
        "input_manifest_sha256": p["input_manifest_sha256"],
        "prepared_sha256": p["prepared_sha256"],
        "pre_reference_lock_sha256": p["pre_reference_lock_sha256"],
        "snapshot_count": len(pins),
        "index_sha256s": pins,
        "checkpoint_sha256s": checkpoint_pins,
        "latest_checkpoint_sha256": checkpoint_pins[-1],
        "declared_history_anchor": declared,
        "independently_supplied_checkpoint": external,
        "independent_checkpoint_matched": external is not None,
        "disclosed_chain_and_counters_consistent": True,
        "declared_transport_byte_count": p["aggregate_canonical_transport_bytes"],
        "transport_byte_count_independently_recomputed": False,
        "declared_native_inspections_independently_replayed": False,
        **counts,
        **{flag: False for flag in history.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": [
            "Only the independently pinned history receipt and its disclosed chain were inspected.",
            "The original index, native receipts, individual labels and transport bytes were not read.",
            "Repeated commitment consistency does not establish that the declared native inspections occurred.",
            "The receipt's own anchor declaration is distinct from a caller-supplied independent checkpoint.",
            "No authenticated chronology, complete history, clinical qualification or deployment authority is established.",
        ],
    })


def verify(receipt, receipt_pin, inspection, inspection_pin, *, expected_checkpoint=None):
    qual.open_envelope(inspection, SCHEMA, inspection_pin)
    actual = inspect(receipt, receipt_pin, expected_checkpoint=expected_checkpoint)
    _require_equal(actual, inspection, "detached history structural inspection does not replay")
    return actual


def prefix_compare(previous, previous_pin, current, current_pin):
    """Compare two disclosed structures without assuming chronological order.

    Equal checkpoint prefixes bind the same sequence of disclosed claims.
    They do not prove that the underlying exports exist or were replayed.
    """
    a = inspect(previous, previous_pin)["payload"]
    b = inspect(current, current_pin)["payload"]
    for field in ("scope", "input_manifest_sha256", "prepared_sha256", "pre_reference_lock_sha256"):
        qual.require(a[field] == b[field], "detached history structures belong to different frozen studies")
    n = a["snapshot_count"]
    m = b["snapshot_count"]
    qual.require(n <= m, "current detached history is shorter than retained prefix")
    qual.require(a["checkpoint_sha256s"] == b["checkpoint_sha256s"][:n],
                 "current detached history does not preserve retained checkpoint prefix")
    qual.require(a["index_sha256s"] == b["index_sha256s"][:n],
                 "current detached history does not preserve retained index prefix")
    return qual.seal("citation-retained-detached-history-prefix/1", {
        "previous_history_sha256": previous_pin,
        "current_history_sha256": current_pin,
        "scope": a["scope"],
        "retained_prefix_count": n,
        "current_snapshot_count": m,
        "appended_declared_snapshot_count": m - n,
        "retained_checkpoint_sha256": a["latest_checkpoint_sha256"],
        "current_checkpoint_sha256": b["latest_checkpoint_sha256"],
        "same_declared_checkpoint_sequence": n == m,
        "declared_prefix_preserved": True,
        "declared_native_inspections_independently_replayed": False,
        **{flag: False for flag in history.FALSE_FLAGS},
        "classification": "restricted_research_metadata",
        "limitations": [
            "Prefix equality concerns only the independently pinned disclosed checkpoint sequence.",
            "No transport was opened, no reference was selected, and chronology is not authenticated.",
        ],
    })
