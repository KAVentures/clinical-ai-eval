"""Render the complete native dependency reconciliation for local human review.

Uses the canonical reconciliation adapter. All dynamic strings are escaped,
no scripts or external resources are included, and private note bodies and
reviewer labels are excluded. This is navigation, not a merge decision.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_native_source_reconciliation_view as view
from . import issue160_private_capability_review_html as html
from . import issue160_private_combined_replay as bundle

MAX_HTML_BYTES = 16 * 1024 * 1024
STATE_LABELS = {
    "matches_proposal": "Exact proposal entry observed",
    "matches_fork_base": "Matches fork rather than proposal",
    "different_from_both": "Differs from fork and proposal",
}
NOTE_LABELS = {
    "no_notes": "No notes",
    "notes_recorded": "Active notes recorded",
    "all_notes_withdrawn": "All prior notes withdrawn",
}
NAVIGATION = (
    ("overview", "Overview"), ("identity", "Evidence identity"),
    ("branches", "Dependency proposals"), ("components", "Overlap navigation"),
    ("other-tasks", "Other review tasks"), ("limits", "Limitations"),
)


def _entry(entry):
    if entry is None:
        return "Absent"
    # Exact entries include the mode and object ID. Avoid converting
    # source text, reading blobs or inferring semantic equivalence.
    return " / ".join(str(entry[key]) for key in ("mode", "type", "oid"))


def _counts(rows):
    return html._table(("Exact Git observation", "Path references"),
                       [(STATE_LABELS[state], rows[state]) for state in audit.STATES])


def _notes(row):
    return (html._pairs((
        ("Journal task ID", row["task_id"]),
        ("Proposed reviewer role", row["role_proposed"]),
        ("Manual note state", NOTE_LABELS[row["manual_note_state"]]),
        ("Retained note events", row["note_count"]),
        ("Active notes", row["active_note_count"]),
        ("Active observations", row["active_observation_count"]),
        ("Active follow-up requests", row["active_followup_count"]),
        ("Active disagreements", row["active_disagreement_count"]),
        ("Task closed", False),
    )) + "<h4>Active note commitments</h4>" +
        html._list(row["active_note_sha256"], "No active notes.") +
        "<h4>Withdrawn note commitments</h4>" +
        html._list(row["withdrawn_note_sha256"], "No withdrawn notes.") +
        html._p("Note commitments do not authenticate reviewers or establish independent review completion.", "muted"))


def _identity(p, pin):
    i = p["identity"]
    return (html._section("identity", "Exact evidence identity") + html._pairs((
        ("Repository", i["repository"]), ("Repository ID", i["repository_id"]),
        ("Candidate PR", i["pr_number"]), ("Reviewed main commit", p["reviewed_main_commit"]),
        ("Candidate source commit", p["candidate_source_commit"]),
        ("Tested merge commit", i["checkout_sha"]), ("Run ID", i["run_id"]),
        ("Run attempt", i["run_attempt"]),
        ("Native provider review SHA-256", p["native_provider_review_sha256"]),
        ("Combined observation SHA-256", p["combined_observation_sha256"]),
        ("Provider observation SHA-256", p["provider_observation_sha256"]),
        ("Dependency audit SHA-256", p["dependency_audit_sha256"]),
        ("Source packet SHA-256", p["source_packet_sha256"]),
        ("Capability matrix SHA-256", p["matrix_sha256"]),
        ("Manual review journal SHA-256", p["review_journal_sha256"]),
        ("Review plan SHA-256", p["review_plan_sha256"]),
        ("Reconciliation SHA-256", pin),
    )) + "</section>")


def _overview(p):
    return (html._section("overview", "Complete dependency review inventory") + html._pairs((
        ("Frozen dependency proposals", p["branch_count"]),
        ("Changed path references across proposals", p["source_path_reference_count"]),
        ("Unique changed paths", p["unique_changed_path_count"]),
        ("Exact selected artifact references", p["selected_path_reference_count"]),
        ("Other changed path references", p["other_path_reference_count"]),
        ("Paths with specific review task", p["specific_path_task_count"]),
        ("Paths reviewed within branch task only", p["branch_only_path_count"]),
        ("Source review tasks", p["source_review_task_count"]),
        ("Other review tasks", p["other_review_task_count"]),
        ("Retained manual note events", p["journal_event_count"]),
        ("Tasks with active notes", p["tasks_with_active_notes"]),
        ("Tasks with active disagreement", p["tasks_with_active_disagreement"]),
        ("Tasks closed", 0), ("Requirements closed", 0),
    )) + "<h3>Candidate source observation counts</h3>" + _counts(p["candidate_path_reference_state_counts"]) +
        html._p("Path references count each proposal separately. The same path may occur in multiple proposals. Matching bytes, absent paths and note counts are not functionality or readiness scores.") +
        "<h3>Reported blockers</h3>" +
        html._table(("Observation origin", "Reported blocker"), [(row["origin"], row["label"])
                                                                   for row in p["observed_blockers"]]) +
        "<h3>Unclassified open PRs in retained provider observation</h3>" +
        html._list(p["unclassified_open_pr_numbers"]) + "</section>")


def _path_anchor(number, path):
    return "path-" + gate.digest({"dependency_pr": number, "path": path})


def _path(number, row):
    specific = row["specific_path_task"]
    selected = row["selected_artifact"]
    anchor = _path_anchor(number, row["path"])
    parts = ['<details id="' + anchor + '"><summary>' + html._e(
        row["path"] + " — " + STATE_LABELS[row["candidate_state"]]) + "</summary>",
        html._pairs((
            ("Change kind", row["change_kind"]),
            ("Reviewed main state", STATE_LABELS[row["reviewed_main_state"]]),
            ("Candidate state", STATE_LABELS[row["candidate_state"]]),
            ("Specific path review task", specific is not None),
        )),
        html._table(("Exact source version", "Git entry (mode / type / object ID)"), [
            ("Fork", _entry(row["fork_entry"])), ("Proposed", _entry(row["proposed_entry"])),
            ("Reviewed main", _entry(row["reviewed_main_entry"])),
            ("Candidate", _entry(row["candidate_entry"])),
        ]),
        "<h4>Exact capability mapping</h4>"]
    if selected is None:
        parts.append(html._p("This changed path is not a selected artifact in the frozen capability matrix. This is not a finding of irrelevance."))
    else:
        parts.append(html._pairs((
            ("Selected artifact kind", selected["kind"]),
            ("Candidate source state", selected["candidate_source_state"]),
            ("Source disposition", selected["source_disposition"]),
            ("Linked capabilities", html._join(selected["linked_capability_ids"])),
            ("Linked requirements", html._join(selected["linked_master_requirement_ids"])),
        )))
    if specific is None:
        parts.append(html._p("No separate path task was generated. The branch task and independent semantic review remain open.", "notice"))
    else:
        parts.append("<h4>Specific path review</h4>")
        parts.append(html._pairs((
            ("Source task ID", specific["source_task_id"]),
            ("Overlap navigation component", specific["navigation_component_id"]),
        )))
        parts.append(html._list(specific["review_reasons"]))
        parts.append(_notes(specific["note_summary"]))
    parts.append("</details>")
    return "".join(parts)


def _branches(p):
    parts = [html._section("branches", "Every frozen dependency proposal"),
             html._p("Each proposal is preserved even if its exact changed entries are already observed in the candidate. A matching entry does not authorize closing the original PR."),
             html._table(("PR", "Changed paths", "Matching", "Fork state", "Different", "Specific tasks", "Active branch disagreements"),
                         [(row["dependency_pr"], row["changed_path_count"],
                           row["candidate_path_state_counts"]["matches_proposal"],
                           row["candidate_path_state_counts"]["matches_fork_base"],
                           row["candidate_path_state_counts"]["different_from_both"],
                           row["specific_path_task_count"], row["branch_note_summary"]["active_disagreement_count"])
                          for row in p["branches"]])]
    for row in p["branches"]:
        number = row["dependency_pr"]
        parts.append('<details id="branch-' + str(number) + '"><summary>' +
                     html._e("PR #" + str(number) + " — " + row["title"]) + "</summary>")
        parts.append(html._pairs((
            ("Frozen draft", row["frozen_draft"]), ("Frozen base ref", row["frozen_base_ref"]),
            ("Frozen base commit", row["frozen_base_commit"]), ("Fork commit", row["fork_commit"]),
            ("Frozen head commit", row["frozen_head_commit"]),
            ("Head is ancestor of reviewed main", row["head_is_ancestor_of_reviewed_main"]),
            ("Head is ancestor of candidate", row["head_is_ancestor_of_candidate"]),
            ("Observed provider head", row["observed_provider_head"]),
            ("Observed provider state", row["observed_provider_state"]),
            ("Observed provider merged", row["observed_provider_merged"]),
            ("Exact provider metadata observed", row["provider_exact_metadata_observed"]),
            ("Empty proposal", row["empty_proposal"]),
            ("All proposal paths match candidate", row["all_proposed_paths_match_candidate"]),
            ("All proposal paths match reviewed main", row["all_proposed_paths_match_reviewed_main"]),
            ("Changed paths", row["changed_path_count"]),
            ("Selected path references", row["selected_path_count"]),
            ("Other path references", row["other_path_count"]),
            ("Specific path review tasks", row["specific_path_task_count"]),
            ("Branch-only review paths", row["branch_only_path_count"]),
        )))
        parts.append("<h3>Retained provider metadata blockers</h3>")
        parts.append(html._list(row["provider_metadata_blockers"]))
        parts.append("<h3>Branch review</h3>")
        parts.append(_notes(row["branch_note_summary"]))
        parts.append("<h3>Every changed path</h3>")
        if row["paths"]:
            parts.extend(_path(number, path) for path in row["paths"])
        else:
            parts.append(html._p("The frozen proposal contains no changed paths. Its branch review remains open."))
        parts.append("</details>")
    parts.append("</section>")
    return "".join(parts)


def _components(p):
    task_links = {}
    for branch in p["branches"]:
        for path in branch["paths"]:
            task = path["specific_path_task"]
            if task is not None:
                task_links[task["source_task_id"]] = (branch["dependency_pr"], path["path"])
    parts = [html._section("components", "Shared and overlapping proposal navigation"),
             html._p("These components group exact path and file/directory proposal overlaps. They do not establish merge conflicts or semantic equivalence.")]
    if not p["navigation_components"]:
        parts.append(html._p("No specific path navigation components were observed. Branch review remains required."))
    for row in p["navigation_components"]:
        parts.append("<details><summary>" + html._e(str(row["task_count"]) + " source tasks — PRs " +
                                                   html._join(row["dependency_prs"])) + "</summary>")
        parts.append(html._pairs((
            ("Component ID", row["component_id"]),
            ("Shared proposal path present", row["contains_shared_path"]),
            ("File/directory proposal overlap present", row["contains_prefix_overlap"]),
            ("Merge conflict established", False),
        )))
        parts.append("<ul>")
        for ident in row["task_ids"]:
            number, path = task_links[ident]
            parts.append('<li><a href="#' + _path_anchor(number, path) + '">' +
                         html._e("PR #" + str(number) + " — " + path) + "</a></li>")
        parts.append("</ul></details>")
    parts.append("<h3>Unique changed path index</h3>")
    parts.append(html._table(("Path", "Proposing dependency PRs"),
                             [(row["path"], html._join(row["dependency_prs"])) for row in p["unique_changed_paths"]]))
    parts.append("</section>")
    return "".join(parts)


def _other(p):
    parts = [html._section("other-tasks", "Other independent review obligations")]
    for row in p["other_review_tasks"]:
        parts.append("<details><summary>" + html._e(row["kind"]) + "</summary>")
        parts.append(html._pairs(sorted(row["subject"].items())))
        parts.append(_notes(row["note_summary"]))
        parts.append("</details>")
    parts.append("</section>")
    return "".join(parts)


def _render(report):
    """Format an internally derived report; the public entry point replays inputs."""
    p = report["payload"]
    title = "Clinical AI Eval — Dependency reconciliation review"
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             "<title>" + html._e(title) + "</title><style>" + html.CSS + "</style></head><body><main>",
             "<h1>" + html._e(title) + "</h1>",
             '<div class="notice"><strong>Private advisory review only.</strong> Exact source observations and notes do not establish semantic equivalence, clinical safety, merge authority or permission to supersede a dependency. All review tasks remain open.</div>',
             '<nav aria-label="Report sections">']
    parts.extend('<a href="#' + key + '">' + html._e(label) + "</a>" for key, label in NAVIGATION)
    parts.extend(["</nav>", _overview(p), _identity(p, report["sha256"]), _branches(p), _components(p),
                  _other(p), html._section("limits", "Scope and limitations"), html._list(p["limitations"]),
                  "</section></main></body></html>"])
    result = "".join(parts).encode("utf-8")
    gate.require(len(result) <= MAX_HTML_BYTES, "source reconciliation HTML exceeds byte limit")
    return result


def capture(*inputs, authorized=False):
    gate.require(authorized is True, "explicit private reconciliation display authorization required")
    return _render(view.capture(*inputs, authorized=True))


def verify(retained, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private reconciliation display authorization required")
    gate.require(isinstance(retained, bytes) and 0 < len(retained) <= MAX_HTML_BYTES,
                 "bounded reconciliation HTML required")
    gate.require(hashlib.sha256(retained).hexdigest() == gate._digest(pin), "retained HTML byte digest differs")
    result = capture(*inputs, authorized=True)
    gate.require(result == retained, "source reconciliation HTML does not reproduce")
    return result


def main(argv=None):
    a = view.parser().parse_args(argv)
    try:
        target = bundle._target(a.output, a.repository, a.events)
        inputs = view.cli_inputs(a)
        result = (capture(*inputs, authorized=a.confirm_private_custody) if a.action == "capture" else
                  verify(bundle._read_regular(a.report, MAX_HTML_BYTES), a.report_sha256,
                         *inputs, authorized=a.confirm_private_custody))
        bundle._write_private(target, result)
        print(hashlib.sha256(result).hexdigest())
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private source reconciliation HTML unavailable; no supersession conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
