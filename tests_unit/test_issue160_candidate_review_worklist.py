"""Manual worklist tests; never exercise live provider or clinical actions."""
import pytest

from tools import issue160_candidate_history as history
from tools import issue160_candidate_review_worklist as worklist
from tools import issue160_ci_evidence as ci
from tools import issue160_citation_ci_evidence as citation
from tools import issue160_release_evidence as release
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_candidate_history import observations, freeze, write_inputs
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph


@pytest.fixture
def latest():
    execution = {"status": "in_progress", "conclusion": None}
    return {
        "identity": {"run_id": 88},
        "source": {"dependencies_requiring_review": [162], "missing_anchors": ["R-01"]},
        "workflow": execution,
        "jobs": {name: dict(execution) for name in ci.REQUIRED_STEPS},
        "citation_steps": {name: dict(execution) for name in citation.STEPS},
        "payload_steps": {name: dict(execution) for name in release.STEPS},
        "archive_report_pins": {"signing_acceptance": None, "citation_acceptance": "a"*64,
                                "payload_comparison": None},
    }


@pytest.mark.parametrize("label,group,subject", [
    ("source_dependency_review_required:162", "source_preservation", 162),
    ("source_anchor_unavailable:R-01", "source_traceability", "R-01"),
    ("ci:workflow_success_not_observed", "workflow_execution", 88),
    ("release:payload:missing_receipt:core-application.json", "release_payload_custody",
     "missing_receipt:core-application.json"),
    ("ci:future_blocker", "unclassified_observation", "ci:future_blocker"),
    ("source_dependency_review_required:999", "unclassified_observation", "source_dependency_review_required:999"),
    ("source_anchor_unavailable:R-99", "unclassified_observation", "source_anchor_unavailable:R-99"),
])
def test_classification_uses_only_bound_subjects(latest, label, group, subject):
    row = worklist._classify(label, latest)
    assert row["group"] == group
    assert row["subject"] == subject
    assert row["role_proposed"] == worklist.ROLE[group]


@pytest.mark.parametrize("name", sorted(ci.REQUIRED_STEPS))
def test_job_detail_is_observed_not_inferred(latest, name):
    row = worklist._classify("ci:required_job_success_not_observed:" + name, latest)
    assert row["subject"] == name
    assert row["detail"] == latest["jobs"][name]
    assert row["observed_state"] == "success_not_observed"
    assert row["action"] == "inspect_required_job_and_steps"


@pytest.mark.parametrize("name", citation.STEPS)
def test_citation_step_detail(latest, name):
    row = worklist._classify("ci:citation_step_success_not_observed:" + name, latest)
    assert row["group"] == "citation_acceptance_custody"
    assert row["detail"] == latest["citation_steps"][name]


@pytest.mark.parametrize("name", release.STEPS)
def test_payload_step_detail(latest, name):
    row = worklist._classify("release:payload_step_success_not_observed:" + name, latest)
    assert row["group"] == "release_payload_custody"
    assert row["detail"] == latest["payload_steps"][name]


@pytest.mark.parametrize("label", sorted(worklist.ARCHIVE_ACTIONS))
def test_archive_actions_preserve_absent_or_present_report_pin(latest, label):
    group, action, name = worklist.ARCHIVE_ACTIONS[label]
    row = worklist._classify(label, latest)
    assert row["group"] == group
    assert row["action"] == action
    assert row["subject"] == name
    assert row["detail"] == {"report_sha256": latest["archive_report_pins"][name]}


def inputs(observations, reverse=False):
    root, good, missing = observations
    values = [missing, good] if reverse else [good, missing]
    plan = freeze(values)
    value = history.capture(root, plan, plan["sha256"], values)
    return root, value, value["sha256"], plan, plan["sha256"], values


def test_replay_backed_worklist_retains_current_blockers(observations):
    args = inputs(observations)
    report = worklist.capture(*args)
    p = report["payload"]
    assert p["history_sha256"] == args[2]
    assert p["latest_observation_position"] == 2
    assert p["latest_report_sha256"] == args[-1][-1]["sha256"]
    assert p["current_blocker_count"] == 3
    assert not p["latest_observation_complete"]
    assert p["historical_not_currently_observed_count"] == 0
    assert sum(group["task_count"] for group in p["navigation_groups"]) == 3
    assert {row["group"] for row in p["current_blocker_tasks"]} == {
        "installed_acceptance_custody", "citation_acceptance_custody", "release_payload_custody"}
    for row in p["current_blocker_tasks"]:
        assert row["manual_review_required"]
        assert row["first_observed_position"] == row["last_observed_position"] == 2
        assert row["observation_count"] == 1
        assert row["reappearance_count"] == 0
        assert row["latest_report_sha256"] == p["latest_report_sha256"]
        assert not row["action_executed"]
        assert not row["independently_resolved"]
    assert len({row["task_id"] for row in p["current_blocker_tasks"]}) == 3
    assert all(p[key] is False for key in worklist.FLAGS)
    assert worklist.verify(report, report["sha256"], *args) == report


def test_no_current_blockers_does_not_remove_external_review(observations):
    p = worklist.capture(*inputs(observations, reverse=True))["payload"]
    assert p["latest_observation_complete"]
    assert p["current_blocker_tasks"] == []
    assert p["historical_not_currently_observed_count"] == 3
    assert all(not row["independently_resolved"] for row in p["historical_not_currently_observed"])
    assert all(not row["currently_observed"] for row in p["historical_not_currently_observed"])
    assert p["closed_requirement_count"] == 0
    assert p["independent_review_required"]
    assert len(p["independent_review_tasks"]) == 5
    assert all(not row["completed"] for row in p["independent_review_tasks"])
    assert all(row["requirement_review_still_open"] for row in p["unanchored_requirement_followup"])


def test_task_ids_bound_to_latest_observation():
    assert worklist._task_id("a"*64, "x") == worklist._task_id("a"*64, "x")
    assert worklist._task_id("a"*64, "x") != worklist._task_id("b"*64, "x")
    assert worklist._task_id("a"*64, "x") != worklist._task_id("a"*64, "y")


def test_worklist_requires_native_history_replay(observations, monkeypatch):
    args = list(inputs(observations))
    args[1] = reseal(args[1], lambda p: p.update(observation_count=100))
    args[2] = args[1]["sha256"]
    monkeypatch.setattr(worklist, "_project", lambda *a: pytest.fail("unreplayed history projected"))
    with pytest.raises(ValueError, match="does not reproduce"):
        worklist.capture(*args)


def test_forged_worklist_execution_refused(observations):
    args = inputs(observations)
    report = worklist.capture(*args)
    forged = reseal(report, lambda p: p.update(worklist_executed=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        worklist.verify(forged, forged["sha256"], *args)


def test_pure_projection_retains_unclassified_and_historical_labels(latest):
    latest.update(report_sha256="b"*64, blockers=["future:missing"])
    latest["source"].update(report_sha256="c"*64, unanchored_requirements=["R-09"])
    latest["identity"]["pr_number"] = 168
    value = {"sha256": "d"*64, "payload": {
        "plan_sha256": "e"*64, "scope": {"repository": "example/clinical", "repository_id": 13,
                                          "pr_number": 168},
        "latest": latest, "observation_count": 3, "latest_observation_complete": False,
        "blocker_history": history._label_history([["future:missing", "old"], [], ["future:missing"]]),
    }}
    p = worklist._project(value)["payload"]
    assert p["current_blocker_count"] == 1
    row = p["current_blocker_tasks"][0]
    assert row["group"] == "unclassified_observation"
    assert row["reappearance_count"] == 1
    assert row["observation_count"] == 2
    assert p["historical_not_currently_observed"][0]["reported_blocker"] == "old"
    assert p["unanchored_requirement_followup"][0]["requirement_id"] == "R-09"


def test_cli_worklist_replay_and_output_protection(observations, tmp_path, capsys):
    root, retained, pin, plan, plan_pin, values = inputs(observations)
    directory = write_inputs(tmp_path, values)
    retained_path, plan_path = tmp_path / "retained.json", tmp_path / "plan.json"
    gate.write_json(retained_path, retained)
    gate.write_json(plan_path, plan)
    flags = ["--repository", str(root), "--history", str(retained_path), "--history-sha256", pin,
             "--plan", str(plan_path), "--plan-sha256", plan_pin, "--observations", str(directory)]
    out = tmp_path / "worklist.json"
    assert worklist.main(["capture", *flags, "--output", str(out)]) == 3
    report = gate.read_json(out)
    verified = tmp_path / "verified.json"
    assert worklist.main(["verify", *flags, "--report", str(out), "--report-sha256", report["sha256"],
                          "--output", str(verified)]) == 3
    assert gate.read_json(verified) == report
    assert worklist.main(["capture", *flags, "--output", str(out)]) == 2
    assert worklist.main(["capture", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert worklist.main(["capture", *flags, "--output", str(directory / "forbidden.json")]) == 2
    assert str(root) not in capsys.readouterr().out
