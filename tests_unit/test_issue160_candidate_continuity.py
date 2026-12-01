"""Continuity tests use synthetic Git objects and provider exports only."""
import copy

import pytest

from tools import issue160_candidate_continuity as continuity
from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_combined_candidate_evidence import prepared, observe, reseal
from tests_unit.test_issue160_citation_traceability import git


@pytest.fixture
def complete(prepared):
    return prepared[0], observe(prepared)


def compare(root, previous, current):
    return continuity.compare(root, previous, previous["sha256"], current, current["sha256"])


def test_same_observation_is_not_independent_review(complete):
    root, value = complete
    result = compare(root, value, value)
    p = result["payload"]
    assert p["head_relation"] == p["base_relation"] == "same"
    assert p["same_workflow_attempt"] and p["same_checkout_tree"]
    assert p["current_observation_complete"]
    assert p["independent_review_required"]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in continuity.FLAGS)
    assert not any(row["changed"] for row in p["job_changes"])
    assert continuity.verify(result, result["sha256"], root, value, value["sha256"],
                             value, value["sha256"]) == result


def test_new_missing_archives_block_current_even_when_prior_complete(prepared):
    previous = observe(prepared)
    modified = list(prepared)
    modified[13:] = [None, None, None]
    current = observe(modified)
    p = compare(prepared[0], previous, current)["payload"]
    assert p["previous"]["observed_complete"]
    assert not p["current_observation_complete"]
    assert p["same_checkout_tree"]
    assert set(p["blocker_delta"]["newly_observed"]) == {
        "ci:installed_receipt_archive_not_supplied",
        "ci:citation_receipt_archive_not_supplied",
        "release:payload_comparison_archive_not_supplied",
    }
    assert all(row["current"] is None and row["changed"] for row in p["archive_report_changes"])
    assert p["historical_success_carried_forward"] is False


def test_disappearing_blocker_is_not_resolution(prepared):
    modified = list(prepared)
    modified[15] = None
    previous, current = observe(modified), observe(prepared)
    p = compare(prepared[0], previous, current)["payload"]
    assert p["blocker_delta"]["no_longer_observed"] == ["release:payload_comparison_archive_not_supplied"]
    assert p["current_observation_complete"]
    assert p["review_completed"] is False
    assert p["closed_requirement_count"] == 0


def test_missing_job_remains_distinct_from_failed_job(prepared):
    previous = observe(prepared)
    modified = list(prepared)
    modified[10] = dict(modified[10], status="in_progress", conclusion=None)
    modified[11] = {"jobs": [], "total_count": 0}
    modified[12] = {"artifacts": [], "total_count": 0}
    modified[13:] = [None, None, None]
    p = compare(prepared[0], previous, observe(modified))["payload"]
    assert p["current"]["workflow"] == {"status": "in_progress", "conclusion": None}
    assert all(r["current"]["status"] == "not_observed" for r in p["job_changes"])
    assert all(r["changed"] for r in p["job_changes"])
    assert not p["current_observation_complete"]


@pytest.mark.parametrize("flag", combined.FLAGS)
def test_resealed_unestablished_authority_rejected(complete, flag):
    root, value = complete
    forged = reseal(value, lambda p: p.update({flag: True}))
    with pytest.raises(ValueError):
        compare(root, value, forged)


@pytest.mark.parametrize("edit", [
    lambda p: p.update(closed_requirement_count=1),
    lambda p: p.update(independent_review_required=False),
    lambda p: p.update(master_requirements_without_source_anchors_remain_open=False),
    lambda p: p.update(declared_source_and_ci_observations_complete=False),
    lambda p: p.update(integration_observation_blockers=["forged"]),
    lambda p: p["source"].update(closed_requirement_count=True),
    lambda p: p["source"].update(master_requirements_with_unavailable_anchors=["x", "x"]),
    lambda p: p["source"].update(dependency_prs_requiring_source_review=[True]),
    lambda p: p["source"].update(all_selected_anchors_present=False),
    lambda p: p["ci"].update(original_installed_archive_supplied=False),
    lambda p: p["ci"].update(citation_interface_inventory_sha256=None),
    lambda p: p["ci"].update(required_success_evidence_observed=False),
    lambda p: p["release_payload"].update(payload_archive_supplied=False),
    lambda p: p["checkout_binding"].update(checkout_path_count=-1),
    lambda p: p["checkout_binding"].update(source_candidate_commit="f"*40),
    lambda p: p["ci"]["jobs"].pop(),
    lambda p: p["ci"]["jobs"][0].update(status="not_observed", conclusion="success"),
    lambda p: p["ci"]["jobs"][0].update(required_success_observed=1),
    lambda p: p["ci"]["citation_steps"][0].update(number=None),
])
def test_resealed_inconsistent_summary_rejected(complete, edit):
    root, value = complete
    with pytest.raises(ValueError):
        compare(root, value, reseal(value, edit))


def test_independent_pins_required(complete):
    root, value = complete
    with pytest.raises(ValueError):
        continuity.compare(root, value, "f"*64, value, value["sha256"])


def test_wrong_pr_identity_rejected(complete):
    root, value = complete
    different = reseal(value, lambda p: p["identity"].update(pr_number=999))
    with pytest.raises(ValueError, match="different PRs"):
        compare(root, value, different)


def test_run_attempt_order_checked(complete):
    root, value = complete
    earlier = reseal(value, lambda p: p["identity"].update(run_attempt=1))
    with pytest.raises(ValueError, match="reversed"):
        compare(root, value, earlier)


def test_new_attempt_never_implies_old_evidence_replayed(complete):
    root, value = complete
    # Deliberately compare summaries; replay of the underlying new provider
    # exports is outside this tool and remains required.
    later = reseal(value, lambda p: p["identity"].update(run_attempt=3))
    p = compare(root, value, later)["payload"]
    assert not p["same_workflow_attempt"]
    assert p["same_checkout_commit"]
    assert not p["current_assessment_independently_replayed"]


def test_git_identity_check_independent_of_worktree_head(complete):
    root, value = complete
    before = compare(root, value, value)
    git(root, "checkout", "combined")
    assert compare(root, value, value) == before


def test_git_ancestry_classification(prepared):
    root = prepared[0]
    graph = gate.Git(root)
    base = prepared[1]["payload"]["identity"]["base_sha"]
    checkout = prepared[1]["payload"]["identity"]["checkout_sha"]
    assert continuity._relation(graph, base, base) == "same"
    assert continuity._relation(graph, base, checkout) == "descendant"
    assert continuity._relation(graph, checkout, base) == "ancestor"


def test_resealed_continuity_report_does_not_replace_replay(complete):
    root, value = complete
    result = compare(root, value, value)
    changed = reseal(result, lambda p: p.update(historical_success_carried_forward=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        continuity.verify(changed, changed["sha256"], root, value, value["sha256"], value, value["sha256"])


def test_cli_compare_and_verify(complete, tmp_path, capsys):
    root, value = complete
    previous, current = tmp_path / "previous.json", tmp_path / "current.json"
    gate.write_json(previous, value)
    gate.write_json(current, value)
    flags = ["--repository", str(root), "--previous", str(previous), "--previous-sha256", value["sha256"],
             "--current", str(current), "--current-sha256", value["sha256"]]
    result = tmp_path / "comparison.json"
    assert continuity.main(["compare", *flags, "--output", str(result)]) == 0
    observed = gate.read_json(result)
    verified = tmp_path / "verified.json"
    assert continuity.main(["verify", *flags, "--report", str(result), "--report-sha256",
                            observed["sha256"], "--output", str(verified)]) == 0
    assert gate.read_json(verified) == observed
    assert str(root) not in capsys.readouterr().out
    assert continuity.main(["compare", *flags, "--output", str(result)]) == 2
    assert gate.read_json(result) == observed
    assert continuity.main(["compare", *flags, "--output", str(root / "forbidden.json")]) == 2
    assert not (root / "forbidden.json").exists()
