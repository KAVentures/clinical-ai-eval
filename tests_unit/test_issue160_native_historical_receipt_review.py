"""Historical CI archive identity and native source association regression."""
import copy
import hashlib
import json

import pytest

from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_native_historical_receipt_review as review
from tools import issue160_private_provider_collection as collection
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_checkout_tree_receipts import reader_with_tests


def inputs(value, tmp_path, *, download=True, failure=None):
    reader = reader_with_tests(value, failure=failure)
    roster = dict(reader.roster, candidate_commit=reader.identity["checkout_sha"])
    rp = audit.pin_roster(roster)
    observed = audit.capture(value[0], roster, rp)
    archive_pins = {}
    for member, _, _, getter in collection._artifact_specs(reader.identity):
        meta = getter(reader.ci_export["after"]["artifact_pages"][0]["response"], reader.identity)
        archive_pins[member] = hashlib.sha256(reader.raw_archives[meta["artifact_id"]]).hexdigest()
    directory = tmp_path / "collection"
    manifest = collection.prepare(directory, reader.plan, reader.pin, roster, rp,
                                  reader=reader, download=download, authorized=True, network_authorized=True)
    plan = review.freeze(manifest["sha256"], reader.pin, rp, observed["sha256"], archive_pins)
    return value[0], directory, plan, plan["sha256"], reader.plan, roster


@pytest.fixture
def ready(prepared, tmp_path):
    return inputs(prepared, tmp_path)


def capture(args):
    return review.capture(*args, authorized=True)


def test_native_original_receipts_and_archive_pins_reproduce(ready, prepared):
    result = capture(ready)
    p = result["payload"]
    assert p["original_archive_count"] == 6 and p["all_independent_archive_pins_matched"]
    assert p["original_collection_replayed"]
    assert p["observed_release_claim_count"] == 6
    assert p["release_profile_state_counts"]["consistent_complete"] == 2
    assert p["all_release_claims_complete_and_consistent"]
    assert p["application_receipts_reconciled_count"] == 2 and p["pytest_receipts_reconciled_count"] == 3
    assert p["receipt_review_blockers"] == [] and p["all_selected_native_receipts_reconciled"]
    assert p["reported_all_required_job_success"]
    assert p["independent_release_approval_required_separately"]
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert all(prepared[7][profile + "_release_id"] not in json.dumps(p) for profile in ("core", "signing"))
    assert review.verify(result, result["sha256"], *ready, authorized=True) == result


def test_wrong_independent_archive_pin_refuses_before_claim_interpretation(ready, monkeypatch):
    args = list(ready)
    p = args[2]["payload"]
    archive_pins = dict(p["independent_archive_sha256"], **{"citation.zip": "f"*64})
    args[2] = review.freeze(*(p[key] for key in review.PIN_FIELDS), archive_pins)
    args[3] = args[2]["sha256"]
    monkeypatch.setattr(review.pins, "_observation", lambda *a: pytest.fail("invalid byte pin reached claim parser"))
    with pytest.raises(gate.GateError, match="independent historical byte pin"):
        capture(args)


def test_metadata_only_does_not_substitute_original_archive_bytes(prepared, tmp_path):
    args = inputs(prepared, tmp_path, download=False)
    with pytest.raises(gate.GateError, match="original archive unavailable"):
        capture(args)


def test_exact_receipt_with_failed_pytest_outcome_remains_adverse(prepared, tmp_path):
    args = inputs(prepared, tmp_path, failure="3.12")
    p = capture(args)["payload"]
    assert p["all_independent_archive_pins_matched"]
    assert p["pytest_receipts_reconciled_count"] == 3
    assert "pytest_job_success_not_observed:3.12" in p["receipt_review_blockers"]
    assert not p["all_selected_native_receipts_reconciled"]
    assert not p["reported_all_required_job_success"]


@pytest.mark.parametrize("index", [1, 2, 3])
def test_wrong_independent_native_scope_pin_refused(ready, index):
    args = list(ready)
    p = args[2]["payload"]
    values = [p[key] for key in review.PIN_FIELDS]
    values[index] = "f"*64
    args[2] = review.freeze(*values, p["independent_archive_sha256"])
    args[3] = args[2]["sha256"]
    with pytest.raises(gate.GateError):
        capture(args)


def test_exact_archive_roster_required(ready):
    p = ready[2]["payload"]
    archive_pins = dict(p["independent_archive_sha256"])
    archive_pins.pop("original.zip")
    with pytest.raises(gate.GateError):
        review.freeze(*(p[key] for key in review.PIN_FIELDS), archive_pins)


def test_resealed_report_does_not_approve_release(ready):
    result = capture(ready)
    p = copy.deepcopy(result["payload"])
    p["release_ids_independently_approved"] = True
    forged = gate.seal(review.REPORT, p)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True)
