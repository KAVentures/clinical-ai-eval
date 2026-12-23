"""Navigate changed review tasks across two independently replayed journals.

The journal is bound to an exact candidate and provider observation.
This comparison does not migrate notes or decide that evidence is valid
for a new candidate. It matches narrowly defined subject keys for human
navigation only. Both native reviews and both complete note chains must
reproduce before a report is emitted.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from . import issue160_candidate_continuity as continuity
from . import issue160_ci_evidence as ci
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_handoff as handoff
from . import issue160_private_review_notes as notes

SCHEMA = "issue160-review-journal-transition/1"
MAX_TRANSITIONS = notes.MAX_TASKS * 2
STATES = ("new_subject", "no_longer_observed", "same_subject_changed_context",
          "same_subject_same_retained_context")
FLAGS = tuple(sorted(set(notes.FLAGS) | {
    "historical_notes_carried_forward",
    "historical_review_valid_for_current_candidate",
    "semantic_equivalence_established",
    "previous_blocker_resolved",
    "chronology_authenticated",
    "requirements_closed",
}))
LIMITATIONS = (
    "Matching subject keys identify possible navigation links, not equivalent review tasks.",
    "Exact context equality does not establish semantic equivalence or applicability to a new candidate.",
    "A missing subject is no longer observed in the supplied roster, not independently resolved.",
    "Historical note commitments remain historical and are never copied into the current journal.",
    "Review counts describe note recording, not scientific maturity or clinical readiness.",
    "Both supplied journals and underlying native provider reviews must reproduce.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _identity(old, new):
    a = ci._identity_fields(old["identity"])
    b = ci._identity_fields(new["identity"])
    for key in ("repository_id", "pr_number"):
        same(a[key], b[key], "journals belong to different PRs")
    same(a["repository"].casefold(), b["repository"].casefold(),
         "journals belong to different repositories")
    if a["run_id"] == b["run_id"]:
        for key in ("head_sha", "base_sha", "checkout_sha", "checkout_tree_sha"):
            same(a[key], b[key], "one workflow run cannot change checkout identity")
        gate.require(b["run_attempt"] >= a["run_attempt"], "attempt sequence is reversed")
    return a, b


def _subject(row):
    """Match only the stable descriptive key; retain exact IDs separately."""
    kind = row["kind"]
    subject = row["subject"]
    if kind == "dependency_branch":
        gate.fields(subject, ("dependency_pr", "source_task_id", "head_commit", "fork_commit"))
        key = {"dependency_pr": notes.audit._number(subject["dependency_pr"])}
    elif kind == "dependency_path":
        gate.fields(subject, ("dependency_pr", "path", "source_task_id", "parent_source_task_id"))
        key = {"dependency_pr": notes.audit._number(subject["dependency_pr"]),
               "path": gate._path(subject["path"])}
    elif kind == "reported_blocker":
        gate.fields(subject, ("origin", "label"))
        gate.require(subject["origin"] in ("combined", "provider_metadata"), "unknown blocker origin")
        key = dict(subject)
    elif kind in ("missing_anchor", "unanchored_requirement"):
        gate.fields(subject, ("requirement_or_anchor_id",))
        key = dict(subject)
    elif kind == "independent_review":
        gate.fields(subject, ("review_scope",))
        gate.require(subject["review_scope"] in {name for name, _ in notes.INDEPENDENT_TASKS},
                     "unknown independent review scope")
        key = dict(subject)
    else:
        raise gate.GateError("unknown review task kind")
    return {"kind": kind, "subject": key}


def _context(row):
    # The original exact subject includes source task IDs; those can
    # change merely because the source audit commitment changed. Never
    # label a changed exact context equivalent by stripping those IDs.
    return {
        "subject": row["subject"],
        "source_context_sha256": row["source_context_sha256"],
        "role_proposed": row["role_proposed"],
    }


def _row(row):
    gate.require(row["task_closed"] is False
                 and row["review_completion_established"] is False
                 and row["independent_review_required"] is True,
                 "journal task claims review authority")
    ident = gate._digest(row["task_id"])
    if row["source_context_sha256"] is not None:
        gate._digest(row["source_context_sha256"])
    active = row["active_note_sha256"]
    all_pins = row["note_sha256"]
    withdrawn = row["withdrawn_note_sha256"]
    for pins in (active, all_pins, withdrawn):
        gate.require(isinstance(pins, list) and len(pins) == len(set(pins)), "invalid task note roster")
        for pin in pins:
            gate._digest(pin)
    same(row["note_count"], len(all_pins), "task note count differs")
    same(row["active_note_count"], len(active), "task active note count differs")
    gate.require(set(active) <= set(all_pins) and set(withdrawn) <= set(all_pins)
                 and not set(active) & set(withdrawn), "inconsistent task note roster")
    return {
        "task_id": ident,
        "context": _context(row),
        "context_sha256": gate.digest(_context(row)),
        "note_sha256": all_pins,
        "active_note_sha256": active,
        "withdrawn_note_sha256": withdrawn,
        "active_note_count": len(active),
        "active_disagreement_count": row["active_disagreement_count"],
        "active_followup_count": row["active_followup_count"],
        "independent_review_required": True,
    }


def _index(payload):
    index, identities, event_pins = {}, set(), set()
    rows = payload["task_notes"]
    gate.require(isinstance(rows, list) and len(rows) <= notes.MAX_TASKS, "bounded task roster required")
    same(len(rows), payload["task_count"], "journal task count differs")
    for row in rows:
        key = _subject(row)
        ident = gate.digest(key)
        value = _row(row)
        gate.require(ident not in index and value["task_id"] not in identities,
                     "duplicate stable subject or exact task identity")
        gate.require(not event_pins & set(value["note_sha256"]), "note appears on multiple tasks")
        identities.add(value["task_id"])
        event_pins.update(value["note_sha256"])
        index[ident] = (key, value)
    same(sorted(event_pins), sorted(payload["event_sha256"]), "task note coverage differs from journal")
    return index


def _transition_rows(previous, current):
    before, after = _index(previous), _index(current)
    roster = sorted(set(before) | set(after))
    gate.require(len(roster) <= MAX_TRANSITIONS, "transition roster exceeds budget")
    rows = []
    for ident in roster:
        old_key, old = before.get(ident, (None, None))
        new_key, new = after.get(ident, (None, None))
        if old is None:
            state = "new_subject"
        elif new is None:
            state = "no_longer_observed"
        else:
            same(old_key, new_key, "stable subject digest collision")
            state = ("same_subject_same_retained_context" if old["context"] == new["context"]
                     else "same_subject_changed_context")
        rows.append({
            "subject_key_sha256": ident,
            "subject_key": old_key if new_key is None else new_key,
            "state": state,
            "historical": old,
            "current": new,
            "exact_task_identity_unchanged": old is not None and new is not None
                and old["task_id"] == new["task_id"],
            "historical_notes_available_for_navigation": old is not None and bool(old["note_sha256"]),
            "current_task_requires_independent_review": new is not None,
            "historical_notes_carried_forward": False,
            "subject_resolved": False,
        })
    return rows


def capture(repository, previous, previous_pin, previous_inputs,
            current, current_pin, current_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private transition authorization required")
    a = handoff._note_header(previous, previous_pin)
    b = handoff._note_header(current, current_pin)
    old, new = _identity(a, b)
    gate.require(previous_pin != current_pin, "two distinct journal observations required")
    # Both native input tuples must use the same explicitly selected
    # local repository. No implicit switching to another checkout.
    root = Path(repository).resolve(strict=True)
    for inputs in (previous_inputs, current_inputs):
        gate.require(Path(inputs[-1][0]).resolve(strict=True) == root,
                     "journal replay repository differs")
    rows = _transition_rows(a, b)
    notes.verify(previous, previous_pin, *previous_inputs, authorized=True)
    notes.verify(current, current_pin, *current_inputs, authorized=True)
    git = gate.Git(root)
    head_relation = continuity._relation(git, old["head_sha"], new["head_sha"])
    base_relation = continuity._relation(git, old["base_sha"], new["base_sha"])
    counts = Counter(row["state"] for row in rows)
    # Exact same plan permits comparison of notes within a journal;
    # changed plans require fresh task IDs, even if subject keys match.
    same_plan = a["plan_sha256"] == b["plan_sha256"]
    if not same_plan:
        gate.require(not any(row["exact_task_identity_unchanged"] for row in rows),
                     "different review plans share exact task identity")
    result = gate.seal(SCHEMA, {
        "previous_journal_sha256": previous_pin,
        "current_journal_sha256": current_pin,
        "previous_plan_sha256": a["plan_sha256"],
        "current_plan_sha256": b["plan_sha256"],
        "previous_native_provider_review_sha256": a["native_provider_review_sha256"],
        "current_native_provider_review_sha256": b["native_provider_review_sha256"],
        "previous_identity": old,
        "current_identity": new,
        "head_relation": head_relation,
        "base_relation": base_relation,
        "same_checkout_commit": old["checkout_sha"] == new["checkout_sha"],
        "same_checkout_tree": old["checkout_tree_sha"] == new["checkout_tree_sha"],
        "same_workflow_attempt": (old["run_id"], old["run_attempt"]) == (new["run_id"], new["run_attempt"]),
        "same_review_plan": same_plan,
        "previous_task_count": a["task_count"],
        "current_task_count": b["task_count"],
        "transition_count": len(rows),
        "state_counts": {state: counts[state] for state in STATES},
        "transitions": rows,
        "previous_journal_replayed": True,
        "current_journal_replayed": True,
        "current_open_task_count": b["task_count"],
        "current_closed_task_count": 0,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "journal transition exceeds budget")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private transition authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(result, report, "journal transition does not reproduce")
    return result


INPUT_FIELDS = (
    "journal", "journal_sha256", "review", "review_sha256",
    "plan", "plan_sha256", "events", "event_pins",
    "package", "manifest_sha256", "package_sha256",
    "provider_plan", "provider_plan_sha256", "provider_observation",
    "provider_observation_sha256", "provider_export", "provider_export_sha256",
)
PIN_FIELDS = tuple(field for field in INPUT_FIELDS if field.endswith("_sha256"))


def _descriptor(value, repository):
    """Strict private descriptor avoids a large, ambiguous dual CLI flag set."""
    gate.fields(value, INPUT_FIELDS)
    for field in INPUT_FIELDS:
        if field in PIN_FIELDS:
            gate._digest(value[field])
        else:
            gate.require(isinstance(value[field], str) and bool(value[field])
                         and Path(value[field]).is_absolute(), "absolute private input path required")
    args = argparse.Namespace(repository=repository, **value)
    journal = gate.read_json(args.journal)
    handoff._note_header(journal, args.journal_sha256)
    return journal, args.journal_sha256, handoff._inputs(args)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "previous-inputs", "current-inputs", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        prior = gate.read_json(a.previous_inputs)
        current = gate.read_json(a.current_inputs)
        gate.fields(prior, INPUT_FIELDS)
        gate.fields(current, INPUT_FIELDS)
        out = bundle._target(a.output, a.repository, prior["events"], current["events"])
        inputs = (a.repository, *_descriptor(prior, a.repository), *_descriptor(current, a.repository))
        result = (capture(*inputs, authorized=a.confirm_private_custody)
                  if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs,
                         authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private journal transition unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
