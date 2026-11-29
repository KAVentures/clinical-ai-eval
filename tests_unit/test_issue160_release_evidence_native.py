"""Real native receipt fixture and retained payload evidence integration.

The tests exercise the canonical native installed-acceptance receipt validator,
the original CI assessor and the combined assessor without a mocked pass.
They do not run the real installed application or contact GitHub.
"""
import hashlib

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate
from tools import issue160_release_evidence as review
from tests_unit.test_issue160_ci_evidence import (
    archive, native_receipts, receipt, receipt_members,
)
from tests_unit.test_issue160_payload_receipts import reports, RELEASES
from tests_unit.test_issue160_release_evidence import inputs


def with_native(reports, *, failed=False, release_id=None, corrupt=False):
    args = inputs(reports)
    identity = args[0]["payload"]["ci_plan"]["identity"]
    original = receipt(identity, failed=failed)
    original = gate.seal(original["schema"], dict(
        original["payload"], release_id=release_id or RELEASES["signing"]
    ))
    receipts = native_receipts(original)
    manifest = ci.make_manifest(identity, original, receipts)
    members = receipt_members(receipts)
    if corrupt:
        name, raw = members[0]
        members[0] = (name, raw + b"\n")
    raw = archive([("manifest.json", manifest), ("report.json", original)] + members)
    args[5] = raw
    args[4]["artifacts"].append({
        "id": 92, "name": ci.artifact_name(identity), "expired": False,
        "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "workflow_run": {
            "id": identity["run_id"], "repository_id": identity["repository_id"],
            "head_sha": identity["head_sha"],
        },
    })
    args[4]["total_count"] += 1
    return args


def test_native_receipts_and_payloads_jointly_replay(reports):
    args = with_native(reports)
    result = review.assess(*args)
    p = result["payload"]
    assert p["required_combined_evidence_observed"] is True
    assert p["blockers"] == []
    assert p["original_ci_report"]["payload"]["installed"]["release_id"] == RELEASES["signing"]
    assert p["original_ci_report"]["payload"]["installed"]["all_synthetic_stages_passed"] is True
    assert p["payload_consistency_report"]["payload"]["required_payload_receipts_consistent"] is True
    assert all(p[k] is False for k in review.FLAGS)
    assert review.verify(result, result["sha256"], *args) == result


def test_failed_native_stage_remains_visible_despite_payload_success(reports):
    args = with_native(reports, failed=True)
    p = review.assess(*args)["payload"]
    assert p["blockers"] == ["original_ci:installed_synthetic_stage_failure"]
    assert p["required_combined_evidence_observed"] is False
    assert p["payload_consistency_report"]["payload"]["required_payload_receipts_consistent"] is True


@pytest.mark.parametrize("release_id", [RELEASES["core"], "e" * 64])
def test_native_signing_release_mismatch_rejected(reports, release_id):
    args = with_native(reports, release_id=release_id)
    with pytest.raises(ValueError):
        review.assess(*args)


def test_provider_rehashed_native_receipt_tampering_rejected(reports):
    args = with_native(reports, corrupt=True)
    with pytest.raises(ValueError):
        review.assess(*args)


@pytest.mark.parametrize("missing", ["native", "payload"])
def test_either_archive_is_independently_required(reports, missing):
    args = with_native(reports)
    args[5 if missing == "native" else 6] = None
    p = review.assess(*args)["payload"]
    assert p["required_combined_evidence_observed"] is False
    expected = ("original_ci:installed_receipt_archive_not_supplied" if missing == "native"
                else "payload_comparison_archive_not_supplied")
    assert expected in p["blockers"]


def test_superseded_attempt_cannot_reuse_both_artifacts(reports):
    args = with_native(reports)
    old = args[0]["payload"]["ci_plan"]
    new = {**old, "identity": dict(old["identity"], run_attempt=3)}
    plan = review.freeze(new, ci.pin_plan(new), RELEASES)
    args[0], args[1] = plan, plan["sha256"]
    args[2]["run_attempt"] = 3
    for job in args[3]["jobs"]:
        job["run_attempt"] = 3
    with pytest.raises(ValueError):
        review.assess(*args)
