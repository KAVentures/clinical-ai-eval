"""Reconcile native application/test receipts against real Git tree proofs."""
import copy

import pytest

from tools import issue160_checkout_tree_receipts as review
from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_payload_receipts as payload
from tools import issue160_private_provider_collection as collection
from tools import issue160_provider_tree_proof as proof
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_ci_pytest_matrix import append_artifact, append_steps, archive, runner_report
from tests_unit.test_issue160_private_provider_collection import FakeReader
from tests_unit.test_issue160_provider_tree_proof import export
from tests_unit.test_issue160_pytest_event_integration import raw_events
from tests_unit.test_issue160_release_pin_reconciliation import replace_archive
from tests_unit.test_issue160_ci_evidence import archive as payload_archive


def reader_with_tests(value, *, versions=tested.VERSIONS, failure=None, mutate_receipt=None):
    rows = list(value)
    rows[11], rows[12] = copy.deepcopy(rows[11]), copy.deepcopy(rows[12])
    identity = rows[1]["payload"]["identity"]
    raw_archives = {}
    for version in versions:
        job = next(row for row in rows[11]["jobs"] if row["name"] == tested.job_name(version))
        append_steps(job)
        if failure == version:
            job["conclusion"] = "failure"
            next(row for row in job["steps"] if row["name"] == tested.STEPS[0])["conclusion"] = "failure"
        if version == "3.12":
            raw = raw_events(rows, failed=failure == version)
            receipt = tested.make_receipt(rows[0], identity, version, raw)
        else:
            receipt, _ = runner_report(rows, status="failed" if failure == version else "passed", version=version)
        if mutate_receipt is not None:
            receipt = mutate_receipt(version, receipt)
        raw = archive(receipt)
        append_artifact(rows[12], identity, version, raw)
        metadata = tested._metadata(rows[12], identity, version)
        raw_archives[metadata["artifact_id"]] = raw
    reader = FakeReader(rows)
    reader.raw_archives.update(raw_archives)
    return reader


def inputs(value, tmp_path, *, download=True, versions=tested.VERSIONS, failure=None,
           mutate_receipt=None, edit=None):
    reader = reader_with_tests(value, versions=versions, failure=failure, mutate_receipt=mutate_receipt)
    if edit is not None:
        edit(reader)
    root = tmp_path / "collection"
    manifest = collection.prepare(root, *reader.inputs(), reader=reader, download=download,
                                  authorized=True, network_authorized=True)
    identity = reader.identity
    tree = export(value[0], identity["checkout_sha"])
    tree_pin = gate.digest(tree)
    report = proof.capture(tree, identity["checkout_tree_sha"], tree_pin, authorized=True)
    plan = review.freeze(manifest["sha256"], reader.pin, reader.roster_pin, tree_pin, report["sha256"])
    return root, plan, plan["sha256"], reader.plan, reader.roster, tree, report


@pytest.fixture
def ready(prepared, tmp_path):
    return inputs(prepared, tmp_path)


def capture(args):
    return review.capture(*args, authorized=True)


def test_native_application_and_all_pytest_receipts_bind_to_exact_tree(prepared, ready):
    result = capture(ready)
    p = result["payload"]
    complete_tree, paths = tested._checkout(prepared[0], p["identity"])
    assert p["checkout_complete_tree_sha256"] == complete_tree
    assert p["tracked_test_path_roster_sha256"] == gate.digest(paths)
    assert p["tracked_test_path_count"] == len(paths)
    assert p["application_receipts_reconciled_count"] == 2
    assert p["pytest_receipts_reconciled_count"] == 3
    assert p["checkout_tree_receipt_blockers"] == []
    assert p["all_selected_checkout_tree_receipts_reconciled"]
    assert p["original_collection_replayed"] and p["tree_object_hashes_reproduced"]
    assert p["native_commit_and_ancestry_binding_required_separately"]
    assert all(not p[key] for key in review.FLAGS)
    assert p["closed_requirement_count"] == 0
    assert [row["reported_case_count"] for row in p["pytest_receipts"]] == [3, 3, 6]
    assert p["pytest_receipts"][0]["report_format"] == tested.LEGACY_FORMAT
    assert p["pytest_receipts"][2]["event_kind_outcome_counts"]["subtest"]["passed"] == 4
    assert p["pytest_receipts"][2]["report_format"] == tested.events.FORMAT
    assert all(row["source_roster_matches_pinned_tree"] for row in p["application_receipts"])
    assert review.verify(result, result["sha256"], *ready, authorized=True) == result


def test_metadata_only_observations_do_not_imply_receipt_success(prepared, tmp_path):
    p = capture(inputs(prepared, tmp_path, download=False))["payload"]
    assert p["application_receipts_reconciled_count"] == p["pytest_receipts_reconciled_count"] == 0
    assert p["checkout_tree_receipt_blockers"] == [
        "application_receipt_unavailable:core", "application_receipt_unavailable:signing",
        *("pytest_receipt_unavailable:" + version for version in tested.VERSIONS)]
    assert not p["all_selected_checkout_tree_receipts_reconciled"]
    assert all(row["reported_case_count"] is None and row["tree_and_path_roster_match"] is None
               for row in p["pytest_receipts"])
    assert all(row["artifact_metadata_available"] for row in p["pytest_receipts"])


def test_absent_test_artifact_is_not_same_as_metadata_without_bytes(prepared, tmp_path):
    p = capture(inputs(prepared, tmp_path, versions=("3.9", "3.11")))["payload"]
    row = p["pytest_receipts"][2]
    assert row["python_version"] == "3.12"
    assert not row["artifact_metadata_available"] and not row["archive_available"]
    assert row["reported_case_count"] is None
    assert p["pytest_receipts_reconciled_count"] == 2
    assert p["checkout_tree_receipt_blockers"] == ["pytest_receipt_unavailable:3.12"]


def test_failed_pytest_outcome_remains_visible(prepared, tmp_path):
    p = capture(inputs(prepared, tmp_path, failure="3.12"))["payload"]
    row = p["pytest_receipts"][2]
    assert row["tree_and_path_roster_match"]
    assert not row["reported_job_success"]
    assert row["reported_outcome_counts"]["failed"] == 1
    assert row["event_kind_outcome_counts"]["call"]["failed"] == 1
    assert p["checkout_tree_receipt_blockers"] == ["pytest_job_success_not_observed:3.12"]
    assert not p["all_selected_checkout_tree_receipts_reconciled"]


@pytest.mark.parametrize("field,value", [("checkout_complete_tree_sha256", "f"*64),
                                          ("tracked_test_path_roster_sha256", "f"*64),
                                          ("python_version", "3.9")])
def test_resealed_wrong_test_receipt_association_refused(prepared, tmp_path, field, value):
    def edit(version, receipt):
        return reseal(receipt, lambda p: p.update({field: value})) if version == "3.12" else receipt
    args = inputs(prepared, tmp_path, mutate_receipt=edit)
    with pytest.raises(gate.GateError):
        capture(args)


def test_successful_pytest_step_cannot_claim_failed_outcome(prepared, tmp_path):
    def edit(version, receipt):
        if version != "3.12":
            return receipt
        return tested.make_receipt(prepared[0], prepared[1]["payload"]["identity"], version,
                                   raw_events(prepared, failed=True))
    args = inputs(prepared, tmp_path, mutate_receipt=edit)
    with pytest.raises(gate.GateError, match="successful pytest step contradicts"):
        capture(args)


def test_resealed_wrong_application_tree_refused(prepared, tmp_path):
    def edit(reader):
        def change(raw, pin):
            docs = payload.read_archive(raw, pin)
            name = "core-application.json"
            docs[name] = reseal(docs[name], lambda p: p.update(source_tree_sha256="f"*64))
            return payload_archive(docs.items())
        replace_archive(reader, "payload.zip", change)
    args = inputs(prepared, tmp_path, edit=edit)
    with pytest.raises(gate.GateError, match="application receipt complete tree differs"):
        capture(args)


@pytest.mark.parametrize("position", [2, 5, 6])
def test_wrong_tree_or_plan_commitments_refused_before_collection(ready, monkeypatch, position):
    args = list(ready)
    if position == 2:
        args[2] = "f"*64
    elif position == 5:
        args[5] = dict(args[5], truncated=True)
    else:
        args[6] = gate.seal(proof.SCHEMA, dict(args[6]["payload"], merge_authorized=True))
    monkeypatch.setattr(collection, "_inspect_files", lambda *a, **k: pytest.fail("invalid inputs reached collection"))
    with pytest.raises(gate.GateError):
        capture(args)


def test_resealed_report_does_not_replace_original_receipts(ready):
    value = capture(ready)
    forged = gate.seal(review.REPORT, dict(value["payload"], merge_authorized=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        review.verify(forged, forged["sha256"], *ready, authorized=True)


def test_cli_freeze_capture_and_verify_private_output(ready, tmp_path, capsys):
    root, plan, pin, ci_plan, roster, tree, tree_proof = ready
    originals = {}
    for name, value in (("ci-plan", ci_plan), ("roster", roster), ("tree-export", tree), ("tree-proof", tree_proof)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        originals[name] = str(path)
    frozen, report, replay = (tmp_path / name for name in ("plan.json", "report.json", "replay.json"))
    flags = ["freeze", "--output", str(frozen), "--confirm-private-custody"]
    for field in review.PIN_FIELDS:
        flags.extend(("--" + field.replace("_", "-"), plan["payload"][field]))
    assert review.main(flags) == 0
    assert capsys.readouterr().out.strip() == pin
    common = ["--collection", str(root), "--plan", str(frozen), "--plan-sha256", pin, "--confirm-private-custody"]
    for name, path in originals.items():
        common.extend(("--" + name, path))
    assert review.main(["capture", *common, "--output", str(report)]) == 0
    rp = capsys.readouterr().out.strip()
    assert review.main(["verify", *common, "--report", str(report), "--report-sha256", rp,
                        "--output", str(replay)]) == 0
    assert report.read_bytes() == replay.read_bytes()
