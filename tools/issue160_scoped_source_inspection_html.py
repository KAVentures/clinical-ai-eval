"""Self-contained private browser view of explicitly selected proposal diffs.

This formatter reuses the bounded immutable Git preview and requires its
full native replay. It never loads external resources or interprets a
diff as executable code. Source text remains sensitive.
"""
from __future__ import annotations

import hashlib
import sys

from . import issue160_integration_gate as gate
from . import issue160_private_capability_review_html as html
from . import issue160_private_combined_replay as bundle
from . import issue160_private_source_preview as preview
from . import issue160_scoped_source_inspection as inspect

MAX_HTML_BYTES = 16 * 1024 * 1024
SIDE_LABELS = {
    "fork": "Common ancestor (fork)",
    "proposed": "Frozen dependency proposal",
    "main": "Reviewed main",
    "candidate": "Candidate",
}
SIDE_STATES = {
    "path_absent": "Path absent",
    "symlink_not_read": "Symbolic link not read",
    "gitlink_not_read": "Gitlink not read",
    "blob_size_limit": "Blob size limit",
    "aggregate_blob_budget": "Aggregate blob budget",
    "not_utf8": "Not UTF-8",
    "unsupported_text_controls": "Unsupported text controls",
    "line_count_limit": "Line count limit",
    "line_length_limit": "Line length limit",
    "text_available": "Text available",
}
DIFF_STATES = {
    "exact_entry_equal": "Exact Git entries equal",
    "same_text_different_entry": "Same text, different Git entries",
    "text_preview_unavailable": "Text preview unavailable",
    "diff_line_limit": "Diff line limit",
    "text_difference": "Text difference",
}
CSS = """
.source-diff { background: #f7f9fb; border: 1px solid #d5dde5;
 overflow: auto; font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
 font-size: .85rem; line-height: 1.5; padding: 0; margin: .5rem 0 1rem; }
.diff-line { display: block; min-width: max-content; white-space: pre; padding: 0 .7rem; }
.diff-added { background: #e6f4e9; color: #174b2b; }
.diff-removed { background: #fcebea; color: #762e2b; }
.diff-header { background: #e5ecf2; color: #23384b; }
.diff-hunk { background: #e9eef8; color: #263c77; }
.diff-context { color: #253342; }
@media print { .source-diff { overflow: visible; } .diff-line { white-space: pre-wrap;
 overflow-wrap: anywhere; min-width: 0; } }
"""


def _entry(entry):
    if entry is None:
        return "Absent"
    return " / ".join(entry[key] for key in ("mode", "type", "oid"))


def _side_rows(row):
    sides = row["sides"]
    gate.require(set(sides) == set(preview.SIDES), "source preview side roster differs")
    rows = []
    for side in preview.SIDES:
        item = sides[side]
        state = item["preview_state"]
        gate.require(state in SIDE_STATES, "unexpected blob preview state")
        rows.append((SIDE_LABELS[side], _entry(item["entry"]), SIDE_STATES[state],
                     item["size_bytes"], item["line_count"], item["content_sha256"]))
    return html._table(("Version", "Git entry (mode / type / object ID)", "Preview state",
                        "Blob bytes", "Text lines", "Content SHA-256"), rows)


def _line_class(line, index):
    # The canonical unified-diff generator always emits headers first.
    # A source line beginning with --- or +++ is still an added/removed
    # source line if it appears after the two initial headers.
    if index < 2:
        return "diff-header"
    if line.startswith("@@"):
        return "diff-hunk"
    if line.startswith("+"):
        return "diff-added"
    if line.startswith("-"):
        return "diff-removed"
    return "diff-context"


def _diff_lines(lines):
    gate.require(isinstance(lines, list) and len(lines) <= preview.MAX_DIFF_LINES,
                 "bounded source diff required")
    parts = ['<pre class="source-diff" aria-label="Unified source diff"><code>']
    for index, line in enumerate(lines):
        gate.require(isinstance(line, str), "source diff line must be text")
        # No raw markup. Preserve the visible content and indicate
        # absent final line termination separately rather than inventing it.
        ended = line.endswith(("\n", "\r"))
        text = line.rstrip("\r\n") if ended else line
        parts.append('<span class="diff-line ' + _line_class(line, index) + '">' + html._e(text) + "</span>")
        if not ended:
            parts.append('<span class="diff-line diff-header">[No line terminator]</span>')
    parts.append("</code></pre>")
    return "".join(parts)


def _comparison(row):
    state = row["state"]
    gate.require(state in DIFF_STATES, "unexpected source comparison state")
    label = SIDE_LABELS[row["from_side"]] + " → " + SIDE_LABELS[row["to_side"]]
    parts = ["<details><summary>" + html._e(label + " — " + DIFF_STATES[state]) + "</summary>",
             html._pairs((("Before entry", _entry(row["from_entry"])),
                          ("After entry", _entry(row["to_entry"]))))]
    if state == "text_difference":
        parts.append(_diff_lines(row["diff_lines"]))
    elif state == "same_text_different_entry":
        parts.append(html._p("There is no text difference in the available previews, but the exact entries differ. This includes mode-only changes or empty file additions and deletions."))
    elif state == "exact_entry_equal":
        parts.append(html._p("The exact entries match. This does not establish semantic review completion."))
    else:
        parts.append(html._p("No complete text diff is available within the preview rules and resource limits. Inspect through an approved alternative review procedure."))
    parts.append("</details>")
    return "".join(parts)


def _subject(row):
    branch_only = row["review_task_state"] == "branch_review_only"
    selected = row["selected_artifact"]
    parts = ['<details id="selection-' + html._e(row["selection_id"]) + '"><summary>' +
             html._e("PR #" + str(row["dependency_pr"]) + " — " + row["path"]) + "</summary>",
             html._pairs((
                 ("Selection ID", row["selection_id"]),
                 ("Candidate observation", row["candidate_state"]),
                 ("Existing review context", "Branch-level review" if branch_only else "Specific path review"),
                 ("Source task ID", row["source_task_id"]),
                 ("Journal task ID", row["journal_task_id"]),
                 ("Path observation digest", row["path_observation_sha256"]),
                 ("Branch observation digest", row["branch_observation_sha256"]),
                 ("New review task created", False),
                 ("Task closed", False),
             )),
             "<h3>Selected capability references</h3>"]
    if selected is None:
        parts.append(html._p("No exact selected artifact link in the frozen capability matrix. This is not a finding of irrelevance."))
    else:
        parts.append(html._pairs((
            ("Artifact kind", selected["kind"]),
            ("Candidate source state", selected["candidate_source_state"]),
            ("Linked capabilities", html._join(selected["linked_capability_ids"])),
            ("Linked requirements", html._join(selected["linked_master_requirement_ids"])),
        )))
    if branch_only:
        parts.append(html._p("This path is inspected within its original branch review. No special path-review task was created.", "notice"))
    else:
        parts.append("<h3>Original path review reasons</h3>")
        parts.append(html._list(row["review_reasons"]))
    parts.append("<h3>Exact source sides</h3>")
    parts.append(_side_rows(row))
    same = [(item["from_side"], item["to_side"]) for item in row["comparisons"]]
    gate.require(same == list(preview.COMPARISONS), "source comparison roster differs")
    parts.append("<h3>Bounded text comparisons</h3>")
    parts.extend(_comparison(item) for item in row["comparisons"])
    parts.append("</details>")
    return "".join(parts)


def _render(report):
    p = report["payload"]
    title = "Clinical AI Eval — Scoped private source inspection"
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             "<title>" + html._e(title) + "</title><style>" + html.CSS + CSS + "</style></head><body><main>",
             "<h1>" + html._e(title) + "</h1>",
             '<div class="notice"><strong>Private source text.</strong> This view contains explicitly selected source excerpts. It is not safe to publish merely because it was generated by this tool. No review or merge decision is established.</div>',
             '<nav aria-label="Report sections"><a href="#overview">Overview</a><a href="#identity">Evidence identity</a><a href="#selected">Selected paths</a><a href="#limits">Limitations</a></nav>',
             html._section("overview", "Inspection scope"),
             html._pairs((
                 ("Selected proposal references", p["selected_reference_count"]),
                 ("Selected branch-only references", p["selected_branch_only_reference_count"]),
                 ("Selected specific-path references", p["selected_specific_path_reference_count"]),
                 ("Unselected proposal references", p["unselected_reference_count"]),
                 ("All frozen proposal references", p["total_source_path_reference_count"]),
                 ("Unique ordinary blob objects considered", p["unique_regular_blob_objects_considered"]),
                 ("Unique source blob bytes read", p["unique_blob_bytes_read"]),
                 ("Tasks closed", 0), ("Requirements closed", 0),
             )),
             html._p("The same path in two proposals is two distinct selected references. Shared Git blob bytes are read at most once in this inspection. Unselected proposal text is not extracted."),
             "</section>",
             html._section("identity", "Exact source inspection evidence"),
             html._pairs((
                 ("Repository", p["identity"]["repository"]), ("Candidate PR", p["identity"]["pr_number"]),
                 ("Candidate source commit", p["candidate_source_commit"]),
                 ("Tested merge commit", p["identity"]["checkout_sha"]),
                 ("Run ID", p["identity"]["run_id"]), ("Run attempt", p["identity"]["run_attempt"]),
                 ("Inspection SHA-256", report["sha256"]), ("Inspection plan SHA-256", p["inspection_plan_sha256"]),
                 ("Reconciliation SHA-256", p["reconciliation_sha256"]),
                 ("Native provider review SHA-256", p["native_provider_review_sha256"]),
                 ("Review journal SHA-256", p["review_journal_sha256"]),
                 ("Dependency audit SHA-256", p["dependency_audit_sha256"]),
                 ("Source packet SHA-256", p["source_packet_sha256"]),
             )),
             "</section>", html._section("selected", "Explicitly selected proposal paths"), "<ul>"]
    for row in p["previews"]:
        parts.append('<li><a href="#selection-' + html._e(row["selection_id"]) + '">' +
                     html._e("PR #" + str(row["dependency_pr"]) + " — " + row["path"]) + "</a></li>")
    parts.append("</ul>")
    parts.extend(_subject(row) for row in p["previews"])
    parts.extend(["</section>", html._section("limits", "Scope and limitations"),
                  html._list(p["limitations"]), "</section></main></body></html>"])
    result = "".join(parts).encode("utf-8")
    gate.require(len(result) <= MAX_HTML_BYTES, "source inspection HTML exceeds byte limit")
    return result


def capture(*inputs, authorized=False):
    gate.require(authorized is True, "explicit private inspection display authorization required")
    return _render(inspect.capture(*inputs, authorized=True))


def verify(retained, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private inspection display authorization required")
    gate.require(isinstance(retained, bytes) and 0 < len(retained) <= MAX_HTML_BYTES,
                 "bounded inspection HTML required")
    gate.require(hashlib.sha256(retained).hexdigest() == gate._digest(pin), "retained HTML byte digest differs")
    result = capture(*inputs, authorized=True)
    gate.require(result == retained, "source inspection HTML does not reproduce")
    return result


def main(argv=None):
    a = inspect.parser().parse_args(argv)
    try:
        gate.require(a.action in ("capture", "verify"), "freeze selection with the JSON inspection module")
        target = bundle._target(a.output, a.repository, a.events)
        inputs = inspect.cli_inputs(a)
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(bundle._read_regular(a.report, MAX_HTML_BYTES), a.report_sha256,
                         *inputs, authorized=a.confirm_private_custody))
        bundle._write_private(target, result)
        print(hashlib.sha256(result).hexdigest())
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source inspection HTML unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
