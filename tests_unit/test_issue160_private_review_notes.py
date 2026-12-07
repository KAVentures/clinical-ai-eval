"""Manual note custody tests, with synthetic native evidence and reviewer labels."""
import copy
from pathlib import Path

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_integration_review_brief as brief
from tools import issue160_native_provider_review as review
from tools import issue160_private_review_notes as notes
from tools import issue160_source_review_packets as packets
from tests_unit.test_issue160_combined_candidate_evidence import prepare, prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_native_provider_review import inputs


@pytest.fixture
def native(prepared):
    args = inputs(prepared, new_open=True)
    value = review.capture(*args, authorized=True)
    plan = notes.freeze(value, value["sha256"], authorized=True)
    return args, value, plan


def note(plan, task, sequence=1, previous=None, reviewer="reviewer-a",
         action="observation", text="Review of synthetic evidence.", evidence=None,
         responds_to=None):
    return notes.make_note(
        plan["sha256"], task, sequence, previous, reviewer, action, text,
        [] if evidence is None else evidence, responds_to=responds_to)


def task(plan, kind, index=0):
    return [row["task_id"] for row in plan["payload"]["tasks"] if row["kind"] == kind][index]


def event_chain(plan):
    first_task = task(plan, "dependency_branch")
    blocker = task(plan, "reported_blocker")
    a = note(plan, first_task, evidence=[{"kind": "reviewer_document", "sha256": "a"*64}])
    b = note(plan, first_task, 2, a["sha256"], reviewer="reviewer-b",
             action="disagreement", text="Independent assessment still needed.", responds_to=a["sha256"])
    c = note(plan, blocker, 3, b["sha256"], action="followup_requested",
             text="Obtain a new independently retained provider observation.")
    d = note(plan, first_task, 4, c["sha256"], action="withdrawal",
             text="Earlier observation withdrawn; keep historical record.", responds_to=a["sha256"])
    return [a, b, c, d]


def capture_args(native, events):
    args, value, plan = native
    return (plan, plan["sha256"], value, value["sha256"], events,
            [event["sha256"] for event in events], args)


def capture(native, events):
    return notes.capture(*capture_args(native, events), authorized=True)


def by_id(value, task_id):
    return next(row for row in value["payload"]["task_notes"] if row["task_id"] == task_id)


def test_freeze_exact_review_scope_and_denominators(native):
    _, value, plan = native
    p = plan["payload"]
    assert p["native_provider_review_sha256"] == value["sha256"]
    assert p["identity"] == value["payload"]["identity"]
    assert p["combined_observation_sha256"] == value["payload"]["combined_observation_sha256"]
    assert p["provider_observation_sha256"] == value["payload"]["provider_observation_sha256"]
    assert p["task_count"] == len(p["tasks"])
    assert len({row["task_id"] for row in p["tasks"]}) == p["task_count"]
    assert len([row for row in p["tasks"] if row["kind"] == "dependency_branch"]) == 2
    assert len([row for row in p["tasks"] if row["kind"] == "reported_blocker"]) == 1
    assert len([row for row in p["tasks"] if row["kind"] == "independent_review"]) == 5
    assert all(row["independent_review_required"] for row in p["tasks"])
    assert p["private_custody_required"]
    assert notes.freeze(value, value["sha256"], authorized=True) == plan


def test_freeze_preserves_exact_source_and_provider_subjects(native):
    _, value, plan = native
    p = plan["payload"]
    packet = value["payload"]["derived_source_packet"]["payload"]
    source_rows = {row["dependency_pr"]: row for row in packet["branch_review_packets"]}
    for row in p["tasks"]:
        if row["kind"] != "dependency_branch":
            continue
        subject = row["subject"]
        source = source_rows[subject["dependency_pr"]]
        assert subject["head_commit"] == source["head_commit"]
        assert subject["fork_commit"] == source["fork_commit"]
        assert subject["source_task_id"] == source["branch_review_task_id"]
        assert row["source_context_sha256"] == gate.digest(source)
    blocker = next(row for row in p["tasks"] if row["kind"] == "reported_blocker")
    assert blocker["subject"] == {"origin": "provider_metadata", "label": "unclassified_open_pr:999"}


def test_task_ids_bound_to_exact_review_receipt(native):
    _, value, plan = native
    first = plan["payload"]["tasks"][0]
    a = notes._task(value["sha256"], first["kind"], first["subject"], first["role_proposed"],
                    context_sha256=first["source_context_sha256"])
    b = notes._task("f"*64, first["kind"], first["subject"], first["role_proposed"],
                    context_sha256=first["source_context_sha256"])
    assert a == first
    assert a["task_id"] != b["task_id"]


def test_capture_empty_notes_does_not_close_any_task(native):
    args, _, plan = native
    result = capture(native, [])
    p = result["payload"]
    assert p["event_count"] == 0
    assert p["last_event_sha256"] is None
    assert p["tasks_with_active_notes"] == 0
    assert p["tasks_without_active_notes"] == plan["payload"]["task_count"]
    assert p["reported_blocker_count"] == 1
    assert p["closed_task_count"] == 0
    assert p["closed_requirement_count"] == 0
    assert p["native_provider_review_replayed"]
    assert p["independent_review_required"]
    assert all(row["manual_note_state"] == "no_notes" and not row["task_closed"] for row in p["task_notes"])
    assert all(p[key] is False for key in notes.FLAGS)
    assert git(args[0], "status", "--porcelain") == ""


def test_full_note_chain_preserves_conflict_and_withdrawal(native):
    _, _, plan = native
    events = event_chain(plan)
    value = capture(native, events)
    p = value["payload"]
    assert p["event_count"] == 4
    assert p["event_sha256"] == [event["sha256"] for event in events]
    assert p["last_event_sha256"] == events[-1]["sha256"]
    assert p["tasks_with_active_notes"] == 2
    assert p["tasks_with_active_disagreement"] == 1
    assert p["withdrawals"] == [{"withdrawn_event_sha256": events[0]["sha256"],
                                  "withdrawal_event_sha256": events[3]["sha256"]}]
    row = by_id(value, task(plan, "dependency_branch"))
    assert row["note_sha256"] == [events[i]["sha256"] for i in (0, 1, 3)]
    assert row["active_note_sha256"] == [events[1]["sha256"]]
    assert row["withdrawn_note_sha256"] == [events[0]["sha256"]]
    assert row["self_declared_reviewer_labels"] == ["reviewer-b"]
    assert row["active_observation_count"] == 0
    assert row["active_disagreement_count"] == 1
    assert row["manual_note_state"] == "notes_recorded"
    blocker = by_id(value, task(plan, "reported_blocker"))
    assert blocker["active_followup_count"] == 1
    assert not blocker["task_closed"]
    assert not row["review_completion_established"]
    assert p["closed_task_count"] == 0
    assert not p["evidence_references_independently_verified"]
    # The receipt retains exact note commitments, not private note bodies.
    for event in events:
        assert event["payload"]["note"] not in str(value)
    assert notes.verify(value, value["sha256"], *capture_args(native, events), authorized=True) == value


def test_withdrawal_of_only_active_note_keeps_historical_record(native):
    _, _, plan = native
    ident = task(plan, "dependency_branch")
    a = note(plan, ident)
    b = note(plan, ident, 2, a["sha256"], action="withdrawal", responds_to=a["sha256"])
    value = capture(native, [a, b])
    row = by_id(value, ident)
    assert row["manual_note_state"] == "all_notes_withdrawn"
    assert row["note_count"] == 2 and row["active_note_count"] == 0
    assert row["note_sha256"] == [a["sha256"], b["sha256"]]
    assert row["withdrawn_note_sha256"] == [a["sha256"]]
    assert value["payload"]["tasks_with_active_notes"] == 0
    assert not row["task_closed"]


def test_same_reviewer_label_not_independence_or_authenticated_identity(native):
    _, _, plan = native
    ident = task(plan, "independent_review")
    a = note(plan, ident, reviewer="reviewer-a")
    b = note(plan, ident, 2, a["sha256"], reviewer="reviewer-b")
    c = note(plan, ident, 3, b["sha256"], reviewer="reviewer-a")
    value = capture(native, [a, b, c])
    row = by_id(value, ident)
    assert row["self_declared_reviewer_labels"] == ["reviewer-a", "reviewer-b"]
    assert row["active_observation_count"] == 3
    assert not value["payload"]["reviewer_independence_established"]
    assert not value["payload"]["reviewer_identity_authenticated"]
    assert not row["review_completion_established"]


def test_event_evidence_canonical_order():
    plan, task = "a"*64, "b"*64
    evidence = [{"kind": "test_observation", "sha256": "c"*64},
                {"kind": "reviewer_document", "sha256": "d"*64}]
    a = notes.make_note(plan, task, 1, None, "reviewer-a", "observation", "Synthetic", evidence)
    b = notes.make_note(plan, task, 1, None, "reviewer-a", "observation", "Synthetic", list(reversed(evidence)))
    assert a == b
    assert a["payload"]["evidence_references"] == list(reversed(evidence))


@pytest.mark.parametrize("reviewer", ["", " a", "a ", "reviewer/a", "a"*65, "a\n", "🙃", 42, None])
def test_invalid_reviewer_labels(reviewer):
    with pytest.raises(ValueError):
        notes.make_note("a"*64, "b"*64, 1, None, reviewer, "observation", "Synthetic", [])


@pytest.mark.parametrize("text", ["", " ", " padded", "padded ", "\x00", "\x1b[31m",
                                  "\u202ehidden", "a"*4097, "å"*2049, 1, None])
def test_invalid_private_note_text(text):
    with pytest.raises(ValueError):
        notes.make_note("a"*64, "b"*64, 1, None, "reviewer-a", "observation", text, [])


def test_multiline_utf8_note_is_allowed():
    value = notes.make_note("a"*64, "b"*64, 1, None, "reviewer-a", "observation",
                            "Synthetic observation.\n\tNeeds independent review. Å", [])
    assert value["payload"]["note"].endswith("Å")


@pytest.mark.parametrize("sequence,previous", [(0, None), (True, None), (1, "a"*64),
                                              (2, None), (2, "short"), (20001, "a"*64)])
def test_invalid_note_sequence_or_previous_digest(sequence, previous):
    with pytest.raises(ValueError):
        notes.make_note("a"*64, "b"*64, sequence, previous, "reviewer-a", "observation", "Synthetic", [])


@pytest.mark.parametrize("action", ["approved", "resolved", "safe", "deploy", "closed", "disagreement", "withdrawal"])
def test_authority_actions_or_missing_response_refused(action):
    with pytest.raises(ValueError):
        notes.make_note("a"*64, "b"*64, 1, None, "reviewer-a", action, "Synthetic", [])


@pytest.mark.parametrize("evidence", [None, {}, [{"kind": "unknown", "sha256": "a"*64}],
    [{"kind": "source_observation", "sha256": "bad"}],
    [{"kind": "source_observation", "sha256": "a"*64, "content": "not permitted"}],
    [{"kind": "source_observation", "sha256": "a"*64}]*2,
    [{"kind": "test_observation", "sha256": "%064x" % i} for i in range(17)]])
def test_invalid_review_evidence_roster(evidence):
    with pytest.raises(ValueError):
        notes.make_note("a"*64, "b"*64, 1, None, "reviewer-a", "observation", "Synthetic", evidence)


def test_withdrawal_cannot_attach_new_evidence():
    with pytest.raises(ValueError, match="replacement evidence"):
        notes.make_note("a"*64, "b"*64, 2, "c"*64, "reviewer-a", "withdrawal", "Synthetic",
                        [{"kind": "reviewer_document", "sha256": "d"*64}], responds_to="c"*64)


def test_event_byte_limit(monkeypatch):
    monkeypatch.setattr(notes, "MAX_EVENT_BYTES", 1)
    with pytest.raises(ValueError, match="event budget"):
        notes.make_note("a"*64, "b"*64, 1, None, "reviewer-a", "observation", "Synthetic", [])


@pytest.mark.parametrize("mode", ["reorder", "duplicate", "missing_pin", "extra_pin", "wrong_pin",
                                  "wrong_plan", "wrong_previous", "wrong_sequence", "unknown_task",
                                  "future_response", "cross_task_response", "extra_field"])
def test_invalid_chain_refused_before_native_replay(native, monkeypatch, mode):
    _, _, plan = native
    events = event_chain(plan)
    pins = [row["sha256"] for row in events]
    if mode == "reorder":
        events.reverse()
        pins.reverse()
    elif mode == "duplicate":
        events[1] = events[0]
        pins[1] = pins[0]
    elif mode == "missing_pin":
        pins.pop()
    elif mode == "extra_pin":
        pins.append("f"*64)
    elif mode == "wrong_pin":
        pins[0] = "f"*64
    else:
        def change(p):
            if mode == "wrong_plan":
                p["plan_sha256"] = "f"*64
            elif mode == "wrong_previous":
                p["previous_event_sha256"] = "f"*64
            elif mode == "wrong_sequence":
                p["sequence"] = 999
            elif mode == "unknown_task":
                p["task_id"] = "f"*64
            elif mode == "future_response":
                p["responds_to_event_sha256"] = events[2]["sha256"]
            elif mode == "cross_task_response":
                p["task_id"] = task(plan, "reported_blocker")
            else:
                p["authority"] = True
        events[1] = reseal(events[1], change)
        pins[1] = events[1]["sha256"]
    args = list(capture_args(native, events))
    args[5] = pins
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("invalid note chain replayed"))
    with pytest.raises(ValueError):
        notes.capture(*args, authorized=True)


def test_withdrawal_label_must_match_original(native):
    _, _, plan = native
    ident = task(plan, "dependency_branch")
    a = note(plan, ident)
    b = note(plan, ident, 2, a["sha256"], reviewer="different-reviewer",
             action="withdrawal", responds_to=a["sha256"])
    with pytest.raises(ValueError, match="label differs"):
        capture(native, [a, b])


def test_duplicate_withdrawal_rejected(native):
    _, _, plan = native
    ident = task(plan, "dependency_branch")
    a = note(plan, ident)
    b = note(plan, ident, 2, a["sha256"], action="withdrawal", responds_to=a["sha256"])
    c = note(plan, ident, 3, b["sha256"], action="withdrawal", responds_to=a["sha256"])
    with pytest.raises(ValueError, match="already withdrawn"):
        capture(native, [a, b, c])


def test_withdrawal_record_cannot_be_responded_to(native):
    _, _, plan = native
    ident = task(plan, "dependency_branch")
    a = note(plan, ident)
    b = note(plan, ident, 2, a["sha256"], action="withdrawal", responds_to=a["sha256"])
    c = note(plan, ident, 3, b["sha256"], action="disagreement", responds_to=b["sha256"])
    with pytest.raises(ValueError, match="cannot respond to withdrawal"):
        capture(native, [a, b, c])


def test_disagreement_withdrawal_does_not_withdraw_original(native):
    _, _, plan = native
    ident = task(plan, "dependency_branch")
    a = note(plan, ident)
    b = note(plan, ident, 2, a["sha256"], reviewer="reviewer-b",
             action="disagreement", responds_to=a["sha256"])
    c = note(plan, ident, 3, b["sha256"], reviewer="reviewer-b",
             action="withdrawal", responds_to=b["sha256"])
    row = by_id(capture(native, [a, b, c]), ident)
    assert row["active_note_sha256"] == [a["sha256"]]
    assert row["active_disagreement_count"] == 0
    assert row["active_observation_count"] == 1
    assert row["withdrawn_note_sha256"] == [b["sha256"]]


def test_note_chain_size_budget_before_replay(native, monkeypatch):
    _, _, plan = native
    events = event_chain(plan)
    monkeypatch.setattr(notes, "MAX_EVENT_TOTAL_BYTES", 1)
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("oversized chain replayed"))
    with pytest.raises(ValueError, match="resource budget"):
        capture(native, events)


def test_task_budget(native, monkeypatch):
    _, value, _ = native
    monkeypatch.setattr(notes, "MAX_TASKS", 1)
    with pytest.raises(ValueError, match="task roster exceeds"):
        notes.freeze(value, value["sha256"], authorized=True)


@pytest.mark.parametrize("position", [1, 3])
def test_wrong_review_or_plan_pin_before_replay(native, monkeypatch, position):
    args = list(capture_args(native, []))
    args[position] = "f"*64
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("wrong plan or review pin replayed"))
    with pytest.raises(ValueError):
        notes.capture(*args, authorized=True)


def test_resealed_plan_cannot_drop_unreviewed_tasks(native, monkeypatch):
    args = list(capture_args(native, []))
    changed = reseal(args[0], lambda p: p.update(tasks=[], task_count=0))
    args[0:2] = [changed, changed["sha256"]]
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("forged plan replayed"))
    with pytest.raises(ValueError, match="plan does not reproduce"):
        notes.capture(*args, authorized=True)


def test_forged_review_note_scope_must_replay_native_inputs(native):
    args, value, _ = native
    changed = reseal(value, lambda p: p.update(package_sha256="f"*64))
    plan = notes.freeze(changed, changed["sha256"], authorized=True)
    with pytest.raises(ValueError):
        notes.capture(plan, plan["sha256"], changed, changed["sha256"], [], [], args, authorized=True)


def test_forged_review_authority_refused_during_freeze(native):
    _, value, _ = native
    changed = reseal(value, lambda p: p.update(requirements_closed=True))
    with pytest.raises(ValueError, match="authority differs"):
        notes.freeze(changed, changed["sha256"], authorized=True)


def test_nested_review_blocker_roster_must_match(native):
    _, value, _ = native
    changed = reseal(value, lambda p: p.update(observed_blockers=[]))
    with pytest.raises(ValueError, match="nested blocker roster differs"):
        notes.freeze(changed, changed["sha256"], authorized=True)


def test_nested_packet_pin_must_match(native):
    _, value, _ = native
    changed = reseal(value, lambda p: p.update(derived_source_packet_sha256="f"*64))
    with pytest.raises(ValueError):
        notes.freeze(changed, changed["sha256"], authorized=True)


def test_resealed_notes_report_cannot_close_a_task(native):
    events = event_chain(native[2])
    report = capture(native, events)
    changed = reseal(report, lambda p: p.update(closed_task_count=1))
    with pytest.raises(ValueError, match="does not reproduce"):
        notes.verify(changed, changed["sha256"], *capture_args(native, events), authorized=True)


def test_authorization_required_before_review_or_notes_access(native, monkeypatch):
    _, value, _ = native
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("unapproved native replay"))
    with pytest.raises(ValueError, match="authorization"):
        notes.freeze(value, value["sha256"])
    with pytest.raises(ValueError, match="authorization"):
        notes.capture(*capture_args(native, []))


def test_append_preserves_earlier_note_chain_exactly(native):
    events = event_chain(native[2])
    prior = capture(native, events[:2])
    args = capture_args(native, events)
    result = notes.extend(prior, prior["sha256"], *args, authorized=True)
    p = result["payload"]
    assert p["prior_notes_sha256"] == prior["sha256"]
    assert p["preserved_event_count"] == 2
    assert p["appended_event_count"] == 2
    assert p["preserved_event_sha256"] == [row["sha256"] for row in events[:2]]
    assert p["current_notes"] == capture(native, events)
    assert all(p[key] is False for key in notes.FLAGS)
    assert notes.verify_extension(result, result["sha256"], prior, prior["sha256"],
                                  *args, authorized=True) == result


def test_append_from_empty_chain(native):
    prior = capture(native, [])
    events = event_chain(native[2])[:1]
    result = notes.extend(prior, prior["sha256"], *capture_args(native, events), authorized=True)
    assert result["payload"]["preserved_event_count"] == 0
    assert result["payload"]["appended_event_count"] == 1


def test_append_rejects_replaced_prefix_before_native_replay(native, monkeypatch):
    events = event_chain(native[2])
    prior = capture(native, events[:2])
    modified = [events[1], events[0], *events[2:]]
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("modified prefix replayed"))
    with pytest.raises(ValueError, match="changes retained prefix"):
        notes.extend(prior, prior["sha256"], *capture_args(native, modified), authorized=True)


def test_append_rejects_unchanged_note_roster(native):
    events = event_chain(native[2])[:1]
    prior = capture(native, events)
    with pytest.raises(ValueError, match="must append"):
        notes.extend(prior, prior["sha256"], *capture_args(native, events), authorized=True)


def test_append_rejects_resealed_prior_projection(native, monkeypatch):
    events = event_chain(native[2])
    prior = capture(native, events[:2])
    forged = reseal(prior, lambda p: p.update(tasks_with_active_notes=99))
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("forged prefix replayed"))
    with pytest.raises(ValueError, match="retained manual review notes do not reproduce"):
        notes.extend(forged, forged["sha256"], *capture_args(native, events), authorized=True)


def write_events(directory, events):
    directory.mkdir()
    for i, event in enumerate(events, 1):
        gate.write_json(directory / ("note-%05d.json" % i), event)


@pytest.mark.parametrize("mode", ["missing", "extra", "symlink", "directory", "noncanonical", "wrong_order"])
def test_exact_private_note_file_roster(native, tmp_path, mode):
    events = event_chain(native[2])
    directory = tmp_path / "notes"
    write_events(directory, events)
    pins = [event["sha256"] for event in events]
    path = directory / "note-00002.json"
    if mode == "missing":
        path.unlink()
    elif mode == "extra":
        gate.write_json(directory / "notes.json", {})
    elif mode == "symlink":
        path.unlink()
        path.symlink_to(directory / "note-00001.json")
    elif mode == "directory":
        path.unlink()
        path.mkdir()
    elif mode == "noncanonical":
        path.rename(directory / "note-2.json")
    else:
        path.unlink()
        gate.write_json(path, events[0])
    if mode == "wrong_order":
        read = notes._read_events(directory, pins)
        with pytest.raises(ValueError):
            notes._events(native[2], native[2]["sha256"], read, pins)
    else:
        with pytest.raises((ValueError, OSError)):
            notes._read_events(directory, pins)


def test_empty_event_directory_allowed(native, tmp_path):
    directory = tmp_path / "empty"
    directory.mkdir()
    assert notes._read_events(directory, []) == []


def cli_files(native, tmp_path, events):
    args, value, plan = native
    root, raw, mp, pp, provider_plan, ppp, provider_value, pvp, export, ep = args
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", mp, "--package-sha256", pp, "--confirm-private-custody"]
    for key, doc, pin in (("review", value, value["sha256"]), ("plan", plan, plan["sha256"]),
                          ("provider-plan", provider_plan, ppp),
                          ("provider-observation", provider_value, pvp), ("provider-export", export, ep)):
        path = tmp_path / (key+".json")
        gate.write_json(path, doc)
        flags += ["--" + key, str(path), "--" + key + "-sha256", pin]
    directory = tmp_path / "events"
    write_events(directory, events)
    pins = tmp_path / "pins.json"
    gate.write_json(pins, [event["sha256"] for event in events])
    flags += ["--events", str(directory), "--event-pins", str(pins)]
    return flags, directory


def test_cli_freeze_and_seal_note_without_note_text_in_output(native, tmp_path, capsys):
    _, value, plan = native
    source = tmp_path / "review.json"
    gate.write_json(source, value)
    target = tmp_path / "plan.json"
    assert notes.main(["freeze", "--review", str(source), "--review-sha256", value["sha256"],
                       "--output", str(target), "--confirm-private-custody"]) == 0
    assert gate.read_json(target) == plan
    event = event_chain(plan)[0]
    row = dict(event["payload"])
    del row["plan_sha256"]
    private = tmp_path / "note-input.json"
    gate.write_json(private, row)
    output = tmp_path / "note.json"
    flags = ["--plan", str(target), "--plan-sha256", plan["sha256"], "--note-input", str(private),
             "--confirm-private-custody", "--output", str(output)]
    assert notes.main(["seal-note", *flags]) == 0
    assert gate.read_json(output) == event
    assert notes.main(["seal-note", *flags]) == 2
    assert event["payload"]["note"] not in capsys.readouterr().out


def test_cli_capture_verify_and_output_boundaries(native, tmp_path, capsys):
    events = event_chain(native[2])
    flags, directory = cli_files(native, tmp_path, events)
    out = tmp_path / "notes.json"
    assert notes.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == capture(native, events)
    verified = tmp_path / "verified.json"
    assert notes.main(["verify", *flags, "--report", str(out), "--report-sha256", result["sha256"],
                       "--output", str(verified)]) == 0
    assert gate.read_json(verified) == result
    for target in (out, native[0][0] / "forbidden.json", directory / "forbidden.json"):
        assert notes.main(["capture", *flags, "--output", str(target)]) == 2
    assert str(native[0][0]) not in capsys.readouterr().out


def test_cli_extend_and_verify_extension(native, tmp_path):
    events = event_chain(native[2])
    prior = capture(native, events[:1])
    prior_path = tmp_path / "prior.json"
    gate.write_json(prior_path, prior)
    flags, _ = cli_files(native, tmp_path, events)
    flags += ["--prior", str(prior_path), "--prior-sha256", prior["sha256"]]
    output = tmp_path / "extended.json"
    assert notes.main(["extend", *flags, "--output", str(output)]) == 0
    value = gate.read_json(output)
    assert value["payload"]["preserved_event_count"] == 1
    assert value["payload"]["appended_event_count"] == 3
    verified = tmp_path / "verified-extension.json"
    assert notes.main(["verify-extension", *flags, "--report", str(output), "--report-sha256", value["sha256"],
                       "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value



@pytest.fixture
def changed_source(graph):
    root, _, _, _ = graph
    write(root, "caeval/old.py", "not executed\n")
    (root / "caeval/citation_fixture.py").unlink()
    commit(root, "synthetic reverted source and missing anchor")
    prepared = prepare(graph)
    args = inputs(prepared, new_open=True)
    value = review.capture(*args, authorized=True)
    return args, value, notes.freeze(value, value["sha256"], authorized=True)


def test_path_specific_tasks_preserve_proposals_and_requirement_gaps(changed_source):
    _, value, plan = changed_source
    packet = value["payload"]["derived_source_packet"]["payload"]
    rows = plan["payload"]["tasks"]
    paths = [row for row in rows if row["kind"] == "dependency_path"]
    assert {row["subject"]["path"] for row in paths} >= {"caeval/old.py", "caeval/citation_fixture.py"}
    source = {row["task_id"]: row for row in packet["path_review_tasks"]}
    for row in paths:
        subject = row["subject"]
        original = source[subject["source_task_id"]]
        assert original["dependency_pr"] == subject["dependency_pr"]
        assert original["path"] == subject["path"]
        assert row["source_context_sha256"] == gate.digest(original)
    assert any(row["kind"] == "missing_anchor" and row["subject"]["requirement_or_anchor_id"] == "r001"
               for row in rows)
    assert any(row["kind"] == "unanchored_requirement" for row in rows)
    assert any(row["kind"] == "reported_blocker" and row["subject"]["origin"] == "combined"
               for row in rows)


def test_branch_and_path_notes_remain_distinct(changed_source):
    _, _, plan = changed_source
    branch = task(plan, "dependency_branch")
    path = task(plan, "dependency_path")
    a = note(plan, branch)
    b = note(plan, path, 2, a["sha256"], action="followup_requested")
    value = capture(changed_source, [a, b])
    assert by_id(value, branch)["active_note_sha256"] == [a["sha256"]]
    assert by_id(value, path)["active_note_sha256"] == [b["sha256"]]
    assert value["payload"]["reported_blocker_count"] >= 3
    assert value["payload"]["closed_task_count"] == 0


def replace_nested(value, key, pin_key, edit):
    def change(p):
        p[key] = reseal(p[key], edit)
        p[pin_key] = p[key]["sha256"]
    return reseal(value, change)


def test_source_task_identity_cannot_be_substituted_even_if_resealed(native):
    _, value, _ = native
    changed = replace_nested(value, "derived_source_packet", "derived_source_packet_sha256",
                             lambda p: p["branch_review_packets"][0].update(branch_review_task_id="f"*64))
    changed = replace_nested(changed, "derived_integration_brief", "derived_integration_brief_sha256",
                             lambda p: p.update(source_packet_sha256=changed["payload"]["derived_source_packet_sha256"]))
    with pytest.raises(ValueError, match="branch source task commitment differs"):
        notes.freeze(changed, changed["sha256"], authorized=True)


def test_brief_branch_task_must_match_packet(native):
    _, value, _ = native
    changed = replace_nested(value, "derived_integration_brief", "derived_integration_brief_sha256",
                             lambda p: p["dependency_reviews"][0].update(branch_review_task_id="f"*64))
    with pytest.raises(ValueError, match="brief branch task identity differs"):
        notes.freeze(changed, changed["sha256"], authorized=True)


def test_brief_path_task_roster_must_match_packet(changed_source):
    _, value, _ = changed_source
    def edit(p):
        row = next(row for row in p["dependency_reviews"] if row["path_review_task_ids"])
        row["path_review_task_ids"] = []
    changed = replace_nested(value, "derived_integration_brief", "derived_integration_brief_sha256", edit)
    with pytest.raises(ValueError, match="brief path task roster differs"):
        notes.freeze(changed, changed["sha256"], authorized=True)


def test_note_from_different_candidate_cannot_be_reused(native, monkeypatch):
    prior = notes.make_note("f"*64, task(native[2], "dependency_branch"), 1, None,
                            "reviewer-a", "observation", "Another candidate.", [])
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("cross-candidate note replayed"))
    with pytest.raises(ValueError, match="another review plan"):
        capture(native, [prior])


def test_notes_cannot_remove_source_gap(changed_source):
    _, _, plan = changed_source
    anchor = task(plan, "missing_anchor")
    value = capture(changed_source, [note(plan, anchor, text="Reviewer recorded a favorable observation.")])
    assert by_id(value, anchor)["active_observation_count"] == 1
    assert by_id(value, anchor)["task_closed"] is False
    assert value["payload"]["closed_requirement_count"] == 0


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_note_directory_detects_post_read_mutation(native, tmp_path, monkeypatch, kind):
    events = event_chain(native[2])
    root = tmp_path / "notes"
    write_events(root, events)
    pins = [event["sha256"] for event in events]
    original = notes.bundle._read_regular
    reads = []

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == len(pins):
            victim = root / "note-00001.json"
            if kind == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif kind == "removed":
                victim.unlink()
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return raw

    monkeypatch.setattr(notes.bundle, "_read_regular", mutate)
    with pytest.raises(ValueError):
        notes._read_events(root, pins)
    assert len(reads) == len(pins)


def test_note_directory_enforces_actual_byte_budget(native, tmp_path, monkeypatch):
    events = event_chain(native[2])
    root = tmp_path / "notes"
    write_events(root, events)
    pins = [event["sha256"] for event in events]
    total = sum(path.stat().st_size for path in root.iterdir())
    monkeypatch.setattr(notes, "MAX_EVENT_TOTAL_BYTES", total)
    assert notes._read_events(root, pins) == events
    monkeypatch.setattr(notes, "MAX_EVENT_TOTAL_BYTES", total - 1)
    with pytest.raises(ValueError):
        notes._read_events(root, pins)
