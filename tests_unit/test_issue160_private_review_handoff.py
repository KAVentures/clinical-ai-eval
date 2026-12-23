"""Synthetic tests for scoped handoffs and proposed imports."""
import copy

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_review_handoff as handoff
from tools import issue160_private_review_notes as notes
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_private_review_notes import (
    native, event_chain, capture, capture_args, task, note, cli_files,
)


@pytest.fixture
def journal(native):
    events = event_chain(native[2])[:3]
    value = capture(native, events)
    return native, events, value


@pytest.fixture
def ready(journal):
    native, events, value = journal
    selected = [task(native[2], "dependency_branch"), task(native[2], "reported_blocker")]
    args = (value, value["sha256"], selected, "reviewer-c", capture_args(native, events))
    receipt = handoff.capture(*args, authorized=True)
    return args, receipt


def response_rows(receipt):
    tasks = receipt["payload"]["selected_tasks"]
    return [
        {"task_id": tasks[0]["task_id"], "action": "disagreement",
         "note": "The original observation needs independent corroboration.",
         "evidence_references": [{"kind": "reviewer_document", "sha256": "a"*64}],
         "responds_to_event_sha256": tasks[0]["active_note_sha256"][0]},
        {"task_id": tasks[1]["task_id"], "action": "followup_requested",
         "note": "Collect a fresh provider observation.", "evidence_references": [],
         "responds_to_event_sha256": None},
    ]


def seal(receipt, rows=None, reviewer="reviewer-c"):
    return handoff.seal_response(receipt, receipt["sha256"], reviewer,
                                 response_rows(receipt) if rows is None else rows, authorized=True)


def import_args(ready):
    args, receipt = ready
    response = seal(receipt)
    return (receipt, receipt["sha256"], response, response["sha256"], args[0], args[1], args[4])


def test_handoff_projects_selected_tasks_without_note_bodies_or_labels(ready, journal):
    args, receipt = ready
    p = receipt["payload"]
    native, events, original = journal
    assert p["selected_task_ids"] == args[2]
    assert p["selected_task_count"] == 2
    assert p["unselected_task_count"] == original["payload"]["task_count"] - 2
    assert p["journal_event_count"] == len(events)
    assert p["journal_head_sha256"] == events[-1]["sha256"]
    assert p["journal_sha256"] == original["sha256"]
    assert p["plan_sha256"] == native[2]["sha256"]
    assert p["intended_reviewer_label"] == "reviewer-c"
    assert p["private_custody_required"]
    assert p["independent_review_required"]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in handoff.FLAGS)
    for row in p["selected_tasks"]:
        assert "self_declared_reviewer_labels" not in row
        assert "note_sha256" not in row
        assert "withdrawn_note_sha256" not in row
        assert "note" not in row
    for event in events:
        assert event["payload"]["note"] not in str(receipt)
    assert "reviewer-a" not in str(receipt) and "reviewer-b" not in str(receipt)
    assert handoff.verify(receipt, receipt["sha256"], *args, authorized=True) == receipt


def test_selected_order_is_explicit(ready):
    args, receipt = ready
    altered = list(args)
    altered[2] = list(reversed(altered[2]))
    other = handoff.capture(*altered, authorized=True)
    assert other["payload"]["selected_task_ids"] == altered[2]
    assert other["sha256"] != receipt["sha256"]


@pytest.mark.parametrize("selection", [[], ["bad"], ["f"*64], "f"*64, None])
def test_bad_selection_rejected_before_native_replay(ready, monkeypatch, selection):
    args, _ = ready
    changed = list(args)
    changed[2] = selection
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("invalid selection replayed"))
    with pytest.raises(ValueError):
        handoff.capture(*changed, authorized=True)


def test_duplicate_selection_refused(ready):
    args, _ = ready
    changed = list(args)
    changed[2] = [args[2][0], args[2][0]]
    with pytest.raises(ValueError, match="duplicate selected"):
        handoff.capture(*changed, authorized=True)


def test_selection_limit(ready, monkeypatch):
    args, _ = ready
    monkeypatch.setattr(handoff, "MAX_SELECTED", 1)
    with pytest.raises(ValueError, match="bounded explicit"):
        handoff.capture(*args, authorized=True)


def test_private_authorization_before_journal_replay(ready, monkeypatch):
    args, receipt = ready
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("unauthorized replay"))
    with pytest.raises(ValueError, match="authorization"):
        handoff.capture(*args)
    with pytest.raises(ValueError, match="authorization"):
        handoff.seal_response(receipt, receipt["sha256"], "reviewer-c", response_rows(receipt))


def test_handoff_requires_replayed_journal_not_resealed_summary(ready):
    args, _ = ready
    changed = list(args)
    forged = reseal(args[0], lambda p: p.update(tasks_with_active_notes=99))
    changed[0:2] = [forged, forged["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        handoff.capture(*changed, authorized=True)


def test_forged_journal_authority_refused(ready, monkeypatch):
    args, _ = ready
    changed = list(args)
    forged = reseal(args[0], lambda p: p.update(reviewer_identity_authenticated=True))
    changed[0:2] = [forged, forged["sha256"]]
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("authority-bearing journal replayed"))
    with pytest.raises(ValueError, match="authority"):
        handoff.capture(*changed, authorized=True)


def test_response_has_exact_recipient_scope_and_no_authentication(ready):
    _, receipt = ready
    value = seal(receipt)
    p = value["payload"]
    assert p["handoff_sha256"] == receipt["sha256"]
    assert p["journal_sha256"] == receipt["payload"]["journal_sha256"]
    assert p["plan_sha256"] == receipt["payload"]["plan_sha256"]
    assert p["reviewer_label"] == "reviewer-c"
    assert p["observation_count"] == 2
    assert p["private_custody_required"]
    assert not p["response_author_authenticated"]
    assert not p["proposal_accepted"]


@pytest.mark.parametrize("reviewer", ["reviewer-a", "", "a/b", None])
def test_response_label_must_match_handoff(ready, reviewer):
    _, receipt = ready
    with pytest.raises(ValueError):
        seal(receipt, reviewer=reviewer)


@pytest.mark.parametrize("action", ["withdrawal", "approved", "closed", "resolved", "deploy", "safe"])
def test_response_cannot_withdraw_or_grant_authority(ready, action):
    _, receipt = ready
    rows = response_rows(receipt)
    rows[0]["action"] = action
    with pytest.raises(ValueError, match="unsupported response action"):
        seal(receipt, rows)


@pytest.mark.parametrize("mode", ["unselected", "wrong_prior", "cross_task", "missing_prior",
                                  "duplicate", "extra_field", "bad_text", "bad_evidence"])
def test_invalid_response_subjects_refused(ready, mode):
    _, receipt = ready
    rows = response_rows(receipt)
    if mode == "unselected":
        rows[0]["task_id"] = "f"*64
    elif mode == "wrong_prior":
        rows[0]["responds_to_event_sha256"] = "f"*64
    elif mode == "cross_task":
        rows[0]["responds_to_event_sha256"] = receipt["payload"]["selected_tasks"][1]["active_note_sha256"][0]
    elif mode == "missing_prior":
        rows[0]["responds_to_event_sha256"] = None
    elif mode == "duplicate":
        rows.append(copy.deepcopy(rows[0]))
    elif mode == "extra_field":
        rows[0]["approved"] = True
    elif mode == "bad_text":
        rows[0]["note"] = "contains \x00"
    else:
        rows[0]["evidence_references"] = [{"kind": "test_observation", "sha256": "bad"}]
    with pytest.raises(ValueError):
        seal(receipt, rows)


def test_response_to_withdrawn_note_is_refused(native):
    events = event_chain(native[2])
    journal = capture(native, events)
    selected = [task(native[2], "dependency_branch")]
    receipt = handoff.capture(journal, journal["sha256"], selected, "reviewer-c",
                              capture_args(native, events), authorized=True)
    rows = [{"task_id": selected[0], "action": "disagreement", "note": "Synthetic disagreement.",
             "evidence_references": [], "responds_to_event_sha256": events[0]["sha256"]}]
    assert events[0]["sha256"] not in receipt["payload"]["selected_tasks"][0]["active_note_sha256"]
    with pytest.raises(ValueError, match="unavailable or cross-task"):
        seal(receipt, rows)


def test_response_budget(ready, monkeypatch):
    _, receipt = ready
    monkeypatch.setattr(handoff, "MAX_RESPONSES", 1)
    with pytest.raises(ValueError, match="bounded response"):
        seal(receipt)


def test_proposed_import_is_exact_valid_suffix_without_mutating_journal(ready, journal):
    args = import_args(ready)
    native, events, original = journal
    old_events = copy.deepcopy(events)
    old_journal = copy.deepcopy(original)
    result = handoff.propose_import(*args, authorized=True)
    p = result["payload"]
    assert p["expected_prior_event_count"] == len(events)
    assert p["expected_prior_head_sha256"] == events[-1]["sha256"]
    assert p["expected_prior_event_sha256"] == [event["sha256"] for event in events]
    assert p["proposed_event_count"] == 2
    assert p["proposed_event_sha256"] == [e["sha256"] for e in p["proposed_events"]]
    first, last = p["proposed_events"]
    assert first["payload"]["sequence"] == 4
    assert first["payload"]["previous_event_sha256"] == events[-1]["sha256"]
    assert last["payload"]["sequence"] == 5
    assert last["payload"]["previous_event_sha256"] == first["sha256"]
    assert p["proposed_head_sha256"] == last["sha256"]
    assert all(e["payload"]["reviewer_label"] == "reviewer-c" for e in p["proposed_events"])
    assert p["operator_must_review_before_append"]
    assert all(p[k] is False for k in handoff.FLAGS)
    assert events == old_events and original == old_journal
    assert handoff.verify_import(result, result["sha256"], *args, authorized=True) == result
    # The proposed suffix can be independently accepted by the canonical
    # journal extension procedure, but this operation is separate.
    combined = [*events, *p["proposed_events"]]
    extended = notes.extend(original, original["sha256"], *capture_args(native, combined), authorized=True)
    assert extended["payload"]["appended_event_count"] == 2
    assert extended["payload"]["current_notes"]["payload"]["closed_task_count"] == 0


def test_import_refuses_concurrent_journal_advance_before_replay(ready, journal, monkeypatch):
    native, _, _ = journal
    args = list(import_args(ready))
    events = event_chain(native[2])
    advanced = capture(native, events)
    args[4:7] = [advanced, advanced["sha256"], capture_args(native, events)]
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("stale handoff replayed"))
    with pytest.raises(ValueError, match="journal advanced"):
        handoff.propose_import(*args, authorized=True)


@pytest.mark.parametrize("position", [1, 3, 5])
def test_bad_independent_pin_refused_before_replay(ready, monkeypatch, position):
    args = list(import_args(ready))
    args[position] = "f"*64
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("bad pin replayed"))
    with pytest.raises(ValueError):
        handoff.propose_import(*args, authorized=True)


def test_resealed_response_cannot_claim_acceptance(ready, monkeypatch):
    args = list(import_args(ready))
    changed = reseal(args[2], lambda p: p.update(proposal_accepted=True))
    args[2:4] = [changed, changed["sha256"]]
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("forged response replayed"))
    with pytest.raises(ValueError, match="response does not reproduce"):
        handoff.propose_import(*args, authorized=True)


def test_import_rejects_resealed_handoff_selection(ready):
    args, receipt = ready
    def edit(p):
        p["selected_tasks"][0]["role_proposed"] = "changed role"
    changed = reseal(receipt, edit)
    response = seal(changed)
    with pytest.raises(ValueError, match="handoff does not reproduce"):
        handoff.propose_import(changed, changed["sha256"], response, response["sha256"],
                               args[0], args[1], args[4], authorized=True)


def test_import_rejects_journal_budget_overrun(ready, monkeypatch):
    args = import_args(ready)
    monkeypatch.setattr(notes, "MAX_EVENTS", 4)
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("oversized import replayed"))
    with pytest.raises(ValueError, match="exceed journal budget"):
        handoff.propose_import(*args, authorized=True)


def test_import_cannot_be_resealed_to_claim_journal_mutation(ready):
    args = import_args(ready)
    result = handoff.propose_import(*args, authorized=True)
    changed = reseal(result, lambda p: p.update(journal_mutated=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        handoff.verify_import(changed, changed["sha256"], *args, authorized=True)


def test_cli_handoff_response_and_import(ready, journal, tmp_path, capsys):
    native, events, original = journal
    args, receipt = ready
    flags, directory = cli_files(native, tmp_path, events)
    journal_path = tmp_path / "journal.json"
    gate.write_json(journal_path, original)
    flags += ["--journal", str(journal_path), "--journal-sha256", original["sha256"]]
    selected = tmp_path / "selected.json"
    gate.write_json(selected, args[2])
    select_flags = ["--selected-task-ids", str(selected), "--reviewer-label", args[3]]
    target = tmp_path / "handoff.json"
    assert handoff.main(["capture", *flags, *select_flags, "--output", str(target)]) == 0
    assert gate.read_json(target) == receipt
    verified = tmp_path / "handoff-verified.json"
    assert handoff.main(["verify", *flags, *select_flags, "--report", str(target),
                         "--report-sha256", receipt["sha256"], "--output", str(verified)]) == 0
    observations = tmp_path / "observations.json"
    gate.write_json(observations, response_rows(receipt))
    response_path = tmp_path / "response.json"
    assert handoff.main(["seal-response", "--handoff", str(target), "--handoff-sha256",
                         receipt["sha256"], "--reviewer-label", args[3], "--observations",
                         str(observations), "--confirm-private-custody", "--output",
                         str(response_path)]) == 0
    response = gate.read_json(response_path)
    assert response == seal(receipt)
    import_flags = ["--handoff", str(target), "--handoff-sha256", receipt["sha256"],
                    "--response", str(response_path), "--response-sha256", response["sha256"]]
    output = tmp_path / "proposed.json"
    assert handoff.main(["propose-import", *flags, *import_flags, "--output", str(output)]) == 0
    result = gate.read_json(output)
    assert result == handoff.propose_import(*import_args(ready), authorized=True)
    replayed = tmp_path / "proposed-verified.json"
    assert handoff.main(["verify-import", *flags, *import_flags, "--report", str(output),
                         "--report-sha256", result["sha256"], "--output", str(replayed)]) == 0
    assert gate.read_json(replayed) == result
    assert set(p.name for p in directory.iterdir()) == {"note-%05d.json" % i for i in range(1, 4)}
    for refused in (output, directory / "forbidden.json", native[0][0] / "forbidden.json"):
        assert handoff.main(["propose-import", *flags, *import_flags, "--output", str(refused)]) == 2
    assert "Collect a fresh provider observation." not in capsys.readouterr().out



@pytest.mark.parametrize("mode", [
    "unknown_field", "bad_identity", "boolean_count", "missing_head", "empty_with_head",
    "unlisted_task", "extra_task_field", "bad_task_kind", "bad_context",
    "duplicate_active_note", "wrong_active_count", "excess_disagreement",
    "excess_subtype_sum", "negative_unselected_count", "changed_limitations",
])
def test_recipient_side_handoff_shape_refuses_malformed_independent_input(ready, mode):
    _, receipt = ready

    def change(p):
        row = p["selected_tasks"][0]
        if mode == "unknown_field":
            p["unrelated_private_data"] = "not allowed"
        elif mode == "bad_identity":
            p["identity"]["head_sha"] = "HEAD"
        elif mode == "boolean_count":
            p["journal_event_count"] = True
        elif mode == "missing_head":
            p["journal_head_sha256"] = None
        elif mode == "empty_with_head":
            p["journal_event_count"] = 0
        elif mode == "unlisted_task":
            row["task_id"] = "f"*64
        elif mode == "extra_task_field":
            row["note_body"] = "must not appear in handoff"
        elif mode == "bad_task_kind":
            row["kind"] = "approval"
        elif mode == "bad_context":
            row["source_context_sha256"] = "HEAD"
        elif mode == "duplicate_active_note":
            row["active_note_sha256"].append(row["active_note_sha256"][0])
            row["active_note_count"] += 1
        elif mode == "wrong_active_count":
            row["active_note_count"] = 999
        elif mode == "excess_disagreement":
            row["active_disagreement_count"] = 999
        elif mode == "excess_subtype_sum":
            row["active_disagreement_count"] = len(row["active_note_sha256"])
            row["active_followup_count"] = len(row["active_note_sha256"])
        elif mode == "negative_unselected_count":
            p["unselected_task_count"] = -1
        else:
            p["limitations"] = []
    bad = reseal(receipt, change)
    with pytest.raises(ValueError):
        handoff.seal_response(bad, bad["sha256"], "reviewer-c",
                              response_rows(receipt), authorized=True)


def test_empty_journal_handoff_accepts_observation_but_not_disagreement(native):
    journal = capture(native, [])
    ident = task(native[2], "dependency_branch")
    receipt = handoff.capture(journal, journal["sha256"], [ident], "reviewer-c",
                              capture_args(native, []), authorized=True)
    assert receipt["payload"]["journal_head_sha256"] is None
    assert receipt["payload"]["journal_event_count"] == 0
    row = {"task_id": ident, "action": "observation", "note": "Synthetic initial observation.",
           "evidence_references": [], "responds_to_event_sha256": None}
    result = seal(receipt, [row])
    assert result["payload"]["observation_count"] == 1
    row["action"] = "disagreement"
    with pytest.raises(ValueError, match="requires an active prior note"):
        seal(receipt, [row])
