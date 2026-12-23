"""Exact selected requirement/capability changes across two native candidate PRs.

This Stage A projection uses independently replayed canonical matrices and
the native acceptance handoff. Selected artifacts are navigation anchors,
not complete implementation coverage. A change in the mapping is
distinguished from a change in the selected Git object.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import sys

from . import issue160_cross_pr_native_acceptance as native
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_private_combined_replay as bundle

PLAN = "issue160-cross-pr-capability-delta-plan/1"
REPORT = "issue160-cross-pr-capability-delta/1"
MAX_ROWS = 120_000
MAX_REFS = 240_000
MEMBERSHIP = ("retained", "previous_only", "current_only")
ARTIFACT_STATES = ("selected_only_before", "selected_only_after", "same_present_entry",
                   "changed_present_entry", "became_present", "became_unavailable",
                   "unavailable_both")
FLAGS = tuple(sorted(set(native.FLAGS) | set(matrix.FLAGS) | {
    "historical_requirement_approval_transferred", "historical_capability_approval_transferred",
    "all_current_requirements_implemented", "semantic_equivalence_established",
    "unselected_changes_irrelevant", "ownership_established", "mapping_change_approved",
}))
LIMITATIONS = (
    "Both canonical native capability matrices and their exact native packages must reproduce.",
    "Selection, mapping and source-entry changes are separate observations.",
    "An unavailable selected source is not equivalent to absence from the mapping.",
    "Exact source entries and selected paths do not establish functional or scientific equivalence.",
    "Candidate changes outside both selected artifact rosters remain visible, not deemed irrelevant.",
    "Requirement and capability IDs are navigation subjects, not approval identities.",
    "No review, maturity, requirement closure, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def freeze(native_plan_pin, acceptance_pin, previous_matrix_pin, current_matrix_pin):
    a, b = gate._digest(previous_matrix_pin), gate._digest(current_matrix_pin)
    gate.require(a != b, "distinct native capability matrix commitments required")
    return gate.seal(PLAN, {
        "native_plan_sha256": gate._digest(native_plan_pin),
        "native_acceptance_sha256": gate._digest(acceptance_pin),
        "previous_matrix_sha256": a, "current_matrix_sha256": b,
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    gate.fields(p, ("native_plan_sha256", "native_acceptance_sha256", "previous_matrix_sha256",
                    "current_matrix_sha256", "private_custody_required", *FLAGS, "limitations"))
    same(value, freeze(p["native_plan_sha256"], p["native_acceptance_sha256"],
                       p["previous_matrix_sha256"], p["current_matrix_sha256"]),
         "capability comparison plan differs")
    return p


def _header(value, pin, desc):
    p = gate.open_envelope(value, matrix.SCHEMA, pin)
    for field in ("identity", "manifest_sha256", "package_sha256", "combined_plan_sha256",
                  "combined_observation_sha256"):
        same(p[field], desc[field], "capability matrix native scope differs")
    same(p["candidate_source_commit"], desc["source_candidate_commit"], "matrix source commit differs")
    same(p["reviewed_main_commit"], desc["identity"]["base_sha"], "matrix reviewed main differs")
    gate.require(all(p[key] is False for key in matrix.FLAGS)
                 and p["native_combined_observation_reproduced"] is True
                 and p["all_frozen_requirements_represented"] is True
                 and p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0,
                 "capability matrix authority or state differs")
    return p


def _index(rows, key, expected):
    gate.require(isinstance(rows, list) and len(rows) <= MAX_ROWS, "bounded capability roster required")
    indexed = matrix._index(rows, key)
    same(len(indexed), expected, "capability roster denominator differs")
    return indexed


def _membership(a, b):
    gate.require(a is not None or b is not None, "subject absent in both scopes")
    return "retained" if a is not None and b is not None else "previous_only" if a is not None else "current_only"


def _artifact_state(a, b):
    if a is None:
        return "selected_only_after"
    if b is None:
        return "selected_only_before"
    before, after = a["candidate_state"] == "present", b["candidate_state"] == "present"
    if before and after:
        return "same_present_entry" if a["candidate_entry"] == b["candidate_entry"] else "changed_present_entry"
    if before:
        return "became_unavailable"
    if after:
        return "became_present"
    return "unavailable_both"


def _set_delta(a, b):
    return {"retained": sorted(set(a) & set(b)), "previous_only": sorted(set(a) - set(b)),
            "current_only": sorted(set(b) - set(a))}


def _pick(row, key, default=None):
    return default if row is None else row[key]


def _changed_fields(a, b, keys):
    if a is None or b is None:
        return None
    return [key for key in keys if gate.canonical(a[key]) != gate.canonical(b[key])]


def _validate_references(p, artifacts, requirements, capabilities):
    # Independently replayed matrices still retain denominators at each
    # level. Cross-candidate projection may not collapse shared anchors.
    by_requirement, by_capability = defaultdict(set), defaultdict(set)
    refs = 0
    for kind, rows, reverse in (("master", requirements, by_requirement),
                                ("capability", capabilities, by_capability)):
        count = 0
        for ident, row in rows.items():
            paths = row["selected_paths"]
            gate.require(isinstance(paths, list) and len(set(paths)) == len(paths)
                         and set(paths) <= set(artifacts), "invalid selected path references")
            same(len(paths), row["selected_path_count"], "selected path denominator differs")
            count += len(paths)
            refs += len(paths)
            gate.require(refs <= MAX_REFS, "matrix reference budget exceeded")
            for path in paths:
                reverse[path].add(ident)
        same(count, p[kind + "_artifact_reference_count"], "matrix reference total differs")
    for path, row in artifacts.items():
        same(sorted(by_requirement[path]), sorted(row["linked_master_requirement_ids"]),
             "artifact requirement links differ")
        same(sorted(by_capability[path]), sorted(row["linked_capability_ids"]), "artifact capability links differ")


def _scope(value):
    p = value["payload"]
    artifacts = _index(p["selected_artifacts"], "path", p["unique_selected_artifact_count"])
    requirements = _index(p["requirements"], "id", p["requirement_count"])
    capabilities = _index(p["capabilities"], "id", p["capability_count"])
    _validate_references(p, artifacts, requirements, capabilities)
    return artifacts, requirements, capabilities


def _artifact_rows(old, new, delta):
    rows = []
    for path in sorted(set(old) | set(new)):
        a, b = old.get(path), new.get(path)
        change = delta.get(path)
        if change is not None:
            if a is not None:
                same(a["candidate_entry"], change["before_entry"], "previous selected entry differs from candidate delta")
            if b is not None:
                same(b["candidate_entry"], change["after_entry"], "current selected entry differs from candidate delta")
        elif a is not None and b is not None:
            same(a["candidate_entry"], b["candidate_entry"], "unchanged selected candidate entry differs")
        rows.append({
            "path": path, "membership": _membership(a, b), "source_state": _artifact_state(a, b),
            "previous": a, "current": b,
            "candidate_tree_changed_at_exact_path": change is not None,
            "candidate_delta_kind": _pick(change, "kind"),
            "requirement_link_delta": _set_delta(_pick(a, "linked_master_requirement_ids", []),
                                                 _pick(b, "linked_master_requirement_ids", [])),
            "capability_link_delta": _set_delta(_pick(a, "linked_capability_ids", []),
                                                _pick(b, "linked_capability_ids", [])),
            "independent_review_required": True, "semantic_equivalence_established": False,
        })
    return rows


REQUIREMENT_METADATA = ("section", "text", "mapping_kind", "owner_role_proposed",
                        "workflow_proposed", "remaining_gap", "prerequisites",
                        "review_wave", "linked_gate_categories")
CAPABILITY_METADATA = ("stage", "requirement", "capability", "owner_role_proposed",
                       "remaining_gate", "gate_categories")


def _subject_rows(old, new, artifacts, *, capability):
    result = []
    indexed = {row["path"]: row for row in artifacts}
    source_key = "candidate_source_state" if capability else "source_state"
    link_key = "linked_master_requirement_ids" if capability else "linked_capability_ids"
    metadata = CAPABILITY_METADATA if capability else REQUIREMENT_METADATA
    for ident in sorted(set(old) | set(new)):
        a, b = old.get(ident), new.get(ident)
        paths = _set_delta(_pick(a, "selected_paths", []), _pick(b, "selected_paths", []))
        common = paths["retained"]
        states = Counter(indexed[path]["source_state"] for path in common)
        result.append({
            "id": ident, "membership": _membership(a, b),
            "previous_source_state": _pick(a, source_key), "current_source_state": _pick(b, source_key),
            "previous_selected_path_count": _pick(a, "selected_path_count"),
            "current_selected_path_count": _pick(b, "selected_path_count"),
            "selected_path_delta": paths,
            "linked_subject_delta": _set_delta(_pick(a, link_key, []), _pick(b, link_key, [])),
            "metadata_fields_changed_if_retained": _changed_fields(a, b, metadata),
            "retained_selected_path_source_state_counts": {state: states[state] for state in ARTIFACT_STATES},
            "retained_paths_changed_at_exact_candidate_path": [
                path for path in common if indexed[path]["candidate_tree_changed_at_exact_path"]],
            "previous_unavailable_selected_paths": [path for path in _pick(a, "selected_paths", [])
                                                    if indexed[path]["previous"]["candidate_state"] != "present"],
            "current_unavailable_selected_paths": [path for path in _pick(b, "selected_paths", [])
                                                   if indexed[path]["current"]["candidate_state"] != "present"],
            "independent_review_required": True, "historical_approval_transferred": False,
            "subject_closed": False,
        })
    return result


def _candidate_delta(delta, artifacts):
    selected = {row["path"]: row for row in artifacts}
    result = []
    for path, change in sorted(delta.items()):
        row = selected.get(path)
        result.append({
            "path": path, "kind": change["kind"], "previous_entry": change["before_entry"],
            "current_entry": change["after_entry"], "previous_selected": row is not None and row["previous"] is not None,
            "current_selected": row is not None and row["current"] is not None,
            "outside_both_selected_rosters": row is None,
            "previous_requirement_ids": [] if row is None else _pick(row["previous"], "linked_master_requirement_ids", []),
            "current_requirement_ids": [] if row is None else _pick(row["current"], "linked_master_requirement_ids", []),
            "independent_review_required": True,
        })
    return result


def _counts(rows, key, states):
    values = Counter(row[key] for row in rows)
    gate.require(set(values) <= set(states), "unknown projection state")
    return {state: values[state] for state in states}


def _summary(p, pin):
    return {key: p[key] for key in ("identity", "checklist_sha256", "extended_mapping_sha256",
                                    "extended_capability_spec_sha256", "combined_observation_sha256",
                                    "dependency_report_sha256", "candidate_complete_tree_sha256",
                                    "requirement_count", "capability_count", "unique_selected_artifact_count",
                                    "master_artifact_reference_count", "capability_artifact_reference_count",
                                    "global_integration_blockers", "global_reported_observation_complete")} | {
        "matrix_sha256": pin}


def capture(repository, plan, plan_pin, native_plan, acceptance, handoff,
            previous_package, current_package, previous_matrix, current_matrix, *, authorized=False):
    gate.require(authorized is True, "explicit private capability comparison authorization required")
    p = check_plan(plan, plan_pin)
    gate.open_envelope(acceptance, native.REPORT, p["native_acceptance_sha256"])
    preflight = native._preflight(native_plan, p["native_plan_sha256"], handoff,
                                  previous_package, current_package)
    _, descriptors, _ = preflight
    a = _header(previous_matrix, p["previous_matrix_sha256"], descriptors[0])
    b = _header(current_matrix, p["current_matrix_sha256"], descriptors[1])
    old_artifacts, old_requirements, old_capabilities = _scope(previous_matrix)
    new_artifacts, new_requirements, new_capabilities = _scope(current_matrix)
    delta = _index(handoff["payload"]["candidate_delta"]["paths"], "path",
                   handoff["payload"]["candidate_delta"]["changed_path_count"])
    total_rows = sum(len(set(x) | set(y)) for x, y in (
        (old_artifacts, new_artifacts), (old_requirements, new_requirements),
        (old_capabilities, new_capabilities))) + len(delta)
    gate.require(total_rows <= MAX_ROWS, "capability projection row budget exceeded")
    # Replay native packages and both canonical matrices before publishing
    # any interpretation of the supplied selected source rows.
    replay = native._capture_preflight(repository, p["native_plan_sha256"], handoff,
                                       previous_package, current_package, preflight)
    same(replay, acceptance, "retained native acceptance does not reproduce")
    for key, value, payload, package, desc in (
        ("previous", previous_matrix, a, previous_package, descriptors[0]),
        ("current", current_matrix, b, current_package, descriptors[1]),
    ):
        matrix.verify(value, p[key + "_matrix_sha256"], repository, package,
                      desc["manifest_sha256"], desc["package_sha256"], authorized=True)
        side = replay["payload"][key]
        same(payload["candidate_complete_tree_sha256"], side["source_tree_sha256"], "matrix handoff tree differs")
        same(payload["dependency_report_sha256"], side["source_audit_sha256"], "matrix native dependency audit differs")
    artifacts = _artifact_rows(old_artifacts, new_artifacts, delta)
    requirements = _subject_rows(old_requirements, new_requirements, artifacts, capability=False)
    capabilities = _subject_rows(old_capabilities, new_capabilities, artifacts, capability=True)
    changes = _candidate_delta(delta, artifacts)
    same(len(artifacts) + len(requirements) + len(capabilities) + len(changes),
         total_rows, "capability projection row denominator differs")
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin, "native_plan_sha256": p["native_plan_sha256"],
        "native_acceptance_sha256": replay["sha256"],
        "source_handoff_sha256": replay["payload"]["handoff_sha256"],
        "previous": _summary(a, p["previous_matrix_sha256"]),
        "current": _summary(b, p["current_matrix_sha256"]),
        "same_checklist": a["checklist_sha256"] == b["checklist_sha256"],
        "same_requirement_mapping": a["extended_mapping_sha256"] == b["extended_mapping_sha256"],
        "same_capability_spec": a["extended_capability_spec_sha256"] == b["extended_capability_spec_sha256"],
        "requirement_membership_counts": _counts(requirements, "membership", MEMBERSHIP),
        "capability_membership_counts": _counts(capabilities, "membership", MEMBERSHIP),
        "artifact_membership_counts": _counts(artifacts, "membership", MEMBERSHIP),
        "artifact_source_state_counts": _counts(artifacts, "source_state", ARTIFACT_STATES),
        "requirements": requirements, "capabilities": capabilities, "artifacts": artifacts,
        "candidate_changes": changes, "candidate_change_count": len(changes),
        "candidate_changes_outside_both_selected_rosters": sum(row["outside_both_selected_rosters"] for row in changes),
        "both_native_matrices_reproduced": True, "native_acceptance_reproduced": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "capability delta report exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private capability comparison authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "cross-PR capability delta does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--native-plan", required=True)
    parser.add_argument("--native-acceptance", required=True)
    parser.add_argument("--handoff", required=True)
    parser.add_argument("--previous-package", required=True)
    parser.add_argument("--current-package", required=True)
    parser.add_argument("--previous-matrix", required=True)
    parser.add_argument("--current-matrix", required=True)
    for key in ("native-plan", "native-acceptance", "previous-matrix", "current-matrix"):
        parser.add_argument("--" + key + "-sha256")
    parser.add_argument("--plan")
    parser.add_argument("--plan-sha256")
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private capability comparison authorization required")
        protected = (args.repository, args.native_plan, args.native_acceptance, args.handoff,
                     args.previous_package, args.current_package, args.previous_matrix, args.current_matrix,
                     *[x for x in (args.plan, args.report) if x is not None])
        target = bundle._target(args.output, *protected)
        pins = (args.native_plan_sha256, args.native_acceptance_sha256,
                args.previous_matrix_sha256, args.current_matrix_sha256)
        if args.action == "freeze":
            gate.require(all(pins) and all(x is None for x in
                         (args.plan, args.plan_sha256, args.report, args.report_sha256)),
                         "freeze requires only independently retained input pins")
            result = freeze(*pins)
        else:
            gate.require(all(x is None for x in pins) and args.plan and args.plan_sha256,
                         "capture and verify require exact plan and no replacement pins")
            previous = bundle._read_regular(args.previous_package, min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES))
            current = bundle._read_regular(args.current_package, min(bundle.MAX_PACKAGE, native.MAX_PAIR_BYTES-len(previous)))
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.native_plan), gate.read_json(args.native_acceptance),
                      gate.read_json(args.handoff), previous, current,
                      gate.read_json(args.previous_matrix), gate.read_json(args.current_matrix))
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "verify requires independently pinned report")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("cross-PR capability delta refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
