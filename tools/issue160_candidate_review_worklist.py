"""Produce a manual review worklist from an independently replayed history.

No task executes GitHub actions, closes an issue, promotes a claim, or
authorizes deployment. Grouping by evidence source is a navigation aid;
it is not a clinical severity ranking or an autonomous remediation plan.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_candidate_history as history
from . import issue160_ci_evidence as ci
from . import issue160_citation_ci_evidence as citation
from . import issue160_integration_gate as gate
from . import issue160_release_evidence as release

SCHEMA = "issue160-candidate-manual-review-worklist/1"
FLAGS = tuple(sorted(set(history.FLAGS) | {
    "worklist_executed",
    "provider_actions_performed",
    "independent_review_completed",
    "all_blockers_independently_resolved",
    "clinical_risk_ranked",
}))
LIMITATIONS = (
    "Every task is advisory and requires an authorized human reviewer.",
    "Only the latest declared observation determines the current blocker worklist.",
    "Earlier disappearance of a blocker is not proof of resolution.",
    "Job or artifact observation is not proof of test semantics, clinical validity or approval.",
    "Unknown blocker labels are retained without assigning a fabricated cause.",
)
GROUPS = (
    "source_preservation", "source_traceability", "workflow_execution",
    "installed_acceptance_custody", "citation_acceptance_custody",
    "release_payload_custody", "unclassified_observation",
    "independent_review",
)
ROLE = {
    "source_preservation": "integration reviewer",
    "source_traceability": "requirements reviewer",
    "workflow_execution": "CI reviewer",
    "installed_acceptance_custody": "release evidence reviewer",
    "citation_acceptance_custody": "citation evidence reviewer",
    "release_payload_custody": "release evidence reviewer",
    "unclassified_observation": "integration reviewer",
    "independent_review": "independent reviewer",
}
ARCHIVE_ACTIONS = {
    "ci:installed_receipt_artifact_not_observed":
        ("installed_acceptance_custody", "locate_exact_signing_acceptance_artifact", "signing_acceptance"),
    "ci:installed_receipt_archive_not_supplied":
        ("installed_acceptance_custody", "obtain_original_signing_archive", "signing_acceptance"),
    "ci:installed_synthetic_stage_failure":
        ("installed_acceptance_custody", "inspect_failed_signing_rehearsal", "signing_acceptance"),
    "ci:citation_receipt_artifact_not_observed":
        ("citation_acceptance_custody", "locate_exact_citation_acceptance_artifact", "citation_acceptance"),
    "ci:citation_receipt_archive_not_supplied":
        ("citation_acceptance_custody", "obtain_original_citation_archive", "citation_acceptance"),
    "release:payload_comparison_artifact_not_observed":
        ("release_payload_custody", "locate_exact_payload_comparison_artifact", "payload_comparison"),
    "release:payload_comparison_archive_not_supplied":
        ("release_payload_custody", "obtain_original_payload_comparison_archive", "payload_comparison"),
}


def _entry(group, action, subject, state, *, detail=None):
    gate.require(group in GROUPS and group != "independent_review", "unknown blocker worklist group")
    return {"group": group, "action": action, "subject": subject,
            "observed_state": state, "detail": detail, "role_proposed": ROLE[group]}


def _classify(label, latest):
    """Use only the canonical observed subject, never infer an execution cause."""
    source = latest["source"]
    prefix = "source_dependency_review_required:"
    if label.startswith(prefix):
        for number in source["dependencies_requiring_review"]:
            if label == prefix + str(number):
                return _entry("source_preservation", "inspect_exact_dependency_source_difference",
                              number, "source_review_required")
    prefix = "source_anchor_unavailable:"
    if label.startswith(prefix):
        name = label[len(prefix):]
        if name in source["missing_anchors"]:
            return _entry("source_traceability", "inspect_selected_source_anchor",
                          name, "selected_anchor_unavailable")
    if label == "ci:workflow_success_not_observed":
        return _entry("workflow_execution", "inspect_exact_workflow_attempt",
                      latest["identity"]["run_id"], "success_not_observed", detail=latest["workflow"])
    prefix = "ci:required_job_success_not_observed:"
    if label.startswith(prefix):
        name = label[len(prefix):]
        if name in ci.REQUIRED_STEPS and name in latest["jobs"]:
            row = latest["jobs"][name]
            return _entry("workflow_execution", "inspect_required_job_and_steps",
                          name, "success_not_observed", detail=row)
    prefix = "ci:citation_step_success_not_observed:"
    if label.startswith(prefix):
        name = label[len(prefix):]
        if name in citation.STEPS and name in latest["citation_steps"]:
            return _entry("citation_acceptance_custody", "inspect_required_citation_step",
                          name, "success_not_observed", detail=latest["citation_steps"][name])
    prefix = "release:payload_step_success_not_observed:"
    if label.startswith(prefix):
        name = label[len(prefix):]
        if name in release.STEPS and name in latest["payload_steps"]:
            return _entry("release_payload_custody", "inspect_required_payload_step",
                          name, "success_not_observed", detail=latest["payload_steps"][name])
    if label in ARCHIVE_ACTIONS:
        group, action, name = ARCHIVE_ACTIONS[label]
        return _entry(group, action, name, "required_evidence_not_established",
                      detail={"report_sha256": latest["archive_report_pins"][name]})
    prefix = "release:payload:"
    if label.startswith(prefix):
        return _entry("release_payload_custody", "inspect_native_payload_consistency_blocker",
                      label[len(prefix):], "required_consistency_not_established")
    return _entry("unclassified_observation", "inspect_native_observation",
                  label, "unclassified_reported_blocker")


def _blocker_index(p):
    rows = {}
    for row in p["blocker_history"]:
        label = row["label"]
        gate.require(label not in rows, "duplicate history blocker")
        rows[label] = row
    return rows


def _task_id(latest_pin, label):
    return gate.digest({"latest_report_sha256": latest_pin, "blocker": label})


def _tasks(p):
    latest = p["latest"]
    pin = latest["report_sha256"]
    index = _blocker_index(p)
    tasks = []
    for label in sorted(latest["blockers"]):
        observed = index[label]
        gate.require(observed["currently_observed"] is True, "latest blocker history inconsistent")
        details = _classify(label, latest)
        tasks.append({
            "task_id": _task_id(pin, label),
            "reported_blocker": label,
            "latest_report_sha256": pin,
            "first_observed_position": observed["first_observed_position"],
            "last_observed_position": observed["last_observed_position"],
            "observation_count": observed["observation_count"],
            "reappearance_count": observed["reappearance_count"],
            **details,
            "manual_review_required": True,
            "independently_resolved": False,
            "action_executed": False,
        })
    # Deterministic navigation order, deliberately not a risk ranking.
    return sorted(tasks, key=lambda row: (GROUPS.index(row["group"]), row["reported_blocker"]))


def _historical(p):
    return [{
        "reported_blocker": row["label"],
        "first_observed_position": row["first_observed_position"],
        "last_observed_position": row["last_observed_position"],
        "observation_count": row["observation_count"],
        "reappearance_count": row["reappearance_count"],
        "currently_observed": False,
        "independently_resolved": False,
    } for row in p["blocker_history"] if not row["currently_observed"]]


def _review_scope(p):
    latest = p["latest"]
    return [
        {"key": "native_replay", "role_proposed": "independent reviewer",
         "action": "replay_native_source_ci_and_payload_assessments",
         "subject": latest["report_sha256"], "completed": False},
        {"key": "live_scope", "role_proposed": "integration reviewer",
         "action": "independently_confirm_live_pr_dependency_roster_and_checkout",
         "subject": latest["identity"]["pr_number"], "completed": False},
        {"key": "master_traceability", "role_proposed": "requirements reviewer",
         "action": "review_all_master_requirements_and_unmapped_gaps",
         "subject": latest["source"]["report_sha256"], "completed": False},
        {"key": "clinical_science", "role_proposed": "clinical research reviewer",
         "action": "review_separate_scientific_evidence_and_unqualified_scopes",
         "subject": 160, "completed": False},
        {"key": "institutional_acceptance", "role_proposed": "institutional reviewer",
         "action": "review_separate_security_hospital_and_governance_acceptance",
         "subject": 160, "completed": False},
    ]


def _project(value):
    """Internal pure projection after canonical history replay."""
    p = value["payload"]
    tasks = _tasks(p)
    historical = _historical(p)
    latest = p["latest"]
    counts = {group: sum(row["group"] == group for row in tasks) for group in GROUPS
              if group != "independent_review"}
    gate.require(sum(counts.values()) == len(latest["blockers"]), "worklist blocker count differs")
    gate.require(len({row["task_id"] for row in tasks}) == len(tasks), "duplicate worklist task")
    unanchored = latest["source"]["unanchored_requirements"]
    return gate.seal(SCHEMA, {
        "history_sha256": value["sha256"],
        "history_plan_sha256": p["plan_sha256"],
        "scope": p["scope"],
        "latest_observation_position": p["observation_count"],
        "latest_report_sha256": latest["report_sha256"],
        "latest_identity": latest["identity"],
        "latest_observation_complete": p["latest_observation_complete"],
        "current_blocker_tasks": tasks,
        "current_blocker_count": len(tasks),
        "navigation_groups": [{"group": group, "task_count": counts[group],
                               "role_proposed": ROLE[group]} for group in GROUPS if group in counts],
        "historical_not_currently_observed": historical,
        "historical_not_currently_observed_count": len(historical),
        "unanchored_requirement_followup": [{
            "requirement_id": name, "action": "review_unmapped_requirement",
            "role_proposed": ROLE["source_traceability"], "requirement_review_still_open": True,
        } for name in sorted(unanchored)],
        "independent_review_tasks": _review_scope(p),
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })


def capture(repository, retained, retained_pin, plan, plan_pin, observations):
    value = history.verify(retained, retained_pin, repository, plan, plan_pin, observations)
    result = _project(value)
    gate.require(len(gate.canonical(result)) < gate.MAX_DOC_BYTES, "worklist exceeds limit")
    return result


def verify(report, pin, *inputs):
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs)
    history.same(result, report, "manual worklist does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = commands.add_parser(action)
        for key in ("repository", "history", "history-sha256", "plan", "plan-sha256",
                    "observations", "output"):
            command.add_argument("--" + key, required=True)
        if action == "verify":
            for key in ("report", "report-sha256"):
                command.add_argument("--" + key, required=True)
    a = parser.parse_args(argv)
    try:
        target = history._output(a.output, a.repository, a.observations)
        plan = gate.read_json(a.plan)
        retained = gate.read_json(a.history)
        gate.open_envelope(retained, history.REPORT, a.history_sha256)
        observations = history.read_observations(a.observations, plan, a.plan_sha256)
        inputs = (a.repository, retained, a.history_sha256, plan, a.plan_sha256, observations)
        result = (capture(*inputs) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0 if result["payload"]["latest_observation_complete"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Manual review worklist unavailable; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
