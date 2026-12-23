"""Append-only self-declared notes on exact supplemental source packet contexts.

This adapter records explicit reviewer observations and follow-ups for
the supplemental inventory. It reuses the established note validation
helpers and preserves the exact packet and inventory commitments. A
reviewer note never becomes a source clearance or authenticated approval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_private_review_notes as notes
from . import issue160_supplement_review_packet as packet

PLAN = "issue160-supplement-review-notes-plan/1"
EVENT = "issue160-supplement-review-note/1"
REPORT = "issue160-supplement-review-notes/1"
MAX_EVENTS = 2000
MAX_REPORT_BYTES = 16 * 1024 * 1024
ACTIONS = notes.ACTIONS
FLAGS = tuple(sorted(set(packet.FLAGS) | set(notes.FLAGS) | {
    "all_selected_contexts_reviewed",
    "notes_establish_source_approval",
    "journal_author_identity_established",
    "prior_note_history_deleted",
}))
LIMITATIONS = (
    "Each note is bound to an exact pinned source packet and selected context.",
    "Reviewer labels, note text and external evidence digests are self-declared.",
    "Each event commits the preceding event; withdrawal retains the original note.",
    "Only the same self-declared reviewer label can withdraw its prior active note.",
    "A withdrawn note is not removed and does not resolve any underlying obligation.",
    "No source text is automatically copied into a note.",
    "No reviewer identity, independence, evidence authenticity or clinical validity is established.",
    "A context with notes remains open; no source, release or merge approval is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(value, pin):
    p = gate.open_envelope(value, packet.REPORT, pin)
    gate.require(p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int
                 and p["closed_requirement_count"] == 0
                 and all(p[k] is False for k in packet.FLAGS),
                 "source packet claims unestablished authority")
    return p


def _contexts(p):
    result = {}
    for row in p["selected_contexts"]:
        ident = gate._digest(row["review_context_id"])
        gate.require(ident not in result and row["review_completed"] is False
                     and row["independent_review_required"] is True,
                     "invalid selected packet context")
        gate._digest(row["inventory_context_sha256"])
        result[ident] = row
    same(len(result), p["selected_context_count"], "selected context count differs")
    same(gate.digest(p["selected_contexts"]), p["selected_context_roster_sha256"],
         "selected context roster differs")
    return result


def freeze(value, pin, *, authorized=False):
    gate.require(authorized is True, "explicit private supplemental notes authorization required")
    p = _header(value, pin)
    contexts = _contexts(p)
    roster = [{
        "review_context_id": ident,
        "context_sha256": gate.digest(row),
        "inventory_context_sha256": row["inventory_context_sha256"],
    } for ident, row in sorted(contexts.items())]
    return gate.seal(PLAN, {
        "source_packet_sha256": pin,
        "inventory_sha256": gate._digest(p["inventory_sha256"]),
        "historical_report_sha256": gate._digest(p["historical_report_sha256"]),
        "review_context_count": len(roster),
        "review_context_roster": roster,
        "review_context_roster_sha256": gate.digest(roster),
        "private_custody_required": True,
        "independent_review_required": True,
        **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def _plan(value, pin, source, source_pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(source, source_pin, authorized=True),
         "supplement notes plan does not reproduce")
    return p


def _evidence(values):
    gate.require(isinstance(values, list) and len(values) <= notes.MAX_EVIDENCE_PER_EVENT,
                 "bounded evidence reference list required")
    result, seen = [], set()
    for row in values:
        gate.fields(row, ("kind", "sha256"))
        kind = row["kind"]
        gate.require(kind in notes.EVIDENCE_TYPES, "unknown evidence reference type")
        digest = gate._digest(row["sha256"])
        gate.require((kind, digest) not in seen, "duplicate evidence reference")
        seen.add((kind, digest))
        result.append({"kind": kind, "sha256": digest})
    return sorted(result, key=lambda row: (row["kind"], row["sha256"]))


def _normalize(row, index, history, withdrawn):
    gate.fields(row, ("review_context_id", "reviewer_label", "action", "note",
                      "evidence", "withdraw_event_sha256"))
    ident = gate._digest(row["review_context_id"])
    gate.require(ident in index, "note context not in exact packet")
    reviewer = notes._reviewer(row["reviewer_label"])
    action = row["action"]
    gate.require(action in ACTIONS, "unsupported supplemental review note action")
    note = notes._text(row["note"], notes.MAX_NOTE_BYTES, multiline=True)
    evidence = _evidence(row["evidence"])
    target = row["withdraw_event_sha256"]
    if action == "withdrawal":
        target = gate._digest(target)
        prior = history.get(target)
        gate.require(prior is not None and target not in withdrawn,
                     "withdrawal target unavailable or already withdrawn")
        gate.require(prior["action"] != "withdrawal"
                     and prior["review_context_id"] == ident
                     and prior["reviewer_label"] == reviewer,
                     "withdrawal target context or reviewer differs")
    else:
        gate.require(target is None, "nonwithdrawal note cannot target a prior event")
    return {
        "review_context_id": ident,
        "reviewer_label": reviewer,
        "action": action,
        "note": note,
        "evidence": evidence,
        "withdraw_event_sha256": target,
    }


def _event(plan_pin, index, history, withdrawn, previous, row):
    body = _normalize(row, index, history, withdrawn)
    value = gate.seal(EVENT, {
        "plan_sha256": plan_pin,
        "sequence": len(history) + 1,
        "previous_event_sha256": previous,
        "context_sha256": index[body["review_context_id"]]["context_sha256"],
        **body,
        "reviewer_identity_authenticated": False,
        "evidence_references_independently_verified": False,
        "context_resolved": False,
    })
    gate.require(len(gate.canonical(value)) <= notes.MAX_EVENT_BYTES,
                 "supplemental note exceeds event budget")
    return value


def _replay(plan_pin, roster, events):
    gate.require(isinstance(events, list) and len(events) <= MAX_EVENTS,
                 "bounded supplemental note journal required")
    index = {row["review_context_id"]: row for row in roster}
    history, withdrawn, previous = {}, set(), None
    size = 0
    for value in events:
        size += len(gate.canonical(value))
        gate.require(size <= MAX_REPORT_BYTES, "supplemental note journal exceeds budget")
        p = gate.open_envelope(value, EVENT, value["sha256"])
        raw = {key: p[key] for key in ("review_context_id", "reviewer_label", "action",
                                       "note", "evidence", "withdraw_event_sha256")}
        expected = _event(plan_pin, index, history, withdrawn, previous, raw)
        same(value, expected, "supplemental note event or chain differs")
        ident = value["sha256"]
        gate.require(ident not in history, "duplicate supplemental note event")
        history[ident] = p
        previous = ident
        if p["action"] == "withdrawal":
            withdrawn.add(p["withdraw_event_sha256"])
    return index, history, withdrawn, previous


def _project(plan_pin, p, events):
    index, history, withdrawn, head = _replay(plan_pin, p["review_context_roster"], events)
    contexts = {}
    active_counts = Counter()
    for ident in index:
        contexts[ident] = {"event_count": 0, "active_note_count": 0,
                           "withdrawn_note_count": 0, "withdrawal_count": 0}
    for ident, row in history.items():
        stats = contexts[row["review_context_id"]]
        stats["event_count"] += 1
        if row["action"] == "withdrawal":
            stats["withdrawal_count"] += 1
        elif ident in withdrawn:
            stats["withdrawn_note_count"] += 1
        else:
            stats["active_note_count"] += 1
            active_counts[row["action"]] += 1
    rows = [{
        **index[ident], **contexts[ident],
        "independent_review_required": True,
        "context_resolved": False,
    } for ident in sorted(index)]
    value = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "source_packet_sha256": p["source_packet_sha256"],
        "inventory_sha256": p["inventory_sha256"],
        "historical_report_sha256": p["historical_report_sha256"],
        "event_count": len(events),
        "event_roster_sha256": gate.digest(events),
        "head_event_sha256": head,
        "events": events,
        "selected_context_count": len(index),
        "contexts_with_any_note_count": sum(row["event_count"] > 0 for row in rows),
        "contexts_with_active_note_count": sum(row["active_note_count"] > 0 for row in rows),
        "active_note_count": sum(active_counts.values()),
        "active_action_counts": {key: active_counts[key] for key in ACTIONS if key != "withdrawal"},
        "withdrawn_note_count": len(withdrawn),
        "context_status_rows": rows,
        "closed_context_count": 0,
        "closed_requirement_count": 0,
        "private_custody_required": True,
        "independent_review_required": True,
        **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(value)) <= MAX_REPORT_BYTES,
                 "supplemental review notes report exceeds budget")
    return value


def initialize(plan, plan_pin, source, source_pin, *packet_inputs, authorized=False):
    gate.require(authorized is True, "explicit private supplemental notes authorization required")
    p = _plan(plan, plan_pin, source, source_pin)
    packet.verify(source, source_pin, *packet_inputs, authorized=True)
    return _project(plan_pin, p, [])


def verify(value, pin, plan, plan_pin, source, source_pin, *packet_inputs, authorized=False):
    gate.require(authorized is True, "explicit private supplemental notes authorization required")
    p = _plan(plan, plan_pin, source, source_pin)
    packet.verify(source, source_pin, *packet_inputs, authorized=True)
    q = gate.open_envelope(value, REPORT, pin)
    expected = _project(plan_pin, p, q["events"])
    same(value, expected, "supplemental notes journal does not reproduce")
    return expected


def append(value, pin, plan, plan_pin, source, source_pin, response, *packet_inputs,
           authorized=False):
    gate.require(authorized is True, "explicit private supplemental notes authorization required")
    checked = verify(value, pin, plan, plan_pin, source, source_pin, *packet_inputs,
                     authorized=True)
    p = _plan(plan, plan_pin, source, source_pin)
    events = checked["payload"]["events"]
    index, history, withdrawn, previous = _replay(plan_pin, p["review_context_roster"], events)
    gate.require(len(events) < MAX_EVENTS, "supplemental note journal capacity reached")
    event = _event(plan_pin, index, history, withdrawn, previous, response)
    return _project(plan_pin, p, [*events, event])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "initialize", "append", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for option in ("packet", "packet-sha256", "output"):
        parser.add_argument("--" + option, required=True)
    for option in ("notes-plan", "notes-plan-sha256", "packet-plan", "packet-plan-sha256",
                   "inventory", "inventory-sha256", "baseline-repository", "supplement-repository",
                   "history-plan", "history-plan-sha256", "history", "history-sha256",
                   "journal", "journal-sha256", "response"):
        parser.add_argument("--" + option)
    a = parser.parse_args(argv)
    try:
        gate.require(a.confirm_private_custody, "explicit private supplemental notes authorization required")
        out = private._target(a.output, *[x for x in (
            a.packet, a.notes_plan, a.packet_plan, a.inventory, a.baseline_repository,
            a.supplement_repository, a.history_plan, a.history, a.journal, a.response
        ) if x is not None])
        source = gate.read_json(a.packet)
        native = (a.notes_plan, a.notes_plan_sha256, a.packet_plan, a.packet_plan_sha256,
                  a.inventory, a.inventory_sha256, a.baseline_repository, a.supplement_repository,
                  a.history_plan, a.history_plan_sha256, a.history, a.history_sha256)
        if a.action == "freeze":
            gate.require(all(x is None for x in (*native, a.journal, a.journal_sha256, a.response)),
                         "freeze requires only pinned source packet")
            result = freeze(source, a.packet_sha256, authorized=True)
        else:
            gate.require(all(native), "exact source packet and native replay inputs required")
            plan = gate.read_json(a.notes_plan)
            inputs = (gate.read_json(a.packet_plan), a.packet_plan_sha256,
                      gate.read_json(a.inventory), a.inventory_sha256, a.baseline_repository,
                      a.supplement_repository, gate.read_json(a.history_plan),
                      a.history_plan_sha256, gate.read_json(a.history), a.history_sha256)
            common = (plan, a.notes_plan_sha256, source, a.packet_sha256)
            if a.action == "initialize":
                gate.require(a.journal is None and a.journal_sha256 is None and a.response is None,
                             "initialize requires no prior journal or response")
                result = initialize(*common, *inputs, authorized=True)
            elif a.action == "verify":
                gate.require(a.journal and a.journal_sha256 and a.response is None,
                             "verify requires exact prior journal and no new response")
                result = verify(gate.read_json(a.journal), a.journal_sha256,
                                *common, *inputs, authorized=True)
            else:
                gate.require(a.journal and a.journal_sha256 and a.response,
                             "append requires exact prior journal and explicit response")
                result = append(gate.read_json(a.journal), a.journal_sha256, *common,
                                gate.read_json(a.response), *inputs, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
    except (ValueError, OSError) as exc:
        print("supplement review notes refused: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
