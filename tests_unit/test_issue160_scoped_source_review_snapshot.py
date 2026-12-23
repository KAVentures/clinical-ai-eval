"""Use the existing private snapshot workflow for source-inspection responses."""
import copy
import os

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_review_notes as notes
from tools import issue160_private_review_snapshot as snapshot
from tools import issue160_scoped_source_inspection as inspect
from tools import issue160_scoped_source_review_response as response
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_private_review_notes import native, event_chain, write_events
from tests_unit.test_issue160_scoped_source_inspection import cli_inspection
from tests_unit.test_issue160_scoped_source_review_response import ready, row, propose


def arguments(native, events=()):
    args = ready(native, events=events)
    proposed = propose(args)
    journal = notes.capture(*args[8:], authorized=True)
    return proposed, proposed["sha256"], *args[:4], journal, journal["sha256"], args[4:]


def test_source_snapshot_preserves_exact_old_prefix_and_native_extension(native, tmp_path):
    original = event_chain(native[2])
    args = arguments(native, original)
    proposal, pin = args[:2]
    original_bytes = copy.deepcopy(original)
    receipt, events = snapshot.from_source_inspection(*args, authorized=True)
    p = receipt["payload"]
    assert p["proposal_schema"] == response.PROPOSAL
    assert p["proposal_sha256"] == pin
    assert p["prior_journal_sha256"] == args[7]
    assert p["preserved_event_count"] == 4
    assert p["appended_event_count"] == 1
    assert p["event_count"] == 5
    assert events[:4] == original_bytes == original
    assert events[4:] == proposal["payload"]["proposed_events"]
    assert p["candidate_journal"] == proposal["payload"]["proposed_journal"]
    assert p["candidate_journal_sha256"] == proposal["payload"]["proposed_journal_sha256"]
    assert p["event_sha256"] == [event["sha256"] for event in events]
    assert p["candidate_head_sha256"] == events[-1]["sha256"]
    assert p["operator_must_review_before_promotion"]
    assert all(p[key] is False for key in snapshot.FLAGS)
    old = tmp_path / "original"
    write_events(old, original)
    before = {item.name: item.read_bytes() for item in old.iterdir()}
    target = tmp_path / "candidate"
    snapshot.write_candidate(target, receipt, events, old, native[0][0], authorized=True)
    assert notes._read_events(target, p["event_sha256"]) == events
    assert snapshot.verify_candidate(receipt, receipt["sha256"], target,
                                     (receipt, events), authorized=True) == receipt
    assert {item.name: item.read_bytes() for item in old.iterdir()} == before
    if os.name == "posix":
        assert target.stat().st_mode & 0o077 == 0
        assert all(item.stat().st_mode & 0o077 == 0 for item in target.iterdir())


def test_empty_original_journal_can_prepare_source_snapshot(native):
    args = arguments(native)
    receipt, events = snapshot.from_source_inspection(*args, authorized=True)
    p = receipt["payload"]
    assert p["preserved_event_count"] == 0
    assert p["event_count"] == p["appended_event_count"] == 1
    assert events[0]["payload"]["sequence"] == 1
    assert events[0]["payload"]["previous_event_sha256"] is None
    assert p["candidate_journal"]["payload"]["closed_task_count"] == 0


@pytest.mark.parametrize("field,replacement", [
    ("proposal_promoted", True), ("operator_must_review_before_promotion", False),
    ("expected_prior_journal_sha256", "f"*64), ("preserved_event_count", 99),
    ("proposed_head_sha256", "f"*64),
])
def test_snapshot_refuses_bad_source_proposal_before_replay(native, monkeypatch, field, replacement):
    args = list(arguments(native))
    forged = reseal(args[0], lambda p: p.update({field: replacement}))
    args[:2] = [forged, forged["sha256"]]
    monkeypatch.setattr(response, "verify", lambda *a, **k: pytest.fail("invalid proposal replayed"))
    with pytest.raises(ValueError):
        snapshot.from_source_inspection(*args, authorized=True)


def test_source_snapshot_requires_native_response_replay(native, monkeypatch):
    args = list(arguments(native))
    forged = reseal(args[0], lambda p: p.update(inspection_sha256="f"*64))
    args[:2] = [forged, forged["sha256"]]
    monkeypatch.setattr(notes, "extend", lambda *a, **k: pytest.fail("unverified proposal extended"))
    with pytest.raises(ValueError, match="does not reproduce"):
        snapshot.from_source_inspection(*args, authorized=True)


def test_source_snapshot_rejects_resealed_candidate_journal(native):
    args = list(arguments(native))
    forged = reseal(args[0], lambda p: p.update(proposed_journal_sha256="f"*64))
    args[:2] = [forged, forged["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        snapshot.from_source_inspection(*args, authorized=True)


def test_source_snapshot_requires_explicit_private_custody(native):
    args = arguments(native)
    with pytest.raises(ValueError, match="authorization"):
        snapshot.from_source_inspection(*args)


def test_source_snapshot_cli_preserves_input_directory(native, tmp_path, capsys):
    original = event_chain(native[2])
    inspection_inputs, flags, old = cli_inspection(native, tmp_path, original)
    capsys.readouterr()
    report = inspect.capture(*inspection_inputs, authorized=True)
    sealed = response.seal_response(report, report["sha256"], [row(report)], authorized=True)
    proposal = response.propose(sealed, sealed["sha256"], report, report["sha256"],
                                *inspection_inputs, authorized=True)
    journal = notes.capture(*inspection_inputs[4:], authorized=True)
    for name, value in (("inspection", report), ("response", sealed), ("proposal", proposal), ("journal", journal)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", value["sha256"]]
    candidate = tmp_path / "candidate"
    out = tmp_path / "snapshot.json"
    before = {item.name: item.read_bytes() for item in old.iterdir()}
    flags += ["--candidate-directory", str(candidate)]
    assert snapshot.main(["prepare-source", *flags, "--output", str(out)]) == 0
    receipt = gate.read_json(out)
    assert capsys.readouterr().out.strip() == receipt["sha256"]
    checked = tmp_path / "verified.json"
    assert snapshot.main(["verify-source", *flags, "--report", str(out), "--report-sha256",
                          receipt["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == receipt
    assert {item.name: item.read_bytes() for item in old.iterdir()} == before
    assert len(list(candidate.iterdir())) == len(original) + 1
    assert snapshot.main(["prepare-source", *flags, "--output", str(tmp_path / "other.json")]) == 2
    assert snapshot.main(["verify-source", *flags, "--report", str(out), "--report-sha256",
                          receipt["sha256"], "--output", str(candidate / "forbidden.json")]) == 2
    assert not (candidate / "forbidden.json").exists()
