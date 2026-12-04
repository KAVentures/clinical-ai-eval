"""Private local focused-rerun navigation, derived from offline inspection.

No local test is executed by this formatter. The HTML and CSV are
deterministic views of the canonical inspection, with separate original
CI and local counts and an explicit comparability state. Operator reason
text, private test names, source text and raw logs are never rendered.
"""
from __future__ import annotations

import argparse
import hashlib
import sys

from . import issue160_integration_gate as gate
from . import issue160_local_rerun_inspection as inspect
from . import issue160_private_capability_review_html as html
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory
from . import issue160_retained_pytest_report as junit

FORMATS = ("html", "paths", "task-links")
MAX_HTML_BYTES = 16 * 1024 * 1024
COMPARISONS = {
    "no_matching_ci_python_minor": "No matching CI Python minor",
    "original_path_outcomes_unavailable": "Original path outcomes unavailable",
    "local_path_outcomes_unavailable": "Local path outcomes unavailable",
    "different_report_denominators": "Different report denominators",
    "descriptive_outcome_counts_comparable": "Descriptive outcome counts comparable",
}


def _anchor(path):
    return "path-" + gate.digest({"path": path})


def _counts(value):
    return (None,) * len(junit.STATUSES) if value is None else tuple(value[key] for key in junit.STATUSES)


def _path_html(row):
    state = html._label(row["comparison_state"], COMPARISONS)
    parts = ['<details id="' + _anchor(row["path"]) + '"><summary>' +
             html._e(row["path"] + " — " + state) + "</summary>",
             html._pairs((
                 ("Matching original Python minor", row["original_ci_python_version"]),
                 ("Original path observation", row["original_ci_path_state"]),
                 ("Original report format", row["original_ci_report_format"]),
                 ("Original job required success observed", row["original_ci_job_required_success_observed"]),
                 ("Local path observation", row["local_path_state"]),
                 ("Same testcases established", False),
                 ("Review task closed", False),
             )),
             "<h3>Reported outcomes</h3>",
             html._table(("Observation", *junit.STATUSES), [
                 ("Original CI", *_counts(row["original_ci_reported_outcome_counts"])),
                 ("Local focused run", *_counts(row["local_reported_outcome_counts"])),
                 ("Local minus original (descriptive only)", *_counts(row["local_minus_original_outcome_counts"])),
             ])]
    if row["local_minus_original_outcome_counts"] is None:
        parts.append(html._p("No descriptive count difference is available for this comparison. Unavailable outcomes are not zero."))
    else:
        parts.append(html._p("The differences are aggregate counts, not matched testcase outcomes or evidence of a regression cause."))
    parts.extend(("<h3>Existing review context task IDs</h3>",
                  html._list(row["review_context_task_ids"]), "</details>"))
    return "".join(parts)


def _html(value):
    p = value["payload"]
    title = "Clinical AI Eval — Local focused rerun inspection"
    identity = p["identity"]
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             "<title>" + html._e(title) + "</title><style>" + html.CSS + "</style></head><body><main>",
             "<h1>" + html._e(title) + "</h1>",
             '<div class="notice"><strong>Private local evidence.</strong> The recorded focused run is not authenticated or independently reproduced. It does not replace full CI. All review tasks remain open.</div>',
             '<nav aria-label="Report sections"><a href="#overview">Overview</a><a href="#identity">Evidence identity</a><a href="#paths">Selected paths</a><a href="#limits">Limitations</a></nav>',
             html._section("overview", "Local execution observation"),
             html._pairs((
                 ("Selected test files", p["selected_path_count"]),
                 ("Reported local Python version", p["local_python_version"]),
                 ("Matching original Python minor", p["matching_original_python_minor"]),
                 ("Reported local execution state", p["execution_state_reported"]),
                 ("Reported local exit code", p["process_exit_code_reported"]),
                 ("Pinned source commitments reproduced", p["pinned_source_commitments_reproduced"]),
                 ("Minimized outcome denominators checked", p["minimized_outcome_denominators_checked"]),
                 ("Original CI evidence unchanged", p["original_ci_evidence_unchanged"]),
                 ("Tasks closed", 0), ("Requirements closed", 0),
             )),
             html._p("The inspection verifies retained digests, source objects and reported denominator consistency. It never executes repository tests."),
             "</section>", html._section("identity", "Exact source and evidence commitments"),
             html._pairs((
                 ("Repository", identity["repository"]),
                 ("Candidate PR", identity["pr_number"]),
                 ("Original CI run", identity["run_id"]),
                 ("Original CI attempt", identity["run_attempt"]),
                 ("Original tested checkout", identity["checkout_sha"]),
                 ("Candidate complete tree SHA-256", p["candidate_tree_sha256"]),
                 ("Changed-test report SHA-256", p["changed_test_report_sha256"]),
                 ("Focused rerun plan SHA-256", p["rerun_plan_sha256"]),
                 ("Local receipt SHA-256", p["local_rerun_sha256"]),
                 ("Inspection SHA-256", value["sha256"]),
             )),
             "</section>", html._section("paths", "Explicitly selected paths"), "<ul>"]
    for row in p["paths"]:
        parts.append('<li><a href="#' + _anchor(row["path"]) + '">' + html._e(row["path"]) + "</a></li>")
    parts.append("</ul>")
    parts.extend(_path_html(row) for row in p["paths"])
    parts.extend(["</section>", html._section("limits", "Scope and limitations"),
                  html._list(p["limitations"]), "</section></main></body></html>"])
    result = "".join(parts).encode("utf-8")
    gate.require(len(result) <= MAX_HTML_BYTES, "local inspection HTML exceeds byte limit")
    return result


def _headers(prefix):
    return tuple(prefix + "_" + key for key in junit.STATUSES)


def _paths(p):
    rows = []
    for row in p["paths"]:
        rows.append((row["path"], row["original_ci_python_version"], p["local_python_version"],
                     row["comparison_state"], row["original_ci_path_state"], row["original_ci_report_format"],
                     row["original_ci_job_required_success_observed"], row["local_path_state"],
                     *_counts(row["original_ci_reported_outcome_counts"]),
                     *_counts(row["local_reported_outcome_counts"]),
                     *_counts(row["local_minus_original_outcome_counts"]),
                     directory._join(row["review_context_task_ids"]), False, False))
    inspect.same(len(rows), p["selected_path_count"], "local export path denominator differs")
    return directory._csv(("path", "original_ci_python_minor", "local_python_version",
                           "comparison_state", "original_ci_path_state", "original_ci_report_format",
                           "original_ci_job_required_success_observed", "local_path_state",
                           *_headers("original"), *_headers("local"), *_headers("delta"),
                           "review_context_task_ids", "same_testcases_established", "task_closed"), rows)


def _links(p):
    rows = [(row["path"], ident, False) for row in p["paths"] for ident in row["review_context_task_ids"]]
    inspect.same(len({row[:2] for row in rows}), len(rows), "duplicate local path task link")
    return directory._csv(("path", "journal_task_id", "task_closed"), rows)


def _render(value, format):
    gate.require(format in FORMATS, "unsupported local inspection export format")
    if format == "html":
        return _html(value)
    return (_paths if format == "paths" else _links)(value["payload"])


def capture(format, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private local inspection export authorization required")
    gate.require(format in FORMATS, "unsupported local inspection export format")
    return _render(inspect.inspect(*inputs, authorized=True), format)


def verify(retained, pin, format, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private local inspection export authorization required")
    gate.require(format in FORMATS, "unsupported local inspection export format")
    limit = MAX_HTML_BYTES if format == "html" else directory.MAX_CSV_BYTES
    gate.require(isinstance(retained, bytes) and 0 < len(retained) <= limit,
                 "bounded local inspection export required")
    gate.require(hashlib.sha256(retained).hexdigest() == gate._digest(pin), "local export byte digest differs")
    result = capture(format, *inputs, authorized=True)
    gate.require(result == retained, "local inspection export does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        command = sub.add_parser(action)
        for key in ("repository", "receipt", "receipt-sha256", "plan", "plan-sha256",
                    "report", "report-sha256", "output"):
            command.add_argument("--" + key, required=True)
        command.add_argument("--format", choices=FORMATS, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--export", required=True)
            command.add_argument("--export-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository)
        inputs = (a.repository, gate.read_json(a.receipt), a.receipt_sha256,
                  gate.read_json(a.plan), a.plan_sha256, gate.read_json(a.report), a.report_sha256)
        limit = MAX_HTML_BYTES if a.format == "html" else directory.MAX_CSV_BYTES
        result = (capture(a.format, *inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(bundle._read_regular(a.export, limit), a.export_sha256, a.format, *inputs,
                         authorized=a.confirm_private_custody))
        bundle._write_private(target, result)
        print(hashlib.sha256(result).hexdigest())
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local inspection export unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
