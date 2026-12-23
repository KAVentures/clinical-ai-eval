"""Normalized advisory CSV exports must preserve native source denominators."""
import csv
import hashlib
import io

import pytest

from tools import issue160_native_source_reconciliation_view as view
from tools import issue160_private_source_reconciliation_csv as export
from tools import issue160_private_review_directory as directory
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_private_review_notes import native, event_chain, capture_args, cli_files, note, task
from tests_unit.test_issue160_native_source_reconciliation_view import mismatched, overlapping


def parse(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def render(native, events, table):
    return export.capture(table, *capture_args(native, events), authorized=True)


def test_branch_table_keeps_one_row_per_frozen_dependency(native):
    value = view.capture(*capture_args(native, []), authorized=True)["payload"]
    rows = parse(render(native, [], "branches"))
    assert len(rows) == value["branch_count"]
    for row, branch in zip(rows, value["branches"]):
        assert row["dependency_pr"] == str(branch["dependency_pr"])
        assert row["frozen_head_commit"] == branch["frozen_head_commit"]
        assert row["fork_commit"] == branch["fork_commit"]
        assert int(row["changed_path_references"]) == branch["changed_path_count"]
        assert sum(int(row[key]) for key in ("matches_proposal", "matches_fork_base",
                                             "different_from_both")) == branch["changed_path_count"]
        assert int(row["selected_path_references"]) + int(row["other_path_references"]) == branch["changed_path_count"]
        assert int(row["specific_path_tasks"]) + int(row["branch_only_paths"]) == branch["changed_path_count"]
        assert row["journal_task_id"] == branch["branch_note_summary"]["task_id"]
        assert row["supersession_authorized"] == "no"
        assert row["semantic_equivalence_established"] == "no"


def test_path_table_keeps_every_proposal_reference_and_exact_objects(native):
    p = view.capture(*capture_args(native, []), authorized=True)["payload"]
    rows = parse(render(native, [], "paths"))
    expected = {(str(branch["dependency_pr"]), path["path"]): (branch, path)
                for branch in p["branches"] for path in branch["paths"]}
    assert len(rows) == len(expected) == p["source_path_reference_count"]
    assert {(row["dependency_pr"], row["path"]) for row in rows} == set(expected)
    for row in rows:
        branch, path = expected[(row["dependency_pr"], row["path"])]
        assert row["candidate_state"] == path["candidate_state"]
        assert row["reviewed_main_state"] == path["reviewed_main_state"]
        for prefix, field in (("fork", "fork_entry"), ("proposed", "proposed_entry"),
                              ("reviewed_main", "reviewed_main_entry"), ("candidate", "candidate_entry")):
            item = path[field] or {}
            for suffix, key in (("mode", "mode"), ("type", "type"), ("git_oid", "oid")):
                assert row[prefix + "_" + suffix] == directory._csv_cell(item.get(key))
        assert row["branch_journal_task_id"] == branch["branch_note_summary"]["task_id"]
        assert row["semantic_review_still_required"] == "yes"
        assert row["specific_source_task_id"] == "Not observed"
        assert row["active_notes"] == "Not observed"
        selected = path["selected_artifact"] or {}
        assert row["selected_artifact"] == directory._csv_cell(path["selected_artifact"] is not None)
        assert row["artifact_kind"] == directory._csv_cell(selected.get("kind"))
        assert row["linked_requirements"] == directory._join(selected.get("linked_master_requirement_ids", []))


def test_task_table_keeps_branch_and_global_tasks_without_path_duplication(native):
    events = event_chain(native[2])
    p = view.capture(*capture_args(native, events), authorized=True)["payload"]
    rows = parse(render(native, events, "tasks"))
    assert len(rows) == p["journal_task_count"]
    assert len({row["journal_task_id"] for row in rows}) == len(rows)
    assert sum(row["kind"] == "dependency_branch" for row in rows) == p["branch_count"]
    assert sum(row["kind"] == "dependency_path" for row in rows) == p["specific_path_task_count"]
    branch = next(row for row in rows if row["journal_task_id"] == task(native[2], "dependency_branch"))
    assert branch["active_disagreements"] == "1"
    assert branch["retained_note_events"] == "3"
    blocker = next(row for row in rows if row["kind"] == "reported_blocker")
    assert blocker["blocker_origin"] == "provider_metadata"
    assert blocker["blocker_label"] == "unclassified_open_pr:999"
    assert blocker["active_followups"] == "1"
    assert all(row["task_closed"] == "no" for row in rows)


def test_specific_tasks_and_component_table_join_exactly(mismatched):
    ident = task(mismatched[2], "dependency_path")
    event = note(mismatched[2], ident, action="followup_requested", text="private source action")
    p = view.capture(*capture_args(mismatched, [event]), authorized=True)["payload"]
    paths = parse(render(mismatched, [event], "paths"))
    tasks = parse(render(mismatched, [event], "tasks"))
    components = parse(render(mismatched, [event], "components"))
    assert len(components) == p["specific_path_task_count"] > 0
    specific = {row["specific_source_task_id"]: row for row in paths
                if row["specific_source_task_id"] != "Not observed"}
    task_index = {row["source_task_id"]: row for row in tasks if row["kind"] == "dependency_path"}
    assert set(specific) == set(task_index) == {row["source_task_id"] for row in components}
    for row in components:
        path = specific[row["source_task_id"]]
        task_row = task_index[row["source_task_id"]]
        assert row["component_id"] == path["navigation_component_id"] == task_row["navigation_component_id"]
        assert row["journal_task_id"] == task_row["journal_task_id"] == path["journal_task_id"]
        assert row["dependency_pr"] == path["dependency_pr"] == task_row["dependency_pr"]
        assert row["path"] == path["path"] == task_row["path"]
        assert row["merge_conflict_established"] == "no"
    chosen = next(row for row in paths if row["journal_task_id"] == ident)
    assert chosen["active_followups"] == "1"


def test_empty_component_roster_has_header_and_no_invented_rows(native):
    raw = render(native, [], "components")
    assert parse(raw) == []
    assert b"component_id" in raw
    assert b"merge_conflict_established" in raw


def test_normalized_requirement_links_and_unique_path_denominators(native):
    p = view.capture(*capture_args(native, []), authorized=True)["payload"]
    expected = {(str(branch["dependency_pr"]), path["path"], ident)
                for branch in p["branches"] for path in branch["paths"]
                if path["selected_artifact"] is not None
                for ident in path["selected_artifact"]["linked_master_requirement_ids"]}
    links = parse(render(native, [], "requirement-links"))
    assert len(links) == len(expected)
    assert {(row["dependency_pr"], row["path"], row["requirement_id"]) for row in links} == expected
    unique = parse(render(native, [], "unique-paths"))
    assert len(unique) == p["unique_changed_path_count"]
    assert sum(int(row["proposing_dependency_count"]) for row in unique) == p["source_path_reference_count"]
    assert [row["path"] for row in unique] == [row["path"] for row in p["unique_changed_paths"]]


@pytest.mark.parametrize("table", export.TABLES)
def test_deterministic_export_and_replay_exclude_private_note_content(native, table):
    events = event_chain(native[2])
    raw = render(native, events, table)
    assert raw == render(native, events, table)
    assert export.verify(raw, hashlib.sha256(raw).hexdigest(), table,
                         *capture_args(native, events), authorized=True) == raw
    for event in events:
        assert event["payload"]["note"].encode() not in raw
        assert event["payload"]["reviewer_label"].encode() not in raw


def test_formula_guard_reused_for_native_text_fields(native):
    value = view.capture(*capture_args(native, []), authorized=True)
    value["payload"]["branches"][0]["title"] = "\u200b=HYPERLINK(\"https://invalid.example\")"
    rows = parse(export._render(value, "branches"))
    assert rows[0]["title"].startswith("'\u200b=")


def test_invalid_table_rejected_before_native_replay(native, monkeypatch):
    monkeypatch.setattr(view, "capture", lambda *a, **k: pytest.fail("invalid table replayed"))
    with pytest.raises(ValueError, match="unsupported"):
        export.capture("invented", *capture_args(native, []), authorized=True)
    with pytest.raises(ValueError, match="authorization"):
        export.capture("branches", *capture_args(native, []))


def test_invalid_csv_pin_refused_before_replay(native, monkeypatch):
    raw = render(native, [], "paths")
    monkeypatch.setattr(view, "capture", lambda *a, **k: pytest.fail("bad digest replayed"))
    with pytest.raises(ValueError, match="byte digest"):
        export.verify(raw, "f"*64, "paths", *capture_args(native, []), authorized=True)


def test_resealed_changed_csv_does_not_replace_native_replay(native):
    raw = render(native, [], "branches") + b"\n"
    with pytest.raises(ValueError, match="does not reproduce"):
        export.verify(raw, hashlib.sha256(raw).hexdigest(), "branches",
                      *capture_args(native, []), authorized=True)


def test_csv_size_limit(native, monkeypatch):
    monkeypatch.setattr(directory, "MAX_CSV_BYTES", 1)
    with pytest.raises(ValueError, match="limit"):
        render(native, [], "paths")


def test_cli_table_selection_and_exact_private_replay(native, tmp_path, capsys):
    flags, event_dir = cli_files(native, tmp_path, [])
    out = tmp_path / "paths.csv"
    assert export.main(["capture", *flags, "--table", "paths", "--output", str(out)]) == 0
    raw = out.read_bytes()
    pin = hashlib.sha256(raw).hexdigest()
    assert capsys.readouterr().out.strip() == pin
    assert raw == render(native, [], "paths")
    checked = tmp_path / "checked.csv"
    assert export.main(["verify", *flags, "--table", "paths", "--report", str(out),
                        "--report-sha256", pin, "--output", str(checked)]) == 0
    assert checked.read_bytes() == raw
    assert export.main(["verify", *flags, "--table", "branches", "--report", str(out),
                        "--report-sha256", pin, "--output", str(tmp_path / "wrong.csv")]) == 2
    for target in (out, native[0][0] / "forbidden.csv", event_dir / "forbidden.csv"):
        assert export.main(["capture", *flags, "--table", "paths", "--output", str(target)]) == 2



def test_overlapping_path_references_remain_distinct_in_exports(overlapping):
    p = view.capture(*capture_args(overlapping, []), authorized=True)["payload"]
    paths = parse(export._render({"payload": p}, "paths"))
    unique = parse(export._render({"payload": p}, "unique-paths"))
    repeated = [row for row in paths if row["path"] == "caeval/old.py"]
    assert [row["dependency_pr"] for row in repeated] == ["1", "3"]
    assert len({row["specific_source_task_id"] for row in repeated}) == 2
    assert len({row["journal_task_id"] for row in repeated}) == 2
    assert len({row["navigation_component_id"] for row in repeated}) == 1
    assert [row["candidate_state"] for row in repeated] == ["matches_proposal", "different_from_both"]
    grouped = next(row for row in unique if row["path"] == "caeval/old.py")
    assert grouped["proposing_dependency_count"] == "2"
    assert grouped["proposing_dependency_prs"] == "1; 3"
    assert len(paths) == p["source_path_reference_count"]
    assert len(unique) == p["unique_changed_path_count"]
    assert len(paths) > len(unique)


def test_empty_proposal_still_has_branch_and_journal_rows(overlapping):
    value = view.capture(*capture_args(overlapping, []), authorized=True)
    branches = parse(export._render(value, "branches"))
    paths = parse(export._render(value, "paths"))
    tasks = parse(export._render(value, "tasks"))
    empty = next(row for row in branches if row["dependency_pr"] == "5")
    assert empty["empty_proposal"] == "yes"
    assert empty["changed_path_references"] == empty["specific_path_tasks"] == "0"
    assert empty["supersession_authorized"] == "no"
    assert not any(row["dependency_pr"] == "5" for row in paths)
    matching = [row for row in tasks if row["dependency_pr"] == "5"]
    assert len(matching) == 1
    assert matching[0]["kind"] == "dependency_branch"
    assert matching[0]["journal_task_id"] == empty["journal_task_id"]
    assert matching[0]["task_closed"] == "no"


def test_prefix_component_keeps_distinct_proposals_and_paths(overlapping):
    value = view.capture(*capture_args(overlapping, []), authorized=True)
    rows = parse(export._render(value, "components"))
    prefix = [row for row in rows if row["prefix_overlap"] == "yes"]
    assert len(prefix) == 2
    assert {row["dependency_pr"] for row in prefix} == {"3", "4"}
    assert {row["path"] for row in prefix} == {"caeval/folder_path", "caeval/folder_path/child.py"}
    assert len({row["component_id"] for row in prefix}) == 1
    assert all(row["merge_conflict_established"] == "no" for row in prefix)


def test_distinct_path_note_counts_are_not_repeated_on_matching_branch_paths(overlapping):
    plan = overlapping[2]
    ident = task(plan, "dependency_branch")
    event = note(plan, ident, action="followup_requested")
    value = view.capture(*capture_args(overlapping, [event]), authorized=True)
    rows = parse(export._render(value, "paths"))
    tasks = parse(export._render(value, "tasks"))
    branch = next(row for row in tasks if row["journal_task_id"] == ident)
    assert branch["active_followups"] == "1"
    assert all(row["active_followups"] in ("0", "Not observed") for row in rows)
    assert sum(int(row["active_followups"]) for row in tasks) == 1
