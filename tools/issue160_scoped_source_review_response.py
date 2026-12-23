"""Propose append-only reviewer notes bound to scoped source inspection evidence.

An explicit operator response selects inspected reference IDs, an existing
journal task and a self-declared observation, follow-up or disagreement.
No source text is automatically copied into a note. The original journal
is never changed, and the proposed suffix must be independently reviewed
and retained before it can become the next journal.
"""
from __future__ import annotations

import sys

from . import issue160_integration_gate as gate
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_notes as notes
from . import issue160_scoped_source_inspection as inspect

RESPONSE = "issue160-scoped-source-inspection-response/1"
PROPOSAL = "issue160-scoped-source-inspection-note-proposal/1"
MAX_RESPONSES = 32
MAX_RESPONSE_BYTES = 512 * 1024
ACTIONS = ("observation", "followup_requested", "disagreement")
FLAGS = tuple(sorted(set(notes.FLAGS) | set(inspect.FLAGS) | {
    "original_journal_modified",
    "proposal_promoted",
    "reviewer_response_independently_authenticated",
}))
LIMITATIONS = (
    "Responses are explicit self-declared reviewer observations, not automated judgments.",
    "All selected references in a response must belong to the same existing journal task.",
    "The source inspection and per-reference digests are retained as source-observation references.",
    "Other evidence references remain self-declared; identity and independence are not established.",
    "The output proposes a new append-only event suffix without modifying the original journal.",
    "A later journal or different source inspection requires a fresh response; no automatic rebase.",
    "No review task, requirement, dependency supersession, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(report, pin):
    p = gate.open_envelope(report, inspect.REPORT, pin)
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in inspect.FLAGS), "inspection claims unestablished authority")
    for key in ("inspection_plan_sha256", "reconciliation_sha256", "native_provider_review_sha256",
                "review_journal_sha256", "dependency_audit_sha256", "source_packet_sha256"):
        gate._digest(p[key])
    return p


def _index(p):
    rows = {}
    for row in p["previews"]:
        ident = gate._digest(row["selection_id"])
        gate.require(ident not in rows and row["task_closed"] is False
                     and row["new_review_task_created"] is False, "invalid inspected reference")
        gate._digest(row["journal_task_id"])
        rows[ident] = row
    same(len(rows), p["selected_reference_count"], "inspection selection denominator differs")
    return rows


def _responses(values, index):
    gate.require(isinstance(values, list) and 1 <= len(values) <= MAX_RESPONSES,
                 "bounded explicit reviewer response list required")
    out, seen = [], set()
    for row in values:
        gate.fields(row, ("selected_reference_ids", "journal_task_id", "reviewer_label",
                          "action", "note", "additional_evidence_references", "responds_to_event_sha256"))
        ids = row["selected_reference_ids"]
        gate.require(isinstance(ids, list) and 1 <= len(ids) <= min(inspect.MAX_SELECTED, notes.MAX_EVIDENCE_PER_EVENT - 1),
                     "bounded response source selection required")
        ids = [gate._digest(item) for item in ids]
        gate.require(len(ids) == len(set(ids)) and set(ids) <= set(index), "invalid response source reference")
        task = gate._digest(row["journal_task_id"])
        gate.require(all(index[ident]["journal_task_id"] == task for ident in ids),
                     "source response crosses journal tasks")
        notes._reviewer(row["reviewer_label"])
        notes._text(row["note"], notes.MAX_NOTE_BYTES, multiline=True)
        gate.require(row["action"] in ACTIONS, "unsupported source response action")
        response = row["responds_to_event_sha256"]
        if response is not None:
            gate._digest(response)
        gate.require(row["action"] != "disagreement" or response is not None,
                     "disagreement requires an earlier note reference")
        evidence = notes._evidence(row["additional_evidence_references"])
        gate.require(len(evidence) + len(ids) + 1 <= notes.MAX_EVIDENCE_PER_EVENT,
                     "source response evidence roster exceeds limit")
        normalized = {
            "selected_reference_ids": ids,
            "journal_task_id": task,
            "reviewer_label": row["reviewer_label"],
            "action": row["action"],
            "note": row["note"],
            "additional_evidence_references": evidence,
            "responds_to_event_sha256": response,
        }
        commitment = gate.digest(normalized)
        gate.require(commitment not in seen, "duplicate source reviewer response")
        seen.add(commitment)
        out.append(normalized)
    gate.require(len(gate.canonical(out)) <= MAX_RESPONSE_BYTES, "source response byte budget exceeded")
    return out


def seal_response(report, report_pin, responses, *, authorized=False):
    """Seal explicit reviewer input. This step does not read source text."""
    gate.require(authorized is True, "explicit private source response authorization required")
    p = _header(report, report_pin)
    rows = _responses(responses, _index(p))
    result = gate.seal(RESPONSE, {
        "inspection_sha256": report_pin,
        "inspection_plan_sha256": p["inspection_plan_sha256"],
        "reconciliation_sha256": p["reconciliation_sha256"],
        "native_provider_review_sha256": p["native_provider_review_sha256"],
        "expected_prior_journal_sha256": p["review_journal_sha256"],
        "identity": p["identity"],
        "responses": rows,
        "response_count": len(rows),
        "private_custody_required": True,
        "reviewer_identity_authenticated": False,
        "reviewer_independence_established": False,
    })
    gate.require(len(gate.canonical(result)) <= MAX_RESPONSE_BYTES, "source response byte budget exceeded")
    return result


def _response(value, pin, report, report_pin):
    p = gate.open_envelope(value, RESPONSE, pin)
    expected = seal_response(report, report_pin, p["responses"], authorized=True)
    same(expected, value, "source response does not reproduce")
    return p


def _evidence(report_pin, row, index):
    # The per-reference commitment binds the exact inspected row. The
    # whole inspection receipt remains separately retained for replay.
    generated = [{"kind": "source_observation", "sha256": report_pin}]
    generated.extend({"kind": "source_observation", "sha256": gate.digest(index[ident])}
                     for ident in row["selected_reference_ids"])
    return notes._evidence([*generated, *row["additional_evidence_references"]])


def _preflight(response, response_pin, report, report_pin, inspection_inputs):
    p = _response(response, response_pin, report, report_pin)
    q = _header(report, report_pin)
    plan, plan_pin, value, value_pin, events, event_pins, native = inspection_inputs[4:]
    notes._plan(plan, plan_pin, value, value_pin)
    same(q["native_provider_review_sha256"], value_pin, "inspection native provider pin differs")
    same(q["identity"], plan["payload"]["identity"], "inspection journal identity differs")
    prior = notes._projection(plan, plan_pin, value_pin, events, event_pins)
    same(prior["sha256"], p["expected_prior_journal_sha256"], "source response journal is stale")
    task_index = {row["task_id"]: row for row in prior["payload"]["task_notes"]}
    index = _index(q)
    for row in p["responses"]:
        gate.require(row["journal_task_id"] in task_index, "response review task not present")
        task = task_index[row["journal_task_id"]]
        gate.require(task["kind"] in ("dependency_branch", "dependency_path"),
                     "inspection response task is not a source review task")
        gate.require(task["task_closed"] is False, "response review task is closed")
        if row["responds_to_event_sha256"] is not None:
            gate.require(row["responds_to_event_sha256"] in task["active_note_sha256"],
                         "source response must refer to an active note on the same task")
        _evidence(report_pin, row, index)
    return p, prior, task_index, index


def propose(response, response_pin, report, report_pin, *inspection_inputs, authorized=False):
    gate.require(authorized is True, "explicit private source note proposal authorization required")
    p, prior, tasks, index = _preflight(response, response_pin, report, report_pin, inspection_inputs)
    # Reproduce the full private source inspection before associating
    # its exact digest with any proposed observation.
    checked = inspect.verify(report, report_pin, *inspection_inputs, authorized=True)
    same(checked, report, "source inspection does not reproduce")
    plan, plan_pin, value, value_pin, events, event_pins, native = inspection_inputs[4:]
    previous = event_pins[-1] if event_pins else None
    suffix = []
    for row in p["responses"]:
        sequence = len(events) + len(suffix) + 1
        event = notes.make_note(
            plan_pin, row["journal_task_id"], sequence, previous, row["reviewer_label"],
            row["action"], row["note"], _evidence(report_pin, row, index),
            responds_to=row["responds_to_event_sha256"])
        suffix.append(event)
        previous = event["sha256"]
    suffix_pins = [event["sha256"] for event in suffix]
    all_events, all_pins = [*events, *suffix], [*event_pins, *suffix_pins]
    # The canonical existing projection validates the complete append-only
    # chain, exact action, response and withdrawal semantics.
    current = notes._projection(plan, plan_pin, value_pin, all_events, all_pins)
    result = gate.seal(PROPOSAL, {
        "inspection_sha256": report_pin,
        "response_sha256": response_pin,
        "inspection_plan_sha256": p["inspection_plan_sha256"],
        "reconciliation_sha256": p["reconciliation_sha256"],
        "native_provider_review_sha256": value_pin,
        "plan_sha256": plan_pin,
        "identity": p["identity"],
        "expected_prior_journal_sha256": prior["sha256"],
        "expected_prior_event_sha256": event_pins,
        "preserved_event_count": len(event_pins),
        "proposed_event_count": len(suffix),
        "proposed_event_sha256": suffix_pins,
        "proposed_events": suffix,
        "proposed_head_sha256": all_pins[-1],
        "proposed_journal_sha256": current["sha256"],
        "proposed_journal": current,
        "distinct_source_tasks_referenced": len({row["journal_task_id"] for row in p["responses"]}),
        "private_custody_required": True,
        "operator_must_review_before_promotion": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        "closed_task_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "source note proposal exceeds budget")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source note proposal authorization required")
    gate.open_envelope(report, PROPOSAL, pin)
    result = propose(*inputs, authorized=True)
    same(result, report, "source note proposal does not reproduce")
    return result


def parser():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("seal-response")
    for key in ("inspection", "inspection-sha256", "response-input", "output"):
        init.add_argument("--" + key, required=True)
    init.add_argument("--confirm-private-custody", action="store_true", required=True)
    for action in ("propose", "verify"):
        command = sub.add_parser(action)
        for key in ("inspection", "inspection-sha256", "response", "response-sha256",
                    "inspection-plan", "inspection-plan-sha256", "reconciliation", "reconciliation-sha256",
                    "review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256", "provider-plan",
                    "provider-plan-sha256", "provider-observation", "provider-observation-sha256",
                    "provider-export", "provider-export-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def cli_inputs(a):
    return (gate.read_json(a.response), a.response_sha256, gate.read_json(a.inspection),
            a.inspection_sha256, *inspect.cli_inputs(a))


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "seal-response":
            out = bundle._target(a.output)
            result = seal_response(gate.read_json(a.inspection), a.inspection_sha256,
                                   gate.read_json(a.response_input), authorized=a.confirm_private_custody)
        else:
            out = bundle._target(a.output, a.repository, a.events)
            inputs = cli_inputs(a)
            result = (propose(*inputs, authorized=a.confirm_private_custody) if a.action == "propose" else
                      verify(gate.read_json(a.report), a.report_sha256, *inputs,
                             authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source note proposal unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
