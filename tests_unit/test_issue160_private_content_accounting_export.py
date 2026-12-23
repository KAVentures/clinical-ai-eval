"""Private accounting exports preserve exact path and journal denominators."""
import csv
import hashlib
import io

import pytest

from tools import issue160_native_content_accounting_view as accounting
from tools import issue160_private_content_accounting_export as export
from tools import issue160_private_review_directory as directory
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_content_accounting_view import capture, explicit_spec, paths
from tests_unit.test_issue160_native_source_reconciliation_view import mismatched, overlapping
from tests_unit.test_issue160_private_capability_review_html import Page
from tests_unit.test_issue160_private_review_notes import native, capture_args, cli_files, event_chain, note


def parse(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def render(native, events, fmt, **kwargs):
    return export.capture(fmt, *capture_args(native, events), authorized=True, **kwargs)


def test_html_has_every_accounting_path_and_unique_review_task(overlapping):
    value = capture(overlapping)
    p = value["payload"]
    raw = render(overlapping, [], "html")
    page = Page(raw)
    for pin in (value["sha256"], p["content_plan_sha256"], p["content_check_sha256"],
                p["dependency_audit_sha256"], p["candidate_tree_sha256"], p["review_journal_sha256"]):
        assert pin in page.text
    assert len([ident for ident in page.ids if ident.startswith("path-")]) == p["accounted_navigation_path_count"]
    assert len([ident for ident in page.ids if ident.startswith("task-")]) == p["linked_distinct_journal_task_count"]
    for row in p["navigation_paths"]:
        assert export._anchor(row["path"]) in page.ids
        assert row["path"] in page.text
        for ident in row["review_context_task_ids"]:
            assert "#" + export._task_anchor(ident) in page.links
    assert len(page.ids) == len(set(page.ids))
    assert all(link[1:] in page.ids for link in page.links)
    assert "Explicit source resolution required" in page.text
    assert "Provisional file/directory conflict endpoints" in page.text
    assert "All review tasks remain open." in page.text
    assert git(overlapping[0][0], "status", "--porcelain") == ""


def test_html_resolved_tree_still_does_not_establish_approval(overlapping):
    plan = overlapping[2]
    selected = next(row["task_id"] for row in plan["payload"]["tasks"]
                    if row["kind"] == "dependency_path" and row["subject"]["path"] == "caeval/old.py")
    event = note(plan, selected)
    args, _, _, resolution = explicit_spec(overlapping, [event], basis={"caeval/old.py": event["sha256"]})
    page = Page(export.capture("html", *args, resolutions=resolution,
                                resolutions_pin=resolution["sha256"], authorized=True))
    assert "active_note_on_linked_task" in page.text
    assert event["sha256"] in page.text
    assert "A retained digest match is not a review decision." in page.text
    assert "Explicit specification matches candidate" in page.text
    assert "All review tasks remain open." in page.text
    assert event["payload"]["note"] not in page.text
    assert event["payload"]["reviewer_label"] not in page.text


def test_html_is_static_and_escapes_all_dynamic_values(native):
    value = capture(native)
    needle = '<img src="https://invalid.example" onerror="alert(1)"> & <script>bad</script>'
    value["payload"]["observed_blockers"][0]["label"] = needle
    raw = export._html(value)
    page = Page(raw)
    assert needle in page.text
    assert b"&lt;img" in raw
    assert not any(tag in ("script", "iframe", "form", "object", "embed", "img", "link")
                   for tag, _ in page.tags)
    assert all(not any(key.startswith("on") or key in ("src", "srcdoc", "action") for key in attrs)
               for _, attrs in page.tags)
    policy = next(attrs for tag, attrs in page.tags if tag == "meta" and
                  attrs.get("http-equiv") == "Content-Security-Policy")
    assert "default-src 'none'" in policy["content"]
    assert "form-action 'none'" in policy["content"]


def test_paths_csv_keeps_complete_navigation_denominator(overlapping):
    value = capture(overlapping)
    p = value["payload"]
    rows = parse(export._render(value, "paths"))
    by_path = paths(value)
    assert len(rows) == p["accounted_navigation_path_count"]
    assert set(row["path"] for row in rows) == set(by_path)
    assert sum(int(row["proposal_reference_count"]) for row in rows) == p["proposal_reference_count"]
    assert sum(row["remaining_resolution"] == "yes" for row in rows) == p["remaining_required_resolution_count"]
    for row in rows:
        native = by_path[row["path"]]
        diff = native["candidate_difference"]
        assert row["accounting_state"] == native["accounting_state"]
        assert row["difference_state"] == directory._csv_cell(None if diff is None else diff["state"])
        assert row["independent_native_review_task_id"] == native["independent_native_review_task_id"]
        assert row["task_closed"] == "no"


def test_repeated_proposal_references_are_not_collapsed(overlapping):
    value = capture(overlapping)
    p = value["payload"]
    rows = parse(export._render(value, "proposal-references"))
    assert len(rows) == p["proposal_reference_count"]
    expected = {(item["path"], str(ref["dependency_pr"])): ref
                for item in p["navigation_paths"] for ref in item["proposal_references"]}
    assert {(row["path"], row["dependency_pr"]) for row in rows} == set(expected)
    for row in rows:
        ref = expected[(row["path"], row["dependency_pr"])]
        assert row["candidate_state"] == ref["candidate_state"]
        assert row["journal_task_id"] == ref["journal_task_id"]
        for name, field in (("fork", "fork_entry"), ("proposed", "proposed_entry"),
                            ("main", "main_entry"), ("candidate", "candidate_entry")):
            item = ref[field] or {}
            for suffix, key in (("mode", "mode"), ("type", "type"), ("git_oid", "oid")):
                assert row[name + "_" + suffix] == directory._csv_cell(item.get(key))
    repeated = [row for row in rows if row["path"] == "caeval/old.py"]
    assert [row["dependency_pr"] for row in repeated] == ["1", "3"]
    assert len({row["journal_task_id"] for row in repeated}) == 2


def test_task_links_are_normalized_and_refer_to_unique_task_table(overlapping):
    value = capture(overlapping)
    p = value["payload"]
    links = parse(export._render(value, "task-links"))
    tasks = parse(export._render(value, "tasks"))
    by_path = paths(value)
    assert len(tasks) == p["linked_distinct_journal_task_count"]
    assert len({row["journal_task_id"] for row in tasks}) == len(tasks)
    expected = {(row["path"], ident) for row in p["navigation_paths"] for ident in row["review_context_task_ids"]}
    assert len(links) == len(expected)
    assert {(row["path"], row["journal_task_id"]) for row in links} == expected
    assert {row["journal_task_id"] for row in links} == {row["journal_task_id"] for row in tasks}
    for row in links:
        path = by_path[row["path"]]
        ident = row["journal_task_id"]
        assert row["direct_source_task"] == directory._csv_cell(ident in path["direct_source_journal_task_ids"])
        assert row["prefix_related_task"] == directory._csv_cell(ident in path["prefix_related_journal_task_ids"])
        assert row["independent_native_review_task"] == directory._csv_cell(ident == path["independent_native_review_task_id"])
    assert all(row["task_closed"] == "no" for row in tasks)


def test_resolution_basis_table_includes_every_explicit_specification(overlapping):
    args, _, _, resolved = explicit_spec(overlapping)
    value = accounting.capture(*args, resolutions=resolved, resolutions_pin=resolved["sha256"], authorized=True)
    rows = parse(export._render(value, "resolution-bases"))
    assert len(rows) == len(resolved["payload"]["rows"])
    expected = {row["path"]: row for row in resolved["payload"]["rows"]}
    assert {row["path"] for row in rows} == set(expected)
    for row in rows:
        item = expected[row["path"]]
        assert row["basis_sha256"] == item["basis_sha256"]
        assert row["selected_git_oid"] == directory._csv_cell((item["expected"] or {}).get("oid"))
        assert row["retained_note_state"] == "not_a_retained_note_commitment"
        assert row["basis_approval_established"] == "no"
    assert parse(export._render(capture(overlapping), "resolution-bases")) == []


@pytest.mark.parametrize("fmt", export.FORMATS)
def test_exact_reproduction_and_note_privacy(native, fmt):
    events = event_chain(native[2])
    raw = render(native, events, fmt)
    assert raw == render(native, events, fmt)
    assert export.verify(raw, hashlib.sha256(raw).hexdigest(), fmt,
                         *capture_args(native, events), authorized=True) == raw
    for event in events:
        assert event["payload"]["note"].encode() not in raw
        assert event["payload"]["reviewer_label"].encode() not in raw


def test_formula_guard_on_exported_path(native):
    value = capture(native)
    value["payload"]["navigation_paths"][0]["path"] = "\u200b=HYPERLINK(\"https://invalid.example\")"
    assert parse(export._render(value, "paths"))[0]["path"].startswith("'\u200b=")


def test_bad_format_and_digest_refused_before_replay(native, monkeypatch):
    raw = render(native, [], "paths")
    monkeypatch.setattr(accounting, "capture", lambda *a, **k: pytest.fail("unapproved replay"))
    args = capture_args(native, [])
    with pytest.raises(ValueError, match="unsupported"):
        export.capture("invented", *args, authorized=True)
    with pytest.raises(ValueError, match="authorization"):
        export.capture("paths", *args)
    with pytest.raises(ValueError, match="byte digest"):
        export.verify(raw, "f"*64, "paths", *args, authorized=True)


def test_resealed_changed_display_does_not_reproduce(native):
    raw = render(native, [], "html").replace(b"All review tasks remain open.", b"All tasks approved.")
    with pytest.raises(ValueError, match="does not reproduce"):
        export.verify(raw, hashlib.sha256(raw).hexdigest(), "html", *capture_args(native, []), authorized=True)


def test_html_size_limit(native, monkeypatch):
    monkeypatch.setattr(export, "MAX_HTML_BYTES", 1)
    with pytest.raises(ValueError, match="byte limit"):
        render(native, [], "html")


def test_cli_native_export_replay(native, tmp_path, capsys):
    flags, old = cli_files(native, tmp_path, [])
    out = tmp_path / "accounting.csv"
    flags += ["--format", "paths"]
    assert export.main(["capture", *flags, "--output", str(out)]) == 0
    raw = out.read_bytes()
    pin = hashlib.sha256(raw).hexdigest()
    assert capsys.readouterr().out.strip() == pin
    assert raw == render(native, [], "paths")
    checked = tmp_path / "checked.csv"
    assert export.main(["verify", *flags, "--report", str(out), "--report-sha256", pin,
                        "--output", str(checked)]) == 0
    assert checked.read_bytes() == raw
    assert export.main(["capture", *flags, "--output", str(out)]) == 2
    assert export.main(["capture", *flags, "--output", str(old / "forbidden.csv")]) == 2
