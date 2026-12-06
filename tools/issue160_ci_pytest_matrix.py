"""Capture and reconcile minimized test-matrix receipts for one PR attempt.

The capture command runs after pytest on an approved CI runner. It
retains counts by exact tracked test path, not JUnit names, failure
messages, stdout or raw XML. The offline assessment checks the exact
native package, job/step metadata, archive bytes and local Git tree.
It does not rerun tests or authenticate the runner or provider exports.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import io
import os
from pathlib import Path
import stat
import sys
import zipfile

from . import issue160_capability_gate as cap
from . import issue160_ci_evidence as ci
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_private_combined_replay as bundle
from . import issue160_retained_pytest_report as junit
from . import issue160_pytest_event_junit as events

RECEIPT = "issue160-ci-pytest-summary/1"
EVENT_RECEIPT = "issue160-ci-pytest-summary/2"
LEGACY_FORMAT = "legacy_junit_testcase_elements"
REPORT = "issue160-ci-pytest-matrix-observation/1"
VERSIONS = ("3.9", "3.11", "3.12")
STEPS = ("Run the full self-test suite", "Retain minimized pytest evidence",
         "Upload minimized pytest evidence")
MEMBER = "pytest-summary.json"
MAX_RECEIPT_BYTES = 8 * 1024 * 1024
MAX_ARCHIVE_BYTES = MAX_RECEIPT_BYTES + 65536
MAX_TOTAL_ARCHIVE_BYTES = MAX_ARCHIVE_BYTES * len(VERSIONS)
STATES = ("not_observed", "archive_not_supplied", "receipt_reconciled")
FLAGS = tuple(sorted(set(bundle.FLAGS) | set(matrix.FLAGS) | {
    "runner_report_authenticity_established",
    "raw_junit_independently_replayed",
    "test_execution_independently_reproduced",
    "individual_requirement_test_success_established",
    "complete_test_selection_established",
    "all_code_reviewed",
}))
LIMITATIONS = (
    "The receipt contains selected counts and commitments, not raw JUnit bytes or testcase names.",
    "Runner-local capture is not independent test execution or an identity attestation.",
    "Offline replay associates retained archives with exact exported provider metadata; export authenticity remains unestablished.",
    "Path-level outcomes do not establish clinical coverage or per-requirement test success.",
    "Old attempts without these supplemental artifacts remain distinguishable from observed failures.",
    "No requirement closure, merge or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _version(version):
    gate.require(isinstance(version, str) and version in VERSIONS, "unsupported Python matrix environment")
    return version


def job_name(version):
    return "test (" + _version(version) + ")"


def artifact_name(identity, version):
    i = ci._identity_fields(identity)
    return "issue160-pytest-" + _version(version) + "-" + str(i["run_id"]) + "-" + str(i["run_attempt"])


def _checkout(repository, identity):
    i = ci._identity_fields(identity)
    independent.local_merge_identity(repository, i)
    git = gate.Git(repository)
    gate.require(git.object_format == "sha1", "GitHub checkout requires SHA-1")
    tree = git.tree(i["checkout_sha"])
    paths = {}
    for path, entry in sorted(tree.items()):
        if path.startswith("tests_unit/") and path.endswith(".py"):
            paths[path] = cap._artifact_status(entry)
            gate.require(len(paths) <= junit.cap_test_limit(), "tracked test path roster exceeds limit")
    gate.require(bool(paths), "no tracked test source paths observed")
    return gate._tree_digest(tree), paths


def _counts(value):
    gate.fields(value, junit.STATUSES)
    for count in value.values():
        gate.require(type(count) is int and 0 <= count <= junit.MAX_CASES,
                     "invalid bounded reported testcase count")
    gate.require(sum(value.values()) <= junit.MAX_CASES, "reported testcase count exceeds limit")
    return dict(value)


def _sum(rows):
    counts = Counter({key: 0 for key in junit.STATUSES})
    for row in rows:
        counts.update(_counts(row))
    return _counts(dict(counts))


def _projection(value, paths):
    """Validate all public summary denominators against the exact tracked roster."""
    gate.fields(value, ("reported_suite_count", "reported_suite_summaries", "reported_case_count",
                        "reported_outcome_counts", "association_outcome_counts", "selected_test_paths",
                        "selected_test_path_count", "selected_test_paths_with_reported_cases",
                        "selected_test_paths_without_reported_cases"))
    counts = _counts(value["reported_outcome_counts"])
    same(value["reported_case_count"], sum(counts.values()), "reported global testcase denominator differs")
    suites = value["reported_suite_summaries"]
    gate.require(isinstance(suites, list) and 1 <= len(suites) <= junit.MAX_CASES,
                 "bounded reported suite roster required")
    same(value["reported_suite_count"], len(suites), "reported suite denominator differs")
    for pos, suite in enumerate(suites, 1):
        gate.fields(suite, ("suite_position", "outcome_counts", "case_count"))
        same(suite["suite_position"], pos, "reported suite order differs")
        same(suite["case_count"], sum(_counts(suite["outcome_counts"]).values()),
             "reported suite case denominator differs")
    same(_sum(row["outcome_counts"] for row in suites), counts, "reported suite counts differ from global counts")
    associations = value["association_outcome_counts"]
    gate.fields(associations, junit.ASSOCIATIONS)
    same(_sum(associations.values()), counts, "reported association denominator differs")
    rows = value["selected_test_paths"]
    gate.require(isinstance(rows, list) and len(rows) == len(paths), "tracked test path roster differs")
    same(value["selected_test_path_count"], len(paths), "tracked test path denominator differs")
    same([row["path"] for row in rows], sorted(paths), "tracked test path roster differs")
    present, unavailable, observed = [], [], 0
    for row in rows:
        gate.fields(row, ("path", "candidate_source_state", "reported_outcome_counts",
                          "reported_case_count", "association_state", "test_execution_verified",
                          "complete_test_coverage_established"))
        state = paths[row["path"]]
        same(row["candidate_source_state"], state, "tracked test path state differs")
        outcome = _counts(row["reported_outcome_counts"])
        count = sum(outcome.values())
        same(row["reported_case_count"], count, "tracked test case denominator differs")
        expected_state = ("no_reported_case_for_path" if not count else
                          "reported_path_unavailable_in_candidate" if state != "present" else
                          "reported_cases_associated_by_exact_file_attribute")
        same(row["association_state"], expected_state, "reported path association state differs")
        gate.require(row["test_execution_verified"] is False
                     and row["complete_test_coverage_established"] is False,
                     "reported path claims unestablished authority")
        (present if state == "present" else unavailable).append(outcome)
        observed += bool(count)
    same(_sum(present), associations["selected_test_path"], "present tracked path denominator differs")
    same(_sum(unavailable), associations["unavailable_selected_test_path"],
         "unavailable tracked path denominator differs")
    same(value["selected_test_paths_with_reported_cases"], observed, "observed path denominator differs")
    same(value["selected_test_paths_without_reported_cases"], len(paths) - observed,
         "unobserved path denominator differs")
    return value


def _event_counts(value, summary):
    gate.fields(value, events.KINDS)
    for kind in events.KINDS:
        counts = _counts(value[kind])
        if kind in ("setup", "teardown", "collection"):
            gate.require(not counts["passed"] and not counts["failed"],
                         "invalid infrastructure event outcome")
        else:
            gate.require(not counts["error"], "invalid call or subtest event outcome")
    same(_sum(value.values()), summary["reported_outcome_counts"],
         "event kind totals differ from reported outcome totals")
    return value


def receipt_format(receipt):
    """Retained environment receipt format; absence denotes legacy v1."""
    if receipt is None:
        return None
    fmt = receipt.get("report_format", LEGACY_FORMAT)
    gate.require(fmt in (LEGACY_FORMAT, events.FORMAT), "unsupported test report format")
    return fmt


def make_receipt(repository, identity, version, raw):
    """Minimize the independently retained XML; never retain its private contents."""
    i = ci._identity_fields(identity)
    version = _version(version)
    complete_tree, paths = _checkout(repository, i)
    projection = _projection(junit.parse(raw, paths), paths)
    event_counts = events.inspect_report(raw)
    payload = {
        "identity": i,
        "python_version": version,
        "job_name": job_name(version),
        "artifact_name": artifact_name(i, version),
        "checkout_complete_tree_sha256": complete_tree,
        "tracked_test_path_roster_sha256": gate.digest(paths),
        "raw_junit_sha256": junit._sha(raw),
        "raw_junit_size_bytes": len(raw),
        "summary": projection,
        "raw_junit_included": False,
        "runner_identity_independently_attested": False,
        "clinical_validation": False,
    }
    schema = RECEIPT
    if event_counts is not None:
        schema = EVENT_RECEIPT
        payload.update(report_format=events.FORMAT,
                       event_kind_outcome_counts=_event_counts(event_counts, projection))
    result = gate.seal(schema, payload)
    gate.require(len(gate.canonical(result)) <= MAX_RECEIPT_BYTES, "minimized pytest receipt exceeds limit")
    return result


def _receipt(value, identity, version, complete_tree, paths):
    schema = value.get("schema")
    gate.require(schema in (RECEIPT, EVENT_RECEIPT), "unsupported minimized pytest receipt schema")
    p = gate.open_envelope(value, schema, value["sha256"])
    gate.require(len(gate.canonical(value)) <= MAX_RECEIPT_BYTES, "minimized pytest receipt exceeds limit")
    extra = ("report_format", "event_kind_outcome_counts") if schema == EVENT_RECEIPT else ()
    gate.fields(p, ("identity", "python_version", "job_name", "artifact_name",
                    "checkout_complete_tree_sha256", "tracked_test_path_roster_sha256",
                    "raw_junit_sha256", "raw_junit_size_bytes", "summary", "raw_junit_included",
                    "runner_identity_independently_attested", "clinical_validation", *extra))
    same(p["identity"], identity, "test receipt candidate identity differs")
    same(p["python_version"], version, "test receipt environment differs")
    same(p["job_name"], job_name(version), "test receipt job differs")
    same(p["artifact_name"], artifact_name(identity, version), "test receipt artifact name differs")
    same(p["checkout_complete_tree_sha256"], complete_tree, "test receipt complete tree differs")
    same(p["tracked_test_path_roster_sha256"], gate.digest(paths), "test receipt tracked roster differs")
    gate._digest(p["raw_junit_sha256"])
    size = p["raw_junit_size_bytes"]
    gate.require(type(size) is int and 0 < size <= junit.MAX_XML_BYTES, "invalid raw JUnit byte count")
    gate.require(p["raw_junit_included"] is False and p["runner_identity_independently_attested"] is False
                 and p["clinical_validation"] is False, "test receipt claims unestablished authority")
    _projection(p["summary"], paths)
    if schema == EVENT_RECEIPT:
        same(p["report_format"], events.FORMAT, "event report format differs")
        _event_counts(p["event_kind_outcome_counts"], p["summary"])
    return p


def _metadata(artifacts, identity, version):
    name = artifact_name(identity, version)
    rows = [row for row in ci._records(artifacts, "artifacts") if row.get("name") == name]
    gate.require(len(rows) <= 1, "duplicate pytest matrix artifact")
    if not rows:
        return None
    row = rows[0]
    same(row.get("expired"), False, "pytest matrix artifact expired or expiry unknown")
    linked = ci._object(row.get("workflow_run"))
    for field, expected in (("id", identity["run_id"]), ("repository_id", identity["repository_id"]),
                            ("head_sha", identity["head_sha"])):
        same(linked.get(field), expected, "pytest matrix artifact identity differs")
    checksum = row.get("digest")
    gate.require(isinstance(checksum, str) and checksum.startswith("sha256:"),
                 "provider pytest archive digest required")
    return {"artifact_id": ci._id(row["id"]), "name": name,
            "archive_sha256": gate._digest(checksum[7:])}


def _archive(raw, expected):
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_ARCHIVE_BYTES,
                 "bounded pytest matrix archive required")
    same(hashlib.sha256(raw).hexdigest(), gate._digest(expected), "pytest matrix archive digest differs")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            gate.require(len(members) == 1 and members[0].filename == MEMBER,
                         "exact minimized pytest archive member required")
            member = members[0]
            gate.require(member.orig_filename == MEMBER and not member.is_dir() and not member.flag_bits & 1
                         and stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG)
                         and member.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                         and 0 < member.file_size <= MAX_RECEIPT_BYTES,
                         "unsupported minimized pytest archive member")
            with archive.open(member) as handle:
                data = handle.read(MAX_RECEIPT_BYTES + 1)
            same(len(data), member.file_size, "pytest summary member length differs")
            return bundle._json(data)
    except (OSError, ValueError, UnicodeError, RuntimeError, EOFError, RecursionError, zipfile.BadZipFile) as exc:
        raise gate.GateError("invalid minimized pytest archive") from exc


def _step_records(jobs, identity, version):
    """Observe supplemental steps without changing the historical required roster."""
    name = job_name(version)
    canonical = next(row for row in ci._jobs(jobs, identity) if row["name"] == name)
    records = [row for row in ci._records(jobs, "jobs") if row.get("name") == name]
    observed = {}
    if records:
        for step in records[0]["steps"]:
            title = step["name"]
            if title in STEPS:
                gate.require(title not in observed, "duplicate pytest retention step")
                status, conclusion = ci._status(step)
                observed[title] = {"name": title, "number": ci._id(step["number"]),
                                   "status": status, "conclusion": conclusion}
    ordered = [observed[name]["number"] for name in STEPS if name in observed]
    gate.require(ordered == sorted(ordered), "pytest retention step order differs")
    steps = [observed.get(name, {"name": name, "number": None, "status": "not_observed",
                                 "conclusion": None}) for name in STEPS]
    same(steps[0], canonical["required_steps"][0], "pytest execution step differs from canonical job")
    return canonical, steps


def _environment(jobs, artifacts, identity, version, raw, complete_tree, paths):
    job, steps = _step_records(jobs, identity, version)
    metadata = _metadata(artifacts, identity, version)
    gate.require(raw is None or metadata is not None, "pytest archive lacks exact provider metadata")
    receipt = None
    if raw is not None:
        value = _archive(raw, metadata["archive_sha256"])
        p = _receipt(value, identity, version, complete_tree, paths)
        gate.require(steps[0]["status"] == "completed" and steps[0]["conclusion"] in ("success", "failure"),
                     "test receipt without completed pytest execution step")
        gate.require(all(step["status"] == "completed" and step["conclusion"] == "success"
                         for step in steps[1:]), "test receipt retention or upload step not successful")
        counts = p["summary"]["reported_outcome_counts"]
        if steps[0]["conclusion"] == "success":
            gate.require(p["summary"]["reported_case_count"] > 0 and not counts["failed"] and not counts["error"],
                         "successful pytest step contradicts reported outcomes")
        receipt = {"receipt_sha256": value["sha256"], "raw_junit_sha256": p["raw_junit_sha256"],
                   "raw_junit_size_bytes": p["raw_junit_size_bytes"], "summary": p["summary"]}
        if value["schema"] == EVENT_RECEIPT:
            receipt.update(report_format=p["report_format"], event_kind_outcome_counts=p["event_kind_outcome_counts"])
    return {
        "python_version": version,
        "job": job,
        "steps": steps,
        "artifact": metadata,
        "receipt": receipt,
        "state": ("receipt_reconciled" if receipt is not None else
                  "archive_not_supplied" if metadata is not None else "not_observed"),
        "raw_junit_independently_replayed": False,
        "test_execution_independently_reproduced": False,
    }


def _matrix_paths(m, environments):
    """Join reports by exact test path; never merge outcomes across Python versions."""
    rows = []
    summaries = {
        row["python_version"]: {} if row["receipt"] is None else matrix._index(
            row["receipt"]["summary"]["selected_test_paths"], "path")
        for row in environments
    }
    for path in m["selected_artifacts"]:
        if path["kind"] != "test":
            continue
        selected = path["path"]
        observations = []
        for version in VERSIONS:
            observed = summaries[version].get(selected)
            if observed is not None:
                same(observed["candidate_source_state"], path["candidate_state"],
                     "test matrix source state differs from capability matrix")
            # A missing selected path is not a tracked path; an absent
            # receipt is likewise not zero reported test cases.
            observations.append({
                "python_version": version,
                "reported_outcome_counts": None if observed is None else observed["reported_outcome_counts"],
                "reported_case_count": None if observed is None else observed["reported_case_count"],
                "tracked_path_observed": observed is not None,
            })
        rows.append({
            "path": selected,
            "candidate_source_state": path["candidate_state"],
            "linked_master_requirement_ids": path["linked_master_requirement_ids"],
            "environment_observations": observations,
            "test_execution_verified": False,
        })
    return rows


def capture(value, pin, matrix_inputs, archives, *, authorized=False):
    gate.require(authorized is True, "explicit private pytest matrix authorization required")
    repository, raw, manifest_pin, package_pin = matrix_inputs
    m = gate.open_envelope(value, matrix.SCHEMA, pin)
    gate.require(all(m[key] is False for key in matrix.FLAGS), "matrix claims unestablished authority")
    gate.require(isinstance(archives, dict) and set(archives) <= set(VERSIONS),
                 "unknown pytest archive environment")
    total = 0
    for data in archives.values():
        gate.require(isinstance(data, bytes) and 0 < len(data) <= MAX_ARCHIVE_BYTES,
                     "invalid bounded pytest archive bytes")
        total += len(data)
        gate.require(total <= MAX_TOTAL_ARCHIVE_BYTES, "pytest matrix archive budget exceeded")
    same(bundle._sha(raw), package_pin, "private package byte digest differs")
    same(m["manifest_sha256"], manifest_pin, "matrix manifest differs")
    same(m["package_sha256"], package_pin, "matrix package differs")
    manifest, members = bundle.open_package(raw, manifest_pin, authorized=True)
    identity = manifest["payload"]["identity"]
    same(m["identity"], identity, "matrix candidate identity differs")
    same(manifest["payload"]["semantic_pins"]["combined_observation_sha256"],
         m["combined_observation_sha256"], "matrix native observation differs")
    jobs = bundle._json(members["jobs.json"])
    artifacts = bundle._json(members["artifacts.json"])
    complete_tree, paths = _checkout(repository, identity)
    same(complete_tree, m["candidate_complete_tree_sha256"], "matrix candidate tree differs")
    environments = [_environment(jobs, artifacts, identity, version, archives.get(version), complete_tree, paths)
                    for version in VERSIONS]
    selected = _matrix_paths(m, environments)
    by_path = matrix._index(selected, "path")
    requirements = []
    for row in m["requirements"]:
        tests = sorted(path for path in row["selected_paths"] if path in by_path)
        requirements.append({
            "requirement_id": row["id"],
            "selected_test_paths": tests,
            "selected_test_path_count": len(tests),
            "environments": [{
                "python_version": version,
                "paths_with_reported_cases": [path for path in tests
                    if (by_path[path]["environment_observations"][index]["reported_case_count"] or 0) > 0],
                "paths_without_available_path_observation": [path for path in tests
                    if by_path[path]["environment_observations"][index]["reported_case_count"] is None],
                "paths_with_zero_reported_cases": [path for path in tests
                    if by_path[path]["environment_observations"][index]["reported_case_count"] == 0],
            } for index, version in enumerate(VERSIONS)],
            "individual_requirement_test_execution_verified": False,
            "requirement_closed": False,
        })
    # Reproduce the full native matrix after preflight of every supplied
    # archive, not just the supplied summary's source identifiers.
    matrix.verify(value, pin, *matrix_inputs, authorized=True)
    blockers = ["pytest_receipt_unavailable:" + row["python_version"] for row in environments
                if row["receipt"] is None]
    blockers.extend("pytest_job_not_successful:" + row["python_version"] for row in environments
                    if not row["job"]["required_success_observed"])
    result = gate.seal(REPORT, {
        "matrix_sha256": pin,
        "manifest_sha256": manifest_pin,
        "package_sha256": package_pin,
        "identity": identity,
        "combined_observation_sha256": m["combined_observation_sha256"],
        "checkout_complete_tree_sha256": complete_tree,
        "tracked_test_path_roster_sha256": gate.digest(paths),
        "tracked_test_path_count": len(paths),
        "environments": environments,
        "environment_count": len(environments),
        "environment_state_counts": {state: sum(row["state"] == state for row in environments)
                                     for state in STATES},
        "selected_test_paths": selected,
        "selected_test_path_count": len(selected),
        "requirements": requirements,
        "requirement_count": len(requirements),
        "supplemental_observation_blockers": blockers,
        "all_declared_environment_receipts_reconciled": not any(row["receipt"] is None for row in environments),
        "all_declared_environment_jobs_report_success": all(row["job"]["required_success_observed"]
                                                             for row in environments),
        "native_matrix_replayed": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "pytest matrix observation exceeds limit")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private pytest matrix authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "pytest matrix observation does not reproduce")
    return result


def _read_archives(directory):
    root = Path(directory)
    names = {"pytest-" + version + ".zip": version for version in VERSIONS}
    entries, before = bundle._capture_directory(root, label="pytest archive",
                                                maximum_members=len(names))
    gate.require(set(entries) <= set(names), "unexpected private pytest archive file")
    gate._preflight_directory_bytes(before, dict.fromkeys(entries, MAX_ARCHIVE_BYTES),
                                    MAX_TOTAL_ARCHIVE_BYTES)
    result = {}
    total = 0
    # Missing archives remain a legitimate incomplete observation.
    for name in sorted(entries):
        data = bundle._read_regular(entries[name], min(MAX_ARCHIVE_BYTES, MAX_TOTAL_ARCHIVE_BYTES - total))
        total += len(data)
        gate.require(total <= MAX_TOTAL_ARCHIVE_BYTES, "pytest matrix archive budget exceeded")
        result[names[name]] = data
    bundle._confirm_directory(root, set(entries), before, label="pytest archive")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    runner = sub.add_parser("capture-runner")
    for key in ("repository", "raw-report", "output"):
        runner.add_argument("--" + key, required=True)
    runner.add_argument("--python-version", choices=VERSIONS, required=True)
    runner.add_argument("--require-event-report", action="store_true")
    for action in ("assess", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256",
                    "matrix", "matrix-sha256", "archives", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = p.parse_args(argv)
    stage = "input_preflight"
    try:
        if a.action == "capture-runner":
            output = bundle._target(a.output, a.repository)
            stage = "runner_event"
            event = gate.read_json(os.environ["GITHUB_EVENT_PATH"])
            stage = "checkout_identity"
            identity = ci.capture_identity(a.repository, os.environ, event, runner_job="test")
            # Check the interpreter being used to produce this receipt.
            stage = "python_version"
            same(a.python_version, "%d.%d" % sys.version_info[:2], "runner interpreter version differs")
            stage = "raw_event_file"
            raw = bundle._read_regular(a.raw_report, junit.MAX_XML_BYTES)
            stage = "minimization"
            result = make_receipt(a.repository, identity, a.python_version, raw)
            stage = "event_format"
            if a.require_event_report:
                gate.require(result["schema"] == EVENT_RECEIPT, "canonical outcome-event report required")
            status = 0
        else:
            output = bundle._target(a.output, a.repository, a.archives)
            value = gate.read_json(a.matrix)
            package = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
            inputs = (value, a.matrix_sha256,
                      (a.repository, package, a.manifest_sha256, a.package_sha256),
                      _read_archives(a.archives))
            result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "assess" else
                      verify(gate.read_json(a.report), a.report_sha256, *inputs,
                             authorized=a.confirm_private_custody))
            status = 3 if result["payload"]["supplemental_observation_blockers"] else 0
        stage = "receipt_publication"
        gate.write_json(output, result)
        print(result["sha256"])
        return status
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Minimized pytest evidence unavailable; no qualification conclusion.", file=sys.stderr)
        if a.action == "capture-runner":
            print("issue160 runner retention stage: " + stage, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
