"""Self-contained private HTML review view for the native issue 160 matrix.

This is a presentation adapter, not a second source or scoring engine.
Generate the native matrix using the exact retained replay package, use
its canonical advisory worklist, and optionally reconcile the separately
retained test-matrix archives. All dynamic strings are HTML-escaped. The
result has no scripts, external assets, form submissions or network calls.
It contains sensitive source metadata; keep it in approved private custody.
"""
from __future__ import annotations

import argparse
import hashlib
from html import escape
from pathlib import Path
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_native_capability_matrix as matrix
from . import issue160_native_capability_worklist as worklist
from . import issue160_private_combined_replay as bundle

MAX_HTML_BYTES = 16 * 1024 * 1024

SOURCE_LABELS = {
    "no_selected_source_anchors": "No selected source anchors",
    "selected_anchors_unavailable": "Selected anchors unavailable",
    "selected_anchors_present_on_base_and_candidate": "Selected sources unchanged",
    "selected_anchors_present_with_candidate_changes": "Selected sources present with changes",
}
MAPPING_LABELS = {
    "candidate_anchors": "Selected candidate anchors",
    "external_dependency": "External dependency",
    "process_gate": "Process obligation",
    "unmapped_gap": "Unmapped gap",
}
PATH_LABELS = {
    "present_identical_to_reviewed_main": "Present, identical entry",
    "present_changed_from_reviewed_main": "Present, changed entry",
    "present_only_on_candidate": "Present on candidate only",
    "unavailable_on_candidate": "Unavailable on candidate",
}
CSS = """
:root { color-scheme: light; font-family: system-ui, sans-serif; color: #17212b;
 background: #f3f5f7; line-height: 1.55; }
* { box-sizing: border-box; }
body { margin: 0; }
main { max-width: 1200px; margin: auto; padding: 2rem 1.5rem 4rem; }
h1,h2,h3,h4 { line-height: 1.25; color: #14283b; }
h1 { font-size: 2rem; }
h2 { margin-top: 2.4rem; border-bottom: 1px solid #c6d1da; padding-bottom: .5rem; }
h3 { margin-top: 1.5rem; }
p { max-width: 95ch; }
a { color: #14528a; text-underline-offset: .15em; }
a:focus-visible, summary:focus-visible { outline: 3px solid #3577ad; outline-offset: 3px; }
nav { display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; padding: 1rem 0; }
.notice { border-left: .35rem solid #9a5c15; background: #fff7e8; padding: .8rem 1rem; }
.panel { background: white; border: 1px solid #d5dde5; padding: 1rem; margin: .8rem 0; }
.table-wrap { overflow-x: auto; border: 1px solid #d5dde5; background: white; }
table { width: 100%; border-collapse: collapse; text-align: left; }
th,td { padding: .65rem .8rem; border-bottom: 1px solid #dce3e9; vertical-align: top; }
th { background: #e8eef4; font-weight: 650; }
tbody tr:last-child td { border-bottom: none; }
td,dd,code { overflow-wrap: anywhere; }
code { font-size: .9em; }
dl { display: grid; grid-template-columns: minmax(9rem, 1fr) minmax(0, 3fr);
 gap: .5rem 1rem; }
dt { font-weight: 650; }
dd { margin: 0; }
details { background: white; border: 1px solid #d5dde5; margin: .65rem 0; padding: .8rem 1rem; }
summary { cursor: pointer; font-weight: 650; }
.status { font-weight: 650; }
.muted { color: #455867; }
ul { padding-left: 1.5rem; }
@media(max-width: 640px) { main { padding: 1rem; } dl { display: block; }
 dd { margin: .25rem 0 .75rem; } th,td { padding: .45rem; } }
@media print { :root { background: white; } main { max-width: none; padding: 0; }
 nav { display: none; } a { color: inherit; } .table-wrap { overflow: visible; }
 details, .panel { break-inside: avoid; } }
"""


def _text(value):
    """Only primitive native fields become text. None stays explicitly unavailable."""
    if value is None:
        return "Not observed"
    if type(value) is bool:
        return "Yes" if value else "No"
    gate.require(isinstance(value, (str, int)), "unexpected review display value")
    return str(value)


def _e(value):
    return escape(_text(value), quote=True)


def _label(key, labels):
    gate.require(key in labels, "unexpected review state")
    return labels[key]


def _p(text, cls=None):
    return "<p" + (' class="' + _e(cls) + '"' if cls else "") + ">" + _e(text) + "</p>"


def _list(values, empty="None reported"):
    return "<ul>" + "".join("<li>" + _e(value) + "</li>" for value in values) + "</ul>" if values else _p(empty, "muted")


def _table(headers, rows, caption=None):
    # Every cell is a native scalar; never permit raw HTML or Markdown.
    result = ['<div class="table-wrap"><table>']
    if caption:
        result.append("<caption>" + _e(caption) + "</caption>")
    result.append("<thead><tr>")
    result.extend('<th scope="col">' + _e(header) + "</th>" for header in headers)
    result.append("</tr></thead><tbody>")
    for row in rows:
        gate.require(len(row) == len(headers), "review table row width differs")
        result.append("<tr>")
        result.extend("<td>" + _e(cell) + "</td>" for cell in row)
        result.append("</tr>")
    result.append("</tbody></table></div>")
    return "".join(result)


def _pairs(rows):
    return "<dl>" + "".join("<dt>" + _e(key) + "</dt><dd>" + _e(value) + "</dd>" for key, value in rows) + "</dl>"


def _join(values):
    return ", ".join(_text(value) for value in values) if values else "None"


def _section(name, title):
    # Section IDs are fixed internal strings supplied by this module.
    return '<section id="' + _e(name) + '"><h2>' + _e(title) + "</h2>"


def _global(m, w):
    rows = [
        ("Frozen master requirements", m["requirement_count"]),
        ("Open advisory review tasks", w["task_count"]),
        ("Selected capabilities", m["capability_count"]),
        ("Unique selected artifacts", m["unique_selected_artifact_count"]),
        ("Master path references (may overlap)", m["master_artifact_reference_count"]),
        ("Declared dependency proposals", m["declared_dependency_count"]),
        ("Reported combined observation complete", m["global_reported_observation_complete"]),
        ("Requirements closed by this report", 0),
    ]
    content = [_section("overview", "Review overview"), _pairs(rows)]
    content.append("<h3>Requirement source observations</h3>")
    content.append(_table(("Source observation", "Requirements"),
                          [(_label(key, SOURCE_LABELS), count)
                           for key, count in m["requirement_source_state_counts"].items()]))
    content.append("<h3>Mapping categories</h3>")
    content.append(_table(("Declared mapping", "Requirements", "Selected path references"),
                          [(_label(row["group"], MAPPING_LABELS), row["requirement_count"],
                            row["selected_path_reference_count"])
                           for row in m["requirements_by_mapping_kind"]]))
    content.append("<h3>Unavailable or unmapped source anchors</h3>")
    content.append(_pairs((
        ("Requirements with unavailable anchors", _join(m["missing_source_requirement_ids"])),
        ("Requirements without selected anchors", _join(m["unanchored_requirement_ids"])),
    )))
    content.append("<h3>Reported checkout-wide blockers</h3>")
    content.append(_list(m["global_integration_blockers"], "No combined integration blockers reported. Independent review remains required."))
    content.append("</section>")
    return "".join(content)


def _identity(m, matrix_pin, worklist_pin, pytest_pin):
    i = m["identity"]
    return (_section("identity", "Exact evidence identity") + _pairs((
        ("Repository", i["repository"]), ("Repository ID", i["repository_id"]),
        ("Pull request", i["pr_number"]), ("Reviewed base commit", i["base_sha"]),
        ("Candidate head commit", i["head_sha"]), ("Tested merge commit", i["checkout_sha"]),
        ("Tested Git tree", i["checkout_tree_sha"]), ("Run ID", i["run_id"]),
        ("Run attempt", i["run_attempt"]), ("Complete tested tree SHA-256", m["candidate_complete_tree_sha256"]),
        ("Retained combined observation SHA-256", m["combined_observation_sha256"]),
        ("Package SHA-256", m["package_sha256"]), ("Manifest SHA-256", m["manifest_sha256"]),
        ("Frozen checklist SHA-256", m["checklist_sha256"]), ("Capability matrix SHA-256", matrix_pin),
        ("Advisory worklist SHA-256", worklist_pin), ("Supplemental pytest observation SHA-256", pytest_pin),
    )) + _p("The reviewed base is the frozen base of this observation, not an assertion about the live main branch.") +
        "</section>")


def _ci(m, t):
    rows = []
    for job in m["global_ci_observation"]["jobs"]:
        rows.append((job["name"], job["status"], job["conclusion"], job["required_success_observed"],
                     job["adverse_step_count"]))
    content = [_section("ci", "Integration and reported test evidence"),
               _p("These states describe the entire exact checkout. No passing CI job is assigned to an individual requirement."),
               _table(("CI job", "Status", "Conclusion", "Required success observed", "Adverse steps"), rows)]
    c = m["global_ci_observation"]
    content.append(_pairs((
        ("Original installed archive supplied", c["original_installed_archive_supplied"]),
        ("Citation installed archive supplied", c["citation_installed_archive_supplied"]),
        ("Original installed version", c["original_installed_version"]),
        ("Citation installed version", c["citation_installed_version"]),
    )))
    content.append("<h3>Supplemental per-Python test observations</h3>")
    if t is None:
        content.append(_p("No supplemental test archives were requested for this view. This is not a zero-test report.", "muted"))
    else:
        envs = []
        for env in t["environments"]:
            receipt = env["receipt"]
            counts = {} if receipt is None else receipt["summary"]["reported_outcome_counts"]
            envs.append((env["python_version"], env["state"], env["job"]["conclusion"],
                         counts.get("passed"), counts.get("failed"), counts.get("error"), counts.get("skipped"),
                         None if receipt is None else receipt["summary"]["reported_case_count"]))
        content.append(_table(("Python", "Receipt state", "Job conclusion", "Passed", "Failed", "Errored",
                               "Skipped", "Reported cases"), envs))
        content.append(_p("Versions have separate denominators. A missing receipt is not a zero-case observation. Raw JUnit and test identities are not included."))
        event_rows = [(env, env["receipt"]) for env in t["environments"]
                      if env["receipt"] is not None and
                      tested.receipt_format(env["receipt"]) != tested.LEGACY_FORMAT]
        if event_rows:
            content.append("<h4>Outcome-event reporting basis</h4>")
            content.append(_p("These environments report pytest outcome events, not unique collected tests. A call and its subtests or teardown error may contribute multiple events. Do not compare these counts directly with legacy JUnit testcase counts."))
            content.append(_table(("Python", "Reporting basis"), [
                (env["python_version"], tested.receipt_format(env["receipt"]))
                for env in t["environments"]]))
            content.append(_table(("Python", "Event kind", "Passed", "Failed", "Errored", "Skipped"), [
                (env["python_version"], kind, counts["passed"], counts["failed"], counts["error"], counts["skipped"])
                for env, receipt in event_rows
                for kind, counts in sorted(receipt["event_kind_outcome_counts"].items())]))
        content.append("<h4>Supplemental reported blockers</h4>")
        content.append(_list(t["supplemental_observation_blockers"]))
    content.append("</section>")
    return "".join(content)


def _review_waves(w):
    rows = [(wave["review_wave"], _join(wave["requirement_ids"]), wave["requirement_count"],
             wave["task_count"]) for wave in w["review_waves"]]
    return (_section("waves", "Declared review sequence") +
            _p("These waves follow the declared prerequisite graph. They do not establish clinical priority or prerequisite completion.") +
            _table(("Wave", "Requirement IDs", "Requirements", "Advisory tasks"), rows) +
            "<h3>Proposed role groups</h3>" +
            _table(("Proposed role (not assigned)", "Advisory task count"),
                   [(row["role"], row["task_count"]) for row in w["proposed_role_groups"]]) +
            "</section>")


def _requirement_details(row, tasks, artifact_index, test_index):
    ident = row["id"]
    source = _label(row["source_state"], SOURCE_LABELS)
    content = ['<details id="requirement-' + _e(ident) + '"><summary>' + _e(ident + " — " + source) + "</summary>",
               _p(row["text"]),
               _pairs((
                   ("Section", row["section"]), ("Mapping", _label(row["mapping_kind"], MAPPING_LABELS)),
                   ("Proposed owner", row["owner_role_proposed"]), ("Proposed workflow", row["workflow_proposed"]),
                   ("Remaining gap", row["remaining_gap"]), ("Review wave", row["review_wave"]),
                   ("Declared prerequisites", _join(row["prerequisites"])),
                   ("Linked capabilities", _join(row["linked_capability_ids"])),
                   ("Exact-path dependency PRs", _join(row["exact_path_dependency_prs"])),
                   ("Software maturity", "Not established by source traceability"),
                   ("Scientific maturity", "Not established by source traceability"),
               ))]
    content.append("<h4>Selected source anchors</h4>")
    if row["selected_paths"]:
        content.append(_table(("Selected path", "Kind", "Reviewed base", "Candidate", "Source observation"),
                              [(path, artifact_index[path]["kind"], artifact_index[path]["base_state"],
                                artifact_index[path]["candidate_state"],
                                _label(artifact_index[path]["disposition"], PATH_LABELS))
                               for path in row["selected_paths"]]))
    else:
        content.append(_p("No selected source anchors mapped. Review the retained scope and remaining gap."))
    if test_index is not None:
        paths = [path for path in row["selected_paths"] if path in test_index]
        if paths:
            content.append("<h4>Selected test path observations</h4>")
            rows = []
            for path in paths:
                for env in test_index[path]["environment_observations"]:
                    counts = env["reported_outcome_counts"] or {}
                    rows.append((path, env["python_version"], env["reported_case_count"], counts.get("passed"),
                                 counts.get("failed"), counts.get("error"), counts.get("skipped")))
            content.append(_table(("Test path", "Python", "Reported cases", "Passed", "Failed", "Errored", "Skipped"), rows))
            content.append(_p("These path counts may be referenced by multiple requirements; they are not per-requirement clinical outcomes.", "muted"))
    content.append("<h4>Open advisory review tasks</h4>")
    content.append(_table(("Kind", "Proposed role", "Action"),
                          [(task["kind"], task["proposed_role"], task["action"]) for task in tasks]))
    content.append("</details>")
    return "".join(content)


def _requirements(m, w, t):
    index = matrix._index(m["selected_artifacts"], "path")
    tasks = matrix._index(w["tasks"], "task_id")
    task_refs = matrix._index(w["requirement_task_index"], "requirement_id")
    test_index = None if t is None else matrix._index(t["selected_test_paths"], "path")
    rows = matrix._index(m["requirements"], "id")
    gate.require(set(rows) == set(task_refs), "requirement/worklist roster differs")
    content = [_section("requirements", "Every frozen master requirement"),
               _p("Expand any requirement to inspect its exact selected paths, remaining gap and advisory tasks. No requirement is closed.")]
    for wave in w["review_waves"]:
        content.append("<h3>Review wave " + _e(wave["review_wave"]) + "</h3>")
        for ident in wave["requirement_ids"]:
            row = rows[ident]
            content.append(_requirement_details(row, [tasks[key] for key in task_refs[ident]["task_ids"]],
                                                index, test_index))
    content.append("</section>")
    return "".join(content)


def _capabilities(m):
    content = [_section("capabilities", "Selected capability inventory")]
    for row in m["capabilities"]:
        content.append("<details><summary>" + _e(row["id"] + " — " + row["capability"]) + "</summary>")
        content.append(_pairs((
            ("Stage", row["stage"]), ("Requirement", row["requirement"]),
            ("Proposed owner", row["owner_role_proposed"]), ("Remaining gate", row["remaining_gate"]),
            ("Candidate source state", row["candidate_source_state"]), ("Selected paths", row["selected_path_count"]),
            ("Linked requirements", _join(row["linked_master_requirement_ids"])),
            ("Qualification categories", _join(row["gate_categories"])),
        )))
        content.append(_list(row["selected_paths"]))
        content.append("</details>")
    content.append("</section>")
    return "".join(content)


def _proposals(m, w):
    content = [_section("proposals", "Declared dependency proposals and global review"),
               _p("Exact proposal path associations are source-navigation observations, not semantic equivalence or permission to close a PR."),
               _table(("Dependency PR", "Changed paths", "Selected paths", "Other paths", "All proposal paths match candidate"),
                      [(row["dependency_pr"], row["changed_path_count"], row["exact_selected_path_count"],
                        row["other_proposed_path_count"], row["all_proposed_paths_match_candidate"])
                       for row in m["dependency_proposals"]])]
    for row in m["dependency_proposals"]:
        content.append("<details><summary>Dependency PR " + _e(row["dependency_pr"]) + "</summary>")
        content.append(_pairs((("Head", row["head_commit"]), ("Fork", row["fork_commit"]))))
        content.append(_list(row["exact_selected_paths"], "No exact selected path association"))
        content.append("</details>")
    tasks = matrix._index(w["tasks"], "task_id")
    content.append("<h3>Global advisory tasks</h3>")
    rows = [tasks[key] for key in w["global_review_task_ids"]]
    content.append(_table(("Kind", "Subject", "Proposed role", "Action"),
                          [(row["kind"], "; ".join(key + ": " + _text(value) for key, value in sorted(row["subject"].items())),
                            row["proposed_role"], row["action"]) for row in rows]))
    content.append("</section>")
    return "".join(content)


def _render(matrix_value, worklist_value, pytest_value=None):
    """Internal formatting only. Public entry point always recomputes native evidence."""
    m, w = matrix_value["payload"], worklist_value["payload"]
    t = None if pytest_value is None else pytest_value["payload"]
    title = "Clinical AI Eval — Issue 160 evidence review"
    sections = (("overview", "Overview"), ("identity", "Evidence identity"), ("ci", "CI and tests"),
                ("waves", "Review sequence"), ("requirements", "Requirements"),
                ("capabilities", "Capabilities"), ("proposals", "Dependencies"), ("limitations", "Limitations"))
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             "<title>" + _e(title) + "</title><style>" + CSS + "</style></head><body><main>",
             "<h1>" + _e(title) + "</h1>",
             '<div class="notice"><strong>Private advisory review only.</strong> This view does not establish clinical safety, scientific qualification, reviewer independence, merge authority or deployment readiness. All requirements remain open.</div>',
             '<nav aria-label="Report sections">']
    parts.extend('<a href="#' + _e(key) + '">' + _e(label) + "</a>" for key, label in sections)
    parts.extend(["</nav>", _global(m, w), _identity(m, matrix_value["sha256"], worklist_value["sha256"],
                                                 None if pytest_value is None else pytest_value["sha256"]),
                  _ci(m, t), _review_waves(w), _requirements(m, w, t), _capabilities(m), _proposals(m, w),
                  _section("limitations", "Scope and limitations"),
                  _p(m["mapping_scope_note"]), _p(m["capability_scope_note"]),
                  _list(sorted(set(m["limitations"] + w["limitations"] + ([] if t is None else t["limitations"])))),
                  _p("This HTML is a presentation of independently replayed receipts, not an independently authenticated report. Retain the source package, digests and qualification evidence separately."),
                  "</section></main></body></html>"])
    result = "".join(parts).encode("utf-8")
    gate.require(len(result) <= MAX_HTML_BYTES, "private review HTML exceeds size limit")
    return result


def capture(repository, raw, manifest_pin, package_pin, archives=None, *, authorized=False):
    gate.require(authorized is True, "explicit private review display authorization required")
    inputs = (repository, raw, manifest_pin, package_pin)
    value = matrix.capture(*inputs, authorized=True)
    # This is the existing canonical worklist projection applied to the
    # freshly recomputed matrix, not a caller-supplied advisory summary.
    tasks = worklist._project(value, value["sha256"])
    pytest_value = None if archives is None else tested.capture(
        value, value["sha256"], inputs, archives, authorized=True)
    return _render(value, tasks, pytest_value)


def verify(retained, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private review display authorization required")
    gate.require(isinstance(retained, bytes) and 0 < len(retained) <= MAX_HTML_BYTES,
                 "bounded retained HTML required")
    gate.require(hashlib.sha256(retained).hexdigest() == gate._digest(pin), "retained HTML byte digest differs")
    result = capture(*inputs, authorized=True)
    gate.require(result == retained, "private review HTML does not reproduce")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "package", "manifest-sha256", "package-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--archives")
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    a = p.parse_args(argv)
    try:
        roots = [a.repository] + ([] if a.archives is None else [a.archives])
        out = bundle._target(a.output, *roots)
        raw = bundle._read_regular(a.package, bundle.MAX_PACKAGE)
        archives = None if a.archives is None else tested._read_archives(a.archives)
        inputs = (a.repository, raw, a.manifest_sha256, a.package_sha256, archives)
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(bundle._read_regular(a.report, MAX_HTML_BYTES), a.report_sha256,
                         *inputs, authorized=a.confirm_private_custody))
        bundle._write_private(out, result)
        print(hashlib.sha256(result).hexdigest())
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private review view unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
