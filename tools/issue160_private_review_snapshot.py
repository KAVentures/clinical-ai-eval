"""Prepare an independently verifiable replacement journal for operator review.

No input journal is changed. The new journal is written only to a caller-
specified, previously nonexistent directory after the canonical note
extension verifier accepts its entire prefix and proposed suffix. This
tool never changes a current-journal pointer or authorizes acceptance.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_batch as batch
from . import issue160_private_review_handoff as handoff
from . import issue160_private_review_notes as notes
from . import issue160_scoped_source_review_response as source_response

SCHEMA = "issue160-review-journal-proposed-snapshot/1"
FLAGS = tuple(sorted(set(batch.FLAGS) | {
    "current_journal_replaced",
    "journal_promoted",
    "operator_acceptance_recorded",
    "review_completion_established",
}))
LIMITATIONS = (
    "This is a candidate journal snapshot, not an accepted or current journal.",
    "Every original event and pin must be retained exactly in its original order.",
    "Only separately verified handoff or batch proposals may supply the suffix.",
    "The generated directory contains private note bodies and requires private custody.",
    "No review task is resolved and no deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _proposal(proposal, pin, schema, journal, journal_pin):
    gate.require(schema in (handoff.IMPORT, batch.REPORT, source_response.PROPOSAL), "unsupported proposed import schema")
    p = gate.open_envelope(proposal, schema, pin)
    j = handoff._note_header(journal, journal_pin)
    source = schema == source_response.PROPOSAL
    same(p["expected_prior_journal_sha256"] if source else p["journal_sha256"],
         journal_pin, "proposal refers to another journal")
    same(p["plan_sha256"], j["plan_sha256"], "proposal refers to another note plan")
    same(p["identity"], j["identity"], "proposal candidate identity differs")
    same(p["preserved_event_count"] if source else p["expected_prior_event_count"],
         j["event_count"], "proposal prior count differs")
    prior_head = (p["expected_prior_event_sha256"][-1] if p["expected_prior_event_sha256"] else None) if source else p["expected_prior_head_sha256"]
    same(prior_head, j["last_event_sha256"], "proposal prior head differs")
    same(p["expected_prior_event_sha256"], j["event_sha256"], "proposal prior pins differ")
    gate.require(p["operator_must_review_before_promotion" if source else "operator_must_review_before_append"] is True
                 and p["private_custody_required"] is True
                 and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int
                 and p["closed_requirement_count"] == 0,
                 "proposal claims acceptance or review authority")
    flags = source_response.FLAGS if source else handoff.FLAGS if schema == handoff.IMPORT else batch.FLAGS
    gate.require(all(p[key] is False for key in flags), "proposal claims unestablished authority")
    events, pins = p["proposed_events"], p["proposed_event_sha256"]
    gate.require(isinstance(events, list) and isinstance(pins, list)
                 and 1 <= len(events) == len(pins) <= batch.MAX_OBSERVATIONS,
                 "invalid proposed event roster")
    same(len(events), p["proposed_event_count"], "proposal suffix count differs")
    for event, event_pin in zip(events, pins):
        gate.open_envelope(event, notes.EVENT, event_pin)
    same(pins[-1], p["proposed_head_sha256"], "proposal suffix head differs")
    return p


def _project(proposal, pin, schema, journal, journal_pin, note_inputs):
    """Internal helper: caller must replay the specific proposal verifier."""
    p = _proposal(proposal, pin, schema, journal, journal_pin)
    plan, plan_pin, value, value_pin, old, old_pins, native = note_inputs
    same(old_pins, p["expected_prior_event_sha256"], "retained event prefix differs")
    events = [*old, *p["proposed_events"]]
    pins = [*old_pins, *p["proposed_event_sha256"]]
    extension = notes.extend(journal, journal_pin, plan, plan_pin, value, value_pin,
                             events, pins, native, authorized=True)
    current = extension["payload"]["current_notes"]
    same(current["payload"]["event_sha256"], pins, "extended journal pin roster differs")
    same(current["payload"]["last_event_sha256"], p["proposed_head_sha256"],
         "extended journal head differs")
    if schema == source_response.PROPOSAL:
        same(current["sha256"], p["proposed_journal_sha256"], "proposed source journal pin differs")
        same(current, p["proposed_journal"], "proposed source journal differs")
    result = gate.seal(SCHEMA, {
        "proposal_schema": schema,
        "proposal_sha256": pin,
        "prior_journal_sha256": journal_pin,
        "plan_sha256": plan_pin,
        "identity": p["identity"],
        "preserved_event_count": len(old),
        "appended_event_count": len(p["proposed_events"]),
        "event_sha256": pins,
        "event_count": len(pins),
        "candidate_head_sha256": pins[-1],
        "candidate_journal_sha256": current["sha256"],
        "candidate_journal": current,
        "canonical_extension_sha256": extension["sha256"],
        "private_custody_required": True,
        "operator_must_review_before_promotion": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": [line if line != LIMITATIONS[2] else
                        "Only separately verified scoped source inspection proposals may supply this suffix."
                        for line in LIMITATIONS] if schema == source_response.PROPOSAL else list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "snapshot receipt exceeds budget")
    return result, events


def from_handoff(proposal, pin, h, hpin, response, rpin, journal, journal_pin,
                 note_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private snapshot authorization required")
    _proposal(proposal, pin, handoff.IMPORT, journal, journal_pin)
    handoff.verify_import(proposal, pin, h, hpin, response, rpin, journal, journal_pin,
                          note_inputs, authorized=True)
    return _project(proposal, pin, handoff.IMPORT, journal, journal_pin, note_inputs)


def from_batch(proposal, pin, plan, plan_pin, journal, journal_pin, pairs,
               note_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private snapshot authorization required")
    _proposal(proposal, pin, batch.REPORT, journal, journal_pin)
    batch.verify(proposal, pin, plan, plan_pin, journal, journal_pin, pairs,
                 note_inputs, authorized=True)
    return _project(proposal, pin, batch.REPORT, journal, journal_pin, note_inputs)


def from_source_inspection(proposal, pin, response, response_pin, inspection, inspection_pin,
                           journal, journal_pin, inspection_inputs, *, authorized=False):
    """Reuse the canonical candidate journal snapshot path for source responses."""
    gate.require(authorized is True, "explicit private snapshot authorization required")
    _proposal(proposal, pin, source_response.PROPOSAL, journal, journal_pin)
    source_response.verify(proposal, pin, response, response_pin, inspection, inspection_pin,
                           *inspection_inputs, authorized=True)
    return _project(proposal, pin, source_response.PROPOSAL, journal, journal_pin, inspection_inputs[4:])


def _new_directory(path, *protected):
    target = Path(path)
    gate.require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
                 "new snapshot directory required")
    resolved = target.resolve()
    for root in protected:
        original = Path(root).resolve(strict=True)
        gate.require(resolved != original and original not in resolved.parents,
                     "snapshot directory must be outside protected roots")
    return target


def write_candidate(directory, receipt, events, *protected, authorized=False):
    """Write exclusive, private files; never overwrite existing journal files.

    A directory is not a commit marker. If writing fails, remove only files
    created by this invocation and attempt to remove the new empty directory.
    The separate receipt is published only after verifying the entire output.
    Use an access-controlled parent and trusted local filesystem.
    """
    gate.require(authorized is True, "explicit private snapshot authorization required")
    p = gate.open_envelope(receipt, SCHEMA, receipt["sha256"])
    gate.require(p["private_custody_required"] is True and p["operator_must_review_before_promotion"] is True
                 and all(p[key] is False for key in FLAGS), "snapshot receipt claims unestablished authority")
    pins = p["event_sha256"]
    gate.require(isinstance(events, list) and len(events) == len(pins) == p["event_count"],
                 "snapshot event roster differs")
    total = 0
    for event, pin in zip(events, pins):
        gate.open_envelope(event, notes.EVENT, pin)
        size = len(gate.canonical(event)) + 1
        total += size
        gate.require(size <= notes.MAX_EVENT_BYTES and total <= notes.MAX_EVENT_TOTAL_BYTES,
                     "snapshot event size limit exceeded")
    target = _new_directory(directory, *protected)
    target.mkdir(mode=0o700)
    created = []
    try:
        for index, event in enumerate(events, 1):
            path = target / ("note-%05d.json" % index)
            gate.write_json(path, event)
            created.append(path)
        retained = notes._read_events(target, pins)
        same(retained, events, "written candidate events differ")
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            target.rmdir()
        except OSError:
            pass
        raise
    return target


def verify_candidate(receipt, pin, directory, computed, *, authorized=False):
    gate.require(authorized is True, "explicit private snapshot authorization required")
    p = gate.open_envelope(receipt, SCHEMA, pin)
    expected, events = computed
    same(receipt, expected, "snapshot receipt does not reproduce")
    retained = notes._read_events(directory, p["event_sha256"])
    same(retained, events, "snapshot directory differs from proposed journal")
    return receipt


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("prepare-handoff", "prepare-batch", "verify-handoff", "verify-batch",
                   "prepare-source", "verify-source"):
        command = sub.add_parser(action)
        for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256",
                    "journal", "journal-sha256", "proposal", "proposal-sha256",
                    "candidate-directory", "output"):
            command.add_argument("--" + key, required=True)
        if action.endswith("handoff"):
            for key in ("handoff", "handoff-sha256", "response", "response-sha256"):
                command.add_argument("--" + key, required=True)
        elif action.endswith("source"):
            for key in ("inspection", "inspection-sha256", "inspection-plan", "inspection-plan-sha256",
                        "reconciliation", "reconciliation-sha256", "response", "response-sha256"):
                command.add_argument("--" + key, required=True)
        else:
            for key in ("batch-plan", "batch-plan-sha256", "responses"):
                command.add_argument("--" + key, required=True)
        if action.startswith("verify"):
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        roots = [a.repository, a.events]
        if a.action.endswith("batch"):
            roots.append(a.responses)
        target = bundle._target(a.output, *roots)
        candidate = Path(a.candidate_directory)
        # Keep the receipt outside the exact event directory, including
        # when the directory does not yet exist.
        resolved_candidate = candidate.resolve()
        resolved_target = target.resolve()
        gate.require(resolved_candidate != resolved_target and resolved_candidate not in resolved_target.parents,
                     "receipt must be outside candidate event directory")
        if a.action.startswith("prepare"):
            _new_directory(candidate, *roots)
        journal = gate.read_json(a.journal)
        proposal = gate.read_json(a.proposal)
        inputs = handoff._inputs(a)
        if a.action.endswith("handoff"):
            computed = from_handoff(proposal, a.proposal_sha256,
                                    gate.read_json(a.handoff), a.handoff_sha256,
                                    gate.read_json(a.response), a.response_sha256,
                                    journal, a.journal_sha256, inputs,
                                    authorized=a.confirm_private_custody)
        elif a.action.endswith("source"):
            from . import issue160_scoped_source_inspection as source_inspection
            computed = from_source_inspection(proposal, a.proposal_sha256,
                                              gate.read_json(a.response), a.response_sha256,
                                              gate.read_json(a.inspection), a.inspection_sha256,
                                              journal, a.journal_sha256, source_inspection.cli_inputs(a),
                                              authorized=a.confirm_private_custody)
        else:
            plan = gate.read_json(a.batch_plan)
            pairs = batch._pairs(a.responses, plan, a.batch_plan_sha256, journal, a.journal_sha256)
            computed = from_batch(proposal, a.proposal_sha256, plan, a.batch_plan_sha256,
                                  journal, a.journal_sha256, pairs, inputs,
                                  authorized=a.confirm_private_custody)
        receipt, events = computed
        if a.action.startswith("prepare"):
            write_candidate(candidate, receipt, events, *roots, authorized=a.confirm_private_custody)
        else:
            receipt = verify_candidate(gate.read_json(a.report), a.report_sha256,
                                       candidate, computed, authorized=a.confirm_private_custody)
        gate.write_json(target, receipt)
        print(receipt["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private proposed journal snapshot unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
