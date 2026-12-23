"""Complete exact changed-test path comparison with native synthetic receipts."""
import copy

import pytest

from tools import issue160_combined_candidate_evidence as combined
from tools import issue160_cross_pr_changed_test_paths as changed
from tools import issue160_cross_pr_test_assurance as assurance
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_ci_pytest_matrix as tested
from tests_unit.test_issue160_combined_candidate_evidence import prepared, export_ci
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_cross_pr_native_acceptance import successor
from tests_unit.test_issue160_cross_pr_test_assurance import inputs
from tests_unit.test_issue160_ci_pytest_matrix import selected_test


def changed_successor(prepared):
    root, _, _, roster, _, extension, ep, ci_plan, _, baseline, *_ = prepared
    roster = copy.deepcopy(roster)
    roster["candidate_pr"] = 170 if roster["candidate_pr"] != 170 else 171
    ident = copy.deepcopy(ci_plan["ci_plan"]["identity"])
    ident.update(pr_number=roster["candidate_pr"], run_id=ident["run_id"]+1)
    tracked = tested._checkout(root, ident)[1]
    edited = selected_test(prepared)
    removed = next(path for path in tracked if path != edited)
    git(root, "checkout", "-b", "changed-tests", ident["head_sha"])
    write(root, edited, "# synthetic modified test\n")
    (root / removed).unlink()
    write(root, "tests_unit/test_zz_added.py", "# synthetic unselected test\n")
    (root / "tests_unit/test_zz_symlink.py").symlink_to("test_zz_added.py")
    write(root, "unrelated.txt", "not a test\n")
    head = commit(root, "changed test sources")
    tree = git(root, "rev-parse", head + "^{tree}")
    checkout = git(root, "commit-tree", tree, "-p", ident["base_sha"], "-p", head,
                   "-m", "synthetic changed test merge")
    ident.update(head_sha=head, checkout_sha=checkout, checkout_tree_sha=tree)
    roster["candidate_commit"] = head
    scratch = root.parent / "changed-test-artifacts"
    scratch.mkdir()
    new_ci, cp, run, jobs, artifacts, original, citation, payload = export_ci(ident, root, scratch)
    rp = audit.pin_roster(roster)
    plan = combined.freeze(roster, rp, extension, ep, new_ci, cp, *baseline)
    return ((root, plan, plan["sha256"], roster, rp, extension, ep, new_ci, cp,
             baseline, run, jobs, artifacts, original, citation, payload), edited, removed)


def full_inputs(previous, current, **kwargs):
    args = inputs(previous, current, **kwargs)
    retained = assurance.capture(*args, authorized=True)
    return retained, retained["sha256"], *args


@pytest.fixture
def ready(prepared):
    current, edited, removed = changed_successor(prepared)
    return full_inputs(prepared, current), edited, removed


def capture(args):
    return changed.capture(*args, authorized=True)


def by_path(value):
    return {row["path"]: row for row in value["payload"]["changed_test_paths"]}


def test_complete_changed_path_roster_includes_unselected_and_wrong_type(ready):
    args, edited, removed = ready
    value = capture(args)
    p = value["payload"]
    rows = by_path(value)
    assert p["candidate_delta_path_count"] == 5
    assert p["changed_test_path_count"] == 4
    assert p["changed_test_kind_counts"] == {"added": 2, "removed": 1, "changed": 1}
    assert set(rows) == {edited, removed, "tests_unit/test_zz_added.py", "tests_unit/test_zz_symlink.py"}
    assert p["changed_test_paths_outside_both_selected_rosters"] >= 2
    for name in ("tests_unit/test_zz_added.py", "tests_unit/test_zz_symlink.py"):
        assert rows[name]["outside_both_selected_test_rosters"]
        assert rows[name]["outside_both_declared_proposals"]
        assert rows[name]["previous"]["source_state"] == "missing"
        assert rows[name]["previous"]["linked_master_requirement_ids"] == []
    added = rows["tests_unit/test_zz_added.py"]
    assert added["current"]["source_state"] == "present"
    assert all(row["path_observation_state"] == "zero_reported_outcomes"
               for row in added["current"]["environments"])
    symlink = rows["tests_unit/test_zz_symlink.py"]
    assert symlink["current"]["source_state"] == "wrong_type"
    assert all(row["path_observation_state"] == "tracked_path_wrong_type"
               for row in symlink["current"]["environments"])
    assert rows[removed]["current"]["source_state"] == "missing"
    assert all(row["path_observation_state"] == "path_not_tracked_in_checkout"
               and row["reported_outcome_counts"] is None for row in rows[removed]["current"]["environments"])
    assert rows[edited]["previous"]["source_state"] == rows[edited]["current"]["source_state"] == "present"
    assert rows[edited]["previous"]["git_entry"] != rows[edited]["current"]["git_entry"]
    assert p["native_test_assurance_reproduced"]
    assert all(p[key] is False for key in changed.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert changed.verify(value, value["sha256"], *args, authorized=True) == value
    assert git(args[2], "status", "--porcelain") == ""


def test_unique_changed_path_denominator_not_proposal_reference_sum(ready):
    args, _, _ = ready
    value = capture(args)
    p = value["payload"]
    assert p["changed_test_paths_outside_both_proposals"] < p["changed_test_path_count"]
    assert any(row["proposal_reference_count"] > 1 for row in p["changed_test_paths"])
    for row in p["environments"]:
        assert sum(row["path_count_transition_states"].values()) == p["changed_test_path_count"]
        for side in ("previous", "current"):
            env = row[side]
            assert env["changed_test_path_count"] == p["changed_test_path_count"]
            assert sum(env["path_observation_state_counts"].values()) == p["changed_test_path_count"]
            for status, total in env["global_reported_outcome_counts"].items():
                assert env["unique_changed_path_associated_outcome_counts"][status] +                        env["remaining_global_outcome_counts"][status] == total
    assert all(not row["historical_result_transferred"] for row in p["changed_test_paths"])


def test_missing_current_receipt_is_not_absent_path_or_zero_count(prepared):
    current, _, removed = changed_successor(prepared)
    args = full_inputs(prepared, current, right_kwargs={"versions": ("3.9", "3.11"), "supplied": ("3.9",)})
    p = capture(args)["payload"]
    for row in p["changed_test_paths"]:
        assert row["current"]["environments"][1]["path_observation_state"] == "receipt_not_available"
        assert row["current"]["environments"][1]["reported_outcome_counts"] is None
        assert row["environment_changes"][1]["reported_count_delta"] is None
    assert p["environments"][1]["current"]["receipt_state"] == "archive_not_supplied"
    assert p["environments"][1]["current"]["unique_changed_path_associated_outcome_counts"] is None
    assert p["environments"][2]["current"]["receipt_state"] == "not_observed"
    assert p["current_supplemental_blockers"] == [
        "pytest_receipt_unavailable:3.11", "pytest_receipt_unavailable:3.12"]


def test_mixed_reporting_formats_refuse_cross_format_global_and_path_subtraction(prepared):
    current, _, _ = changed_successor(prepared)
    args = full_inputs(prepared, current, right_kwargs={"use_event_format": True})
    p = capture(args)["payload"]
    row = p["environments"][2]
    for key in ("global_count_transition", "unique_changed_path_count_transition"):
        assert row[key]["observation_state"] == "different_report_formats"
        assert row[key]["reported_count_delta"] is None
    for path in p["changed_test_paths"]:
        env = path["environment_changes"][2]
        if env["previous_counts"] is not None and env["current_counts"] is not None:
            assert env["observation_state"] == "different_report_formats"
            assert env["reported_count_delta"] is None


def test_empty_delta_does_not_claim_all_paths_tested(prepared):
    p = capture(full_inputs(prepared, successor(prepared)))["payload"]
    assert p["changed_test_path_count"] == 0
    assert not p["all_changed_paths_tested"]
    assert p["changed_test_paths"] == []
    for env in p["environments"]:
        assert env["previous"]["unique_changed_path_associated_outcome_counts"] == dict.fromkeys(
            ("passed", "failed", "error", "skipped"), 0)
        assert env["current"]["remaining_global_outcome_counts"] == env["current"]["global_reported_outcome_counts"]


@pytest.mark.parametrize("kind", ["authority", "bad_pin", "forged_assurance"])
def test_invalid_assurance_rejected_before_path_projection(ready, monkeypatch, kind):
    args = list(ready[0])
    authorized = True
    if kind == "authority":
        authorized = 1
    elif kind == "bad_pin":
        args[1] = "f"*64
    else:
        args[0] = gate.seal(assurance.REPORT, dict(args[0]["payload"], current_test_execution_verified=True))
        args[1] = args[0]["sha256"]
    monkeypatch.setattr(changed, "_scope", lambda *a: pytest.fail("invalid report projected"))
    with pytest.raises(gate.GateError):
        changed.capture(*args, authorized=authorized)


@pytest.mark.parametrize("kind", ["closure", "omission", "denominator", "history", "wrong_type"])
def test_resealed_report_does_not_replace_native_replay(ready, kind):
    args = ready[0]
    value = capture(args)
    p = copy.deepcopy(value["payload"])
    if kind == "closure":
        p["closed_requirement_count"] = 1
    elif kind == "omission":
        p["changed_test_paths"].pop()
    elif kind == "denominator":
        p["environments"][0]["current"]["unique_changed_path_associated_outcome_counts"]["passed"] += 1
    elif kind == "history":
        p["historical_test_path_result_transferred"] = True
    else:
        row = next(row for row in p["changed_test_paths"] if row["current"]["source_state"] == "wrong_type")
        row["current"]["source_state"] = "present"
    forged = gate.seal(changed.SCHEMA, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        changed.verify(forged, forged["sha256"], *args, authorized=True)
