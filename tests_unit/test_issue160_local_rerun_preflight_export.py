"""Private batch preflight navigation derives only from verified metadata."""
import csv
import io

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as batch
from tools import issue160_local_rerun_preflight_export as export
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_directory as directory
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, ready
from tests_unit.test_issue160_local_rerun_handoff import bound
from tests_unit.test_issue160_local_rerun_batch import ready_batch
from tests_unit.test_issue160_local_rerun_batch_directory import prepared_batch
from tests_unit.test_issue160_local_rerun_acceptance import published
from tests_unit.test_issue160_local_rerun_preflight import capture, forbid_replay, metadata_flags
from tests_unit.test_issue160_private_capability_review_html import Page


def inputs(args):
    value = capture(args)
    return value, value["sha256"], *args[:-1]


def rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def test_html_exact_scope_navigation_and_privacy(ready_batch, monkeypatch):
    args = inputs(ready_batch)
    forbid_replay(monkeypatch)
    value = args[0]
    p = value["payload"]
    raw = export.render("html", *args, authorized=True)
    page = Page(raw)
    for pin in (value["sha256"], p["journal_sha256"], p["local_batch_plan_sha256"],
                p["ordinary_batch_plan_sha256"], p["changed_test_report_sha256"],
                p["candidate_tree_sha256"], p["native_provider_review_sha256"]):
        assert pin in page.text
    for row in p["ordered_response_rows"]:
        assert export._response_anchor(row) in page.ids
        assert row["response_sha256"] in page.text
        assert CHANGED in page.text
        for ident in row["cited_association_ids"]:
            assert ident in page.text
    assert len(page.ids) == len(set(page.ids))
    assert all(link.startswith("#") and link[1:] in page.ids for link in page.links)
    assert "Metadata preflight only." in page.text
    assert "Original native evidence has not been replayed." in page.text
    assert "Distinct selected but never cited" in page.text
    assert "Missing archive bytes remain unavailable." in page.text
    assert "Do not treat selected associations" in page.text
    assert "Tasks closed" in page.text
    for item in ready_batch[6]:
        assert item["response_input"][0]["note"] not in page.text
        assert item["response"]["payload"]["reviewer_label"] not in page.text


def test_response_csv_counts_are_not_independent_invocations(ready_batch):
    args = inputs(ready_batch)
    raw = export.render("responses", *args, authorized=True)
    data = rows(raw)
    assert len(data) == 2
    assert [row["response_ordinal"] for row in data] == ["1", "2"]
    assert data[0]["inspection_sha256"] == data[1]["inspection_sha256"]
    assert data[0]["selected_association_ids"] == data[1]["selected_association_ids"]
    assert all(row["selected_association_count"] == "1" for row in data)
    assert all(row["distinct_cited_association_count"] == "1" for row in data)
    assert all(row["uncited_association_count"] == "0" for row in data)
    assert all(row["selected_paths"] == row["cited_paths"] == CHANGED for row in data)
    assert all(row["task_closed"] == "no" for row in data)


def test_normalized_observation_and_inspection_exports(ready_batch):
    args = inputs(ready_batch)
    p = args[0]["payload"]
    observations = rows(export.render("observations", *args, authorized=True))
    inspections = rows(export.render("inspections", *args, authorized=True))
    assert len(observations) == p["observation_count"] == 2
    assert len(inspections) == p["distinct_local_inspection_count"] == 1
    assert [row["observation_ordinal"] for row in observations] == ["1", "1"]
    assert [row["response_ordinal"] for row in observations] == ["1", "2"]
    assert all(row["association_reference_count"] == "1" for row in observations)
    assert all(row["action"] == "observation" for row in observations)
    assert all(row["task_closed"] == "no" for row in observations)
    assert inspections[0]["response_ordinals"] == "1; 2"
    assert inspections[0]["response_reference_count"] == "2"
    assert inspections[0]["distinct_selected_association_count"] == "1"
    assert inspections[0]["distinct_cited_association_count"] == "1"
    assert inspections[0]["native_source_commitments_replayed"] == "no"
    assert inspections[0]["test_execution_reproduced"] == "no"


def test_archive_export_preserves_missing_data_and_unverified_contents(ready_batch):
    args = list(ready_batch)
    args[7] = {"3.12": b"not a verified archive"}
    inputs_ = inputs(args)
    data = rows(export.render("archives", *inputs_, authorized=True))
    assert [row["python_version"] for row in data] == ["3.9", "3.11", "3.12"]
    assert data[0]["archive_supplied"] == data[1]["archive_supplied"] == "no"
    assert data[0]["archive_size_bytes"] == data[1]["archive_sha256"] == "Not observed"
    assert data[2]["archive_supplied"] == "yes"
    assert data[2]["archive_size_bytes"] == str(len(b"not a verified archive"))
    assert data[2]["archive_sha256"] == bundle._sha(b"not a verified archive")
    assert all(row["archive_contents_verified"] == row["test_execution_reproduced"] == "no" for row in data)


@pytest.mark.parametrize("fmt", export.FORMATS)
def test_export_exact_byte_reproduction_and_privacy(ready_batch, fmt):
    args = inputs(ready_batch)
    raw = export.render(fmt, *args, authorized=True)
    assert export.render(fmt, *args, authorized=True) == raw
    assert export.verify(raw, bundle._sha(raw), fmt, *args, authorized=True) == raw
    altered = raw + b"\n"
    with pytest.raises(ValueError, match="bytes do not reproduce"):
        export.verify(altered, bundle._sha(altered), fmt, *args, authorized=True)
    for item in ready_batch[6]:
        assert item["response_input"][0]["note"].encode() not in raw
        assert item["response"]["payload"]["reviewer_label"].encode() not in raw


def test_untrusted_display_values_are_escaped(ready_batch):
    value = capture(ready_batch)
    text = '<script>alert("private")</script><img src="https://invalid.example" onerror="bad()">'
    value["payload"]["ordered_response_rows"][0]["selected_paths"] = [text]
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
    value["payload"]["ordered_response_rows"][0]["selected_paths"] = ["\u200b=HYPERLINK(\"https://invalid.example\")"]
    assert rows(export._responses(value["payload"]))[0]["selected_paths"].startswith("'\u200b=")


def test_invalid_export_inputs_fail_before_preflight_reproduction(ready_batch, monkeypatch):
    args = inputs(ready_batch)
    raw = export.render("responses", *args, authorized=True)
    monkeypatch.setattr(batch, "verify_preflight", lambda *a, **k: pytest.fail("unapproved export reached replay"))
    with pytest.raises(ValueError, match="authorization"):
        export.render("responses", *args)
    with pytest.raises(ValueError, match="unsupported"):
        export.render("unknown", *args, authorized=True)
    with pytest.raises(ValueError, match="byte pin"):
        export.verify(raw, "f"*64, "responses", *args, authorized=True)


def test_export_refuses_resealed_preflight_authority_or_count_change(ready_batch):
    args = list(inputs(ready_batch))
    for edit in (lambda p: p.update(closed_task_count=1), lambda p: p.update(response_count=999)):
        value = reseal(args[0], edit)
        with pytest.raises(ValueError, match="does not reproduce"):
            export.render("html", value, value["sha256"], *args[2:], authorized=True)


def test_export_size_limits(ready_batch, monkeypatch):
    args = inputs(ready_batch)
    monkeypatch.setattr(export, "MAX_HTML_BYTES", 1)
    with pytest.raises(ValueError, match="byte limit"):
        export.render("html", *args, authorized=True)
    monkeypatch.setattr(directory, "MAX_CSV_BYTES", 1)
    with pytest.raises(ValueError):
        export.render("responses", *args, authorized=True)


@pytest.mark.parametrize("fmt", ["html", "archives"])
def test_cli_export_and_verify_exact_bytes(published, tmp_path, capsys, fmt):
    flags = metadata_flags(published)
    preflight_path = tmp_path / "preflight.json"
    assert batch.main(["preflight", *flags, *published.directory_flags, "--output", str(preflight_path)]) == 0
    pre = gate.read_json(preflight_path)
    capsys.readouterr()
    args = [*flags, *published.directory_flags, "--preflight", str(preflight_path),
            "--preflight-sha256", pre["sha256"], "--format", fmt]
    out = tmp_path / ("export." + ("html" if fmt == "html" else "csv"))
    assert export.main(["render", *args, "--output", str(out)]) == 0
    raw = out.read_bytes()
    pin = capsys.readouterr().out.strip()
    assert pin == bundle._sha(raw)
    checked = tmp_path / "checked"
    assert export.main(["verify", *args, "--export", str(out), "--export-sha256", pin,
                        "--output", str(checked)]) == 0
    assert checked.read_bytes() == raw
    assert export.main(["render", *args, "--output", str(out)]) == 2
    assert export.main(["render", *args, "--output", str(published.root / "forbidden")]) == 2
    assert not list(published.events.iterdir())
