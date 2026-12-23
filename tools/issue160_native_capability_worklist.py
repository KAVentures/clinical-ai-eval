"""Plan explicit requirement review work from the pinned native capability matrix.

The dependency waves are the declared requirement prerequisites, not a
claim that earlier work is completed or that later work is blocked in
the real clinical programme. Rows retain missing and unanchored states,
proposed owners, exact selected tests and native checkout-wide blockers.
The plan never authorizes merges, clinical use or requirement closure.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import sys

from . import issue160_capability_gate as cap
from . import issue160_integration_gate as gate
from . import issue160_master_review_order as order
from . import issue160_master_traceability as trace
from . import issue160_native_capability_matrix as matrix
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-native-capability-review-worklist/1"
SOURCE_ACTIONS = {
    "no_selected_source_anchors": "review_scope_and_identify_missing_evidence",
    "selected_anchors_unavailable": "review_unavailable_selected_anchors",
    "selected_anchors_present_on_base_and_candidate": "review_selected_sources_and_tests",
    "selected_anchors_present_with_candidate_changes": "review_changed_selected_sources_and_tests",
}
GATE_ROLES = {
    "runtime_acceptance": "software acceptance reviewer",
    "independent_security_review": "independent security reviewer",
    "clinical_study": "clinical research reviewer",
    "external_governance": "institutional governance reviewer",
    "integration_review": "source integration reviewer",
    "research_method_review": "research methods reviewer",
}
FLAGS = tuple(sorted(set(matrix.FLAGS) | {
    "prerequisite_completion_established",
    "work_assigned_to_actual_reviewers",
    "review_tasks_executed",
    "clinical_qualification_established",
    "requirements_closed",
}))
LIMITATIONS = (
    "Work items are derived from a complete replayed matrix and its developer-proposed mapping.",
    "Review waves follow declared prerequisites; they are not clinical priorities or a readiness schedule.",
    "A source anchor or passing checkout-wide CI job does not establish per-requirement qualification.",
    "Exact path dependency associations are retained only for source navigation.",
    "Proposed roles are not actual assignments; no reviewer identity or independence is established.",
    "All requirements, source reviews and qualification gates remain open.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(value, pin):
    p = gate.open_envelope(value, matrix.SCHEMA, pin)
    gate.require(p["native_combined_observation_reproduced"] is True
                 and p["all_frozen_requirements_represented"] is True
                 and p["independent_review_required"] is True
                 and p["private_custody_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in matrix.FLAGS),
                 "matrix state or authority differs")
    for field in ("combined_observation_sha256", "master_traceability_sha256",
                  "extended_mapping_sha256", "extended_capability_spec_sha256",
                  "dependency_report_sha256", "source_report_sha256"):
        gate._digest(p[field])
    return p


def _task(pin, kind, subject, role, action, context):
    key = {"matrix_sha256": pin, "kind": kind, "subject": subject}
    return {
        "task_id": gate.digest(key),
        "kind": kind,
        "subject": subject,
        "proposed_role": role,
        "action": action,
        "context": context,
        "independent_review_required": True,
        "task_closed": False,
    }


def _source_tasks(p, pin):
    requirements = matrix._index(p["requirements"], "id")
    same(len(requirements), p["requirement_count"], "matrix requirement denominator differs")
    capabilities = matrix._index(p["capabilities"], "id")
    same(len(capabilities), p["capability_count"], "matrix capability denominator differs")
    artifacts = matrix._index(p["selected_artifacts"], "path")
    same(len(artifacts), p["unique_selected_artifact_count"], "matrix artifact denominator differs")
    branch = matrix._index(p["dependency_proposals"], "dependency_pr")
    same(len(branch), p["declared_dependency_count"], "matrix dependency denominator differs")
    waves = order._waves(requirements)
    wave_by_id = {ident: index for index, wave in enumerate(waves, 1) for ident in wave}
    tasks, requirement_tasks = [], {}
    for ident, row in sorted(requirements.items()):
        trace.identifier(ident)
        gate.require(row["requirement_closed"] is False and row["independent_review_required"] is True,
                     "matrix requirement authority differs")
        same(row["review_wave"], wave_by_id[ident], "matrix review wave differs")
        selected = row["selected_paths"]
        same(len(selected), row["selected_path_count"], "matrix selected path denominator differs")
        gate.require(len(set(selected)) == len(selected) and set(selected) <= set(artifacts),
                     "unknown or duplicate selected path")
        linked = row["linked_capability_ids"]
        gate.require(len(set(linked)) == len(linked) and set(linked) <= set(capabilities),
                     "unknown or duplicate linked capability")
        categories = sorted({category for key in linked for category in capabilities[key]["gate_categories"]})
        same(categories, row["linked_gate_categories"], "matrix gate category roster differs")
        gate.require(set(categories) <= set(cap.GATES), "unsupported qualification category")
        proposal_prs = sorted({ref["dependency_pr"] for path in selected
                               for ref in artifacts[path]["exact_dependency_proposals"]})
        same(proposal_prs, row["exact_path_dependency_prs"], "matrix exact proposal roster differs")
        gate.require(set(proposal_prs) <= set(branch), "matrix proposal subject unknown")
        counts = matrix._path_counts(selected, artifacts)
        for key in counts:
            same(counts[key], row[key], "matrix path counts differ")
        same(row["source_state"], (
            "no_selected_source_anchors" if not selected else
            "selected_anchors_unavailable" if counts["unavailable_anchors"] else
            "selected_anchors_present_with_candidate_changes" if counts["changed_present_anchors"] else
            "selected_anchors_present_on_base_and_candidate"
        ), "matrix source review state differs")
        source_task = _task(pin, "requirement_source", {"requirement_id": ident},
                            row["owner_role_proposed"], SOURCE_ACTIONS[row["source_state"]], {
                                "review_wave": wave_by_id[ident],
                                "prerequisite_requirement_ids": row["prerequisites"],
                                "mapping_kind": row["mapping_kind"],
                                "source_state": row["source_state"],
                                "workflow_proposed": row["workflow_proposed"],
                                "remaining_gap": row["remaining_gap"],
                                "selected_paths": selected,
                                "present_test_anchors": counts["present_test_anchors"],
                                "unavailable_anchors": counts["unavailable_anchors"],
                                "changed_present_anchors": counts["changed_present_anchors"],
                                "exact_path_dependency_prs": proposal_prs,
                            })
        tasks.append(source_task)
        linked_tasks = [source_task["task_id"]]
        for category in categories:
            matching = sorted(key for key in linked if category in capabilities[key]["gate_categories"])
            item = _task(pin, "requirement_qualification", {
                "requirement_id": ident, "gate_category": category,
            }, GATE_ROLES[category], "obtain_independent_scoped_qualification_evidence", {
                "review_wave": wave_by_id[ident],
                "linked_capability_ids": matching,
                "linked_capability_remaining_gates": [
                    {"capability_id": key, "remaining_gate": capabilities[key]["remaining_gate"]}
                    for key in matching
                ],
                "qualification_established": False,
            })
            tasks.append(item)
            linked_tasks.append(item["task_id"])
        requirement_tasks[ident] = linked_tasks
    return tasks, requirements, requirement_tasks, waves, branch


def _global_tasks(p, pin, branch):
    tasks = []
    blockers = p["global_integration_blockers"]
    gate.require(isinstance(blockers, list) and len(set(blockers)) == len(blockers),
                 "duplicate global integration blocker")
    for label in blockers:
        trace.text(label, 8192)
        tasks.append(_task(pin, "checkout_blocker", {"label": label},
                           "integration reviewer", "inspect_exact_checkout_blocker", {
                               "combined_observation_sha256": p["combined_observation_sha256"],
                               "applies_to_entire_checkout": True,
                           }))
    for number, row in sorted(branch.items()):
        tasks.append(_task(pin, "dependency_source_review", {"dependency_pr": number},
                           "source integration reviewer", "review_exact_dependency_proposal", {
                               "head_commit": row["head_commit"],
                               "fork_commit": row["fork_commit"],
                               "all_proposed_paths_match_candidate": row["all_proposed_paths_match_candidate"],
                               "exact_selected_paths": row["exact_selected_paths"],
                               "other_proposed_path_count": row["other_proposed_path_count"],
                               "semantic_review_still_required": True,
                           }))
    for category, role in (
        ("master_requirement_semantics", "requirements reviewer"),
        ("complete_checkout_acceptance", "software integration reviewer"),
        ("independent_clinical_qualification", "clinical research reviewer"),
        ("institutional_security_and_governance", "institutional reviewer"),
        ("live_provider_scope_and_custody", "provider evidence reviewer"),
    ):
        tasks.append(_task(pin, "independent_review_scope", {"scope": category}, role,
                           "obtain_independent_scoped_review", {}))
    return tasks


def _project(value, pin):
    p = _header(value, pin)
    tasks, requirements, requirement_tasks, waves, branch = _source_tasks(p, pin)
    tasks.extend(_global_tasks(p, pin, branch))
    same(len({row["task_id"] for row in tasks}), len(tasks), "duplicate worklist task identity")
    by_id = matrix._index(tasks, "task_id")
    roles = defaultdict(list)
    for task in tasks:
        roles[task["proposed_role"]].append(task["task_id"])
    stages = []
    for number, wave in enumerate(waves, 1):
        ids = [task for ident in wave for task in requirement_tasks[ident]]
        stages.append({
            "review_wave": number,
            "requirement_ids": wave,
            "requirement_count": len(wave),
            "task_ids": ids,
            "task_count": len(ids),
            "prerequisite_completion_established": False,
        })
    global_ids = [row["task_id"] for row in tasks if row["kind"] not in (
        "requirement_source", "requirement_qualification")]
    source_counts = Counter(row["source_state"] for row in requirements.values())
    result = gate.seal(SCHEMA, {
        "matrix_sha256": pin,
        "combined_observation_sha256": p["combined_observation_sha256"],
        "identity": p["identity"],
        "requirement_count": len(requirements),
        "requirement_source_state_counts": {state: source_counts[state] for state in trace.ROW_STATES},
        "tasks": tasks,
        "task_count": len(tasks),
        "task_kind_counts": dict(sorted(Counter(row["kind"] for row in tasks).items())),
        "review_waves": stages,
        "global_review_task_ids": global_ids,
        "global_review_task_count": len(global_ids),
        "proposed_role_groups": [{
            "role": role, "task_ids": ids, "task_count": len(ids),
            "actual_assignment_established": False,
        } for role, ids in sorted(roles.items())],
        "requirement_task_index": [{"requirement_id": ident, "task_ids": ids}
                                   for ident, ids in sorted(requirement_tasks.items())],
        "global_integration_blockers": p["global_integration_blockers"],
        "closed_task_count": 0,
        "closed_requirement_count": 0,
        "native_matrix_replayed": True,
        "independent_review_required": True,
        "private_custody_required": True,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "capability review worklist exceeds limit")
    return result


def capture(value, pin, matrix_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private worklist authorization required")
    result = _project(value, pin)
    matrix.verify(value, pin, *matrix_inputs, authorized=True)
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private worklist authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "capability review worklist does not reproduce")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256",
                    "matrix", "matrix-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = p.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        value = gate.read_json(a.matrix)
        _header(value, a.matrix_sha256)
        raw = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
        inputs = (value, a.matrix_sha256, (a.repository, raw, a.manifest_sha256, a.package_sha256))
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs,
                         authorized=a.confirm_private_custody))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Native capability review worklist unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
