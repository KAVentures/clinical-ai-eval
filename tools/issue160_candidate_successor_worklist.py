"""Manual Stage A successor handoff worklist, composed from native replay.

This is a navigation view, not a new evidence engine. Every task binds
to the exact frozen successor observation or source row. Historical
blockers remain history; a missing successor observation is not an
empty blocker roster. No task can authorize a merge, close a dependency
or attest clinical qualification.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import io
import sys

from . import issue160_candidate_review_worklist as worklist
from . import issue160_candidate_successor_handoff as handoff
from . import issue160_ci_evidence as ci
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory

SCHEMA = "issue160-candidate-successor-worklist/1"
FLAGS = tuple(sorted(set(handoff.FLAGS) | set(worklist.FLAGS) | {
    "source_review_tasks_executed", "successor_handoff_completed",
    "historical_blockers_resolved", "independent_review_completed",
}))
LIMITATIONS = (
    "The canonical handoff source and observation receipts are reproduced before manual navigation.",
    "Source tasks refer to exact retained changed-path rows and head/checkout discrepancies, not semantic conclusions.",
    "Current blocker tasks reuse the existing canonical candidate worklist classification.",
    "Missing current observations produce a collection task, not zero current blockers or inferred resolution.",
    "Historical labels absent from a supplied successor report are no longer observed, not independently resolved.",
    "No review task is executed, no source proposal or clinical claim is closed, and no merge is authorized.",
)
MAX_TASKS = handoff.MAX_CHANGED_PATHS + 2 * worklist.history.MAX_TRACKED_LABELS
CSV_COLUMNS = (
    "task_id", "group", "action", "subject", "observed_state",
    "role_proposed", "source_row_sha256", "reported_blocker", "manual_review_required",
    "independently_resolved", "action_executed",
)


def same(a, b, message):
    handoff.same(a, b, message)


def _task(scope, kind, subject, group, action, state, role, *, detail=None,
          source_row_sha256=None, blocker=None):
    return {
        "task_id": gate.digest({"scope_sha256": scope, "kind": kind, "subject": subject}),
        "group": group, "action": action, "subject": subject, "observed_state": state,
        "role_proposed": role, "source_row_sha256": source_row_sha256,
        "reported_blocker": blocker, "detail": detail,
        "manual_review_required": True, "independently_resolved": False, "action_executed": False,
    }


def _source_tasks(source):
    p, pin = source["payload"], source["sha256"]
    return [
        _task(pin, "source_path", row["path"], "source_preservation",
              "review_exact_successor_path_entries",
              ("checkout_only_change" if row["checkout_change_without_head_or_base_change"]
               else "head_checkout_difference_only" if not row["changed_scopes"]
               else "changed_source_entries"),
              worklist.ROLE["source_preservation"],
              detail={"classification": row["classification"],
                      "changed_scopes": row["changed_scopes"],
                      "delta_kinds": row["delta_kinds"],
                      "previous_head_checkout_differ": row["previous_head_checkout_differ"],
                      "successor_head_checkout_differ": row["successor_head_checkout_differ"]},
              source_row_sha256=gate.digest(row))
        for row in p["paths"]
    ]


def _current_tasks(observed):
    p, pin = observed["payload"], observed["sha256"]
    latest = p["successor_assessment"]
    if latest is None:
        return [_task(pin, "missing_observation", p["successor_identity"]["pr_number"],
                      "workflow_execution", "obtain_independent_successor_combined_assessment",
                      "successor_assessment_not_supplied", worklist.ROLE["workflow_execution"],
                      detail={"identity": p["successor_identity"]})]
    rows = []
    for label in sorted(latest["blockers"]):
        classified = worklist._classify(label, latest)
        rows.append(_task(latest["report_sha256"], "current_blocker", label,
                          classified["group"], classified["action"], classified["observed_state"],
                          classified["role_proposed"], detail={"classified_subject": classified["subject"],
                                                               "observation": classified["detail"]},
                          blocker=label))
    return sorted(rows, key=lambda row: (worklist.GROUPS.index(row["group"]), row["reported_blocker"]))


def _history(observed):
    p = observed["payload"]
    before, after = p["previous_assessment"], p["successor_assessment"]
    if before is None:
        return None
    current = None if after is None else set(after["blockers"])
    return [{
        "reported_blocker": label,
        "previous_assessment_sha256": before["report_sha256"],
        "successor_assessment_sha256": None if after is None else after["report_sha256"],
        "successor_observation_state": (
            "successor_assessment_not_supplied" if current is None else
            "still_observed" if label in current else "no_longer_observed"),
        "independently_resolved": False,
    } for label in sorted(before["blockers"])]


def _review_tasks(observed):
    p, pin = observed["payload"], observed["sha256"]
    new = p["successor_assessment"]
    ident = p["successor_identity"]
    tasks = [
        ("live_scope", "independently_confirm_live_successor_and_dependency_roster",
         ident["pr_number"], "integration reviewer"),
        ("native_replay", "independently_replay_successor_source_ci_and_payload",
         None if new is None else new["report_sha256"], "independent reviewer"),
        ("master_traceability", "review_all_master_requirements_and_unmapped_gaps",
         None if new is None else new["source"]["report_sha256"], "requirements reviewer"),
        ("clinical_science", "review_separate_scientific_evidence_and_unqualified_scopes",
         160, "clinical research reviewer"),
        ("institutional_acceptance", "review_separate_security_hospital_and_governance_acceptance",
         160, "institutional reviewer"),
    ]
    return [_task(pin, "independent_review", key, "independent_review", action,
                  "review_still_required", role, detail={"review_subject": subject})
            for key, action, subject, role in tasks]


def _project(source, observed):
    s, p = source["payload"], observed["payload"]
    same(p["source_receipt_sha256"], source["sha256"], "successor worklist source pin differs")
    same(p["successor_identity"], s["successor_identity"], "successor worklist scope differs")
    source_rows = _source_tasks(source)
    current = _current_tasks(observed)
    review = _review_tasks(observed)
    latest = p["successor_assessment"]
    unanchored = None if latest is None else [
        _task(latest["report_sha256"], "unanchored_requirement", label, "source_traceability",
              "review_unmapped_requirement", "requirement_review_still_open",
              worklist.ROLE["source_traceability"])
        for label in sorted(latest["source"]["unanchored_requirements"])
    ]
    tasks = source_rows + current + (unanchored or []) + review
    gate.require(len(tasks) <= MAX_TASKS, "successor worklist task budget exceeded")
    gate.require(len({row["task_id"] for row in tasks}) == len(tasks), "duplicate successor worklist task")
    same(len(source_rows), s["review_path_count"], "successor source task denominator differs")
    if latest is not None:
        same(len(current), len(latest["blockers"]), "successor blocker task denominator differs")
    counts = Counter(row["group"] for row in tasks)
    result = gate.seal(SCHEMA, {
        "source_receipt_sha256": source["sha256"], "successor_observation_sha256": observed["sha256"],
        "previous_identity": p["previous_identity"], "successor_identity": p["successor_identity"],
        "successor_assessment_sha256": p["successor_assessment_sha256"],
        "successor_assessment_state": p["successor_assessment_state"],
        "source_review_task_count": len(source_rows),
        "current_blocker_count": None if latest is None else len(current),
        "collection_task_count": 1 if latest is None else 0,
        "unanchored_requirement_count": None if unanchored is None else len(unanchored),
        "independent_review_task_count": len(review),
        "task_count": len(tasks),
        "navigation_groups": [{"group": group, "task_count": counts[group]}
                              for group in worklist.GROUPS],
        "source_review_tasks": source_rows, "current_observation_tasks": current,
        "unanchored_requirement_tasks": unanchored, "independent_review_tasks": review,
        "historical_blocker_observations": _history(observed),
        "successor_observation_complete": p["successor_observation_complete"],
        "independent_review_required": True, "closed_requirement_count": 0,
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "successor worklist exceeds document budget")
    return result


def capture(observed, observed_pin, repository, plan, plan_pin, previous, previous_pin,
            successor, successor_pin, source, source_pin, old_report=None, old_pin=None,
            new_report=None, new_pin=None, *, authorized=False):
    gate.require(authorized is True, "explicit private successor worklist authorization required")
    verified = handoff.verify_observation(
        observed, observed_pin, repository, plan, plan_pin, previous, previous_pin,
        successor, successor_pin, source, source_pin, old_report, old_pin,
        new_report, new_pin, authorized=True)
    return _project(source, verified)


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private successor worklist authorization required")
    gate.open_envelope(value, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(result, value, "successor worklist does not reproduce")
    return result


def _csv(value):
    p = value["payload"]
    rows = (p["source_review_tasks"] + p["current_observation_tasks"] +
            (p["unanchored_requirement_tasks"] or []) + p["independent_review_tasks"])
    same(len(rows), p["task_count"], "successor CSV task denominator differs")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow([directory._csv_cell("" if row[key] is None else row[key]) for key in CSV_COLUMNS])
    raw = stream.getvalue().encode("utf-8")
    gate.require(len(raw) <= gate.MAX_DOC_BYTES, "successor worklist CSV exceeds budget")
    return raw


def export_csv(value, pin, *inputs, authorized=False):
    return _csv(verify(value, pin, *inputs, authorized=authorized))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify", "csv"):
        command = sub.add_parser(action)
        for key in ("repository", "handoff-plan", "handoff-plan-sha256",
                    "previous-ci-plan", "previous-ci-plan-sha256", "successor-ci-plan",
                    "successor-ci-plan-sha256", "source", "source-sha256",
                    "observation", "observation-sha256", "output"):
            command.add_argument("--" + key, required=True)
        for key in ("previous-assessment", "previous-assessment-sha256",
                    "successor-assessment", "successor-assessment-sha256"):
            command.add_argument("--" + key)
        if action != "capture":
            command.add_argument("--worklist", required=True)
            command.add_argument("--worklist-sha256", required=True)
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
    a = p.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        inputs = (gate.read_json(a.observation), a.observation_sha256, a.repository,
                  gate.read_json(a.handoff_plan), a.handoff_plan_sha256,
                  gate.read_json(a.previous_ci_plan), a.previous_ci_plan_sha256,
                  gate.read_json(a.successor_ci_plan), a.successor_ci_plan_sha256,
                  gate.read_json(a.source), a.source_sha256,
                  *handoff._optional(a.previous_assessment, a.previous_assessment_sha256),
                  *handoff._optional(a.successor_assessment, a.successor_assessment_sha256))
        auth = a.confirm_private_custody
        if a.action == "capture":
            value = capture(*inputs, authorized=auth)
        else:
            value = verify(gate.read_json(a.worklist), a.worklist_sha256, *inputs, authorized=auth)
        if a.action == "csv":
            bundle._write_private(target, _csv(value))
        else:
            gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private successor worklist unavailable; no review or merge authority established.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
