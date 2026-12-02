"""Offline source reconciliation review uses exact native evidence."""
import copy
import hashlib

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_native_source_reconciliation_view as view
from tools import issue160_private_source_reconciliation_html as html
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_private_capability_review_html import Page
from tests_unit.test_issue160_private_review_notes import native, event_chain, capture_args, cli_files, note, task
from tests_unit.test_issue160_native_source_reconciliation_view import mismatched, overlapping


def capture(native, events):
    return html.capture(*capture_args(native, events), authorized=True)


def test_every_dependency_and_path_visible_with_exact_identity(native):
    value = view.capture(*capture_args(native, []), authorized=True)
    raw = capture(native, [])
    page = Page(raw)
    p = value["payload"]
    assert value["sha256"] in page.text
    for field in ("native_provider_review_sha256", "dependency_audit_sha256", "matrix_sha256",
                  "source_packet_sha256", "review_journal_sha256", "candidate_source_commit",
                  "reviewed_main_commit", "combined_observation_sha256", "provider_observation_sha256"):
        assert p[field] in page.text
    assert len([ident for ident in page.ids if ident.startswith("branch-")]) == p["branch_count"]
    assert len([ident for ident in page.ids if ident.startswith("path-")]) == p["source_path_reference_count"]
    assert len(page.ids) == len(set(page.ids))
    for branch in p["branches"]:
        assert "branch-" + str(branch["dependency_pr"]) in page.ids
        assert branch["title"] in page.text
        assert branch["frozen_head_commit"] in page.text
        assert branch["branch_note_summary"]["task_id"] in page.text
        for path in branch["paths"]:
            assert html._path_anchor(branch["dependency_pr"], path["path"]) in page.ids
            assert path["path"] in page.text
            for field in ("fork_entry", "proposed_entry", "reviewed_main_entry", "candidate_entry"):
                if path[field] is not None:
                    assert path[field]["oid"] in page.text
            selected = path["selected_artifact"]
            if selected is not None:
                for ident in selected["linked_master_requirement_ids"] + selected["linked_capability_ids"]:
                    assert ident in page.text
    assert "All review tasks remain open." in page.text
    assert "No separate path task was generated" in page.text
    assert "unclassified_open_pr:999" in page.text
    assert "999" in page.text
    assert git(native[0][0], "status", "--porcelain") == ""


def test_private_notes_do_not_expose_text_or_labels(native):
    events = event_chain(native[2])
    raw = capture(native, events)
    p = Page(raw)
    for event in events:
        assert event["payload"]["note"] not in p.text
        assert event["payload"]["reviewer_label"] not in p.text
    assert events[0]["sha256"] in p.text
    assert events[1]["sha256"] in p.text
    assert events[2]["sha256"] in p.text
    assert "Active disagreements" in p.text
    assert "Withdrawn note commitments" in p.text
    assert "Active follow-up requests" in p.text
    assert "Active notes recorded" in p.text


def test_mismatched_paths_have_specific_note_and_component_navigation(mismatched):
    ident = task(mismatched[2], "dependency_path")
    event = note(mismatched[2], ident, action="followup_requested", text="private source followup")
    value = view.capture(*capture_args(mismatched, [event]), authorized=True)
    page = Page(capture(mismatched, [event]))
    p = value["payload"]
    assert p["specific_path_task_count"] > 0
    assert ident in page.text
    assert event["sha256"] in page.text
    assert "private source followup" not in page.text
    for branch in p["branches"]:
        for row in branch["paths"]:
            specific = row["specific_path_task"]
            if specific is None:
                continue
            assert specific["navigation_component_id"] in page.text
            assert specific["source_task_id"] in page.text
            assert "#" + html._path_anchor(branch["dependency_pr"], row["path"]) in page.links
            for reason in specific["review_reasons"]:
                assert reason in page.text
    assert "not establish merge conflicts" in page.text


def test_static_page_has_no_external_resources_and_valid_internal_links(native):
    p = Page(capture(native, []))
    assert set(p.links) == {"#" + key for key, _ in html.NAVIGATION}
    assert all(link[1:] in p.ids for link in p.links)
    assert not any(tag in ("script", "iframe", "form", "object", "embed", "img", "link")
                   for tag, _ in p.tags)
    assert all(not any(key.startswith("on") or key in ("src", "srcdoc", "action") for key in attrs)
               for _, attrs in p.tags)
    policy = next(attrs for tag, attrs in p.tags if tag == "meta" and
                  attrs.get("http-equiv") == "Content-Security-Policy")
    assert "default-src 'none'" in policy["content"]
    assert "form-action 'none'" in policy["content"]
    assert all(attrs.get("scope") == "col" for tag, attrs in p.tags if tag == "th")


def test_dynamic_content_is_escaped_in_internal_formatter(native):
    value = view.capture(*capture_args(native, []), authorized=True)
    p = value["payload"]
    needle = '<img src="https://invalid.example" onerror="alert(1)"> & </details><script>alert(2)</script>'
    p["branches"][0]["title"] = needle
    p["branches"][0]["provider_metadata_blockers"] = [needle]
    p["other_review_tasks"][0]["note_summary"]["role_proposed"] = needle
    p["observed_blockers"][0]["label"] = needle
    raw = html._render(value)
    page = Page(raw)
    assert needle in page.text
    assert not any(tag in ("script", "img") for tag, _ in page.tags)
    assert b"&lt;img" in raw
    assert b"<img src=" not in raw


def test_exact_deterministic_replay(native):
    events = event_chain(native[2])
    raw = capture(native, events)
    pin = hashlib.sha256(raw).hexdigest()
    assert capture(native, events) == raw
    assert html.verify(raw, pin, *capture_args(native, events), authorized=True) == raw


def test_altered_report_with_fresh_digest_cannot_replace_native_view(native):
    raw = capture(native, [])
    changed = raw.replace(b"All review tasks remain open.", b"All review tasks closed.")
    with pytest.raises(ValueError, match="does not reproduce"):
        html.verify(changed, hashlib.sha256(changed).hexdigest(), *capture_args(native, []), authorized=True)


def test_bad_byte_pin_refused_before_replay(native, monkeypatch):
    raw = capture(native, [])
    monkeypatch.setattr(view, "capture", lambda *a, **k: pytest.fail("invalid report replayed"))
    with pytest.raises(ValueError, match="byte digest differs"):
        html.verify(raw, "f"*64, *capture_args(native, []), authorized=True)


def test_explicit_custody_authorization_before_replay(native, monkeypatch):
    monkeypatch.setattr(view, "capture", lambda *a, **k: pytest.fail("unauthorized replay"))
    with pytest.raises(ValueError, match="authorization"):
        html.capture(*capture_args(native, []))


def test_html_byte_budget_enforced(native, monkeypatch):
    monkeypatch.setattr(html, "MAX_HTML_BYTES", 1)
    with pytest.raises(ValueError, match="byte limit"):
        capture(native, [])


def test_cli_exclusive_private_output_and_verify(native, tmp_path, capsys):
    events = event_chain(native[2])
    flags, directory = cli_files(native, tmp_path, events)
    output = tmp_path / "reconciliation.html"
    assert html.main(["capture", *flags, "--output", str(output)]) == 0
    raw = output.read_bytes()
    pin = hashlib.sha256(raw).hexdigest()
    assert capsys.readouterr().out.strip() == pin
    assert raw == capture(native, events)
    checked = tmp_path / "verified.html"
    assert html.main(["verify", *flags, "--report", str(output), "--report-sha256", pin,
                      "--output", str(checked)]) == 0
    assert checked.read_bytes() == raw
    for target in (output, native[0][0] / "forbidden.html", directory / "forbidden.html"):
        assert html.main(["capture", *flags, "--output", str(target)]) == 2
    stdout = capsys.readouterr()
    assert all(event["payload"]["note"] not in stdout.out + stdout.err for event in events)



def test_overlapping_proposals_get_distinct_local_path_anchors(overlapping):
    p = Page(capture(overlapping, []))
    a = html._path_anchor(1, "caeval/old.py")
    b = html._path_anchor(3, "caeval/old.py")
    assert a != b
    assert a in p.ids and b in p.ids
    assert "#" + a in p.links and "#" + b in p.links
    assert all(link[1:] in p.ids for link in p.links)
    assert "File/directory proposal overlap present" in p.text
    assert "caeval/folder_path/child.py" in p.text
    assert "The frozen proposal contains no changed paths." in p.text
    assert "branch-5" in p.ids
    assert "Merge conflict established" in p.text
    assert len(p.ids) == len(set(p.ids))


def test_html_shows_provider_head_drift_without_live_roster_claim(prepared):
    from tools import issue160_native_provider_review as provider
    from tools import issue160_private_review_notes as notes
    from tests_unit.test_issue160_native_provider_review import inputs
    args = inputs(prepared, moved_head=True)
    value = provider.capture(*args, authorized=True)
    plan = notes.freeze(value, value["sha256"], authorized=True)
    p = Page(capture((args, value, plan), []))
    assert "frozen_field_changed:head_commit" in p.text
    assert "9999999999999999999999999999999999999999" in p.text
    assert "Frozen head commit" in p.text
    assert "Observed provider head" in p.text
    assert "All review tasks remain open." in p.text
