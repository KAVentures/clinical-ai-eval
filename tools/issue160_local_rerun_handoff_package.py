"""Minimized private transport of one scoped local-rerun reviewer handoff.

The package contains the ordinary handoff, selected evidence supplement
and deterministic navigation. It excludes the original journal, test
receipt, raw events, archives, source files and unselected test outcomes.
An independently obtained manifest and package digest are required.
Recipient inspection is not native evidence replay or authorization.
"""
from __future__ import annotations

import argparse
import io
import stat
import sys
import zipfile

from . import issue160_integration_gate as gate
from . import issue160_local_rerun_handoff as supplement
from . import issue160_local_rerun_review_export as review
from . import issue160_private_capability_review_html as html
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory
from . import issue160_private_review_handoff as handoff
from . import issue160_retained_pytest_report as junit

SCHEMA = "issue160-local-rerun-handoff-package/1"
CUSTODY = "issue160-local-rerun-handoff-package-custody/1"
MANIFEST = "manifest.json"
HANDOFF = "handoff.json"
SUPPLEMENT = "supplement.json"
HTML = "review.html"
CSV = "associations.csv"
MEMBERS = (HANDOFF, SUPPLEMENT, HTML, CSV)
LIMITS = {MANIFEST: 64 * 1024, HANDOFF: handoff.MAX_HANDOFF_BYTES,
          SUPPLEMENT: supplement.MAX_SUPPLEMENT_BYTES, HTML: review.MAX_HTML_BYTES,
          CSV: directory.MAX_CSV_BYTES}
MAX_PACKAGE = sum(LIMITS.values()) + 64 * 1024
FLAGS = tuple(sorted(set(supplement.FLAGS) | {
    "native_evidence_replayed_by_recipient", "package_author_authenticated",
    "recipient_authorization_verified", "package_safe_to_disclose",
    "encryption_provided",
}))
LIMITATIONS = (
    "This package contains the selected ordinary handoff, local evidence supplement and deterministic navigation only.",
    "Task subjects and selected test path metadata can be sensitive; explicit private custody is required.",
    "An independently obtained manifest and package digest commit exact delivered bytes, not authorship or authorization.",
    "Recipient inspection checks retained metadata consistency and regenerates navigation, not original native evidence.",
    "No raw test reports, original note journal, source objects, operator reasons or original CI archives are included.",
    "The package is not encrypted. Use an independently authorized secure transport and access controls.",
    "The original native inputs are required again before proposing an ordinary canonical journal import.",
    "No review task, requirement, merge, or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _anchor(ident):
    return "association-" + gate._digest(ident)


def _counts(value):
    return (None,) * len(junit.STATUSES) if value is None else tuple(value[key] for key in junit.STATUSES)


def _navigation(h, value):
    p = value["payload"]
    tasks = {row["task_id"]: row for row in h["payload"]["selected_tasks"]}
    title = "Clinical AI Eval — Selected local test review handoff"
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             "<title>" + html._e(title) + "</title><style>" + html.CSS + "</style></head><body><main>",
             "<h1>" + html._e(title) + "</h1>",
             '<div class="notice"><strong>Private selected evidence.</strong> Transport integrity does not authenticate test execution, reviewer identity, or approval. All review tasks remain open.</div>',
             html._section("identity", "Exact handoff scope"),
             html._pairs((
                 ("Repository", p["identity"]["repository"]),
                 ("Candidate PR", p["identity"]["pr_number"]),
                 ("Original run", p["identity"]["run_id"]),
                 ("Original attempt", p["identity"]["run_attempt"]),
                 ("Candidate checkout", p["identity"]["checkout_sha"]),
                 ("Ordinary handoff SHA-256", h["sha256"]),
                 ("Local evidence supplement SHA-256", value["sha256"]),
                 ("Original journal SHA-256", p["journal_sha256"]),
                 ("Local inspection SHA-256", p["inspection_sha256"]),
                 ("Local reported Python version", p["local_python_version"]),
                 ("Local reported process state", p["execution_state_reported"]),
                 ("Local reported exit code", p["process_exit_code_reported"]),
                 ("Selected associations", p["selection_count"]),
                 ("Distinct selected test paths", p["distinct_selected_path_count"]),
                 ("Distinct linked tasks", p["distinct_selected_task_count"]),
                 ("Tasks closed", 0),
             )),
             "</section>", html._section("associations", "Explicitly selected path and task associations"),
             html._p("Each row is a path/task association, not an independent test execution. Do not sum repeated path counts across review tasks."),
             "<ul>"]
    for row in p["associations"]:
        ident = row["association_id"]
        parts.append('<li><a href="#' + _anchor(ident) + '">' +
                     html._e(row["path"] + " — " + row["task_id"]) + "</a></li>")
    parts.append("</ul>")
    for row in p["associations"]:
        task = tasks[row["task_id"]]
        parts.append('<details id="' + _anchor(row["association_id"]) + '"><summary>' +
                     html._e(row["path"] + " — " + task["kind"]) + "</summary>")
        parts.append(html._pairs((
            ("Association ID", row["association_id"]),
            ("Existing journal task ID", row["task_id"]),
            ("Task kind", task["kind"]),
            ("Proposed reviewer role", task["role_proposed"]),
            ("Inspection path commitment", row["inspection_path_sha256"]),
            ("Comparison state", review.COMPARISONS[row["comparison_state"]]),
            ("Original Python minor", row["original_ci_python_version"]),
            ("Original report format", row["original_ci_report_format"]),
            ("Original path observation", row["original_ci_path_state"]),
            ("Original job required success observed", row["original_ci_job_required_success_observed"]),
            ("Local path observation", row["local_path_state"]),
            ("Same testcases established", False),
            ("Review task closed", False),
        )))
        parts.append(html._table(("Observation", *junit.STATUSES), [
            ("Original CI", *_counts(row["original_ci_reported_outcome_counts"])),
            ("Local focused run", *_counts(row["local_reported_outcome_counts"])),
            ("Local minus original (descriptive only)", *_counts(row["local_minus_original_outcome_counts"])),
        ]))
        parts.append(html._p("Unavailable outcomes are not zero. Count differences do not establish matched testcase outcomes or a regression cause."))
        parts.append("</details>")
    parts.extend(("</section>", html._section("limits", "Scope and custody"),
                  html._list(LIMITATIONS), "</section></main></body></html>"))
    raw = "".join(parts).encode("utf-8")
    gate.require(0 < len(raw) <= LIMITS[HTML], "handoff navigation exceeds byte limit")
    return raw


def _csv(h, value):
    p = value["payload"]
    tasks = {row["task_id"]: row for row in h["payload"]["selected_tasks"]}
    rows = []
    for row in p["associations"]:
        rows.append((row["association_id"], row["path"], row["task_id"], tasks[row["task_id"]]["kind"],
                     row["inspection_path_sha256"], row["comparison_state"],
                     row["original_ci_python_version"], p["local_python_version"],
                     row["original_ci_report_format"], row["original_ci_path_state"],
                     row["original_ci_job_required_success_observed"], row["local_path_state"],
                     *_counts(row["original_ci_reported_outcome_counts"]),
                     *_counts(row["local_reported_outcome_counts"]),
                     *_counts(row["local_minus_original_outcome_counts"]), False, False))
    same(len(rows), p["selection_count"], "handoff navigation association denominator differs")
    headers = ("association_id", "path", "journal_task_id", "task_kind", "inspection_path_sha256",
               "comparison_state", "original_python_minor", "local_python_version",
               "original_report_format", "original_path_state", "original_job_required_success_observed",
               "local_path_state", *(prefix + "_" + status for prefix in ("original", "local", "delta")
                                     for status in junit.STATUSES),
               "same_testcases_established", "task_closed")
    return directory._csv(headers, rows)


def _manifest(h, value, files):
    same(sorted(files), sorted(MEMBERS), "handoff package member roster differs")
    p = value["payload"]
    rows = []
    for name in sorted(files):
        raw = files[name]
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= LIMITS[name],
                     "handoff package member exceeds byte limit")
        rows.append({"name": name, "size_bytes": len(raw), "sha256": bundle._sha(raw)})
    return gate.seal(SCHEMA, {
        "identity": p["identity"],
        "handoff_sha256": h["sha256"],
        "supplement_sha256": value["sha256"],
        "journal_sha256": p["journal_sha256"],
        "inspection_sha256": p["inspection_sha256"],
        "selection_count": p["selection_count"],
        "distinct_selected_path_count": p["distinct_selected_path_count"],
        "distinct_selected_task_count": p["distinct_selected_task_count"],
        "members": rows,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_task_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })


def _bytes(h, hpin, value, pin):
    supplement._header(value, pin, h, hpin)
    files = {HANDOFF: directory._json(h), SUPPLEMENT: directory._json(value),
             HTML: _navigation(h, value), CSV: _csv(h, value)}
    manifest = _manifest(h, value, files)
    data = directory._json(manifest)
    gate.require(len(data) <= LIMITS[MANIFEST], "handoff package manifest exceeds byte limit")
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", allowZip64=False) as archive:
        for name, raw in [(MANIFEST, data), *sorted(files.items())]:
            entry, payload = bundle._zip_member(name, raw)
            archive.writestr(entry, payload)
    result = stream.getvalue()
    gate.require(len(result) <= MAX_PACKAGE, "handoff package exceeds byte limit")
    return manifest, result


def build(value, pin, *inputs, authorized=False, **kwargs):
    """Sender must reproduce native supplement and ordinary handoff first."""
    gate.require(authorized is True, "explicit private handoff package authorization required")
    supplement.verify(value, pin, *inputs, authorized=True, **kwargs)
    return _bytes(inputs[0], inputs[1], value, pin)


def _manifest_rows(value, pin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("identity", "handoff_sha256", "supplement_sha256", "journal_sha256", "inspection_sha256",
                    "selection_count", "distinct_selected_path_count", "distinct_selected_task_count",
                    "members", "private_custody_required", "independent_review_required",
                    "closed_task_count", "closed_requirement_count", *FLAGS, "limitations"))
    for key in ("handoff_sha256", "supplement_sha256", "journal_sha256", "inspection_sha256"):
        gate._digest(p[key])
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and type(p["closed_task_count"]) is int and p["closed_task_count"] == 0
                 and type(p["closed_requirement_count"]) is int and p["closed_requirement_count"] == 0
                 and all(p[key] is False for key in FLAGS), "handoff package claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "handoff package limitations differ")
    for key in ("selection_count", "distinct_selected_path_count", "distinct_selected_task_count"):
        gate.require(type(p[key]) is int and 1 <= p[key] <= supplement.MAX_ASSOCIATIONS,
                     "invalid handoff package denominator")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) == len(MEMBERS), "handoff member roster differs")
    same([row["name"] for row in rows], sorted(MEMBERS), "handoff package roster differs")
    index = {}
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name, size = row["name"], row["size_bytes"]
        gate.require(type(size) is int and 0 < size <= LIMITS[name], "invalid handoff member size")
        gate._digest(row["sha256"])
        index[name] = row
    return p, index


def _entry(entry):
    name = entry.filename
    gate.require(entry.orig_filename == name and name in LIMITS and not entry.is_dir() and
                 entry.compress_type == zipfile.ZIP_STORED and not entry.flag_bits & 1 and
                 stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG),
                 "unsupported private handoff archive member")
    gate.require(0 < entry.file_size <= LIMITS[name] and entry.compress_size == entry.file_size,
                 "invalid handoff archive member size")
    return name


def open_package(raw, manifest_pin, package_pin, *, authorized=False):
    """Recipient-only byte and metadata check. Never extract the archive."""
    gate.require(authorized is True, "explicit private handoff package authorization required")
    gate._digest(manifest_pin)
    gate.require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_PACKAGE,
                 "bounded private handoff package required")
    same(bundle._sha(raw), gate._digest(package_pin), "handoff package byte pin differs")
    try:
        gate.preflight_zip(raw, len(MEMBERS) + 1)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            gate.require(len(entries) == len(MEMBERS) + 1, "handoff package member count differs")
            index = {}
            for entry in entries:
                name = _entry(entry)
                gate.require(name not in index, "duplicate handoff archive member")
                index[name] = entry
            same(sorted(index), sorted((MANIFEST, *MEMBERS)), "handoff archive member roster differs")
            gate.preflight_zip_layout(archive, {name: LIMITS[name] for name in index}, archive_bytes=raw)
            manifest_bytes = bundle._read_entry(archive, index.pop(MANIFEST), LIMITS[MANIFEST], raw)
            manifest = bundle._json(manifest_bytes)
            p, declared = _manifest_rows(manifest, manifest_pin)
            gate.require(manifest_bytes == directory._json(manifest), "noncanonical handoff manifest bytes")
            for name, row in declared.items():
                same(index[name].file_size, row["size_bytes"], "handoff member size differs")
            files = {}
            for name in sorted(index):
                row = declared[name]
                data = bundle._read_entry(archive, index[name], row["size_bytes"], raw)
                same(bundle._sha(data), row["sha256"], "handoff member byte digest differs")
                files[name] = data
    except gate.ZIP_READ_ERRORS as exc:
        raise gate.GateError("invalid private handoff package") from exc
    h, value = bundle._json(files[HANDOFF]), bundle._json(files[SUPPLEMENT])
    rebuilt, expected = _bytes(h, p["handoff_sha256"], value, p["supplement_sha256"])
    same(manifest, rebuilt, "handoff package manifest does not reproduce")
    gate.require(raw == expected, "handoff package bytes do not reproduce")
    return manifest, h, value


def inspect_custody(raw, manifest_pin, package_pin, *, authorized=False):
    manifest, h, value = open_package(raw, manifest_pin, package_pin, authorized=authorized)
    p = manifest["payload"]
    return gate.seal(CUSTODY, {
        "manifest_sha256": manifest_pin,
        "package_sha256": package_pin,
        "package_size_bytes": len(raw),
        "identity": p["identity"],
        "handoff_sha256": h["sha256"],
        "supplement_sha256": value["sha256"],
        "journal_sha256": p["journal_sha256"],
        "inspection_sha256": p["inspection_sha256"],
        "selection_count": p["selection_count"],
        "exact_retained_bytes_match_independent_pins": True,
        "compact_metadata_relationships_checked": True,
        "derived_navigation_regenerated": True,
        "private_custody_required": True,
        "independent_review_required": True,
        "closed_task_count": 0,
        "closed_requirement_count": 0,
        **{key: False for key in FLAGS},
        "limitations": list(LIMITATIONS),
    })


def verify_native(raw, manifest_pin, package_pin, *inputs, authorized=False, **kwargs):
    """Sender-side replay of both original evidence and transported bytes."""
    manifest, h, value = open_package(raw, manifest_pin, package_pin, authorized=authorized)
    same(h, inputs[0], "transported handoff differs from original")
    rebuilt, expected = build(value, value["sha256"], *inputs, authorized=True, **kwargs)
    same(manifest, rebuilt, "native handoff package manifest differs")
    gate.require(raw == expected, "native handoff package bytes differ")
    return manifest


def seal_response(raw, manifest_pin, package_pin, reviewer, observations, *, authorized=False):
    """Recipient produces a standard response; no native replay is implied."""
    _, h, value = open_package(raw, manifest_pin, package_pin, authorized=authorized)
    return supplement.seal_response(value, value["sha256"], h, h["sha256"],
                                    reviewer, observations, authorized=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("build", "verify-native"):
        command = sub.add_parser(action)
        for key in ("handoff", "handoff-sha256", "inspection", "inspection-sha256", "receipt", "receipt-sha256",
                    "rerun-plan", "rerun-plan-sha256", "changed-test-report", "changed-test-report-sha256",
                    "journal", "journal-sha256", "selection", "archives", "review", "review-sha256",
                    "plan", "plan-sha256", "events", "event-pins", "repository", "package", "manifest-sha256",
                    "package-sha256", "provider-plan", "provider-plan-sha256", "provider-observation",
                    "provider-observation-sha256", "provider-export", "provider-export-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action == "build":
            command.add_argument("--supplement", required=True)
            command.add_argument("--supplement-sha256", required=True)
        else:
            for key in ("transport", "transport-manifest-sha256", "transport-sha256"):
                command.add_argument("--" + key, required=True)
        command.add_argument("--resolutions")
        command.add_argument("--resolutions-sha256")
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    for action in ("inspect-custody", "seal-response"):
        command = sub.add_parser(action)
        for key in ("transport", "transport-manifest-sha256", "transport-sha256", "output"):
            command.add_argument("--" + key, required=True)
        if action == "seal-response":
            command.add_argument("--reviewer", required=True)
            command.add_argument("--response-input", required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        native = a.action in ("build", "verify-native")
        target = bundle._target(a.output, *((a.repository, a.events, a.archives) if native else ()))
        if native:
            inputs = supplement._cli_inputs(a, gate.read_json(a.handoff))
            kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                          resolutions_pin=a.resolutions_sha256, authorized=a.confirm_private_custody)
            if a.action == "build":
                manifest, raw = build(gate.read_json(a.supplement), a.supplement_sha256, *inputs, **kwargs)
                bundle._write_private(target, raw)
                print(manifest["sha256"])
                print(bundle._sha(raw))
                return 0
            result = verify_native(bundle._read_regular(a.transport, MAX_PACKAGE), a.transport_manifest_sha256,
                                   a.transport_sha256, *inputs, **kwargs)
        else:
            inputs = (bundle._read_regular(a.transport, MAX_PACKAGE), a.transport_manifest_sha256, a.transport_sha256)
            result = (inspect_custody(*inputs, authorized=a.confirm_private_custody) if a.action == "inspect-custody" else
                      seal_response(*inputs, a.reviewer, gate.read_json(a.response_input),
                                    authorized=a.confirm_private_custody))
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local handoff package unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
