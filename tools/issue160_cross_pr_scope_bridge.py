"""Bridge exact source-proposal, provider-scope and test/capability review obligations.

Stage A only. All three native views must independently reproduce against
the same frozen candidate identities, source handoff and original private
inputs. Provider omissions and changes never resolve source obligations.
Exact-path links are navigation, not coverage or evidence of approval.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import issue160_cross_pr_native_acceptance as native
from . import issue160_cross_pr_provider_review as provider
from . import issue160_cross_pr_review_queue as queue
from . import issue160_cross_pr_review_worklist as source
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-cross-pr-scope-bridge-plan/1"
REPORT = "issue160-cross-pr-scope-bridge/1"
PIN_FIELDS = ("queue_plan_sha256", "queue_sha256", "provider_plan_sha256",
              "provider_review_sha256", "source_worklist_sha256")
MAX_SUBJECTS = 120_000
MAX_LINKS = 360_000
GROUPS = ("provider_subject", "source_branch", "source_proposal", "provider_blocker")
FLAGS = tuple(sorted(set(queue.FLAGS) | set(provider.FLAGS) | set(source.FLAGS) | {
    "provider_scope_approved", "source_proposals_resolved", "source_proposals_covered_by_ci",
    "all_review_obligations_completed", "historical_source_review_transferred",
    "historical_provider_approval_transferred", "provider_source_equivalence_established",
    "review_task_assignment_established",
}))
LIMITATIONS = (
    "The retained queue, source worklist and provider review must independently reproduce.",
    "Provider observations describe frozen historical exports, not live or authenticated provider state.",
    "A declared dependency remains a source-review obligation even if provider metadata is absent, changed or closed.",
    "An unclassified open PR is not assumed to be a dependency, irrelevant, or approved.",
    "Each scoped proposal reference is distinct; exact paths shared across branches are not independent code changes.",
    "Links to source tasks and queue tasks are exact navigation only, not inferred test coverage or review closure.",
    "The same blocker label in different candidates is not necessarily the same obligation.",
    "No review, requirement, merge, rerun, deployment or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(queue_plan_pin, queue_pin, provider_plan_pin, provider_pin, source_pin):
    return gate.seal(PLAN, {
        **dict(zip(PIN_FIELDS, [gate._digest(x) for x in
                                (queue_plan_pin, queue_pin, provider_plan_pin, provider_pin, source_pin)])),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, (*PIN_FIELDS, "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(*(p[k] for k in PIN_FIELDS)), "scope bridge plan differs")
    return p


def _index(rows, key, *, expected=None):
    gate.require(isinstance(rows, list) and len(rows) <= MAX_SUBJECTS, "bounded subject roster required")
    result = {}
    for row in rows:
        ident = row[key]
        gate.require(type(ident) in (str, int) and ident not in result, "duplicate or invalid subject identity")
        result[ident] = row
    if expected is not None:
        same(len(result), expected, "subject denominator differs")
    return result


def _source_header(value, pin):
    p = queue._header(value, source.SCHEMA, pin, source.FLAGS)
    gate.require(type(p["closed_dependency_count"]) is int and p["closed_dependency_count"] == 0,
                 "source worklist claims dependency closure")
    return p


def _preflight(plan, plan_pin, q_inputs, retained_queue, provider_plan, provider_report, source_report):
    p = check_plan(plan, plan_pin)
    gate.require(isinstance(q_inputs, (tuple, list)) and len(q_inputs) == 15,
                 "exact queue inputs required")
    repo, qp, qpin, np, acceptance, handoff, old, new, left, right, tp, tr, cr, cp, cd = q_inputs
    same(qpin, p["queue_plan_sha256"], "queue plan pin differs")
    queue._preflight(qp, qpin, tp, tr, cr, cp, cd)
    q = queue._header(retained_queue, queue.REPORT, p["queue_sha256"], queue.FLAGS)
    s = _source_header(source_report, p["source_worklist_sha256"])
    pr = queue._header(provider_report, provider.REPORT, p["provider_review_sha256"], provider.FLAGS)
    pp = provider.check_plan(provider_plan, p["provider_plan_sha256"])
    same(q["plan_sha256"], qpin, "retained queue plan differs")
    same(pr["plan_sha256"], p["provider_plan_sha256"], "retained provider plan differs")
    same(pp["native_acceptance_sha256"], q["native_acceptance_sha256"], "native acceptance differs")
    same(pr["native_acceptance_sha256"], q["native_acceptance_sha256"], "provider native acceptance differs")
    same(pr["native_plan_sha256"], pp["native_plan_sha256"], "provider native plan differs")
    same(s["handoff_sha256"], q["source_handoff_sha256"], "source worklist handoff differs")
    same(pr["source_handoff_sha256"], s["handoff_sha256"], "provider source handoff differs")
    gate.open_envelope(acceptance, native.REPORT, q["native_acceptance_sha256"])
    preflight = native._preflight(np, pp["native_plan_sha256"], handoff, old, new)
    _, descriptions, rosters = preflight
    for side, desc in zip(("previous", "current"), descriptions):
        same(q[side + "_identity"], desc["identity"], "queue candidate identity differs")
        same(pr[side]["identity"], desc["identity"], "provider candidate identity differs")
        same(pr[side]["source_roster_sha256"], desc["dependency_roster_sha256"],
             "provider source roster differs")
        same(s[side], handoff["payload"][side], "source handoff scope differs")
        same(s[side]["roster_sha256"], desc["dependency_roster_sha256"], "source roster differs")
        same(s[side]["pr"], desc["identity"]["pr_number"], "source candidate PR differs")
    gate.require(q["all_declared_input_observations_reproduced"] is True
                 and pr["native_acceptance_reproduced"] is True
                 and pr["both_provider_observations_reproduced"] is True,
                 "retained native reproduction state differs")
    return p, descriptions, rosters


def _id(pin, group, subject):
    gate.require(group in GROUPS, "unknown bridge subject group")
    return gate.digest({"scope_bridge_plan_sha256": pin, "group": group, "subject": subject})


def _subject(pin, group, subject, reasons, context):
    reasons = sorted(set(reasons))
    gate.require(bool(reasons), "review subject requires explicit reason")
    return {"subject_id": _id(pin, group, subject), "group": group, "subject": subject,
            "reasons": reasons, "context": context, "independent_review_required": True,
            "subject_closed": False, "historical_approval_transferred": False}


def _queue_index(q):
    tasks = _index(q["tasks"], "task_id", expected=q["task_count"])
    paths = defaultdict(list)
    blockers = {}
    for ident, task in tasks.items():
        same(ident, queue._subject_id(q["plan_sha256"], task["group"], task["subject"]), "queue task identity differs")
        if task["group"] in ("candidate_path", "selected_anchor", "test_path_environment"):
            paths[task["subject"]["path"]].append(ident)
        elif task["group"] in ("current_blocker", "historical_blocker"):
            k = (task["group"], task["subject"]["origin"], task["subject"]["label"])
            gate.require(k not in blockers, "duplicate queue blocker task")
            blockers[k] = ident
    return tasks, paths, blockers


def _provider_subjects(pin, p, branches):
    rows = _index(p["pr_subjects"], "number", expected=p["distinct_pr_count"])
    result = []
    transitions = Counter()
    for n, row in sorted(rows.items()):
        gate.require(type(n) is int and n > 0, "invalid provider subject number")
        a, b = row["previous_role"], row["current_role"]
        gate.require(a in provider.ROLES and b in provider.ROLES and
                     (a != "not_observed" or b != "not_observed"), "invalid provider role transition")
        transitions[a, b] += 1
        branch = branches.get(n)
        for side, role in (("previous", a), ("current", b)):
            observed = row[side]
            same(observed is None, role == "not_observed", "provider subject availability differs")
            declared = branch is not None and branch[side] is not None
            same(role == "declared_dependency", declared, "provider declared role and source roster differ")
            if observed is not None:
                same(observed["number"], n, "provider subject number differs")
                same(observed["role"], role, "provider subject role differs")
                if declared:
                    frozen = observed["frozen_dependency"]
                    scope = branch[side]
                    same(frozen["base_commit"], scope["declared_base_commit"], "declared base differs")
                    same(frozen["head_commit"], scope["head_commit"], "declared head differs")
        reasons = ["provider_subject_independent_scope_review"]
        if a != b:
            reasons.append("provider_role_changed")
        if b == "unclassified_open":
            reasons.append("current_open_pr_not_classified_by_frozen_roster")
        if b == "not_observed":
            reasons.append("previous_subject_not_observed_in_current_scope")
        if row["prior_declared_dependency_no_longer_declared"]:
            reasons.append("prior_declared_dependency_requires_preservation_review")
        if row["prior_candidate_now_dependency"]:
            reasons.append("prior_candidate_now_current_dependency")
        current = row["current"]
        if current is not None and not current["exact_scope_metadata_observed"]:
            reasons.append("current_exact_scope_metadata_not_observed")
        result.append(_subject(pin, "provider_subject", {"pr_number": n}, reasons, {
            "previous_role": a, "current_role": b, "metadata_changes": row["metadata_changes"],
            "frozen_dependency_fields_changed_if_both_declared":
                row["frozen_dependency_fields_changed_if_both_declared"],
            "previous_scope_blockers": None if row["previous"] is None else row["previous"]["scope_blockers"],
            "current_scope_blockers": None if current is None else current["scope_blockers"],
            "current_exact_scope_metadata_observed": None if current is None else current["exact_scope_metadata_observed"],
            "source_branch_row_id": None if branch is None else branch["row_id"],
        }))
    same(p["role_transitions"], [{"previous": a, "current": b, "count": transitions[a, b]}
                                 for a in provider.ROLES for b in provider.ROLES],
         "provider role transition denominator differs")
    gate.require(set(branches) <= set(rows), "declared source branch omitted from provider scope")
    return result


def _branch_subjects(pin, branches, providers):
    result = []
    by_number = {row["subject"]["pr_number"]: row for row in providers}
    for n, row in sorted(branches.items()):
        a, b = row["previous"], row["current"]
        expected = "retained" if a is not None and b is not None else "previous_only" if a is not None else "current_only"
        gate.require(a is not None or b is not None, "empty source branch subject")
        same(row["roster_state"], expected, "source branch membership differs")
        reasons = ["independent_dependency_branch_review"]
        if a is None:
            reasons.append("new_declared_dependency")
        if b is None:
            reasons.append("prior_dependency_absent_from_current_roster")
        if b is not None and b["empty_proposal"]:
            reasons.append("empty_current_proposal_not_preservation_evidence")
        if b is not None and b["specific_path_task_count"]:
            reasons.append("current_specific_source_tasks_exist")
        result.append(_subject(pin, "source_branch", {"pr_number": n}, reasons, {
            "source_branch_row_id": row["row_id"], "roster_state": expected,
            "previous": a, "current": b, "previous_path_count": row["previous_path_count"],
            "current_path_count": row["current_path_count"], "union_path_count": row["union_path_count"],
            "provider_subject_id": by_number[n]["subject_id"],
        }))
    return result


def _proposal_subjects(pin, branches, paths, candidate):
    result = []
    references = defaultdict(list)
    total = 0
    for n, branch in sorted(branches.items()):
        rows = _index(branch["paths"], "path", expected=branch["union_path_count"])
        total += len(rows)
        gate.require(total <= MAX_SUBJECTS, "proposal subject budget exceeded")
        for path, row in sorted(rows.items()):
            same(row["dependency_pr"], n, "proposal branch number differs")
            a, b = row["previous_proposal"], row["current_proposal"]
            gate.require(a is not None or b is not None, "empty proposal subject")
            reasons = ["independent_scoped_proposal_review"]
            if row["proposal_state"] != "same_entries":
                reasons.append("proposal_scope_or_entries_changed:" + row["proposal_state"])
            if b is None:
                reasons.append("previous_proposal_absent_from_current_scope")
            elif b["candidate_state"] != "matches_proposal":
                reasons.append("current_candidate_does_not_exactly_match_proposal")
            if row["current_link"]["path_task_id"] is not None:
                reasons.append("current_specific_source_review_task")
            delta = candidate.get(path)
            same(row["candidate_delta_row_id"], None if delta is None else delta["row_id"],
                 "proposal candidate delta identity differs")
            if delta is not None:
                reasons.append("exact_candidate_path_changed")
                references[path].append(row["row_id"])
            task = _subject(pin, "source_proposal", {"pr_number": n, "path": path}, reasons, {
                "source_proposal_row_id": row["row_id"], "source_branch_row_id": branch["row_id"],
                "proposal_state": row["proposal_state"], "task_link_state": row["task_link_state"],
                "previous_proposal": a, "current_proposal": b,
                "previous_source_task_link": row["previous_link"], "current_source_task_link": row["current_link"],
                "candidate_delta_row_id": row["candidate_delta_row_id"],
                "exact_queue_path_task_ids": sorted(paths.get(path, [])),
            })
            result.append(task)
        same(sum(row["previous_proposal"] is not None for row in rows.values()), branch["previous_path_count"],
             "previous scoped proposal denominator differs")
        same(sum(row["current_proposal"] is not None for row in rows.values()), branch["current_path_count"],
             "current scoped proposal denominator differs")
    for path, row in candidate.items():
        same(sorted(references.get(path, [])), sorted(ref["proposal_row_id"] for ref in row["proposal_links"]),
             "candidate source proposal references differ")
    return result


def _blocker_subjects(pin, p, q, blocker_tasks):
    result = []
    native = {}
    for side in ("previous", "current"):
        rows = p[side]["observed_blockers"]
        keys = {(r["origin"], r["label"]) for r in rows}
        same(len(keys), len(rows), "duplicate provider review blocker")
        native[side] = {label for origin, label in keys if origin == "combined"}
        gate.require(all(origin in ("combined", "provider_metadata") for origin, _ in keys), "unknown blocker origin")
    same(sorted(native["current"]), sorted(q["current_native_blockers"]), "current combined blocker roster differs")
    old = {r["label"] for r in p["previous"]["observed_blockers"] if r["origin"] == "provider_metadata"}
    new = {r["label"] for r in p["current"]["observed_blockers"] if r["origin"] == "provider_metadata"}
    for label in sorted(old | new):
        state = "current_observed" if label in new else "historical_only"
        reasons = ["provider_metadata_blocker_review" if state == "current_observed"
                   else "previous_provider_blocker_not_observed_now_not_resolved"]
        result.append(_subject(pin, "provider_blocker", {"label": label, "state": state}, reasons, {
            "previous_label_observed": label in old, "current_label_observed": label in new,
            "historical_resolution_established": False,
        }))
    # Combined blockers already have queue tasks. Retain the exact cross-
    # view correspondence, not duplicate them as provider-only subjects.
    correspondence = []
    for label in sorted(native["previous"] | native["current"]):
        group = "current_blocker" if label in native["current"] else "historical_blocker"
        key = (group, "native", label)
        gate.require(key in blocker_tasks, "combined blocker lacks exact queue task")
        correspondence.append({"label": label, "queue_task_id": blocker_tasks[key],
                               "previous_observed": label in native["previous"],
                               "current_observed": label in native["current"]})
    return result, correspondence


def _links(subjects, q_tasks):
    provider_ids = {}
    branch_ids = {}
    for row in subjects:
        if row["group"] == "provider_subject":
            provider_ids[row["subject"]["pr_number"]] = row["subject_id"]
        elif row["group"] == "source_branch":
            branch_ids[row["subject"]["pr_number"]] = row["subject_id"]
    edges = set()
    for row in subjects:
        group, ident, context = row["group"], row["subject_id"], row["context"]
        if group == "source_branch":
            edges.add((ident, provider_ids[row["subject"]["pr_number"]], "same_pr_provider_subject"))
        elif group == "source_proposal":
            edges.add((ident, branch_ids[row["subject"]["pr_number"]], "same_declared_branch"))
            for task in context["exact_queue_path_task_ids"]:
                gate.require(task in q_tasks, "proposal links to unknown queue task")
                same(q_tasks[task]["subject"]["path"], row["subject"]["path"], "proposal queue path differs")
                edges.add((ident, task, "same_exact_queue_path"))
        gate.require(len(edges) <= MAX_LINKS, "scope bridge link budget exceeded")
    return [{"from_subject_id": a, "to_id": b, "relation": rel} for a, b, rel in sorted(edges)]


def _project(plan_pin, retained_queue, provider_report, source_report):
    q, p, s = (value["payload"] for value in (retained_queue, provider_report, source_report))
    q_tasks, paths, blocker_tasks = _queue_index(q)
    branches = _index(s["branches"], "dependency_pr", expected=s["branch_count"])
    delta = _index(s["candidate_changes"], "path", expected=s["candidate_delta_count"])
    candidate_tasks = {row["subject"]["path"]: row for row in q_tasks.values() if row["group"] == "candidate_path"}
    same(sorted(candidate_tasks), sorted(delta), "queue candidate path and source delta differ")
    for path, row in delta.items():
        ctx = candidate_tasks[path]["context"]
        for key in ("previous_entry", "current_entry"):
            same(row[key], ctx[key], "source delta and queue entry differ")
        same(row["change_kind"], ctx["change_kind"], "source delta and queue change kind differs")
    providers = _provider_subjects(plan_pin, p, branches)
    source_branches = _branch_subjects(plan_pin, branches, providers)
    proposals = _proposal_subjects(plan_pin, branches, paths, delta)
    blockers, combined = _blocker_subjects(plan_pin, p, q, blocker_tasks)
    same(len(proposals), s["proposal_union_path_reference_count"], "proposal union denominator differs")
    subjects = providers + source_branches + proposals + blockers
    gate.require(len(subjects) <= MAX_SUBJECTS, "scope bridge subject budget exceeded")
    subjects.sort(key=lambda row: (GROUPS.index(row["group"]), gate.canonical(row["subject"])))
    ids = {row["subject_id"] for row in subjects}
    same(len(ids), len(subjects), "duplicate bridge subject identity")
    gate.require(not ids.intersection(q_tasks), "bridge and queue task IDs collide")
    counts = Counter(row["group"] for row in subjects)
    edges = _links(subjects, q_tasks)
    unique_paths = {row["subject"]["path"] for row in proposals}
    linked_paths = {row["subject"]["path"] for row in proposals if row["context"]["exact_queue_path_task_ids"]}
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "queue_sha256": retained_queue["sha256"],
        "provider_review_sha256": provider_report["sha256"], "source_worklist_sha256": source_report["sha256"],
        "native_acceptance_sha256": q["native_acceptance_sha256"],
        "source_handoff_sha256": q["source_handoff_sha256"],
        "previous_identity": q["previous_identity"], "current_identity": q["current_identity"],
        "queue_task_count": len(q_tasks), "subject_count": len(subjects),
        "subject_group_counts": {group: counts[group] for group in GROUPS},
        "subjects": subjects, "navigation_link_count": len(edges), "navigation_links": edges,
        "unique_proposal_path_count": len(unique_paths),
        "scoped_proposal_reference_count": len(proposals),
        "unique_proposal_paths_with_queue_navigation_count": len(linked_paths),
        "unique_candidate_changed_path_count": len(delta),
        "combined_blocker_queue_correspondence": combined,
        "current_provider_metadata_blocker_count": sum(row["context"]["current_label_observed"] for row in blockers),
        "current_unclassified_open_pr_count": sum(row["context"]["current_role"] == "unclassified_open" for row in providers),
        "current_declared_scope_metadata_matches_export": p["current"]["declared_provider_scope_metadata_matches_export"],
        "native_queue_reproduced": True, "native_source_worklist_reproduced": True,
        "native_provider_review_reproduced": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "scope bridge report exceeds document limit")
    return result


def capture(plan, plan_pin, q_inputs, retained_queue, provider_plan, provider_report, source_report,
            previous_provider, current_provider, *, authorized=False):
    gate.require(authorized is True, "explicit private scope bridge authorization required")
    p, descriptions, rosters = _preflight(plan, plan_pin, q_inputs, retained_queue,
                                          provider_plan, provider_report, source_report)
    repo, qp, qpin, np, acceptance, handoff, old, new, *_ = q_inputs
    # Reject incompatible provider triples before the more expensive queue replay.
    checked_provider = provider.verify(provider_report, p["provider_review_sha256"],
                                       repo, provider_plan, p["provider_plan_sha256"], np, acceptance,
                                       handoff, old, new, previous_provider, current_provider, authorized=True)
    checked_source = source.verify(source_report, p["source_worklist_sha256"],
                                   handoff, handoff["sha256"], repo,
                                   rosters[0], descriptions[0]["dependency_roster_sha256"],
                                   rosters[1], descriptions[1]["dependency_roster_sha256"], authorized=True)
    checked_queue = queue.verify(retained_queue, p["queue_sha256"], *q_inputs, authorized=True)
    return _project(plan_pin, checked_queue, checked_provider, checked_source)


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private scope bridge authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "cross-PR scope bridge does not reproduce")
    return result


# A separate local descriptor avoids a long command line and records only
# absolute paths to existing private documents. Digests live in the
# independently retained plans, never inferred from descriptor paths.
INPUT_FIELDS = ("repository", "queue_plan", "queue_plan_sha256", "native_plan", "native_acceptance",
                "handoff", "previous_package", "current_package", "previous_test_directory",
                "current_test_directory", "test_plan", "test_assurance", "changed_tests",
                "capability_plan", "capability_delta", "queue", "provider_plan", "provider_review",
                "source_worklist", "previous_provider_plan", "previous_provider_observation",
                "previous_provider_export", "current_provider_plan", "current_provider_observation",
                "current_provider_export")


def _descriptor(value):
    gate.fields(value, INPUT_FIELDS)
    for name in INPUT_FIELDS:
        if name == "queue_plan_sha256":
            gate._digest(value[name])
        else:
            gate.require(isinstance(value[name], str) and Path(value[name]).is_absolute(),
                         "absolute private descriptor path required")
    return value


def _inputs(d):
    old = bundle._read_regular(d["previous_package"], min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES))
    new = bundle._read_regular(d["current_package"], min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES-len(old)))
    def read(name):
        return gate.read_json(d[name])
    q_inputs = (d["repository"], read("queue_plan"), d["queue_plan_sha256"], read("native_plan"),
                read("native_acceptance"), read("handoff"), old, new,
                queue.assurance._read_side(d["previous_test_directory"]),
                queue.assurance._read_side(d["current_test_directory"]), read("test_plan"),
                read("test_assurance"), read("changed_tests"), read("capability_plan"), read("capability_delta"))
    return (q_inputs, read("queue"), read("provider_plan"), read("provider_review"), read("source_worklist"),
            tuple(read("previous_provider_" + key) for key in ("plan", "observation", "export")),
            tuple(read("current_provider_" + key) for key in ("plan", "observation", "export")))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for key in ("inputs", "plan", "plan-sha256", "report", "report-sha256"):
        parser.add_argument("--" + key)
    for name in PIN_FIELDS:
        parser.add_argument("--" + name.replace("_", "-"))
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private scope bridge authorization required")
        pins = [getattr(args, name) for name in PIN_FIELDS]
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in
                         (args.inputs, args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only independently retained pins")
            target = bundle._target(args.output)
            result = freeze(*pins)
        else:
            gate.require(args.inputs and args.plan and args.plan_sha256 and all(x is None for x in pins),
                         "capture and verify require exact descriptor and plan")
            d = _descriptor(gate.read_json(args.inputs))
            protected = [d[key] for key in INPUT_FIELDS if key != "queue_plan_sha256"]
            protected += [args.inputs, args.plan] + ([args.report] if args.report is not None else [])
            target = bundle._target(args.output, *protected)
            inputs = (gate.read_json(args.plan), args.plan_sha256, *_inputs(d))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verify requires independent report pin")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("cross-PR scope bridge refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
