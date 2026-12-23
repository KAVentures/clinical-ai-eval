"""Test proposed snapshot custody and actual replay without journal replacement."""
import copy
import os

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_review_batch as batch
from tools import issue160_private_review_handoff as handoff
from tools import issue160_private_review_notes as notes
from tools import issue160_private_review_snapshot as snapshot
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_private_review_notes import native, cli_files, write_events
from tests_unit.test_issue160_private_review_handoff import journal, ready, import_args
from tests_unit.test_issue160_private_review_batch import combined, roster, write_pairs


@pytest.fixture
def single(ready):
    inputs = import_args(ready)
    proposal = handoff.propose_import(*inputs, authorized=True)
    return (proposal, proposal["sha256"], *inputs)


@pytest.fixture
def multi(combined):
    proposal = batch.capture(*combined, authorized=True)
    return (proposal, proposal["sha256"], *combined)


def test_single_candidate_preserves_prefix_and_canonical_extension(single, journal):
    native, original, value = journal
    before = copy.deepcopy(original)
    receipt, events = snapshot.from_handoff(*single, authorized=True)
    p = receipt["payload"]
    assert p["proposal_schema"] == handoff.IMPORT
    assert p["proposal_sha256"] == single[1]
    assert p["prior_journal_sha256"] == value["sha256"]
    assert p["preserved_event_count"] == 3
    assert p["appended_event_count"] == 2
    assert p["event_count"] == 5
    assert p["event_sha256"] == [x["sha256"] for x in events]
    assert events[:3] == before
    assert events[3:] == single[0]["payload"]["proposed_events"]
    assert p["candidate_head_sha256"] == events[-1]["sha256"]
    assert p["candidate_journal_sha256"] == p["candidate_journal"]["sha256"]
    assert p["candidate_journal"]["payload"]["closed_task_count"] == 0
    assert p["operator_must_review_before_promotion"]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in snapshot.FLAGS)
    assert original == before


def test_batch_candidate_preserves_distinct_proposed_observations(multi, journal):
    _, original, _ = journal
    receipt, events = snapshot.from_batch(*multi, authorized=True)
    p = receipt["payload"]
    assert p["proposal_schema"] == batch.REPORT
    assert p["appended_event_count"] == 4
    assert p["event_count"] == 7
    assert events[:3] == original
    assert events[3:] == multi[0]["payload"]["proposed_events"]
    assert p["candidate_journal"]["payload"]["closed_task_count"] == 0


def test_snapshot_exact_new_directory_preserves_original_files(single, journal, tmp_path):
    native, original, value = journal
    old = tmp_path / "original"
    write_events(old, original)
    old_bytes = {p.name: p.read_bytes() for p in old.iterdir()}
    computed = snapshot.from_handoff(*single, authorized=True)
    receipt, events = computed
    target = tmp_path / "candidate"
    assert snapshot.write_candidate(target, receipt, events, old, native[0][0], authorized=True) == target
    assert {p.name: p.read_bytes() for p in old.iterdir()} == old_bytes
    assert set(p.name for p in target.iterdir()) == {"note-%05d.json" % i for i in range(1, 6)}
    assert notes._read_events(target, receipt["payload"]["event_sha256"]) == events
    assert snapshot.verify_candidate(receipt, receipt["sha256"], target, computed, authorized=True) == receipt
    if os.name == "posix":
        assert target.stat().st_mode & 0o077 == 0
        assert all(p.stat().st_mode & 0o077 == 0 for p in target.iterdir())


@pytest.mark.parametrize("kind", ["existing", "original", "inside_original", "inside_repo", "symlink"])
def test_snapshot_never_overwrites_or_writes_into_protected_roots(single, journal, tmp_path, kind):
    native, original, _ = journal
    old = tmp_path / "original"
    write_events(old, original)
    computed = snapshot.from_handoff(*single, authorized=True)
    if kind == "existing":
        target = tmp_path / "existing"
        target.mkdir()
    elif kind == "original":
        target = old
    elif kind == "inside_original":
        target = old / "candidate"
    elif kind == "inside_repo":
        target = native[0][0] / "candidate"
    else:
        target = tmp_path / "link"
        target.symlink_to(old, target_is_directory=True)
    with pytest.raises(ValueError):
        snapshot.write_candidate(target, *computed, old, native[0][0], authorized=True)
    assert len(list(old.iterdir())) == len(original)


def test_write_failure_removes_only_newly_created_files(single, journal, tmp_path, monkeypatch):
    _, original, _ = journal
    old = tmp_path / "original"
    write_events(old, original)
    original_bytes = {p.name: p.read_bytes() for p in old.iterdir()}
    computed = snapshot.from_handoff(*single, authorized=True)
    target = tmp_path / "candidate"
    real = gate.write_json

    def write(path, value):
        if path.name == "note-00003.json":
            raise OSError("synthetic disk failure")
        real(path, value)

    monkeypatch.setattr(gate, "write_json", write)
    with pytest.raises(OSError):
        snapshot.write_candidate(target, *computed, old, authorized=True)
    assert not target.exists()
    assert {p.name: p.read_bytes() for p in old.iterdir()} == original_bytes


@pytest.mark.parametrize("mode", ["altered", "missing", "extra", "reordered"])
def test_candidate_verification_refuses_changed_files(single, tmp_path, mode):
    computed = snapshot.from_handoff(*single, authorized=True)
    receipt, events = computed
    target = tmp_path / "candidate"
    snapshot.write_candidate(target, receipt, events, authorized=True)
    path = target / "note-00002.json"
    if mode == "missing":
        path.unlink()
    elif mode == "extra":
        gate.write_json(target / "unexpected.json", {})
    elif mode == "reordered":
        path.unlink()
        gate.write_json(path, events[0])
    else:
        path.unlink()
        gate.write_json(path, reseal(events[1], lambda p: p.update(note="Changed.")))
    with pytest.raises(ValueError):
        snapshot.verify_candidate(receipt, receipt["sha256"], target, computed, authorized=True)


def test_snapshot_rejects_resealed_proposal_before_writing(single):
    args = list(single)
    changed = reseal(args[0], lambda p: p.update(journal_mutated=True))
    args[:2] = [changed, changed["sha256"]]
    with pytest.raises(ValueError, match="authority"):
        snapshot.from_handoff(*args, authorized=True)


def test_snapshot_requires_full_proposal_replay_not_just_valid_event_chain(single, monkeypatch):
    args = list(single)
    changed = reseal(args[0], lambda p: p.update(response_sha256="f"*64))
    args[:2] = [changed, changed["sha256"]]
    monkeypatch.setattr(notes, "extend", lambda *a, **k: pytest.fail("unverified proposal extended"))
    with pytest.raises(ValueError, match="does not reproduce"):
        snapshot.from_handoff(*args, authorized=True)


def test_snapshot_requires_full_batch_replay(multi, monkeypatch):
    args = list(multi)
    changed = reseal(args[0], lambda p: p.update(affected_task_count=99))
    args[:2] = [changed, changed["sha256"]]
    monkeypatch.setattr(notes, "extend", lambda *a, **k: pytest.fail("unverified batch extended"))
    with pytest.raises(ValueError, match="does not reproduce"):
        snapshot.from_batch(*args, authorized=True)


def test_snapshot_requires_private_custody(single, multi, tmp_path):
    with pytest.raises(ValueError, match="authorization"):
        snapshot.from_handoff(*single)
    with pytest.raises(ValueError, match="authorization"):
        snapshot.from_batch(*multi)
    computed = snapshot.from_handoff(*single, authorized=True)
    with pytest.raises(ValueError, match="authorization"):
        snapshot.write_candidate(tmp_path / "candidate", *computed)
    assert not (tmp_path / "candidate").exists()


def test_candidate_write_refuses_mismatched_event_pins(single, tmp_path):
    receipt, events = snapshot.from_handoff(*single, authorized=True)
    events = list(reversed(events))
    target = tmp_path / "candidate"
    with pytest.raises(ValueError):
        snapshot.write_candidate(target, receipt, events, authorized=True)
    assert not target.exists()


def test_snapshot_receipt_cannot_claim_promotion(single, tmp_path):
    computed = snapshot.from_handoff(*single, authorized=True)
    receipt, events = computed
    target = tmp_path / "candidate"
    snapshot.write_candidate(target, receipt, events, authorized=True)
    forged = reseal(receipt, lambda p: p.update(journal_promoted=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        snapshot.verify_candidate(forged, forged["sha256"], target, computed, authorized=True)


def snapshot_flags(journal, proposal, tmp_path):
    native, original, value = journal
    flags, old = cli_files(native, tmp_path, original)
    for name, document in (("journal", value), ("proposal", proposal)):
        path = tmp_path / (name+".json")
        gate.write_json(path, document)
        flags += ["--" + name, str(path), "--" + name + "-sha256", document["sha256"]]
    target = tmp_path / "candidate"
    flags += ["--candidate-directory", str(target)]
    return flags, old, target


def test_cli_prepare_and_verify_handoff_snapshot(single, journal, tmp_path, capsys):
    flags, old, target = snapshot_flags(journal, single[0], tmp_path)
    for name, document in (("handoff", single[2]), ("response", single[4])):
        path = tmp_path / (name+".json")
        gate.write_json(path, document)
        flags += ["--" + name, str(path), "--" + name + "-sha256", document["sha256"]]
    output = tmp_path / "snapshot.json"
    assert snapshot.main(["prepare-handoff", *flags, "--output", str(output)]) == 0
    receipt = gate.read_json(output)
    checked = tmp_path / "verified.json"
    assert snapshot.main(["verify-handoff", *flags, "--report", str(output), "--report-sha256",
                          receipt["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == receipt
    assert len(list(old.iterdir())) == 3
    assert len(list(target.iterdir())) == 5
    assert snapshot.main(["prepare-handoff", *flags, "--output", str(tmp_path / "again.json")]) == 2
    assert "Collect a fresh provider observation." not in capsys.readouterr().out


def test_cli_prepare_and_verify_batch_snapshot(multi, journal, tmp_path):
    flags, old, target = snapshot_flags(journal, multi[0], tmp_path)
    plan_path = tmp_path / "batch-plan.json"
    gate.write_json(plan_path, multi[2])
    directory = tmp_path / "responses"
    write_pairs(directory, multi[6])
    flags += ["--batch-plan", str(plan_path), "--batch-plan-sha256", multi[3], "--responses", str(directory)]
    output = tmp_path / "snapshot.json"
    assert snapshot.main(["prepare-batch", *flags, "--output", str(output)]) == 0
    receipt = gate.read_json(output)
    checked = tmp_path / "verified.json"
    assert snapshot.main(["verify-batch", *flags, "--report", str(output), "--report-sha256",
                          receipt["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == receipt
    assert len(list(old.iterdir())) == 3
    assert len(list(target.iterdir())) == 7
    assert snapshot.main(["verify-batch", *flags, "--report", str(output), "--report-sha256",
                          receipt["sha256"], "--output", str(target / "extra.json")]) == 2
