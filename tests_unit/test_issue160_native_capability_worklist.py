"""Tests for the native matrix's complete advisory worklist."""
import copy

import pytest

from tools import issue160_capability_gate as cap
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_native_capability_worklist as worklist
from tools import issue160_master_traceability as trace
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_capability_matrix import ready, inputs, changed_source


@pytest.fixture
def complete(ready):
    value = matrix.capture(*ready, authorized=True)
    return value, value["sha256"], ready


def capture(args):
    return worklist.capture(*args, authorized=True)


def test_every_requirement_has_source_task_and_exact_gate_tasks(complete):
    value, pin, _ = complete
    report = capture(complete)
    p = report["payload"]
    req = matrix._index(value["payload"]["requirements"], "id")
    caps = matrix._index(value["payload"]["capabilities"], "id")
    tasks = matrix._index(p["tasks"], "task_id")
    index = matrix._index(p["requirement_task_index"], "requirement_id")
    assert set(index) == set(req)
    assert p["requirement_count"] == len(req)
    for ident, row in req.items():
        linked = [tasks[k] for k in index[ident]["task_ids"]]
        source = [item for item in linked if item["kind"] == "requirement_source"]
        assert len(source) == 1
        assert source[0]["subject"] == {"requirement_id": ident}
        assert source[0]["action"] == worklist.SOURCE_ACTIONS[row["source_state"]]
        assert source[0]["context"]["remaining_gap"] == row["remaining_gap"]
        assert source[0]["context"]["prerequisite_requirement_ids"] == row["prerequisites"]
        assert source[0]["proposed_role"] == row["owner_role_proposed"]
        assert source[0]["context"]["selected_paths"] == row["selected_paths"]
        gates = [item for item in linked if item["kind"] == "requirement_qualification"]
        assert sorted(item["subject"]["gate_category"] for item in gates) == row["linked_gate_categories"]
        for item in gates:
            category = item["subject"]["gate_category"]
            assert item["context"]["linked_capability_ids"] == sorted(
                k for k in row["linked_capability_ids"] if category in caps[k]["gate_categories"])
            assert item["context"]["qualification_established"] is False
            assert item["proposed_role"] == worklist.GATE_ROLES[category]
    assert p["native_matrix_replayed"]
    assert p["matrix_sha256"] == pin
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(item["task_closed"] is False and item["independent_review_required"] for item in tasks.values())
    assert all(p[k] is False for k in worklist.FLAGS)
    assert worklist.verify(report, report["sha256"], *complete, authorized=True) == report


def test_worklist_waves_and_role_groups_preserve_denominators(complete):
    p = capture(complete)["payload"]
    task_ids = {row["task_id"] for row in p["tasks"]}
    wave_ids = [ident for wave in p["review_waves"] for ident in wave["task_ids"]]
    role_ids = [ident for role in p["proposed_role_groups"] for ident in role["task_ids"]]
    global_ids = p["global_review_task_ids"]
    assert len(task_ids) == p["task_count"]
    assert len(role_ids) == len(set(role_ids)) == len(task_ids)
    assert set(role_ids) == task_ids
    assert not set(global_ids) & set(wave_ids)
    assert len(global_ids) + len(wave_ids) == len(task_ids)
    assert set(global_ids + wave_ids) == task_ids
    assert sum(wave["requirement_count"] for wave in p["review_waves"]) == p["requirement_count"]
    assert all(not wave["prerequisite_completion_established"] for wave in p["review_waves"])
    assert all(not role["actual_assignment_established"] for role in p["proposed_role_groups"])
    assert sum(p["task_kind_counts"].values()) == p["task_count"]


def test_global_review_required_even_when_combined_observation_green(complete):
    p = capture(complete)["payload"]
    assert p["global_integration_blockers"] == []
    globals = [item for item in p["tasks"] if item["task_id"] in p["global_review_task_ids"]]
    assert len([item for item in globals if item["kind"] == "independent_review_scope"]) == 5
    assert len([item for item in globals if item["kind"] == "dependency_source_review"]) == 2
    assert not any(item["kind"] == "checkout_blocker" for item in globals)
    assert all(item["independent_review_required"] for item in globals)


def test_missing_archives_generate_global_not_fabricated_per_requirement_failures(prepared):
    changed = list(prepared)
    changed[13:] = [None, None, None]
    args = inputs(changed)
    value = matrix.capture(*args, authorized=True)
    p = capture((value, value["sha256"], args))["payload"]
    blockers = [item for item in p["tasks"] if item["kind"] == "checkout_blocker"]
    assert [item["subject"]["label"] for item in blockers] == value["payload"]["global_integration_blockers"]
    assert all(item["context"]["applies_to_entire_checkout"] for item in blockers)
    assert not any("requirement_id" in item["subject"] for item in blockers)
    assert p["closed_requirement_count"] == 0


def test_unanchored_requirements_have_explicit_review_action(complete):
    value = complete[0]["payload"]
    p = capture(complete)["payload"]
    unanchored = set(value["unanchored_requirement_ids"])
    assert unanchored
    actual = {item["subject"]["requirement_id"] for item in p["tasks"] if
              item["kind"] == "requirement_source"
              and item["action"] == "review_scope_and_identify_missing_evidence"}
    assert actual == unanchored


def test_missing_anchor_task_and_exact_dependency_navigation(changed_source):
    args = inputs(changed_source)
    value = matrix.capture(*args, authorized=True)
    p = capture((value, value["sha256"], args))["payload"]
    row = next(item for item in p["tasks"] if item["kind"] == "requirement_source"
               and item["subject"]["requirement_id"] == "r001")
    assert row["action"] == "review_unavailable_selected_anchors"
    assert "caeval/citation_fixture.py" in row["context"]["unavailable_anchors"]
    assert 2 in row["context"]["exact_path_dependency_prs"]
    branch = next(item for item in p["tasks"] if item["kind"] == "dependency_source_review"
                  and item["subject"]["dependency_pr"] == 2)
    assert not branch["context"]["all_proposed_paths_match_candidate"]


def test_task_identity_bound_to_exact_matrix_pin(complete):
    item = capture(complete)["payload"]["tasks"][0]
    key = {"matrix_sha256": complete[1], "kind": item["kind"], "subject": item["subject"]}
    assert gate.digest(key) == item["task_id"]
    assert gate.digest(dict(key, matrix_sha256="f"*64)) != item["task_id"]


@pytest.mark.parametrize("mode", ["wrong_count", "bad_wave", "duplicate_path", "unknown_path",
                                  "wrong_gate", "unknown_capability", "wrong_proposal", "wrong_state",
                                  "incorrect_denominator", "duplicate_blocker", "closed_requirement"])
def test_malformed_matrix_refused_before_replay(complete, monkeypatch, mode):
    args = list(complete)

    def edit(p):
        row = next(item for item in p["requirements"] if item["selected_paths"])
        if mode == "wrong_count":
            p["requirement_count"] += 1
        elif mode == "bad_wave":
            row["review_wave"] += 1
        elif mode == "duplicate_path":
            row["selected_paths"].append(row["selected_paths"][0])
            row["selected_path_count"] += 1
        elif mode == "unknown_path":
            row["selected_paths"].append("caeval/unknown.py")
            row["selected_path_count"] += 1
        elif mode == "wrong_gate":
            row["linked_gate_categories"] = []
        elif mode == "unknown_capability":
            row["linked_capability_ids"].append("unknown")
        elif mode == "wrong_proposal":
            row["exact_path_dependency_prs"].append(999)
        elif mode == "wrong_state":
            row["source_state"] = "no_selected_source_anchors"
        elif mode == "incorrect_denominator":
            row["candidate_state_counts"]["present"] += 1
        elif mode == "duplicate_blocker":
            p["global_integration_blockers"] = ["same", "same"]
        else:
            row["requirement_closed"] = True

    forged = reseal(args[0], edit)
    args[:2] = [forged, forged["sha256"]]
    monkeypatch.setattr(matrix, "verify", lambda *a, **k: pytest.fail("malformed matrix replayed"))
    with pytest.raises(ValueError):
        capture(args)


def test_wrong_independent_matrix_pin_refused(complete, monkeypatch):
    args = list(complete)
    args[1] = "f"*64
    monkeypatch.setattr(matrix, "verify", lambda *a, **k: pytest.fail("wrong matrix pin replayed"))
    with pytest.raises(ValueError):
        capture(args)


def test_forged_matrix_requires_exact_native_replay(complete):
    args = list(complete)
    changed = reseal(args[0], lambda p: p["requirements"][0].update(remaining_gap="changed"))
    args[:2] = [changed, changed["sha256"]]
    with pytest.raises(ValueError, match="does not reproduce"):
        capture(args)


def test_worklist_requires_explicit_private_custody(complete, monkeypatch):
    monkeypatch.setattr(matrix, "verify", lambda *a, **k: pytest.fail("unapproved replay"))
    with pytest.raises(ValueError, match="authorization"):
        worklist.capture(*complete)


def test_resealed_worklist_cannot_close_requirements(complete):
    result = capture(complete)
    changed = reseal(result, lambda p: p.update(closed_requirement_count=1))
    with pytest.raises(ValueError, match="does not reproduce"):
        worklist.verify(changed, changed["sha256"], *complete, authorized=True)


def test_cli_worklist_replay_and_output_protection(complete, tmp_path, capsys):
    value, pin, (root, raw, mp, pp) = complete
    package = tmp_path / "package.zip"
    package.write_bytes(raw)
    matrix_path = tmp_path / "matrix.json"
    gate.write_json(matrix_path, value)
    flags = ["--repository", str(root), "--package", str(package),
             "--manifest-sha256", mp, "--package-sha256", pp,
             "--matrix", str(matrix_path), "--matrix-sha256", pin, "--confirm-private-custody"]
    out = tmp_path / "worklist.json"
    assert worklist.main(["capture", *flags, "--output", str(out)]) == 0
    result = gate.read_json(out)
    assert result == capture(complete)
    checked = tmp_path / "verified.json"
    assert worklist.main(["verify", *flags, "--report", str(out), "--report-sha256",
                          result["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == result
    for target in (out, root / "forbidden.json"):
        assert worklist.main(["capture", *flags, "--output", str(target)]) == 2
    assert str(root) not in capsys.readouterr().out
