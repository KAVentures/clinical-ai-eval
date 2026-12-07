"""Produce a complete private local review directory in one native replay.

This is an operator convenience layer over the existing exact capability
matrix, advisory worklist, minimized pytest archive reconciliation and
offline HTML renderer. It neither introduces a new scoring engine nor
changes the original evidence. All outputs are derived, not independent
clinical observations. A manifest is published last; an incomplete
directory is never considered a successfully prepared review.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
from pathlib import Path
import unicodedata
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_native_capability_worklist as worklist
from . import issue160_private_capability_review_html as html
from . import issue160_private_combined_replay as bundle

SCHEMA = "issue160-private-review-directory/1"
CUSTODY_SCHEMA = "issue160-private-review-directory-custody/1"
MANIFEST = "review-manifest.json"
MATRIX = "capability-matrix.json"
WORKLIST = "review-worklist.json"
TESTS = "pytest-matrix.json"
HTML = "review.html"
REQUIREMENTS_CSV = "requirements.csv"
TASKS_CSV = "review-tasks.csv"
ARTIFACTS_CSV = "selected-artifacts.csv"
CAPABILITIES_CSV = "capabilities.csv"
LINKS_CSV = "requirement-path-links.csv"
TEST_PATHS_CSV = "test-path-environments.csv"
TEST_ENVS_CSV = "test-environments.csv"
MAX_CSV_BYTES = 16 * 1024 * 1024
MAX_DIRECTORY_BYTES = 256 * 1024 * 1024
LIMITS = {
    MATRIX: gate.MAX_DOC_BYTES,
    WORKLIST: gate.MAX_DOC_BYTES,
    TESTS: gate.MAX_DOC_BYTES,
    HTML: html.MAX_HTML_BYTES,
    REQUIREMENTS_CSV: MAX_CSV_BYTES,
    TASKS_CSV: MAX_CSV_BYTES,
    ARTIFACTS_CSV: MAX_CSV_BYTES,
    CAPABILITIES_CSV: MAX_CSV_BYTES,
    LINKS_CSV: MAX_CSV_BYTES,
    TEST_PATHS_CSV: MAX_CSV_BYTES,
    TEST_ENVS_CSV: MAX_CSV_BYTES,
    MANIFEST: gate.MAX_DOC_BYTES,
}
REQUIRED = (MATRIX, WORKLIST, HTML, REQUIREMENTS_CSV, TASKS_CSV, ARTIFACTS_CSV,
            CAPABILITIES_CSV, LINKS_CSV)
SUPPLEMENTAL = (TESTS, TEST_PATHS_CSV, TEST_ENVS_CSV)
FLAGS = (
    "requirements_closed",
    "scientific_qualification_established",
    "clinical_validation",
    "reviewer_identity_authenticated",
    "independent_review_completed",
    "merge_authorized",
    "deployment_authorized",
)
LIMITATIONS = (
    "This directory is a deterministic convenience export of the exact native evidence.",
    "The CSV tables are advisory navigation views, not canonical evidence or a scoring input.",
    "Source anchors and global CI observations do not establish individual requirement success.",
    "The manifest is not a signature, runner authentication or proof of clinical qualification.",
    "The operator must retain the original independent package pins and optional archive bytes.",
    "The output is private and is not encrypted by this tool.",
    "All requirements and qualification tasks remain open.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json(value):
    return gate.canonical(value) + b"\n"


def _csv_cell(value):
    """Render a navigation scalar, not executable spreadsheet content.

    Prefix potentially active strings, including ones hidden behind
    whitespace or control characters. Quoting alone is not protection.
    The canonical JSON always retains the exact original values.
    """
    if value is None:
        return "Not observed"
    if type(value) is bool:
        return "yes" if value else "no"
    if type(value) is int:
        return str(value)
    gate.require(isinstance(value, str), "CSV navigation cell must be a scalar")
    # A spreadsheet may ignore leading spaces or Unicode formatting
    # marks (including BOM and zero-width characters). Guard those too.
    start = 0
    while start < len(value) and (value[start].isspace() or unicodedata.category(value[start]) == "Cf"):
        start += 1
    stripped = unicodedata.normalize("NFKC", value[start:])
    if (stripped.startswith(("=", "+", "-", "@")) or
            value.startswith(("\t", "\r", "\n")) or
            any(ord(c) < 32 or ord(c) == 127 for c in value)):
        return "'" + value
    return value


def _csv(headers, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n", quoting=csv.QUOTE_ALL)
    writer.writerow([_csv_cell(value) for value in headers])
    for row in rows:
        gate.require(len(row) == len(headers), "CSV navigation row width differs")
        writer.writerow([_csv_cell(value) for value in row])
    result = stream.getvalue().encode("utf-8")
    gate.require(0 < len(result) <= MAX_CSV_BYTES, "CSV navigation view exceeds limit")
    return result


def _join(values):
    return "; ".join(str(value) for value in values)


def _requirements(value, tasks):
    p = value["payload"]
    w = tasks["payload"]
    index = matrix._index(w["requirement_task_index"], "requirement_id")
    roster = matrix._index(p["requirements"], "id")
    same(sorted(index), sorted(roster), "review requirement/task roster differs")
    rows = []
    for row in p["requirements"]:
        ident = row["id"]
        rows.append((
            ident, row["section"], row["text"], row["mapping_kind"],
            row["source_state"], row["owner_role_proposed"], row["workflow_proposed"],
            row["remaining_gap"], row["review_wave"], _join(row["prerequisites"]),
            _join(row["linked_capability_ids"]), row["selected_path_count"],
            _join(row["selected_paths"]), _join(row["present_test_anchors"]),
            _join(row["unavailable_anchors"]), _join(row["exact_path_dependency_prs"]),
            _join(row["linked_gate_categories"]), len(index[ident]["task_ids"]),
            row["software_maturity"], row["scientific_maturity"], False,
        ))
    return _csv((
        "requirement_id", "section", "requirement", "mapping_kind", "source_state",
        "proposed_owner", "proposed_workflow", "remaining_gap", "declared_review_wave",
        "declared_prerequisites", "linked_capabilities", "selected_path_count",
        "selected_paths", "present_test_anchors", "unavailable_anchors", "exact_path_dependency_prs",
        "linked_gate_categories", "open_advisory_task_count", "software_maturity",
        "scientific_maturity", "requirement_closed",
    ), rows)


def _tasks(value):
    p = value["payload"]
    rows = []
    for row in p["tasks"]:
        subject = row["subject"]
        context = row["context"]
        rows.append((
            row["task_id"], row["kind"], subject.get("requirement_id"),
            subject.get("gate_category"), subject.get("dependency_pr"),
            subject.get("label"), subject.get("scope"), row["proposed_role"],
            row["action"], context.get("review_wave"),
            _join(context.get("prerequisite_requirement_ids", [])),
            _join(context.get("selected_paths", [])), _join(context.get("unavailable_anchors", [])),
            _join(context.get("linked_capability_ids", [])), context.get("remaining_gap"),
            row["independent_review_required"], False,
        ))
    return _csv((
        "task_id", "kind", "requirement_id", "gate_category", "dependency_pr",
        "checkout_blocker", "independent_review_scope", "proposed_role", "action",
        "declared_review_wave", "declared_prerequisites", "selected_paths",
        "unavailable_anchors", "linked_capabilities", "remaining_gap",
        "independent_review_required", "task_closed",
    ), rows)


def _artifacts(value):
    rows = []
    for row in value["payload"]["selected_artifacts"]:
        base = row["base_entry"] or {}
        candidate = row["candidate_entry"] or {}
        rows.append((
            row["path"], row["kind"], row["base_state"], row["candidate_state"],
            row["disposition"], base.get("mode"), base.get("oid"),
            candidate.get("mode"), candidate.get("oid"),
            _join(row["linked_capability_ids"]), _join(row["linked_master_requirement_ids"]),
            _join(ref["dependency_pr"] for ref in row["exact_dependency_proposals"]),
        ))
    return _csv((
        "selected_path", "kind", "reviewed_base_state", "candidate_state",
        "source_disposition", "reviewed_base_mode", "reviewed_base_git_oid",
        "candidate_mode", "candidate_git_oid", "linked_capabilities",
        "linked_master_requirements", "exact_dependency_proposal_prs",
    ), rows)


def _capabilities(value):
    rows = []
    for row in value["payload"]["capabilities"]:
        rows.append((
            row["id"], row["stage"], row["requirement"], row["capability"],
            row["owner_role_proposed"], row["remaining_gate"], row["candidate_source_state"],
            row["base_source_state"], row["selected_path_count"],
            row["candidate_state_counts"]["present"], row["candidate_state_counts"]["missing"],
            row["candidate_state_counts"]["wrong_type"],
            _join(row["linked_master_requirement_ids"]), _join(row["gate_categories"]),
            _join(row["exact_path_dependency_prs"]), row["runtime_acceptance"],
            row["software_maturity"], row["scientific_maturity"],
            row["independent_review_required"],
        ))
    return _csv((
        "capability_id", "stage", "requirement", "capability", "proposed_owner",
        "remaining_gate", "candidate_source_state", "reviewed_base_source_state",
        "selected_path_count", "present_candidate_anchors", "missing_candidate_anchors",
        "wrong_type_candidate_anchors", "linked_master_requirements", "gate_categories",
        "exact_path_dependency_prs", "runtime_acceptance", "software_maturity",
        "scientific_maturity", "independent_review_required",
    ), rows)


def _requirement_path_links(value):
    """One exact requirement/path reference per row; do not infer new links."""
    p = value["payload"]
    paths = matrix._index(p["selected_artifacts"], "path")
    caps = matrix._index(p["capabilities"], "id")
    rows = []
    for req in p["requirements"]:
        ident = req["id"]
        for path in req["selected_paths"]:
            item = paths[path]
            linked = [key for key in req["linked_capability_ids"] if path in caps[key]["selected_paths"]]
            gate.require(ident in item["linked_master_requirement_ids"] and bool(linked),
                         "matrix selected path reference differs")
            rows.append((
                ident, path, item["kind"], item["candidate_state"], item["disposition"],
                _join(linked), _join(ref["dependency_pr"] for ref in item["exact_dependency_proposals"]),
            ))
    same(len(rows), p["master_artifact_reference_count"], "matrix master path reference denominator differs")
    same(len({(row[0], row[1]) for row in rows}), len(rows), "duplicate requirement/path reference")
    return _csv(("requirement_id", "selected_path", "kind", "candidate_source_state",
                 "source_disposition", "linked_capabilities_for_path", "exact_dependency_proposal_prs"), rows)


def _test_paths(value):
    """One exact selected path/environment row, preserving unobserved values."""
    p = value["payload"]
    rows = []
    formats = {env["python_version"]: tested.receipt_format(env["receipt"]) for env in p["environments"]}
    event_format = any(fmt not in (None, tested.LEGACY_FORMAT) for fmt in formats.values())
    for item in p["selected_test_paths"]:
        same([row["python_version"] for row in item["environment_observations"]],
             list(tested.VERSIONS), "selected test environment roster differs")
        for env in item["environment_observations"]:
            counts = env["reported_outcome_counts"] or {}
            rows.append((
                item["path"], env["python_version"], item["candidate_source_state"],
                env["tracked_path_observed"], env["reported_case_count"],
                counts.get("passed"), counts.get("failed"), counts.get("error"), counts.get("skipped"),
                _join(item["linked_master_requirement_ids"]), item["test_execution_verified"],
                *((formats[env["python_version"]],) if event_format else ()),
            ))
    same(len(rows), p["selected_test_path_count"] * len(tested.VERSIONS),
         "test path/environment denominator differs")
    return _csv(("selected_test_path", "python_version", "candidate_source_state",
                 "tracked_path_observed", "reported_cases", "passed", "failed", "errored",
                 "skipped", "linked_master_requirements", "test_execution_verified",
                 *(("report_format",) if event_format else ())), rows)


def _test_environments(value):
    p = value["payload"]
    rows = []
    event_format = any(tested.receipt_format(env["receipt"]) not in (None, tested.LEGACY_FORMAT)
                       for env in p["environments"])
    same([env["python_version"] for env in p["environments"]], list(tested.VERSIONS),
         "supplemental environment roster differs")
    for env in p["environments"]:
        receipt = env["receipt"]
        summary = {} if receipt is None else receipt["summary"]
        counts = summary.get("reported_outcome_counts", {})
        artifact = env["artifact"] or {}
        rows.append((
            env["python_version"], env["state"], env["job"]["status"], env["job"]["conclusion"],
            env["job"]["required_success_observed"], artifact.get("artifact_id"),
            artifact.get("archive_sha256"), None if receipt is None else receipt["receipt_sha256"],
            summary.get("reported_case_count"), counts.get("passed"), counts.get("failed"),
            counts.get("error"), counts.get("skipped"),
            summary.get("selected_test_paths_with_reported_cases"),
            summary.get("selected_test_paths_without_reported_cases"),
            env["test_execution_independently_reproduced"],
            *((tested.receipt_format(receipt),) if event_format else ()),
        ))
    return _csv(("python_version", "receipt_state", "job_status", "job_conclusion",
                 "required_success_observed", "artifact_id", "archive_sha256", "receipt_sha256",
                 "reported_cases", "passed", "failed", "errored", "skipped",
                 "tracked_paths_with_cases", "tracked_paths_without_cases",
                 "test_execution_independently_reproduced",
                 *(("report_format",) if event_format else ())), rows)


def _names(include_tests):
    gate.require(type(include_tests) is bool, "explicit supplemental layer state required")
    return sorted((*REQUIRED, *(SUPPLEMENTAL if include_tests else ())))


def _member_rows(files, include_tests):
    same(sorted(files), _names(include_tests), "review directory member roster differs")
    total = 0
    rows = []
    for name in sorted(files):
        raw = files[name]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= LIMITS[name],
                     "review directory member size differs")
        total += len(raw)
        gate.require(total <= MAX_DIRECTORY_BYTES, "review directory byte budget exceeded")
        rows.append({"name": name, "size_bytes": len(raw), "sha256": _sha(raw)})
    return rows


def _archive_rows(archives):
    if archives is None:
        return []
    gate.require(isinstance(archives, dict) and set(archives) <= set(tested.VERSIONS),
                 "unknown supplemental environment")
    rows, total = [], 0
    for version in tested.VERSIONS:
        if version not in archives:
            continue
        data = archives[version]
        gate.require(isinstance(data, bytes) and 0 < len(data) <= tested.MAX_ARCHIVE_BYTES,
                     "invalid supplemental archive bytes")
        total += len(data)
        gate.require(total <= tested.MAX_TOTAL_ARCHIVE_BYTES, "supplemental archive budget exceeded")
        rows.append({"python_version": version, "size_bytes": len(data), "sha256": _sha(data)})
    return rows


def build(repository, raw, manifest_pin, package_pin, archives=None, *, authorized=False):
    """Generate each export from one freshly derived native matrix."""
    gate.require(authorized is True, "explicit private review directory authorization required")
    archive_rows = _archive_rows(archives)
    inputs = (repository, raw, manifest_pin, package_pin)
    value = matrix.capture(*inputs, authorized=True)
    tasks = worklist._project(value, value["sha256"])
    pytest_value = None if archives is None else tested.capture(
        value, value["sha256"], inputs, archives, authorized=True)
    m, w = value["payload"], tasks["payload"]
    t = None if pytest_value is None else pytest_value["payload"]
    files = {
        MATRIX: _json(value), WORKLIST: _json(tasks), HTML: html._render(value, tasks, pytest_value),
        REQUIREMENTS_CSV: _requirements(value, tasks), TASKS_CSV: _tasks(tasks),
        ARTIFACTS_CSV: _artifacts(value), CAPABILITIES_CSV: _capabilities(value),
        LINKS_CSV: _requirement_path_links(value),
    }
    if pytest_value is not None:
        files[TESTS] = _json(pytest_value)
        files[TEST_PATHS_CSV] = _test_paths(pytest_value)
        files[TEST_ENVS_CSV] = _test_environments(pytest_value)
    result = gate.seal(SCHEMA, {
        "identity": m["identity"],
        "combined_observation_sha256": m["combined_observation_sha256"],
        "package_sha256": package_pin,
        "package_manifest_sha256": manifest_pin,
        "matrix_sha256": value["sha256"],
        "worklist_sha256": tasks["sha256"],
        "supplemental_pytest_requested": pytest_value is not None,
        "supplemental_pytest_sha256": None if pytest_value is None else pytest_value["sha256"],
        "supplemental_archive_roster": archive_rows,
        "requirement_count": m["requirement_count"],
        "open_advisory_task_count": w["task_count"],
        "unique_selected_artifact_count": m["unique_selected_artifact_count"],
        "global_integration_blockers": m["global_integration_blockers"],
        "supplemental_observation_blockers": None if t is None else t["supplemental_observation_blockers"],
        "members": _member_rows(files, pytest_value is not None),
        "private_custody_required": True,
        "encrypted_by_tool": False,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    files[MANIFEST] = _json(result)
    gate.require(sum(map(len, files.values())) <= MAX_DIRECTORY_BYTES,
                 "review directory byte budget exceeded")
    return result, files


def _manifest(value, pin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("identity", "combined_observation_sha256", "package_sha256",
                    "package_manifest_sha256", "matrix_sha256", "worklist_sha256",
                    "supplemental_pytest_requested", "supplemental_pytest_sha256",
                    "supplemental_archive_roster", "requirement_count", "open_advisory_task_count",
                    "unique_selected_artifact_count", "global_integration_blockers",
                    "supplemental_observation_blockers", "members", "private_custody_required",
                    "encrypted_by_tool", "closed_requirement_count", *FLAGS, "limitations"))
    tested.ci._identity_fields(p["identity"])
    for key in ("combined_observation_sha256", "package_sha256", "package_manifest_sha256",
                "matrix_sha256", "worklist_sha256"):
        gate._digest(p[key])
    include = p["supplemental_pytest_requested"]
    expected = _names(include)
    if include:
        gate._digest(p["supplemental_pytest_sha256"])
        gate.require(isinstance(p["supplemental_observation_blockers"], list),
                     "supplemental blocker roster required")
    else:
        gate.require(p["supplemental_pytest_sha256"] is None
                     and p["supplemental_observation_blockers"] is None
                     and p["supplemental_archive_roster"] == [], "omitted supplemental layer differs")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) == len(expected), "review member roster differs")
    index, total = {}, 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name, size = row["name"], row["size_bytes"]
        gate.require(name in expected and name not in index, "unexpected review member")
        gate.require(type(size) is int and 0 < size <= LIMITS[name], "invalid review member size")
        gate._digest(row["sha256"])
        total += size
        gate.require(total <= MAX_DIRECTORY_BYTES, "review directory byte budget exceeded")
        index[name] = row
    same(list(index), expected, "noncanonical review member order")
    archives = p["supplemental_archive_roster"]
    gate.require(isinstance(archives, list) and len(archives) <= len(tested.VERSIONS),
                 "bounded supplemental archive roster required")
    order, total = [], 0
    for row in archives:
        gate.fields(row, ("python_version", "size_bytes", "sha256"))
        version = tested._version(row["python_version"])
        gate.require(version not in order, "duplicate supplemental archive environment")
        order.append(version)
        size = row["size_bytes"]
        gate.require(type(size) is int and 0 < size <= tested.MAX_ARCHIVE_BYTES,
                     "invalid supplemental archive size")
        gate._digest(row["sha256"])
        total += size
        gate.require(total <= tested.MAX_TOTAL_ARCHIVE_BYTES, "supplemental archive budget exceeded")
    same(order, [version for version in tested.VERSIONS if version in order], "supplemental archive order differs")
    for key in ("requirement_count", "open_advisory_task_count", "unique_selected_artifact_count"):
        gate.require(type(p[key]) is int and p[key] >= 0, "invalid review denominator")
    gate.require(isinstance(p["global_integration_blockers"], list)
                 and p["private_custody_required"] is True and p["encrypted_by_tool"] is False
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in FLAGS), "review manifest claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "review manifest limitations differ")
    return p, index


def _location(directory, *protected, existing=False):
    root = Path(directory)
    gate.require(root.parent.is_dir() and not root.is_symlink(),
                 "private review directory requires existing approved parent")
    target = root.resolve()
    for value in protected:
        base = Path(value).resolve(strict=True)
        gate.require(target != base and base not in target.parents and target not in base.parents,
                     "review directory overlaps protected input")
    if existing:
        gate.require(root.is_dir(), "existing private review directory required")
    else:
        gate.require(not root.exists(), "new private review directory required")
    return root


def _read(directory, pin):
    root = Path(directory)
    # Observe the bounded directory before reading the manifest so even
    # changes during that first read are checked against the initial roster.
    entries, before = bundle._capture_directory(
        root, label="review", maximum_members=len(LIMITS))
    gate.require(MANIFEST in entries and set(entries) <= set(LIMITS),
                 "private review directory roster differs")
    limits = {name: LIMITS[name] for name in entries}
    gate._preflight_directory_bytes(before, limits, MAX_DIRECTORY_BYTES)
    manifest_bytes = bundle._read_regular(entries[MANIFEST], LIMITS[MANIFEST])
    value = bundle._json(manifest_bytes)
    p, index = _manifest(value, pin)
    gate.require(manifest_bytes == _json(value), "noncanonical manifest bytes")
    expected = [*index, MANIFEST]
    same(sorted(entries), sorted(expected), "private review directory roster differs")
    sizes = {name: row["size_bytes"] for name, row in index.items()}
    sizes[MANIFEST] = len(manifest_bytes)
    gate._preflight_directory_bytes(before, limits, MAX_DIRECTORY_BYTES, exact_sizes=sizes)
    files, total = {MANIFEST: manifest_bytes}, len(manifest_bytes)
    for name, row in index.items():
        raw = bundle._read_regular(entries[name], min(row["size_bytes"], MAX_DIRECTORY_BYTES - total))
        same(len(raw), row["size_bytes"], "review member byte size differs")
        same(_sha(raw), row["sha256"], "review member byte digest differs")
        total += len(raw)
        gate.require(total <= MAX_DIRECTORY_BYTES, "review directory byte budget exceeded")
        files[name] = raw
    bundle._confirm_directory(root, expected, before, label="review")
    return value, files


def prepare(directory, repository, raw, manifest_pin, package_pin, archives=None,
            *, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private review directory authorization required")
    root = _location(directory, repository, *protected)
    value, files = build(repository, raw, manifest_pin, package_pin, archives, authorized=True)
    # Exclusive publication: the operator owns the new directory and
    # its approved parent. Never overwrite or remove an existing path.
    # An interrupted output remains incomplete until independently
    # regenerated to a different directory.
    root.mkdir(mode=0o700)
    for name in sorted(set(files) - {MANIFEST}):
        bundle._write_private(root / name, files[name])
    # Read back every exact member before publishing the completion marker.
    expected = sorted(set(files) - {MANIFEST})
    entries, before = bundle._capture_directory(root, expected, label="review publication")
    for name in expected:
        same(_sha(bundle._read_regular(entries[name], len(files[name]))), _sha(files[name]),
             "published review member differs")
    bundle._confirm_directory(root, expected, before, label="review publication")
    bundle._write_private(root / MANIFEST, files[MANIFEST])
    retained, checked = _read(root, value["sha256"])
    same(retained, value, "published review manifest differs")
    gate.require(checked == files, "published review directory differs")
    return value


def verify(directory, pin, repository, raw, manifest_pin, package_pin, archives=None,
           *, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private review directory authorization required")
    root = _location(directory, repository, *protected, existing=True)
    value, retained = _read(root, pin)
    p = value["payload"]
    same(p["package_sha256"], gate._digest(package_pin), "review package pin differs")
    same(p["package_manifest_sha256"], gate._digest(manifest_pin), "review package manifest pin differs")
    same(p["supplemental_pytest_requested"], archives is not None, "supplemental layer selection differs")
    same(p["supplemental_archive_roster"], _archive_rows(archives), "supplemental archive roster differs")
    result, files = build(repository, raw, manifest_pin, package_pin, archives, authorized=True)
    same(result, value, "private review manifest does not reproduce")
    gate.require(files == retained, "private review directory does not reproduce")
    return result


def inspect_custody(directory, pin, *, authorized=False):
    """Check a delivered byte roster without pretending to replay native evidence.

    A recipient may have an independently retained directory manifest pin
    but no Git repository or original package. The check is useful for
    detecting transport changes. It never authenticates the manifest
    author, runner, underlying observations, or clinical qualifications.
    """
    gate.require(authorized is True, "explicit private review custody authorization required")
    value, files = _read(directory, pin)
    p = value["payload"]
    m = bundle._json(files[MATRIX])
    w = bundle._json(files[WORKLIST])
    mp = gate.open_envelope(m, matrix.SCHEMA, p["matrix_sha256"])
    wp = gate.open_envelope(w, worklist.SCHEMA, p["worklist_sha256"])
    gate.require(files[MATRIX] == _json(m), "noncanonical matrix bytes")
    gate.require(files[WORKLIST] == _json(w), "noncanonical worklist bytes")
    for child in (mp, wp):
        same(child["identity"], p["identity"], "retained report candidate identity differs")
        same(child["combined_observation_sha256"], p["combined_observation_sha256"],
             "retained combined observation differs")
        same(child["requirement_count"], p["requirement_count"], "retained requirement count differs")
        gate.require(child["private_custody_required"] is True and child["independent_review_required"] is True
                     and type(child["closed_requirement_count"]) is int and child["closed_requirement_count"] == 0,
                     "retained report claims unestablished authority")
    gate.require(all(mp[key] is False for key in matrix.FLAGS)
                 and all(wp[key] is False for key in worklist.FLAGS), "retained authority fields differ")
    same(mp["package_sha256"], p["package_sha256"], "retained package pin differs")
    same(mp["manifest_sha256"], p["package_manifest_sha256"], "retained package manifest differs")
    same(wp["matrix_sha256"], p["matrix_sha256"], "retained worklist matrix differs")
    same(wp["task_count"], p["open_advisory_task_count"], "retained task count differs")
    same(mp["unique_selected_artifact_count"], p["unique_selected_artifact_count"],
         "retained artifact count differs")
    for child in (mp, wp):
        same(child["global_integration_blockers"], p["global_integration_blockers"],
             "retained global blocker roster differs")
    if p["supplemental_pytest_requested"]:
        t = bundle._json(files[TESTS])
        tp = gate.open_envelope(t, tested.REPORT, p["supplemental_pytest_sha256"])
        gate.require(files[TESTS] == _json(t), "noncanonical supplemental report bytes")
        for key in ("identity", "combined_observation_sha256", "matrix_sha256", "package_sha256", "requirement_count"):
            same(tp[key], p[key], "retained supplemental report scope differs")
        same(tp["manifest_sha256"], p["package_manifest_sha256"], "retained supplemental manifest differs")
        same(tp["supplemental_observation_blockers"], p["supplemental_observation_blockers"],
             "retained supplemental blocker roster differs")
        gate.require(tp["private_custody_required"] is True and tp["independent_review_required"] is True
                     and type(tp["closed_requirement_count"]) is int and tp["closed_requirement_count"] == 0
                     and all(tp[key] is False for key in tested.FLAGS),
                     "retained supplemental report claims unestablished authority")
        # No archive bytes are present in the exported review directory.
        # The manifest's archive commitments must agree with the
        # retained report, but we cannot attest the original bytes here.
        expected = []
        for env in tp["environments"]:
            if env["receipt"] is not None:
                gate.require(env["artifact"] is not None, "retained receipt lacks artifact metadata")
                expected.append({"python_version": env["python_version"],
                                 "sha256": env["artifact"]["archive_sha256"]})
        same(expected, [{"python_version": row["python_version"], "sha256": row["sha256"]}
                        for row in p["supplemental_archive_roster"]],
             "retained supplemental archive commitments differ")
    result = gate.seal(CUSTODY_SCHEMA, {
        "review_manifest_sha256": pin,
        "identity": p["identity"],
        "combined_observation_sha256": p["combined_observation_sha256"],
        "package_sha256": p["package_sha256"],
        "package_manifest_sha256": p["package_manifest_sha256"],
        "matrix_sha256": p["matrix_sha256"],
        "worklist_sha256": p["worklist_sha256"],
        "supplemental_pytest_sha256": p["supplemental_pytest_sha256"],
        "member_count_including_manifest": len(files),
        "total_retained_bytes": sum(map(len, files.values())),
        "exact_retained_directory_bytes_match_independent_pin": True,
        "retained_report_scope_commitments_agree": True,
        "private_custody_required": True,
        "original_package_bytes_replayed": False,
        "supplemental_archive_bytes_replayed": False,
        "native_matrix_replayed": False,
        "native_worklist_replayed": False,
        "derived_csv_and_html_regenerated": False,
        "manifest_author_authenticated": False,
        "provider_export_authenticated": False,
        "test_execution_independently_reproduced": False,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": [
            "This is a retained-byte transport integrity and report commitment check only.",
            "The original package, local Git objects and optional archive bytes were not replayed.",
            "CSV and HTML bytes match the supplied independent manifest pin, not independently regenerated views.",
            "No authority, authorship, test execution or clinical qualification is established.",
            "Use the full verify command with the original independently pinned inputs for native replay.",
        ],
    })
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("prepare", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256", "directory"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--archives")
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--review-manifest-sha256", required=True)
    inspect = sub.add_parser("inspect-custody")
    inspect.add_argument("--directory", required=True)
    inspect.add_argument("--review-manifest-sha256", required=True)
    inspect.add_argument("--output", required=True)
    inspect.add_argument("--confirm-private-custody", action="store_true", required=True)
    a = p.parse_args(argv)
    try:
        if a.action == "inspect-custody":
            output = bundle._target(a.output, a.directory)
            result = inspect_custody(a.directory, a.review_manifest_sha256,
                                     authorized=a.confirm_private_custody)
            gate.write_json(output, result)
            print(result["sha256"])
            return 0
        protected = [a.package] + ([] if a.archives is None else [a.archives])
        _location(a.directory, a.repository, *protected, existing=a.action == "verify")
        raw = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
        archives = None if a.archives is None else tested._read_archives(a.archives)
        inputs = (a.repository, raw, a.manifest_sha256, a.package_sha256, archives)
        options = dict(protected=protected, authorized=a.confirm_private_custody)
        result = (prepare(a.directory, *inputs, **options) if a.action == "prepare" else
                  verify(a.directory, a.review_manifest_sha256, *inputs, **options))
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private review directory unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
