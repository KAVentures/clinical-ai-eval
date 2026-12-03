"""Changed test evidence joins exact native source, receipt and journal observations."""
import copy
import hashlib

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_native_content_accounting_view as accounting
from tools import issue160_native_provider_review as provider
from tools import issue160_private_review_notes as notes
from tools import issue160_pytest_event_junit as events
from tests_unit.test_issue160_combined_candidate_evidence import prepared, prepare, reseal
from tests_unit.test_issue160_citation_traceability import graph, git, write, commit
from tests_unit.test_issue160_ci_pytest_matrix import append_artifact, append_steps, archive, identity
from tests_unit.test_issue160_dependency_branch_audit import branch
from tests_unit.test_issue160_native_provider_review import inputs as provider_inputs
from tests_unit.test_issue160_private_review_notes import capture_args, cli_files, event_chain
from tests_unit.test_issue160_retained_pytest_report import case, xml

CHANGED = "tests_unit/test_citation_fixture.py"
UNCHANGED = "tests_unit/test_shared.py"
EXTRA = "tests_unit/test_integration_only.py"


def fixture(prepared, *, versions=tested.VERSIONS, supplied=None, reports=None, failure=None, legacy=()):
    rows = list(prepared)
    jobs = rows[11] = copy.deepcopy(rows[11])
    artifacts = rows[12] = copy.deepcopy(rows[12])
    ident = identity(rows)
    archives = {}
    default = [("call", "passed", CHANGED), ("subtest", "passed", CHANGED),
               ("call", "passed", UNCHANGED), ("setup", "skipped", None)]
    reports = {} if reports is None else reports
    for version in versions:
        job = next(row for row in jobs["jobs"] if row["name"] == tested.job_name(version))
        append_steps(job)
        if failure == version:
            job["conclusion"] = "failure"
            next(row for row in job["steps"] if row["name"] == tested.STEPS[0])["conclusion"] = "failure"
        values = reports.get(version, default)
        if version in legacy:
            raw = xml([case("private-" + str(i), file=path, status=status)
                       for i, (_, status, path) in enumerate(values)])
        else:
            raw = events.render(values)
        receipt = tested.make_receipt(rows[0], ident, version, raw)
        raw_archive = archive(receipt)
        append_artifact(artifacts, ident, version, raw_archive)
        if supplied is None or version in supplied:
            archives[version] = raw_archive
    native = provider_inputs(rows, new_open=True)
    value = provider.capture(*native, authorized=True)
    plan = notes.freeze(value, value["sha256"], authorized=True)
    return (native, value, plan), archives


@pytest.fixture
def ready(prepared):
    return fixture(prepared)


def args(ready, events=()):
    native, archives = ready
    return archives, *capture_args(native, list(events))


def capture(ready, events=(), **kwargs):
    return changed.capture(*args(ready, events), authorized=True, **kwargs)


def by_path(report):
    return {row["path"]: row for row in report["payload"]["changed_test_paths"]}


def components(ready):
    archives, *review = args(ready)
    native = review[-1][:4]
    capability = matrix.capture(*native, authorized=True)
    observed = tested.capture(capability, capability["sha256"], native, archives, authorized=True)
    content = accounting.capture(*review, authorized=True)
    _, paths = tested._checkout(native[0], observed["payload"]["identity"])
    return content, capability, observed, paths


def test_exact_changed_path_association_and_global_denominator(ready):
    report = capture(ready)
    p = report["payload"]
    assert p["changed_test_path_count"] == 1
    assert p["changed_test_proposal_reference_count"] == 1
    assert p["changed_selected_test_anchor_count"] == 1
    assert p["changed_other_test_path_count"] == 0
    assert p["changed_test_source_state_counts"] == {"present": 1, "missing": 0, "wrong_type": 0}
    assert p["accounted_navigation_path_count"] == p["changed_test_path_count"] + p["non_test_navigation_path_count"]
    row = by_path(report)[CHANGED]
    assert row["proposing_dependency_prs"] == [2]
    assert row["selected_test_anchor"]
    assert "r001" in row["linked_master_requirement_ids"]
    assert row["candidate_source_state"] == "present"
    assert row["whole_tree_accounting_state"] == "exact_proposal_or_main_entry_observed"
    assert row["direct_source_journal_task_ids"]
    assert row["review_context_task_ids"]
    assert not row["outside_proposal_candidate_change"]
    assert not row["requirement_test_success_established"]
    assert not row["review_task_closed"]
    assert UNCHANGED not in by_path(report)
    for version, total, observed in zip(tested.VERSIONS, p["environments"], row["environments"]):
        assert total["python_version"] == observed["python_version"] == version
        assert observed["receipt_state"] == "receipt_reconciled"
        assert observed["report_format"] == events.FORMAT
        assert observed["path_observation_state"] == "passing_outcomes_reported"
        assert observed["reported_outcome_count"] == 2
        assert observed["reported_outcome_counts"] == {"passed": 2, "failed": 0, "error": 0, "skipped": 0}
        assert total["global_reported_outcome_counts"] == {"passed": 3, "failed": 0, "error": 0, "skipped": 1}
        assert total["unique_changed_path_associated_outcome_counts"] == observed["reported_outcome_counts"]
        assert total["remaining_global_outcome_counts"] == {"passed": 1, "failed": 0, "error": 0, "skipped": 1}
        assert total["path_observation_state_counts"]["passing_outcomes_reported"] == 1
    assert p["all_declared_environment_receipts_reconciled"]
    assert p["all_declared_environment_jobs_report_success"]
    assert p["supplemental_pytest_blockers"] == []
    assert p["unclassified_open_pr_numbers"] == [999]
    assert p["closed_task_count"] == p["closed_requirement_count"] == 0
    assert all(p[key] is False for key in changed.FLAGS)
    assert changed.verify(report, report["sha256"], *args(ready), authorized=True) == report
    assert git(ready[0][0][0], "status", "--porcelain") == ""


def test_missing_receipts_are_null_not_zero_outcome_counts(prepared):
    ready = fixture(prepared, versions=("3.9", "3.11"), supplied=("3.9",))
    p = capture(ready)["payload"]
    path = p["changed_test_paths"][0]
    assert [row["receipt_state"] for row in path["environments"]] == [
        "receipt_reconciled", "archive_not_supplied", "not_observed"]
    for row, total in zip(path["environments"][1:], p["environments"][1:]):
        assert row["path_observation_state"] == "receipt_not_available"
        assert row["reported_outcome_count"] is None
        assert row["reported_outcome_counts"] is None
        assert row["report_format"] is None
        assert total["global_reported_outcome_counts"] is None
        assert total["unique_changed_path_associated_outcome_counts"] is None
        assert total["remaining_global_outcome_counts"] is None
        assert total["path_observation_state_counts"]["receipt_not_available"] == 1
    assert p["supplemental_pytest_blockers"] == [
        "pytest_receipt_unavailable:3.11", "pytest_receipt_unavailable:3.12"]


def test_zero_reported_outcomes_is_distinct_from_missing_receipt(prepared):
    ready = fixture(prepared, reports={"3.9": [("call", "passed", UNCHANGED)]})
    p = capture(ready)["payload"]
    row = p["changed_test_paths"][0]["environments"][0]
    assert row["path_observation_state"] == "zero_reported_outcomes"
    assert row["tracked_path_receipt_row_observed"]
    assert row["reported_outcome_count"] == 0
    assert row["reported_outcome_counts"] == {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    assert p["environments"][0]["remaining_global_outcome_counts"]["passed"] == 1
    assert p["environments"][0]["changed_test_paths_with_available_receipt_rows"] == 1
    assert p["environments"][0]["changed_test_paths_with_nonzero_outcomes"] == 0


def test_skips_adverse_and_legacy_event_denominators_are_separate(prepared):
    ready = fixture(prepared, failure="3.12", legacy=("3.9",), reports={
        "3.9": [("call", "skipped", CHANGED)],
        "3.11": [("call", "passed", CHANGED), ("setup", "skipped", CHANGED)],
        "3.12": [("call", "failed", CHANGED), ("call", "passed", CHANGED), ("teardown", "error", CHANGED)],
    })
    p = capture(ready)["payload"]
    observations = p["changed_test_paths"][0]["environments"]
    assert [row["path_observation_state"] for row in observations] == [
        "only_skipped_outcomes_reported", "passing_and_skipped_outcomes_reported", "adverse_outcomes_reported"]
    assert [row["report_format"] for row in observations] == [tested.LEGACY_FORMAT, events.FORMAT, events.FORMAT]
    assert observations[2]["reported_outcome_counts"] == {"passed": 1, "failed": 1, "error": 1, "skipped": 0}
    assert not p["all_declared_environment_jobs_report_success"]
    assert p["supplemental_pytest_blockers"] == ["pytest_job_not_successful:3.12"]
    assert not observations[2]["job_required_success_observed"]


def test_passing_path_does_not_override_global_adverse_job(prepared):
    ready = fixture(prepared, failure="3.12", reports={
        "3.12": [("call", "passed", CHANGED), ("call", "failed", UNCHANGED)]})
    p = capture(ready)["payload"]
    row = p["changed_test_paths"][0]["environments"][2]
    assert row["path_observation_state"] == "passing_outcomes_reported"
    assert not row["job_required_success_observed"]
    assert p["environments"][2]["remaining_global_outcome_counts"]["failed"] == 1
    assert not p["all_declared_environment_jobs_report_success"]
    assert p["supplemental_pytest_blockers"] == ["pytest_job_not_successful:3.12"]


def test_removed_proposed_test_path_does_not_become_a_zero_count(graph):
    root, *_ = graph
    (root / CHANGED).unlink()
    commit(root, "omit selected test")
    ready = fixture(prepare(graph), reports={version: [("call", "passed", UNCHANGED)] for version in tested.VERSIONS})
    p = capture(ready)["payload"]
    row = p["changed_test_paths"][0]
    assert row["path"] == CHANGED
    assert row["candidate_source_state"] == "missing"
    assert row["candidate_difference"]
    assert row["selected_test_anchor"]
    assert p["changed_test_source_state_counts"]["missing"] == 1
    for observed in row["environments"]:
        assert observed["path_observation_state"] == "path_not_tracked_in_checkout"
        assert observed["reported_outcome_counts"] is None
        assert not observed["tracked_path_receipt_row_observed"]


def test_integration_only_test_changes_are_retained_without_inferred_requirements(graph):
    root, *_ = graph
    write(root, EXTRA, "not executed\n")
    commit(root, "candidate-only test source")
    ready = fixture(prepare(graph), reports={version: [
        ("call", "passed", CHANGED), ("call", "passed", EXTRA), ("call", "passed", UNCHANGED)]
        for version in tested.VERSIONS})
    report = capture(ready)
    p = report["payload"]
    assert p["changed_test_path_count"] == 2
    assert p["changed_other_test_path_count"] == 1
    row = by_path(report)[EXTRA]
    assert row["outside_proposal_candidate_change"]
    assert row["candidate_difference"]
    assert not row["selected_test_anchor"]
    assert row["linked_master_requirement_ids"] == []
    assert row["proposal_reference_count"] == 0
    assert row["direct_source_journal_task_ids"] == []
    assert len(row["review_context_task_ids"]) == 1
    for env in p["environments"]:
        assert env["unique_changed_path_associated_outcome_counts"]["passed"] == 2
        assert env["remaining_global_outcome_counts"]["passed"] == 1


def test_repeated_proposal_references_never_duplicate_outcome_denominator(graph):
    root, roster, extension, baseline = graph
    base = roster["main_commit"]
    git(root, "checkout", "-b", "alternative-test", base)
    write(root, CHANGED, "different proposed test\n")
    alternative = commit(root, "alternative test proposal")
    git(root, "checkout", "combined")
    roster = copy.deepcopy(roster)
    roster["branches"].append(branch(3, base, alternative))
    ready = fixture(prepare((root, roster, extension, baseline)))
    p = capture(ready)["payload"]
    row = p["changed_test_paths"][0]
    assert p["changed_test_path_count"] == 1
    assert p["changed_test_proposal_reference_count"] == 2
    assert row["proposing_dependency_prs"] == [2, 3]
    assert len(row["direct_source_journal_task_ids"]) == 2
    assert row["remaining_required_resolution"]
    for env in p["environments"]:
        assert env["unique_changed_path_associated_outcome_counts"]["passed"] == 2
        assert env["global_reported_outcome_counts"]["passed"] == 3


def test_no_changed_test_paths_retains_global_receipts(graph):
    root, roster, extension, baseline = graph
    # Deliberately omit the citation proposal from the declared roster;
    # remove its candidate-only test path too. The selected missing test
    # anchor remains a requirement gap, not an actual changed path.
    roster = copy.deepcopy(roster)
    roster["branches"] = roster["branches"][:1]
    (root / CHANGED).unlink()
    commit(root, "remove citation test")
    ready = fixture(prepare((root, roster, extension, baseline)), reports={
        version: [("call", "passed", UNCHANGED)] for version in tested.VERSIONS})
    p = capture(ready)["payload"]
    assert p["changed_test_path_count"] == 0
    assert p["changed_test_paths"] == []
    for env in p["environments"]:
        assert env["unique_changed_path_associated_outcome_counts"] == {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
        assert env["remaining_global_outcome_counts"] == env["global_reported_outcome_counts"]


@pytest.mark.parametrize("kind", ["candidate", "tree", "audit", "matrix", "native", "tracked_count",
                                  "tracked_roster", "environment_count", "environment_order", "authority"])
def test_cross_report_mismatch_is_refused(ready, kind):
    content, capability, observation, paths = components(ready)
    if kind == "candidate":
        content = reseal(content, lambda p: p.update(candidate_source_commit="f"*40))
    elif kind == "tree":
        content = reseal(content, lambda p: p.update(candidate_tree_sha256="f"*64))
    elif kind == "audit":
        content = reseal(content, lambda p: p.update(dependency_audit_sha256="f"*64))
    elif kind == "matrix":
        observation = reseal(observation, lambda p: p.update(matrix_sha256="f"*64))
    elif kind == "native":
        observation = reseal(observation, lambda p: p.update(combined_observation_sha256="f"*64))
    elif kind == "tracked_count":
        observation = reseal(observation, lambda p: p.update(tracked_test_path_count=999))
    elif kind == "tracked_roster":
        paths = {**paths, "tests_unit/invented.py": "present"}
    elif kind == "environment_count":
        observation = reseal(observation, lambda p: p.update(environment_count=4))
    elif kind == "environment_order":
        observation = reseal(observation, lambda p: p["environments"].reverse())
    else:
        content = reseal(content, lambda p: p.update(merge_authorized=True))
    with pytest.raises(ValueError):
        changed._project(content, capability, observation, paths)


def test_wrong_type_and_unavailable_tracked_row_states_are_explicit():
    env = {"python_version": "3.9", "receipt": {"receipt_sha256": "a"*64},
           "state": "receipt_reconciled", "job": {"status": "completed", "conclusion": "success",
                                                "required_success_observed": True}}
    observed = {"candidate_source_state": "wrong_type", "reported_outcome_counts": {
        "passed": 1, "failed": 0, "error": 0, "skipped": 0}, "reported_case_count": 1}
    row = changed._path_environment(CHANGED, "wrong_type", env, {CHANGED: observed})
    assert row["path_observation_state"] == "tracked_path_wrong_type"
    assert row["reported_outcome_count"] == 1
    with pytest.raises(ValueError, match="omitted"):
        changed._path_environment(CHANGED, "present", env, {})
    with pytest.raises(ValueError, match="absent tracked"):
        changed._path_environment(CHANGED, "missing", env, {CHANGED: observed})


def test_unapproved_or_malformed_archives_fail_before_replay(ready, monkeypatch):
    monkeypatch.setattr(matrix, "capture", lambda *a, **k: pytest.fail("unapproved replay"))
    with pytest.raises(ValueError, match="authorization"):
        changed.capture(*args(ready))
    for value in (None, {"4.0": b"x"}, {"3.9": b""}, {"3.9": "not bytes"}):
        with pytest.raises(ValueError):
            changed.capture(value, *args(ready)[1:], authorized=True)


def test_resealed_report_does_not_establish_coverage(ready):
    report = capture(ready)
    altered = reseal(report, lambda p: p.update(implementation_test_coverage_established=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        changed.verify(altered, altered["sha256"], *args(ready), authorized=True)


def test_note_bodies_and_testcase_names_do_not_escape(ready):
    native, archives = ready
    journal = event_chain(native[2])
    report = capture(ready, journal)
    for event in journal:
        assert event["payload"]["note"] not in str(report)
        assert event["payload"]["reviewer_label"] not in str(report)
    assert "event-000001" not in str(report)


def test_cli_capture_verify_and_output_boundaries(ready, tmp_path, capsys):
    native, archives = ready
    flags, event_dir = cli_files(native, tmp_path, [])
    directory = tmp_path / "archives"
    directory.mkdir()
    for version, raw in archives.items():
        (directory / ("pytest-" + version + ".zip")).write_bytes(raw)
    flags += ["--archives", str(directory)]
    out = tmp_path / "changed.json"
    assert changed.main(["capture", *flags, "--output", str(out)]) == 0
    value = gate.read_json(out)
    assert value == capture(ready)
    assert capsys.readouterr().out.strip() == value["sha256"]
    checked = tmp_path / "checked.json"
    assert changed.main(["verify", *flags, "--report", str(out), "--report-sha256",
                         value["sha256"], "--output", str(checked)]) == 0
    assert gate.read_json(checked) == value
    for target in (out, native[0][0] / "forbidden.json", event_dir / "forbidden.json", directory / "forbidden.json"):
        assert changed.main(["capture", *flags, "--output", str(target)]) == 2
