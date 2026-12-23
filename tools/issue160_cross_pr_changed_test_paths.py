"""Whole candidate delta test paths, independent of selected requirement anchors.

Uses the exact cross-PR test assurance replay and canonical minimized
receipt path association. A path outside the selected artifact mapping
still receives an explicit observation for each Python environment.
No inferred implementation coverage or test identity pairing is created.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

from . import issue160_capability_gate as cap
from . import issue160_ci_pytest_matrix as tested
from . import issue160_ci_pytest_transition as transition
from . import issue160_cross_pr_test_assurance as assurance
from . import issue160_integration_gate as gate
from . import issue160_native_changed_test_evidence as changed
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-cross-pr-changed-test-paths/1"
MAX_PATHS = 2 * gate.MAX_PATHS
FLAGS = tuple(sorted(set(assurance.FLAGS) | set(changed.FLAGS) | {
    "all_changed_implementation_paths_covered", "unselected_test_changes_irrelevant",
    "current_test_path_qualified", "historical_test_path_result_transferred",
}))
LIMITATIONS = (
    "The complete exact candidate Git delta, not the selected mapping, defines changed test paths.",
    "Both native candidate and minimized test observations must reproduce.",
    "Only exact tests_unit Python paths are associated; no inferred implementation coverage.",
    "Test path states remain separate from receipt availability and count denominators.",
    "Outcome events and legacy testcase elements are not subtracted across reporting bases.",
    "Unique changed paths are counted once per environment, not per proposal or requirement.",
    "Global job status and native blockers remain visible; historical outcomes never transfer.",
    "No review, clinical qualification, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _scope(repository, observation, matrix):
    p, m = observation["payload"], matrix["payload"]
    tree, paths = tested._checkout(repository, p["identity"])
    same(tree, p["checkout_complete_tree_sha256"], "changed-test checkout tree differs")
    same(tree, m["candidate_complete_tree_sha256"], "changed-test matrix tree differs")
    same(gate.digest(paths), p["tracked_test_path_roster_sha256"], "changed-test tracked roster differs")
    same(len(paths), p["tracked_test_path_count"], "changed-test tracked denominator differs")
    selected = changed._index(m["selected_artifacts"], "path", count=m["unique_selected_artifact_count"])
    envs, summaries = changed._environment_index(observation, paths)
    return paths, selected, envs, summaries


def _delta(handoff):
    p = handoff["payload"]["candidate_delta"]
    rows = changed._index(p["paths"], "path", count=p["changed_path_count"])
    gate.require(len(rows) <= MAX_PATHS, "candidate delta path budget exceeded")
    return rows


def _proposal_refs(handoff, delta):
    refs = defaultdict(list)
    for branch in handoff["payload"]["dependencies"]:
        n = branch["number"]
        for side in ("previous", "current"):
            proposal = branch[side + "_proposal"]
            if proposal is None:
                continue
            entries = changed._index(proposal["changed_candidate_entries"], "path")
            for path, row in entries.items():
                gate.require(path in delta, "proposal change missing from candidate delta")
                same(row["before_entry"], delta[path]["before_entry"], "proposal previous entry differs")
                same(row["after_entry"], delta[path]["after_entry"], "proposal current entry differs")
                if changed._is_test_path(path):
                    refs[path].append({
                        "dependency_pr": n, "proposal_scope": side,
                        "fork_entry": row["fork_entry"], "proposed_entry": row["proposed_entry"],
                        "previous_candidate_state": row["before_state"],
                        "current_candidate_state": row["after_state"],
                    })
    return refs


def _path_scope(path, entry, scope):
    paths, selected, envs, summaries = scope
    state = paths.get(path, "missing")
    same(state, cap._artifact_status(entry), "changed test source state differs from native delta")
    anchor = selected.get(path)
    if anchor is not None:
        same(anchor["candidate_entry"], entry, "selected changed path entry differs")
        same(anchor["candidate_state"], state, "selected changed path state differs")
    is_test_anchor = anchor is not None and anchor["kind"] == "test"
    return {
        "source_state": state, "git_entry": entry,
        "selected_test_anchor": is_test_anchor,
        "linked_master_requirement_ids": anchor["linked_master_requirement_ids"] if is_test_anchor else [],
        "linked_capability_ids": anchor["linked_capability_ids"] if is_test_anchor else [],
        "environments": [changed._path_environment(path, state, env, summaries[env["python_version"]])
                         for env in envs],
    }


def _rows(delta, refs, previous, current):
    rows = []
    for path, row in sorted(delta.items()):
        if not changed._is_test_path(path):
            continue
        a = _path_scope(path, row["before_entry"], previous)
        b = _path_scope(path, row["after_entry"], current)
        env_changes = []
        for x, y in zip(a["environments"], b["environments"]):
            same(x["python_version"], y["python_version"], "changed path Python environment differs")
            env_changes.append({
                "python_version": x["python_version"],
                "previous_path_observation_state": x["path_observation_state"],
                "current_path_observation_state": y["path_observation_state"],
                "previous_report_format": x["report_format"], "current_report_format": y["report_format"],
                **transition._count_change(x["reported_outcome_counts"], y["reported_outcome_counts"],
                                           x["report_format"], y["report_format"]),
            })
        proposals = sorted(refs[path], key=lambda item: (item["dependency_pr"], item["proposal_scope"]))
        gate.require(len(proposals) == len({(x["dependency_pr"], x["proposal_scope"]) for x in proposals}),
                     "duplicate scoped test proposal reference")
        rows.append({
            "path": path, "change_kind": row["kind"], "previous": a, "current": b,
            "proposal_references": proposals, "proposal_reference_count": len(proposals),
            "outside_both_declared_proposals": not proposals,
            "outside_both_selected_test_rosters": not a["selected_test_anchor"] and not b["selected_test_anchor"],
            "environment_changes": env_changes, "independent_review_required": True,
            "historical_result_transferred": False, "requirement_test_success_established": False,
        })
    return rows


def _totals(rows, previous, current):
    old_rows = [{"environments": row["previous"]["environments"]} for row in rows]
    new_rows = [{"environments": row["current"]["environments"]} for row in rows]
    a = changed._environment_totals(old_rows, previous[2])
    b = changed._environment_totals(new_rows, current[2])
    result = []
    for index, (x, y) in enumerate(zip(a, b)):
        version = tested.VERSIONS[index]
        same(x["python_version"], version, "previous totals environment differs")
        same(y["python_version"], version, "current totals environment differs")
        states = Counter(row["environment_changes"][index]["observation_state"] for row in rows)
        same(sum(states.values()), len(rows), "changed path observation denominator differs")
        result.append({
            "python_version": version, "previous": x, "current": y,
            "path_count_transition_states": {state: states[state] for state in transition.EVENT_REPORT_STATES},
            "global_count_transition": transition._count_change(
                x["global_reported_outcome_counts"], y["global_reported_outcome_counts"],
                x["report_format"], y["report_format"]),
            "unique_changed_path_count_transition": transition._count_change(
                x["unique_changed_path_associated_outcome_counts"], y["unique_changed_path_associated_outcome_counts"],
                x["report_format"], y["report_format"]),
        })
    return result


def capture(retained, retained_pin, repository, plan, plan_pin, native_plan, acceptance, handoff,
            previous_package, current_package, previous_test, current_test, *, authorized=False):
    gate.require(authorized is True, "explicit private changed-test authorization required")
    result = assurance.verify(retained, retained_pin, repository, plan, plan_pin, native_plan,
                              acceptance, handoff, previous_package, current_package,
                              previous_test, current_test, authorized=True)
    p = result["payload"]
    same(p["source_handoff_sha256"], handoff["sha256"], "changed-test handoff commitment differs")
    previous = _scope(repository, previous_test[0], previous_test[1])
    current = _scope(repository, current_test[0], current_test[1])
    delta = _delta(handoff)
    refs = _proposal_refs(handoff, delta)
    rows = _rows(delta, refs, previous, current)
    same(len(rows), sum(changed._is_test_path(path) for path in delta), "changed test delta denominator differs")
    counts = Counter(row["change_kind"] for row in rows)
    report = gate.seal(SCHEMA, {
        "test_assurance_sha256": retained_pin, "test_plan_sha256": plan_pin,
        "native_acceptance_sha256": p["native_acceptance_sha256"],
        "source_handoff_sha256": p["source_handoff_sha256"],
        "previous_identity": p["previous_identity"], "current_identity": p["current_identity"],
        "previous_matrix_sha256": p["previous_test_descriptor"]["matrix_sha256"],
        "current_matrix_sha256": p["current_test_descriptor"]["matrix_sha256"],
        "previous_observation_sha256": p["previous_test_descriptor"]["observation_sha256"],
        "current_observation_sha256": p["current_test_descriptor"]["observation_sha256"],
        "candidate_delta_path_count": len(delta), "changed_test_path_count": len(rows),
        "changed_test_kind_counts": {kind: counts[kind] for kind in ("added", "removed", "changed")},
        "changed_test_paths_outside_both_selected_rosters": sum(row["outside_both_selected_test_rosters"] for row in rows),
        "changed_test_paths_outside_both_proposals": sum(row["outside_both_declared_proposals"] for row in rows),
        "previous_native_blockers": p["previous_native_blockers"], "current_native_blockers": p["current_native_blockers"],
        "previous_supplemental_blockers": p["previous_supplemental_blockers"],
        "current_supplemental_blockers": p["current_supplemental_blockers"],
        "environments": _totals(rows, previous, current), "changed_test_paths": rows,
        "native_test_assurance_reproduced": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(report)) <= gate.MAX_DOC_BYTES, "changed-test comparison exceeds limit")
    return report


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private changed-test authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "cross-PR changed test path report does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    for name in ("repository", "plan", "plan-sha256", "native-plan", "native-acceptance", "handoff",
                 "previous-package", "current-package", "previous-test-directory", "current-test-directory",
                 "test-assurance", "test-assurance-sha256", "output"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private changed-test authorization required")
        protected = (args.repository, args.plan, args.native_plan, args.native_acceptance, args.handoff,
                     args.previous_package, args.current_package, args.previous_test_directory,
                     args.current_test_directory, args.test_assurance,
                     *[x for x in (args.report,) if x is not None])
        target = bundle._target(args.output, *protected)
        previous = bundle._read_regular(args.previous_package, min(bundle.MAX_PACKAGE, assurance.native.MAX_PAIR_BYTES))
        current = bundle._read_regular(args.current_package, min(bundle.MAX_PACKAGE, assurance.native.MAX_PAIR_BYTES-len(previous)))
        inputs = (gate.read_json(args.test_assurance), args.test_assurance_sha256, args.repository,
                  gate.read_json(args.plan), args.plan_sha256, gate.read_json(args.native_plan),
                  gate.read_json(args.native_acceptance), gate.read_json(args.handoff), previous, current,
                  assurance._read_side(args.previous_test_directory), assurance._read_side(args.current_test_directory))
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None, "capture does not accept report")
            value = capture(*inputs, authorized=True)
        else:
            gate.require(args.report and args.report_sha256, "verify requires independent report pin")
            value = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, value)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("cross-PR changed test paths refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
