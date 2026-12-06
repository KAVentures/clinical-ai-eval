"""Test batch proposal ordering and conflict preservation with real native fixtures."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_review_batch as batch
from tools import issue160_private_review_handoff as handoff
from tools import issue160_private_review_notes as notes
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_private_review_notes import native, event_chain, capture, capture_args, task, cli_files
from tests_unit.test_issue160_private_review_handoff import journal, ready, response_rows, seal


def pair(journal, selected, label, rows=None):
    native, events, value = journal
    h = handoff.capture(value, value["sha256"], selected, label,
                        capture_args(native, events), authorized=True)
    if rows is None:
        rows = response_rows(h)
    response = handoff.seal_response(h, h["sha256"], label, rows, authorized=True)
    return h, response


def roster(pairs):
    return [{"handoff_sha256": h["sha256"], "response_sha256": r["sha256"]} for h, r in pairs]


@pytest.fixture
def combined(journal):
    native, events, value = journal
    first = task(native[2], "dependency_branch")
    blocker = task(native[2], "reported_blocker")
    a = pair(journal, [first, blocker], "reviewer-c")
    b = pair(journal, [first, blocker], "reviewer-d", [{
        "task_id": first, "action": "observation", "note": "Additional review remains necessary.",
        "evidence_references": [], "responds_to_event_sha256": None,
    }, {
        "task_id": blocker, "action": "disagreement", "note": "The proposed next action needs discussion.",
        "evidence_references": [], "responds_to_event_sha256": events[2]["sha256"],
    }])
    pairs = [a, b]
    plan = batch.freeze(value, value["sha256"], roster(pairs), authorized=True)
    return plan, plan["sha256"], value, value["sha256"], pairs, capture_args(native, events)


def propose(args):
    return batch.capture(*args, authorized=True)


def test_batch_preserves_distinct_observations_and_exact_order(combined):
    plan, plan_pin, value, pin, pairs, inputs = combined
    original = copy.deepcopy(inputs[4])
    result = propose(combined)
    p = result["payload"]
    assert p["batch_plan_sha256"] == plan_pin
    assert p["journal_sha256"] == pin
    assert p["expected_prior_event_count"] == 3
    assert p["expected_prior_head_sha256"] == original[-1]["sha256"]
    assert p["expected_prior_event_sha256"] == [x["sha256"] for x in original]
    assert p["response_count"] == 2
    assert p["proposed_event_count"] == 4
    assert p["affected_task_count"] == 2
    assert p["shared_task_count"] == 2
    events = p["proposed_events"]
    assert [x["payload"]["sequence"] for x in events] == [4, 5, 6, 7]
    assert [x["payload"]["reviewer_label"] for x in events] == ["reviewer-c"]*2 + ["reviewer-d"]*2
    assert [x["payload"]["previous_event_sha256"] for x in events] == [
        original[-1]["sha256"], *[x["sha256"] for x in events[:-1]]]
    assert p["proposed_head_sha256"] == events[-1]["sha256"]
    assert p["ordered_response_summaries"][0]["first_proposed_sequence"] == 4
    assert p["ordered_response_summaries"][0]["last_proposed_sequence"] == 5
    assert p["ordered_response_summaries"][1]["first_proposed_sequence"] == 6
    assert p["ordered_response_summaries"][1]["last_proposed_sequence"] == 7
    assert all(row["more_than_one_response"] for row in p["affected_tasks"])
    assert all(row["self_declared_reviewer_labels"] == ["reviewer-c", "reviewer-d"] for row in p["affected_tasks"])
    assert sum(row["proposed_disagreement_count"] for row in p["affected_tasks"]) == 2
    assert p["operator_must_review_before_append"]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in batch.FLAGS)
    assert inputs[4] == original
    assert batch.verify(result, result["sha256"], *combined, authorized=True) == result


def test_batch_proposal_is_valid_append_only_suffix(combined, journal):
    native, old, value = journal
    result = propose(combined)
    events = [*old, *result["payload"]["proposed_events"]]
    extension = notes.extend(value, value["sha256"], *capture_args(native, events), authorized=True)
    p = extension["payload"]
    assert p["preserved_event_count"] == 3
    assert p["appended_event_count"] == 4
    assert p["current_notes"]["payload"]["closed_task_count"] == 0


def test_batch_order_changes_commitment_not_claimed_chronology(combined):
    changed = list(combined)
    changed[4] = list(reversed(changed[4]))
    plan = batch.freeze(changed[2], changed[3], roster(changed[4]), authorized=True)
    changed[0:2] = [plan, plan["sha256"]]
    result = propose(changed)["payload"]
    assert [e["payload"]["reviewer_label"] for e in result["proposed_events"]] == ["reviewer-d"]*2 + ["reviewer-c"]*2
    assert not result["response_order_authenticated"]
    assert result["proposed_head_sha256"] != propose(combined)["payload"]["proposed_head_sha256"]


def test_native_replay_only_once_after_all_pairs_preflighted(combined, monkeypatch):
    original = notes.verify
    calls = []

    def spy(*args, **kwargs):
        calls.append(args[1])
        return original(*args, **kwargs)

    monkeypatch.setattr(notes, "verify", spy)
    propose(combined)
    assert calls == [combined[3]]


@pytest.mark.parametrize("field", ["handoff_sha256", "response_sha256"])
def test_duplicate_batch_commitment_rejected(combined, field):
    rows = roster(combined[4])
    rows[1][field] = rows[0][field]
    with pytest.raises(ValueError, match="duplicate handoff or response"):
        batch.freeze(combined[2], combined[3], rows, authorized=True)


@pytest.mark.parametrize("mode", ["reorder", "missing", "extra", "wrong_handoff_pin", "wrong_response_pin",
                                  "wrong_plan_pin", "wrong_journal_pin", "malformed_pair"])
def test_invalid_pairs_refused_before_any_native_replay(combined, monkeypatch, mode):
    args = list(combined)
    args[4] = list(args[4])
    if mode == "reorder":
        args[4].reverse()
    elif mode == "missing":
        args[4].pop()
    elif mode == "extra":
        args[4].append(args[4][0])
    elif mode == "wrong_plan_pin":
        args[1] = "f"*64
    elif mode == "wrong_journal_pin":
        args[3] = "f"*64
    elif mode == "malformed_pair":
        args[4][0] = [args[4][0][0]]
    else:
        records = roster(args[4])
        records[1]["handoff_sha256" if mode == "wrong_handoff_pin" else "response_sha256"] = "f"*64
        plan = batch.freeze(args[2], args[3], records, authorized=True)
        args[0:2] = [plan, plan["sha256"]]
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("invalid batch replayed"))
    with pytest.raises(ValueError):
        propose(args)


def test_batch_refuses_concurrently_advanced_journal(combined, journal, monkeypatch):
    native, _, _ = journal
    events = event_chain(native[2])
    advanced = capture(native, events)
    args = list(combined)
    args[2:4] = [advanced, advanced["sha256"]]
    args[5] = capture_args(native, events)
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("stale batch replayed"))
    with pytest.raises(ValueError, match="batch plan differs"):
        propose(args)


def test_response_from_other_journal_refused_even_under_new_batch_plan(combined, journal, monkeypatch):
    native, _, _ = journal
    events = event_chain(native[2])
    advanced = capture(native, events)
    args = list(combined)
    args[2:4] = [advanced, advanced["sha256"]]
    plan = batch.freeze(advanced, advanced["sha256"], roster(args[4]), authorized=True)
    args[0:2] = [plan, plan["sha256"]]
    args[5] = capture_args(native, events)
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("stale handoff replayed"))
    with pytest.raises(ValueError, match="another journal"):
        propose(args)


def test_batch_refuses_resealed_handoff_projection(combined, monkeypatch):
    args = list(combined)
    pairs = list(args[4])
    h, response = pairs[1]
    changed = reseal(h, lambda p: p["selected_tasks"][0].update(role_proposed="changed"))
    r = handoff.seal_response(changed, changed["sha256"], response["payload"]["reviewer_label"],
                              response["payload"]["observations"], authorized=True)
    pairs[1] = changed, r
    plan = batch.freeze(args[2], args[3], roster(pairs), authorized=True)
    args[0:2] = [plan, plan["sha256"]]
    args[4] = pairs
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("forged handoff replayed"))
    with pytest.raises(ValueError, match="handoff does not reproduce"):
        propose(args)


def test_batch_preserves_same_observation_from_distinct_labels(journal):
    native, events, value = journal
    selected = [task(native[2], "dependency_branch"), task(native[2], "reported_blocker")]
    a = pair(journal, selected, "reviewer-c")
    b = pair(journal, selected, "reviewer-d")
    pairs = [a, b]
    plan = batch.freeze(value, value["sha256"], roster(pairs), authorized=True)
    p = propose((plan, plan["sha256"], value, value["sha256"], pairs, capture_args(native, events)))["payload"]
    assert p["proposed_event_count"] == 4
    assert not p["reviewer_independence_established"]
    assert not p["reviewer_disagreement_resolved"]


def test_duplicate_observation_from_same_label_across_handoffs_is_refused(journal):
    native, events, value = journal
    first = task(native[2], "dependency_branch")
    blocker = task(native[2], "reported_blocker")
    a = pair(journal, [first, blocker], "reviewer-c")
    b = pair(journal, [blocker, first], "reviewer-c", a[1]["payload"]["observations"])
    pairs = [a, b]
    plan = batch.freeze(value, value["sha256"], roster(pairs), authorized=True)
    with pytest.raises(ValueError, match="duplicate proposed observation"):
        propose((plan, plan["sha256"], value, value["sha256"], pairs, capture_args(native, events)))


@pytest.mark.parametrize("name,value", [("MAX_RESPONSES", 1), ("MAX_OBSERVATIONS", 1), ("MAX_INPUT_BYTES", 1)])
def test_batch_limits_refused_before_replay(combined, monkeypatch, name, value):
    monkeypatch.setattr(batch, name, value)
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("oversized batch replayed"))
    with pytest.raises(ValueError):
        propose(combined)


def test_note_budget_preserved(combined, monkeypatch):
    monkeypatch.setattr(notes, "MAX_EVENTS", 6)
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("oversized journal replayed"))
    with pytest.raises(ValueError, match="budget exceeded"):
        propose(combined)


def test_batch_custody_required(combined, monkeypatch):
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("unapproved replay"))
    with pytest.raises(ValueError, match="authorization"):
        batch.capture(*combined)
    with pytest.raises(ValueError, match="authorization"):
        batch.freeze(combined[2], combined[3], roster(combined[4]))


def test_resealed_batch_cannot_claim_accepted_response(combined):
    value = propose(combined)
    bad = reseal(value, lambda p: p.update(responses_accepted=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        batch.verify(bad, bad["sha256"], *combined, authorized=True)


def write_pairs(directory, pairs):
    directory.mkdir()
    for i, (h, r) in enumerate(pairs, 1):
        gate.write_json(directory / ("handoff-%03d.json" % i), h)
        gate.write_json(directory / ("response-%03d.json" % i), r)


@pytest.mark.parametrize("mode", ["extra", "missing", "symlink", "directory", "noncanonical"])
def test_batch_directory_exact_roster(combined, tmp_path, mode):
    directory = tmp_path / "responses"
    write_pairs(directory, combined[4])
    path = directory / "response-002.json"
    if mode == "extra":
        gate.write_json(directory / "notes.json", {})
    elif mode == "missing":
        path.unlink()
    elif mode == "symlink":
        path.unlink()
        path.symlink_to(directory / "response-001.json")
    elif mode == "directory":
        path.unlink()
        path.mkdir()
    else:
        path.rename(directory / "response-2.json")
    with pytest.raises(ValueError):
        batch._pairs(directory, *combined[:4])


def test_batch_cli_freeze_capture_verify_without_mutation(combined, journal, tmp_path, capsys):
    native, events, value = journal
    flags, note_dir = cli_files(native, tmp_path, events)
    journal_path = tmp_path / "journal.json"
    roster_path = tmp_path / "responses.json"
    plan_path = tmp_path / "batch-plan.json"
    gate.write_json(journal_path, value)
    gate.write_json(roster_path, roster(combined[4]))
    journal_flags = ["--journal", str(journal_path), "--journal-sha256", value["sha256"]]
    assert batch.main(["freeze", *journal_flags, "--response-roster", str(roster_path),
                       "--confirm-private-custody", "--output", str(plan_path)]) == 0
    assert gate.read_json(plan_path) == combined[0]
    directory = tmp_path / "responses"
    write_pairs(directory, combined[4])
    flags += [*journal_flags, "--batch-plan", str(plan_path), "--batch-plan-sha256",
              combined[1], "--responses", str(directory)]
    out = tmp_path / "proposal.json"
    assert batch.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == propose(combined)
    checked = tmp_path / "verified.json"
    assert batch.main(["verify", *flags, "--report", str(out), "--report-sha256",
                       result["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    assert len(list(note_dir.iterdir())) == len(events)
    for refused in (out, note_dir / "forbidden.json", directory / "forbidden.json"):
        assert batch.main(["capture", *flags, "--output", str(refused)]) == 2
    assert "Additional review remains necessary." not in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["extra", "removed", "identical_replacement", "changed"])
def test_response_batch_rejects_mutation_after_last_member(combined, tmp_path, monkeypatch, mode):
    root = tmp_path / "responses"
    write_pairs(root, combined[4])
    original = batch.bundle._read_regular
    reads = []

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == 2 * len(combined[4]):
            victim = root / "handoff-001.json"
            if mode == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif mode == "removed":
                victim.unlink()
            elif mode == "identical_replacement":
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
            else:
                victim.write_bytes(victim.read_bytes() + b" ")
        return raw

    monkeypatch.setattr(batch.bundle, "_read_regular", mutate)
    with pytest.raises(ValueError):
        batch._pairs(root, *combined[:4])
    assert len(reads) == 2 * len(combined[4])


def test_response_batch_enforces_budget_on_actual_reads(combined, tmp_path, monkeypatch):
    root = tmp_path / "responses"
    write_pairs(root, combined[4])
    total = sum(path.stat().st_size for path in root.iterdir())
    assert batch._pairs(root, *combined[:4]) == combined[4]
    monkeypatch.setattr(batch, "MAX_INPUT_BYTES", total)
    assert batch._pairs(root, *combined[:4]) == combined[4]
    monkeypatch.setattr(batch, "MAX_INPUT_BYTES", total - 1)
    with pytest.raises(ValueError):
        batch._pairs(root, *combined[:4])
