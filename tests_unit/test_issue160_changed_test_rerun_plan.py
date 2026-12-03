"""Focused selection must be explicit, bounded and bound to the exact report."""
import copy

import pytest

from tools import issue160_changed_test_rerun_plan as plan
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_native_changed_test_evidence import (
    CHANGED, UNCHANGED, EXTRA, ready, capture, fixture,
)
from tests_unit.test_issue160_combined_candidate_evidence import prepared, prepare, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit


def select(report, paths=(CHANGED,)):
    return plan.freeze(report, report["sha256"],
                       {"selections": [{"path": path, "reason": "Independent follow-up requested"}
                                       for path in paths]}, authorized=True)


def test_native_worklist_and_plan_are_deterministic(ready):
    report = capture(ready)
    work = plan.worklist(report, report["sha256"], authorized=True)
    p = work["payload"]
    assert p["identity"] == report["payload"]["identity"]
    assert p["candidate_tree_sha256"] == report["payload"]["candidate_tree_sha256"]
    assert p["changed_test_path_count"] == p["selectable_test_path_count"] == 1
    assert p["review_category_counts"]["passing_observations_only"] == 1
    assert p["paths"][0]["path"] == CHANGED
    assert p["paths"][0]["review_context_task_ids"] == report["payload"]["changed_test_paths"][0]["review_context_task_ids"]
    assert p["integration_blockers"] == report["payload"]["observed_integration_blockers"]
    assert all(p[key] is False for key in plan.FLAGS)
    frozen = select(report)
    q = frozen["payload"]
    assert q["selected_paths"] == [CHANGED]
    assert q["selection_count"] == 1
    assert q["worklist_sha256"] == work["sha256"]
    assert q["selections"][0]["review_category"] == "passing_observations_only"
    assert q["selections"][0]["operator_reason"] == "Independent follow-up requested"
    assert all(q[key] is False for key in plan.FLAGS)
    assert plan.verify(frozen, frozen["sha256"], report, report["sha256"], authorized=True) == frozen
    assert select(report) == frozen
    assert git(ready[0][0][0], "status", "--porcelain") == ""


@pytest.mark.parametrize("kind", ["adverse", "zero", "skip", "missing", "global_failure"])
def test_observation_categories_do_not_rank_clinical_risk(prepared, kind):
    kwargs = {}
    if kind == "adverse":
        kwargs = dict(failure="3.12", reports={"3.12": [("call", "failed", CHANGED)]})
    elif kind == "zero":
        kwargs = dict(reports={"3.12": [("call", "passed", UNCHANGED)]})
    elif kind == "skip":
        kwargs = dict(reports={"3.12": [("setup", "skipped", CHANGED), ("call", "passed", UNCHANGED)]})
    elif kind == "missing":
        kwargs = dict(supplied=("3.9", "3.11"))
    else:
        kwargs = dict(failure="3.12", reports={"3.12": [("call", "passed", CHANGED), ("call", "failed", UNCHANGED)]})
    report = capture(fixture(prepared, **kwargs))
    p = plan.worklist(report, report["sha256"], authorized=True)["payload"]
    expected = {"adverse": "adverse_outcomes_observed", "zero": "missing_or_zero_observations",
                "skip": "skipped_outcomes_observed", "missing": "missing_or_zero_observations",
                "global_failure": "global_job_not_successful"}[kind]
    assert p["paths"][0]["review_category"] == expected
    assert p["review_category_counts"][expected] == 1
    assert p["paths"][0]["selectable_for_focused_rerun"]
    assert select(report)["payload"]["selections"][0]["review_category"] == expected


def test_removed_test_is_visible_but_cannot_be_selected(graph):
    root, *_ = graph
    (root / CHANGED).unlink()
    commit(root, "omit proposed test")
    report = capture(fixture(prepare(graph), versions=()))
    p = plan.worklist(report, report["sha256"], authorized=True)["payload"]
    assert p["paths"][0]["review_category"] == "source_unavailable"
    assert not p["paths"][0]["selectable_for_focused_rerun"]
    with pytest.raises(ValueError, match="not a present changed test"):
        select(report)


def test_all_actual_changed_test_paths_are_selectable_not_only_mapped_ones(graph):
    root, *_ = graph
    write(root, EXTRA, "not executed\n")
    commit(root, "integration-only test")
    report = capture(fixture(prepare(graph)))
    one = select(report, (CHANGED, EXTRA))
    two = select(report, (EXTRA, CHANGED))
    assert one == two
    assert one["payload"]["selected_paths"] == sorted((CHANGED, EXTRA))
    assert one["payload"]["selection_count"] == 2


@pytest.mark.parametrize("bad_path", [UNCHANGED, "tests_unit/no-such.py", "../secret.py",
                                      "tests_unit/test.py::test_case", "tools/test.py",
                                      "tests_unit/test.py\n", "tests_unit/.git/test.py",
                                      "tests_unit\\test.py", "tests_unit/../test.py", None])
def test_unselected_or_unsafe_paths_refused(ready, bad_path):
    report = capture(ready)
    with pytest.raises(ValueError):
        select(report, (bad_path,))


@pytest.mark.parametrize("spec", [
    {"selections": []}, {"selections": "all"}, {"selections": [None]},
    {"selections": [{"path": CHANGED}]},
    {"selections": [{"path": CHANGED, "reason": "", "approved": True}]},
    {"selections": [{"path": CHANGED, "reason": "ok"}, {"path": CHANGED, "reason": "duplicate"}]},
])
def test_explicit_selection_schema(ready, spec):
    report = capture(ready)
    with pytest.raises(ValueError):
        plan.freeze(report, report["sha256"], spec, authorized=True)


@pytest.mark.parametrize("reason", ["", " ", " untrimmed", "two\nlines", "x"*1025, None, 1, True])
def test_operator_reason_bounds(reason):
    with pytest.raises(ValueError):
        plan._reason(reason)


@pytest.mark.parametrize("field,value", [
    ("selection_count", 99), ("selected_paths", [UNCHANGED]), ("rerun_executed", True),
    ("original_ci_superseded", True), ("worklist_sha256", "f"*64),
    ("candidate_tree_sha256", "f"*64), ("closed_task_count", 1),
])
def test_resealed_plan_does_not_change_frozen_selection(ready, field, value):
    report = capture(ready)
    frozen = select(report)
    forged = reseal(frozen, lambda p: p.update({field: value}))
    with pytest.raises(ValueError, match="does not reproduce"):
        plan.verify(forged, forged["sha256"], report, report["sha256"], authorized=True)


@pytest.mark.parametrize("kind", ["authority", "path_count", "env_order", "receipt", "source", "outcome",
                                  "counts", "task_link", "closure", "job"])
def test_retained_report_structural_inconsistency_refused(ready, kind):
    report = capture(ready)

    def edit(p):
        row = p["changed_test_paths"][0]
        env = row["environments"][0]
        if kind == "authority":
            p["implementation_test_coverage_established"] = True
        elif kind == "path_count":
            p["changed_test_path_count"] = 99
        elif kind == "env_order":
            row["environments"].reverse()
        elif kind == "receipt":
            env["receipt_sha256"] = "f"*64
        elif kind == "source":
            row["candidate_source_state"] = "missing"
        elif kind == "outcome":
            env["path_observation_state"] = "zero_reported_outcomes"
        elif kind == "counts":
            env["reported_outcome_count"] += 1
        elif kind == "task_link":
            row["direct_source_journal_task_ids"] = ["f"*64]
        elif kind == "closure":
            row["review_task_closed"] = True
        else:
            env["job_required_success_observed"] = False

    altered = reseal(report, edit)
    with pytest.raises(ValueError):
        plan.worklist(altered, altered["sha256"], authorized=True)


def test_independent_pin_and_private_authorization_required(ready):
    report = capture(ready)
    frozen = select(report)
    with pytest.raises(ValueError, match="authorization"):
        plan.worklist(report, report["sha256"])
    with pytest.raises(ValueError):
        plan.worklist(report, "f"*64, authorized=True)
    with pytest.raises(ValueError):
        plan.verify(frozen, "f"*64, report, report["sha256"], authorized=True)
    with pytest.raises(ValueError):
        plan.verify(frozen, frozen["sha256"], report, "f"*64, authorized=True)


def test_cli_worklist_explicit_plan_and_replay(ready, tmp_path, capsys):
    report = capture(ready)
    retained = tmp_path / "report.json"
    spec = tmp_path / "selection.json"
    gate.write_json(retained, report)
    gate.write_json(spec, {"selections": [{"path": CHANGED, "reason": "Independent follow-up requested"}]})
    flags = ["--report", str(retained), "--report-sha256", report["sha256"], "--confirm-private-custody"]
    work, frozen, checked = (tmp_path / name for name in ("work.json", "plan.json", "checked.json"))
    assert plan.main(["worklist", *flags, "--output", str(work)]) == 0
    assert gate.read_json(work) == plan.worklist(report, report["sha256"], authorized=True)
    assert plan.main(["freeze", *flags, "--spec", str(spec), "--output", str(frozen)]) == 0
    value = gate.read_json(frozen)
    assert value == select(report)
    assert plan.main(["verify", *flags, "--plan", str(frozen), "--plan-sha256", value["sha256"],
                      "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    assert capsys.readouterr().out.splitlines()[-1] == value["sha256"]
    assert plan.main(["freeze", *flags, "--spec", str(spec), "--output", str(retained)]) == 2
