"""Scoped proposal inspection is bound to the existing native review journal."""
import copy
import hashlib

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_native_source_reconciliation_view as view
from tools import issue160_private_source_preview as preview
from tools import issue160_scoped_source_inspection as inspect
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write
from tests_unit.test_issue160_native_source_reconciliation_view import mismatched, overlapping
from tests_unit.test_issue160_private_review_notes import native, capture_args, event_chain, cli_files, note, task


def select(number, path):
    return {"dependency_pr": number, "path": path}


def inputs(native, selected=None, events=()):
    args = capture_args(native, list(events))
    value = view.capture(*args, authorized=True)
    if selected is None:
        selected = [select(1, "caeval/old.py")]
    plan = inspect.freeze(value, value["sha256"], selected, authorized=True)
    return plan, plan["sha256"], value, value["sha256"], *args


def capture(args):
    return inspect.capture(*args, authorized=True)


def path_row(value, number, path):
    branch = next(row for row in value["payload"]["branches"] if row["dependency_pr"] == number)
    return branch, next(row for row in branch["paths"] if row["path"] == path)


def test_branch_only_matching_path_is_inspectable_without_new_task(native):
    args = inputs(native)
    plan, _, value = args[:3]
    subject = plan["payload"]["selected_references"][0]
    branch, path = path_row(value, 1, "caeval/old.py")
    assert path["specific_path_task"] is None
    assert subject["review_task_state"] == "branch_review_only"
    assert subject["source_task_id"] == branch["branch_source_task_id"]
    assert subject["journal_task_id"] == branch["branch_note_summary"]["task_id"]
    assert subject["selection_id"] != subject["source_task_id"]
    assert subject["path_observation_sha256"] == gate.digest(path)
    assert subject["branch_observation_sha256"] == gate.digest(branch)
    p = capture(args)["payload"]
    assert p["selected_reference_count"] == p["selected_branch_only_reference_count"] == 1
    assert p["selected_specific_path_reference_count"] == 0
    assert p["unselected_reference_count"] == p["total_source_path_reference_count"] - 1
    assert p["unique_regular_blob_objects_considered"] == 2
    assert p["unique_blob_bytes_read"] == len(b"not executed\nprotected change\n")
    row = p["previews"][0]
    assert row["selection_id"] == subject["selection_id"]
    assert row["source_task_id"] == subject["source_task_id"]
    assert row["journal_task_id"] == subject["journal_task_id"]
    assert row["sides"]["fork"]["content_sha256"] == hashlib.sha256(b"not executed\n").hexdigest()
    assert row["sides"]["proposed"]["content_sha256"] == hashlib.sha256(b"protected change\n").hexdigest()
    assert row["comparisons"][0]["state"] == "text_difference"
    assert row["comparisons"][1]["state"] == "exact_entry_equal"
    assert "-not executed\n" in row["comparisons"][0]["diff_lines"]
    assert "+protected change\n" in row["comparisons"][0]["diff_lines"]
    assert row["new_review_task_created"] is False
    assert row["task_closed"] is False
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in inspect.FLAGS)
    assert git(native[0][0], "status", "--porcelain") == ""


def test_added_path_preserves_absence_distinct_from_empty_blob(native):
    args = inputs(native, [select(1, "caeval/new.py")])
    row = capture(args)["payload"]["previews"][0]
    assert row["sides"]["fork"]["entry"] is None
    assert row["sides"]["fork"]["preview_state"] == "path_absent"
    assert row["sides"]["main"]["preview_state"] == "path_absent"
    assert row["sides"]["proposed"]["preview_state"] == "text_available"
    assert row["comparisons"][0]["state"] == "text_difference"
    assert row["comparisons"][1]["state"] == "exact_entry_equal"


def test_specific_path_task_preserves_exact_existing_context(mismatched):
    args = inputs(mismatched, [select(1, "caeval/old.py")])
    subject = args[0]["payload"]["selected_references"][0]
    _, source = path_row(args[2], 1, "caeval/old.py")
    task = source["specific_path_task"]
    assert task is not None
    assert subject["review_task_state"] == "specific_path_review_required"
    assert subject["source_task_id"] == task["source_task_id"]
    assert subject["journal_task_id"] == task["note_summary"]["task_id"]
    p = capture(args)["payload"]
    assert p["selected_specific_path_reference_count"] == 1
    assert p["selected_branch_only_reference_count"] == 0
    row = p["previews"][0]
    assert row["candidate_state"] == "matches_fork_base"
    assert row["review_reasons"] == task["review_reasons"]
    assert row["comparisons"][1]["state"] == "text_difference"
    assert row["comparisons"][2]["state"] == "exact_entry_equal"
    assert row["new_review_task_created"] is False


def test_repeated_path_across_proposals_is_distinct_and_blob_reads_are_reused(overlapping):
    args = inputs(overlapping, [select(3, "caeval/old.py"), select(1, "caeval/old.py")])
    p = capture(args)["payload"]
    rows = p["previews"]
    assert [row["dependency_pr"] for row in rows] == [3, 1]
    assert len({row["selection_id"] for row in rows}) == 2
    assert len({row["journal_task_id"] for row in rows}) == 2
    assert len({row["source_task_id"] for row in rows}) == 2
    assert p["unique_regular_blob_objects_considered"] == 3
    assert p["unique_blob_bytes_read"] == len(b"not executed\nprotected change\nalternative source\n")
    assert rows[0]["candidate_state"] == "different_from_both"
    assert rows[1]["candidate_state"] == "matches_proposal"
    assert rows[0]["sides"]["candidate"] == rows[1]["sides"]["candidate"]


def test_unselected_source_blob_never_read(native, monkeypatch):
    args = inputs(native)
    _, selected = path_row(args[2], 1, "caeval/old.py")
    permitted = {entry["oid"] for key in ("fork_entry", "proposed_entry", "reviewed_main_entry",
                                         "candidate_entry") if (entry := selected[key]) is not None}
    original = preview.BlobReader._read
    seen = []

    def spy(self, entry):
        assert entry["oid"] in permitted
        seen.append(entry["oid"])
        return original(self, entry)

    monkeypatch.setattr(preview.BlobReader, "_read", spy)
    p = capture(args)["payload"]
    assert len(seen) == len(set(seen)) == p["unique_regular_blob_objects_considered"]
    assert set(seen) == permitted
    assert len(p["previews"]) == 1


def test_worktree_edits_do_not_change_exact_pinned_source_preview(native):
    args = inputs(native)
    before = capture(args)
    write(native[0][0], "caeval/old.py", "private uncommitted content\n")
    after = capture(args)
    assert before == after
    assert "private uncommitted content" not in str(after)


def test_note_chain_context_is_bound_but_note_text_and_labels_are_excluded(native):
    events = event_chain(native[2])
    args = inputs(native, events=events)
    empty = inputs(native)
    subject = args[0]["payload"]["selected_references"][0]
    other = empty[0]["payload"]["selected_references"][0]
    assert subject["selection_id"] != other["selection_id"]
    assert subject["source_task_id"] == other["source_task_id"]
    p = capture(args)["payload"]
    assert p["review_journal_sha256"] == args[2]["payload"]["review_journal_sha256"]
    assert p["review_journal_sha256"] != empty[2]["payload"]["review_journal_sha256"]
    for event in events:
        assert event["payload"]["note"] not in str(p)
        assert event["payload"]["reviewer_label"] not in str(p)


@pytest.mark.parametrize("selection", [
    [], None, "path", [select(999, "caeval/old.py")],
    [select(1, "../private.py")], [select(1, "/private.py")],
    [select(True, "caeval/old.py")], [select(1, "unselected.py")],
    [select(1, "caeval/old.py"), select(1, "caeval/old.py")],
    [{"dependency_pr": 1, "path": "caeval/old.py", "source": "invented"}],
])
def test_bad_selection_rejected_before_source_reads(native, selection, monkeypatch):
    value = view.capture(*capture_args(native, []), authorized=True)
    monkeypatch.setattr(preview.BlobReader, "_read", lambda *a: pytest.fail("invalid selection accessed source"))
    with pytest.raises(ValueError):
        inspect.freeze(value, value["sha256"], selection, authorized=True)


def test_freeze_is_metadata_only(native, monkeypatch):
    value = view.capture(*capture_args(native, []), authorized=True)
    monkeypatch.setattr(gate, "Git", lambda *a: pytest.fail("metadata freeze accessed Git"))
    plan = inspect.freeze(value, value["sha256"], [select(1, "caeval/old.py")], authorized=True)
    assert plan["payload"]["selected_reference_count"] == 1


def test_selection_budget_is_enforced(native, monkeypatch):
    value = view.capture(*capture_args(native, []), authorized=True)
    monkeypatch.setattr(inspect, "MAX_SELECTED", 1)
    with pytest.raises(ValueError, match="bounded"):
        inspect.freeze(value, value["sha256"], [select(1, "caeval/old.py"),
                       select(1, "caeval/new.py")], authorized=True)


def test_explicit_authorization_before_native_replay(native, monkeypatch):
    args = inputs(native)
    monkeypatch.setattr(view, "verify", lambda *a, **k: pytest.fail("unauthorized replay"))
    with pytest.raises(ValueError, match="authorization"):
        inspect.capture(*args)
    with pytest.raises(ValueError, match="authorization"):
        inspect.freeze(args[2], args[3], [select(1, "caeval/old.py")])


@pytest.mark.parametrize("position", [1, 3])
def test_wrong_pin_refused_before_replay(native, monkeypatch, position):
    args = list(inputs(native))
    args[position] = "f"*64
    monkeypatch.setattr(view, "verify", lambda *a, **k: pytest.fail("bad pin replayed"))
    with pytest.raises(ValueError):
        capture(args)


@pytest.mark.parametrize("field,replacement", [
    ("selection_id", "f"*64), ("journal_task_id", "f"*64),
    ("source_task_id", "f"*64), ("path_observation_sha256", "f"*64),
    ("branch_observation_sha256", "f"*64), ("review_task_state", "specific_path_review_required"),
])
def test_resealed_plan_context_rejected_before_replay(native, monkeypatch, field, replacement):
    args = list(inputs(native))
    changed = reseal(args[0], lambda p: p["selected_references"][0].update({field: replacement}))
    args[:2] = [changed, changed["sha256"]]
    monkeypatch.setattr(view, "verify", lambda *a, **k: pytest.fail("bad context replayed"))
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_forged_reconciliation_requiring_new_selection_still_needs_native_replay(native, monkeypatch):
    args = list(inputs(native))
    def edit(p):
        p["branches"][0]["paths"][0]["candidate_entry"] = None
    altered = reseal(args[2], edit)
    plan = inspect.freeze(altered, altered["sha256"], [select(1, "caeval/old.py")], authorized=True)
    args[:4] = [plan, plan["sha256"], altered, altered["sha256"]]
    monkeypatch.setattr(preview.BlobReader, "_read", lambda *a: pytest.fail("forged view accessed source"))
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_wrong_journal_events_cannot_replay_an_old_selection(native, monkeypatch):
    args = list(inputs(native))
    events = event_chain(native[2])
    args[-3] = events
    args[-2] = [event["sha256"] for event in events]
    monkeypatch.setattr(preview.BlobReader, "_read", lambda *a: pytest.fail("changed journal accessed source"))
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_output_budget_fails_closed(native, monkeypatch):
    args = inputs(native)
    monkeypatch.setattr(inspect, "MAX_REPORT_BYTES", 1)
    with pytest.raises(ValueError, match="budget exceeded"):
        capture(args)


def test_original_preview_blob_limits_are_inherited(native, monkeypatch):
    args = inputs(native)
    monkeypatch.setattr(preview, "MAX_TOTAL_BLOB_BYTES", 1)
    p = capture(args)["payload"]
    assert p["unique_blob_bytes_read"] == 0
    assert p["previews"][0]["sides"]["proposed"]["preview_state"] == "aggregate_blob_budget"
    assert p["previews"][0]["comparisons"][0]["state"] == "text_preview_unavailable"
    assert p["previews"][0]["comparisons"][1]["state"] == "exact_entry_equal"


def test_report_reproduces_exactly_and_resealed_semantic_claim_is_rejected(native):
    args = inputs(native)
    value = capture(args)
    assert inspect.verify(value, value["sha256"], *args, authorized=True) == value
    bad = reseal(value, lambda p: p.update(semantic_equivalence_established=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        inspect.verify(bad, bad["sha256"], *args, authorized=True)


def cli_inspection(native, tmp_path, events=(), selected=None):
    if selected is None:
        selected = [select(1, "caeval/old.py")]
    args = inputs(native, selected, events)
    flags, event_dir = cli_files(native, tmp_path, list(events))
    reconciliation = tmp_path / "reconciliation.json"
    gate.write_json(reconciliation, args[2])
    common = ["--reconciliation", str(reconciliation), "--reconciliation-sha256", args[3]]
    selection = tmp_path / "selection.json"
    gate.write_json(selection, selected)
    plan = tmp_path / "inspection-plan.json"
    assert inspect.main(["freeze", *common, "--selection", str(selection), "--output", str(plan),
                         "--confirm-private-custody"]) == 0
    assert gate.read_json(plan) == args[0]
    flags += common + ["--inspection-plan", str(plan), "--inspection-plan-sha256", args[1]]
    return args, flags, event_dir


def test_cli_freeze_capture_verify_and_output_protection(native, tmp_path, capsys):
    events = event_chain(native[2])
    args, flags, directory = cli_inspection(native, tmp_path, events)
    capsys.readouterr()
    out = tmp_path / "inspection.json"
    assert inspect.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(args)
    assert capsys.readouterr().out.strip() == value["sha256"]
    checked = tmp_path / "verified.json"
    assert inspect.main(["verify", *flags, "--report", str(out), "--report-sha256", value["sha256"],
                         "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    for target in (out, native[0][0] / "forbidden.json", directory / "forbidden.json"):
        assert inspect.main(["capture", *flags, "--output", str(target)]) == 2
    output = capsys.readouterr()
    assert all(event["payload"]["note"] not in output.out + output.err for event in events)
    assert "protected change" not in output.out + output.err
