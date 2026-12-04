"""Exact question-level private review adapter for the frozen integration candidate.

The existing canonical manual-note chain validator is reused, not replaced.
No question, proposal, dependency, or requirement is resolved by a note.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import sys

from . import issue160_exact_review_worklist as worklist
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private
from . import issue160_private_review_notes as notes

PLAN = "issue160-exact-question-review-plan/1"
REPORT = "issue160-exact-question-review-observation/1"
EXTENSION = "issue160-exact-question-review-extension/1"
FORM = "issue160-exact-question-review-form/1"
MAX_QUESTIONS = 8192
MAX_SELECTED = 32
FLAGS = tuple(sorted(set(worklist.FLAGS) | set(notes.FLAGS) | {
    "all_review_questions_resolved", "review_response_accuracy_verified",
    "evidence_digests_independently_verified", "question_answers_authenticated",
    "independent_review_completed", "notes_establish_source_equivalence",
    "prior_note_history_deleted",
}))
LIMITATIONS = (
    "Each question is bound to the exact candidate, worklist, proposal reference and declared question text.",
    "Question responses are self-declared notes, not authenticated decisions or clinical evidence.",
    "The canonical manual note event validator enforces independently retained event pins and chain order.",
    "Disagreement and withdrawal preserve prior history; no note resolves a question or closes a reference.",
    "Evidence digests are recorded but are not independently validated by this tool.",
    "The minimized observation excludes private note text and evidence references; retain original events separately.",
    "Do not include patient data, secrets or raw source in notes. Outputs require private custody.",
    "No review, release, scientific, clinical, deployment, or merge approval is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(value, pin):
    p = gate.open_envelope(value, worklist.REPORT, pin)
    gate.require(all(p[k] is False for k in worklist.FLAGS)
                 and p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int
                 and p["closed_requirement_count"] == 0
                 and type(p["closed_dependency_count"]) is int
                 and p["closed_dependency_count"] == 0,
                 "worklist claims unestablished review authority")
    same(gate.digest(p["tasks"]), p["tasks_sha256"], "worklist task roster differs")
    same(len(p["tasks"]), p["path_count"], "worklist path denominator differs")
    return p


def _questions(p, worklist_pin):
    tasks, ids, refs = [], set(), set()
    for row in p["tasks"]:
        gate.require(row["review_role"] in worklist.ROLES
                     and row["priority"] in worklist.PRIORITIES,
                     "unknown worklist role or priority")
        questions = worklist._texts(row["review_questions"])
        evidence = worklist._texts(row["requested_evidence"])
        gate.require(row["review_completed"] is False
                     and row["independent_review_required"] is True,
                     "worklist path claims unestablished review")
        for ref in row["references"]:
            reference = gate._digest(ref["task_id"])
            gate.require(reference not in refs and ref["review_completed"] is False
                         and ref["independent_review_required"] is True
                         and ref["historical_observation_establishes_coverage"] is False,
                         "invalid or already reviewed reference")
            refs.add(reference)
            for i, question in enumerate(questions, 1):
                context = {
                    "worklist_sha256": worklist_pin,
                    "proposal_task_id": reference,
                    "question_ordinal": i,
                    "question": question,
                }
                ident = gate.digest(context)
                gate.require(ident not in ids, "duplicate exact review question")
                ids.add(ident)
                tasks.append({
                    "task_id": ident, **context, "path": row["path"],
                    "dependency_pr": ref["dependency_pr"],
                    "review_role": row["review_role"], "priority": row["priority"],
                    "requested_evidence": evidence,
                    "independent_review_required": True, "question_resolved": False,
                })
                gate.require(len(tasks) <= MAX_QUESTIONS, "question roster exceeds budget")
    same(len(refs), p["reference_count"], "reference question denominator differs")
    gate.require(tasks, "nonempty exact question roster required")
    return tasks


def _freeze(value, pin):
    p = _header(value, pin)
    tasks = _questions(p, pin)
    result = gate.seal(PLAN, {
        "worklist_sha256": pin, "candidate": p["candidate"],
        "candidate_complete_tree_sha256": p["candidate_complete_tree_sha256"],
        "source_dossier_sha256": p["source_dossier_sha256"],
        "historical_log_review_sha256": p["historical_log_review_sha256"],
        "task_count": len(tasks), "reference_count": p["reference_count"],
        "path_count": p["path_count"], "tasks_sha256": gate.digest(tasks),
        "tasks": tasks, "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "question plan exceeds budget")
    return result


def freeze(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private question review required")
    worklist.verify(value, pin, *inputs, authorized=True)
    return _freeze(value, pin)


def _plan(plan, pin, value, value_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(plan, _freeze(value, value_pin), "exact question plan does not reproduce")
    return p


def _project(plan, pin, events, event_pins):
    p = plan["payload"]
    seen, withdrawals, by_task, total = notes._events(plan, pin, events, event_pins)
    rows, reference_rows = [], defaultdict(list)
    for task in p["tasks"]:
        task_id = task["task_id"]
        all_pins = by_task[task_id]
        active = [k for k in all_pins if k not in withdrawals and seen[k]["action"] != "withdrawal"]
        counts = Counter(seen[k]["action"] for k in active)
        row = {
            "task_id": task_id, "proposal_task_id": task["proposal_task_id"],
            "path": task["path"], "dependency_pr": task["dependency_pr"],
            "review_role": task["review_role"], "priority": task["priority"],
            "question_ordinal": task["question_ordinal"],
            "note_sha256": all_pins, "active_note_sha256": active,
            "withdrawn_note_sha256": [k for k in all_pins if k in withdrawals],
            "active_observation_count": counts["observation"],
            "active_followup_count": counts["followup_requested"],
            "active_disagreement_count": counts["disagreement"],
            "note_state": "active_notes" if active else ("history_only" if all_pins else "no_notes"),
            "question_resolved": False, "independent_review_required": True,
        }
        rows.append(row)
        reference_rows[task["proposal_task_id"]].append(row)
    references = []
    for ident, questions in sorted(reference_rows.items()):
        references.append({
            "proposal_task_id": ident, "path": questions[0]["path"],
            "dependency_pr": questions[0]["dependency_pr"], "review_role": questions[0]["review_role"],
            "question_count": len(questions),
            "questions_with_active_notes": sum(bool(r["active_note_sha256"]) for r in questions),
            "questions_with_active_observations": sum(r["active_observation_count"] > 0 for r in questions),
            "questions_with_active_disagreements": sum(r["active_disagreement_count"] > 0 for r in questions),
            "questions_with_active_followups": sum(r["active_followup_count"] > 0 for r in questions),
            "reference_review_completed": False, "independent_review_required": True,
        })
    same(len(references), p["reference_count"], "reference denominator differs")
    value = gate.seal(REPORT, {
        "plan_sha256": pin, "worklist_sha256": p["worklist_sha256"],
        "candidate": p["candidate"], "candidate_complete_tree_sha256": p["candidate_complete_tree_sha256"],
        "event_sha256": list(event_pins), "event_count": len(event_pins),
        "head_event_sha256": event_pins[-1] if event_pins else None,
        "canonical_event_bytes": total,
        "withdrawals": [{"withdrawn_event_sha256": old, "withdrawal_event_sha256": new}
                        for old, new in withdrawals.items()],
        "question_count": len(rows), "reference_count": len(references),
        "questions_with_active_notes": sum(bool(r["active_note_sha256"]) for r in rows),
        "questions_with_active_disagreements": sum(r["active_disagreement_count"] > 0 for r in rows),
        "questions_with_active_followups": sum(r["active_followup_count"] > 0 for r in rows),
        "references_without_active_notes": sum(not r["questions_with_active_notes"] for r in references),
        "question_rows_sha256": gate.digest(rows), "question_rows": rows,
        "reference_rows_sha256": gate.digest(references), "reference_rows": references,
        "closed_question_count": 0, "closed_reference_count": 0,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(value)) <= gate.MAX_DOC_BYTES, "question review exceeds report budget")
    return value


def capture(plan, pin, value, value_pin, events, event_pins, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private question review required")
    _plan(plan, pin, value, value_pin)
    worklist.verify(value, value_pin, *inputs, authorized=True)
    return _project(plan, pin, events, event_pins)


def verify(report, report_pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, report_pin)
    result = capture(*inputs, authorized=authorized)
    same(report, result, "question review observation does not reproduce")
    return result


def extend(prior, prior_pin, plan, pin, value, value_pin,
           events, event_pins, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private question extension required")
    _plan(plan, pin, value, value_pin)
    p = gate.open_envelope(prior, REPORT, prior_pin)
    n = p["event_count"]
    gate.require(type(n) is int and 0 <= n < len(events),
                 "question extension must append events")
    same(event_pins[:n], p["event_sha256"], "question extension changes prior event pins")
    same(prior, _project(plan, pin, events[:n], event_pins[:n]),
         "prior question observation does not reproduce")
    result = capture(plan, pin, value, value_pin, events, event_pins, *inputs, authorized=True)
    extension = gate.seal(EXTENSION, {
        "prior_review_sha256": prior_pin, "current_review_sha256": result["sha256"],
        "plan_sha256": pin, "previous_event_count": n, "current_event_count": len(events),
        "new_event_sha256": list(event_pins[n:]), "current_review": result,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(extension)) <= gate.MAX_DOC_BYTES, "extension exceeds budget")
    return extension


def form(plan, pin, value, value_pin, selected, *inputs, authorized=False):
    """Emit a bounded blank response form for explicit proposal references."""
    gate.require(authorized is True, "explicit private question form required")
    p = _plan(plan, pin, value, value_pin)
    worklist.verify(value, value_pin, *inputs, authorized=True)
    gate.require(isinstance(selected, list) and 1 <= len(selected) <= MAX_SELECTED,
                 "bounded explicit reference selection required")
    ids = [gate._digest(x) for x in selected]
    gate.require(len(set(ids)) == len(ids), "duplicate selected reference")
    known = {r["proposal_task_id"] for r in p["tasks"]}
    gate.require(set(ids) <= known, "unknown selected proposal reference")
    rows = []
    for row in p["tasks"]:
        if row["proposal_task_id"] in ids:
            rows.append({
                **row, "response_template": {
                    "task_id": row["task_id"], "reviewer_label": None,
                    "action": None, "note": None, "evidence_references": [],
                    "responds_to_event_sha256": None,
                },
                "response_recorded": False,
            })
    result = gate.seal(FORM, {
        "plan_sha256": pin, "worklist_sha256": value_pin,
        "selected_reference_ids": ids, "selected_reference_count": len(ids),
        "selected_question_count": len(rows), "questions": rows,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "question form exceeds budget")
    return result


def prepare_event(plan, pin, value, value_pin, events, event_pins, response,
                  *inputs, authorized=False):
    """Validate existing history and prepare exactly one self-declared event."""
    gate.require(authorized is True, "explicit private note preparation required")
    _plan(plan, pin, value, value_pin)
    worklist.verify(value, value_pin, *inputs, authorized=True)
    notes._events(plan, pin, events, event_pins)
    gate.fields(response, ("task_id", "reviewer_label", "action", "note",
                           "evidence_references", "responds_to_event_sha256"))
    gate.require(len(events) < notes.MAX_EVENTS, "note event budget exceeded")
    event = notes.make_note(pin, response["task_id"], len(events) + 1,
                            event_pins[-1] if event_pins else None,
                            response["reviewer_label"], response["action"], response["note"],
                            response["evidence_references"],
                            responds_to=response["responds_to_event_sha256"])
    notes._events(plan, pin, [*events, event], [*event_pins, event["sha256"]])
    return event


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "form", "prepare-event", "capture", "verify", "extend"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("previous-repository", "current-repository", "dossier-plan", "dossier-plan-sha256",
                 "observations", "observations-sha256", "original-spec", "original-spec-sha256",
                 "routing", "routing-sha256", "worklist", "worklist-sha256", "output"):
        parser.add_argument("--" + name, required=True)
    for name in ("plan", "plan-sha256", "events", "event-pins", "response",
                 "selection", "report", "report-sha256"):
        parser.add_argument("--" + name)
    a = parser.parse_args(argv)
    try:
        gate.require(a.confirm_private_custody, "explicit private question review required")
        protected = (a.previous_repository, a.current_repository, a.dossier_plan, a.observations,
                     a.original_spec, a.routing, a.worklist, a.plan, a.events, a.event_pins,
                     a.response, a.selection, a.report)
        out = private._target(a.output, *[x for x in protected if x is not None])
        log_inputs = (gate.read_json(a.observations), a.observations_sha256,
                      gate.read_json(a.original_spec), a.original_spec_sha256)
        inputs = (a.previous_repository, a.current_repository, gate.read_json(a.dossier_plan),
                  a.dossier_plan_sha256, log_inputs, gate.read_json(a.routing), a.routing_sha256)
        value, value_pin = gate.read_json(a.worklist), a.worklist_sha256
        if a.action == "freeze":
            gate.require(all(x is None for x in (a.plan, a.plan_sha256, a.events, a.event_pins,
                         a.response, a.selection, a.report, a.report_sha256)),
                         "freeze does not accept a journal or selection")
            result = freeze(value, value_pin, *inputs, authorized=True)
        else:
            gate.require(a.plan and a.plan_sha256, "retained question plan and pin required")
            plan, pin = gate.read_json(a.plan), a.plan_sha256
            if a.action == "form":
                gate.require(a.selection and all(x is None for x in (a.events, a.event_pins,
                             a.response, a.report, a.report_sha256)), "form requires only explicit selection")
                result = form(plan, pin, value, value_pin, gate.read_json(a.selection), *inputs, authorized=True)
            else:
                gate.require(a.events and a.event_pins and a.selection is None,
                             "exact private event history and pins required")
                events, pins = gate.read_json(a.events), gate.read_json(a.event_pins)
                args = (plan, pin, value, value_pin, events, pins, *inputs)
                if a.action == "prepare-event":
                    gate.require(a.response and a.report is None and a.report_sha256 is None,
                                 "prepare-event requires exactly one response")
                    result = prepare_event(plan, pin, value, value_pin, events, pins,
                                           gate.read_json(a.response), *inputs, authorized=True)
                elif a.action == "capture":
                    gate.require(a.response is None and a.report is None and a.report_sha256 is None,
                                 "capture does not accept response or report")
                    result = capture(*args, authorized=True)
                else:
                    gate.require(a.report and a.report_sha256 and a.response is None,
                                 "retained report and independent pin required")
                    report = gate.read_json(a.report)
                    if a.action == "verify":
                        result = verify(report, a.report_sha256, *args, authorized=True)
                    else:
                        result = extend(report, a.report_sha256, *args, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
    except (ValueError, OSError, KeyError, TypeError):
        print("private exact question review refused", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
