"""Explicit bounded review packets from the joined cross-candidate obligations.

Selections are operator supplied. No priority score, inferred coverage,
review assignment, or closure is computed. A retained-document check
does not reproduce native source/provider/test evidence; the separate
native replay entry point does so using the exact bridge verifier.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_cross_pr_review_queue as queue
from . import issue160_cross_pr_review_queue_directory as queue_directory
from . import issue160_cross_pr_scope_bridge as bridge
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-cross-pr-review-selection-plan/1"
REPORT = "issue160-cross-pr-review-selection/1"
REPLAY = "issue160-cross-pr-review-selection-native-replay/1"
MAX_SELECTION = 128
MAX_REASON_BYTES = 1024
MAX_LINKS = 25_000
KINDS = ("queue_task", "scope_subject")
FLAGS = tuple(sorted(set(queue.FLAGS) | set(bridge.FLAGS) | {
    "selection_approved_by_software", "review_assignment_established", "selection_complete_for_release",
    "omitted_obligations_resolved", "independent_review_completed", "review_packet_safe_to_disclose",
    "selection_coverage_established", "all_linked_obligations_selected",
}))
LIMITATIONS = (
    "Only exact explicitly selected task or subject IDs are included; linked but unselected IDs are boundary references.",
    "All unselected obligations remain open, including those outside the selected review packet.",
    "The retained-document verifier checks independently pinned derived reports and their exact navigation, not original native evidence.",
    "The separate native replay entry point independently reproduces the bridge, queue, provider and source evidence.",
    "Task and subject counts are navigation denominators, not clinical cases or implementation coverage.",
    "Operator reasons are retained as unverified statements; this tool does not assign reviewers or approve a selection.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _reason(value):
    gate.require(isinstance(value, str) and value.strip() == value and bool(value),
                 "nonempty trimmed operator reason required")
    gate.require(len(value.encode("utf-8")) <= MAX_REASON_BYTES
                 and not any(ord(c) < 32 or ord(c) == 127 for c in value),
                 "operator reason exceeds bounds or contains controls")
    return value


def _selection(rows):
    gate.require(isinstance(rows, list) and 0 < len(rows) <= MAX_SELECTION,
                 "bounded nonempty explicit selection required")
    ids = set()
    result = []
    for row in rows:
        gate.fields(row, ("kind", "id", "reason"))
        kind = row["kind"]
        gate.require(kind in KINDS, "unknown selection kind")
        ident = gate._digest(row["id"])
        gate.require((kind, ident) not in ids, "duplicate selected obligation")
        ids.add((kind, ident))
        result.append({"kind": kind, "id": ident, "reason": _reason(row["reason"])})
    return sorted(result, key=lambda row: (KINDS.index(row["kind"]), row["id"]))


def _bridge_scope(value, pin, q, qpin):
    p = queue._header(value, bridge.REPORT, pin, bridge.FLAGS)
    gate.require(type(p["closed_dependency_count"]) is int and p["closed_dependency_count"] == 0,
                 "retained scope bridge claims dependency closure")
    gate.require(p["native_queue_reproduced"] is True and p["native_source_worklist_reproduced"] is True
                 and p["native_provider_review_reproduced"] is True, "retained scope replay state differs")
    same(p["queue_sha256"], qpin, "retained scope bridge queue commitment differs")
    for key in ("native_acceptance_sha256", "source_handoff_sha256", "previous_identity", "current_identity"):
        same(p[key], q[key], "retained scope bridge and queue identity differs")
    same(p["queue_task_count"], q["task_count"], "retained queue task denominator differs")
    rows = bridge._index(p["subjects"], "subject_id", expected=p["subject_count"])
    counts = Counter()
    for ident, row in rows.items():
        gate.fields(row, ("subject_id", "group", "subject", "reasons", "context",
                          "independent_review_required", "subject_closed", "historical_approval_transferred"))
        group = row["group"]
        gate.require(group in bridge.GROUPS, "unknown scope subject group")
        same(ident, bridge._id(p["plan_sha256"], group, row["subject"]), "scope subject identity differs")
        gate.require(row["independent_review_required"] is True and row["subject_closed"] is False
                     and row["historical_approval_transferred"] is False,
                     "scope subject claims unestablished authority")
        reasons = row["reasons"]
        gate.require(isinstance(reasons, list) and bool(reasons)
                     and all(isinstance(reason, str) and reason for reason in reasons),
                     "invalid scope subject reason roster")
        same(reasons, sorted(set(reasons)), "noncanonical scope subject reasons")
        counts[group] += 1
    same(p["subject_group_counts"], {group: counts[group] for group in bridge.GROUPS},
         "scope subject group denominator differs")
    same(p["subjects"], sorted(p["subjects"], key=lambda row: (
        bridge.GROUPS.index(row["group"]), gate.canonical(row["subject"]))),
         "noncanonical scope subject order")
    q_tasks = {row["task_id"]: row for row in q["tasks"]}
    gate.require(not set(rows).intersection(q_tasks), "retained task and subject identity collision")
    links = p["navigation_links"]
    gate.require(isinstance(links, list) and len(links) <= bridge.MAX_LINKS,
                 "bounded scope navigation roster required")
    same(len(links), p["navigation_link_count"], "scope navigation denominator differs")
    same(links, bridge._links(p["subjects"], q_tasks), "scope navigation does not reproduce")
    all_ids = set(rows) | set(q_tasks)
    for row in links:
        gate.fields(row, ("from_subject_id", "to_id", "relation"))
        gate.require(row["from_subject_id"] in rows and row["to_id"] in all_ids
                     and row["from_subject_id"] != row["to_id"], "scope navigation references unknown subject")
    return p


def _views(q_value, qpin, b_value, bpin):
    q = queue_directory._validate(q_value, qpin)
    b = _bridge_scope(b_value, bpin, q, qpin)
    return q, b


def freeze(q_value, qpin, b_value, bpin, selection, *, authorized=False):
    gate.require(authorized is True, "explicit private review selection authorization required")
    q, b = _views(q_value, qpin, b_value, bpin)
    chosen = _selection(selection)
    indexes = {"queue_task": {row["task_id"]: row for row in q["tasks"]},
               "scope_subject": {row["subject_id"]: row for row in b["subjects"]}}
    for row in chosen:
        gate.require(row["id"] in indexes[row["kind"]], "selected obligation not present in retained roster")
    return gate.seal(PLAN, {
        "queue_sha256": qpin, "scope_bridge_sha256": bpin,
        "queue_plan_sha256": q["plan_sha256"], "scope_bridge_plan_sha256": b["plan_sha256"],
        "previous_identity": q["previous_identity"], "current_identity": q["current_identity"],
        "selected_obligations": chosen, "selection_count": len(chosen),
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def _plan(value, pin, q_value, b_value):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(q_value, p["queue_sha256"], b_value, p["scope_bridge_sha256"],
                       p["selected_obligations"], authorized=True), "review selection plan differs")
    return p


def _endpoints(q, b):
    """One exact navigation edge roster with explicit endpoint namespaces."""
    q_ids = {row["task_id"] for row in q["tasks"]}
    b_ids = {row["subject_id"] for row in b["subjects"]}
    for row in q["navigation_links"]:
        yield ("queue_task", row["from_task_id"], "queue_task", row["to_task_id"], row["relation"])
    for row in b["navigation_links"]:
        target = row["to_id"]
        gate.require(target in q_ids or target in b_ids, "unknown scope navigation endpoint")
        yield ("scope_subject", row["from_subject_id"],
               "queue_task" if target in q_ids else "scope_subject", target, row["relation"])
    # Native combined blockers appear in the queue, not as duplicate
    # bridge subjects. Their correspondence remains in the retained bridge;
    # selection never creates a new subject for such a blocker.


def _packet(p, plan_pin, q, b):
    indexes = {
        "queue_task": {row["task_id"]: row for row in q["tasks"]},
        "scope_subject": {row["subject_id"]: row for row in b["subjects"]},
    }
    groups = {"queue_task": queue.GROUPS, "scope_subject": bridge.GROUPS}
    picked = {(row["kind"], row["id"]): row for row in p["selected_obligations"]}
    selected = []
    chosen_counts = Counter()
    for row in p["selected_obligations"]:
        kind, ident = row["kind"], row["id"]
        obligation = indexes[kind][ident]
        chosen_counts[kind, obligation["group"]] += 1
        selected.append({"kind": kind, "id": ident, "group": obligation["group"],
                         "operator_reason": row["reason"], "obligation": obligation,
                         "obligation_sha256": gate.digest(obligation),
                         "review_completed": False, "actual_reviewer_assigned": False})
    summaries = []
    for kind in KINDS:
        counts = Counter(row["group"] for row in indexes[kind].values())
        for group in groups[kind]:
            total, count = counts[group], chosen_counts[kind, group]
            gate.require(0 <= count <= total, "selection denominator differs")
            summaries.append({"kind": kind, "group": group, "total_obligations": total,
                              "selected_obligations": count, "not_selected_obligations": total-count})
    # One-hop boundary only. Do not copy or automatically select the
    # omitted obligation's private context, and never silently truncate.
    internal, boundary = [], []
    seen = set()
    for edge in _endpoints(q, b):
        a, x, z, y, relation = edge
        left, right = (a, x) in picked, (z, y) in picked
        if not (left or right):
            continue
        gate.require(edge not in seen, "duplicate retained navigation edge")
        seen.add(edge)
        gate.require(len(seen) <= MAX_LINKS, "selection navigation budget exceeded")
        record = {"from_kind": a, "from_id": x, "to_kind": z, "to_id": y, "relation": relation,
                  "from_selected": left, "to_selected": right}
        (internal if left and right else boundary).append(record)
    def key(row):
        return (row["from_kind"], row["from_id"], row["to_kind"], row["to_id"], row["relation"])
    internal.sort(key=key)
    boundary.sort(key=key)
    omitted_context = {(r["to_kind"], r["to_id"]) if r["from_selected"] else
                       (r["from_kind"], r["from_id"]) for r in boundary}
    same(sum(row["selected_obligations"] for row in summaries), len(selected), "selected denominator differs")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "queue_sha256": p["queue_sha256"], "scope_bridge_sha256": p["scope_bridge_sha256"],
        "previous_identity": p["previous_identity"], "current_identity": p["current_identity"],
        "selected_count": len(selected), "selected": selected, "group_denominators": summaries,
        "total_obligation_count": sum(row["total_obligations"] for row in summaries),
        "not_selected_obligation_count": sum(row["not_selected_obligations"] for row in summaries),
        "internal_navigation_links": internal, "internal_navigation_link_count": len(internal),
        "boundary_navigation_links": boundary, "boundary_navigation_link_count": len(boundary),
        "distinct_unselected_boundary_endpoint_count": len(omitted_context),
        "retained_document_scope_checked": True, "native_replay_performed": False,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "review selection packet exceeds limit")
    return result


def capture(plan, plan_pin, q_value, b_value, *, authorized=False):
    gate.require(authorized is True, "explicit private review selection authorization required")
    p = _plan(plan, plan_pin, q_value, b_value)
    q, b = _views(q_value, p["queue_sha256"], b_value, p["scope_bridge_sha256"])
    return _packet(p, plan_pin, q, b)


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private review selection authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "cross-PR review selection does not reproduce")
    return result


def replay_native(report, pin, plan, plan_pin, q_value, b_value, bridge_plan, bridge_plan_pin,
                  bridge_inputs, *, authorized=False):
    """Separate evidence replay, never presented as review completion."""
    gate.require(authorized is True, "explicit private review selection authorization required")
    result = verify(report, pin, plan, plan_pin, q_value, b_value, authorized=True)
    p = result["payload"]
    gate.require(isinstance(bridge_inputs, (tuple, list)) and len(bridge_inputs) == 7,
                 "exact native bridge inputs required")
    same(bridge_inputs[1], q_value, "native bridge retained queue differs")
    replay = bridge.verify(b_value, p["scope_bridge_sha256"], bridge_plan, bridge_plan_pin,
                           *bridge_inputs, authorized=True)
    same(replay, b_value, "native scope bridge differs")
    return gate.seal(REPLAY, {
        "selection_sha256": pin, "selection_plan_sha256": plan_pin,
        "queue_sha256": p["queue_sha256"], "scope_bridge_sha256": p["scope_bridge_sha256"],
        "native_bridge_plan_sha256": bridge_plan_pin, "selected_count": p["selected_count"],
        "not_selected_obligation_count": p["not_selected_obligation_count"],
        "retained_selection_reproduced": True, "native_scope_bridge_reproduced": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify", "replay-native"))
    parser.add_argument("--queue", required=True)
    parser.add_argument("--scope-bridge", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("queue-sha256", "scope-bridge-sha256", "selection", "plan", "plan-sha256",
                 "report", "report-sha256", "bridge-plan", "bridge-plan-sha256", "bridge-inputs"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private review selection authorization required")
        locations = (args.queue, args.scope_bridge, args.selection, args.plan, args.report,
                     args.bridge_plan, args.bridge_inputs)
        protected = [x for x in locations if x is not None]
        native_inputs = (args.bridge_plan, args.bridge_plan_sha256, args.bridge_inputs)
        if args.action == "replay-native":
            gate.require(all(native_inputs), "native replay requires bridge plan and descriptor")
            d = bridge._descriptor(gate.read_json(args.bridge_inputs))
            protected += [d[key] for key in bridge.INPUT_FIELDS if key != "queue_plan_sha256"]
        else:
            gate.require(all(x is None for x in native_inputs), "unexpected native replay inputs")
        target = bundle._target(args.output, *protected)
        q_value, b_value = gate.read_json(args.queue), gate.read_json(args.scope_bridge)
        if args.action == "freeze":
            gate.require(args.queue_sha256 and args.scope_bridge_sha256 and args.selection
                         and all(x is None for x in (args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires exact report pins and explicit selection")
            result = freeze(q_value, args.queue_sha256, b_value, args.scope_bridge_sha256,
                            gate.read_json(args.selection), authorized=True)
        else:
            gate.require(args.plan and args.plan_sha256 and all(x is None for x in
                         (args.queue_sha256, args.scope_bridge_sha256, args.selection)),
                         "capture and verification require exact selection plan")
            inputs = (gate.read_json(args.plan), args.plan_sha256, q_value, b_value)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verification requires independent packet pin")
                report = gate.read_json(args.report)
                if args.action == "verify":
                    result = verify(report, args.report_sha256, *inputs, authorized=True)
                else:
                    result = replay_native(report, args.report_sha256, *inputs,
                                           gate.read_json(args.bridge_plan), args.bridge_plan_sha256,
                                           bridge._inputs(d), authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("cross-PR review selection refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
