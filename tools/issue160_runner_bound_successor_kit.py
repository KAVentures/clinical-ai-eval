"""Publish one private successor review kit from original runner inputs.

This composes existing runner plan preparation, exact native source
handoff, observation and manual worklist adapters. Candidate plans in
the kit are proposed for review, not independently approved. Native
verification requires both original runner preparations, their
independent scope pins and provider/archive inputs.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_candidate_successor_handoff as handoff
from . import issue160_candidate_successor_worklist as worklist
from . import issue160_ci_evidence as ci
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory
from . import issue160_runner_plan_preparation as runner

SCHEMA = "issue160-runner-bound-successor-review-kit/1"
MANIFEST = "successor-manifest.json"
DOCUMENTS = ("previous-ci-plan.json", "successor-ci-plan.json", "handoff-plan.json",
             "source.json", "observation.json", "worklist.json")
MEMBERS = (*DOCUMENTS, "worklist.csv")
ORIGINALS = ("preparation.json", "scope.json", "run.json", "jobs.json", "artifacts.json", "installed.zip")
MAX_MANIFEST_BYTES = 64 * 1024
MAX_BYTES = directory.MAX_DIRECTORY_BYTES
FLAGS = tuple(sorted(set(worklist.FLAGS) | set(runner.FLAGS) | {
    "generated_plans_independently_approved", "directory_safe_to_disclose",
    "directory_encrypted",
}))
LIMITATIONS = (
    "Both exact runner preparations are independently pinned and reproduced from original provider and archive inputs.",
    "The generated plans, exact native source comparison, observations and navigation are derived review materials.",
    "The original archives and raw provider exports are not copied into the review kit.",
    "Exact retained byte reproduction is not execution authentication, independent plan approval or semantic review.",
    "The workspace is private and not encrypted. No review, clinical qualification or merge authority is established.",
)


def same(a, b, message):
    handoff.same(a, b, message)


def _candidate(repository, report, pin, inputs):
    gate.require(isinstance(inputs, (tuple, list)) and len(inputs) == 6,
                 "exact runner preparation input roster required")
    return runner.export_candidate(report, pin, repository, *inputs, authorized=True)


def _components(repository, previous, previous_pin, previous_inputs,
                successor, successor_pin, successor_inputs,
                old_report, old_pin, new_report, new_pin):
    old = _candidate(repository, previous, previous_pin, previous_inputs)
    new = _candidate(repository, successor, successor_pin, successor_inputs)
    plans = (old, ci.pin_plan(old), new, ci.pin_plan(new))
    frozen = handoff.freeze(*plans, authorized=True)
    inputs = (repository, frozen, frozen["sha256"], *plans)
    source = handoff.capture_source(*inputs, authorized=True)
    observed = handoff.observe(*inputs, source, source["sha256"],
                               old_report, old_pin, new_report, new_pin, authorized=True)
    tasks = worklist._project(source, observed)
    return old, new, frozen, source, observed, tasks


def _files(components):
    gate.require(len(components) == len(DOCUMENTS), "exact successor kit component roster required")
    files, total = {}, 0
    for name, value in zip(DOCUMENTS, components):
        raw = directory._json(value)
        gate.require(0 < len(raw) <= gate.MAX_DOC_BYTES and total+len(raw) <= MAX_BYTES,
                     "successor kit byte budget exceeded")
        files[name] = raw
        total += len(raw)
    csv = worklist._csv(components[-1])
    gate.require(total+len(csv) <= MAX_BYTES, "successor kit aggregate byte budget exceeded")
    files["worklist.csv"] = csv
    return files


def _manifest(components, files, previous_pin, successor_pin):
    old, new, frozen, source, observed, tasks = components
    same(sorted(files), sorted(MEMBERS), "successor kit member roster differs")
    pins = dict(zip(DOCUMENTS, (ci.pin_plan(old), ci.pin_plan(new), frozen["sha256"],
                               source["sha256"], observed["sha256"], tasks["sha256"])))
    p = observed["payload"]
    result = gate.seal(SCHEMA, {
        "previous_runner_preparation_sha256": previous_pin,
        "successor_runner_preparation_sha256": successor_pin,
        "previous_identity": p["previous_identity"], "successor_identity": p["successor_identity"],
        "previous_assessment_sha256": p["previous_assessment_sha256"],
        "successor_assessment_sha256": p["successor_assessment_sha256"],
        "successor_assessment_state": p["successor_assessment_state"],
        "source_review_task_count": tasks["payload"]["source_review_task_count"],
        "current_blocker_count": tasks["payload"]["current_blocker_count"],
        "task_count": tasks["payload"]["task_count"],
        "members": [{"name": name, "size_bytes": len(files[name]), "sha256": bundle._sha(files[name]),
                     "canonical_pin": pins.get(name)} for name in sorted(files)],
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    raw = directory._json(result)
    gate.require(len(raw) <= MAX_MANIFEST_BYTES and
                 sum(len(item) for item in files.values())+len(raw) <= MAX_BYTES,
                 "successor kit manifest or aggregate byte budget exceeded")
    return result


def build(repository, previous, previous_pin, previous_inputs, successor, successor_pin, successor_inputs,
          old_report=None, old_pin=None, new_report=None, new_pin=None, *, authorized=False):
    gate.require(authorized is True, "explicit private successor kit authorization required")
    components = _components(repository, previous, previous_pin, previous_inputs,
                             successor, successor_pin, successor_inputs,
                             old_report, old_pin, new_report, new_pin)
    files = _files(components)
    return _manifest(components, files, previous_pin, successor_pin), files


def publish(target, repository, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private successor kit authorization required")
    root = bundle._target(target, repository)
    manifest, files = build(repository, *inputs, authorized=True)
    root.mkdir(mode=0o700)
    for name in sorted(files):
        bundle._write_private(root / name, files[name])
    gate.write_json(root / MANIFEST, manifest)
    return manifest


def _read(root, pin):
    root = Path(root)
    gate.require(root.is_dir() and not root.is_symlink(), "private successor kit directory required")
    expected_names = set(MEMBERS) | {MANIFEST}
    actual = set()
    for path in root.iterdir():
        gate.require(path.name in expected_names and path.is_file() and not path.is_symlink(),
                     "unexpected successor kit member")
        actual.add(path.name)
    same(sorted(actual), sorted(expected_names), "incomplete successor kit member roster")
    raw = bundle._read_regular(root / MANIFEST, MAX_MANIFEST_BYTES)
    manifest = bundle._json(raw)
    gate.require(raw == directory._json(manifest), "noncanonical successor kit manifest")
    p = gate.open_envelope(manifest, SCHEMA, pin)
    gate.fields(p, ("previous_runner_preparation_sha256", "successor_runner_preparation_sha256",
                    "previous_identity", "successor_identity", "previous_assessment_sha256",
                    "successor_assessment_sha256", "successor_assessment_state",
                    "source_review_task_count", "current_blocker_count", "task_count", "members",
                    "private_custody_required", "independent_review_required",
                    "closed_requirement_count", *FLAGS, "limitations"))
    for field in ("previous_runner_preparation_sha256", "successor_runner_preparation_sha256"):
        gate._digest(p[field])
    for field in ("previous_assessment_sha256", "successor_assessment_sha256"):
        if p[field] is not None:
            gate._digest(p[field])
    for field in ("previous_identity", "successor_identity"):
        ci._identity_fields(p[field])
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and all(p[key] is False for key in FLAGS), "successor kit claims unestablished authority")
    same(p["closed_requirement_count"], 0, "successor kit cannot close requirements")
    same(p["limitations"], list(LIMITATIONS), "successor kit limitations differ")
    gate.require(p["successor_assessment_state"] in ("not_supplied", "observed_incomplete", "observed_complete"),
                 "invalid successor kit assessment state")
    for field in ("source_review_task_count", "task_count"):
        gate.require(type(p[field]) is int and 0 <= p[field] <= worklist.MAX_TASKS,
                     "invalid successor kit task count")
    missing = p["successor_assessment_state"] == "not_supplied"
    gate.require((p["successor_assessment_sha256"] is None) == missing,
                 "successor kit assessment pin availability differs")
    if missing:
        gate.require(p["current_blocker_count"] is None, "missing successor claims blocker denominator")
    else:
        count = p["current_blocker_count"]
        gate.require(type(count) is int and 0 <= count <= p["task_count"],
                     "invalid current blocker count")
        same(count == 0, p["successor_assessment_state"] == "observed_complete",
             "successor kit completeness differs")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) == len(MEMBERS), "successor kit member roster differs")
    total = len(raw)
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256", "canonical_pin"))
        gate.require(type(row["size_bytes"]) is int and 0 < row["size_bytes"] <= gate.MAX_DOC_BYTES,
                     "invalid successor kit member size")
        gate._digest(row["sha256"])
        if row["name"] in DOCUMENTS:
            gate._digest(row["canonical_pin"])
        else:
            gate.require(row["canonical_pin"] is None, "CSV member claims canonical document pin")
        total += row["size_bytes"]
    same([row["name"] for row in rows], sorted(MEMBERS), "successor kit member paths differ")
    gate.require(total <= MAX_BYTES, "successor kit aggregate byte budget exceeded")
    files = {}
    for row in rows:
        content = bundle._read_regular(root / row["name"], row["size_bytes"])
        same(len(content), row["size_bytes"], "successor kit member size differs")
        same(bundle._sha(content), row["sha256"], "successor kit member digest differs")
        files[row["name"]] = content
    return manifest, files


def verify(target, pin, repository, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private successor kit authorization required")
    actual, files = _read(target, pin)
    gate.require(len(inputs) >= 6, "exact successor runner inputs required")
    same(actual["payload"]["previous_runner_preparation_sha256"], inputs[1],
         "independent previous preparation pin differs")
    same(actual["payload"]["successor_runner_preparation_sha256"], inputs[4],
         "independent successor preparation pin differs")
    expected, expected_files = build(repository, *inputs, authorized=True)
    same(actual, expected, "successor kit manifest does not reproduce")
    gate.require(files == expected_files, "successor kit exact member bytes do not reproduce")
    current, current_files = _read(target, pin)
    same(current, actual, "successor kit manifest changed during verification")
    gate.require(current_files == files, "successor kit members changed during verification")
    return expected


def _originals(root, preparation_pin, scope_pin):
    root = Path(root)
    gate.require(root.is_dir() and not root.is_symlink(), "private original runner directory required")
    names = set()
    for path in root.iterdir():
        gate.require(path.name in ORIGINALS and path.is_file() and not path.is_symlink(),
                     "unexpected original runner input")
        names.add(path.name)
    same(sorted(names), sorted(ORIGINALS), "incomplete original runner input roster")
    values = [gate.read_json(root / name) for name in ORIGINALS[:-1]]
    report, scope, run, jobs, artifacts = values
    return report, preparation_pin, (scope, scope_pin, run, jobs, artifacts,
                                     ci._archive_bytes(root / "installed.zip"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("publish", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "directory", "previous-originals", "previous-preparation-sha256",
                    "previous-scope-sha256", "successor-originals", "successor-preparation-sha256",
                    "successor-scope-sha256"):
            command.add_argument("--" + key, required=True)
        for key in ("previous-assessment", "previous-assessment-sha256",
                    "successor-assessment", "successor-assessment-sha256"):
            command.add_argument("--" + key)
        if action == "verify":
            command.add_argument("--manifest-sha256", required=True)
            command.add_argument("--output", required=True)
        command.add_argument("--confirm-private-custody", required=True, action="store_true")
    a = parser.parse_args(argv)
    try:
        # Keep published and verification outputs outside the original
        # input roots as well as outside the reviewed repository.
        protected = (a.repository, a.previous_originals, a.successor_originals)
        target = bundle._target(a.directory, *protected) if a.action == "publish" else a.directory
        output = None if a.action == "publish" else bundle._target(a.output, *protected, a.directory)
        inputs = (*_originals(a.previous_originals, a.previous_preparation_sha256, a.previous_scope_sha256),
                  *_originals(a.successor_originals, a.successor_preparation_sha256, a.successor_scope_sha256),
                  *handoff._optional(a.previous_assessment, a.previous_assessment_sha256),
                  *handoff._optional(a.successor_assessment, a.successor_assessment_sha256))
        auth = a.confirm_private_custody
        if a.action == "publish":
            result = publish(target, a.repository, *inputs, authorized=auth)
        else:
            result = verify(target, a.manifest_sha256, a.repository, *inputs, authorized=auth)
            gate.write_json(output, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private successor kit unavailable; no review or merge authority established.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
