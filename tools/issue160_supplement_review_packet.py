"""Explicit private source packets for exact supplemental historical contexts.

Reuse the canonical native inventory and bounded blob preview reader.
Selected contexts are identified by independently pinned IDs; no source
text is extracted for unselected contexts beyond the inventory's bounded
static analysis. Packets never imply that the selected contexts suffice
for release, that any reviewer inspected them, or that a task is closed.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_private_review_notes as notes
from . import issue160_private_source_preview as preview
from . import issue160_supplement_review_inventory as inventory

PLAN = "issue160-supplement-review-packet-plan/1"
REPORT = "issue160-supplement-review-packet/1"
MAX_SELECTION = preview.MAX_SELECTED_TASKS
MAX_REASON_BYTES = 1024
MAX_COMPARES = 64
MAX_PACKET_BYTES = preview.MAX_REPORT_BYTES
FLAGS = tuple(sorted(set(inventory.FLAGS) | set(preview.FLAGS) | {
    "selection_complete_for_release", "omitted_contexts_resolved",
    "review_assignment_established", "packet_safe_to_disclose",
    "reviewer_identity_authenticated", "reviewer_independence_established",
}))
LIMITATIONS = (
    "Selections and comparison pairs are explicit operator requests.",
    "Every selected context belongs to one exact native historical inventory.",
    "Only explicitly selected source contexts appear in the source-text packet.",
    "The canonical blob reader checks exact object bytes and bounds private text.",
    "Nonordinary, unavailable and oversized previews remain explicit.",
    "Diffs are bounded review aids, not executable patches or semantic equivalence.",
    "Private source text and review reasons may be sensitive; outputs are not encrypted.",
    "No review, release, merge, clinical qualification or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(value, pin):
    p = gate.open_envelope(value, inventory.REPORT, pin)
    gate.require(p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int
                 and p["closed_requirement_count"] == 0
                 and all(p[k] is False for k in inventory.FLAGS),
                 "inventory claims unestablished authority")
    gate._digest(p["historical_report_sha256"])
    gate._digest(p["plan_sha256"])
    return p


def _index(p):
    rows = {}
    for row in p["review_contexts"]:
        ident = gate._digest(row["review_context_id"])
        gate.require(ident not in rows and row["review_completed"] is False
                     and row["independent_review_required"] is True,
                     "invalid inventory review context")
        subject = {"history_sha256": p["historical_report_sha256"],
                   "path": gate._path(row["path"]), "entry": gate._entry(row["entry"], "sha1")}
        same(ident, gate.digest(subject), "inventory context commitment differs")
        rows[ident] = row
    same(len(rows), p["source_context_count"], "inventory context denominator differs")
    same(gate.digest(p["review_contexts"]), p["review_context_roster_sha256"],
         "inventory context roster differs")
    return rows


def _selection(rows, index):
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_SELECTION,
                 "bounded explicit source context selection required")
    result, seen = [], set()
    for row in rows:
        gate.fields(row, ("review_context_id", "reason"))
        ident = gate._digest(row["review_context_id"])
        gate.require(ident in index and ident not in seen,
                     "unknown or duplicate source context selection")
        seen.add(ident)
        result.append({"review_context_id": ident,
                       "reason": notes._text(row["reason"], MAX_REASON_BYTES)})
    return sorted(result, key=lambda row: row["review_context_id"])


def _pairs(rows, selected, index):
    gate.require(isinstance(rows, list) and len(rows) <= MAX_COMPARES,
                 "bounded explicit comparison roster required")
    selected_ids = {row["review_context_id"] for row in selected}
    result, seen = [], set()
    for row in rows:
        gate.fields(row, ("from_context_id", "to_context_id", "reason"))
        a, b = (gate._digest(row[key]) for key in ("from_context_id", "to_context_id"))
        gate.require(a in selected_ids and b in selected_ids and a != b,
                     "comparison endpoints must be distinct selected contexts")
        gate.require(index[a]["path"] == index[b]["path"],
                     "comparison contexts must have the same exact path")
        gate.require((a, b) not in seen, "duplicate ordered source comparison")
        seen.add((a, b))
        result.append({"from_context_id": a, "to_context_id": b,
                       "reason": notes._text(row["reason"], MAX_REASON_BYTES)})
    return sorted(result, key=lambda row: (row["from_context_id"], row["to_context_id"]))


def freeze(value, pin, specification, *, authorized=False):
    gate.require(authorized is True, "explicit private source packet authorization required")
    p = _header(value, pin)
    index = _index(p)
    gate.fields(specification, ("selections", "comparisons"))
    selected = _selection(specification["selections"], index)
    comparisons = _pairs(specification["comparisons"], selected, index)
    return gate.seal(PLAN, {
        "inventory_sha256": pin,
        "historical_report_sha256": p["historical_report_sha256"],
        "historical_plan_sha256": p["plan_sha256"],
        "selected_contexts": selected,
        "comparison_pairs": comparisons,
        "source_context_roster_sha256": p["review_context_roster_sha256"],
        "inventory_context_count": len(index),
        "private_custody_required": True,
        "independent_review_required": True,
        **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def _plan(value, pin, source, source_pin):
    p = gate.open_envelope(value, PLAN, pin)
    spec = {"selections": p["selected_contexts"], "comparisons": p["comparison_pairs"]}
    same(value, freeze(source, source_pin, spec, authorized=True),
         "source packet plan does not reproduce")
    return p


def _capture_rows(reader, index, selected):
    result, contents = [], {}
    report_size = 0
    for selection in selected:
        ident = selection["review_context_id"]
        row = index[ident]
        meta, lines = reader.side(row["entry"])
        # Inventory-wide and selected-only unique-byte budgets differ.
        # If both reads returned exact digests, they must match; an
        # unavailable selected preview does not invalidate source scope.
        earlier = row["exact_blob_observation"]
        same(meta["entry"], earlier["entry"], "selected blob entry differs")
        if earlier["content_sha256"] is not None and meta["content_sha256"] is not None:
            same(meta["content_sha256"], earlier["content_sha256"], "selected blob digest differs")
        if earlier["size_bytes"] is not None:
            same(meta["size_bytes"], earlier["size_bytes"], "selected blob length differs")
        item = {
            "review_context_id": ident,
            "inventory_context_sha256": gate.digest(row),
            "path": row["path"],
            "entry": row["entry"],
            "category": row["category"],
            "operator_reason": selection["reason"],
            "review_reasons": row["review_reasons"],
            "historical_references": row["references"],
            "final_entry_context": row["final_entry_context"],
            "original_entry_context": row["original_entry_context"],
            "preview_observation": meta,
            "source_lines": lines,
            "independent_review_required": True,
            "review_completed": False,
        }
        report_size += len(gate.canonical(item))
        gate.require(report_size <= MAX_PACKET_BYTES, "source packet preview budget exceeded")
        result.append(item)
        contents[ident] = (meta, lines)
    return result, contents, report_size


def _capture_pairs(pairs, contents, remaining):
    result, size = [], 0
    for pair in pairs:
        a, b = (pair[key] for key in ("from_context_id", "to_context_id"))
        left, left_lines = contents[a]
        right, right_lines = contents[b]
        diff = preview._diff(left, right, left_lines, right_lines, (a, b))
        item = {**pair, "difference": diff, "semantic_equivalence_established": False}
        size += len(gate.canonical(item))
        gate.require(size <= remaining, "source packet comparison budget exceeded")
        result.append(item)
    return result


def capture(packet_plan, packet_pin, source, source_pin, baseline_repository,
            supplement_repository, history_plan, history_plan_pin, historical_report,
            historical_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private source packet authorization required")
    p = _plan(packet_plan, packet_pin, source, source_pin)
    actual = inventory.verify(source, source_pin, baseline_repository, supplement_repository,
                              history_plan, history_plan_pin, historical_report, historical_pin,
                              authorized=True)
    index = _index(actual["payload"])
    reader = preview.BlobReader(gate.Git(supplement_repository))
    selected, contents, size = _capture_rows(reader, index, p["selected_contexts"])
    comparisons = _capture_pairs(p["comparison_pairs"], contents, MAX_PACKET_BYTES - size)
    selected_ids = {row["review_context_id"] for row in selected}
    remaining_ids = sorted(set(index) - selected_ids)
    payload = {
        "packet_plan_sha256": packet_pin,
        "inventory_sha256": source_pin,
        "historical_report_sha256": historical_pin,
        "historical_plan_sha256": history_plan_pin,
        "inventory_context_count": len(index),
        "selected_context_count": len(selected),
        "unselected_context_count": len(remaining_ids),
        "unselected_context_roster_sha256": gate.digest(remaining_ids),
        "selected_context_roster_sha256": gate.digest(selected),
        "comparison_count": len(comparisons),
        "comparison_roster_sha256": gate.digest(comparisons),
        "unique_blob_bytes_read_for_packet": reader.read_bytes,
        "preview_state_counts": dict(sorted(Counter(
            row["preview_observation"]["preview_state"] for row in selected).items())),
        "comparison_state_counts": dict(sorted(Counter(
            row["difference"]["state"] for row in comparisons).items())),
        "selected_contexts": selected,
        "comparisons": comparisons,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    }
    value = gate.seal(REPORT, payload)
    gate.require(len(gate.canonical(value)) <= MAX_PACKET_BYTES,
                 "source packet final size budget exceeded")
    return value


def verify(report, pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(report, result, "native supplemental source packet does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for option in ("inventory", "inventory-sha256", "output"):
        parser.add_argument("--" + option, required=True)
    for option in ("selection", "packet-plan", "packet-plan-sha256", "baseline-repository",
                   "supplement-repository", "history-plan", "history-plan-sha256",
                   "history", "history-sha256", "report", "report-sha256"):
        parser.add_argument("--" + option)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private source packet authorization required")
        out = private._target(args.output, *[x for x in (
            args.inventory, args.selection, args.packet_plan, args.baseline_repository,
            args.supplement_repository, args.history_plan, args.history, args.report
        ) if x is not None])
        source = gate.read_json(args.inventory)
        native = (args.packet_plan, args.packet_plan_sha256, args.baseline_repository,
                  args.supplement_repository, args.history_plan, args.history_plan_sha256,
                  args.history, args.history_sha256)
        if args.action == "freeze":
            gate.require(args.selection and all(x is None for x in
                         (*native, args.report, args.report_sha256)),
                         "freeze requires only pinned inventory and explicit selections")
            result = freeze(source, args.inventory_sha256, gate.read_json(args.selection),
                            authorized=True)
        else:
            gate.require(all(native) and args.selection is None,
                         "exact inventory, packet plan and native history required")
            inputs = (gate.read_json(args.packet_plan), args.packet_plan_sha256,
                      source, args.inventory_sha256, args.baseline_repository,
                      args.supplement_repository, gate.read_json(args.history_plan),
                      args.history_plan_sha256, gate.read_json(args.history), args.history_sha256)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None,
                             "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained packet and pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs,
                                authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
    except (ValueError, OSError) as exc:
        print("supplement source packet refused: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
