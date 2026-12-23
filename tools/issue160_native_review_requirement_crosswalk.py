"""Native crosswalk from unresolved proposal paths to provisional requirements.

This is exact path overlap between two independently replayed Stage A
projections. It is not semantic coverage, complete impact analysis,
approval, or an additional clinical claim engine. Unlinked review
paths and requirements remain visible.
"""
from collections import defaultdict, Counter

from . import issue160_capability_gate as capability
from . import issue160_exact_review_worklist as worklist
from . import issue160_integration_gate as gate
from . import issue160_provisional_requirement_handoff as handoff

REPORT = "issue160-native-review-requirement-crosswalk/1"
MAX_JOIN_LINKS = 50000
FLAGS = tuple(sorted(set(worklist.FLAGS) | set(handoff.FLAGS) | {
    "path_overlap_establishes_semantic_impact",
    "unlinked_requirements_established_unaffected",
    "unlinked_paths_established_irrelevant",
    "prerequisite_reachability_establishes_causal_impact",
    "all_review_items_resolved",
    "crosswalk_authorizes_implementation",
}))
LIMITATIONS = (
    "Only exact selected repository paths are joined; no fuzzy name or content matching is used.",
    "Multiple proposal references at the same path remain distinct.",
    "Capability and requirement links are provisional navigation, not evidence of functional or clinical completeness.",
    "No path overlap does not establish that a requirement or source is unaffected.",
    "Reachability follows declared prerequisite links only; these are not a complete or causal dependency graph.",
    "Historical regression matches do not establish coverage of a differing proposal reference.",
    "All requirements, review tasks, dependencies, and clinical or governance decisions remain open.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _unique(rows, key, label):
    result = {row[key]: row for row in rows}
    gate.require(len(result) == len(rows), "duplicate " + label)
    return result


def _header(work, work_pin, requirements, requirement_pin, spec, spec_pin):
    w = gate.open_envelope(work, worklist.REPORT, work_pin)
    h = gate.open_envelope(requirements, handoff.REPORT, requirement_pin)
    c = capability._pinned_spec(spec, spec_pin)
    for payload, flags in ((w, worklist.FLAGS), (h, handoff.FLAGS)):
        gate.require(all(payload[k] is False for k in flags)
                     and payload["private_custody_required"] is True
                     and payload["independent_review_required"] is True
                     and type(payload["closed_requirement_count"]) is int
                     and payload["closed_requirement_count"] == 0,
                     "crosswalk input claims unestablished authority")
    gate.require(w["closed_dependency_count"] == 0
                 and h["stage_a_exit_established"] is False
                 and h["assigned_owner_count"] == 0,
                 "crosswalk input claims closure or owner assignment")
    same(w["candidate"]["checkout_sha"], h["candidate_checkout"],
         "worklist and requirement checkout differ")
    same(w["candidate_complete_tree_sha256"], h["candidate_complete_tree_sha256"],
         "worklist and requirement complete tree differ")
    same(h["expanded_capability_spec_sha256"], spec_pin, "capability specification differs")
    for p, rows, pin in ((w, "tasks", "tasks_sha256"),
                         (h, "requirements", "requirements_sha256"),
                         (h, "capability_reverse_index", "capability_reverse_index_sha256")):
        same(gate.digest(p[rows]), p[pin], "input roster commitment differs: " + rows)
    return w, h, c


def _indexes(h, c):
    requirements = _unique(h["requirements"], "requirement_id", "requirement identity")
    caps = _unique(c["requirements"], "id", "capability identity")
    reverse = _unique(h["capability_reverse_index"], "capability_id", "reverse capability identity")
    same(len(requirements), h["requirement_count"], "requirement denominator differs")
    same(len(caps), h["capability_count"], "capability denominator differs")
    gate.require(set(reverse) == set(caps), "capability reverse roster differs")
    forward = defaultdict(list)
    children = defaultdict(list)
    seen = set()
    for row in h["requirements"]:
        ident = gate._digest(row["requirement_id"])
        gate.require(row["requirement_satisfied"] is False
                     and row["owner_assigned"] is False
                     and row["implementation_authorized"] is False,
                     "requirement claims unestablished authority")
        anchors = row["capability_ids"]
        gate.require(anchors and len(set(anchors)) == len(anchors)
                     and set(anchors) <= set(caps), "invalid requirement capability roster")
        for cap in anchors:
            forward[cap].append(ident)
        deps = row["prerequisite_requirement_ids"]
        gate.require(len(set(deps)) == len(deps) and set(deps) <= seen,
                     "invalid declared prerequisite ordering")
        for prior in deps:
            children[prior].append(ident)
        seen.add(ident)
    same(sum(len(ids) for ids in forward.values()), h["requirement_capability_link_count"],
         "forward requirement link denominator differs")
    same(sum(len(ids) for ids in children.values()), h["declared_prerequisite_link_count"],
         "declared prerequisite denominator differs")
    for cap, r in reverse.items():
        same(r["requirement_ids"], forward[cap], "reverse requirement roster differs")
        same(r["linked_requirement_count"], len(forward[cap]), "reverse count differs")
        gate.require(r["semantic_coverage_established"] is False, "reverse index claims coverage")
    by_path = defaultdict(list)
    for row in c["requirements"]:
        ident = row["id"]
        for a in row["artifacts"]:
            path = gate._path(a["path"])
            by_path[path].append({"capability_id": ident, "artifact_kind": a["kind"]})
    return requirements, caps, forward, children, by_path


def _reachable(start, children):
    found, pending = set(start), list(start)
    while pending:
        for child in children[pending.pop()]:
            if child not in found:
                found.add(child)
                pending.append(child)
    return found - set(start)


def _project(work, work_pin, requirements, requirement_pin, spec, spec_pin):
    w, h, c = _header(work, work_pin, requirements, requirement_pin, spec, spec_pin)
    reqs, caps, forward, children, by_path = _indexes(h, c)
    tasks = _unique(w["tasks"], "path", "review path")
    same(len(tasks), w["path_count"], "review path denominator differs")
    path_rows, ref_ids = [], set()
    cap_paths, req_paths, reachable_paths = defaultdict(set), defaultdict(set), defaultdict(set)
    ref_count, link_budget = 0, 0
    for path, task in sorted(tasks.items()):
        gate._path(path)
        gate.require(task["review_completed"] is False
                     and task["independent_review_required"] is True,
                     "path claims completed review")
        refs = []
        for ref in task["references"]:
            ident = gate._digest(ref["task_id"])
            gate.require(ident not in ref_ids and ref["path"] == path
                         and ref["review_completed"] is False
                         and ref["independent_review_required"] is True
                         and ref["historical_observation_establishes_coverage"] is False,
                         "invalid unresolved proposal identity or authority")
            ref_ids.add(ident)
            refs.append({"task_id": ident, "dependency_pr": ref["dependency_pr"],
                         "historical_observation_linked": ref["linked_historical_observation"] is not None})
        gate.require(refs, "path has no unresolved proposal reference")
        ref_count += len(refs)
        anchors = sorted(by_path[path], key=lambda x: (x["capability_id"], x["artifact_kind"]))
        cap_ids = sorted({a["capability_id"] for a in anchors})
        direct = sorted({req for cap in cap_ids for req in forward[cap]})
        indirect = sorted(_reachable(direct, children))
        for cap in cap_ids:
            cap_paths[cap].add(path)
        for req in direct:
            req_paths[req].add(path)
        for req in indirect:
            reachable_paths[req].add(path)
        link_budget += len(anchors) + len(direct) + len(indirect)
        gate.require(link_budget <= MAX_JOIN_LINKS, "crosswalk link budget exceeded")
        path_rows.append({
            "path": path, "review_role": task["review_role"], "priority": task["priority"],
            "proposal_reference_count": len(refs), "proposal_references": refs,
            "selected_capability_anchors": anchors, "capability_ids": cap_ids,
            "direct_requirement_ids": direct,
            "additional_declared_prerequisite_descendant_ids": indirect,
            "path_has_selected_capability_overlap": bool(cap_ids),
            "semantic_impact_established": False, "independent_review_required": True,
        })
    same(ref_count, w["reference_count"], "unresolved reference denominator differs")
    cap_rows = [{
        "capability_id": ident,
        "unresolved_selected_paths": sorted(cap_paths[ident]),
        "unresolved_selected_path_count": len(cap_paths[ident]),
        "linked_requirement_count": len(forward[ident]),
        "semantic_coverage_established": False,
    } for ident in sorted(caps)]
    req_rows = [{
        "requirement_id": ident, "ordinal": r["ordinal"], "stage": r["stage"],
        "evidence_route": r["evidence_route"],
        "direct_overlap_paths": sorted(req_paths[ident]),
        "additional_declared_prerequisite_paths": sorted(reachable_paths[ident]),
        "path_overlap_does_not_establish_status": True,
        "requirement_satisfied": False,
    } for ident, r in sorted(reqs.items(), key=lambda x: x[1]["ordinal"])]
    states = Counter(
        "direct" if r["direct_overlap_paths"] else
        "prerequisite_only" if r["additional_declared_prerequisite_paths"] else "no_joined_path"
        for r in req_rows)
    report = gate.seal(REPORT, {
        "worklist_sha256": work_pin, "requirement_handoff_sha256": requirement_pin,
        "expanded_capability_spec_sha256": spec_pin,
        "candidate_checkout": h["candidate_checkout"],
        "candidate_complete_tree_sha256": h["candidate_complete_tree_sha256"],
        "path_count": len(path_rows), "proposal_reference_count": ref_count,
        "paths_without_selected_capability_overlap": [
            r["path"] for r in path_rows if not r["path_has_selected_capability_overlap"]],
        "capability_count": len(cap_rows),
        "capabilities_with_unresolved_selected_paths": sum(bool(r["unresolved_selected_paths"]) for r in cap_rows),
        "requirement_count": len(req_rows),
        "requirement_navigation_counts": {k: states[k] for k in ("direct", "prerequisite_only", "no_joined_path")},
        "path_rows_sha256": gate.digest(path_rows), "path_rows": path_rows,
        "capability_rows_sha256": gate.digest(cap_rows), "capability_rows": cap_rows,
        "requirement_rows_sha256": gate.digest(req_rows), "requirement_rows": req_rows,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        "stage_a_exit_established": False,
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(report)) <= gate.MAX_DOC_BYTES, "crosswalk exceeds report budget")
    return report


def capture(worklist_inputs, requirement_inputs, *, authorized=False):
    """Replay both canonical sources; callers cannot substitute a sealed summary."""
    gate.require(authorized is True, "explicit private crosswalk required")
    work = worklist.capture(*worklist_inputs, authorized=True)
    req = handoff.capture(*requirement_inputs, authorized=True)
    # handoff inputs: five fixed parameters, then canonical source inputs.
    spec, spec_pin = requirement_inputs[8:10]
    return _project(work, work["sha256"], req, req["sha256"], spec, spec_pin)


def verify(report, pin, worklist_inputs, requirement_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private crosswalk required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(worklist_inputs, requirement_inputs, authorized=True)
    same(report, result, "native review requirement crosswalk does not reproduce")
    return result
