"""Offline receipt inspection never executes tests or authenticates their runner."""
import copy
import hashlib

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_local_focused_test_rerun as rerun
from tools import issue160_local_rerun_inspection as inspect
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_pytest_event_junit as events
from tests_unit.test_issue160_changed_test_rerun_plan import select
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write
from tests_unit.test_issue160_native_changed_test_evidence import CHANGED, ready, capture, fixture
from tests_unit.test_issue160_local_focused_test_rerun import local, inputs, run, simulated


def retained(local, monkeypatch, *, values=(("call", "passed", CHANGED),), state="completed", status=0):
    args = inputs(local)
    simulated(monkeypatch, None if values is None else list(values), state=state, status=status)
    receipt = run(args)
    return (args[0], receipt, receipt["sha256"], *args[1:])


def native_retained(ready, monkeypatch, *, version="3.12.4", values=(("call", "passed", CHANGED),),
                    state="completed", status=0):
    report = capture(ready)
    plan = select(report)
    repository = ready[0][0][0]
    simulated(monkeypatch, None if values is None else list(values), state=state, status=status)
    receipt = run((repository, plan, plan["sha256"], report, report["sha256"]))
    receipt = reseal(receipt, lambda p: p.update(python_version=version))
    return repository, receipt, receipt["sha256"], plan, plan["sha256"], report, report["sha256"]


def check(args):
    return inspect.inspect(*args, authorized=True)


def test_pinned_source_inspection_does_not_read_worktree_or_invoke_code(local, monkeypatch):
    args = retained(local, monkeypatch)
    expected = check(args)
    git(local[0], "checkout", "candidate")
    write(local[0], CHANGED, "dirty checkout is irrelevant to offline inspection\n")
    monkeypatch.setattr(rerun, "_execute", lambda *a: pytest.fail("offline inspection executed code"))
    assert check(args) == expected
    p = expected["payload"]
    assert p["identity"] == local[1]
    assert p["pinned_source_commitments_reproduced"]
    assert p["minimized_outcome_denominators_checked"]
    assert p["selected_path_count"] == 1
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in inspect.FLAGS)
    assert inspect.verify(expected, expected["sha256"], *args, authorized=True) == expected


def test_native_original_event_counts_and_local_counts_remain_separate(ready, monkeypatch):
    args = native_retained(ready, monkeypatch)
    p = check(args)["payload"]
    assert p["matching_original_python_minor"] == "3.12"
    assert p["local_python_version"] == "3.12.4"
    row = p["paths"][0]
    assert row["path"] == CHANGED
    assert row["comparison_state"] == "descriptive_outcome_counts_comparable"
    assert row["original_ci_reported_outcome_counts"]["passed"] == 2
    assert row["local_reported_outcome_counts"]["passed"] == 1
    assert row["local_minus_original_outcome_counts"] == {"passed": -1, "failed": 0, "error": 0, "skipped": 0}
    assert row["original_ci_job_required_success_observed"]
    assert row["local_path_state"] == "passing_outcomes_reported"
    assert not row["same_testcases_established"]
    assert not row["review_task_closed"]
    assert p["original_ci_evidence_unchanged"]
    assert not p["local_rerun_supersedes_original_ci"]


def test_legacy_junit_and_event_counts_are_not_subtracted(prepared, monkeypatch):
    ready = fixture(prepared, legacy=("3.12",))
    p = check(native_retained(ready, monkeypatch))["payload"]
    row = p["paths"][0]
    assert row["original_ci_report_format"] == tested.LEGACY_FORMAT
    assert row["comparison_state"] == "different_report_denominators"
    assert row["local_minus_original_outcome_counts"] is None
    assert row["original_ci_reported_outcome_counts"] is not None
    assert row["local_reported_outcome_counts"] is not None


def test_unavailable_ci_receipt_never_becomes_zero(prepared, monkeypatch):
    ready = fixture(prepared, supplied=("3.9", "3.11"))
    row = check(native_retained(ready, monkeypatch))["payload"]["paths"][0]
    assert row["comparison_state"] == "original_path_outcomes_unavailable"
    assert row["original_ci_reported_outcome_counts"] is None
    assert row["local_reported_outcome_counts"]["passed"] == 1
    assert row["local_minus_original_outcome_counts"] is None


def test_unmatched_interpreter_does_not_borrow_other_ci_environment(ready, monkeypatch):
    p = check(native_retained(ready, monkeypatch, version="3.13.1"))["payload"]
    assert p["matching_original_python_minor"] is None
    row = p["paths"][0]
    assert row["comparison_state"] == "no_matching_ci_python_minor"
    assert row["original_ci_python_version"] is None
    assert row["original_ci_reported_outcome_counts"] is None
    assert row["local_minus_original_outcome_counts"] is None


@pytest.mark.parametrize("state,status", [("timed_out", None), ("completed", 2)])
def test_missing_local_evidence_preserves_original_outcomes(ready, monkeypatch, state, status):
    p = check(native_retained(ready, monkeypatch, values=None, state=state, status=status))["payload"]
    assert p["execution_state_reported"] == state
    assert p["process_exit_code_reported"] == status
    assert not p["minimized_outcome_denominators_checked"]
    row = p["paths"][0]
    assert row["comparison_state"] == "local_path_outcomes_unavailable"
    assert row["local_reported_outcome_counts"] is None
    assert row["original_ci_reported_outcome_counts"]["passed"] == 2


def test_adverse_local_outcomes_do_not_establish_a_regression_cause(ready, monkeypatch):
    p = check(native_retained(ready, monkeypatch, values=[("call", "failed", CHANGED)], status=1))["payload"]
    row = p["paths"][0]
    assert row["local_path_state"] == "adverse_outcomes_reported"
    assert row["local_minus_original_outcome_counts"]["failed"] == 1
    assert not p["regression_cause_established"]


@pytest.mark.parametrize("kind", [
    "identity", "tree", "plan", "report", "paths", "count", "authority",
    "closed", "custody", "privacy", "limitations", "version", "timeout",
    "state", "exit", "success_missing", "event_format", "raw_pin", "raw_size",
    "event_counts", "summary_counts", "source_count", "source_roster",
    "source_mode", "source_size", "source_digest",
])
def test_bad_retained_receipt_refused_before_git_replay(local, monkeypatch, kind):
    args = list(retained(local, monkeypatch))

    def edit(p):
        if kind == "identity":
            p["identity"]["run_id"] = 999
        elif kind == "tree":
            p["candidate_tree_sha256"] = "f"*64
        elif kind == "plan":
            p["rerun_plan_sha256"] = "f"*64
        elif kind == "report":
            p["changed_test_report_sha256"] = "f"*64
        elif kind == "paths":
            p["selected_paths"] = ["tests_unit/unselected.py"]
        elif kind == "count":
            p["selected_path_count"] = 99
        elif kind == "authority":
            p["full_ci_reproduced"] = True
        elif kind == "closed":
            p["closed_task_count"] = 1
        elif kind == "custody":
            p["private_custody_required"] = False
        elif kind == "privacy":
            p["raw_event_report_included"] = True
        elif kind == "limitations":
            p["limitations"] = []
        elif kind == "version":
            p["python_version"] = "HEAD"
        elif kind == "timeout":
            p["timeout_seconds"] = 0
        elif kind == "state":
            p["execution_state"] = "timed_out"
        elif kind == "exit":
            p["process_exit_code"] = True
        elif kind == "success_missing":
            p["event_observation"] = None
        elif kind == "event_format":
            p["event_observation"]["report_format"] = tested.LEGACY_FORMAT
        elif kind == "raw_pin":
            p["event_observation"]["raw_event_report_sha256"] = "HEAD"
        elif kind == "raw_size":
            p["event_observation"]["raw_event_report_size_bytes"] = 0
        elif kind == "event_counts":
            p["event_observation"]["event_kind_outcome_counts"]["call"]["passed"] += 1
        elif kind == "summary_counts":
            p["event_observation"]["summary"]["reported_case_count"] += 1
        elif kind == "source_count":
            p["selected_source_commitments"] = []
        elif kind == "source_roster":
            p["selected_source_commitments"][0]["path"] = "tests_unit/unselected.py"
        elif kind == "source_mode":
            p["selected_source_commitments"][0]["git_entry"]["mode"] = "120000"
        elif kind == "source_size":
            p["selected_source_commitments"][0]["size_bytes"] = -1
        else:
            p["selected_source_commitments"][0]["source_sha256"] = "HEAD"

    altered = reseal(args[1], edit)
    args[1:3] = [altered, altered["sha256"]]
    monkeypatch.setattr(inspect, "_source", lambda *a: pytest.fail("malformed receipt reached Git"))
    with pytest.raises(ValueError):
        check(args)


@pytest.mark.parametrize("field,value", [
    ("size_bytes", 0), ("source_sha256", "f"*64),
    ("git_entry", {"type": "blob", "mode": "100644", "oid": "f"*40}),
])
def test_resealed_but_wrong_source_commitment_refused_by_exact_git_objects(local, monkeypatch, field, value):
    args = list(retained(local, monkeypatch))
    altered = reseal(args[1], lambda p: p["selected_source_commitments"][0].update({field: value}))
    args[1:3] = [altered, altered["sha256"]]
    with pytest.raises(ValueError, match="retained source"):
        check(args)


def test_receipt_plan_report_independent_pins_and_authorization(local, monkeypatch):
    args = list(retained(local, monkeypatch))
    monkeypatch.setattr(inspect, "_source", lambda *a: pytest.fail("invalid inputs reached Git"))
    with pytest.raises(ValueError, match="authorization"):
        inspect.inspect(*args)
    for position in (2, 4, 6):
        wrong = args.copy()
        wrong[position] = "f"*64
        with pytest.raises(ValueError):
            check(wrong)


def test_resealed_inspection_claiming_authenticity_fails_exact_replay(local, monkeypatch):
    args = retained(local, monkeypatch)
    value = check(args)
    altered = reseal(value, lambda p: p.update(local_invocation_independently_authenticated=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        inspect.verify(altered, altered["sha256"], *args, authorized=True)


def test_cli_inspection_and_exact_verification(local, monkeypatch, tmp_path, capsys):
    args = retained(local, monkeypatch)
    repo, receipt, receipt_pin, plan, plan_pin, report, report_pin = args
    flags = ["--repository", str(repo), "--confirm-private-custody"]
    for name, value, pin in (("receipt", receipt, receipt_pin), ("plan", plan, plan_pin),
                             ("report", report, report_pin)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    out = tmp_path / "inspection.json"
    assert inspect.main(["inspect", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == check(args)
    assert capsys.readouterr().out.strip() == value["sha256"]
    verified = tmp_path / "verified.json"
    assert inspect.main(["verify", *flags, "--inspection", str(out), "--inspection-sha256",
                         value["sha256"], "--output", str(verified)]) == 0
    assert gate.read_json(verified) == value
    assert inspect.main(["inspect", *flags, "--output", str(out)]) == 2
    assert inspect.main(["inspect", *flags, "--output", str(repo / "forbidden.json")]) == 2



def test_inspection_aggregate_source_limit_precedes_git_reads(local, monkeypatch):
    args = inputs(local, paths=(CHANGED, "tests_unit/test_other.py"))
    simulated(monkeypatch, [("call", "passed", CHANGED)])
    receipt = run(args)
    retained_args = (args[0], receipt, receipt["sha256"], *args[1:])
    sizes = [row["size_bytes"] for row in receipt["payload"]["selected_source_commitments"]]
    monkeypatch.setattr(rerun, "MAX_TOTAL_TEST_SOURCE_BYTES", max(sizes))
    monkeypatch.setattr(inspect, "_source", lambda *a: pytest.fail("oversized source reached Git"))
    with pytest.raises(ValueError, match="aggregate selected test source budget"):
        check(retained_args)


def test_original_ci_report_pin_cannot_be_substituted_after_rerun(local, monkeypatch):
    args = list(retained(local, monkeypatch))
    report = reseal(args[5], lambda p: p.update(supplemental_pytest_blockers=[]))
    plan = select(report)
    args[3:] = [plan, plan["sha256"], report, report["sha256"]]
    monkeypatch.setattr(inspect, "_source", lambda *a: pytest.fail("substituted plan reached Git"))
    with pytest.raises(ValueError, match="plan differs"):
        check(args)


def test_matching_report_formats_do_not_imply_same_testcases(ready, monkeypatch):
    args = native_retained(ready, monkeypatch, values=[("call", "passed", CHANGED),
                                                      ("call", "passed", CHANGED)])
    row = check(args)["payload"]["paths"][0]
    assert all(value == 0 for value in row["local_minus_original_outcome_counts"].values())
    assert row["comparison_state"] == "descriptive_outcome_counts_comparable"
    assert row["same_testcases_established"] is False



def test_inspection_requires_independent_receipt_pin_even_when_source_matches(local, monkeypatch):
    args = list(retained(local, monkeypatch))
    args[2] = args[4]
    monkeypatch.setattr(inspect, "_source", lambda *a: pytest.fail("substituted receipt pin reached Git"))
    with pytest.raises(ValueError, match="digest differs"):
        check(args)
