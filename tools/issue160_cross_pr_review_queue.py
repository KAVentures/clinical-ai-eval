"""Private cross-candidate review queue over exact source and test evidence.

A single navigation view joins the existing native test assurance,
whole-candidate changed-test report and capability delta. Every current
requirement remains a review obligation, including those with no selected
source anchors. Historical observations remain historical. Neither a
task ID nor a passing test result authorizes review closure.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_cross_pr_capability_delta as capability
from . import issue160_cross_pr_changed_test_paths as changed
from . import issue160_cross_pr_test_assurance as assurance
from . import issue160_integration_gate as gate
from . import issue160_native_changed_test_evidence as path_evidence
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-cross-pr-review-queue-plan/1"
REPORT = "issue160-cross-pr-review-queue/1"
MAX_TASKS = 120_000
MAX_LINKS = 360_000
PIN_FIELDS = ("test_plan_sha256", "test_assurance_sha256", "changed_tests_sha256",
              "capability_plan_sha256", "capability_delta_sha256")
GROUPS = ("current_requirement", "historical_requirement", "candidate_path",
          "selected_anchor", "test_path_environment", "current_blocker",
          "historical_blocker", "independent_review")
ROLES = {
    "current_requirement": "requirements reviewer",
    "historical_requirement": "requirements reviewer",
    "candidate_path": "source integration reviewer",
    "selected_anchor": "source integration reviewer",
    "test_path_environment": "test evidence reviewer",
    "current_blocker": "integration evidence reviewer",
    "historical_blocker": "integration evidence reviewer",
    "independent_review": "independent institutional reviewer",
}
FLAGS = tuple(sorted(set(assurance.FLAGS) | set(changed.FLAGS) | set(capability.FLAGS) | {
    "current_review_completed", "historical_review_transferred", "task_assignment_established",
    "historical_blocker_independently_resolved", "requirements_closed",
    "clinical_risk_ranked", "test_reruns_authorized",
}))
LIMITATIONS = (
    "The retained test assurance, changed-test report and capability delta must independently reproduce.",
    "Every task is advisory navigation bound to this exact private plan and source/test evidence.",
    "Current requirements, changed paths, selected anchors, test-path environments and blockers have separate denominators.",
    "Selected paths are exact anchors, not inferred implementation coverage; shared references are not additional cases.",
    "Historical-only requirements and blocker labels are retained, never treated as approved removals or resolutions.",
    "Proposed reviewer roles are not assignments or clinical severity rankings.",
    "Passing outcomes do not establish complete selection, actual execution, clinical validity or approval.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(test_plan_pin, test_pin, changed_pin, capability_plan_pin, capability_pin):
    return gate.seal(PLAN, {
        **dict(zip(PIN_FIELDS, [gate._digest(x) for x in
                                (test_plan_pin, test_pin, changed_pin, capability_plan_pin, capability_pin)])),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, (*PIN_FIELDS, "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(*(p[key] for key in PIN_FIELDS)), "review queue plan differs")
    return p


def _header(value, schema, pin, flags):
    p = gate.open_envelope(value, schema, pin)
    gate.require(isinstance(p, dict) and all(key in p for key in
                 ("private_custody_required", "independent_review_required", "closed_requirement_count", *flags)),
                 "invalid retained review input header")
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in flags),
                 "retained review input claims unestablished authority")
    return p


def _preflight(plan, plan_pin, test_plan, test_report, changed_report, cap_plan, cap_report):
    p = check_plan(plan, plan_pin)
    tp = assurance.check_plan(test_plan, p["test_plan_sha256"])
    cp = capability.check_plan(cap_plan, p["capability_plan_sha256"])
    t = _header(test_report, assurance.REPORT, p["test_assurance_sha256"], assurance.FLAGS)
    c = _header(changed_report, changed.SCHEMA, p["changed_tests_sha256"], changed.FLAGS)
    m = _header(cap_report, capability.REPORT, p["capability_delta_sha256"], capability.FLAGS)
    same(t["plan_sha256"], p["test_plan_sha256"], "test assurance plan differs")
    same(c["test_plan_sha256"], p["test_plan_sha256"], "changed-test plan differs")
    same(c["test_assurance_sha256"], p["test_assurance_sha256"], "changed-test assurance pin differs")
    same(m["plan_sha256"], p["capability_plan_sha256"], "capability delta plan differs")
    for key in ("native_plan_sha256", "native_acceptance_sha256"):
        same(tp[key], cp[key], "test and capability native plan or acceptance differs")
        same(t[key], tp[key], "retained test native commitment differs")
        same(m[key], cp[key], "retained capability native commitment differs")
    same(c["native_acceptance_sha256"], t["native_acceptance_sha256"], "changed-test native acceptance differs")
    for field in ("native_acceptance_sha256", "source_handoff_sha256"):
        same(c[field], m[field], "changed-test and capability handoff differs")
    for side in ("previous", "current"):
        identity = t[side + "_identity"]
        same(identity, c[side + "_identity"], "changed-test candidate identity differs")
        same(identity, m[side]["identity"], "capability candidate identity differs")
        same(tp[side], t[side + "_test_descriptor"], "test descriptor differs")
        for field in ("matrix_sha256", "observation_sha256"):
            same(c[side + "_" + field], tp[side][field], "changed-test descriptor differs")
        same(m[side]["matrix_sha256"], cp[side + "_matrix_sha256"], "capability matrix commitment differs")
        same(m[side]["matrix_sha256"], tp[side]["matrix_sha256"], "test and capability matrix differs")
    return p


def _index(rows, key, *, expected=None):
    gate.require(isinstance(rows, list) and len(rows) <= MAX_TASKS, "bounded review subject roster required")
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(isinstance(ident, str) and ident not in result, "duplicate or invalid review subject")
        result[ident] = row
    if expected is not None:
        same(len(result), expected, "review subject denominator differs")
    return result


def _subject_id(pin, group, subject):
    return gate.digest({"review_queue_plan_sha256": pin, "group": group, "subject": subject})


def _task(pin, group, subject, reasons, context):
    gate.require(group in GROUPS and isinstance(subject, dict), "invalid review task subject")
    reasons = sorted(set(reasons))
    gate.require(bool(reasons), "review task requires explicit observation or obligation")
    return {
        "task_id": _subject_id(pin, group, subject), "group": group, "subject": subject,
        "reasons": reasons, "context": context, "role_proposed": ROLES[group],
        "independent_review_required": True, "task_closed": False,
        "historical_approval_transferred": False,
    }


def _requirement_tasks(pin, rows, current_matrix):
    current = _index(current_matrix["payload"]["requirements"], "id",
                     expected=current_matrix["payload"]["requirement_count"])
    tasks = []
    observed = set()
    for ident, row in sorted(rows.items()):
        if row["membership"] == "previous_only":
            gate.require(ident not in current, "historical-only requirement appears in current matrix")
            tasks.append(_task(pin, "historical_requirement", {"requirement_id": ident},
                               ["prior_requirement_not_in_current_mapping", "removal_not_independently_approved"], {
                                   "previous_source_state": row["previous_source_state"],
                                   "previous_selected_paths": row["selected_path_delta"]["previous_only"],
                               }))
            continue
        gate.require(ident in current, "current requirement omitted from native matrix")
        observed.add(ident)
        req = current[ident]
        reasons = ["current_requirement_independent_review"]
        if row["membership"] == "current_only":
            reasons.append("new_requirement_subject")
        if row["metadata_fields_changed_if_retained"]:
            reasons.append("requirement_metadata_changed")
        if row["selected_path_delta"]["current_only"] or row["selected_path_delta"]["previous_only"]:
            reasons.append("selected_path_roster_changed")
        if row["linked_subject_delta"]["current_only"] or row["linked_subject_delta"]["previous_only"]:
            reasons.append("linked_capability_roster_changed")
        if row["retained_paths_changed_at_exact_candidate_path"]:
            reasons.append("retained_selected_path_bytes_changed")
        if row["current_unavailable_selected_paths"]:
            reasons.append("current_selected_source_unavailable")
        if req["source_state"] == "no_selected_source_anchors":
            reasons.append("current_requirement_has_no_selected_source_anchors")
        same(row["current_source_state"], req["source_state"], "current requirement source differs")
        same(row["current_selected_path_count"], req["selected_path_count"], "current selected path count differs")
        tasks.append(_task(pin, "current_requirement", {"requirement_id": ident}, reasons, {
            "source_state": req["source_state"], "mapping_kind": req["mapping_kind"],
            "review_wave": req["review_wave"], "prerequisites": req["prerequisites"],
            "owner_role_proposed": req["owner_role_proposed"], "remaining_gap": req["remaining_gap"],
            "selected_paths": req["selected_paths"], "linked_capability_ids": req["linked_capability_ids"],
            "linked_gate_categories": req["linked_gate_categories"],
            "unavailable_selected_paths": row["current_unavailable_selected_paths"],
            "changed_metadata_fields": row["metadata_fields_changed_if_retained"],
            "selected_path_delta": row["selected_path_delta"],
        }))
    same(sorted(observed), sorted(current), "current requirement task roster differs")
    return tasks


def _candidate_tasks(pin, candidate, artifacts, tests):
    tasks = []
    for path, row in sorted(candidate.items()):
        reasons = ["exact_candidate_path_changed"]
        if row["outside_both_selected_rosters"]:
            reasons.append("outside_both_selected_artifact_rosters")
        if path in tests:
            reasons.append("changed_test_path")
        if row["current_entry"] is None:
            reasons.append("path_removed_from_current_candidate")
        art = artifacts.get(path)
        tasks.append(_task(pin, "candidate_path", {"path": path}, reasons, {
            "change_kind": row["kind"], "previous_entry": row["previous_entry"],
            "current_entry": row["current_entry"],
            "previous_selected": row["previous_selected"], "current_selected": row["current_selected"],
            "previous_requirement_ids": row["previous_requirement_ids"],
            "current_requirement_ids": row["current_requirement_ids"],
            "selected_source_state": None if art is None else art["source_state"],
        }))
    return tasks


def _anchor_tasks(pin, artifacts, candidate):
    tasks = []
    for path, row in sorted(artifacts.items()):
        a, b = row["previous"], row["current"]
        # Exact byte changes have a separate candidate path task. A
        # selected anchor task records the mapping/availability concern,
        # not another independent code-change count.
        reasons = []
        if row["membership"] != "retained":
            reasons.append("selected_artifact_membership_changed")
        if b is not None and b["candidate_state"] != "present":
            reasons.append("current_selected_artifact_unavailable")
        if row["requirement_link_delta"]["previous_only"] or row["requirement_link_delta"]["current_only"]:
            reasons.append("selected_requirement_links_changed")
        if row["capability_link_delta"]["previous_only"] or row["capability_link_delta"]["current_only"]:
            reasons.append("selected_capability_links_changed")
        if not reasons:
            continue
        tasks.append(_task(pin, "selected_anchor", {"path": path}, reasons, {
            "membership": row["membership"], "source_state": row["source_state"],
            "previous_git_entry": None if a is None else a["candidate_entry"],
            "current_git_entry": None if b is None else b["candidate_entry"],
            "previous_requirement_ids": [] if a is None else a["linked_master_requirement_ids"],
            "current_requirement_ids": [] if b is None else b["linked_master_requirement_ids"],
            "requirement_link_delta": row["requirement_link_delta"],
            "capability_link_delta": row["capability_link_delta"],
            "candidate_path_task_exists": path in candidate,
        }))
    return tasks


def _selected_env(path, row, env, version):
    current = row["current_source"]
    if current is None:
        state = "not_selected_in_current_mapping"
    elif env["current_receipt_state"] != "receipt_reconciled":
        state = "receipt_not_available"
    elif current["candidate_source_state"] == "missing":
        state = "path_not_tracked_in_checkout"
    elif current["candidate_source_state"] == "wrong_type":
        state = "tracked_path_wrong_type"
    else:
        gate.require(env["current_counts"] is not None, "present selected test lacks receipt counts")
        state = path_evidence._state(tested._counts(env["current_counts"]))
    return state


def _test_tasks(pin, changed_rows, projection):
    selected = _index(projection["selected_test_path_changes"], "path",
                      expected=projection["selected_test_path_count"])
    global_envs = {row["python_version"]: row for row in projection["environment_changes"]}
    same(list(global_envs), list(tested.VERSIONS), "global test environment roster differs")
    tasks = []
    for path in sorted(set(changed_rows) | set(selected)):
        c, s = changed_rows.get(path), selected.get(path)
        if c is not None:
            same([x["python_version"] for x in c["current"]["environments"]], list(tested.VERSIONS),
                 "changed path environment roster differs")
        if s is not None:
            same([x["python_version"] for x in s["environment_changes"]], list(tested.VERSIONS),
                 "selected path environment roster differs")
        for index, version in enumerate(tested.VERSIONS):
            g = global_envs[version]
            if c is not None:
                x = c["current"]["environments"][index]
                comparison = c["environment_changes"][index]
                state = x["path_observation_state"]
                counts = x["reported_outcome_counts"]
                if s is not None and s["current_source"] is not None:
                    same(counts, s["environment_changes"][index]["current_counts"],
                         "changed and selected test path counts differ")
                requirements = c["current"]["linked_master_requirement_ids"]
                source_state = c["current"]["source_state"]
            else:
                comparison = s["environment_changes"][index]
                # The selected path comparison has count rows but global
                # environment receipt state comes from its own roster.
                state = _selected_env(path, s, {**comparison, **{
                    "current_receipt_state": g["current_receipt_state"]}}, version)
                counts = comparison["current_counts"]
                source = s["current_source"]
                requirements = [] if source is None else source["linked_master_requirement_ids"]
                source_state = None if source is None else source["candidate_source_state"]
            reasons = []
            if c is not None:
                reasons.append("changed_test_path_independent_review")
            if state not in ("passing_outcomes_reported",):
                reasons.append("current_path_observation:" + state)
            if not g["current_required_success_observed"]:
                reasons.append("current_global_job_success_not_observed")
            if comparison["observation_state"] in ("changed_reported_counts", "different_report_formats",
                                                    "no_longer_available", "newly_available"):
                reasons.append("test_count_comparison:" + comparison["observation_state"])
            if not reasons:
                continue
            tasks.append(_task(pin, "test_path_environment", {"path": path, "python_version": version},
                               reasons, {
                                   "current_source_state": source_state, "current_path_observation_state": state,
                                   "current_receipt_state": g["current_receipt_state"],
                                   "current_job_status": g["current_job_status"],
                                   "current_job_conclusion": g["current_job_conclusion"],
                                   "current_required_success_observed": g["current_required_success_observed"],
                                   "current_reported_outcome_counts": counts,
                                   "count_comparison_state": comparison["observation_state"],
                                   "reported_count_delta": comparison["reported_count_delta"],
                                   "current_requirement_ids": requirements,
                                   "in_complete_candidate_test_delta": c is not None,
                                   "in_selected_test_union": s is not None,
                               }))
    return tasks


def _blocker_tasks(pin, t):
    tasks = []
    for origin in ("native", "supplemental"):
        before = t["previous_" + origin + "_blockers"]
        after = t["current_" + origin + "_blockers"]
        gate.require(len(before) == len(set(before)) and len(after) == len(set(after)),
                     "duplicate blocker labels")
        for label in sorted(after):
            tasks.append(_task(pin, "current_blocker", {"origin": origin, "label": label},
                               ["current_blocker_observed"], {"label_also_observed_before": label in before}))
        for label in sorted(set(before) - set(after)):
            tasks.append(_task(pin, "historical_blocker", {"origin": origin, "label": label},
                               ["prior_blocker_label_no_longer_observed", "historical_resolution_not_established"], {
                                   "label_observed_in_current_report": False,
                               }))
    return tasks


def _link_tasks(tasks):
    """Navigation edges only, not a dependency, assignment or closure graph."""
    requirements = {}
    paths = defaultdict(list)
    for task in tasks:
        group, subject = task["group"], task["subject"]
        if group == "current_requirement":
            requirements[subject["requirement_id"]] = task["task_id"]
        elif group in ("candidate_path", "selected_anchor", "test_path_environment"):
            paths[subject["path"]].append(task)
    edges = set()
    for path, rows in sorted(paths.items()):
        source = [r for r in rows if r["group"] == "candidate_path"]
        anchor = [r for r in rows if r["group"] == "selected_anchor"]
        for row in rows:
            ids = row["context"]["current_requirement_ids"]
            for ident in ids:
                gate.require(ident in requirements, "task links to unknown current requirement")
                edges.add((row["task_id"], requirements[ident], "exact_current_requirement_anchor"))
            if row["group"] != "candidate_path":
                for src in source:
                    edges.add((row["task_id"], src["task_id"], "same_exact_candidate_path"))
            if row["group"] == "test_path_environment":
                for a in anchor:
                    edges.add((row["task_id"], a["task_id"], "same_exact_selected_anchor"))
            gate.require(len(edges) <= MAX_LINKS, "review navigation link budget exceeded")
    return [{"from_task_id": x, "to_task_id": y, "relation": z} for x, y, z in sorted(edges)]


def _project(plan_pin, test_report, changed_report, cap_report, current_matrix):
    t, c, m = (x["payload"] for x in (test_report, changed_report, cap_report))
    requirements = _index(m["requirements"], "id")
    artifacts = _index(m["artifacts"], "path")
    candidate = _index(m["candidate_changes"], "path", expected=m["candidate_change_count"])
    tests = _index(c["changed_test_paths"], "path", expected=c["changed_test_path_count"])
    same(sorted(tests), sorted(path for path in candidate if path_evidence._is_test_path(path)),
         "whole-delta test roster differs from complete candidate path roster")
    same(c["candidate_delta_path_count"], len(candidate), "candidate path denominator differs")
    projection = t["test_projection"]["payload"]
    tasks = []
    for rows in (
        _requirement_tasks(plan_pin, requirements, current_matrix),
        _candidate_tasks(plan_pin, candidate, artifacts, tests),
        _anchor_tasks(plan_pin, artifacts, candidate),
        _test_tasks(plan_pin, tests, projection),
        _blocker_tasks(plan_pin, t),
    ):
        tasks.extend(rows)
        gate.require(len(tasks) < MAX_TASKS, "review task budget exceeded")
    tasks.append(_task(plan_pin, "independent_review", {"candidate_pr": t["current_identity"]["pr_number"]},
                       ["current_candidate_requires_independent_source_scientific_and_governance_review"], {
                           "current_identity": t["current_identity"],
                           "current_native_observation_complete": t["current_native_observation_complete"],
                           "current_supplemental_observation_complete": t["current_supplemental_observation_complete"],
                       }))
    tasks.sort(key=lambda row: (GROUPS.index(row["group"]), gate.canonical(row["subject"])))
    ids = {row["task_id"] for row in tasks}
    same(len(ids), len(tasks), "duplicate review task identity")
    counts = Counter(row["group"] for row in tasks)
    same(counts["current_requirement"], current_matrix["payload"]["requirement_count"],
         "current requirement obligation denominator differs")
    same(counts["candidate_path"], len(candidate), "candidate path task denominator differs")
    links = _link_tasks(tasks)
    value = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "test_assurance_sha256": test_report["sha256"],
        "changed_tests_sha256": changed_report["sha256"], "capability_delta_sha256": cap_report["sha256"],
        "native_acceptance_sha256": t["native_acceptance_sha256"],
        "source_handoff_sha256": t["source_handoff_sha256"],
        "previous_identity": t["previous_identity"], "current_identity": t["current_identity"],
        "current_matrix_sha256": current_matrix["sha256"],
        "task_count": len(tasks), "task_group_counts": {group: counts[group] for group in GROUPS},
        "tasks": tasks, "navigation_link_count": len(links), "navigation_links": links,
        "unique_candidate_changed_path_count": len(candidate), "unique_changed_test_path_count": len(tests),
        "current_native_observation_complete": t["current_native_observation_complete"],
        "current_supplemental_observation_complete": t["current_supplemental_observation_complete"],
        "current_native_blockers": t["current_native_blockers"],
        "current_supplemental_blockers": t["current_supplemental_blockers"],
        "all_declared_input_observations_reproduced": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(value)) <= gate.MAX_DOC_BYTES, "review queue exceeds document limit")
    return value


def capture(repository, plan, plan_pin, native_plan, acceptance, handoff, previous_package, current_package,
            previous_test, current_test, test_plan, test_report, changed_report, cap_plan, cap_report,
            *, authorized=False):
    gate.require(authorized is True, "explicit private review queue authorization required")
    p = _preflight(plan, plan_pin, test_plan, test_report, changed_report, cap_plan, cap_report)
    # Changed-test replay already independently verifies the complete test
    # assurance, so it need not be executed a second time here.
    checked = changed.verify(changed_report, p["changed_tests_sha256"],
                             test_report, p["test_assurance_sha256"], repository,
                             test_plan, p["test_plan_sha256"], native_plan, acceptance, handoff,
                             previous_package, current_package, previous_test, current_test,
                             authorized=True)
    observed = capability.verify(cap_report, p["capability_delta_sha256"],
                                 repository, cap_plan, p["capability_plan_sha256"], native_plan,
                                 acceptance, handoff, previous_package, current_package,
                                 previous_test[1], current_test[1], authorized=True)
    return _project(plan_pin, test_report, checked, observed, current_test[1])


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private review queue authorization required")
    gate.open_envelope(report, REPORT, pin)
    value = capture(*inputs, authorized=True)
    same(report, value, "cross-PR review queue does not reproduce")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("repository", "native-plan", "native-acceptance", "handoff",
                 "previous-package", "current-package", "previous-test-directory", "current-test-directory",
                 "test-plan", "test-assurance", "changed-tests", "capability-plan", "capability-delta",
                 "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + name)
    for field in PIN_FIELDS:
        parser.add_argument("--" + field.replace("_", "-"))
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private review queue authorization required")
        locations = (args.repository, args.native_plan, args.native_acceptance, args.handoff,
                     args.previous_package, args.current_package, args.previous_test_directory,
                     args.current_test_directory, args.test_plan, args.test_assurance,
                     args.changed_tests, args.capability_plan, args.capability_delta)
        target = bundle._target(args.output, *[x for x in (*locations, args.plan, args.report) if x is not None])
        pins = [getattr(args, field) for field in PIN_FIELDS]
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in (*locations, args.plan, args.plan_sha256,
                                                               args.report, args.report_sha256)),
                         "freeze requires only independently retained input pins")
            value = freeze(*pins)
        else:
            gate.require(all(locations) and args.plan and args.plan_sha256 and all(x is None for x in pins),
                         "capture and verify require complete private inputs and an exact plan")
            previous = bundle._read_regular(args.previous_package, bundle.MAX_PACKAGE)
            current = bundle._read_regular(args.current_package, bundle.MAX_PACKAGE)
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.native_plan), gate.read_json(args.native_acceptance),
                      gate.read_json(args.handoff), previous, current,
                      assurance._read_side(args.previous_test_directory), assurance._read_side(args.current_test_directory),
                      gate.read_json(args.test_plan), gate.read_json(args.test_assurance), gate.read_json(args.changed_tests),
                      gate.read_json(args.capability_plan), gate.read_json(args.capability_delta))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                value = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verify requires independently pinned report")
                value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("cross-PR review queue refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
