"""Offline native whole-tree review display and normalized navigation exports.

The canonical accounting view performs the native replay; this module
merely renders its exact observations. Neither output contains source
blob text or private reviewer note bodies. All output is sensitive
project metadata and must remain in approved private custody.
"""
from __future__ import annotations

import hashlib
import sys

from . import issue160_integration_gate as gate
from . import issue160_native_content_accounting_view as accounting
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_capability_review_html as html
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory

FORMATS = ("html", "paths", "proposal-references", "task-links", "tasks", "resolution-bases")
MAX_HTML_BYTES = 16 * 1024 * 1024
STATE_LABELS = {
    "explicit_resolution_required": "Explicit source resolution required",
    "candidate_content_differs": "Candidate content differs",
    "explicit_specification_matches_candidate": "Explicit specification matches candidate",
    "exact_proposal_or_main_entry_observed": "Exact proposed or main entry observed",
}


def _entry(entry):
    if entry is None:
        return "Absent"
    return " / ".join(entry[key] for key in ("mode", "type", "oid"))


def _entry_columns(entry):
    return (None, None, None) if entry is None else tuple(entry[key] for key in ("mode", "type", "oid"))


def _headers(prefix):
    return tuple(prefix + "_" + suffix for suffix in ("mode", "type", "git_oid"))


def _anchor(path):
    return "path-" + gate.digest({"path": path})


def _task_anchor(ident):
    return "task-" + gate._digest(ident)


def _identity(p, pin):
    return (html._section("identity", "Exact source and review identity") + html._pairs((
        ("Repository", p["identity"]["repository"]),
        ("Candidate PR", p["identity"]["pr_number"]),
        ("Reviewed main commit", p["reviewed_main_commit"]),
        ("Candidate source commit", p["candidate_source_commit"]),
        ("Candidate tree SHA-256", p["candidate_tree_sha256"]),
        ("Expected tree SHA-256", p["expected_tree_sha256"]),
        ("Native provider review SHA-256", p["native_provider_review_sha256"]),
        ("Reconciliation SHA-256", p["reconciliation_sha256"]),
        ("Review journal SHA-256", p["review_journal_sha256"]),
        ("Dependency audit SHA-256", p["dependency_audit_sha256"]),
        ("Content plan SHA-256", p["content_plan_sha256"]),
        ("Content check SHA-256", p["content_check_sha256"]),
        ("Resolution specification SHA-256", p["resolutions_sha256"]),
        ("Accounting view SHA-256", pin),
    )) + "</section>")


def _overview(p):
    return (html._section("overview", "Whole-tree source accounting") + html._pairs((
        ("Complete candidate tree paths", p["candidate_path_count"]),
        ("Expected tree paths", p["expected_path_count"]),
        ("Unique proposal paths", p["proposal_path_count"]),
        ("Proposal references", p["proposal_reference_count"]),
        ("Candidate changes outside proposals", p["outside_proposal_candidate_change_count"]),
        ("Required resolution paths", p["required_resolution_path_count"]),
        ("Remaining required resolutions", p["remaining_required_resolution_count"]),
        ("Exact candidate differences", p["candidate_difference_count"]),
        ("Navigation paths", p["accounted_navigation_path_count"]),
        ("Distinct linked review tasks", p["linked_distinct_journal_task_count"]),
        ("Exact candidate content accounted for", p["exact_candidate_content_accounted_for"]),
        ("All declared dependency heads ancestors", p["all_declared_dependency_heads_ancestors"]),
        ("Tasks closed", 0), ("Requirements closed", 0),
    )) + html._p("Matching the expected tree accounts for exact source entries only. Explicit specifications may preserve, omit or adapt a proposed entry. Neither a matching tree nor a retained note establishes semantic equivalence or independent review completion.") +
        "<h3>Retained integration blockers</h3>" +
        html._table(("Origin", "Blocker"), [(row["origin"], row["label"]) for row in p["observed_blockers"]]) +
        "<h3>Unclassified open PRs</h3>" + html._list(p["unclassified_open_pr_numbers"]) + "</section>")


def _task_links(ids):
    if not ids:
        return html._p("No directly linked task.")
    return "<ul>" + "".join('<li><a href="#' + _task_anchor(ident) + '">' +
                            html._e(ident) + "</a></li>" for ident in ids) + "</ul>"


def _path(row):
    state = STATE_LABELS[row["accounting_state"]]
    parts = ['<details id="' + _anchor(row["path"]) + '"><summary>' +
             html._e(row["path"] + " — " + state) + "</summary>",
             html._pairs((
                 ("Proposal path state", row["proposal_state"]),
                 ("Proposal references", row["proposal_reference_count"]),
                 ("Required resolution in frozen plan", row["required_resolution_in_frozen_plan"]),
                 ("Remaining required resolution", row["remaining_required_resolution"]),
                 ("Review task closed", False),
             )),
             "<h3>Exact proposed entries</h3>"]
    if row["proposal_references"]:
        parts.append(html._table(("Dependency PR", "Fork", "Proposal", "Reviewed main", "Candidate", "Candidate state"),
                                 [(ref["dependency_pr"], _entry(ref["fork_entry"]), _entry(ref["proposed_entry"]),
                                   _entry(ref["main_entry"]), _entry(ref["candidate_entry"]), ref["candidate_state"])
                                  for ref in row["proposal_references"]]))
    else:
        parts.append(html._p("No direct proposal reference. This path remains within whole-tree accounting."))
    outside = row["outside_proposal_candidate_change"]
    if outside is not None:
        parts.append("<h3>Candidate change outside declared proposals</h3>")
        parts.append(html._pairs((("Change kind", outside["change_kind"]),
                                  ("Reviewed main", _entry(outside["reviewed_main_entry"])),
                                  ("Candidate", _entry(outside["candidate_entry"])))))
    if row["prefix_conflict_related_paths"]:
        parts.append("<h3>Provisional file/directory conflict endpoints</h3><ul>")
        for path in row["prefix_conflict_related_paths"]:
            parts.append('<li><a href="#' + _anchor(path) + '">' + html._e(path) + "</a></li>")
        parts.append("</ul>")
    difference = row["candidate_difference"]
    if difference is not None:
        parts.append("<h3>Remaining candidate difference</h3>")
        parts.append(html._pairs((("State", difference["state"]),
                                  ("Expected entry", _entry(difference["expected"])),
                                  ("Actual entry", _entry(difference["actual"])))))
    chosen = row["explicit_specification"]
    if chosen is not None:
        basis = row["basis_observation"]
        parts.append("<h3>Explicit resolution specification</h3>")
        parts.append(html._pairs((
            ("Specification kind", chosen["kind"]),
            ("Selected entry", _entry(chosen["expected"])),
            ("Basis digest", basis["basis_sha256"]),
            ("Retained note state", basis["retained_note_state"]),
            ("Basis journal task", basis["journal_task_id"]),
            ("Approval established", False),
        )))
        parts.append(html._p("A retained digest match is not a review decision. The basis must be independently assessed."))
    parts.extend(("<h3>Direct source review tasks</h3>", _task_links(row["direct_source_journal_task_ids"]),
                  "<h3>Prefix-related review tasks</h3>", _task_links(row["prefix_related_journal_task_ids"]),
                  "<h3>Independent native review obligation</h3>",
                  _task_links([row["independent_native_review_task_id"]]), "</details>"))
    return "".join(parts)


def _tasks_html(p):
    parts = [html._section("tasks", "Distinct linked review tasks"),
             html._p("These tasks are listed once, even when linked from many source paths. Note counts do not measure clinical readiness.")]
    for row in p["linked_journal_tasks"]:
        parts.append('<details id="' + _task_anchor(row["journal_task_id"]) + '"><summary>' +
                     html._e(row["kind"] + " — " + row["journal_task_id"]) + "</summary>")
        parts.append(html._pairs((
            ("Manual note state", row["manual_note_state"]),
            ("Retained note events", row["note_count"]),
            ("Active notes", row["active_note_count"]),
            ("Active disagreements", row["active_disagreement_count"]),
            ("Active follow-up requests", row["active_followup_count"]),
            ("Task closed", False),
        )))
        parts.append("<h3>Active note commitments</h3>" + html._list(row["active_note_sha256"]))
        parts.append("<h3>Withdrawn note commitments</h3>" + html._list(row["withdrawn_note_sha256"]))
        parts.append("</details>")
    parts.append("</section>")
    return "".join(parts)


def _html(report):
    p = report["payload"]
    title = "Clinical AI Eval — Whole-tree content accounting"
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             "<title>" + html._e(title) + "</title><style>" + html.CSS + "</style></head><body><main>",
             "<h1>" + html._e(title) + "</h1>",
             '<div class="notice"><strong>Private advisory review.</strong> Exact source accounting does not establish semantic preservation or authorize deployment. All review tasks remain open.</div>',
             '<nav aria-label="Report sections"><a href="#overview">Overview</a><a href="#identity">Evidence identity</a><a href="#paths">Source accounting</a><a href="#tasks">Review tasks</a><a href="#limits">Limitations</a></nav>',
             _overview(p), _identity(p, report["sha256"]), html._section("paths", "Complete changed-path navigation"),
             html._table(("Path", "Accounting state", "Proposal references", "Remaining resolution"),
                         [(row["path"], STATE_LABELS[row["accounting_state"]],
                           row["proposal_reference_count"], row["remaining_required_resolution"])
                          for row in p["navigation_paths"]])]
    parts.extend(_path(row) for row in p["navigation_paths"])
    parts.extend(["</section>", _tasks_html(p), html._section("limits", "Scope and limitations"),
                  html._list(p["limitations"]), "</section></main></body></html>"])
    result = "".join(parts).encode("utf-8")
    gate.require(len(result) <= MAX_HTML_BYTES, "content accounting HTML exceeds byte limit")
    return result


def _paths(p):
    rows = []
    for item in p["navigation_paths"]:
        diff = item["candidate_difference"]
        chosen = item["explicit_specification"]
        outside = item["outside_proposal_candidate_change"]
        rows.append((
            item["path"], item["accounting_state"], item["proposal_state"], item["proposal_reference_count"],
            outside is not None, None if outside is None else outside["change_kind"],
            item["required_resolution_in_frozen_plan"], item["remaining_required_resolution"],
            directory._join(item["prefix_conflict_related_paths"]),
            None if diff is None else diff["state"],
            *_entry_columns(None if diff is None else diff["expected"]),
            *_entry_columns(None if diff is None else diff["actual"]),
            None if chosen is None else chosen["kind"],
            None if chosen is None else chosen["basis_sha256"],
            directory._join(item["direct_source_journal_task_ids"]),
            directory._join(item["prefix_related_journal_task_ids"]), item["independent_native_review_task_id"], False,
        ))
    accounting.same(len(rows), p["accounted_navigation_path_count"], "export navigation denominator differs")
    return directory._csv(("path", "accounting_state", "proposal_state", "proposal_reference_count",
                           "outside_proposal_change", "outside_change_kind", "required_resolution",
                           "remaining_resolution", "prefix_conflict_related_paths", "difference_state",
                           *_headers("expected"), *_headers("actual"), "specification_kind", "basis_sha256",
                           "direct_source_journal_task_ids", "prefix_related_journal_task_ids",
                           "independent_native_review_task_id", "task_closed"), rows)


def _references(p):
    rows = []
    for item in p["navigation_paths"]:
        for ref in item["proposal_references"]:
            rows.append((item["path"], ref["dependency_pr"], *_entry_columns(ref["fork_entry"]),
                         *_entry_columns(ref["proposed_entry"]), *_entry_columns(ref["main_entry"]),
                         *_entry_columns(ref["candidate_entry"]), ref["candidate_state"],
                         ref["reviewed_main_state"], ref["review_task_state"], ref["journal_task_id"],
                         ref["branch_journal_task_id"], directory._join(ref["linked_requirements"])))
    accounting.same(len(rows), p["proposal_reference_count"], "export proposal reference denominator differs")
    accounting.same(len({row[:2] for row in rows}), len(rows), "duplicate proposal reference export")
    return directory._csv(("path", "dependency_pr", *_headers("fork"), *_headers("proposed"),
                           *_headers("main"), *_headers("candidate"), "candidate_state", "reviewed_main_state",
                           "review_task_state", "journal_task_id", "branch_journal_task_id", "linked_requirements"), rows)


def _task_links_csv(p):
    rows = []
    for row in p["navigation_paths"]:
        for ident in row["review_context_task_ids"]:
            rows.append((row["path"], ident, ident in row["direct_source_journal_task_ids"],
                         ident in row["prefix_related_journal_task_ids"],
                         ident == row["independent_native_review_task_id"]))
    accounting.same(len({row[:2] for row in rows}), len(rows), "duplicate path/task association")
    return directory._csv(("path", "journal_task_id", "direct_source_task", "prefix_related_task",
                           "independent_native_review_task"), rows)


def _tasks(p):
    rows = [(row["journal_task_id"], row["kind"], row["manual_note_state"], row["note_count"],
             row["active_note_count"], row["active_disagreement_count"], row["active_followup_count"],
             directory._join(row["active_note_sha256"]), directory._join(row["withdrawn_note_sha256"]), False)
            for row in p["linked_journal_tasks"]]
    accounting.same(len(rows), p["linked_distinct_journal_task_count"], "export task denominator differs")
    return directory._csv(("journal_task_id", "kind", "manual_note_state", "retained_note_events",
                           "active_notes", "active_disagreements", "active_followups",
                           "active_note_sha256", "withdrawn_note_sha256", "task_closed"), rows)


def _bases(p):
    rows = []
    for item in p["navigation_paths"]:
        chosen = item["explicit_specification"]
        if chosen is None:
            continue
        basis = item["basis_observation"]
        rows.append((item["path"], chosen["kind"], *_entry_columns(chosen["expected"]),
                     basis["basis_sha256"], basis["retained_note_state"], basis["journal_task_id"],
                     item["accounting_state"], False))
    return directory._csv(("path", "specification_kind", *_headers("selected"), "basis_sha256",
                           "retained_note_state", "basis_journal_task_id", "accounting_state",
                           "basis_approval_established"), rows)


def _render(report, format):
    gate.require(format in FORMATS, "unsupported accounting export format")
    if format == "html":
        return _html(report)
    functions = {"paths": _paths, "proposal-references": _references, "task-links": _task_links_csv,
                 "tasks": _tasks, "resolution-bases": _bases}
    return functions[format](report["payload"])


def capture(format, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private accounting export authorization required")
    gate.require(format in FORMATS, "unsupported accounting export format")
    return _render(accounting.capture(*inputs, authorized=True, **kwargs), format)


def verify(retained, pin, format, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private accounting export authorization required")
    limit = MAX_HTML_BYTES if format == "html" else directory.MAX_CSV_BYTES
    gate.require(isinstance(retained, bytes) and 0 < len(retained) <= limit, "bounded accounting export required")
    gate.require(hashlib.sha256(retained).hexdigest() == gate._digest(pin), "accounting export byte digest differs")
    result = capture(format, *inputs, authorized=True, **kwargs)
    gate.require(result == retained, "accounting export does not reproduce")
    return result


def main(argv=None):
    a = accounting.parser(formats=FORMATS).parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository, a.events)
        inputs = view.cli_inputs(a)
        kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                      resolutions_pin=a.resolutions_sha256, authorized=a.confirm_private_custody)
        limit = MAX_HTML_BYTES if a.format == "html" else directory.MAX_CSV_BYTES
        result = (capture(a.format, *inputs, **kwargs) if a.action == "capture" else
                  verify(bundle._read_regular(a.report, limit), a.report_sha256, a.format, *inputs, **kwargs))
        bundle._write_private(target, result)
        print(hashlib.sha256(result).hexdigest())
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private accounting export unavailable; no merge conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
