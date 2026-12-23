"""Minimized local evidence handoff transport is deterministic and narrowly scoped."""
import copy
import csv
import hashlib
import io
import stat
import zipfile

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_handoff as supplement
from tools import issue160_local_rerun_handoff_package as transport
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_directory as directory
from tools import issue160_private_review_handoff as handoff
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, ready
from tests_unit.test_issue160_local_rerun_handoff import bound, capture_bound, build, response_rows, response
from tests_unit.test_issue160_private_capability_review_html import Page
from tests_unit.test_issue160_private_review_notes import cli_files, event_chain


def built(args):
    value = capture_bound(args)
    manifest, raw = transport.build(value, value["sha256"], *args, authorized=True)
    return value, manifest, raw


def opened(manifest, raw):
    return transport.open_package(raw, manifest["sha256"], bundle._sha(raw), authorized=True)


def members(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def assemble(files, *, change=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", allowZip64=False) as archive:
        for name, raw in files.items():
            entry, data = bundle._zip_member(name, raw)
            if change is not None:
                change(entry)
            archive.writestr(entry, data)
    return stream.getvalue()


def recommit(value, files):
    p = copy.deepcopy(value["payload"])
    for row in p["members"]:
        raw = files[row["name"]]
        row.update(size_bytes=len(raw), sha256=bundle._sha(raw))
    result = gate.seal(transport.SCHEMA, p)
    files[transport.MANIFEST] = directory._json(result)
    return result, assemble(files)


def test_native_transport_is_deterministic_exact_and_minimized(bound):
    value, manifest, raw = built(bound)
    p = manifest["payload"]
    assert transport.build(value, value["sha256"], *bound, authorized=True) == (manifest, raw)
    retained, h, observed = opened(manifest, raw)
    assert retained == manifest
    assert h == bound[0]
    assert observed == value
    assert p["handoff_sha256"] == bound[1]
    assert p["supplement_sha256"] == value["sha256"]
    assert p["journal_sha256"] == bound[11]
    assert p["inspection_sha256"] == bound[3]
    assert p["selection_count"] == value["payload"]["selection_count"]
    files = members(raw)
    assert set(files) == {transport.MANIFEST, *transport.MEMBERS}
    assert [row["name"] for row in p["members"]] == sorted(transport.MEMBERS)
    assert files[transport.HANDOFF] == directory._json(h)
    assert files[transport.SUPPLEMENT] == directory._json(value)
    for row in p["members"]:
        assert row["size_bytes"] == len(files[row["name"]])
        assert row["sha256"] == bundle._sha(files[row["name"]])
    assert b"Independent follow-up requested" not in raw
    assert b"event-000001" not in raw
    assert b"selected_source_commitments" not in raw
    assert b"raw_event_report_sha256" not in raw
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in transport.FLAGS)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for info in archive.infolist():
            assert info.compress_type == zipfile.ZIP_STORED
            assert info.date_time == (1980, 1, 1, 0, 0, 0)
            assert stat.S_IFMT(info.external_attr >> 16) == stat.S_IFREG
            assert (info.external_attr >> 16) & 0o777 == 0o600
    assert transport.verify_native(raw, manifest["sha256"], bundle._sha(raw), *bound, authorized=True) == manifest


def test_transport_does_not_disclose_original_notes_or_unselected_associations(ready, monkeypatch):
    native, _ = ready
    events = event_chain(native[2])
    args = list(build(ready, monkeypatch, events=events))
    omitted = args[12][1]["task_id"]
    # Rebuild the ordinary handoff with only one task selected too.
    args[12] = args[12][:1]
    h = handoff.capture(args[10], args[11], [args[12][0]["task_id"]],
                        "reviewer-c", args[-1], authorized=True)
    args[:2] = [h, h["sha256"]]
    value, manifest, raw = built(args)
    assert value["payload"]["selection_count"] == 1
    assert omitted.encode() not in raw
    for event in events:
        assert event["payload"]["note"].encode() not in raw
        assert event["payload"]["reviewer_label"].encode() not in raw
    assert b"journal_event_count" in raw
    assert b"proposed_events" not in raw


def test_recipient_checks_bytes_and_can_return_ordinary_response_without_native_inputs(bound, monkeypatch):
    value, manifest, raw = built(bound)
    rows = response_rows(value)
    expected = response(bound, value, rows)
    monkeypatch.setattr(supplement, "verify", lambda *a, **k: pytest.fail("recipient replayed original native evidence"))
    p = transport.inspect_custody(raw, manifest["sha256"], bundle._sha(raw), authorized=True)["payload"]
    assert p["manifest_sha256"] == manifest["sha256"]
    assert p["package_sha256"] == bundle._sha(raw)
    assert p["package_size_bytes"] == len(raw)
    assert p["exact_retained_bytes_match_independent_pins"]
    assert p["compact_metadata_relationships_checked"]
    assert p["derived_navigation_regenerated"]
    assert not p["native_evidence_replayed_by_recipient"]
    assert not p["package_author_authenticated"]
    assert not p["package_safe_to_disclose"]
    assert not p["encryption_provided"]
    sealed = transport.seal_response(raw, manifest["sha256"], bundle._sha(raw), "reviewer-c", rows, authorized=True)
    assert sealed == expected
    assert sealed["schema"] == handoff.RESPONSE


def test_navigation_association_count_and_original_local_columns(bound):
    value, manifest, raw = built(bound)
    p = value["payload"]
    files = members(raw)
    page = Page(files[transport.HTML])
    for pin in (bound[1], value["sha256"], bound[3], bound[11]):
        assert pin in page.text
    for row in p["associations"]:
        assert transport._anchor(row["association_id"]) in page.ids
        assert row["task_id"] in page.text
        assert row["path"] in page.text
    assert len(page.ids) == len(set(page.ids))
    assert all(link[1:] in page.ids for link in page.links)
    assert "Do not sum repeated path counts" in page.text
    assert "All review tasks remain open." in page.text
    rows = list(csv.DictReader(io.StringIO(files[transport.CSV].decode())))
    assert len(rows) == p["selection_count"]
    assert {row["association_id"] for row in rows} == {row["association_id"] for row in p["associations"]}
    for row in rows:
        assert row["path"] == CHANGED
        assert row["original_passed"] == "2"
        assert row["local_passed"] == "1"
        assert row["delta_passed"] == "-1"
        assert row["task_closed"] == row["same_testcases_established"] == "no"


def test_navigation_escapes_text_and_csv_guards_formula(bound):
    value = capture_bound(bound)
    row = value["payload"]["associations"][0]
    malicious = '<script>alert("private")</script><img src="https://invalid.example" onerror="bad()">'
    row["path"] = malicious
    page = Page(transport._navigation(bound[0], value))
    assert malicious in page.text
    assert not any(tag in ("script", "iframe", "form", "object", "embed", "img", "link")
                   for tag, _ in page.tags)
    assert all(not any(key.startswith("on") or key in ("src", "srcdoc", "action") for key in attrs)
               for _, attrs in page.tags)
    row["path"] = "\u200b=HYPERLINK(\"https://invalid.example\")"
    data = list(csv.DictReader(io.StringIO(transport._csv(bound[0], value).decode())))
    assert data[0]["path"].startswith("'\u200b=")


@pytest.mark.parametrize("kind", ["manifest_pin", "byte_pin", "empty", "wrong_type", "oversize", "authorization"])
def test_independent_pins_bounds_and_authorization_before_archive_read(bound, monkeypatch, kind):
    _, manifest, raw = built(bound)
    mp, bp, kw = manifest["sha256"], bundle._sha(raw), {"authorized": True}
    if kind == "manifest_pin":
        mp = "HEAD"
    elif kind == "byte_pin":
        bp = "f"*64
    elif kind == "empty":
        raw = b""
    elif kind == "wrong_type":
        raw = "not bytes"
    elif kind == "oversize":
        monkeypatch.setattr(transport, "MAX_PACKAGE", 1)
    else:
        kw["authorized"] = False
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **k: pytest.fail("invalid package opened"))
    with pytest.raises(ValueError):
        transport.open_package(raw, mp, bp, **kw)


@pytest.mark.parametrize("kind", ["missing", "extra", "traversal", "compressed", "symlink", "duplicate",
                                  "directory", "altered_member", "noncanonical_manifest"])
def test_invalid_archive_member_roster_and_bytes_are_refused(bound, kind):
    _, manifest, raw = built(bound)
    files = members(raw)
    transform = None
    if kind == "missing":
        files.pop(transport.HTML)
    elif kind == "extra":
        files["unexpected.json"] = b"{}"
    elif kind == "traversal":
        files["../review.html"] = files.pop(transport.HTML)
    elif kind == "compressed":
        def transform(entry):
            entry.compress_type = zipfile.ZIP_DEFLATED
    elif kind == "symlink":
        def transform(entry):
            if entry.filename == transport.HTML:
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    elif kind == "duplicate":
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, data in files.items():
                archive.writestr(*bundle._zip_member(name, data))
            with pytest.warns(UserWarning):
                archive.writestr(*bundle._zip_member(transport.HTML, b"duplicate"))
        altered = stream.getvalue()
    elif kind == "directory":
        files["directory/"] = files.pop(transport.HTML)
    elif kind == "altered_member":
        files[transport.HTML] += b"<!-- changed -->"
    else:
        files[transport.MANIFEST] += b" "
    if kind != "duplicate":
        altered = assemble(files, change=transform)
    with pytest.raises(ValueError):
        transport.open_package(altered, manifest["sha256"], bundle._sha(altered), authorized=True)


@pytest.mark.parametrize("kind", ["authority", "closed_count", "bad_digest", "roster", "size",
                                  "negative_count", "bool_count", "extra_field", "limitations"])
def test_manifest_shape_and_authority(bound, kind):
    _, manifest, raw = built(bound)

    def edit(p):
        if kind == "authority":
            p["package_author_authenticated"] = True
        elif kind == "closed_count":
            p["closed_task_count"] = 1
        elif kind == "bad_digest":
            p["inspection_sha256"] = "HEAD"
        elif kind == "roster":
            p["members"][0]["name"] = "../outside"
        elif kind == "size":
            p["members"][0]["size_bytes"] = 0
        elif kind == "negative_count":
            p["selection_count"] = -1
        elif kind == "bool_count":
            p["distinct_selected_path_count"] = True
        elif kind == "extra_field":
            p["raw_notes"] = "private"
        else:
            p["limitations"] = []

    altered = reseal(manifest, edit)
    with pytest.raises(ValueError):
        transport._manifest_rows(altered, altered["sha256"])


@pytest.mark.parametrize("member", [transport.HTML, transport.CSV])
def test_resealed_navigation_cannot_replace_deterministic_rendering(bound, member):
    _, manifest, raw = built(bound)
    files = members(raw)
    files[member] += b"\n"
    forged, altered = recommit(manifest, files)
    with pytest.raises(ValueError, match="does not reproduce"):
        transport.open_package(altered, forged["sha256"], bundle._sha(altered), authorized=True)


def test_noncanonical_inner_json_is_rejected_even_with_resealed_member_pins(bound):
    _, manifest, raw = built(bound)
    files = members(raw)
    files[transport.HANDOFF] += b" "
    forged, altered = recommit(manifest, files)
    with pytest.raises(ValueError, match="does not reproduce"):
        transport.open_package(altered, forged["sha256"], bundle._sha(altered), authorized=True)


def test_extra_zip_bytes_not_accepted_under_new_outer_pin(bound):
    _, manifest, raw = built(bound)
    altered = raw + b"hidden trailing data"
    with pytest.raises(ValueError, match="bytes do not reproduce"):
        transport.open_package(altered, manifest["sha256"], bundle._sha(altered), authorized=True)


def test_sender_build_requires_native_verification(bound, monkeypatch):
    value = capture_bound(bound)
    monkeypatch.setattr(supplement, "verify", lambda *a, **k: (_ for _ in ()).throw(ValueError("native replay failed")))
    with pytest.raises(ValueError, match="native replay failed"):
        transport.build(value, value["sha256"], *bound, authorized=True)


def test_cli_build_recipient_inspection_response_and_sender_replay(bound, tmp_path, capsys):
    h, hpin, local, lpin, receipt, rpin, plan, ppin, report, cpin, journal, jpin, selected, archives, note_inputs = bound
    native = (note_inputs[-1], note_inputs[2], note_inputs[0])
    flags, events_dir = cli_files(native, tmp_path, note_inputs[4])
    archive_dir = tmp_path / "archives"
    archive_dir.mkdir()
    for version, raw in archives.items():
        (archive_dir / ("pytest-" + version + ".zip")).write_bytes(raw)
    flags += ["--archives", str(archive_dir)]
    for name, value, pin in (("handoff", h, hpin), ("inspection", local, lpin), ("receipt", receipt, rpin),
                             ("rerun-plan", plan, ppin), ("changed-test-report", report, cpin),
                             ("journal", journal, jpin)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    selection = tmp_path / "selection.json"
    gate.write_json(selection, selected)
    flags += ["--selection", str(selection)]
    value = capture_bound(bound)
    sp = tmp_path / "supplement.json"
    gate.write_json(sp, value)
    out = tmp_path / "transport.zip"
    build_flags = [*flags, "--supplement", str(sp), "--supplement-sha256", value["sha256"]]
    assert transport.main(["build", *build_flags, "--output", str(out)]) == 0
    mp, bp = capsys.readouterr().out.splitlines()
    raw = out.read_bytes()
    assert bp == bundle._sha(raw)
    manifest, _, _ = transport.open_package(raw, mp, bp, authorized=True)
    transport_flags = ["--transport", str(out), "--transport-manifest-sha256", mp, "--transport-sha256", bp]
    verified = tmp_path / "verified.json"
    assert transport.main(["verify-native", *flags, *transport_flags, "--output", str(verified)]) == 0
    assert gate.read_json(verified) == manifest
    recipient = [*transport_flags, "--confirm-private-custody"]
    custody = tmp_path / "custody.json"
    assert transport.main(["inspect-custody", *recipient, "--output", str(custody)]) == 0
    assert gate.read_json(custody) == transport.inspect_custody(raw, mp, bp, authorized=True)
    rows = response_rows(value)
    response_input = tmp_path / "response-input.json"
    gate.write_json(response_input, rows)
    response_out = tmp_path / "response.json"
    assert transport.main(["seal-response", *recipient, "--reviewer", "reviewer-c",
                           "--response-input", str(response_input), "--output", str(response_out)]) == 0
    assert gate.read_json(response_out) == response(bound, value, rows)
    assert transport.main(["build", *build_flags, "--output", str(out)]) == 2
    assert transport.main(["build", *build_flags, "--output", str(events_dir / "forbidden.zip")]) == 2
    assert transport.main(["inspect-custody", *recipient, "--output", str(custody)]) == 2


@pytest.mark.parametrize("delta", [-1, 1])
def test_handoff_manifest_size_roster_checked_before_any_payload_read(bound, monkeypatch, delta):
    _, manifest, raw = built(bound)
    files = members(raw)
    last = sorted(transport.MEMBERS)[-1]
    files[last] = files[last][:-1] if delta < 0 else files[last] + b" "
    broken = assemble(files)
    original = bundle._read_entry
    seen = []

    def spy(archive, entry, maximum, raw):
        seen.append(entry.filename)
        assert entry.filename == transport.MANIFEST, "inconsistent handoff reached payload read"
        return original(archive, entry, maximum, raw)

    monkeypatch.setattr(bundle, "_read_entry", spy)
    with pytest.raises(gate.GateError, match="invalid private handoff package") as error:
        opened(manifest, broken)
    assert isinstance(error.value.__cause__, gate.GateError)
    assert str(error.value.__cause__) == "handoff member size differs"
    assert seen == [transport.MANIFEST]
