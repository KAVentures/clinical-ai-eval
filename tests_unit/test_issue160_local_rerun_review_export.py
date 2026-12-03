"""Local rerun review exports are private navigation, not execution evidence."""
import csv
import hashlib
import io

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_inspection as inspect
from tools import issue160_local_rerun_review_export as export
from tools import issue160_private_review_directory as directory
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, ready, fixture
from tests_unit.test_issue160_local_focused_test_rerun import local, inputs, run, simulated, OTHER
from tests_unit.test_issue160_local_rerun_inspection import retained, native_retained, check
from tests_unit.test_issue160_private_capability_review_html import Page


def parse(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def test_html_exact_evidence_identity_and_navigation(ready, monkeypatch):
    args = native_retained(ready, monkeypatch)
    value = check(args)
    p = value["payload"]
    raw = export.capture("html", *args, authorized=True)
    page = Page(raw)
    for pin in (value["sha256"], p["local_rerun_sha256"], p["rerun_plan_sha256"],
                p["changed_test_report_sha256"], p["candidate_tree_sha256"]):
        assert pin in page.text
    assert export._anchor(CHANGED) in page.ids
    assert all(link[1:] in page.ids for link in page.links)
    assert len(page.ids) == len(set(page.ids))
    assert CHANGED in page.text
    assert "Descriptive outcome counts comparable" in page.text
    assert "Local minus original (descriptive only)" in page.text
    assert "not matched testcase outcomes" in page.text
    assert "All review tasks remain open." in page.text
    assert "Independent follow-up requested" not in page.text
    assert "event-000001" not in page.text
    assert all(ident in page.text for ident in p["paths"][0]["review_context_task_ids"])


def test_html_cannot_execute_dynamic_markup(local, monkeypatch):
    value = check(retained(local, monkeypatch))
    text = '<script>alert("private")</script><img src="https://invalid.example" onerror="bad()">'
    value["payload"]["paths"][0]["path"] = text
    raw = export._html(value)
    page = Page(raw)
    assert text in page.text
    assert b"&lt;script&gt;" in raw
    assert not any(tag in ("script", "iframe", "form", "object", "embed", "img", "link")
                   for tag, _ in page.tags)
    assert all(not any(key.startswith("on") or key in ("src", "srcdoc", "action") for key in attrs)
               for _, attrs in page.tags)
    policy = next(attrs for tag, attrs in page.tags if tag == "meta" and
                  attrs.get("http-equiv") == "Content-Security-Policy")
    assert "default-src 'none'" in policy["content"]


def test_csv_outcomes_remain_separate_and_signed_delta_is_numeric(ready, monkeypatch):
    args = native_retained(ready, monkeypatch)
    rows = parse(export.capture("paths", *args, authorized=True))
    assert len(rows) == 1
    row = rows[0]
    assert row["path"] == CHANGED
    assert row["original_ci_python_minor"] == "3.12"
    assert row["local_python_version"] == "3.12.4"
    assert row["original_passed"] == "2"
    assert row["local_passed"] == "1"
    assert row["delta_passed"] == "-1"
    assert row["original_failed"] == row["local_failed"] == row["delta_failed"] == "0"
    assert row["same_testcases_established"] == row["task_closed"] == "no"


@pytest.mark.parametrize("kind", ["legacy", "original_missing", "local_missing", "minor"])
def test_unavailable_or_incompatible_outcomes_are_not_shown_as_zero(prepared, monkeypatch, kind):
    fixture_kwargs, run_kwargs = {}, {}
    if kind == "legacy":
        fixture_kwargs["legacy"] = ("3.12",)
    elif kind == "original_missing":
        fixture_kwargs["supplied"] = ("3.9", "3.11")
    elif kind == "local_missing":
        run_kwargs.update(values=None, state="timed_out", status=None)
    else:
        run_kwargs["version"] = "3.13.1"
    args = native_retained(fixture(prepared, **fixture_kwargs), monkeypatch, **run_kwargs)
    row = parse(export.capture("paths", *args, authorized=True))[0]
    assert all(row["delta_" + status] == "Not observed" for status in ("passed", "failed", "error", "skipped"))
    if kind in ("original_missing", "minor"):
        assert row["original_passed"] == "Not observed"
        assert row["local_passed"] == "1"
    elif kind == "local_missing":
        assert row["original_passed"] == "2"
        assert row["local_passed"] == "Not observed"
    else:
        assert row["original_passed"] == "2"
        assert row["local_passed"] == "1"
    page = Page(export.capture("html", *args, authorized=True))
    assert "No descriptive count difference is available" in page.text
    assert "Unavailable outcomes are not zero." in page.text


def test_task_links_are_normalized_without_duplicate_path_associations(local, monkeypatch):
    native = inputs(local, paths=(CHANGED, OTHER))
    simulated(monkeypatch, [("call", "passed", CHANGED), ("call", "passed", OTHER)])
    receipt = run(native)
    args = (native[0], receipt, receipt["sha256"], *native[1:])
    value = check(args)
    p = value["payload"]
    rows = parse(export.capture("paths", *args, authorized=True))
    assert len(rows) == 2
    assert [row["path"] for row in rows] == sorted((CHANGED, OTHER))
    links = parse(export.capture("task-links", *args, authorized=True))
    expected = {(row["path"], ident) for row in p["paths"] for ident in row["review_context_task_ids"]}
    assert {(row["path"], row["journal_task_id"]) for row in links} == expected
    assert len(links) == len(expected)
    assert all(row["task_closed"] == "no" for row in links)


def test_csv_formula_guard_is_inherited(local, monkeypatch):
    value = check(retained(local, monkeypatch))
    value["payload"]["paths"][0]["path"] = "\u200b=HYPERLINK(\"https://invalid.example\")"
    assert parse(export._render(value, "paths"))[0]["path"].startswith("'\u200b=")


@pytest.mark.parametrize("fmt", export.FORMATS)
def test_exact_render_and_byte_reproduction(local, monkeypatch, fmt):
    args = retained(local, monkeypatch)
    raw = export.capture(fmt, *args, authorized=True)
    assert export.capture(fmt, *args, authorized=True) == raw
    assert export.verify(raw, hashlib.sha256(raw).hexdigest(), fmt, *args, authorized=True) == raw
    changed = raw + b"\n"
    with pytest.raises(ValueError, match="does not reproduce"):
        export.verify(changed, hashlib.sha256(changed).hexdigest(), fmt, *args, authorized=True)


def test_bad_format_pin_or_authorization_refused_before_inspection(local, monkeypatch):
    args = retained(local, monkeypatch)
    raw = export.capture("paths", *args, authorized=True)
    monkeypatch.setattr(inspect, "inspect", lambda *a, **k: pytest.fail("unapproved inspection"))
    with pytest.raises(ValueError, match="authorization"):
        export.capture("paths", *args)
    with pytest.raises(ValueError, match="unsupported"):
        export.capture("unknown", *args, authorized=True)
    with pytest.raises(ValueError, match="byte digest"):
        export.verify(raw, "f"*64, "paths", *args, authorized=True)


def test_export_size_limits(local, monkeypatch):
    args = retained(local, monkeypatch)
    monkeypatch.setattr(export, "MAX_HTML_BYTES", 1)
    with pytest.raises(ValueError, match="byte limit"):
        export.capture("html", *args, authorized=True)
    monkeypatch.setattr(directory, "MAX_CSV_BYTES", 1)
    with pytest.raises(ValueError, match="exceeds limit"):
        export.capture("paths", *args, authorized=True)


def test_cli_exclusive_byte_exports_and_verification(local, monkeypatch, tmp_path, capsys):
    args = retained(local, monkeypatch)
    repo, receipt, receipt_pin, plan, plan_pin, report, report_pin = args
    flags = ["--repository", str(repo), "--confirm-private-custody", "--format", "paths"]
    for name, value, pin in (("receipt", receipt, receipt_pin), ("plan", plan, plan_pin),
                             ("report", report, report_pin)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    out = tmp_path / "paths.csv"
    assert export.main(["capture", *flags, "--output", str(out)]) == 0
    raw = out.read_bytes()
    pin = hashlib.sha256(raw).hexdigest()
    assert capsys.readouterr().out.strip() == pin
    assert raw == export.capture("paths", *args, authorized=True)
    checked = tmp_path / "checked.csv"
    assert export.main(["verify", *flags, "--export", str(out), "--export-sha256", pin,
                        "--output", str(checked)]) == 0
    assert checked.read_bytes() == raw
    assert export.main(["capture", *flags, "--output", str(out)]) == 2
    assert export.main(["capture", *flags, "--output", str(repo / "forbidden.csv")]) == 2
