"""Offline scoped-source inspection displays exact bounded diffs as inert text."""
import hashlib

import pytest

from tools import issue160_private_source_preview as preview
from tools import issue160_scoped_source_inspection as inspect
from tools import issue160_scoped_source_inspection_html as html
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_source_reconciliation_view import mismatched, overlapping
from tests_unit.test_issue160_private_capability_review_html import Page
from tests_unit.test_issue160_private_review_notes import native, event_chain
from tests_unit.test_issue160_scoped_source_inspection import inputs, select, cli_inspection


def capture(args):
    return html.capture(*args, authorized=True)


def test_branch_only_preview_visible_with_exact_identity_and_diff(native):
    args = inputs(native)
    result = inspect.capture(*args, authorized=True)
    p = result["payload"]
    raw = capture(args)
    page = Page(raw)
    for pin in (result["sha256"], p["inspection_plan_sha256"], p["reconciliation_sha256"],
                p["review_journal_sha256"], p["dependency_audit_sha256"], p["candidate_source_commit"]):
        assert pin in page.text
    row = p["previews"][0]
    assert "selection-" + row["selection_id"] in page.ids
    assert row["source_task_id"] in page.text
    assert row["journal_task_id"] in page.text
    assert row["sides"]["fork"]["entry"]["oid"] in page.text
    assert row["sides"]["proposed"]["content_sha256"] in page.text
    assert "Branch-level review" in page.text
    assert "No special path-review task was created" in page.text
    assert "-not executed" in page.text
    assert "+protected change" in page.text
    assert "Exact Git entries equal" in page.text
    assert "No review or merge decision is established" in page.text
    assert "Private source text." in page.text
    assert all(link[1:] in page.ids for link in page.links)
    assert git(native[0][0], "status", "--porcelain") == ""


def test_repeated_path_anchors_distinct_for_two_proposals(overlapping):
    args = inputs(overlapping, [select(3, "caeval/old.py"), select(1, "caeval/old.py")])
    result = inspect.capture(*args, authorized=True)["payload"]
    page = Page(capture(args))
    anchors = ["selection-" + row["selection_id"] for row in result["previews"]]
    assert len(set(anchors)) == 2
    assert all(anchor in page.ids and "#" + anchor in page.links for anchor in anchors)
    assert page.ids.index(anchors[0]) < page.ids.index(anchors[1])
    assert len(page.ids) == len(set(page.ids))
    assert "PR #3 — caeval/old.py" in page.text
    assert "PR #1 — caeval/old.py" in page.text
    assert "Specific path review" in page.text
    assert "+alternative source" in page.text


def test_no_source_text_or_names_from_unselected_references(native):
    args = inputs(native, [select(1, "caeval/old.py")])
    page = Page(capture(args))
    for unselected in ("caeval/new.py", "caeval/citation_fixture.py", "tests_unit/test_citation_fixture.py",
                       "protected addition"):
        assert unselected not in page.text
    assert "Unselected proposal references" in page.text


def test_source_preview_unavailable_states_are_not_rendered_as_empty_diffs(native, monkeypatch):
    args = inputs(native)
    monkeypatch.setattr(preview, "MAX_TOTAL_BLOB_BYTES", 1)
    page = Page(capture(args))
    assert "Aggregate blob budget" in page.text
    assert "Text preview unavailable" in page.text
    assert "No complete text diff is available" in page.text
    assert "Exact Git entries equal" in page.text
    assert not any(tag == "pre" for tag, _ in page.tags)


def test_no_source_or_note_markup_execution(native):
    events = event_chain(native[2])
    args = inputs(native, events=events)
    page = Page(capture(args))
    for event in events:
        assert event["payload"]["note"] not in page.text
        assert event["payload"]["reviewer_label"] not in page.text
    assert not any(tag in ("script", "iframe", "form", "object", "embed", "img", "link")
                   for tag, _ in page.tags)
    assert all(not any(key.startswith("on") or key in ("src", "srcdoc", "action") for key in attrs)
               for _, attrs in page.tags)
    policy = next(attrs for tag, attrs in page.tags if tag == "meta" and
                  attrs.get("http-equiv") == "Content-Security-Policy")
    assert "default-src 'none'" in policy["content"]
    assert "form-action 'none'" in policy["content"]


def test_source_diff_escape_and_correct_line_classes():
    lines = ["--- fork\n", "+++ proposed\n", "@@ -1 +1 @@\n",
             '-<script>alert("private")</script>\n', '+<img src=x onerror=alert(1)>\n',
             "+++ literal added content\n", "--- literal removed content\n",
             " unchanged\n", "+unterminated"]
    raw = html._diff_lines(lines)
    p = Page(raw.encode("utf-8"))
    assert not any(tag in ("script", "img") for tag, _ in p.tags)
    assert "&lt;script&gt;" in raw and "&lt;img" in raw
    assert "No line terminator" in p.text
    classes = [attrs["class"] for tag, attrs in p.tags if tag == "span"]
    assert classes == ["diff-line diff-header", "diff-line diff-header", "diff-line diff-hunk",
                       "diff-line diff-removed", "diff-line diff-added", "diff-line diff-added",
                       "diff-line diff-removed", "diff-line diff-context", "diff-line diff-added",
                       "diff-line diff-header"]


def test_absent_and_empty_file_have_distinct_entry_explanation():
    row = {
        "from_side": "fork", "to_side": "proposed", "from_entry": None,
        "to_entry": {"mode": "100644", "type": "blob", "oid": "a"*40},
        "state": "same_text_different_entry", "diff_lines": [],
    }
    p = Page(html._comparison(row).encode("utf-8"))
    assert "Absent" in p.text
    assert "Same text, different Git entries" in p.text
    assert "empty file additions and deletions" in p.text
    assert not any(tag == "pre" for tag, _ in p.tags)


@pytest.mark.parametrize("lines", [None, "text", [1]])
def test_invalid_diff_shape_rejected(lines):
    with pytest.raises(ValueError):
        html._diff_lines(lines)


def test_display_does_not_exceed_diff_line_budget(monkeypatch):
    monkeypatch.setattr(preview, "MAX_DIFF_LINES", 1)
    with pytest.raises(ValueError, match="bounded"):
        html._diff_lines(["--- fork\n", "+++ proposed\n"])


def test_exact_render_replay_and_tamper_refusal(native):
    args = inputs(native)
    raw = capture(args)
    pin = hashlib.sha256(raw).hexdigest()
    assert capture(args) == raw
    assert html.verify(raw, pin, *args, authorized=True) == raw
    changed = raw.replace(b"No review or merge decision is established.", b"Merge approved.")
    with pytest.raises(ValueError, match="does not reproduce"):
        html.verify(changed, hashlib.sha256(changed).hexdigest(), *args, authorized=True)


def test_wrong_byte_pin_and_authorization_fail_before_replay(native, monkeypatch):
    args = inputs(native)
    raw = capture(args)
    monkeypatch.setattr(inspect, "capture", lambda *a, **k: pytest.fail("unapproved replay"))
    with pytest.raises(ValueError, match="byte digest"):
        html.verify(raw, "f"*64, *args, authorized=True)
    with pytest.raises(ValueError, match="authorization"):
        html.capture(*args)


def test_output_byte_budget(native, monkeypatch):
    args = inputs(native)
    monkeypatch.setattr(html, "MAX_HTML_BYTES", 1)
    with pytest.raises(ValueError, match="byte limit"):
        capture(args)


def test_cli_exclusive_private_html_and_verify(native, tmp_path, capsys):
    args, flags, event_dir = cli_inspection(native, tmp_path)
    capsys.readouterr()
    out = tmp_path / "inspection.html"
    assert html.main(["capture", *flags, "--output", str(out)]) == 0
    raw = out.read_bytes()
    pin = hashlib.sha256(raw).hexdigest()
    assert capsys.readouterr().out.strip() == pin
    assert raw == capture(args)
    checked = tmp_path / "verified.html"
    assert html.main(["verify", *flags, "--report", str(out), "--report-sha256", pin,
                      "--output", str(checked)]) == 0
    assert checked.read_bytes() == raw
    for target in (out, native[0][0] / "forbidden.html", event_dir / "forbidden.html"):
        assert html.main(["capture", *flags, "--output", str(target)]) == 2
    output = capsys.readouterr()
    assert "protected change" not in output.out + output.err
