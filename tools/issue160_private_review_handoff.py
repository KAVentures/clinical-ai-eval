"""Scoped private review handoffs and proposed note imports.

Reuse the native provider review and append-only notes verifier. A handoff
exposes only explicitly selected task metadata and note commitments, not
note bodies or source bytes. It is not a public-safe disclosure mechanism.
Returned observations are proposals; this module never edits the journal,
authenticates reviewers, verifies external evidence, or authorizes release.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_notes as notes

HANDOFF = "issue160-review-handoff/1"
RESPONSE = "issue160-review-handoff-response/1"
IMPORT = "issue160-review-handoff-proposed-import/1"
MAX_SELECTED = 100
MAX_RESPONSES = 200
MAX_HANDOFF_BYTES = 4 * 1024 * 1024
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
FLAGS = tuple(sorted(set(notes.FLAGS) | {
    "reviewer_identity_authenticated",
    "recipient_authorization_verified",
    "public_disclosure_authorized",
    "response_author_authenticated",
    "journal_mutated",
    "proposal_accepted",
    "task_closed",
}))
LIMITATIONS = (
    "Only explicitly selected task metadata and active note commitments are projected.",
    "Task paths, labels, identities and digests can themselves be sensitive.",
    "No note body or evidence document is included in the handoff.",
    "Reviewer labels and returned observations are self-declared, not signed attestations.",
    "Proposed imports do not modify the journal or establish independent review completion.",
    "Every blocker and independent review obligation remains open.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _selection(value):
    gate.require(isinstance(value, list) and 1 <= len(value) <= MAX_SELECTED,
                 "bounded explicit task selection required")
    result = [gate._digest(item) for item in value]
    gate.require(len(set(result)) == len(result), "duplicate selected task")
    return result


def _note_header(value, pin):
    p = gate.open_envelope(value, notes.REPORT, pin)
    gate.require(p["native_provider_review_replayed"] is True
                 and p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in notes.FLAGS),
                 "journal receipt claims unestablished authority")
    return p


def _index(rows, key):
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(ident not in result, "duplicate review subject")
        result[ident] = row
    return result


def _task_view(row):
    """Allowlist the selected context; never include private reviewer labels."""
    gate.require(row["task_closed"] is False
                 and row["review_completion_established"] is False
                 and row["independent_review_required"] is True, "task authority differs")
    active = row["active_note_sha256"]
    gate.require(isinstance(active, list) and len(active) == len(set(active)),
                 "invalid active note roster")
    for pin in active:
        gate._digest(pin)
    same(row["active_note_count"], len(active), "active note denominator differs")
    return {
        "task_id": gate._digest(row["task_id"]),
        "kind": row["kind"],
        "subject": row["subject"],
        "source_context_sha256": row["source_context_sha256"],
        "role_proposed": row["role_proposed"],
        "active_note_sha256": active,
        "active_note_count": len(active),
        "active_disagreement_count": row["active_disagreement_count"],
        "active_followup_count": row["active_followup_count"],
        "independent_review_required": True,
    }


def _project(value, pin, selected, reviewer):
    p = _note_header(value, pin)
    reviewer = notes._reviewer(reviewer)
    selected = _selection(selected)
    by_id = _index(p["task_notes"], "task_id")
    same(len(by_id), p["task_count"], "journal task roster differs")
    gate.require(set(selected) <= set(by_id), "selected task not present in journal")
    tasks = [_task_view(by_id[task]) for task in selected]
    event_count = p["event_count"]
    gate.require(type(event_count) is int and 0 <= event_count <= notes.MAX_EVENTS,
                 "invalid journal event count")
    same(event_count, len(p["event_sha256"]), "journal event count differs")
    head = p["last_event_sha256"]
    same(head, p["event_sha256"][-1] if event_count else None, "journal head differs")
    result = gate.seal(HANDOFF, {
        "journal_sha256": pin,
        "plan_sha256": p["plan_sha256"],
        "native_provider_review_sha256": p["native_provider_review_sha256"],
        "identity": p["identity"],
        "journal_event_count": event_count,
        "journal_head_sha256": head,
        "intended_reviewer_label": reviewer,
        "selected_task_ids": selected,
        "selected_tasks": tasks,
        "selected_task_count": len(tasks),
        "unselected_task_count": len(by_id) - len(tasks),
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= MAX_HANDOFF_BYTES, "handoff exceeds budget")
    return result


def capture(value, pin, selected, reviewer, note_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private handoff authorization required")
    result = _project(value, pin, selected, reviewer)
    notes.verify(value, pin, *note_inputs, authorized=True)
    return result


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private handoff authorization required")
    gate.open_envelope(value, HANDOFF, pin)
    result = capture(*inputs, authorized=True)
    same(result, value, "review handoff does not reproduce")
    return result


def _handoff(value, pin):
    p = gate.open_envelope(value, HANDOFF, pin)
    gate.require(len(gate.canonical(value)) <= MAX_HANDOFF_BYTES, "handoff exceeds budget")
    gate.fields(p, ("journal_sha256", "plan_sha256", "native_provider_review_sha256", "identity",
                    "journal_event_count", "journal_head_sha256", "intended_reviewer_label",
                    "selected_task_ids", "selected_tasks", "selected_task_count",
                    "unselected_task_count", "private_custody_required", "independent_review_required",
                    "closed_requirement_count", *FLAGS, "limitations"))
    for field in ("journal_sha256", "plan_sha256", "native_provider_review_sha256"):
        gate._digest(p[field])
    ci._identity_fields(p["identity"])
    count = p["journal_event_count"]
    gate.require(type(count) is int and 0 <= count <= notes.MAX_EVENTS, "invalid handoff journal count")
    if count:
        gate._digest(p["journal_head_sha256"])
    else:
        gate.require(p["journal_head_sha256"] is None, "empty handoff journal must have no head")
    reviewer = notes._reviewer(p["intended_reviewer_label"])
    selected = _selection(p["selected_task_ids"])
    tasks = p["selected_tasks"]
    gate.require(isinstance(tasks, list) and len(tasks) == len(selected), "handoff task roster differs")
    all_active = set()
    for row in tasks:
        gate.fields(row, ("task_id", "kind", "subject", "source_context_sha256", "role_proposed",
                          "active_note_sha256", "active_note_count", "active_disagreement_count",
                          "active_followup_count", "independent_review_required"))
        gate._digest(row["task_id"])
        gate.require(row["kind"] in notes.TASK_KINDS and isinstance(row["subject"], dict),
                     "invalid selected task kind or subject")
        if row["source_context_sha256"] is not None:
            gate._digest(row["source_context_sha256"])
        notes._text(row["role_proposed"], 512)
        same(row["independent_review_required"], True, "selected task review requirement differs")
        active = row["active_note_sha256"]
        gate.require(isinstance(active, list) and len(active) <= count, "invalid selected active note roster")
        for digest in active:
            gate._digest(digest)
            gate.require(digest not in all_active, "duplicate selected active note")
            all_active.add(digest)
        same(row["active_note_count"], len(active), "selected active note count differs")
        for key in ("active_disagreement_count", "active_followup_count"):
            gate.require(type(row[key]) is int and 0 <= row[key] <= len(active),
                         "selected note subtype count differs")
        gate.require(row["active_disagreement_count"] + row["active_followup_count"] <= len(active),
                     "selected note subtype counts exceed active notes")
    gate.require(len(all_active) <= count, "selected note roster exceeds journal count")
    same([row["task_id"] for row in tasks], selected, "handoff task selection differs")
    same(p["selected_task_count"], len(selected), "handoff task count differs")
    gate.require(type(p["unselected_task_count"]) is int and
                 0 <= p["unselected_task_count"] <= notes.MAX_TASKS - len(selected),
                 "invalid unselected task count")
    same(p["limitations"], list(LIMITATIONS), "handoff limitations differ")
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in FLAGS), "handoff claims unestablished authority")
    return p, reviewer


def _observations(value, handoff):
    gate.require(isinstance(value, list) and 1 <= len(value) <= MAX_RESPONSES,
                 "bounded response observation roster required")
    tasks = _index(handoff["selected_tasks"], "task_id")
    normalized, seen = [], set()
    for row in value:
        gate.fields(row, ("task_id", "action", "note", "evidence_references",
                          "responds_to_event_sha256"))
        task = gate._digest(row["task_id"])
        gate.require(task in tasks, "response refers to unselected task")
        # Withdrawal is deliberately not delegated through a handoff:
        # it requires the original note chain and matching original label.
        action = row["action"]
        gate.require(action in ("observation", "followup_requested", "disagreement"),
                     "unsupported response action")
        text = notes._text(row["note"], notes.MAX_NOTE_BYTES, multiline=True)
        evidence = notes._evidence(row["evidence_references"])
        prior = row["responds_to_event_sha256"]
        if prior is not None:
            gate._digest(prior)
            gate.require(prior in tasks[task]["active_note_sha256"],
                         "response refers to unavailable or cross-task note")
        gate.require(action != "disagreement" or prior is not None,
                     "disagreement requires an active prior note")
        result = {"task_id": task, "action": action, "note": text,
                  "evidence_references": evidence, "responds_to_event_sha256": prior}
        ident = gate.digest(result)
        gate.require(ident not in seen, "duplicate response observation")
        seen.add(ident)
        normalized.append(result)
    return normalized


def seal_response(handoff, handoff_pin, reviewer, observations, *, authorized=False):
    """Prepare a private response from self-declared observations only."""
    gate.require(authorized is True, "explicit private response authorization required")
    p, expected = _handoff(handoff, handoff_pin)
    same(notes._reviewer(reviewer), expected, "response reviewer label differs")
    rows = _observations(observations, p)
    result = gate.seal(RESPONSE, {
        "handoff_sha256": handoff_pin,
        "journal_sha256": p["journal_sha256"],
        "plan_sha256": p["plan_sha256"],
        "reviewer_label": reviewer,
        "observations": rows,
        "observation_count": len(rows),
        "private_custody_required": True,
        "response_author_authenticated": False,
        "proposal_accepted": False,
    })
    gate.require(len(gate.canonical(result)) <= MAX_RESPONSE_BYTES, "response exceeds budget")
    return result


def _response(value, pin, handoff, handoff_pin):
    p = gate.open_envelope(value, RESPONSE, pin)
    same(value, seal_response(handoff, handoff_pin, p["reviewer_label"], p["observations"],
                              authorized=True), "response does not reproduce")
    return p


def propose_import(handoff, handoff_pin, response, response_pin, journal, journal_pin,
                   note_inputs, *, authorized=False):
    """Make proposed events only when the exact original journal still matches.

    A concurrently appended note invalidates the response's import base.
    Reissue a new handoff and obtain a new independently retained response;
    never silently rebase returned observations onto a different journal.
    """
    gate.require(authorized is True, "explicit private import authorization required")
    p, _ = _handoff(handoff, handoff_pin)
    same(p["journal_sha256"], gate._digest(journal_pin), "journal advanced or differs from handoff")
    j = _note_header(journal, journal_pin)
    same(j["plan_sha256"], p["plan_sha256"], "journal plan differs")
    same(j["native_provider_review_sha256"], p["native_provider_review_sha256"], "journal review differs")
    same(j["event_count"], p["journal_event_count"], "journal event count changed")
    same(j["last_event_sha256"], p["journal_head_sha256"], "journal head changed")
    q = _response(response, response_pin, handoff, handoff_pin)
    same(q["journal_sha256"], journal_pin, "response journal differs")
    gate.require(j["event_count"] + q["observation_count"] <= notes.MAX_EVENTS,
                 "proposed events exceed journal budget")
    # Validate selection and response against independently replayed
    # native evidence and the complete original journal.
    verify(handoff, handoff_pin, journal, journal_pin, p["selected_task_ids"],
           p["intended_reviewer_label"], note_inputs, authorized=True)
    events = []
    previous = j["last_event_sha256"]
    for index, row in enumerate(q["observations"], j["event_count"] + 1):
        event = notes.make_note(p["plan_sha256"], row["task_id"], index, previous,
                                q["reviewer_label"], row["action"], row["note"],
                                row["evidence_references"],
                                responds_to=row["responds_to_event_sha256"])
        events.append(event)
        previous = event["sha256"]
    # Reuse the canonical chain verifier for the prospective full journal.
    plan, plan_pin, review, review_pin, old_events, old_pins, _ = note_inputs
    proposed_pins = [event["sha256"] for event in events]
    notes._events(plan, plan_pin, [*old_events, *events], [*old_pins, *proposed_pins])
    result = gate.seal(IMPORT, {
        "handoff_sha256": handoff_pin,
        "response_sha256": response_pin,
        "journal_sha256": journal_pin,
        "plan_sha256": p["plan_sha256"],
        "identity": p["identity"],
        "expected_prior_event_count": j["event_count"],
        "expected_prior_head_sha256": j["last_event_sha256"],
        "expected_prior_event_sha256": j["event_sha256"],
        "proposed_event_count": len(events),
        "proposed_event_sha256": proposed_pins,
        "proposed_events": events,
        "proposed_head_sha256": previous,
        "operator_must_review_before_append": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "proposed import exceeds budget")
    return result


def verify_import(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private import authorization required")
    gate.open_envelope(value, IMPORT, pin)
    result = propose_import(*inputs, authorized=True)
    same(result, value, "proposed note import does not reproduce")
    return result


def _inputs(a):
    plan = gate.read_json(a.plan)
    value = gate.read_json(a.review)
    notes._plan(plan, a.plan_sha256, value, a.review_sha256)
    pins = gate.read_json(a.event_pins)
    events = notes._read_events(a.events, pins)
    return (plan, a.plan_sha256, value, a.review_sha256, events, pins, notes._native_inputs(a))


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    response = sub.add_parser("seal-response")
    for key in ("handoff", "handoff-sha256", "reviewer-label", "observations", "output"):
        response.add_argument("--" + key, required=True)
    for action in ("capture", "verify", "propose-import", "verify-import"):
        command = sub.add_parser(action)
        for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256",
                    "journal", "journal-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action in ("capture", "verify"):
            command.add_argument("--selected-task-ids", required=True)
            command.add_argument("--reviewer-label", required=True)
        else:
            for key in ("handoff", "handoff-sha256", "response", "response-sha256"):
                command.add_argument("--" + key, required=True)
        if action in ("verify", "verify-import"):
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    for command in sub.choices.values():
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "seal-response":
            out = bundle._target(a.output)
            result = seal_response(gate.read_json(a.handoff), a.handoff_sha256, a.reviewer_label,
                                   gate.read_json(a.observations), authorized=a.confirm_private_custody)
        else:
            out = bundle._target(a.output, a.repository, a.events)
            journal = gate.read_json(a.journal)
            _note_header(journal, a.journal_sha256)
            inputs = _inputs(a)
            if a.action in ("capture", "verify"):
                args = (journal, a.journal_sha256, gate.read_json(a.selected_task_ids),
                        a.reviewer_label, inputs)
                result = (capture(*args, authorized=a.confirm_private_custody)
                          if a.action == "capture" else
                          verify(gate.read_json(a.report), a.report_sha256, *args,
                                 authorized=a.confirm_private_custody))
            else:
                args = (gate.read_json(a.handoff), a.handoff_sha256,
                        gate.read_json(a.response), a.response_sha256, journal, a.journal_sha256, inputs)
                result = (propose_import(*args, authorized=a.confirm_private_custody)
                          if a.action == "propose-import" else
                          verify_import(gate.read_json(a.report), a.report_sha256, *args,
                                        authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private review handoff unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
