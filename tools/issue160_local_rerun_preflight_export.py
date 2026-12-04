"""Private, deterministic navigation of the canonical local batch preflight.

The formatter reproduces the metadata-only preflight from independently
pinned inputs. It does not open native Git objects, verify archive
contents, execute tests, authenticate a reviewer or propose journal notes.
No original reviewer text, reviewer labels or raw reports are exported.
"""
from __future__ import annotations

import argparse
import sys

from . import issue160_ci_pytest_matrix as tested
from . import issue160_integration_gate as gate
from . import issue160_local_rerun_batch as batch
from . import issue160_private_capability_review_html as html
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory

FORMATS = ("html", "responses", "observations", "inspections", "archives")
MAX_HTML_BYTES = 16 * 1024 * 1024


def _response_anchor(row):
    return "response-" + gate._digest(row["response_sha256"])


def _response_html(row):
    parts = ['<details id="' + _response_anchor(row) + '"><summary>' +
             html._e("Response " + str(row["response_ordinal"]) + " — " + row["response_sha256"]) + "</summary>",
             html._pairs((
                 ("Handoff SHA-256", row["handoff_sha256"]),
                 ("Response SHA-256", row["response_sha256"]),
                 ("Supplement SHA-256", row["supplement_sha256"]),
                 ("Inspection SHA-256", row["inspection_sha256"]),
                 ("Receipt SHA-256", row["local_rerun_sha256"]),
                 ("Rerun plan SHA-256", row["rerun_plan_sha256"]),
                 ("Explicit response input SHA-256", row["response_input_sha256"]),
                 ("Canonical item bytes", row["item_canonical_size_bytes"]),
                 ("Selected associations", row["selected_association_count"]),
                 ("Distinct cited associations", row["distinct_cited_association_count"]),
                 ("Uncited selected associations", row["uncited_association_count"]),
                 ("Explicit observation rows", row["observation_count"]),
                 ("Association references in observations", row["observation_association_reference_count"]),
             )),
             "<h3>Selected paths</h3>", html._list(row["selected_paths"]),
             "<h3>Cited paths</h3>", html._list(row["cited_paths"]),
             "<h3>Selected task IDs</h3>", html._list(row["selected_task_ids"]),
             "<h3>Cited task IDs</h3>", html._list(row["cited_task_ids"]),
             "<h3>Selected association IDs</h3>", html._list(row["selected_association_ids"]),
             "<h3>Cited association IDs</h3>", html._list(row["cited_association_ids"]),
             "<h3>Selected but uncited association IDs</h3>", html._list(row["uncited_association_ids"]),
             "<h3>Explicit observation metadata</h3>",
             html._table(("Ordinal", "Task", "Action", "Association IDs",
                          "Previous event", "Additional evidence count", "Task closed"), [
                 (obs["observation_ordinal"], obs["task_id"], obs["action"],
                  directory._join(obs["association_ids"]), obs["responds_to_event_sha256"],
                  obs["additional_evidence_reference_count"], False)
                 for obs in row["observations"]]),
             "</details>"]
    return "".join(parts)


def _html(value):
    p = value["payload"]
    title = "Clinical AI Eval — Local batch metadata preflight"
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
             "<title>" + html._e(title) + "</title><style>" + html.CSS + "</style></head><body><main>",
             "<h1>" + html._e(title) + "</h1>",
             '<div class="notice"><strong>Metadata preflight only.</strong> Original native evidence has not been replayed. No test execution, journal proposal, task closure or clinical qualification is established.</div>',
             '<nav aria-label="Report sections"><a href="#scope">Scope</a><a href="#counts">Denominators</a><a href="#archives">Archives</a><a href="#inspections">Inspections</a><a href="#responses">Responses</a><a href="#limits">Limitations</a></nav>',
             html._section("scope", "Exact retained scope"),
             html._pairs((
                 ("Repository", p["identity"]["repository"]),
                 ("Candidate PR", p["identity"]["pr_number"]),
                 ("Original run", p["identity"]["run_id"]),
                 ("Original attempt", p["identity"]["run_attempt"]),
                 ("Checkout", p["identity"]["checkout_sha"]),
                 ("Candidate tree SHA-256", p["candidate_tree_sha256"]),
                 ("Preflight SHA-256", value["sha256"]),
                 ("Local batch plan SHA-256", p["local_batch_plan_sha256"]),
                 ("Ordinary batch plan SHA-256", p["ordinary_batch_plan_sha256"]),
                 ("Original journal SHA-256", p["journal_sha256"]),
                 ("Original changed-test report SHA-256", p["changed_test_report_sha256"]),
                 ("Original provider review SHA-256", p["native_provider_review_sha256"]),
                 ("Resolution SHA-256", p["resolution_sha256"]),
                 ("Prior event count", p["prior_event_count"]),
                 ("Prior event head", p["prior_head_sha256"]),
             )),
             "</section>", html._section("counts", "Distinct counts and references"),
             html._pairs((
                 ("Responses", p["response_count"]),
                 ("Explicit observation rows", p["observation_count"]),
                 ("Distinct local inspections", p["distinct_local_inspection_count"]),
                 ("Selected association references across responses", p["selected_association_reference_count"]),
                 ("Distinct selected associations", p["distinct_selected_association_count"]),
                 ("Distinct cited associations", p["distinct_cited_association_count"]),
                 ("Distinct selected but never cited", p["distinct_uncited_association_count"]),
                 ("Association references across observation rows", p["observation_association_reference_count"]),
                 ("Distinct selected paths", p["distinct_selected_path_count"]),
                 ("Distinct cited paths", p["distinct_cited_path_count"]),
                 ("Distinct selected tasks", p["distinct_selected_task_count"]),
                 ("Distinct cited tasks", p["distinct_cited_task_count"]),
                 ("Prospective event count if native replay succeeds",
                  p["prospective_event_count_if_native_replay_succeeds"]),
                 ("Tasks closed", 0), ("Requirements closed", 0),
             )),
             html._p("Do not treat selected associations, response rows, or repeated inspection references as independently executed tests."),
             "</section>", html._section("archives", "Supplied archive bytes"),
             html._p("Missing archive bytes remain unavailable. A supplied archive digest is not a verified archive or a reproduced test execution."),
             html._table(("Python", "Supplied", "Bytes", "Archive SHA-256", "Retained receipt SHA-256",
                          "Retained receipt state", "Contents verified"), [
                 (row["python_version"], row["archive_supplied"], row["archive_size_bytes"], row["archive_sha256"],
                  row["retained_receipt_sha256"], row["retained_receipt_state"], False)
                 for row in p["archive_rows"]]),
             "</section>", html._section("inspections", "Distinct local inspection commitments"),
             html._table(("Inspection SHA-256", "Receipt SHA-256", "Plan SHA-256", "Response ordinals",
                          "Python", "Reported state", "Reported exit code", "Native source replayed"), [
                 (row["inspection_sha256"], row["local_rerun_sha256"], row["rerun_plan_sha256"],
                  directory._join(row["response_ordinals"]), row["local_python_version"],
                  row["execution_state_reported"], row["process_exit_code_reported"], False)
                 for row in p["inspection_rows"]]),
             "</section>", html._section("responses", "Explicit response order"), "<ul>"]
    for row in p["ordered_response_rows"]:
        parts.append('<li><a href="#' + _response_anchor(row) + '">' +
                     html._e("Response " + str(row["response_ordinal"]) + " — " + row["response_sha256"]) + "</a></li>")
    parts.append("</ul>")
    parts.extend(_response_html(row) for row in p["ordered_response_rows"])
    parts.extend(("</section>", html._section("limits", "Scope and limitations"),
                  html._list(p["limitations"]), "</section></main></body></html>"))
    raw = "".join(parts).encode("utf-8")
    gate.require(0 < len(raw) <= MAX_HTML_BYTES, "local batch preflight HTML exceeds byte limit")
    return raw


def _responses(p):
    rows = []
    for row in p["ordered_response_rows"]:
        rows.append((row["response_ordinal"], *(row[key] for key in batch.PIN_FIELDS),
                     row["selected_association_count"], row["distinct_cited_association_count"],
                     row["uncited_association_count"], row["observation_count"],
                     row["observation_association_reference_count"],
                     directory._join(row["selected_association_ids"]),
                     directory._join(row["cited_association_ids"]), directory._join(row["uncited_association_ids"]),
                     directory._join(row["selected_paths"]), directory._join(row["cited_paths"]),
                     directory._join(row["selected_task_ids"]), directory._join(row["cited_task_ids"]),
                     row["item_canonical_size_bytes"], False))
    batch.same(len(rows), p["response_count"], "preflight response export denominator differs")
    return directory._csv(("response_ordinal", *batch.PIN_FIELDS, "selected_association_count",
                           "distinct_cited_association_count", "uncited_association_count", "observation_count",
                           "observation_association_reference_count", "selected_association_ids",
                           "cited_association_ids", "uncited_association_ids", "selected_paths", "cited_paths",
                           "selected_task_ids", "cited_task_ids", "item_canonical_size_bytes", "task_closed"), rows)


def _observations(p):
    rows = []
    for row in p["ordered_response_rows"]:
        for obs in row["observations"]:
            rows.append((row["response_ordinal"], row["response_sha256"], obs["observation_ordinal"],
                         obs["task_id"], obs["action"], directory._join(obs["association_ids"]),
                         obs["association_reference_count"], obs["responds_to_event_sha256"],
                         obs["additional_evidence_reference_count"], False))
    batch.same(len(rows), p["observation_count"], "preflight observation export denominator differs")
    return directory._csv(("response_ordinal", "response_sha256", "observation_ordinal", "task_id", "action",
                           "association_ids", "association_reference_count", "responds_to_event_sha256",
                           "additional_evidence_reference_count", "task_closed"), rows)


def _inspections(p):
    rows = [(row["inspection_sha256"], row["local_rerun_sha256"], row["rerun_plan_sha256"],
             directory._join(row["response_ordinals"]), row["response_reference_count"],
             row["distinct_selected_association_count"], row["distinct_cited_association_count"],
             row["local_python_version"], row["execution_state_reported"], row["process_exit_code_reported"],
             False, False) for row in p["inspection_rows"]]
    batch.same(len(rows), p["distinct_local_inspection_count"], "preflight inspection export denominator differs")
    return directory._csv(("inspection_sha256", "local_rerun_sha256", "rerun_plan_sha256", "response_ordinals",
                           "response_reference_count", "distinct_selected_association_count",
                           "distinct_cited_association_count", "local_python_version", "execution_state_reported",
                           "process_exit_code_reported", "native_source_commitments_replayed",
                           "test_execution_reproduced"), rows)


def _archives(p):
    rows = [(row["python_version"], row["archive_supplied"], row["archive_size_bytes"], row["archive_sha256"],
             row["retained_receipt_sha256"], row["retained_receipt_state"], False, False)
            for row in p["archive_rows"]]
    batch.same([row[0] for row in rows], list(tested.VERSIONS), "preflight archive export roster differs")
    return directory._csv(("python_version", "archive_supplied", "archive_size_bytes", "archive_sha256",
                           "retained_receipt_sha256", "retained_receipt_state", "archive_contents_verified",
                           "test_execution_reproduced"), rows)


def render(format, value, pin, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private batch preflight export authorization required")
    gate.require(format in FORMATS, "unsupported local batch preflight export format")
    verified = batch.verify_preflight(value, pin, *inputs, authorized=True, **kwargs)
    if format == "html":
        return _html(verified)
    return {"responses": _responses, "observations": _observations,
            "inspections": _inspections, "archives": _archives}[format](verified["payload"])


def verify(retained, byte_pin, format, *inputs, authorized=False, **kwargs):
    gate.require(authorized is True, "explicit private batch preflight export authorization required")
    gate.require(format in FORMATS, "unsupported local batch preflight export format")
    limit = MAX_HTML_BYTES if format == "html" else directory.MAX_CSV_BYTES
    gate.require(isinstance(retained, bytes) and 0 < len(retained) <= limit,
                 "bounded batch preflight export required")
    gate.require(bundle._sha(retained) == gate._digest(byte_pin), "batch preflight export byte pin differs")
    result = render(format, *inputs, authorized=True, **kwargs)
    gate.require(result == retained, "batch preflight export bytes do not reproduce")
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("render", "verify"):
        command = sub.add_parser(action)
        for key in ("journal", "journal-sha256", "changed-test-report", "changed-test-report-sha256",
                    "archives", "preflight", "preflight-sha256", "output"):
            command.add_argument("--" + key, required=True)
        for key in ("batch-plan", "batch-plan-sha256", "responses", "batch-directory",
                    "batch-manifest-sha256", "resolutions", "resolutions-sha256"):
            command.add_argument("--" + key)
        command.add_argument("--format", choices=FORMATS, required=True)
        command.add_argument("--confirm-private-custody", action="store_true", required=True)
        if action == "verify":
            command.add_argument("--export", required=True)
            command.add_argument("--export-sha256", required=True)
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        mode, roots = batch._input_mode(a)
        target = bundle._target(a.output, a.archives, *roots)
        common = (gate.read_json(a.journal), a.journal_sha256,
                  gate.read_json(a.changed_test_report), a.changed_test_report_sha256)
        plan, plan_pin, items = batch._load_batch(a, mode, common)
        inputs = (gate.read_json(a.preflight), a.preflight_sha256, plan, plan_pin,
                  *common, items, tested._read_archives(a.archives))
        kwargs = dict(resolutions=gate.read_json(a.resolutions) if a.resolutions else None,
                      resolutions_pin=a.resolutions_sha256, authorized=a.confirm_private_custody)
        limit = MAX_HTML_BYTES if a.format == "html" else directory.MAX_CSV_BYTES
        raw = (render(a.format, *inputs, **kwargs) if a.action == "render" else
               verify(bundle._read_regular(a.export, limit), a.export_sha256, a.format, *inputs, **kwargs))
        bundle._write_private(target, raw)
        print(bundle._sha(raw))
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Private local batch preflight export unavailable; no review conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
