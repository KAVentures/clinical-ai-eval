"""Private, deterministic, spreadsheet-safe navigation export for the review queue.

The output directory contains derived JSON and CSV only. The byte custody
check verifies the exact manifest and regenerated views; full verification
additionally replays the original native evidence through the queue tool.
Neither authenticates the manifest author nor establishes review closure.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

from . import issue160_cross_pr_review_queue as queue
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as private

MANIFEST = "issue160-cross-pr-review-queue-directory/1"
CUSTODY = "issue160-cross-pr-review-queue-directory-custody/1"
MANIFEST_NAME = "manifest.json"
QUEUE_NAME = "review-queue.json"
TASKS_NAME = "review-tasks.csv"
LINKS_NAME = "navigation-links.csv"
SUMMARY_NAME = "task-groups.csv"
NAMES = tuple(sorted((QUEUE_NAME, TASKS_NAME, LINKS_NAME, SUMMARY_NAME)))
LIMITS = {QUEUE_NAME: gate.MAX_DOC_BYTES, TASKS_NAME: private.MAX_CSV_BYTES,
          LINKS_NAME: private.MAX_CSV_BYTES, SUMMARY_NAME: 64 * 1024, MANIFEST_NAME: 64 * 1024}
MAX_BYTES = 100 * 1024 * 1024
FLAGS = tuple(sorted(set(queue.FLAGS) | {
    "manifest_author_authenticated", "directory_safe_to_disclose",
    "provider_authenticity_established", "review_task_assignment_established",
}))
LIMITATIONS = (
    "This directory is a private navigation export, not an independent clinical evidence source.",
    "Canonical JSON retains exact values; CSV formula-like content is escaped for navigation.",
    "Byte custody inspection regenerates views from the retained pinned queue, not original native evidence.",
    "Full verification independently replays the original queue inputs.",
    "The tool does not encrypt these files; the operator must use restricted private storage.",
    "No review, task execution, clinical qualification, merge or deployment authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _json(value):
    return gate.canonical(value) + b"\n"


def _validate(value, pin):
    p = queue._header(value, queue.REPORT, pin, queue.FLAGS)
    for name in ("plan_sha256", "test_assurance_sha256", "changed_tests_sha256",
                 "capability_delta_sha256", "native_acceptance_sha256", "source_handoff_sha256",
                 "current_matrix_sha256"):
        gate._digest(p[name])
    gate.require(p["all_declared_input_observations_reproduced"] is True,
                 "retained queue claims no native reproduction")
    tasks = p["tasks"]
    gate.require(isinstance(tasks, list) and 0 < len(tasks) <= queue.MAX_TASKS,
                 "bounded review task roster required")
    same(len(tasks), p["task_count"], "retained task denominator differs")
    ids = set()
    counts = Counter()
    for task in tasks:
        gate.fields(task, ("task_id", "group", "subject", "reasons", "context", "role_proposed",
                           "independent_review_required", "task_closed", "historical_approval_transferred"))
        ident = gate._digest(task["task_id"])
        group = task["group"]
        gate.require(group in queue.GROUPS and ident not in ids, "invalid or duplicate task")
        same(ident, queue._subject_id(p["plan_sha256"], group, task["subject"]), "task identity differs")
        gate.require(task["independent_review_required"] is True and task["task_closed"] is False
                     and task["historical_approval_transferred"] is False, "task claims authority")
        same(task["role_proposed"], queue.ROLES[group], "proposed reviewer role differs")
        reasons = task["reasons"]
        gate.require(isinstance(reasons, list) and bool(reasons)
                     and all(isinstance(reason, str) and reason for reason in reasons),
                     "invalid task reason roster")
        same(reasons, sorted(set(reasons)), "noncanonical task reason roster")
        counts[group] += 1
        ids.add(ident)
    same(p["task_group_counts"], {group: counts[group] for group in queue.GROUPS},
         "review task group denominators differ")
    same(tasks, sorted(tasks, key=lambda row: (queue.GROUPS.index(row["group"]), gate.canonical(row["subject"]))),
         "noncanonical task order")
    edges = p["navigation_links"]
    gate.require(isinstance(edges, list) and len(edges) <= queue.MAX_LINKS,
                 "bounded navigation link roster required")
    same(len(edges), p["navigation_link_count"], "retained link denominator differs")
    for row in edges:
        gate.fields(row, ("from_task_id", "to_task_id", "relation"))
        gate.require(row["from_task_id"] in ids and row["to_task_id"] in ids
                     and row["from_task_id"] != row["to_task_id"], "unknown or self navigation edge")
    same(edges, queue._link_tasks(tasks), "retained navigation link roster does not reproduce")
    return p


def _csvs(p):
    def tasks():
        for row in p["tasks"]:
            s, c = row["subject"], row["context"]
            yield (row["task_id"], row["group"], row["role_proposed"],
                   s.get("requirement_id"), s.get("path"), s.get("python_version"),
                   s.get("origin"), s.get("label"), s.get("candidate_pr"),
                   private._join(row["reasons"]), c.get("current_source_state", c.get("source_state")),
                   c.get("current_path_observation_state"), c.get("current_receipt_state"),
                   c.get("current_job_conclusion"), c.get("current_required_success_observed"),
                   private._join(c.get("current_requirement_ids", [])), c.get("review_wave"),
                   c.get("remaining_gap"), row["task_closed"], row["independent_review_required"])
    return {
        TASKS_NAME: private._csv(("task_id", "group", "role_proposed", "requirement_id", "path",
                                  "python_version", "blocker_origin", "blocker_label", "candidate_pr",
                                  "reasons", "source_state", "test_path_observation_state", "receipt_state",
                                  "job_conclusion", "job_required_success_observed", "linked_current_requirements",
                                  "proposed_review_wave", "remaining_gap", "task_closed",
                                  "independent_review_required"), tasks()),
        LINKS_NAME: private._csv(("from_task_id", "to_task_id", "relation"),
                                 ((r["from_task_id"], r["to_task_id"], r["relation"])
                                  for r in p["navigation_links"])),
        SUMMARY_NAME: private._csv(("task_group", "task_count", "proposed_role"),
                                   ((group, p["task_group_counts"][group], queue.ROLES[group])
                                    for group in queue.GROUPS)),
    }


def _rows(files):
    gate.require(set(files) == set(NAMES), "exact private review queue export roster required")
    total = 0
    result = []
    for name in NAMES:
        raw = files[name]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= LIMITS[name],
                     "invalid private export member size")
        total += len(raw)
        gate.require(total <= MAX_BYTES, "private review queue export exceeds aggregate budget")
        result.append({"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw)})
    return result


def build(value, pin, *, authorized=False):
    """Prepare deterministic views from an independently pinned retained queue.

    This operation does not replay the native evidence. Use the public
    prepare/verify operations for a full native reproduction.
    """
    gate.require(authorized is True, "explicit private review queue export authorization required")
    p = _validate(value, pin)
    files = {QUEUE_NAME: _json(value), **_csvs(p)}
    manifest = gate.seal(MANIFEST, {
        "queue_sha256": pin, "plan_sha256": p["plan_sha256"],
        "previous_identity": p["previous_identity"], "current_identity": p["current_identity"],
        "task_count": p["task_count"], "navigation_link_count": p["navigation_link_count"],
        "task_group_counts": p["task_group_counts"], "members": _rows(files),
        "private_custody_required": True, "encrypted_by_tool": False,
        "native_replay_performed_by_export_builder": False,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    files[MANIFEST_NAME] = _json(manifest)
    gate.require(len(files[MANIFEST_NAME]) <= LIMITS[MANIFEST_NAME], "private manifest exceeds limit")
    gate.require(sum(map(len, files.values())) <= MAX_BYTES, "private export aggregate budget exceeded")
    return manifest, files


def _manifest(value, pin):
    p = gate.open_envelope(value, MANIFEST, pin)
    gate.fields(p, ("queue_sha256", "plan_sha256", "previous_identity", "current_identity",
                    "task_count", "navigation_link_count", "task_group_counts", "members",
                    "private_custody_required", "encrypted_by_tool", "native_replay_performed_by_export_builder",
                    *FLAGS, "limitations"))
    gate._digest(p["queue_sha256"])
    gate._digest(p["plan_sha256"])
    gate.require(p["private_custody_required"] is True and p["encrypted_by_tool"] is False
                 and p["native_replay_performed_by_export_builder"] is False
                 and all(p[key] is False for key in FLAGS), "manifest claims authority")
    same(p["limitations"], list(LIMITATIONS), "manifest limitations differ")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) == len(NAMES), "invalid private export roster")
    names = []
    total = 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name, size = row["name"], row["size_bytes"]
        gate.require(isinstance(name, str) and name in NAMES, "unexpected manifest member")
        names.append(name)
        gate.require(type(size) is int and 0 < size <= LIMITS[name], "invalid manifest member size")
        total += size
        gate._digest(row["sha256"])
    same(names, list(NAMES), "noncanonical export member roster")
    gate.require(total <= MAX_BYTES, "private export aggregate budget exceeded")
    return p


def _read(directory, pin):
    root = Path(directory)
    expected = sorted((*NAMES, MANIFEST_NAME))
    entries, before = bundle._capture_directory(root, expected, label="review queue")
    gate._preflight_directory_bytes(before, LIMITS, MAX_BYTES)
    raw = bundle._read_regular(entries[MANIFEST_NAME], LIMITS[MANIFEST_NAME])
    manifest = bundle._json(raw)
    p = _manifest(manifest, pin)
    gate.require(raw == _json(manifest), "noncanonical private manifest bytes")
    sizes = {row["name"]: row["size_bytes"] for row in p["members"]}
    sizes[MANIFEST_NAME] = len(raw)
    gate._preflight_directory_bytes(before, LIMITS, MAX_BYTES, exact_sizes=sizes)
    files = {MANIFEST_NAME: raw}
    total = len(raw)
    for row in p["members"]:
        name = row["name"]
        data = bundle._read_regular(entries[name], min(row["size_bytes"], MAX_BYTES-total))
        total += len(data)
        same(len(data), row["size_bytes"], "private export member byte size differs")
        same(bundle._sha(data), row["sha256"], "private export member digest differs")
        files[name] = data
    bundle._confirm_directory(root, expected, before, label="review queue")
    return manifest, files


def inspect_custody(directory, pin, queue_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private review queue export authorization required")
    manifest, files = _read(directory, pin)
    same(manifest["payload"]["queue_sha256"], gate._digest(queue_pin), "independent review queue pin differs")
    value = bundle._json(files[QUEUE_NAME])
    rebuilt, expected = build(value, queue_pin, authorized=True)
    same(manifest, rebuilt, "private export manifest does not reproduce")
    gate.require(expected == files, "private export views do not reproduce")
    return gate.seal(CUSTODY, {
        "manifest_sha256": pin, "queue_sha256": queue_pin,
        "member_count": len(files), "total_retained_bytes": sum(map(len, files.values())),
        "retained_bytes_match": True, "derived_navigation_views_regenerated": True,
        "native_replay_performed": False, "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


def prepare(directory, value, pin, *inputs, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private review queue export authorization required")
    root = private._location(directory, inputs[0], *protected)
    actual = queue.verify(value, pin, *inputs, authorized=True)
    manifest, files = build(actual, pin, authorized=True)
    root.mkdir(mode=0o700)
    for name in NAMES:
        bundle._write_private(root / name, files[name])
    entries, before = bundle._capture_directory(root, NAMES, label="review queue publication")
    for name in NAMES:
        gate.require(bundle._read_regular(entries[name], len(files[name])) == files[name],
                     "published private export member differs")
    bundle._confirm_directory(root, NAMES, before, label="review queue publication")
    bundle._write_private(root / MANIFEST_NAME, files[MANIFEST_NAME])
    retained, checked = _read(root, manifest["sha256"])
    same(retained, manifest, "published private export manifest differs")
    gate.require(checked == files, "published private export differs")
    return manifest


def verify(directory, manifest_pin, value, pin, *inputs, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private review queue export authorization required")
    root = private._location(directory, inputs[0], *protected, existing=True)
    manifest, retained = _read(root, manifest_pin)
    same(manifest["payload"]["queue_sha256"], gate._digest(pin), "independent review queue pin differs")
    gate.require(retained[QUEUE_NAME] == _json(value), "supplied queue differs from retained bytes")
    actual = queue.verify(value, pin, *inputs, authorized=True)
    result, files = build(actual, pin, authorized=True)
    same(manifest, result, "private export manifest does not reproduce")
    gate.require(files == retained, "private export does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "inspect", "verify"))
    parser.add_argument("--directory", required=True)
    parser.add_argument("--queue-sha256", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output")
    for name in ("repository", "plan", "plan-sha256", "native-plan", "native-acceptance", "handoff",
                 "previous-package", "current-package", "previous-test-directory", "current-test-directory",
                 "test-plan", "test-assurance", "changed-tests", "capability-plan", "capability-delta", "queue"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private review queue export authorization required")
        locations = (args.repository, args.plan, args.native_plan, args.native_acceptance, args.handoff,
                     args.previous_package, args.current_package, args.previous_test_directory,
                     args.current_test_directory, args.test_plan, args.test_assurance, args.changed_tests,
                     args.capability_plan, args.capability_delta, args.queue)
        if args.action == "inspect":
            gate.require(args.manifest_sha256 and args.output and all(x is None for x in (*locations, args.plan_sha256)),
                         "custody inspection requires only directory, pins and fresh output")
            output = bundle._target(args.output, args.directory)
            value = inspect_custody(args.directory, args.manifest_sha256, args.queue_sha256, authorized=True)
            gate.write_json(output, value)
        else:
            gate.require(all(locations) and args.plan_sha256 and args.output is None,
                         "native export requires complete original inputs")
            protected = locations[1:]
            previous = bundle._read_regular(args.previous_package, bundle.MAX_PACKAGE)
            current = bundle._read_regular(args.current_package, bundle.MAX_PACKAGE)
            inputs = (args.repository, gate.read_json(args.plan), args.plan_sha256,
                      gate.read_json(args.native_plan), gate.read_json(args.native_acceptance),
                      gate.read_json(args.handoff), previous, current,
                      queue.assurance._read_side(args.previous_test_directory),
                      queue.assurance._read_side(args.current_test_directory),
                      gate.read_json(args.test_plan), gate.read_json(args.test_assurance),
                      gate.read_json(args.changed_tests), gate.read_json(args.capability_plan),
                      gate.read_json(args.capability_delta))
            retained = gate.read_json(args.queue)
            if args.action == "prepare":
                gate.require(args.manifest_sha256 is None, "prepare does not accept existing manifest pin")
                value = prepare(args.directory, retained, args.queue_sha256, *inputs,
                                protected=protected, authorized=True)
            else:
                gate.require(args.manifest_sha256, "verify requires independent directory manifest pin")
                value = verify(args.directory, args.manifest_sha256, retained, args.queue_sha256,
                               *inputs, protected=protected, authorized=True)
        print(value["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError):
        print("private cross-PR review queue export refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
