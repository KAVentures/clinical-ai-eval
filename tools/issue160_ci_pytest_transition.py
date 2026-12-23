"""Compare two exact pytest matrix observations without inferring test equivalence.

Both native matrices and their separately retained minimized archives
must reproduce. Comparisons are per Python version and per exact path.
Differences in outcome counts are descriptive, not a paired comparison
of identical test identities or a finding of clinical regression.
Missing archives, missing source and zero reported cases remain distinct.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from . import issue160_candidate_continuity as continuity
from . import issue160_ci_evidence as ci
from . import issue160_ci_pytest_matrix as tested
from . import issue160_ci_pytest_raw_replay as raw_replay
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_private_combined_replay as bundle
from . import issue160_retained_pytest_report as junit

SCHEMA = "issue160-ci-pytest-matrix-transition/1"
EVENT_SCHEMA = "issue160-ci-pytest-matrix-transition/2"
SOURCE_STATES = ("added_selected_path", "removed_selected_path", "same_selected_source",
                 "changed_selected_source", "unavailable_selected_source")
REPORT_STATES = ("neither_available", "newly_available", "no_longer_available",
                 "same_reported_counts", "changed_reported_counts")
EVENT_REPORT_STATES = (*REPORT_STATES, "different_report_formats")
FLAGS = tuple(sorted(set(tested.FLAGS) | {
    "paired_test_identity_established",
    "test_selection_equivalence_established",
    "regression_causation_established",
    "historical_test_success_carried_forward",
    "clinical_regression_established",
    "previous_failure_resolved",
    "chronology_authenticated",
}))
LIMITATIONS = (
    "Both supplied native pytest matrix observations and their archived evidence must reproduce.",
    "The declared order is not independently authenticated chronology.",
    "Counts are compared separately per exact Python version and path.",
    "Identical outcome counts do not establish that the same cases were selected or executed.",
    "Changed source or counts do not establish regression causation or clinical significance.",
    "Missing observations are not zero cases and disappearing failures are not established resolutions.",
    "No review or requirement closure, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _identity(old, new):
    a = ci._identity_fields(old["identity"])
    b = ci._identity_fields(new["identity"])
    for key in ("repository_id", "pr_number"):
        same(a[key], b[key], "test observations belong to different PRs")
    same(a["repository"].casefold(), b["repository"].casefold(),
         "test observations belong to different repositories")
    if a["run_id"] == b["run_id"]:
        for key in ("head_sha", "base_sha", "checkout_sha", "checkout_tree_sha"):
            same(a[key], b[key], "one workflow run cannot change tested checkout")
        gate.require(b["run_attempt"] >= a["run_attempt"], "attempt sequence is reversed")
    return a, b


def _counts_or_none(value):
    return None if value is None else tested._counts(value)


def _count_change(old, new, old_format=None, new_format=None):
    """No zero substitution when either side is not observed."""
    a, b = _counts_or_none(old), _counts_or_none(new)
    if a is None:
        state = "neither_available" if b is None else "newly_available"
    elif b is None:
        state = "no_longer_available"
    elif old_format != new_format:
        state = "different_report_formats"
    else:
        state = "same_reported_counts" if a == b else "changed_reported_counts"
    delta = None if a is None or b is None or old_format != new_format else {key: b[key] - a[key] for key in junit.STATUSES}
    return {
        "previous_counts": a,
        "current_counts": b,
        "previous_reported_case_count": None if a is None else sum(a.values()),
        "current_reported_case_count": None if b is None else sum(b.values()),
        "reported_count_delta": delta,
        "reported_case_count_delta": None if delta is None else sum(delta.values()),
        "observation_state": state,
        "same_reported_denominator": None if delta is None else sum(a.values()) == sum(b.values()),
        "paired_test_identity_established": False,
        "previous_failure_resolved": False,
    }


def _envs(p):
    rows = matrix._index(p["environments"], "python_version")
    same(list(rows), list(tested.VERSIONS), "matrix environment roster differs")
    for version, row in rows.items():
        gate.require(row["state"] in tested.STATES, "unknown test receipt observation state")
        receipt = row["receipt"]
        same(row["state"] == "receipt_reconciled", receipt is not None, "test receipt availability differs")
        if receipt is not None:
            gate._digest(receipt["receipt_sha256"])
            counts = tested._counts(receipt["summary"]["reported_outcome_counts"])
            same(receipt["summary"]["reported_case_count"], sum(counts.values()), "global test denominator differs")
    return rows


def _environment_change(before, after, *, event_format=False):
    result = []
    for version in tested.VERSIONS:
        a, b = before[version], after[version]
        old = a["receipt"]
        new = b["receipt"]
        counts = _count_change(
            None if old is None else old["summary"]["reported_outcome_counts"],
            None if new is None else new["summary"]["reported_outcome_counts"],
            tested.receipt_format(old), tested.receipt_format(new))
        result.append({
            "python_version": version,
            "previous_receipt_state": a["state"],
            "current_receipt_state": b["state"],
            "previous_receipt_sha256": None if old is None else old["receipt_sha256"],
            "current_receipt_sha256": None if new is None else new["receipt_sha256"],
            **({"previous_report_format": tested.receipt_format(old),
                "current_report_format": tested.receipt_format(new)} if event_format else {}),
            "previous_job_status": a["job"]["status"],
            "previous_job_conclusion": a["job"]["conclusion"],
            "current_job_status": b["job"]["status"],
            "current_job_conclusion": b["job"]["conclusion"],
            "previous_required_success_observed": a["job"]["required_success_observed"],
            "current_required_success_observed": b["job"]["required_success_observed"],
            **counts,
        })
    return result


def _sources(value, pin):
    p = gate.open_envelope(value, matrix.SCHEMA, pin)
    gate.require(all(p[key] is False for key in matrix.FLAGS), "matrix claims unestablished authority")
    return {row["path"]: row for row in p["selected_artifacts"] if row["kind"] == "test"}


def _paths(p, sources):
    rows = matrix._index(p["selected_test_paths"], "path")
    same(len(rows), p["selected_test_path_count"], "selected test denominator differs")
    same(sorted(rows), sorted(sources), "matrix selected test path roster differs")
    for path, row in rows.items():
        same(row["candidate_source_state"], sources[path]["candidate_state"], "selected test source state differs")
        same(row["linked_master_requirement_ids"], sources[path]["linked_master_requirement_ids"],
             "selected test requirement roster differs")
        envs = matrix._index(row["environment_observations"], "python_version")
        same(list(envs), list(tested.VERSIONS), "selected test environment roster differs")
        for version, env in envs.items():
            counts = _counts_or_none(env["reported_outcome_counts"])
            same(env["tracked_path_observed"], counts is not None, "selected test availability differs")
            same(env["reported_case_count"], None if counts is None else sum(counts.values()),
                 "selected test case denominator differs")
        gate.require(row["test_execution_verified"] is False, "selected test claims unestablished authority")
    return rows


def _source_state(a, b):
    if a is None:
        return "added_selected_path"
    if b is None:
        return "removed_selected_path"
    if a["candidate_state"] != "present" or b["candidate_state"] != "present":
        return "unavailable_selected_source"
    return "same_selected_source" if a["candidate_entry"] == b["candidate_entry"] else "changed_selected_source"


def _source_view(row):
    if row is None:
        return None
    return {"candidate_source_state": row["candidate_state"],
            "candidate_git_entry": row["candidate_entry"],
            "linked_master_requirement_ids": row["linked_master_requirement_ids"],
            "linked_capability_ids": row["linked_capability_ids"]}


def _path_changes(old, new, old_sources, new_sources, old_formats=None, new_formats=None):
    rows = []
    old_formats = {} if old_formats is None else old_formats
    new_formats = {} if new_formats is None else new_formats
    for path in sorted(set(old) | set(new)):
        a, b = old.get(path), new.get(path)
        old_source, new_source = old_sources.get(path), new_sources.get(path)
        old_envs = {} if a is None else matrix._index(a["environment_observations"], "python_version")
        new_envs = {} if b is None else matrix._index(b["environment_observations"], "python_version")
        changes = []
        for version in tested.VERSIONS:
            before, after = old_envs.get(version), new_envs.get(version)
            changes.append({
                "python_version": version,
                **_count_change(None if before is None else before["reported_outcome_counts"],
                                None if after is None else after["reported_outcome_counts"],
                                old_formats.get(version), new_formats.get(version)),
            })
        rows.append({
            "path": path,
            "previous_source": _source_view(old_source),
            "current_source": _source_view(new_source),
            "source_state": _source_state(old_source, new_source),
            "environment_changes": changes,
            "historical_test_success_carried_forward": False,
            "current_source_review_required": new_source is not None,
        })
    return rows


def _requirement_changes(old, new, rows, states_roster=REPORT_STATES):
    old_reqs = matrix._index(old["requirements"], "requirement_id")
    new_reqs = matrix._index(new["requirements"], "requirement_id")
    same(len(old_reqs), old["requirement_count"], "previous requirement denominator differs")
    same(len(new_reqs), new["requirement_count"], "current requirement denominator differs")
    paths = matrix._index(rows, "path")
    result = []
    for ident in sorted(set(old_reqs) | set(new_reqs)):
        before, after = old_reqs.get(ident), new_reqs.get(ident)
        a = [] if before is None else before["selected_test_paths"]
        b = [] if after is None else after["selected_test_paths"]
        for selected, row in ((a, before), (b, after)):
            if row is not None:
                same(len(selected), row["selected_test_path_count"], "requirement selected test denominator differs")
                gate.require(len(set(selected)) == len(selected) and set(selected) <= set(paths),
                             "unknown or duplicate requirement test anchor")
        common = sorted(set(a) & set(b))
        environments = []
        for index, version in enumerate(tested.VERSIONS):
            states = Counter(paths[path]["environment_changes"][index]["observation_state"] for path in common)
            environments.append({
                "python_version": version,
                "common_selected_path_observation_state_counts": {state: states[state] for state in states_roster},
                "common_paths_with_changed_reported_counts": [path for path in common if
                    paths[path]["environment_changes"][index]["observation_state"] == "changed_reported_counts"],
                "current_paths_without_observed_counts": [path for path in b if
                    paths[path]["environment_changes"][index]["current_counts"] is None],
            })
        result.append({
            "requirement_id": ident,
            "previous_requirement_observed": before is not None,
            "current_requirement_observed": after is not None,
            "previous_selected_test_paths": a,
            "current_selected_test_paths": b,
            "added_selected_test_paths": sorted(set(b) - set(a)),
            "removed_selected_test_paths": sorted(set(a) - set(b)),
            "common_selected_test_paths": common,
            "environments": environments,
            "current_requirement_review_required": after is not None,
            "requirement_closed": False,
        })
    return result


def capture(repository, previous, previous_pin, previous_inputs,
            current, current_pin, current_inputs, *, authorized=False):
    gate.require(authorized is True, "explicit private test transition authorization required")
    a = raw_replay._header(previous, previous_pin)
    b = raw_replay._header(current, current_pin)
    old, new = _identity(a, b)
    return _project(repository, previous, previous_pin, previous_inputs, current, current_pin,
                    current_inputs, a, b, old, new)


def _project(repository, previous, previous_pin, previous_inputs, current, current_pin,
             current_inputs, a, b, old, new, *, cross_pr=False):
    """Internal shared projection. Public callers must validate scope first.

    A cross-PR caller uses a separate outer schema and independently pinned
    native acceptance. Never use this helper as a public verifier.
    """
    gate.require(previous_pin != current_pin, "two distinct test matrix observations required")
    root = Path(repository).resolve(strict=True)
    for p, inputs in ((a, previous_inputs), (b, current_inputs)):
        value, pin, matrix_inputs, _ = inputs
        same(pin, p["matrix_sha256"], "transition native matrix pin differs")
        gate.require(Path(matrix_inputs[0]).resolve(strict=True) == root, "test replay repository differs")
        same(value["payload"]["identity"], p["identity"], "transition matrix candidate identity differs")
    old_matrix, old_pin = previous_inputs[:2]
    new_matrix, new_pin = current_inputs[:2]
    old_sources = _sources(old_matrix, old_pin)
    new_sources = _sources(new_matrix, new_pin)
    old_envs, new_envs = _envs(a), _envs(b)
    old_formats = {key: tested.receipt_format(row["receipt"]) for key, row in old_envs.items()}
    new_formats = {key: tested.receipt_format(row["receipt"]) for key, row in new_envs.items()}
    event_format = any(fmt not in (None, tested.LEGACY_FORMAT)
                       for fmt in (*old_formats.values(), *new_formats.values()))
    states_roster = EVENT_REPORT_STATES if event_format else REPORT_STATES
    environments = _environment_change(old_envs, new_envs, event_format=event_format)
    rows = _path_changes(_paths(a, old_sources), _paths(b, new_sources), old_sources, new_sources,
                         old_formats, new_formats)
    requirements = _requirement_changes(a, b, rows, states_roster)
    tested.verify(previous, previous_pin, *previous_inputs, authorized=True)
    tested.verify(current, current_pin, *current_inputs, authorized=True)
    git = gate.Git(root)
    source_counts = Counter(row["source_state"] for row in rows)
    environment_counts = []
    for index, version in enumerate(tested.VERSIONS):
        states = Counter(row["environment_changes"][index]["observation_state"] for row in rows)
        environment_counts.append({"python_version": version,
                                   "path_observation_state_counts": {state: states[state] for state in states_roster}})
    schema = ("issue160-cross-pr-pytest-projection/2" if event_format else
              "issue160-cross-pr-pytest-projection/1") if cross_pr else (EVENT_SCHEMA if event_format else SCHEMA)
    result = gate.seal(schema, {
        "previous_observation_sha256": previous_pin,
        "current_observation_sha256": current_pin,
        "previous_matrix_sha256": old_pin,
        "current_matrix_sha256": new_pin,
        "previous_identity": old,
        "current_identity": new,
        "head_relation": continuity._relation(git, old["head_sha"], new["head_sha"]),
        "base_relation": continuity._relation(git, old["base_sha"], new["base_sha"]),
        "same_checkout_commit": old["checkout_sha"] == new["checkout_sha"],
        "same_checkout_tree": old["checkout_tree_sha"] == new["checkout_tree_sha"],
        "same_workflow_attempt": (old["run_id"], old["run_attempt"]) == (new["run_id"], new["run_attempt"]),
        "same_checklist": old_matrix["payload"]["checklist_sha256"] == new_matrix["payload"]["checklist_sha256"],
        "same_requirement_mapping": old_matrix["payload"]["extended_mapping_sha256"] ==
                                    new_matrix["payload"]["extended_mapping_sha256"],
        "same_capability_spec": old_matrix["payload"]["extended_capability_spec_sha256"] ==
                                new_matrix["payload"]["extended_capability_spec_sha256"],
        "environment_changes": environments,
        "selected_test_path_changes": rows,
        "selected_test_path_count": len(rows),
        "selected_test_source_state_counts": {state: source_counts[state] for state in SOURCE_STATES},
        "selected_path_environment_state_counts": environment_counts,
        "requirement_changes": requirements,
        "requirement_count": len(requirements),
        "previous_supplemental_observation_blockers": a["supplemental_observation_blockers"],
        "current_supplemental_observation_blockers": b["supplemental_observation_blockers"],
        "both_native_test_observations_replayed": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS) + (["Legacy testcase counts and outcome-event counts have different reporting bases and are not subtracted."] if event_format else []),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "pytest matrix transition exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private test transition authorization required")
    schema = report.get("schema")
    gate.require(schema in (SCHEMA, EVENT_SCHEMA), "unsupported test matrix transition schema")
    gate.open_envelope(report, schema, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "pytest matrix transition does not reproduce")
    return result


FIELDS = ("observation", "observation_sha256", "matrix", "matrix_sha256", "package",
          "package_sha256", "manifest_sha256", "archives")


def _descriptor(value, repository):
    gate.fields(value, FIELDS)
    for field in FIELDS:
        if field.endswith("_sha256"):
            gate._digest(value[field])
        else:
            gate.require(isinstance(value[field], str) and Path(value[field]).is_absolute(),
                         "absolute private input path required")
    obs = gate.read_json(value["observation"])
    raw_replay._header(obs, value["observation_sha256"])
    return (obs, value["observation_sha256"],
            (gate.read_json(value["matrix"]), value["matrix_sha256"],
             (repository, bundle._read_regular(value["package"], bundle.MAX_PACKAGE),
              value["manifest_sha256"], value["package_sha256"]), tested._read_archives(value["archives"])))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "previous-inputs", "current-inputs", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = p.parse_args(argv)
    try:
        prior, current = gate.read_json(a.previous_inputs), gate.read_json(a.current_inputs)
        gate.fields(prior, FIELDS)
        gate.fields(current, FIELDS)
        out = bundle._target(a.output, a.repository, prior["archives"], current["archives"])
        inputs = (a.repository, *_descriptor(prior, a.repository), *_descriptor(current, a.repository))
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(gate.read_json(a.report), a.report_sha256, *inputs,
                         authorized=a.confirm_private_custody))
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private pytest matrix transition unavailable; no regression conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
