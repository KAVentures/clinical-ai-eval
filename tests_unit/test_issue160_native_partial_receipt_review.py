"""Native partial receipt review never silently expands its retained scope."""
import copy
import hashlib

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_native_partial_receipt_review as review
from tools import issue160_private_provider_collection as collection
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_checkout_tree_receipts import reader_with_tests


def inputs(value, tmp_path, *, download=True, failure=None, exclude="pytest-3.9.zip"):
    reader = reader_with_tests(value, failure=failure)
    roster = dict(reader.roster, candidate_commit=reader.identity["checkout_sha"])
    rp = audit.pin_roster(roster)
    observed = audit.capture(value[0], roster, rp)
    selection = {}
    for member, _, _, getter in collection._artifact_specs(reader.identity):
        if member == exclude:
            continue
        meta = getter(reader.ci_export["after"]["artifact_pages"][0]["response"], reader.identity)
        selection[member] = {"artifact_id": meta["artifact_id"],
                             "archive_sha256": hashlib.sha256(reader.raw_archives[meta["artifact_id"]]).hexdigest()}
    directory = tmp_path / "collection"
    manifest = collection.prepare(directory, reader.plan, reader.pin, roster, rp,
        reader=reader, download=download, authorized=True, network_authorized=True)
    plan = review.freeze(manifest["sha256"], reader.pin, rp, observed["sha256"], selection)
    return value[0], directory, plan, plan["sha256"], reader.plan, roster


@pytest.fixture
def ready(prepared, tmp_path):
    return inputs(prepared, tmp_path)


def capture(args):
    return review.capture(*args, authorized=True)


def test_partial_review_never_interprets_later_unselected_archive(ready, monkeypatch):
    original = review.receipts.tested._archive
    calls = []
    def tracked(raw, pin):
        calls.append(pin)
        return original(raw, pin)
    monkeypatch.setattr(review.receipts.tested, "_archive", tracked)
    result = capture(ready)
    p = result["payload"]
    assert p["selected_archive_count"] == 5
    assert p["selected_archive_pins_matched"]
    assert p["selected_pytest_environment_count"] == p["selected_pytest_receipts_reconciled_count"] == 2
    assert p["application_receipts_reconciled_count"] == 2
    assert p["observed_release_claim_count"] == 6
    assert p["all_release_claims_complete_and_consistent"]
    assert p["selected_partial_receipts_reconciled"]
    assert p["reported_all_required_job_success"]
    assert p["selected_receipt_review_blockers"] == []
    excluded = next(row for row in p["pytest_receipts"] if row["python_version"] == "3.9")
    assert excluded["original_archive_present_in_collection"]
    assert excluded["unselected_archive_present_but_not_replayed"]
    assert excluded["reported_case_count"] is None
    assert excluded["receipt_sha256"] is None
    assert excluded["reported_job_success"]
    assert len(calls) == 2
    assert all(not p[key] for key in review.FLAGS)
    assert p["full_original_receipt_review_required_separately"]
    assert review.verify(result, result["sha256"], *ready, authorized=True) == result


@pytest.mark.parametrize("kind", ["artifact_id", "archive_sha256"])
def test_selected_independent_commitment_refused_before_claim_parser(ready, monkeypatch, kind):
    args = list(ready)
    p = copy.deepcopy(args[2]["payload"])
    p["selected_archives"]["citation.zip"][kind] = 123 if kind == "artifact_id" else "f"*64
    args[2] = review.freeze(*(p[key] for key in review.PIN_FIELDS), p["selected_archives"])
    args[3] = args[2]["sha256"]
    monkeypatch.setattr(review.pins, "_observation", lambda *a: pytest.fail("invalid pin reached claim parser"))
    with pytest.raises(gate.GateError, match="retained commitment"):
        capture(args)


def test_selected_failed_execution_remains_adverse(prepared, tmp_path):
    p = capture(inputs(prepared, tmp_path, failure="3.12"))["payload"]
    assert p["selected_pytest_receipts_reconciled_count"] == 2
    assert "selected_pytest_job_success_not_observed:3.12" in p["selected_receipt_review_blockers"]
    assert not p["selected_partial_receipts_reconciled"]


def test_unselected_failed_execution_remains_visible(prepared, tmp_path):
    p = capture(inputs(prepared, tmp_path, failure="3.9"))["payload"]
    row = next(row for row in p["pytest_receipts"] if row["python_version"] == "3.9")
    assert row["reported_job_success"] is False
    assert row["reported_case_count"] is None
    assert p["selected_partial_receipts_reconciled"]
    assert not p["reported_all_required_job_success"]
    assert "required_job_success_not_observed:test (3.9)" in p["original_full_ci_observation_blockers"]
    assert not p["full_ci_accepted"]


def test_metadata_only_does_not_substitute_original_archive_bytes(prepared, tmp_path):
    with pytest.raises(gate.GateError, match="selected original archive bytes unavailable"):
        capture(inputs(prepared, tmp_path, download=False))


@pytest.mark.parametrize("kind", ["missing_base", "full", "unknown", "duplicate_id"])
def test_partial_plan_requires_exact_proper_subset(ready, kind):
    p = ready[2]["payload"]
    selected = copy.deepcopy(p["selected_archives"])
    if kind == "missing_base":
        del selected["original.zip"]
    elif kind == "full":
        selected["pytest-3.9.zip"] = {"artifact_id": 4321, "archive_sha256": "f"*64}
    elif kind == "unknown":
        selected["other.zip"] = selected.pop("pytest-3.11.zip")
    else:
        selected["citation.zip"]["artifact_id"] = selected["original.zip"]["artifact_id"]
    with pytest.raises(gate.GateError):
        review.freeze(*(p[key] for key in review.PIN_FIELDS), selected)


def test_forged_complete_review_refused(ready):
    observed = capture(ready)
    forged = gate.seal(review.REPORT, dict(observed["payload"], full_original_receipt_review_completed=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True)
