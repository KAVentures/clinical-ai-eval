"""Native event-format receipts remain distinct from legacy testcase evidence."""
import copy
import csv
import hashlib
import io

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_ci_pytest_raw_replay as raw_replay
from tools import issue160_ci_pytest_transition as transition
from tools import issue160_integration_gate as gate
from tools import issue160_native_capability_matrix as matrix
from tools import issue160_private_capability_review_html as html
from tools import issue160_private_review_directory as directory
from tools import issue160_pytest_event_junit as events
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_native_capability_matrix import inputs
from tests_unit.test_issue160_ci_pytest_matrix import (
    append_artifact, append_steps, archive, identity, runner_report, selected_test,
)


def raw_events(prepared, *, failed=False, subtests=4):
    path = selected_test(prepared)
    return events.render([
        ("subtest", "passed", path),
        *[("subtest", "passed", path) for _ in range(subtests - 1)],
        ("call", "failed" if failed else "passed", path),
        ("setup", "skipped", path),
    ])


def fixture(prepared, *, event_versions=("3.12",), failure=None, supplied=None, subtests=4):
    rows = list(prepared)
    jobs = rows[11] = copy.deepcopy(rows[11])
    artifacts = rows[12] = copy.deepcopy(rows[12])
    archives, raw_reports = {}, {}
    ident = identity(rows)
    for version in tested.VERSIONS:
        job = next(row for row in jobs["jobs"] if row["name"] == tested.job_name(version))
        append_steps(job)
        if failure == version:
            job["conclusion"] = "failure"
            next(row for row in job["steps"] if row["name"] == tested.STEPS[0])["conclusion"] = "failure"
        if version in event_versions:
            raw = raw_events(rows, failed=failure == version, subtests=subtests)
            receipt = tested.make_receipt(rows[0], ident, version, raw)
        else:
            receipt, raw = runner_report(rows, status="failed" if failure == version else "passed",
                                         version=version)
        z = archive(receipt)
        append_artifact(artifacts, ident, version, z)
        if supplied is None or version in supplied:
            archives[version] = z
            raw_reports[version] = raw
    native = inputs(rows)
    value = matrix.capture(*native, authorized=True)
    return (value, value["sha256"], native, archives), raw_reports


@pytest.fixture
def event_inputs(prepared):
    return fixture(prepared)


def observation(inputs):
    result = tested.capture(*inputs, authorized=True)
    return result, result["sha256"], inputs


def test_new_receipt_format_has_exact_event_kind_totals(prepared):
    raw = raw_events(prepared)
    value = tested.make_receipt(prepared[0], identity(prepared), "3.12", raw)
    p = value["payload"]
    assert value["schema"] == tested.EVENT_RECEIPT
    assert p["report_format"] == events.FORMAT
    assert p["raw_junit_sha256"] == hashlib.sha256(raw).hexdigest()
    assert p["summary"]["reported_case_count"] == 6
    assert p["summary"]["reported_outcome_counts"] == {"passed": 5, "failed": 0, "error": 0, "skipped": 1}
    assert p["event_kind_outcome_counts"]["subtest"]["passed"] == 4
    assert p["event_kind_outcome_counts"]["call"]["passed"] == 1
    assert p["event_kind_outcome_counts"]["setup"]["skipped"] == 1
    tree, paths = tested._checkout(prepared[0], identity(prepared))
    assert tested._receipt(value, identity(prepared), "3.12", tree, paths) == p
    assert "event-000001" not in str(value)
    assert tested.receipt_format(p) == events.FORMAT


def test_legacy_receipt_payload_and_digest_are_preserved(prepared):
    legacy, raw = runner_report(prepared)
    p = legacy["payload"]
    assert legacy["schema"] == tested.RECEIPT
    assert "report_format" not in p
    assert "event_kind_outcome_counts" not in p
    assert tested.receipt_format(p) == tested.LEGACY_FORMAT
    assert tested.make_receipt(prepared[0], identity(prepared), "3.12", raw) == legacy
    tree, paths = tested._checkout(prepared[0], identity(prepared))
    assert tested._receipt(legacy, identity(prepared), "3.12", tree, paths) == p


@pytest.mark.parametrize("mode", ["wrong_format", "missing_kind", "extra_kind", "wrong_sum",
                                  "infrastructure_pass", "call_error", "bool_count", "legacy_schema"])
def test_event_receipt_rejects_resealed_inconsistent_kind_counts(prepared, mode):
    raw = raw_events(prepared)
    value = tested.make_receipt(prepared[0], identity(prepared), "3.12", raw)

    def edit(p):
        counts = p["event_kind_outcome_counts"]
        if mode == "wrong_format":
            p["report_format"] = tested.LEGACY_FORMAT
        elif mode == "missing_kind":
            del counts["subtest"]
        elif mode == "extra_kind":
            counts["extra"] = dict(counts["call"])
        elif mode == "wrong_sum":
            counts["subtest"]["passed"] += 1
        elif mode == "infrastructure_pass":
            counts["call"]["passed"] -= 1
            counts["setup"]["passed"] += 1
        elif mode == "call_error":
            counts["call"]["passed"] -= 1
            counts["call"]["error"] += 1
        elif mode == "bool_count":
            counts["call"]["passed"] = True

    altered = reseal(value, edit)
    if mode == "legacy_schema":
        altered = gate.seal(tested.RECEIPT, altered["payload"])
    tree, paths = tested._checkout(prepared[0], identity(prepared))
    with pytest.raises(ValueError):
        tested._receipt(altered, identity(prepared), "3.12", tree, paths)


def test_native_observation_preserves_mixed_report_formats(event_inputs):
    args, raw_reports = event_inputs
    value = tested.capture(*args, authorized=True)
    p = value["payload"]
    assert p["all_declared_environment_receipts_reconciled"]
    assert p["all_declared_environment_jobs_report_success"]
    assert p["closed_requirement_count"] == 0
    env = {row["python_version"]: row for row in p["environments"]}
    assert tested.receipt_format(env["3.9"]["receipt"]) == tested.LEGACY_FORMAT
    assert tested.receipt_format(env["3.11"]["receipt"]) == tested.LEGACY_FORMAT
    assert tested.receipt_format(env["3.12"]["receipt"]) == events.FORMAT
    assert "event_kind_outcome_counts" not in env["3.9"]["receipt"]
    assert env["3.12"]["receipt"]["event_kind_outcome_counts"]["subtest"]["passed"] == 4
    assert env["3.12"]["receipt"]["raw_junit_sha256"] == hashlib.sha256(raw_reports["3.12"]).hexdigest()
    assert tested.verify(value, value["sha256"], *args, authorized=True) == value


def test_failed_event_environment_preserves_adverse_outcomes(prepared):
    args, _ = fixture(prepared, failure="3.12")
    p = tested.capture(*args, authorized=True)["payload"]
    row = p["environments"][2]
    assert row["receipt"]["event_kind_outcome_counts"]["call"]["failed"] == 1
    assert row["receipt"]["event_kind_outcome_counts"]["subtest"]["passed"] == 4
    assert p["supplemental_observation_blockers"] == ["pytest_job_not_successful:3.12"]
    assert not p["all_declared_environment_jobs_report_success"]


def test_optional_raw_replay_reproduces_legacy_and_event_receipts(event_inputs):
    args, raw_reports = event_inputs
    value, pin, _ = observation(args)
    raw_pins = {key: hashlib.sha256(raw).hexdigest() for key, raw in raw_reports.items()}
    plan = raw_replay.freeze(value, pin, raw_pins, authorized=True)
    inputs = (value, pin, plan, plan["sha256"], raw_reports, args)
    report = raw_replay.capture(*inputs, authorized=True)
    p = report["payload"]
    assert p["exact_raw_report_replay_count"] == 3
    assert p["environment_raw_replays"][2]["report_format"] == events.FORMAT
    assert p["environment_raw_replays"][2]["event_kind_outcome_counts"]["subtest"]["passed"] == 4
    assert "report_format" not in p["environment_raw_replays"][0]
    assert not p["actual_ci_execution_reproduced"]
    assert raw_replay.verify(report, report["sha256"], *inputs, authorized=True) == report


def test_partial_raw_replay_retains_event_format_without_claiming_reproduction(event_inputs):
    args, raw_reports = event_inputs
    value, pin, _ = observation(args)
    raw = {"3.9": raw_reports["3.9"]}
    plan = raw_replay.freeze(value, pin, {"3.9": hashlib.sha256(raw["3.9"]).hexdigest()}, authorized=True)
    p = raw_replay.capture(value, pin, plan, plan["sha256"], raw, args, authorized=True)["payload"]
    row = p["environment_raw_replays"][2]
    assert row["report_format"] == events.FORMAT
    assert row["event_kind_outcome_counts"] is None
    assert not row["raw_report_replayed"]


def test_transition_does_not_subtract_legacy_case_counts_from_event_counts(prepared, event_inputs):
    new, _ = event_inputs
    old, _ = fixture(prepared, event_versions=())
    args = (prepared[0], *observation(old), *observation(new))
    value = transition.capture(*args, authorized=True)
    assert value["schema"] == transition.EVENT_SCHEMA
    p = value["payload"]
    row = p["environment_changes"][2]
    assert row["previous_report_format"] == tested.LEGACY_FORMAT
    assert row["current_report_format"] == events.FORMAT
    assert row["previous_reported_case_count"] == 3
    assert row["current_reported_case_count"] == 6
    assert row["observation_state"] == "different_report_formats"
    assert row["reported_count_delta"] is None
    assert row["reported_case_count_delta"] is None
    assert row["same_reported_denominator"] is None
    for path in p["selected_test_path_changes"]:
        observation_row = path["environment_changes"][2]
        if observation_row["previous_counts"] is not None and observation_row["current_counts"] is not None:
            assert observation_row["observation_state"] == "different_report_formats"
            assert observation_row["reported_count_delta"] is None
    assert p["environment_changes"][0]["observation_state"] == "same_reported_counts"
    assert transition.verify(value, value["sha256"], *args, authorized=True) == value


def test_event_to_event_comparison_retains_descriptive_count_delta(prepared, event_inputs):
    old, _ = event_inputs
    new, _ = fixture(prepared, subtests=5)
    args = (prepared[0], *observation(old), *observation(new))
    p = transition.capture(*args, authorized=True)["payload"]
    row = p["environment_changes"][2]
    assert row["previous_report_format"] == row["current_report_format"] == events.FORMAT
    assert row["observation_state"] == "changed_reported_counts"
    assert row["reported_case_count_delta"] == 1
    assert row["reported_count_delta"]["passed"] == 1
    assert not row["paired_test_identity_established"]
    assert not p["regression_causation_established"]


def test_legacy_only_transition_retains_original_schema_and_state_roster(prepared):
    old, _ = fixture(prepared, event_versions=(), supplied=("3.9",))
    new, _ = fixture(prepared, event_versions=())
    value = transition.capture(prepared[0], *observation(old), *observation(new), authorized=True)
    assert value["schema"] == transition.SCHEMA
    p = value["payload"]
    assert all("previous_report_format" not in row for row in p["environment_changes"])
    assert all(set(row["path_observation_state_counts"]) == set(transition.REPORT_STATES)
               for row in p["selected_path_environment_state_counts"])


def test_html_and_csv_exports_identify_event_reporting_basis(event_inputs):
    args, _ = event_inputs
    value, pin, native, archives = args
    report = tested.capture(*args, authorized=True)
    manifest, files = directory.build(*native, archives, authorized=True)
    raw = files[directory.HTML]
    assert raw == html.capture(*native, archives, authorized=True)
    assert b"Outcome-event reporting basis" in raw
    assert b"not unique collected tests" in raw
    assert events.FORMAT.encode() in raw
    assert b"event-000001" not in raw
    for name in (directory.TEST_ENVS_CSV, directory.TEST_PATHS_CSV):
        rows = list(csv.DictReader(io.StringIO(files[name].decode("utf-8"))))
        assert rows
        for row in rows:
            expected = events.FORMAT if row["python_version"] == "3.12" else tested.LEGACY_FORMAT
            assert row["report_format"] == expected
    assert manifest["payload"]["supplemental_pytest_sha256"] == report["sha256"]
