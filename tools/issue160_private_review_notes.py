"""Private, append-only manual review notes for one exact issue-160 candidate.

This is a recording workflow, not an approval engine. It replays the
existing native/provider review before accepting notes about its tasks.
Reviewer labels are self-declared; neither identity nor review competence
is authenticated. Notes and referenced digests are not evidence of clinical
validity, semantic source equivalence, or resolution of any blocker.
No network access, source preview, candidate execution or PR writes occur.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_integration_review_brief as brief
from . import issue160_native_provider_review as review
from . import issue160_private_combined_replay as bundle
from . import issue160_source_review_packets as packets

PLAN = "issue160-private-review-notes-plan/1"
EVENT = "issue160-private-review-note/1"
REPORT = "issue160-private-review-notes-observation/1"
EXTENSION = "issue160-private-review-notes-extension/1"
MAX_TASKS = audit.MAX_REFERENCES + audit.MAX_BRANCHES + 20000
MAX_EVENTS = 20000
MAX_EVENT_BYTES = 16 * 1024
MAX_EVENT_TOTAL_BYTES = 32 * 1024 * 1024
MAX_NOTE_BYTES = 4096
MAX_EVIDENCE_PER_EVENT = 16
REVIEWER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
TASK_KINDS = ("dependency_branch", "dependency_path", "reported_blocker",
              "unanchored_requirement", "missing_anchor", "independent_review")
ACTIONS = ("observation", "followup_requested", "disagreement", "withdrawal")
EVIDENCE_TYPES = ("reviewer_document", "source_observation", "test_observation",
                  "provider_observation", "external_review_material")
INDEPENDENT_TASKS = (
    ("native_replay_review", "independent software reviewer"),
    ("provider_collection_provenance", "provider evidence reviewer"),
    ("master_requirement_review", "requirements reviewer"),
    ("clinical_scientific_evidence", "clinical research reviewer"),
    ("institutional_security_and_governance", "institutional reviewer"),
)
FLAGS = tuple(sorted(set(review.FLAGS) | {
    "reviewer_identity_authenticated",
    "reviewer_independence_established",
    "reviewer_notes_authenticated",
    "evidence_references_independently_verified",
    "notes_establish_semantic_equivalence",
    "blockers_resolved",
    "independent_review_completed",
    "requirements_closed",
}))
LIMITATIONS = (
    "Every task and note belongs to one exact native provider review commitment.",
    "Reviewer labels and note text are self-declared, not identity or independence attestations.",
    "Evidence digest references are recorded but are not independently validated by this tool.",
    "Withdrawal preserves the original note; it does not delete history or remove any blocker.",
    "A task with notes remains open for independent review, even if a note is favorable.",
    "Notes must not contain patient records, secrets or private source text; this tool does not detect all sensitive content.",
    "No review outcome, clinical qualification, supersession, merge, or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _text(value, maximum, *, multiline=False):
    gate.require(isinstance(value, str) and bool(value.strip()) and value == value.strip(),
                 "nonempty trimmed review text required")
    try:
        size = len(value.encode("utf-8"))
    except UnicodeError as exc:
        raise gate.GateError("invalid review text encoding") from exc
    gate.require(size <= maximum, "review text exceeds byte limit")
    gate.require(all(ch.isprintable() or (multiline and ch in "\n\t") for ch in value),
                 "unsupported review text controls")
    return value


def _reviewer(value):
    gate.require(isinstance(value, str) and REVIEWER.fullmatch(value),
                 "bounded pseudonymous reviewer label required")
    return value


def _review_header(value, pin):
    p = gate.open_envelope(value, review.SCHEMA, pin)
    gate.require(p["native_combined_assessment_recomputed"] is True
                 and p["retained_native_combined_observation_reproduced"] is True
                 and p["retained_provider_observation_reproduced"] is True
                 and p["derived_dependency_audit_matches_native_commitment"] is True
                 and p["independent_review_required"] is True
                 and p["private_custody_required"] is True
                 and type(p["closed_requirement_count"]) is int
                 and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in review.FLAGS),
                 "native provider review state or authority differs")
    for key in ("combined_observation_sha256", "combined_plan_sha256",
                "provider_observation_sha256", "provider_plan_sha256",
                "provider_export_sha256", "manifest_sha256", "package_sha256",
                "derived_dependency_audit_sha256", "derived_source_packet_sha256",
                "derived_integration_brief_sha256"):
        gate._digest(p[key])
    return p


def _task(pin, kind, subject, role, *, context_sha256=None):
    gate.require(kind in TASK_KINDS, "unknown review task kind")
    if context_sha256 is not None:
        gate._digest(context_sha256)
    value = {"native_provider_review_sha256": pin, "kind": kind, "subject": subject,
             "source_context_sha256": context_sha256}
    return {
        "task_id": gate.digest(value),
        "kind": kind,
        "subject": subject,
        "source_context_sha256": context_sha256,
        "role_proposed": role,
        "independent_review_required": True,
    }


def _task_roster(value, pin):
    """Derive exact review subjects; do not aggregate separate PR proposals."""
    p = _review_header(value, pin)
    packet = gate.open_envelope(p["derived_source_packet"], packets.SCHEMA,
                                p["derived_source_packet_sha256"])
    q = gate.open_envelope(p["derived_integration_brief"], brief.SCHEMA,
                           p["derived_integration_brief_sha256"])
    same(q["identity"], p["identity"], "nested review identity differs")
    same(q["source_packet_sha256"], p["derived_source_packet_sha256"], "nested packet pin differs")
    same(q["combined_observation_sha256"], p["combined_observation_sha256"], "nested native pin differs")
    same(q["provider_observation_sha256"], p["provider_observation_sha256"], "nested provider pin differs")
    same(packet["audit_sha256"], p["derived_dependency_audit_sha256"], "nested source audit pin differs")
    same(q["dependency_audit_sha256"], packet["audit_sha256"], "nested review audit pin differs")
    same(packet["candidate_pr"], p["identity"]["pr_number"], "nested source candidate differs")
    same(packet["candidate_commit"], q["source_candidate_commit"], "nested source commit differs")
    same(packet["roster_sha256"], q["source_roster_sha256"], "nested roster pin differs")
    same(p["observed_blockers"], q["observed_blockers"], "nested blocker roster differs")
    same(p["no_reported_combined_or_provider_blockers"], not q["observed_blockers"],
         "nested blocker completeness differs")
    for nested, flags in ((packet, packets.FLAGS), (q, brief.FLAGS)):
        gate.require(all(nested[key] is False for key in flags), "nested review claims unestablished authority")

    rows = []
    branch_ids, path_ids = {}, {}
    same(len(packet["branch_review_packets"]), packet["branch_review_count"], "branch task denominator differs")
    same(len(packet["path_review_tasks"]), packet["path_review_task_count"], "path task denominator differs")
    for branch in packet["branch_review_packets"]:
        number = audit._number(branch["dependency_pr"])
        gate.require(number not in branch_ids, "duplicate branch review subject")
        source_id = gate._digest(branch["branch_review_task_id"])
        same(source_id, packets._branch_task_id(packet["audit_sha256"], number),
             "branch source task commitment differs")
        branch_ids[number] = source_id
        rows.append(_task(pin, "dependency_branch", {
            "dependency_pr": number,
            "source_task_id": source_id,
            "head_commit": gate._oid(branch["head_commit"], "sha1"),
            "fork_commit": gate._oid(branch["fork_commit"], "sha1"),
        }, "source integration reviewer", context_sha256=gate.digest(branch)))
    for path in packet["path_review_tasks"]:
        number = audit._number(path["dependency_pr"])
        key = (number, gate._path(path["path"]))
        gate.require(number in branch_ids and key not in path_ids, "unknown or duplicate path review subject")
        source_id = gate._digest(path["task_id"])
        same(source_id, packets._path_task_id(packet["audit_sha256"], number, key[1]),
             "path source task commitment differs")
        path_ids[key] = source_id
        rows.append(_task(pin, "dependency_path", {
            "dependency_pr": number, "path": key[1],
            "source_task_id": source_id,
            "parent_source_task_id": branch_ids[number],
        }, "source integration reviewer", context_sha256=gate.digest(path)))
    gate.require(len(set(path_ids.values())) == len(path_ids) and
                 len(set(branch_ids.values())) == len(branch_ids), "duplicate source task identity")
    by_branch = defaultdict(set)
    for (number, _), source_id in path_ids.items():
        by_branch[number].add(source_id)
    for branch in packet["branch_review_packets"]:
        declared = branch["path_review_task_ids"]
        same(len(declared), branch["path_review_task_count"], "branch path task count differs")
        gate.require(len(set(declared)) == len(declared)
                     and set(declared) == by_branch[branch["dependency_pr"]], "branch path task roster differs")
    same(sorted(branch_ids), sorted(row["dependency_pr"] for row in q["dependency_reviews"]),
         "brief dependency roster differs")
    for row in q["dependency_reviews"]:
        number = row["dependency_pr"]
        same(row["branch_review_task_id"], branch_ids[number], "brief branch task identity differs")
        same(sorted(row["path_review_task_ids"]), sorted(by_branch[number]),
             "brief path task roster differs")
    blocker_keys = set()
    for blocker in q["observed_blockers"]:
        gate.fields(blocker, ("origin", "label"))
        origin = blocker["origin"]
        gate.require(origin in ("combined", "provider_metadata"), "unknown blocker origin")
        label = _text(blocker["label"], 8192)
        key = (origin, label)
        gate.require(key not in blocker_keys, "duplicate reported blocker")
        blocker_keys.add(key)
        rows.append(_task(pin, "reported_blocker", {"origin": origin, "label": label},
                          "integration reviewer", context_sha256=gate.digest(blocker)))
    same(len(blocker_keys), q["observed_blocker_count"], "blocker task count differs")
    for field, kind in (("unanchored_master_requirements", "unanchored_requirement"),
                        ("missing_source_anchors", "missing_anchor")):
        values = q[field]
        gate.require(isinstance(values, list) and len(values) == len(set(values)),
                     "duplicate or invalid requirement subject")
        for item in values:
            rows.append(_task(pin, kind, {"requirement_or_anchor_id": _text(item, 512)},
                              "requirements reviewer"))
    for name, role in INDEPENDENT_TASKS:
        rows.append(_task(pin, "independent_review", {"review_scope": name}, role))
    gate.require(len(rows) <= MAX_TASKS, "manual review task roster exceeds limit")
    gate.require(len({row["task_id"] for row in rows}) == len(rows), "duplicate manual task commitment")
    return sorted(rows, key=lambda row: (TASK_KINDS.index(row["kind"]), row["task_id"]))


def freeze(value, pin, *, authorized=False):
    gate.require(authorized is True, "explicit private review authorization required")
    p = _review_header(value, pin)
    tasks = _task_roster(value, pin)
    result = gate.seal(PLAN, {
        "native_provider_review_sha256": pin,
        "identity": p["identity"],
        "combined_observation_sha256": p["combined_observation_sha256"],
        "provider_observation_sha256": p["provider_observation_sha256"],
        "tasks": tasks,
        "task_count": len(tasks),
        "private_custody_required": True,
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "manual review plan exceeds limit")
    return result


def _plan(plan, pin, value, value_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    same(plan, freeze(value, value_pin, authorized=True), "manual review plan does not reproduce")
    return p


def _evidence(value):
    gate.require(isinstance(value, list) and len(value) <= MAX_EVIDENCE_PER_EVENT,
                 "bounded review evidence reference roster required")
    result, seen = [], set()
    for row in value:
        gate.fields(row, ("kind", "sha256"))
        gate.require(row["kind"] in EVIDENCE_TYPES, "unknown review evidence reference type")
        digest = gate._digest(row["sha256"])
        key = (row["kind"], digest)
        gate.require(key not in seen, "duplicate review evidence reference")
        seen.add(key)
        result.append(dict(row))
    return sorted(result, key=lambda row: (row["kind"], row["sha256"]))


def make_note(plan_pin, task_id, sequence, previous, reviewer, action, note, evidence,
              *, responds_to=None):
    """Seal a self-declared observation; no reviewer authentication is implied."""
    gate._digest(plan_pin)
    gate._digest(task_id)
    gate.require(type(sequence) is int and 1 <= sequence <= MAX_EVENTS, "invalid note sequence")
    if sequence == 1:
        gate.require(previous is None, "first note must not have a previous digest")
    else:
        gate._digest(previous)
    _reviewer(reviewer)
    gate.require(action in ACTIONS, "unsupported manual note action")
    _text(note, MAX_NOTE_BYTES, multiline=True)
    evidence = _evidence(evidence)
    if responds_to is not None:
        gate._digest(responds_to)
    gate.require(action != "withdrawal" or responds_to is not None,
                 "withdrawal must refer to a retained note")
    gate.require(action != "disagreement" or responds_to is not None,
                 "disagreement must refer to a retained note")
    gate.require(action != "withdrawal" or not evidence, "withdrawal cannot attach replacement evidence")
    result = gate.seal(EVENT, {
        "plan_sha256": plan_pin,
        "task_id": task_id,
        "sequence": sequence,
        "previous_event_sha256": previous,
        "reviewer_label": reviewer,
        "action": action,
        "note": note,
        "evidence_references": evidence,
        "responds_to_event_sha256": responds_to,
    })
    gate.require(len(gate.canonical(result)) <= MAX_EVENT_BYTES, "manual note exceeds event budget")
    return result


def _events(plan, plan_pin, events, event_pins):
    """Replay the complete ordered chain against independently retained pins."""
    p = plan["payload"]
    gate.require(isinstance(events, list) and isinstance(event_pins, list)
                 and len(events) == len(event_pins) <= MAX_EVENTS, "exact ordered note roster required")
    tasks = {row["task_id"]: row for row in p["tasks"]}
    gate.require(len(tasks) == p["task_count"], "manual review task count differs")
    previous, seen, withdrawals, total = None, {}, {}, 0
    by_task = defaultdict(list)
    for index, (event, pin) in enumerate(zip(events, event_pins), 1):
        gate._digest(pin)
        gate.require(pin not in seen, "duplicate manual note digest")
        size = len(gate.canonical(event))
        total += size
        gate.require(size <= MAX_EVENT_BYTES and total <= MAX_EVENT_TOTAL_BYTES,
                     "manual note chain exceeds resource budget")
        row = gate.open_envelope(event, EVENT, pin)
        gate.fields(row, ("plan_sha256", "task_id", "sequence", "previous_event_sha256",
                          "reviewer_label", "action", "note", "evidence_references",
                          "responds_to_event_sha256"))
        same(row["plan_sha256"], plan_pin, "note belongs to another review plan")
        same(row["sequence"], index, "note sequence differs")
        same(row["previous_event_sha256"], previous, "note chain previous digest differs")
        task_id = row["task_id"]
        gate.require(task_id in tasks, "note refers to unknown review task")
        canonical = make_note(plan_pin, task_id, index, previous, row["reviewer_label"],
                              row["action"], row["note"], row["evidence_references"],
                              responds_to=row["responds_to_event_sha256"])
        same(canonical, event, "manual note does not reproduce")
        response = row["responds_to_event_sha256"]
        if response is not None:
            gate.require(response in seen, "note response must refer to an earlier retained note")
            original = seen[response]
            same(original["task_id"], task_id, "note response crosses review tasks")
            gate.require(original["action"] != "withdrawal", "cannot respond to withdrawal record")
            if row["action"] == "withdrawal":
                same(original["reviewer_label"], row["reviewer_label"],
                     "withdrawal label differs from original reviewer label")
                gate.require(response not in withdrawals, "note already withdrawn")
                withdrawals[response] = pin
        seen[pin] = row
        by_task[task_id].append(pin)
        previous = pin
    return seen, withdrawals, by_task, total


def _projection(plan, plan_pin, value_pin, events, event_pins):
    p = plan["payload"]
    seen, withdrawals, by_task, total = _events(plan, plan_pin, events, event_pins)
    tasks = []
    for task in p["tasks"]:
        pins = by_task[task["task_id"]]
        active = [pin for pin in pins if pin not in withdrawals and seen[pin]["action"] != "withdrawal"]
        counts = Counter(seen[pin]["action"] for pin in active)
        tasks.append({
            **task,
            "note_sha256": pins,
            "active_note_sha256": active,
            "withdrawn_note_sha256": [pin for pin in pins if pin in withdrawals],
            "note_count": len(pins),
            "active_note_count": len(active),
            "active_observation_count": counts["observation"],
            "active_followup_count": counts["followup_requested"],
            "active_disagreement_count": counts["disagreement"],
            "self_declared_reviewer_labels": sorted({seen[pin]["reviewer_label"] for pin in active}),
            "manual_note_state": "notes_recorded" if active else ("all_notes_withdrawn" if pins else "no_notes"),
            "review_completion_established": False,
            "task_closed": False,
        })
    # Store only commitments in the observation, not the private note text.
    # The independent event chain remains necessary for replay.
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "native_provider_review_sha256": value_pin,
        "identity": p["identity"],
        "event_sha256": list(event_pins),
        "last_event_sha256": event_pins[-1] if event_pins else None,
        "event_count": len(event_pins),
        "canonical_event_bytes": total,
        "withdrawals": [{"withdrawn_event_sha256": old, "withdrawal_event_sha256": new}
                        for old, new in withdrawals.items()],
        "task_notes": tasks,
        "task_count": len(tasks),
        "tasks_with_active_notes": sum(bool(row["active_note_count"]) for row in tasks),
        "tasks_without_active_notes": sum(not row["active_note_count"] for row in tasks),
        "tasks_with_active_disagreement": sum(bool(row["active_disagreement_count"]) for row in tasks),
        "reported_blocker_count": sum(row["kind"] == "reported_blocker" for row in tasks),
        "closed_task_count": 0,
        "native_provider_review_replayed": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "manual review notes report exceeds limit")
    return result


def capture(plan, plan_pin, value, value_pin, events, event_pins, native_inputs, *, authorized=False):
    """Verify all note inputs and replay the exact underlying native/provider review."""
    gate.require(authorized is True, "explicit private review authorization required")
    _plan(plan, plan_pin, value, value_pin)
    result = _projection(plan, plan_pin, value_pin, events, event_pins)
    replayed = review.verify(value, value_pin, *native_inputs, authorized=True)
    same(replayed, value, "native provider review does not reproduce")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private review authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "manual review notes observation does not reproduce")
    return result


def extend(prior, prior_pin, plan, plan_pin, value, value_pin, events, event_pins,
           native_inputs, *, authorized=False):
    """Append to an independently retained note chain, never replace earlier notes."""
    gate.require(authorized is True, "explicit private review authorization required")
    _plan(plan, plan_pin, value, value_pin)
    p = gate.open_envelope(prior, REPORT, prior_pin)
    same(p["plan_sha256"], plan_pin, "retained notes belong to different plan")
    same(p["native_provider_review_sha256"], value_pin, "retained notes belong to different review")
    gate.require(all(p[key] is False for key in FLAGS), "retained notes claim unestablished authority")
    n = p["event_count"]
    gate.require(type(n) is int and 0 <= n < len(events), "manual review extension must append notes")
    same(event_pins[:n], p["event_sha256"], "manual review extension changes retained prefix")
    # Both projections replay the actual note chain; native review needs
    # only one replay because the plan and all its inputs are unchanged.
    old = _projection(plan, plan_pin, value_pin, events[:n], event_pins[:n])
    same(old, prior, "retained manual review notes do not reproduce")
    current = capture(plan, plan_pin, value, value_pin, events, event_pins,
                      native_inputs, authorized=True)
    result = gate.seal(EXTENSION, {
        "plan_sha256": plan_pin,
        "native_provider_review_sha256": value_pin,
        "prior_notes_sha256": prior_pin,
        "current_notes_sha256": current["sha256"],
        "preserved_event_count": n,
        "appended_event_count": len(events) - n,
        "preserved_event_sha256": event_pins[:n],
        "current_notes": current,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "manual review extension exceeds limit")
    return result


def verify_extension(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private review authorization required")
    gate.open_envelope(report, EXTENSION, pin)
    result = extend(*inputs, authorized=True)
    same(report, result, "manual review notes extension does not reproduce")
    return result


def _read_events(directory, pins):
    gate.require(isinstance(pins, list) and len(pins) <= MAX_EVENTS, "bounded event pin roster required")
    for pin in pins:
        gate._digest(pin)
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private review note directory required")
    expected = {"note-%05d.json" % index for index in range(1, len(pins) + 1)}
    seen = set()
    total = 0
    for entry in root.iterdir():
        gate.require(entry.name in expected and entry.name not in seen and entry.is_file()
                     and not entry.is_symlink(), "unexpected private note directory member")
        size = entry.stat().st_size
        gate.require(0 < size <= MAX_EVENT_BYTES, "note file exceeds size limit")
        total += size
        gate.require(total <= MAX_EVENT_TOTAL_BYTES, "note directory exceeds resource budget")
        seen.add(entry.name)
    same(sorted(seen), sorted(expected), "private note directory incomplete")
    return [bundle._json(bundle._read_regular(root / name, MAX_EVENT_BYTES)) for name in sorted(expected)]


def _native_inputs(a):
    for key in ("manifest_sha256", "package_sha256", "provider_plan_sha256",
                "provider_observation_sha256", "provider_export_sha256"):
        gate._digest(getattr(a, key))
    return (a.repository, bundle._read_regular(a.package, bundle.MAX_PACKAGE),
            a.manifest_sha256, a.package_sha256,
            gate.read_json(a.provider_plan), a.provider_plan_sha256,
            gate.read_json(a.provider_observation), a.provider_observation_sha256,
            gate.read_json(a.provider_export), a.provider_export_sha256)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    init = sub.add_parser("freeze")
    for key in ("review", "review-sha256", "output"):
        init.add_argument("--" + key, required=True)
    note = sub.add_parser("seal-note")
    # Private input JSON avoids placing reviewer note text in shell history.
    for key in ("plan", "plan-sha256", "note-input", "output"):
        note.add_argument("--" + key, required=True)
    for action in ("capture", "verify", "extend", "verify-extension"):
        command = sub.add_parser(action)
        for key in ("review", "review-sha256", "plan", "plan-sha256", "events", "event-pins",
                    "repository", "package", "manifest-sha256", "package-sha256",
                    "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256",
                    "output"):
            command.add_argument("--" + key, required=True)
        if action in ("extend", "verify-extension"):
            command.add_argument("--prior", required=True)
            command.add_argument("--prior-sha256", required=True)
        if action in ("verify", "verify-extension"):
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    for command in sub.choices.values():
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        if a.action == "freeze":
            out = bundle._target(a.output)
            result = freeze(gate.read_json(a.review), a.review_sha256,
                            authorized=a.confirm_private_custody)
        elif a.action == "seal-note":
            out = bundle._target(a.output)
            plan = gate.read_json(a.plan)
            p = gate.open_envelope(plan, PLAN, a.plan_sha256)
            row = gate.read_json(a.note_input)
            gate.fields(row, ("task_id", "sequence", "previous_event_sha256",
                              "reviewer_label", "action", "note", "evidence_references",
                              "responds_to_event_sha256"))
            gate.require(row["task_id"] in {task["task_id"] for task in p["tasks"]},
                         "note refers to unknown review task")
            result = make_note(a.plan_sha256, row["task_id"], row["sequence"],
                               row["previous_event_sha256"], row["reviewer_label"],
                               row["action"], row["note"], row["evidence_references"],
                               responds_to=row["responds_to_event_sha256"])
        else:
            out = bundle._target(a.output, a.repository, a.events)
            plan = gate.read_json(a.plan)
            value = gate.read_json(a.review)
            _plan(plan, a.plan_sha256, value, a.review_sha256)
            pins = gate.read_json(a.event_pins)
            events = _read_events(a.events, pins)
            inputs = (plan, a.plan_sha256, value, a.review_sha256, events, pins, _native_inputs(a))
            if a.action == "capture":
                result = capture(*inputs, authorized=a.confirm_private_custody)
            elif a.action == "verify":
                result = verify(gate.read_json(a.report), a.report_sha256, *inputs,
                                authorized=a.confirm_private_custody)
            else:
                extended = (gate.read_json(a.prior), a.prior_sha256, *inputs)
                result = (extend(*extended, authorized=a.confirm_private_custody)
                          if a.action == "extend" else
                          verify_extension(gate.read_json(a.report), a.report_sha256, *extended,
                                           authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        # Success means only that the recording operation succeeded. It
        # never means that every review task has been resolved.
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private manual review notes unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
