"""Private cross-candidate review queue tests using native synthetic evidence."""
import copy

import pytest

from tools import issue160_cross_pr_capability_delta as capability
from tools import issue160_cross_pr_changed_test_paths as changed
from tools import issue160_cross_pr_review_queue as queue
from tools import issue160_cross_pr_test_assurance as assurance
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_cross_pr_changed_test_paths import changed_successor
from tests_unit.test_issue160_cross_pr_native_acceptance import successor
from tests_unit.test_issue160_cross_pr_test_assurance import inputs


def complete_inputs(previous, current, *, left_kwargs=None, right_kwargs=None):
    raw = inputs(previous, current, left_kwargs=left_kwargs, right_kwargs=right_kwargs)
    root, test_plan, tp, native_plan, native_report, handoff, old, new, left, right = raw
    test_report = assurance.capture(*raw, authorized=True)
    changed_report = changed.capture(test_report, test_report["sha256"], *raw, authorized=True)
    cap_plan = capability.freeze(native_plan["sha256"], native_report["sha256"],
                                 left[1]["sha256"], right[1]["sha256"])
    cap_report = capability.capture(root, cap_plan, cap_plan["sha256"], native_plan, native_report,
                                    handoff, old, new, left[1], right[1], authorized=True)
    plan = queue.freeze(tp, test_report["sha256"], changed_report["sha256"],
                        cap_plan["sha256"], cap_report["sha256"])
    return (root, plan, plan["sha256"], native_plan, native_report, handoff, old, new,
            left, right, test_plan, test_report, changed_report, cap_plan, cap_report)


@pytest.fixture
def ready(prepared):
    current, edited, removed = changed_successor(prepared)
    return complete_inputs(prepared, current), edited, removed


def tasks(value, group):
    return [task for task in value["payload"]["tasks"] if task["group"] == group]


def project(args):
    # Pure projection tests use complete independently constructed reports;
    # the public capture/verify tests separately prove native replay.
    return queue._project(args[2], args[11], args[12], args[14], args[9][1])


def test_native_replay_complete_queue_preserves_every_current_requirement_and_changed_path(ready):
    args, edited, removed = ready
    value = queue.capture(*args, authorized=True)
    p = value["payload"]
    assert p["all_declared_input_observations_reproduced"]
    assert p["current_matrix_sha256"] == args[9][1]["sha256"]
    assert p["native_acceptance_sha256"] == args[4]["sha256"]
    assert p["source_handoff_sha256"] == args[5]["sha256"]
    assert p["previous_identity"]["pr_number"] != p["current_identity"]["pr_number"]
    assert p["task_count"] == len(p["tasks"]) == sum(p["task_group_counts"].values())
    assert p["task_group_counts"]["current_requirement"] == args[9][1]["payload"]["requirement_count"]
    assert p["task_group_counts"]["candidate_path"] == p["unique_candidate_changed_path_count"] == 5
    assert p["unique_changed_test_path_count"] == 4
    ids = {x["task_id"] for x in p["tasks"]}
    assert len(ids) == len(p["tasks"])
    assert all(x["independent_review_required"] and not x["task_closed"] and
               not x["historical_approval_transferred"] for x in p["tasks"])
    assert all(not p[key] for key in queue.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert value == project(args)
    assert queue.verify(value, value["sha256"], *args, authorized=True) == value
    assert git(args[0], "status", "--porcelain") == ""


def test_candidate_unselected_tests_and_removed_source_are_not_hidden(ready):
    args, edited, removed = ready
    value = project(args)
    by_path = {row["subject"]["path"]: row for row in tasks(value, "candidate_path")}
    assert set(by_path) == {edited, removed, "tests_unit/test_zz_added.py",
                            "tests_unit/test_zz_symlink.py", "unrelated.txt"}
    assert "path_removed_from_current_candidate" in by_path[removed]["reasons"]
    assert "outside_both_selected_artifact_rosters" in by_path["unrelated.txt"]["reasons"]
    for path in ("tests_unit/test_zz_added.py", "tests_unit/test_zz_symlink.py"):
        assert "outside_both_selected_artifact_rosters" in by_path[path]["reasons"]
        assert "changed_test_path" in by_path[path]["reasons"]
    by_env = {(row["subject"]["path"], row["subject"]["python_version"]): row
              for row in tasks(value, "test_path_environment")}
    for version in queue.tested.VERSIONS:
        absent = by_env[(removed, version)]
        assert absent["context"]["current_source_state"] == "missing"
        assert absent["context"]["current_path_observation_state"] == "path_not_tracked_in_checkout"
        assert absent["context"]["current_reported_outcome_counts"] is None
        added = by_env[("tests_unit/test_zz_added.py", version)]
        assert added["context"]["current_path_observation_state"] == "zero_reported_outcomes"
        assert sum(added["context"]["current_reported_outcome_counts"].values()) == 0
        wrong = by_env[("tests_unit/test_zz_symlink.py", version)]
        assert wrong["context"]["current_path_observation_state"] == "tracked_path_wrong_type"
        assert wrong["context"]["in_complete_candidate_test_delta"]
        assert not wrong["context"]["in_selected_test_union"]
    assert len(by_env) == len(tasks(value, "test_path_environment"))


def test_navigation_links_are_exact_and_do_not_duplicate_review_tasks(ready):
    args, edited, _ = ready
    p = project(args)["payload"]
    rows = {task["task_id"]: task for task in p["tasks"]}
    edges = p["navigation_links"]
    assert len(edges) == p["navigation_link_count"]
    triples = {(edge["from_task_id"], edge["to_task_id"], edge["relation"]) for edge in edges}
    assert len(triples) == len(edges)
    for edge in edges:
        source, target = rows[edge["from_task_id"]], rows[edge["to_task_id"]]
        assert source["task_id"] != target["task_id"]
        if edge["relation"] == "exact_current_requirement_anchor":
            assert target["group"] == "current_requirement"
            assert target["subject"]["requirement_id"] in source["context"]["current_requirement_ids"]
        elif edge["relation"] == "same_exact_candidate_path":
            assert target["group"] == "candidate_path"
            assert target["subject"]["path"] == source["subject"]["path"]
        else:
            assert edge["relation"] == "same_exact_selected_anchor"
            assert target["group"] == "selected_anchor"
            assert target["subject"]["path"] == source["subject"]["path"]
    assert any(edge["relation"] == "same_exact_candidate_path" for edge in edges)
    assert any(edge["relation"] == "exact_current_requirement_anchor" for edge in edges)
    assert all(task["task_id"] == queue._subject_id(args[2], task["group"], task["subject"])
               for task in rows.values())


def test_unanchored_requirements_and_unavailable_anchors_remain_explicit(ready):
    args, _, _ = ready
    value = project(args)
    requirements = tasks(value, "current_requirement")
    assert any("current_requirement_has_no_selected_source_anchors" in task["reasons"]
               for task in requirements)
    assert any("current_selected_source_unavailable" in task["reasons"] for task in requirements)
    assert any("current_selected_artifact_unavailable" in task["reasons"]
               for task in tasks(value, "selected_anchor"))
    assert all(task["context"]["owner_role_proposed"] for task in requirements)


def test_historical_blocker_labels_never_become_resolutions(prepared):
    args = complete_inputs(prepared, successor(prepared),
                           left_kwargs={"failure": "3.9"},
                           right_kwargs={"versions": ("3.9", "3.11"), "supplied": ("3.9",)})
    p = project(args)["payload"]
    current = {(r["subject"]["origin"], r["subject"]["label"])
               for r in p["tasks"] if r["group"] == "current_blocker"}
    historical = {(r["subject"]["origin"], r["subject"]["label"])
                  for r in p["tasks"] if r["group"] == "historical_blocker"}
    assert ("supplemental", "pytest_job_not_successful:3.9") in historical
    assert ("supplemental", "pytest_receipt_unavailable:3.11") in current
    assert ("supplemental", "pytest_receipt_unavailable:3.12") in current
    assert current.isdisjoint(historical)
    assert not p["historical_blocker_independently_resolved"]
    assert not p["current_supplemental_observation_complete"]


@pytest.mark.parametrize("kind", ["authority", "plan_pin", "test_pin", "changed_pin", "capability_pin",
                                  "wrong_capability_plan", "changed_input_authority"])
def test_preflight_invalid_commitments_refused_before_native_replay(ready, monkeypatch, kind):
    args = list(ready[0])
    authorized = True
    if kind == "authority":
        authorized = 1
    elif kind == "plan_pin":
        args[2] = "f"*64
    elif kind == "wrong_capability_plan":
        args[13] = capability.freeze("f"*64, args[4]["sha256"], args[8][1]["sha256"], args[9][1]["sha256"])
        p = args[1]["payload"]
        args[1] = queue.freeze(p["test_plan_sha256"], p["test_assurance_sha256"], p["changed_tests_sha256"],
                               args[13]["sha256"], p["capability_delta_sha256"])
        args[2] = args[1]["sha256"]
    elif kind == "changed_input_authority":
        p = copy.deepcopy(args[12]["payload"])
        p["current_test_path_qualified"] = True
        args[12] = gate.seal(changed.SCHEMA, p)
        p = args[1]["payload"]
        args[1] = queue.freeze(p["test_plan_sha256"], p["test_assurance_sha256"], args[12]["sha256"],
                               p["capability_plan_sha256"], p["capability_delta_sha256"])
        args[2] = args[1]["sha256"]
    else:
        p = dict(args[1]["payload"])
        key = {"test_pin": "test_assurance_sha256", "changed_pin": "changed_tests_sha256",
               "capability_pin": "capability_delta_sha256"}[kind]
        p[key] = "f"*64
        args[1] = queue.freeze(*(p[key] for key in queue.PIN_FIELDS))
        args[2] = args[1]["sha256"]
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("invalid inputs reached native replay"))
    with pytest.raises(gate.GateError):
        queue.capture(*args, authorized=authorized)


def test_plan_and_task_ids_change_with_independent_commitments():
    pins = [str(i)*64 for i in range(1, 6)]
    a = queue.freeze(*pins)
    b = queue.freeze(*pins[:4], "f"*64)
    subject = {"path": "tests_unit/test_one.py", "python_version": "3.9"}
    assert a["sha256"] != b["sha256"]
    assert queue._subject_id(a["sha256"], "test_path_environment", subject) != queue._subject_id(
        b["sha256"], "test_path_environment", subject)
    assert queue._subject_id(a["sha256"], "test_path_environment", subject) != queue._subject_id(
        a["sha256"], "candidate_path", subject)
    assert queue.check_plan(a, a["sha256"]) == a["payload"]


def test_cli_freeze_requires_private_custody_and_exclusive_output(tmp_path, capsys):
    pins = [str(i)*64 for i in range(1, 6)]
    expected = queue.freeze(*pins)
    out = tmp_path / "plan.json"
    flags = ["freeze", "--output", str(out)]
    for name, value in zip(queue.PIN_FIELDS, pins):
        flags.extend(("--" + name.replace("_", "-"), value))
    assert queue.main(flags) == 2
    assert not out.exists()
    assert queue.main([*flags, "--confirm-private-custody"]) == 0
    assert capsys.readouterr().out.strip() == expected["sha256"]
    assert gate.read_json(out) == expected
    assert queue.main([*flags, "--confirm-private-custody"]) == 2


def test_resealed_worklist_is_refused_even_when_input_reports_are_valid(ready):
    args, _, _ = ready
    value = project(args)
    p = copy.deepcopy(value["payload"])
    p["tasks"][0]["task_closed"] = True
    bad = gate.seal(queue.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        queue.verify(bad, bad["sha256"], *args, authorized=True)
