"""Combined exact CI and release evidence tests; synthetic provider exports."""
import copy
import hashlib

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate
from tools import issue160_release_evidence as review
from tests_unit.test_issue160_payload_receipts import reports, pack, SOURCE, RELEASES


def inputs(reports):
    identity = {"repository": "example/clinical", "repository_id": 13, "pr_number": 162,
                "head_sha": "1" * 40, "base_sha": "2" * 40, "checkout_sha": SOURCE,
                "checkout_tree_sha": "4" * 40, "run_id": 51, "run_attempt": 2}
    plan = {"schema": ci.PLAN, "identity": identity, "workflow_id": 23}
    plan = review.freeze(plan, ci.pin_plan(plan), RELEASES)
    run = {"id": 51, "run_attempt": 2, "workflow_id": 23, "head_sha": identity["head_sha"],
           "repository": {"id": 13, "full_name": "example/clinical"}, "path": ci.WORKFLOW,
           "event": "pull_request", "status": "completed", "conclusion": "success",
           "pull_requests": [{"number": 162, "head": {"sha": identity["head_sha"]},
                              "base": {"sha": identity["base_sha"], "ref": "main", "repo": {"id": 13}}}]}
    jobs = []
    for i, (name, steps) in enumerate(ci.REQUIRED_STEPS.items(), 1):
        if name == "wheel":
            steps = tuple(steps) + review.STEPS
        jobs.append({"id": i, "name": name, "run_id": 51, "run_attempt": 2,
                     "head_sha": identity["head_sha"], "status": "completed", "conclusion": "success",
                     "steps": [{"number": n, "name": step, "status": "completed", "conclusion": "success"}
                               for n, step in enumerate(steps, 1)]})
    raw = pack(reports.items())
    artifacts = {"total_count": 1, "artifacts": [
        {"id": 91, "name": review.artifact_name(identity), "expired": False,
         "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
         "workflow_run": {"id": 51, "repository_id": 13, "head_sha": identity["head_sha"]}}]}
    return [plan, plan["sha256"], run, {"total_count": len(jobs), "jobs": jobs}, artifacts, None, raw]


def test_original_acceptance_missing_still_blocks(reports):
    args = inputs(reports)
    result = review.assess(*args)
    p = result["payload"]
    assert p["blockers"] == ["original_ci:installed_receipt_artifact_not_observed"]
    assert p["payload_consistency_report"]["payload"]["required_payload_receipts_consistent"]
    assert p["required_combined_evidence_observed"] is False
    assert all(p[k] is False for k in review.FLAGS)
    assert review.verify(result, result["sha256"], *args) == result


def test_successful_original_and_payload_reports_both_required(reports, monkeypatch):
    # The canonical original assessor is separately exercised by its native
    # acceptance tests. Here vary only its externally observed result.
    args = inputs(reports)
    original = ci.assess(args[0]["payload"]["ci_plan"], args[0]["payload"]["ci_plan_sha256"], *args[2:6])
    p = original["payload"]
    p["installed"] = {"release_id": RELEASES["signing"]}
    p["blockers"] = []
    p["required_success_evidence_observed"] = True
    original = gate.seal(ci.REPORT, p)
    monkeypatch.setattr(ci, "assess", lambda *a: original)
    assert review.assess(*args)["payload"]["required_combined_evidence_observed"] is True
    args[6] = None
    assert review.assess(*args)["payload"]["blockers"] == ["payload_comparison_archive_not_supplied"]
    p["installed"]["release_id"] = RELEASES["core"]
    with pytest.raises(ValueError):
        review.assess(*args)


@pytest.mark.parametrize("name", review.STEPS)
@pytest.mark.parametrize("mode", ["missing", "skipped", "failed", "queued"])
def test_required_payload_step_never_silently_passes(reports, name, mode):
    args = inputs(reports)
    wheel = next(r for r in args[3]["jobs"] if r["name"] == "wheel")
    row = next(r for r in wheel["steps"] if r["name"] == name)
    if mode == "missing":
        wheel["steps"].remove(row)
    elif mode == "queued":
        row.update(status="queued", conclusion=None)
    else:
        row["conclusion"] = "skipped" if mode == "skipped" else "failure"
    result = review.assess(*args)["payload"]
    assert "payload_step_success_not_observed:" + name in result["blockers"]


@pytest.mark.parametrize("mode", ["duplicate", "order", "before_original", "wrong_job_head", "wrong_attempt"])
def test_invalid_step_metadata(reports, mode):
    args = inputs(reports)
    wheel = next(r for r in args[3]["jobs"] if r["name"] == "wheel")
    steps = wheel["steps"]
    if mode == "duplicate":
        steps.append(dict(steps[-1], number=99))
    elif mode == "order":
        steps[-1]["number"], steps[-2]["number"] = steps[-2]["number"], steps[-1]["number"]
    elif mode == "before_original":
        steps[-3]["number"], steps[-4]["number"] = steps[-4]["number"], steps[-3]["number"]
    elif mode == "wrong_job_head":
        wheel["head_sha"] = "3" * 40
    else:
        wheel["run_attempt"] = 1
    with pytest.raises(ValueError):
        review.assess(*args)


@pytest.mark.parametrize("mode", ["expired", "different_head", "different_run", "different_repo", "digest", "duplicate", "pagination"])
def test_payload_artifact_metadata(reports, mode):
    args = inputs(reports)
    artifacts = args[4]
    row = artifacts["artifacts"][0]
    if mode == "expired":
        row["expired"] = True
    elif mode == "different_head":
        row["workflow_run"]["head_sha"] = "3" * 40
    elif mode == "different_run":
        row["workflow_run"]["id"] = 52
    elif mode == "different_repo":
        row["workflow_run"]["repository_id"] = 14
    elif mode == "digest":
        row["digest"] = "sha256:" + "4" * 64
    elif mode == "duplicate":
        artifacts["artifacts"].append(dict(row, id=92))
        artifacts["total_count"] += 1
    else:
        artifacts["total_count"] += 1
    with pytest.raises(ValueError):
        review.assess(*args)


def test_absent_payload_archive_and_artifact(reports):
    args = inputs(reports)
    args[4] = {"total_count": 0, "artifacts": []}
    with pytest.raises(ValueError):
        review.assess(*args)
    args[6] = None
    assert "payload_comparison_artifact_not_observed" in review.assess(*args)["payload"]["blockers"]


def test_partial_archive_is_not_success(reports):
    args = inputs(reports)
    reports.pop("signing-dependencies.json")
    args[6] = pack(reports.items())
    args[4]["artifacts"][0]["digest"] = "sha256:" + hashlib.sha256(args[6]).hexdigest()
    assert "payload:missing_receipt:signing-dependencies.json" in review.assess(*args)["payload"]["blockers"]


def test_plan_and_report_cannot_be_resealed_to_promote_authority(reports):
    args = inputs(reports)
    result = review.assess(*args)
    forged = gate.seal(review.REPORT, dict(result["payload"], deployment_authorized=True))
    with pytest.raises(ValueError):
        review.verify(forged, forged["sha256"], *args)
    altered = copy.deepcopy(args[0])
    altered["payload"]["release_ids"]["core"] = "9" * 64
    args[0] = gate.seal(review.PLAN, altered["payload"])
    with pytest.raises(ValueError):
        review.assess(*args)
