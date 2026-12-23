"""Batch returned review handoffs against one independently pinned journal.

Several authorized reviewers can return observations for the same frozen
journal. This adapter validates each returned handoff independently against
that journal and proposes a single explicit ordered suffix. It does not
write to the journal. Ordering is an operator choice, not chronology.
Reviewer labels are not identities. No task or requirement can be closed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_handoff as handoff
from . import issue160_private_review_notes as notes

PLAN = "issue160-review-batch-plan/1"
REPORT = "issue160-review-batch-proposed-import/1"
MAX_RESPONSES = 32
MAX_OBSERVATIONS = 1000
MAX_INPUT_BYTES = 32 * 1024 * 1024
FLAGS = tuple(sorted(set(handoff.FLAGS) | {
    "reviewer_independence_established",
    "response_order_authenticated",
    "automatic_rebase_performed",
    "reviewer_disagreement_resolved",
    "responses_accepted",
}))
LIMITATIONS = (
    "All handoffs and responses belong to one exact retained journal.",
    "Response order is operator declared and does not establish chronology.",
    "Distinct self-declared labels do not establish reviewer independence or identity.",
    "Shared tasks and conflicting observations are retained, not reconciled as votes.",
    "The result is a proposed suffix; no journal mutation or approval is performed.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _records(rows):
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_RESPONSES,
                 "bounded ordered response roster required")
    result, handoffs, responses = [], set(), set()
    for row in rows:
        gate.fields(row, ("handoff_sha256", "response_sha256"))
        hp, rp = gate._digest(row["handoff_sha256"]), gate._digest(row["response_sha256"])
        gate.require(hp not in handoffs and rp not in responses, "duplicate handoff or response pin")
        handoffs.add(hp)
        responses.add(rp)
        result.append(dict(row))
    return result


def freeze(journal, journal_pin, rows, *, authorized=False):
    gate.require(authorized is True, "explicit private batch authorization required")
    p = handoff._note_header(journal, journal_pin)
    return gate.seal(PLAN, {
        "journal_sha256": journal_pin,
        "plan_sha256": p["plan_sha256"],
        "identity": p["identity"],
        "expected_event_count": p["event_count"],
        "expected_head_sha256": p["last_event_sha256"],
        "ordered_response_roster": _records(rows),
        "private_custody_required": True,
    })


def _plan(plan, pin, journal, journal_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(plan, freeze(journal, journal_pin, p["ordered_response_roster"], authorized=True),
         "batch plan differs from retained journal or response roster")
    return p


def _preflight(plan, plan_pin, journal, journal_pin, pairs):
    p = _plan(plan, plan_pin, journal, journal_pin)
    j = handoff._note_header(journal, journal_pin)
    rows = p["ordered_response_roster"]
    gate.require(isinstance(pairs, list) and len(pairs) == len(rows),
                 "exact response pair roster required")
    observations, size, validated = 0, 0, []
    for row, pair in zip(rows, pairs):
        gate.require(isinstance(pair, (list, tuple)) and len(pair) == 2,
                     "exact handoff/response pair required")
        h, response = pair
        size += len(gate.canonical(h)) + len(gate.canonical(response))
        gate.require(size <= MAX_INPUT_BYTES, "batch input budget exceeded")
        hp, rp = row["handoff_sha256"], row["response_sha256"]
        q, label = handoff._handoff(h, hp)
        same(q["journal_sha256"], journal_pin, "handoff refers to another journal")
        same(q["plan_sha256"], j["plan_sha256"], "handoff refers to another review plan")
        same(q["identity"], j["identity"], "handoff candidate identity differs")
        same(q["journal_event_count"], j["event_count"], "handoff journal count differs")
        same(q["journal_head_sha256"], j["last_event_sha256"], "handoff journal head differs")
        # Projection is cheap and deterministic. The underlying journal is
        # replayed once after every pair has been preflighted successfully.
        expected = handoff._project(journal, journal_pin, q["selected_task_ids"], label)
        same(h, expected, "batch handoff does not reproduce")
        response_payload = handoff._response(response, rp, h, hp)
        observations += response_payload["observation_count"]
        gate.require(observations <= MAX_OBSERVATIONS
                     and j["event_count"] + observations <= notes.MAX_EVENTS,
                     "batch observation or journal budget exceeded")
        validated.append((row, q, response_payload))
    return p, j, validated


def capture(plan, plan_pin, journal, journal_pin, pairs, note_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private batch authorization required")
    p, j, validated = _preflight(plan, plan_pin, journal, journal_pin, pairs)
    notes.verify(journal, journal_pin, *note_inputs, authorized=True)
    # Construct one suffix only after the actual retained native review
    # and complete journal reproduce. Every response refers to the old
    # journal, not to another response's unaccepted proposed event.
    previous = j["last_event_sha256"]
    sequence = j["event_count"]
    proposed, summaries, subjects = [], [], {}
    for row, q, response in validated:
        start = sequence + 1
        event_pins = []
        for observation in response["observations"]:
            sequence += 1
            event = notes.make_note(
                j["plan_sha256"], observation["task_id"], sequence, previous,
                response["reviewer_label"], observation["action"], observation["note"],
                observation["evidence_references"],
                responds_to=observation["responds_to_event_sha256"])
            proposed.append(event)
            previous = event["sha256"]
            event_pins.append(previous)
            key = observation["task_id"]
            entry = subjects.setdefault(key, {"reviewer_labels": set(), "response_sha256": set(),
                                             "proposed_event_sha256": [], "disagreement_count": 0})
            entry["reviewer_labels"].add(response["reviewer_label"])
            entry["response_sha256"].add(row["response_sha256"])
            entry["proposed_event_sha256"].append(previous)
            entry["disagreement_count"] += observation["action"] == "disagreement"
        summaries.append({
            **row,
            "reviewer_label": response["reviewer_label"],
            "selected_task_ids": q["selected_task_ids"],
            "first_proposed_sequence": start,
            "last_proposed_sequence": sequence,
            "proposed_event_sha256": event_pins,
        })
    # Detect accidental duplicate submissions even across distinct
    # handoffs. The same content from different declared labels remains
    # distinct; no independence or agreement claim is made.
    seen = set()
    for event in proposed:
        value = event["payload"]
        key = gate.digest({field: value[field] for field in (
            "task_id", "reviewer_label", "action", "note", "evidence_references",
            "responds_to_event_sha256")})
        gate.require(key not in seen, "duplicate proposed observation across responses")
        seen.add(key)
    plan_doc, pp, _, _, events, pins, _ = note_inputs
    proposed_pins = [event["sha256"] for event in proposed]
    notes._events(plan_doc, pp, [*events, *proposed], [*pins, *proposed_pins])
    task_rows = [{
        "task_id": ident,
        "self_declared_reviewer_labels": sorted(subject["reviewer_labels"]),
        "response_sha256": sorted(subject["response_sha256"]),
        "proposed_event_sha256": subject["proposed_event_sha256"],
        "proposed_disagreement_count": subject["disagreement_count"],
        "more_than_one_response": len(subject["response_sha256"]) > 1,
        "independent_review_required": True,
    } for ident, subject in sorted(subjects.items())]
    value = gate.seal(REPORT, {
        "batch_plan_sha256": plan_pin,
        "journal_sha256": journal_pin,
        "plan_sha256": j["plan_sha256"],
        "identity": j["identity"],
        "expected_prior_event_count": j["event_count"],
        "expected_prior_head_sha256": j["last_event_sha256"],
        "expected_prior_event_sha256": j["event_sha256"],
        "response_count": len(summaries),
        "ordered_response_summaries": summaries,
        "proposed_event_count": len(proposed),
        "proposed_event_sha256": proposed_pins,
        "proposed_events": proposed,
        "proposed_head_sha256": previous,
        "affected_tasks": task_rows,
        "affected_task_count": len(task_rows),
        "shared_task_count": sum(row["more_than_one_response"] for row in task_rows),
        "operator_must_review_before_append": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(value)) <= gate.MAX_DOC_BYTES, "batch proposal exceeds budget")
    return value


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private batch authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "batch import proposal does not reproduce")
    return result


def _pairs(directory, plan, plan_pin, journal, journal_pin):
    p = _plan(plan, plan_pin, journal, journal_pin)
    root = Path(directory)
    names = [(("handoff-%03d.json" % index), ("response-%03d.json" % index))
             for index in range(1, len(p["ordered_response_roster"]) + 1)]
    expected = {name for pair in names for name in pair}
    entries, before = bundle._capture_directory(root, expected, label="response")
    limits = {name: handoff.MAX_HANDOFF_BYTES if name.startswith("handoff-")
              else handoff.MAX_RESPONSE_BYTES for name in expected}
    gate._preflight_directory_bytes(before, limits, MAX_INPUT_BYTES)
    # The cumulative budget must constrain actual bytes read, not only
    # earlier size observations. Reject growth and roster changes on replay.
    total = 0
    pairs = []
    for h, r in names:
        pair = []
        for name, limit in ((h, handoff.MAX_HANDOFF_BYTES), (r, handoff.MAX_RESPONSE_BYTES)):
            raw = bundle._read_regular(entries[name], min(limit, MAX_INPUT_BYTES - total))
            total += len(raw)
            gate.require(total <= MAX_INPUT_BYTES, "batch input budget exceeded")
            pair.append(bundle._json(raw))
        pairs.append(tuple(pair))
    bundle._confirm_directory(root, expected, before, label="response")
    return pairs


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("freeze")
    for key in ("journal", "journal-sha256", "response-roster", "output"):
        init.add_argument("--" + key, required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256",
                    "journal", "journal-sha256", "batch-plan", "batch-plan-sha256",
                    "responses", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    for command in sub.choices.values():
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        journal = gate.read_json(a.journal)
        if a.action == "freeze":
            out = bundle._target(a.output)
            result = freeze(journal, a.journal_sha256, gate.read_json(a.response_roster),
                            authorized=a.confirm_private_custody)
        else:
            out = bundle._target(a.output, a.repository, a.events, a.responses)
            plan = gate.read_json(a.batch_plan)
            pairs = _pairs(a.responses, plan, a.batch_plan_sha256, journal, a.journal_sha256)
            inputs = (plan, a.batch_plan_sha256, journal, a.journal_sha256,
                      pairs, handoff._inputs(a))
            result = (capture(*inputs, authorized=a.confirm_private_custody)
                      if a.action == "capture" else
                      verify(gate.read_json(a.report), a.report_sha256, *inputs,
                             authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private review batch unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
