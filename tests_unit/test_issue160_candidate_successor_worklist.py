"""Manual cross-PR review tasks preserve exact source and current evidence scope."""
import copy
import csv
import io

import pytest

from tools import issue160_candidate_successor_handoff as handoff
from tools import issue160_candidate_successor_worklist as worklist
from tools import issue160_candidate_review_worklist as original
from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_candidate_successor_handoff import (
    ready, prepared, graph, observation_inputs, successor_plan, successor_assessment,
)
from tests_unit.test_issue160_combined_candidate_evidence import observe, reseal
from tests_unit.test_issue160_citation_traceability import git, write, commit


def task_inputs(args, old=None, new=None):
    inputs = (*observation_inputs(args), old, None if old is None else old["sha256"],
              new, None if new is None else new["sha256"])
    observed = handoff.observe(*inputs, authorized=True)
    return observed, observed["sha256"], *inputs


def capture(inputs):
    return worklist.capture(*inputs, authorized=True)


def all_tasks(p):
    return (p["source_review_tasks"] + p["current_observation_tasks"] +
            (p["unanchored_requirement_tasks"] or []) + p["independent_review_tasks"])


def test_missing_assessment_creates_collection_task_not_empty_blocker_count(ready):
    inputs = task_inputs(ready)
    report = capture(inputs)
    p = report["payload"]
    assert p["source_review_task_count"] == 1
    assert p["current_blocker_count"] is None
    assert p["unanchored_requirement_count"] is None
    assert p["unanchored_requirement_tasks"] is None
    assert p["historical_blocker_observations"] is None
    assert p["collection_task_count"] == 1
    assert p["successor_assessment_state"] == "not_supplied"
    assert not p["successor_observation_complete"]
    row, = p["current_observation_tasks"]
    assert row["action"] == "obtain_independent_successor_combined_assessment"
    assert row["subject"] == ready[3]["identity"]["pr_number"]
    assert row["detail"]["identity"] == ready[3]["identity"]
    assert row["reported_blocker"] is None
    assert p["independent_review_task_count"] == 5
    assert p["task_count"] == 7
    assert sum(group["task_count"] for group in p["navigation_groups"]) == p["task_count"]
    assert len({row["task_id"] for row in all_tasks(p)}) == p["task_count"]
    assert all(row["manual_review_required"] and not row["independently_resolved"]
               and not row["action_executed"] for row in all_tasks(p))
    assert all(p[key] is False for key in worklist.FLAGS)
    assert worklist.verify(report, report["sha256"], *inputs, authorized=True) == report


def test_source_task_binds_exact_path_row_not_copied_content(ready):
    inputs = task_inputs(ready)
    source = inputs[9]
    p = capture(inputs)["payload"]
    source_row, = source["payload"]["paths"]
    task, = p["source_review_tasks"]
    assert task["subject"] == source_row["path"]
    assert task["source_row_sha256"] == gate.digest(source_row)
    assert task["detail"]["delta_kinds"] == source_row["delta_kinds"]
    assert task["detail"]["changed_scopes"] == ["head", "checkout"]
    assert task["detail"]["classification"] == "head+checkout"
    assert task["observed_state"] == "changed_source_entries"
    assert "entries" not in task["detail"]
    assert task["task_id"] == gate.digest({
        "scope_sha256": source["sha256"], "kind": "source_path", "subject": source_row["path"]})


def test_checkout_only_task_explicitly_distinguished(prepared):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old, mutate=False, merge_only=True)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    p = capture(task_inputs(args))["payload"]
    row, = p["source_review_tasks"]
    assert row["subject"] == "merge-only-successor.py"
    assert row["observed_state"] == "checkout_only_change"
    assert row["detail"]["changed_scopes"] == ["checkout"]


@pytest.mark.parametrize("incomplete", [False, True])
def test_current_tasks_reuse_canonical_blocker_classification(prepared, tmp_path, incomplete):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    previous = observe(prepared)
    current = successor_assessment(prepared, new, tmp_path, incomplete=incomplete)
    inputs = task_inputs(args, previous, current)
    p = capture(inputs)["payload"]
    latest = inputs[0]["payload"]["successor_assessment"]
    assert p["collection_task_count"] == 0
    assert p["current_blocker_count"] == len(latest["blockers"])
    assert p["historical_blocker_observations"] == []
    assert p["successor_observation_complete"] is (not incomplete)
    assert p["unanchored_requirement_count"] == len(latest["source"]["unanchored_requirements"])
    for row in p["current_observation_tasks"]:
        label = row["reported_blocker"]
        expected = original._classify(label, latest)
        for key in ("group", "action", "observed_state", "role_proposed"):
            assert row[key] == expected[key]
        assert row["detail"]["classified_subject"] == expected["subject"]
        assert row["detail"]["observation"] == expected["detail"]
    assert {row["reported_blocker"] for row in p["current_observation_tasks"]} == set(latest["blockers"])
    if incomplete:
        assert any(row["group"] == "workflow_execution" for row in p["current_observation_tasks"])
    else:
        assert p["current_observation_tasks"] == []
        assert p["independent_review_tasks"]
        assert not p["successor_handoff_completed"]


def test_previous_blockers_without_current_assessment_are_not_resolved(prepared):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    modified = list(prepared)
    modified[13:] = [None, None, None]
    previous = observe(modified)
    p = capture(task_inputs(args, previous))["payload"]
    assert p["historical_blocker_observations"]
    assert {row["reported_blocker"] for row in p["historical_blocker_observations"]} == set(
        previous["payload"]["integration_observation_blockers"])
    assert all(row["successor_observation_state"] == "successor_assessment_not_supplied"
               and not row["independently_resolved"] for row in p["historical_blocker_observations"])
    assert p["current_blocker_count"] is None


def test_disappearing_historical_blockers_are_not_independent_resolution(prepared, tmp_path):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    modified = list(prepared)
    modified[13:] = [None, None, None]
    previous = observe(modified)
    current = successor_assessment(prepared, new, tmp_path)
    p = capture(task_inputs(args, previous, current))["payload"]
    assert p["current_blocker_count"] == 0
    assert p["historical_blocker_observations"]
    assert all(row["successor_observation_state"] == "no_longer_observed"
               and not row["independently_resolved"] for row in p["historical_blocker_observations"])
    assert not p["historical_blockers_resolved"]


def test_still_observed_historical_labels_remain_current_tasks(prepared, tmp_path):
    root = prepared[0]
    old = copy.deepcopy(prepared[7]["ci_plan"])
    new = successor_plan(root, old)
    args = root, old, ci.pin_plan(old), new, ci.pin_plan(new)
    modified = list(prepared)
    modified[13:] = [None, None, None]
    previous = observe(modified)
    current = successor_assessment(prepared, new, tmp_path, incomplete=True)
    p = capture(task_inputs(args, previous, current))["payload"]
    current_labels = {row["reported_blocker"] for row in p["current_observation_tasks"]}
    for row in p["historical_blocker_observations"]:
        assert (row["successor_observation_state"] == "still_observed") == (
            row["reported_blocker"] in current_labels)
        assert not row["independently_resolved"]


@pytest.mark.parametrize("kind", ["authority", "task_count", "task_pin", "closed_count"])
def test_worklist_resealed_claims_cannot_substitute_for_replay(ready, kind):
    inputs = task_inputs(ready)
    value = capture(inputs)
    def edit(p):
        if kind == "authority":
            p["merge_authorized"] = True
        elif kind == "task_count":
            p["task_count"] = 0
        elif kind == "task_pin":
            p["source_review_tasks"][0]["source_row_sha256"] = "f"*64
        else:
            p["closed_requirement_count"] = 1
    forged = reseal(value, edit)
    with pytest.raises(ValueError, match="does not reproduce"):
        worklist.verify(forged, forged["sha256"], *inputs, authorized=True)


def test_worklist_bad_observation_pin_fails_before_projection(ready, monkeypatch):
    inputs = task_inputs(ready)
    monkeypatch.setattr(worklist, "_project", lambda *a: pytest.fail("invalid report reached projection"))
    with pytest.raises(ValueError):
        capture((inputs[0], "f"*64, *inputs[2:]))
    with pytest.raises(ValueError):
        worklist.capture(*inputs)


def test_worklist_budget_refuses_instead_of_truncating(ready, monkeypatch):
    inputs = task_inputs(ready)
    monkeypatch.setattr(worklist, "MAX_TASKS", 1)
    with pytest.raises(ValueError, match="task budget"):
        capture(inputs)


def test_private_csv_rows_match_tasks_and_are_formula_safe(ready):
    root, old, pp, new, _ = ready
    git(root, "checkout", "combined")
    write(root, "=private-formula.py", "VALUE = 1\n")
    head = commit(root, "formula-like path")
    ident = new["identity"]
    ident["head_sha"] = head
    ident["checkout_tree_sha"] = git(root, "rev-parse", head+"^{tree}")
    ident["checkout_sha"] = git(root, "commit-tree", ident["checkout_tree_sha"],
                                "-p", ident["base_sha"], "-p", head, "-m", "formula-safe fixture")
    args = root, old, pp, new, ci.pin_plan(new)
    inputs = task_inputs(args)
    value = capture(inputs)
    p = value["payload"]
    raw = worklist.export_csv(value, value["sha256"], *inputs, authorized=True)
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
    assert len(rows) == p["task_count"]
    assert [row["task_id"] for row in rows] == [row["task_id"] for row in all_tasks(p)]
    assert any(row["subject"] == "'=private-formula.py" for row in rows)
    assert any(row["subject"] == "=private-formula.py" for row in p["source_review_tasks"])
    assert all(row["manual_review_required"] == "yes" and row["action_executed"] == "no" for row in rows)


def test_cli_capture_verify_export_exact_worklist(ready, tmp_path):
    inputs = task_inputs(ready)
    observation, op, root, plan, pp, previous, previous_pin, successor, successor_pin, source, sp, *_ = inputs
    common = ["--repository", str(root), "--confirm-private-custody"]
    for label, value, pin in (("observation", observation, op), ("handoff-plan", plan, pp),
                              ("previous-ci-plan", previous, previous_pin),
                              ("successor-ci-plan", successor, successor_pin), ("source", source, sp)):
        path = tmp_path / (label+".json")
        gate.write_json(path, value)
        common += ["--"+label, str(path), "--"+label+"-sha256", pin]
    output = tmp_path / "worklist.json"
    assert worklist.main(["capture", *common, "--output", str(output)]) == 0
    value = gate.read_json(output)
    assert value == capture(inputs)
    common += ["--worklist", str(output), "--worklist-sha256", value["sha256"]]
    verified = tmp_path / "verified.json"
    assert worklist.main(["verify", *common, "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value
    navigation = tmp_path / "worklist.csv"
    assert worklist.main(["csv", *common, "--output", str(navigation)]) == 0
    assert navigation.read_bytes() == worklist.export_csv(value, value["sha256"], *inputs, authorized=True)
    assert worklist.main(["csv", *common, "--output", str(root/"forbidden.csv")]) == 2
    assert worklist.main(["csv", *common, "--output", str(navigation)]) == 2
