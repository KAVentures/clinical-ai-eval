"""Regression tests for exact historical/current task navigation."""
import copy
from pathlib import Path

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_private_review_notes as notes
from tools import issue160_private_review_transition as transition
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_native_provider_review import inputs
from tests_unit.test_issue160_private_review_notes import native, event_chain, capture, capture_args, task, note, cli_files
from tests_unit.test_issue160_private_review_handoff import journal


def new_scope(prepared, *, new_open=False, moved_head=False):
    from tools import issue160_native_provider_review as review
    args = inputs(prepared, new_open=new_open, moved_head=moved_head)
    value = review.capture(*args, authorized=True)
    plan = notes.freeze(value, value["sha256"], authorized=True)
    return args, value, plan


@pytest.fixture
def pair(prepared, journal):
    old_native, old_events, old = journal
    new_native = new_scope(prepared)
    current = capture(new_native, [])
    return (prepared[0], old, old["sha256"], capture_args(old_native, old_events),
            current, current["sha256"], capture_args(new_native, []))


def compare(args):
    return transition.capture(*args, authorized=True)


def by_kind(value, kind):
    return [row for row in value["payload"]["transitions"] if row["subject_key"]["kind"] == kind]


def test_cross_provider_observation_does_not_transfer_notes(pair):
    result = compare(pair)
    p = result["payload"]
    assert p["previous_journal_sha256"] == pair[2]
    assert p["current_journal_sha256"] == pair[5]
    assert p["previous_journal_replayed"] and p["current_journal_replayed"]
    assert p["same_checkout_commit"] and p["same_checkout_tree"]
    assert p["same_workflow_attempt"]
    assert p["head_relation"] == p["base_relation"] == "same"
    assert not p["same_review_plan"]
    assert p["previous_task_count"] == pair[1]["payload"]["task_count"]
    assert p["current_task_count"] == pair[4]["payload"]["task_count"]
    assert p["current_open_task_count"] == p["current_task_count"]
    assert p["current_closed_task_count"] == 0
    assert p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in transition.FLAGS)
    blockers = by_kind(result, "reported_blocker")
    assert len(blockers) == 1
    old = blockers[0]
    assert old["subject_key"]["subject"] == {"origin": "provider_metadata", "label": "unclassified_open_pr:999"}
    assert old["state"] == "no_longer_observed"
    assert old["current"] is None
    assert old["historical_notes_available_for_navigation"]
    assert not old["subject_resolved"]
    assert not old["historical_notes_carried_forward"]
    for row in by_kind(result, "dependency_branch"):
        assert row["state"] == "same_subject_same_retained_context"
        assert not row["exact_task_identity_unchanged"]
        assert row["current_task_requires_independent_review"]
        assert row["current"]["active_note_count"] == 0
        assert not row["historical_notes_carried_forward"]
    assert transition.verify(result, result["sha256"], *pair, authorized=True) == result


def test_reverse_subject_comparison_does_not_infer_chronology(pair):
    args = (pair[0], *pair[4:], *pair[1:4])
    result = compare(args)
    row = by_kind(result, "reported_blocker")[0]
    assert row["state"] == "new_subject"
    assert row["historical"] is None
    assert row["current"] is not None
    assert not result["payload"]["chronology_authenticated"]


def test_same_plan_comparison_retains_recorded_notes_separately(native):
    events = event_chain(native[2])
    old = capture(native, events[:3])
    new = capture(native, events)
    args = (native[0][0], old, old["sha256"], capture_args(native, events[:3]),
            new, new["sha256"], capture_args(native, events))
    value = compare(args)
    p = value["payload"]
    assert p["same_review_plan"]
    assert all(row["exact_task_identity_unchanged"] for row in p["transitions"])
    ident = task(native[2], "dependency_branch")
    row = next(row for row in p["transitions"] if row["historical"]["task_id"] == ident)
    assert row["historical"]["active_note_count"] == 2
    assert row["current"]["active_note_count"] == 1
    assert row["historical"]["withdrawn_note_sha256"] == []
    assert row["current"]["withdrawn_note_sha256"] == [events[0]["sha256"]]
    assert row["state"] == "same_subject_same_retained_context"
    assert row["current_task_requires_independent_review"]
    assert not row["historical_notes_carried_forward"]


def test_changed_context_classifies_same_subject_without_claiming_equivalence(pair):
    old = copy.deepcopy(pair[1]["payload"])
    new = copy.deepcopy(pair[4]["payload"])
    row = next(row for row in new["task_notes"] if row["kind"] == "dependency_branch")
    target = row["subject"]["dependency_pr"]
    row["source_context_sha256"] = "f"*64
    result = transition._transition_rows(old, new)
    changed = next(item for item in result if item["subject_key"] == {
        "kind": "dependency_branch", "subject": {"dependency_pr": target}})
    assert changed["state"] == "same_subject_changed_context"
    assert changed["historical"]["context_sha256"] != changed["current"]["context_sha256"]
    assert not changed["subject_resolved"]
    assert changed["current_task_requires_independent_review"]


def test_branch_path_and_blocker_subject_keys_never_collapse():
    branch = {"kind": "dependency_branch", "subject": {
        "dependency_pr": 1, "source_task_id": "a"*64, "head_commit": "b"*40, "fork_commit": "c"*40}}
    path = {"kind": "dependency_path", "subject": {
        "dependency_pr": 1, "path": "caeval/example.py", "source_task_id": "d"*64,
        "parent_source_task_id": "a"*64}}
    other = copy.deepcopy(path)
    other["subject"]["dependency_pr"] = 2
    blocker = {"kind": "reported_blocker", "subject": {"origin": "combined", "label": "same"}}
    provider = copy.deepcopy(blocker)
    provider["subject"]["origin"] = "provider_metadata"
    assert len({gate.digest(transition._subject(row)) for row in (branch, path, other, blocker, provider)}) == 5


def test_missing_anchor_and_unanchored_requirement_are_distinct():
    one = {"kind": "missing_anchor", "subject": {"requirement_or_anchor_id": "r001"}}
    two = dict(one, kind="unanchored_requirement")
    assert transition._subject(one) != transition._subject(two)


@pytest.mark.parametrize("kind", ["unknown", "clinical_approval", "merge"])
def test_unknown_task_kind_refused(kind):
    with pytest.raises(ValueError):
        transition._subject({"kind": kind, "subject": {}})


@pytest.mark.parametrize("mode", ["wrong_old_pin", "wrong_new_pin", "same_receipt", "different_pr",
                                  "different_repo", "reversed_attempt", "same_run_new_head",
                                  "wrong_replay_root", "authority"])
def test_transition_preflight_refuses_invalid_scope(pair, monkeypatch, tmp_path, mode):
    args = list(pair)
    if mode == "wrong_old_pin":
        args[2] = "f"*64
    elif mode == "wrong_new_pin":
        args[5] = "f"*64
    elif mode == "same_receipt":
        args[4:7] = args[1:4]
    elif mode == "wrong_replay_root":
        changed = list(args[6])
        native_args = list(changed[-1])
        native_args[0] = tmp_path
        changed[-1] = native_args
        args[6] = changed
    else:
        def edit(p):
            if mode == "different_pr":
                p["identity"]["pr_number"] = 9999
            elif mode == "different_repo":
                p["identity"]["repository"] = "another/repo"
            elif mode == "reversed_attempt":
                p["identity"]["run_attempt"] = 1
            elif mode == "same_run_new_head":
                p["identity"]["head_sha"] = "f"*40
            else:
                p["reviewer_identity_authenticated"] = True
        changed = reseal(args[4], edit)
        args[4:6] = [changed, changed["sha256"]]
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("invalid transition replayed"))
    with pytest.raises(ValueError):
        compare(args)


@pytest.mark.parametrize("mode", ["duplicate_subject", "duplicate_note", "lost_note", "incorrect_count",
                                  "closed_task", "bad_context_digest", "unlisted_active_note"])
def test_transition_index_preserves_all_note_denominators(pair, mode):
    p = copy.deepcopy(pair[1]["payload"])
    row = next(row for row in p["task_notes"] if row["note_sha256"])
    if mode == "duplicate_subject":
        p["task_notes"].append(copy.deepcopy(row))
        p["task_count"] += 1
    elif mode == "duplicate_note":
        other = next(r for r in p["task_notes"] if r is not row and not r["note_sha256"])
        other["note_sha256"] = [row["note_sha256"][0]]
        other["note_count"] = 1
    elif mode == "lost_note":
        p["event_sha256"] = []
    elif mode == "incorrect_count":
        row["active_note_count"] += 1
    elif mode == "closed_task":
        row["task_closed"] = True
    elif mode == "bad_context_digest":
        row["source_context_sha256"] = "bad"
    else:
        row["active_note_sha256"].append("f"*64)
        row["active_note_count"] += 1
    with pytest.raises(ValueError):
        transition._index(p)


def test_transition_refuses_resealed_context_even_if_shape_is_valid(pair):
    args = list(pair)
    changed = reseal(args[4], lambda p: p["task_notes"][0].update(role_proposed="changed"))
    args[4:6] = [changed, changed["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        compare(args)


def test_both_native_journals_replay(pair, monkeypatch):
    calls = []
    original = notes.verify

    def verify(*a, **k):
        calls.append(a[1])
        return original(*a, **k)
    monkeypatch.setattr(notes, "verify", verify)
    compare(pair)
    assert calls == [pair[2], pair[5]]


def test_transition_custody_required(pair, monkeypatch):
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("unapproved replay"))
    with pytest.raises(ValueError, match="authorization"):
        transition.capture(*pair)


def test_transition_output_budget(pair, monkeypatch):
    monkeypatch.setattr(transition, "MAX_TRANSITIONS", 1)
    monkeypatch.setattr(notes, "verify", lambda *a, **k: pytest.fail("oversized transition replayed"))
    with pytest.raises(ValueError, match="roster exceeds"):
        compare(pair)


def test_resealed_transition_cannot_claim_historical_validity(pair):
    result = compare(pair)
    bad = reseal(result, lambda p: p.update(historical_review_valid_for_current_candidate=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        transition.verify(bad, bad["sha256"], *pair, authorized=True)


def descriptor(directory, journal, inputs):
    directory.mkdir()
    plan, plan_pin, review, review_pin, events, pins, native = inputs
    root, raw, mp, pp, provider_plan, ppp, provider_value, pvp, export, ep = native
    documents = {
        "journal": (journal, journal["sha256"]),
        "plan": (plan, plan_pin),
        "review": (review, review_pin),
        "provider_plan": (provider_plan, ppp),
        "provider_observation": (provider_value, pvp),
        "provider_export": (export, ep),
    }
    out = {}
    for key, (document, pin) in documents.items():
        path = directory / (key+".json")
        gate.write_json(path, document)
        out[key] = str(path.resolve())
        out[key+"_sha256"] = pin
    package = directory / "package.zip"
    package.write_bytes(raw)
    out.update(package=str(package.resolve()), manifest_sha256=mp, package_sha256=pp)
    events_dir = directory / "events"
    events_dir.mkdir()
    for i, event in enumerate(events, 1):
        gate.write_json(events_dir / ("note-%05d.json" % i), event)
    pin_file = directory / "pins.json"
    gate.write_json(pin_file, pins)
    out.update(events=str(events_dir.resolve()), event_pins=str(pin_file.resolve()))
    assert set(out) == set(transition.INPUT_FIELDS)
    return out


def test_descriptor_rejects_relative_paths_and_extra_fields(pair, tmp_path):
    value = descriptor(tmp_path / "old", pair[1], pair[3])
    assert transition._descriptor(value, pair[0])[0] == pair[1]
    changed = dict(value, journal="relative.json")
    with pytest.raises(ValueError, match="absolute private input"):
        transition._descriptor(changed, pair[0])
    changed = dict(value, credential="unrelated secret")
    with pytest.raises(ValueError, match="unexpected document fields"):
        transition._descriptor(changed, pair[0])


def test_cli_compare_two_independent_descriptors_and_verify(pair, tmp_path, capsys):
    old = descriptor(tmp_path / "old", pair[1], pair[3])
    new = descriptor(tmp_path / "new", pair[4], pair[6])
    old_path, new_path = tmp_path / "old.json", tmp_path / "new.json"
    gate.write_json(old_path, old)
    gate.write_json(new_path, new)
    flags = ["--repository", str(pair[0]), "--previous-inputs", str(old_path),
             "--current-inputs", str(new_path), "--confirm-private-custody"]
    out = tmp_path / "transition.json"
    assert transition.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == compare(pair)
    checked = tmp_path / "verified.json"
    assert transition.main(["verify", *flags, "--report", str(out), "--report-sha256",
                            value["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    for target in (out, Path(old["events"]) / "extra.json", Path(new["events"]) / "extra.json"):
        assert transition.main(["capture", *flags, "--output", str(target)]) == 2
    assert str(pair[0]) not in capsys.readouterr().out
