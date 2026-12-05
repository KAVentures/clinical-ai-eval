"""Exact candidate historical observation and application-receipt scope checks."""
import copy
from pathlib import Path

import pytest

from tools import issue160_exact_contract_observations as review
from tools import issue160_historical_contract_rehearsal as historical
from tools import issue160_integration_gate as gate


ROOT = Path(__file__).resolve().parents[1] / "docs" / "issue160"
ORIGINAL_PIN = "689df66055ada228e29a82d57c890a60c097dc2046d43cc8e57d80502dfecbb7"


@pytest.fixture
def observed():
    value = gate.read_json(ROOT / "retained-exact-contract-observations-188-47425347451.json")
    original = historical.normalize(gate.read_json(ROOT / "frozen-historical-contract-campaign-181.json"))
    assert gate.digest(original) == ORIGINAL_PIN
    return value, original


def run(observed):
    value, original = observed
    return review.capture(value, gate.digest(value), original, ORIGINAL_PIN, authorized=True)


def test_actual_historical_observation(observed):
    p = run(observed)["payload"]
    assert p["case_count"] == p["matching_case_count"] == 5
    assert p["matching_selected_item_context_count"] == 735
    assert p["nonmatching_or_unavailable_case_count"] == 0
    assert p["overall_run_conclusion"] == "failure"
    assert p["native_job_conclusion"] == "success"
    assert all(r["conclusion"] == "failure" for r in p["focused_jobs"])
    assert [r["shared_items"] for r in p["cases"]] == [176, 156, 278, 101, 24]
    assert p["closed_requirement_count"] == 0
    assert all(p[k] is False for k in review.FLAGS)


@pytest.mark.parametrize("kind", ["missing_case", "duplicate_case", "unknown_case", "duplicate_job",
                                   "duplicate_report", "wrong_checkout", "wrong_plan", "wrong_scope_pin",
                                   "wrong_path_count", "bool_count", "extra_shared", "wrong_match",
                                   "partial_count", "wrong_overall", "unknown_version", "wrong_repository"])
def test_resealed_inconsistent_observation_refused(observed, kind):
    value, original = copy.deepcopy(observed)
    rows = value["cases"]
    s = rows[0]["summary"]
    if kind == "missing_case":
        rows.pop()
    elif kind == "duplicate_case":
        rows[-1] = copy.deepcopy(rows[0])
    elif kind == "unknown_case":
        s["dependency_pr"] = 999
    elif kind == "duplicate_job":
        rows[0]["job_id"] = value["native_job_id"]
    elif kind == "duplicate_report":
        rows[0]["report_sha256"] = rows[1]["report_sha256"]
    elif kind == "wrong_checkout":
        s["candidate"]["commit"] = "e" * 40
    elif kind == "wrong_plan":
        s["plan_sha256"] = "a" * 64
    elif kind == "wrong_scope_pin":
        value["contract_spec_sha256"] = "a" * 64
    elif kind == "wrong_path_count":
        s["selected_test_path_count"] += 1
    elif kind == "bool_count":
        s["original_items"] = True
    elif kind == "extra_shared":
        s["shared_items"] += 1
    elif kind == "wrong_match":
        s["changed_items"] = 1
    elif kind == "partial_count":
        s["shared_items"] = None
    elif kind == "wrong_overall":
        value["overall_run_conclusion"] = "success"
    elif kind == "unknown_version":
        value["focused_jobs"][0]["python"] = "3.13"
    else:
        value["repository"] = "other/repo"
    with pytest.raises(ValueError):
        run((value, original))


def test_adverse_case_remains_visible(observed):
    value, original = copy.deepcopy(observed)
    s = value["cases"][0]["summary"]
    s["changed_items"] = 1
    s["blockers"] = ["shared_identity_outcome_changed"]
    s["selected_contract_observations_match"] = False
    p = run((value, original))["payload"]
    assert p["matching_case_count"] == 4
    assert p["matching_selected_item_context_count"] == 559
    assert p["nonmatching_or_unavailable_case_count"] == 1
    assert p["cases"][0]["changed_items"] == 1
    assert not p["cases"][0]["observed_selected_case_match"]


def test_unavailable_case_does_not_inflate_denominator(observed):
    value, original = copy.deepcopy(observed)
    s = value["cases"][0]["summary"]
    for k in ("shared_items", "missing_items", "additional_items", "changed_items"):
        s[k] = None
    s["original_items"] = None
    s["blockers"] = ["original:profile_unavailable"]
    s["selected_contract_observations_match"] = False
    p = run((value, original))["payload"]
    assert p["matching_case_count"] == 4
    assert p["cases"][0]["shared_items"] is None


def test_failed_job_with_matching_summary_not_counted(observed):
    value, original = copy.deepcopy(observed)
    value["cases"][0]["job_conclusion"] = "failure"
    p = run((value, original))["payload"]
    assert p["matching_case_count"] == 4
    assert p["cases"][0]["selected_contract_observations_match"]
    assert not p["cases"][0]["observed_selected_case_match"]


def test_independent_pins_and_reproduction(observed):
    value, original = observed
    args = (value, gate.digest(value), original, ORIGINAL_PIN)
    report = run(observed)
    assert review.verify(report, report["sha256"], *args, authorized=True) == report
    with pytest.raises(ValueError):
        review.capture(value, "a" * 64, original, ORIGINAL_PIN, authorized=True)
    with pytest.raises(ValueError):
        review.capture(*args)
    forged = gate.seal(review.REPORT, dict(report["payload"], merge_authorized=True))
    with pytest.raises(ValueError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *args, authorized=True)


@pytest.fixture
def partial_scope():
    return (gate.read_json(ROOT / "frozen-partial-receipts-188.json"),
            gate.read_json(ROOT / "frozen-main-consolidation-181-187.json"))


def test_partial_scope_preserves_candidate_and_unselected_python(partial_scope):
    p = review.normalize_partial_scope(*partial_scope)
    assert p["ci_plan"]["identity"]["pr_number"] == 188
    assert len(p["roster"]["branches"]) == 24
    assert len(p["selected_archives"]) == 3
    assert set(p["unselected_archives"]) == {"pytest-3.9.zip", "pytest-3.11.zip", "pytest-3.12.zip"}
    assert p["observed_run_status"] == "in_progress"
    assert sum(x == "success" for x in p["observed_job_conclusions"].values()) == 4


@pytest.mark.parametrize("kind", ["wrong_candidate", "wrong_repo", "missing_job", "unknown_job",
                                   "missing_archive", "duplicate_archive", "bad_digest"])
def test_partial_scope_invalid_boundaries_rejected(partial_scope, kind):
    value, scope = copy.deepcopy(partial_scope)
    if kind == "wrong_candidate":
        value["ci_plan"]["identity"]["head_sha"] = "a" * 40
    elif kind == "wrong_repo":
        value["ci_plan"]["identity"]["repository_id"] += 1
    elif kind == "missing_job":
        del value["observed_job_conclusions"]["wheel"]
    elif kind == "unknown_job":
        value["observed_job_conclusions"]["arbitrary"] = "success"
    elif kind == "missing_archive":
        del value["selected_archives"]["payload.zip"]
    elif kind == "duplicate_archive":
        value["selected_archives"]["citation.zip"] = value["selected_archives"]["original.zip"]
    else:
        value["selected_archives"]["payload.zip"]["archive_sha256"] = "not-a-pin"
    with pytest.raises(ValueError):
        review.normalize_partial_scope(value, scope)

def test_five_archive_scope_preserves_three_prior_pins(partial_scope):
    earlier, scope = partial_scope
    later = gate.read_json(ROOT / "frozen-partial-receipts-188-five.json")
    a = review.normalize_partial_scope(earlier, scope)
    b = review.normalize_partial_scope(later, scope)
    for key in ("ci_plan", "ci_plan_sha256", "roster", "source_roster_sha256", "native_audit_sha256"):
        assert a[key] == b[key]
    assert all(b["selected_archives"][name] == row for name, row in a["selected_archives"].items())
    assert len(b["selected_archives"]) == 5
    assert b["unselected_archives"] == ["pytest-3.9.zip"]
    assert b["observed_job_conclusions"]["test (3.11)"] == "success"
    assert b["observed_job_conclusions"]["test (3.12)"] == "success"
    assert b["observed_job_conclusions"]["test (3.9)"] is None


def test_retain_exact_partial_receipt_observation(partial_scope):
    earlier, scope = partial_scope
    p = review.normalize_partial_scope(earlier, scope)
    retained = gate.read_json(ROOT / "retained-partial-receipt-188-47429844736.json")
    q = retained["summary"]
    assert retained["job_conclusion"] == "success"
    assert q["identity"] == p["ci_plan"]["identity"]
    assert q["native_audit_sha256"] == p["native_audit_sha256"]
    assert q["selected_archives"] == p["selected_archives"]
    assert q["selected_archive_count"] == 3
    assert q["selected_archive_pins_matched"] is True
    assert q["selected_partial_receipts_reconciled"] is True
    assert q["application_receipts_reconciled_count"] == 2
    assert q["provider_scope_blocker_count"] == 1
    assert q["reported_all_required_job_success"] is False
    assert q["selected_receipt_review_blockers"] == []


def test_full_suite_log_observations_do_not_transfer_ci(partial_scope):
    _, scope = partial_scope
    later = review.normalize_partial_scope(gate.read_json(ROOT / "frozen-partial-receipts-188-five.json"), scope)
    p = gate.read_json(ROOT / "retained-full-suite-log-188-47424311256.json")
    assert p["identity"] == later["ci_plan"]["identity"]
    assert p["observed_run_status"] == "in_progress"
    by_version = {r["python_version"]: r for r in p["jobs"]}
    assert set(by_version) == {"3.9", "3.11", "3.12"}
    for version in ("3.11", "3.12"):
        row = by_version[version]
        assert row["artifact"] == later["selected_archives"]["pytest-" + version + ".zip"]
        assert row["conclusion"] == "success"
        assert row["passed"] == 13545 and row["skipped"] == 75
        assert row["subtests_passed"] == 148
    assert by_version["3.9"]["conclusion"] is None
    assert by_version["3.9"]["passed"] is None
    assert by_version["3.9"]["artifact"] is None

@pytest.fixture
def complete_scope():
    root = ROOT
    return (gate.read_json(root / "frozen-complete-receipts-188.json"),
            gate.read_json(root / "frozen-main-consolidation-181-187.json"),
            gate.read_json(root / "frozen-partial-receipts-188-five.json"))


def test_complete_scope_preserves_exact_partial_and_ci_attempt(complete_scope):
    value, scope, prior = complete_scope
    p = review.normalize_complete_scope(value, scope, prior)
    old = review.normalize_partial_scope(prior, scope)
    assert p["ci_plan"] == old["ci_plan"]
    assert p["ci_plan_sha256"] == old["ci_plan_sha256"]
    assert p["source_roster_sha256"] == old["source_roster_sha256"]
    assert p["native_audit_sha256"] == old["native_audit_sha256"]
    assert p["prior_partial_scope_sha256"] == gate.digest(prior)
    assert len(p["selected_archives"]) == 6
    assert len(p["previously_selected_archives"]) == 5
    assert p["newly_selected_archives"] == ["pytest-3.9.zip"]
    assert p["selected_archives"]["pytest-3.9.zip"]["artifact_id"] == 15908742554
    assert all(p["selected_archives"][name] == item for name, item in old["selected_archives"].items())
    assert p["observed_run_status"] == "completed"
    assert set(p["observed_job_conclusions"].values()) == {"success"}


@pytest.mark.parametrize("kind", [
    "partial_schema", "missing_archive", "extra_archive", "duplicate_artifact_id",
    "changed_prior_id", "changed_prior_digest", "wrong_new_digest", "bool_artifact_id",
    "wrong_attempt", "wrong_run", "wrong_checkout", "wrong_source_audit",
    "running", "missing_job", "extra_job", "failed_job", "cancelled_job", "unobserved_job",
])
def test_complete_scope_refuses_inconsistent_inputs(complete_scope, kind):
    value, scope, prior = copy.deepcopy(complete_scope)
    selected = value["selected_archives"]
    if kind == "partial_schema":
        value["schema"] = review.PARTIAL_SCOPE
    elif kind == "missing_archive":
        del selected["pytest-3.9.zip"]
    elif kind == "extra_archive":
        selected["extra.zip"] = copy.deepcopy(selected["pytest-3.9.zip"])
    elif kind == "duplicate_artifact_id":
        selected["pytest-3.9.zip"]["artifact_id"] = selected["pytest-3.11.zip"]["artifact_id"]
    elif kind == "changed_prior_id":
        selected["pytest-3.11.zip"]["artifact_id"] += 1
    elif kind == "changed_prior_digest":
        selected["original.zip"]["archive_sha256"] = "f" * 64
    elif kind == "wrong_new_digest":
        selected["pytest-3.9.zip"]["archive_sha256"] = "not-a-digest"
    elif kind == "bool_artifact_id":
        selected["pytest-3.9.zip"]["artifact_id"] = True
    elif kind == "wrong_attempt":
        value["ci_plan"]["identity"]["run_attempt"] += 1
    elif kind == "wrong_run":
        value["ci_plan"]["identity"]["run_id"] += 1
    elif kind == "wrong_checkout":
        value["target"]["checkout_sha"] = "f" * 40
    elif kind == "wrong_source_audit":
        value["source_audit_sha256"] = "f" * 64
    elif kind == "running":
        value["observed_run_status"] = "in_progress"
    elif kind == "missing_job":
        del value["observed_job_conclusions"]["test (3.9)"]
    elif kind == "extra_job":
        value["observed_job_conclusions"]["unrelated"] = "success"
    else:
        value["observed_job_conclusions"]["test (3.9)"] = {
            "failed_job": "failure", "cancelled_job": "cancelled", "unobserved_job": None,
        }[kind]
    with pytest.raises(ValueError):
        review.normalize_complete_scope(value, scope, prior)


def test_complete_scope_is_not_native_verification(complete_scope):
    with pytest.raises(ValueError, match="explicit private"):
        review.verify_complete_receipts(None, None, None, None, None, *complete_scope)


def test_completed_log_is_exact_and_keeps_interpreter_counts_separate(complete_scope):
    p = review.normalize_complete_scope(*complete_scope)
    v = gate.read_json(ROOT / "retained-complete-suite-log-188-47424311256.json")
    assert v["identity"] == p["ci_plan"]["identity"]
    assert v["observed_run_status"] == "completed"
    assert v["observed_run_conclusion"] == "success"
    rows = {r["python_version"]: r for r in v["jobs"]}
    assert set(rows) == {"3.9", "3.11", "3.12"}
    assert rows["3.9"]["passed"] == 13543
    assert rows["3.9"]["skipped"] == 77
    assert rows["3.9"]["subtests_passed"] is None
    for version in ("3.11", "3.12"):
        assert rows[version]["passed"] == 13545
        assert rows[version]["skipped"] == 75
        assert rows[version]["subtests_passed"] == 148
    for version, row in rows.items():
        assert row["artifact"] == p["selected_archives"]["pytest-" + version + ".zip"]
        assert row["conclusion"] == "success"


def test_retained_five_receipt_summary_is_not_a_complete_native_report(complete_scope):
    _, scope, prior = complete_scope
    p = review.normalize_partial_scope(prior, scope)
    v = gate.read_json(ROOT / "retained-five-receipt-188-47454234863.json")
    q = v["summary"]
    assert v["job_conclusion"] == "success"
    assert q["identity"] == p["ci_plan"]["identity"]
    assert q["selected_archives"] == p["selected_archives"]
    assert q["selected_archive_count"] == 5
    assert q["selected_archive_pins_matched"] is True
    assert q["application_receipts_reconciled_count"] == 2
    assert q["selected_pytest_receipts_reconciled_count"] == 2
    assert q["selected_receipt_review_blockers"] == []
    assert q["unselected_archives"] == ["pytest-3.9.zip"]
    assert q["reported_all_required_job_success"] is False
    assert q["provider_scope_blocker_count"] == 1


def test_retained_dossier_success_does_not_claim_review_complete():
    v = gate.read_json(ROOT / "retained-dossier-188-47454234921.json")
    assert v["job_conclusion"] == "success"
    assert v["dossier_summary"]["unresolved_path_count"] == 14
    assert v["dossier_summary"]["unresolved_reference_count"] == 18
    w = v["worklist_summary"]
    assert w["reference_count"] == 18
    assert w["linked_matching_reference_count"] == 17
    assert w["unlinked_reference_count"] == 1
    assert sum(x["selected_count"] for x in w["private_packet_observations"]) == 18
    assert len(w["private_packet_observations"]) == 6
    assert v["question_summary"] == {
        "closed_question_count": 0, "question_count": 54,
        "reference_count": 18, "references_without_active_notes": 18,
    }
    assert all(row["passed"] == 121 and row["skipped"] == 2 for row in v["focused_jobs"])


@pytest.mark.parametrize("kind", ["unstable", "job_failed", "missing_archive", "bad_archive_pin",
                                   "missing_application", "missing_test", "receipt_blocker", "overclaim"])
def test_complete_native_receipt_gate_rejects_bad_verified_projection(complete_scope, monkeypatch, kind):
    from tools import issue160_partial_full_receipt_transition as transition
    p = review.normalize_complete_scope(*complete_scope)
    row = {
        "identity": p["ci_plan"]["identity"], "native_audit_sha256": p["native_audit_sha256"],
        "reported_all_required_job_success": True, "all_independent_archive_pins_matched": True,
        "original_archive_count": 6, "application_receipts_reconciled_count": 2,
        "pytest_receipts_reconciled_count": 3, "all_selected_native_receipts_reconciled": True,
        "receipt_review_blockers": [],
        **dict.fromkeys(transition.historical.FLAGS, False),
    }
    stable = True
    if kind == "unstable":
        stable = False
    elif kind == "job_failed":
        row["reported_all_required_job_success"] = False
    elif kind == "missing_archive":
        row["original_archive_count"] = 5
    elif kind == "bad_archive_pin":
        row["all_independent_archive_pins_matched"] = False
    elif kind == "missing_application":
        row["application_receipts_reconciled_count"] = 1
    elif kind == "missing_test":
        row["pytest_receipts_reconciled_count"] = 2
    elif kind == "receipt_blocker":
        row["receipt_review_blockers"] = ["synthetic_missing_receipt"]
    else:
        row[transition.historical.FLAGS[0]] = True
    monkeypatch.setattr(transition, "_complete", lambda *args: (row, stable))
    with pytest.raises(ValueError):
        review.verify_complete_receipts(None, None, None, None, None, *complete_scope, authorized=True)
