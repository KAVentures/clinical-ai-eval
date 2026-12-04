"""Shared native evidence replay and canonical batch review of local reruns."""
import copy
from pathlib import Path

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as local_batch
from tools import issue160_local_rerun_handoff as supplement
from tools import issue160_local_rerun_inspection as inspect
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_private_review_batch as batch
from tools import issue160_private_review_handoff as handoff
from tools import issue160_private_review_notes as notes
from tools import issue160_private_review_snapshot as snapshot
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, ready
from tests_unit.test_issue160_local_rerun_handoff import bound, build, response_rows
from tests_unit.test_issue160_private_review_notes import cli_files, event_chain, write_events, capture_args


def item_for(args, *, reviewer="reviewer-c", text="Independent local follow-up.", task_index=0,
             action="observation", previous=None):
    h = handoff._project(args[10], args[11], args[0]["payload"]["selected_task_ids"], reviewer)
    chosen = [args[12][task_index]]
    value = supplement._project(h, h["sha256"], args[2], args[3], args[8], args[9], chosen)
    rows = response_rows(value, action=action, previous=previous)
    rows[0]["note"] = text
    response = supplement.seal_response(value, value["sha256"], h, h["sha256"], reviewer,
                                        rows, authorized=True)
    return {"handoff": h, "response": response, "supplement": value, "inspection": args[2],
            "receipt": args[4], "rerun_plan": args[6], "response_input": rows}


def roster(items):
    return [{**{field: item[key]["sha256"] for field, key in
                zip(local_batch.PIN_FIELDS[:-1], local_batch.ITEM_FIELDS[:-1])},
             "response_input_sha256": gate.digest(item["response_input"])} for item in items]


def frozen(args, items):
    common = (args[10], args[11], args[8], args[9])
    plan = local_batch.freeze(*common, roster(items), authorized=True)
    return plan, plan["sha256"], *common, items, args[13], args[14]


@pytest.fixture
def ready_batch(bound):
    return frozen(bound, [item_for(bound), item_for(bound, reviewer="reviewer-d", text="Separate follow-up.")])


def capture(inputs):
    return local_batch.capture(*inputs, authorized=True)


def test_native_replay_once_and_canonical_batch_exactly_reused(ready_batch, monkeypatch):
    counts = {"report": 0, "inspection": 0, "batch": 0}
    original_report, original_inspection, original_batch = changed.verify, inspect.verify, batch.capture

    def counted_report(*args, **kwargs):
        counts["report"] += 1
        return original_report(*args, **kwargs)

    def counted_inspection(*args, **kwargs):
        counts["inspection"] += 1
        return original_inspection(*args, **kwargs)

    def counted_batch(*args, **kwargs):
        counts["batch"] += 1
        return original_batch(*args, **kwargs)

    monkeypatch.setattr(changed, "verify", counted_report)
    monkeypatch.setattr(inspect, "verify", counted_inspection)
    monkeypatch.setattr(batch, "capture", counted_batch)
    value = capture(ready_batch)
    p = value["payload"]
    assert counts == {"report": 1, "inspection": 1, "batch": 1}
    plan, plan_pin, journal, jpin, report, rpin, items, archives, native = ready_batch
    ordinary_plan = plan["payload"]["ordinary_batch_plan"]
    expected = original_batch(ordinary_plan, ordinary_plan["sha256"], journal, jpin,
                              [(row["handoff"], row["response"]) for row in items], native, authorized=True)
    assert p["ordinary_batch_proposal"] == expected
    assert p["ordinary_batch_proposal_sha256"] == expected["sha256"]
    assert p["local_batch_plan_sha256"] == plan_pin
    assert p["changed_test_report_sha256"] == rpin
    assert p["journal_sha256"] == jpin
    assert p["response_count"] == 2
    assert p["selected_association_reference_count"] == 2
    assert p["distinct_selected_association_count"] == 1
    assert p["distinct_selected_path_count"] == 1
    assert p["distinct_selected_task_count"] == 1
    assert p["distinct_local_inspection_count"] == 1
    assert p["proposed_event_count"] == 2
    assert p["proposed_event_sha256"] == expected["payload"]["proposed_event_sha256"]
    assert p["operator_must_review_before_append"]
    assert all(p[key] is False for key in local_batch.FLAGS)
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert local_batch.verify(value, value["sha256"], *ready_batch, authorized=True) == value
    assert git(native[-1][0], "status", "--porcelain") == ""


def test_distinct_local_receipt_inspections_are_each_replayed(bound, monkeypatch):
    other = list(bound)
    receipt = reseal(other[4], lambda p: p.update(python_version="3.11.12"))
    other[4:6] = [receipt, receipt["sha256"]]
    local = inspect.inspect(other[-1][-1][0], receipt, receipt["sha256"], other[6], other[7],
                            other[8], other[9], authorized=True)
    other[2:4] = [local, local["sha256"]]
    inputs = frozen(bound, [item_for(bound), item_for(other, reviewer="reviewer-d")])
    checked = []
    original = inspect.verify

    def counted(*args, **kwargs):
        checked.append(args[1])
        return original(*args, **kwargs)

    monkeypatch.setattr(inspect, "verify", counted)
    p = capture(inputs)["payload"]
    assert p["distinct_local_inspection_count"] == 2
    assert p["distinct_selected_association_count"] == 2
    assert p["distinct_selected_path_count"] == 1
    assert checked == [bound[3], other[3]]


def test_order_is_explicit_not_authenticated(ready_batch):
    plan, _, journal, jpin, report, rpin, items, archives, native = ready_batch
    original = capture(ready_batch)
    reversed_items = list(reversed(items))
    reverse = local_batch.freeze(journal, jpin, report, rpin, roster(reversed_items), authorized=True)
    other = capture((reverse, reverse["sha256"], journal, jpin, report, rpin,
                     reversed_items, archives, native))
    assert other["sha256"] != original["sha256"]
    old = original["payload"]["ordinary_batch_proposal"]["payload"]["proposed_events"]
    new = other["payload"]["ordinary_batch_proposal"]["payload"]["proposed_events"]
    assert [row["payload"]["reviewer_label"] for row in old] == ["reviewer-c", "reviewer-d"]
    assert [row["payload"]["reviewer_label"] for row in new] == ["reviewer-d", "reviewer-c"]
    assert not other["payload"]["response_order_authenticated"]


def test_snapshot_preserves_prior_chain_and_conflicting_observations(ready, monkeypatch, tmp_path):
    native, _ = ready
    original = event_chain(native[2])[:1]
    args = build(ready, monkeypatch, events=original)
    # Choose the existing task with an active note if it belongs to the
    # local evidence context; otherwise create a prior note on that task.
    from tests_unit.test_issue160_private_review_notes import note
    selected = args[12][0]["task_id"]
    original = [note(native[2], selected)]
    args = build(ready, monkeypatch, events=original)
    items = [item_for(args, action="disagreement", previous=original[0]["sha256"]),
             item_for(args, reviewer="reviewer-d", text="Keep independent follow-up open.",
                      action="followup_requested")]
    inputs = frozen(args, items)
    value = capture(inputs)
    p = value["payload"]["ordinary_batch_proposal"]["payload"]
    assert p["expected_prior_event_sha256"] == [original[0]["sha256"]]
    assert p["affected_task_count"] == p["shared_task_count"] == 1
    assert p["affected_tasks"][0]["proposed_disagreement_count"] == 1
    assert not p["reviewer_disagreement_resolved"]
    receipt, events = local_batch.prepare_snapshot(value, value["sha256"], *inputs, authorized=True)
    assert events[:1] == original
    assert events[1:] == p["proposed_events"]
    assert receipt["payload"]["preserved_event_count"] == 1
    assert receipt["payload"]["appended_event_count"] == 2
    assert receipt["payload"]["candidate_journal"]["payload"]["closed_task_count"] == 0
    old = tmp_path / "old"
    write_events(old, original)
    old_bytes = {path.name: path.read_bytes() for path in old.iterdir()}
    target = tmp_path / "candidate"
    snapshot.write_candidate(target, receipt, events, old, native[0][0], authorized=True)
    assert snapshot.verify_candidate(receipt, receipt["sha256"], target, (receipt, events), authorized=True) == receipt
    assert {path.name: path.read_bytes() for path in old.iterdir()} == old_bytes


@pytest.mark.parametrize("kind", ["empty", "duplicate_handoff", "duplicate_response", "duplicate_supplement",
                                  "extra_field", "bad_pin", "limit"])
def test_freeze_requires_bounded_independently_declared_roster(ready_batch, monkeypatch, kind):
    _, _, journal, jpin, report, rpin, items, *_ = ready_batch
    rows = roster(items)
    if kind == "empty":
        rows = []
    elif kind.startswith("duplicate_"):
        key = kind.removeprefix("duplicate_") + "_sha256"
        rows[1][key] = rows[0][key]
    elif kind == "extra_field":
        rows[0]["approved"] = True
    elif kind == "bad_pin":
        rows[0]["local_rerun_sha256"] = "HEAD"
    else:
        monkeypatch.setattr(batch, "MAX_RESPONSES", 1)
    with pytest.raises(ValueError):
        local_batch.freeze(journal, jpin, report, rpin, rows, authorized=True)


@pytest.mark.parametrize("kind", ["missing", "extra", "reordered", "item_extra", "response_input",
                                  "response", "handoff", "supplement", "receipt", "inspection", "rerun_plan",
                                  "item_budget", "total_budget", "association_budget"])
def test_complete_batch_preflight_refuses_invalid_second_item_before_native_replay(ready_batch, monkeypatch, kind):
    args = list(ready_batch)
    items = copy.deepcopy(args[6])
    if kind == "missing":
        items.pop()
    elif kind == "extra":
        items.append(items[0])
    elif kind == "reordered":
        items.reverse()
    elif kind == "item_extra":
        items[1]["unknown"] = {}
    elif kind == "response_input":
        items[1]["response_input"][0]["note"] = "Changed response."
    elif kind in ("response", "handoff", "supplement", "receipt", "inspection", "rerun_plan"):
        items[1][kind] = reseal(items[1][kind], lambda p: p.update(unexpected=True))
    elif kind == "item_budget":
        monkeypatch.setattr(local_batch, "MAX_ITEM_BYTES", 1)
    elif kind == "total_budget":
        monkeypatch.setattr(local_batch, "MAX_INPUT_BYTES", max(len(gate.canonical(item)) for item in items))
    else:
        monkeypatch.setattr(local_batch, "MAX_TOTAL_ASSOCIATIONS", 1)
    args[6] = items
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("invalid roster reached native replay"))
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("invalid roster reached Git"))
    with pytest.raises(ValueError):
        capture(args)


def test_resealed_response_missing_generated_evidence_is_rejected_even_with_new_roster(bound, monkeypatch):
    items = [item_for(bound), item_for(bound, reviewer="reviewer-d")]
    items[1]["response"] = reseal(items[1]["response"], lambda p: p["observations"][0].update(evidence_references=[]))
    inputs = frozen(bound, items)
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("unbound response reached native replay"))
    with pytest.raises(ValueError, match="response does not reproduce"):
        capture(inputs)


def test_resealed_supplement_counts_must_match_exact_local_inspection(bound, monkeypatch):
    items = [item_for(bound)]
    value = items[0]["supplement"]

    def edit(p):
        row = p["associations"][0]
        row["local_reported_outcome_counts"]["passed"] += 1
        row["local_minus_original_outcome_counts"]["passed"] += 1

    altered = reseal(value, edit)
    items[0]["supplement"] = altered
    h = items[0]["handoff"]
    items[0]["response"] = supplement.seal_response(altered, altered["sha256"], h, h["sha256"],
                                                    "reviewer-c", items[0]["response_input"], authorized=True)
    inputs = frozen(bound, items)
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("forged supplement reached native replay"))
    with pytest.raises(ValueError, match="supplement does not reproduce"):
        capture(inputs)


def test_changed_journal_rejected_before_native_replay(bound, monkeypatch):
    args = list(frozen(bound, [item_for(bound)]))
    native = (bound[-1][-1], bound[-1][2], bound[-1][0])
    new_note = event_chain(native[2])[:1]
    new_inputs = capture_args(native, new_note)
    journal = notes.capture(*new_inputs, authorized=True)
    args[2:4] = [journal, journal["sha256"]]
    args[-1] = new_inputs
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("stale journal replayed"))
    with pytest.raises(ValueError, match="journal is stale"):
        capture(args)


@pytest.mark.parametrize("kind", ["plan_pin", "journal_pin", "report_pin", "authorization", "unpaired_resolution"])
def test_private_authorization_and_independent_pins(ready_batch, monkeypatch, kind):
    args = list(ready_batch)
    kwargs = {"authorized": True}
    if kind in ("plan_pin", "journal_pin", "report_pin"):
        args[{"plan_pin": 1, "journal_pin": 3, "report_pin": 5}[kind]] = "f"*64
    elif kind == "authorization":
        kwargs["authorized"] = False
    else:
        kwargs["resolutions_pin"] = "f"*64
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("unapproved native replay"))
    with pytest.raises(ValueError):
        local_batch.capture(*args, **kwargs)


def test_forged_ordinary_batch_proposal_cannot_replace_verified_suffix(ready_batch):
    value = capture(ready_batch)
    altered = reseal(value, lambda p: p.update(proposed_event_count=99))
    with pytest.raises(ValueError, match="does not reproduce"):
        local_batch.verify(altered, altered["sha256"], *ready_batch, authorized=True)


def test_exact_numbered_response_directory_rejects_extra_missing_and_symlink(tmp_path):
    root = tmp_path / "responses"
    root.mkdir()
    gate.write_json(root / "response-001.json", {"synthetic": 1})
    gate.write_json(root / "response-002.json", {"synthetic": 2})
    assert local_batch._read_items(root, 2) == [{"synthetic": 1}, {"synthetic": 2}]
    with pytest.raises(ValueError):
        local_batch._read_items(root, 1)
    with pytest.raises(ValueError):
        local_batch._read_items(root, 3)
    second = root / "response-002.json"
    second.unlink()
    try:
        second.symlink_to(root / "response-001.json")
    except (OSError, NotImplementedError):
        pytest.skip("symlink support required")
    with pytest.raises(ValueError, match="unexpected"):
        local_batch._read_items(root, 2)


def test_cli_freeze_capture_verify_and_snapshot(ready_batch, tmp_path, capsys):
    plan, plan_pin, journal, jpin, report, rpin, items, archives, note_inputs = ready_batch
    native = (note_inputs[-1], note_inputs[2], note_inputs[0])
    flags, events_dir = cli_files(native, tmp_path, note_inputs[4])
    archive_dir = tmp_path / "archives"
    archive_dir.mkdir()
    for version, raw in archives.items():
        (archive_dir / ("pytest-" + version + ".zip")).write_bytes(raw)
    common = ["--confirm-private-custody"]
    for name, value, pin in (("journal", journal, jpin), ("changed-test-report", report, rpin)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        common += ["--" + name, str(path), "--" + name + "-sha256", pin]
    roster_path = tmp_path / "roster.json"
    gate.write_json(roster_path, roster(items))
    plan_path = tmp_path / "batch-plan.json"
    assert local_batch.main(["freeze", *common, "--response-roster", str(roster_path),
                             "--output", str(plan_path)]) == 0
    assert gate.read_json(plan_path) == plan
    response_dir = tmp_path / "responses"
    response_dir.mkdir()
    for i, item in enumerate(items, 1):
        gate.write_json(response_dir / ("response-%03d.json" % i), item)
    flags += common[1:] + ["--archives", str(archive_dir), "--responses", str(response_dir),
                           "--batch-plan", str(plan_path), "--batch-plan-sha256", plan_pin]
    out = tmp_path / "proposal.json"
    assert local_batch.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(ready_batch)
    flags += ["--proposal", str(out), "--proposal-sha256", value["sha256"]]
    checked = tmp_path / "checked.json"
    assert local_batch.main(["verify", *flags, "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    candidate = tmp_path / "candidate"
    snapshot_out = tmp_path / "snapshot.json"
    flags += ["--candidate-directory", str(candidate)]
    assert local_batch.main(["prepare-snapshot", *flags, "--output", str(snapshot_out)]) == 0
    receipt = gate.read_json(snapshot_out)
    assert receipt["payload"]["event_count"] == 2
    checked_snapshot = tmp_path / "snapshot-checked.json"
    assert local_batch.main(["verify-snapshot", *flags, "--snapshot", str(snapshot_out),
                             "--snapshot-sha256", receipt["sha256"], "--output", str(checked_snapshot)]) == 0
    assert gate.read_json(checked_snapshot) == receipt
    assert local_batch.main(["prepare-snapshot", *flags, "--output", str(tmp_path / "again.json")]) == 2
    assert not list(events_dir.iterdir())
