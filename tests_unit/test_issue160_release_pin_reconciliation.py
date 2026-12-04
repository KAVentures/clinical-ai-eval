"""Release claims are not approvals: test exact native receipts and operator pins."""
import copy
import hashlib

import pytest

from tools import issue160_citation_ci_evidence as citation
from tools import issue160_integration_gate as gate
from tools import issue160_payload_receipts as payload
from tools import issue160_private_provider_collection as collection
from tools import issue160_release_pin_reconciliation as pins
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_ci_evidence import archive
from tests_unit.test_issue160_private_provider_collection import FakeReader


def inputs(value, tmp_path, *, download=True, edit=None):
    reader = FakeReader(value)
    if edit is not None:
        edit(reader)
    root = tmp_path / "collection"
    manifest = collection.prepare(root, *reader.inputs(), reader=reader, download=download,
                                  authorized=True, network_authorized=True)
    return (root, manifest["sha256"], *reader.inputs())


def observed(args):
    return pins.observe(*args, authorized=True)


def ready_plan(value, args, observation, releases=None):
    ids = releases or {profile: value[7][profile + "_release_id"] for profile in pins.PROFILES}
    root, collection_pin, ci_plan, ci_pin, roster, roster_pin = args
    plan = pins.freeze(collection_pin, observation["sha256"], ci_pin, roster_pin, ids)
    return plan, plan["sha256"], observation, root, ci_plan, roster


@pytest.fixture
def ready(prepared, tmp_path):
    args = inputs(prepared, tmp_path)
    return args, observed(args)


def replace_archive(reader, member, transform):
    spec = next(row for row in collection._artifact_specs(reader.identity) if row[0] == member)
    metadata = spec[3](reader.ci_export["after"]["artifact_pages"][0]["response"], reader.identity)
    raw = reader.raw_archives[metadata["artifact_id"]]
    result = transform(raw, metadata["archive_sha256"])
    reader.raw_archives[metadata["artifact_id"]] = result
    for side in ("before", "after"):
        rows = reader.ci_export[side]["artifact_pages"][0]["response"]["artifacts"]
        item = next(row for row in rows if row["id"] == metadata["artifact_id"])
        item["digest"] = "sha256:" + hashlib.sha256(result).hexdigest()


def test_observation_retains_six_native_claims_but_no_approval(prepared, ready):
    args, report = ready
    p = report["payload"]
    assert p["claim_count"] == p["observed_claim_count"] == 6
    assert [row["origin"] for row in p["claims"]] == list(pins.ORIGINS)
    assert p["all_release_claims_complete_and_consistent"]
    assert p["identity_reconciliation_blockers"] == []
    assert p["original_ci_observation_blockers"] == []
    assert p["provider_scope_blockers"] == []
    assert p["profile_state_counts"] == {"consistent_complete": 2, "consistent_incomplete": 0,
                                         "conflicting": 0, "not_observed": 0}
    assert [row["single_observed_release_id"] for row in p["profiles"]] == [
        prepared[7]["core_release_id"], prepared[7]["signing_release_id"]]
    assert all(row["observed_source_commit"] == p["identity"]["checkout_sha"] for row in p["claims"])
    assert all(not row["independent_approval_established"] for row in p["claims"])
    assert all(not p[key] for key in pins.FLAGS)
    assert p["independently_supplied_operator_pins_required"]
    assert all(row["state"] == "pair_reconciled" for row in p["payload_pair_observations"])
    assert pins.verify_observation(report, report["sha256"], *args, authorized=True) == report


def test_independent_operator_pins_produce_exact_canonical_plan(prepared, ready):
    args, observed_report = ready
    reconciliation = ready_plan(prepared, args, observed_report)
    result = pins.reconcile(*reconciliation, authorized=True)
    p = result["payload"]
    assert p["canonical_citation_ci_plan_available"]
    assert p["canonical_citation_ci_plan"] == prepared[7]
    assert p["canonical_citation_ci_plan_sha256"] == prepared[8]
    assert p["canonical_citation_blockers"] == p["canonical_release_blockers"] == []
    assert p["claim_mismatches"] == []
    assert p["identity_reconciliation_blockers"] == []
    assert p["observed_release_claims_replayed"]
    assert all(not p[key] for key in pins.FLAGS)
    assert pins.verify(result, result["sha256"], *reconciliation, authorized=True) == result
    assert pins.export_plan(result, result["sha256"], *reconciliation, authorized=True) == prepared[7]


def test_wrong_independent_pin_does_not_substitute_observed_identity(prepared, ready):
    args, report = ready
    reconciliation = ready_plan(prepared, args, report, {"core": "e"*64,
                                                         "signing": prepared[7]["signing_release_id"]})
    result = pins.reconcile(*reconciliation, authorized=True)
    p = result["payload"]
    assert not p["canonical_citation_ci_plan_available"]
    assert p["canonical_citation_ci_plan"] is None
    assert p["canonical_citation_ci_plan_sha256"] is None
    assert len(p["claim_mismatches"]) == 3
    assert {row["profile"] for row in p["claim_mismatches"]} == {"core"}
    assert all(row["expected_release_id"] == "e"*64 for row in p["claim_mismatches"])
    assert all(row["observed_release_id"] == prepared[7]["core_release_id"] for row in p["claim_mismatches"])
    assert p["canonical_citation_blockers"] is None
    with pytest.raises(gate.GateError, match="exact citation CI plan unavailable"):
        pins.export_plan(result, result["sha256"], *reconciliation, authorized=True)


def test_metadata_only_collection_not_release_evidence(prepared, tmp_path):
    args = inputs(prepared, tmp_path, download=False)
    report = observed(args)
    p = report["payload"]
    assert p["observed_claim_count"] == 0
    assert p["profile_state_counts"]["not_observed"] == 2
    assert all(row["observed_release_id"] is None for row in p["claims"])
    assert not p["all_release_claims_complete_and_consistent"]
    result = pins.reconcile(*ready_plan(prepared, args, report), authorized=True)
    assert not result["payload"]["canonical_citation_ci_plan_available"]


def test_partial_payload_receipt_does_not_complete_release_claims(prepared, tmp_path):
    def edit(reader):
        def remove(raw, expected):
            documents = payload.read_archive(raw, expected)
            del documents["core-dependencies.json"]
            return archive(documents.items())
        replace_archive(reader, "payload.zip", remove)
    args = inputs(prepared, tmp_path, edit=edit)
    report = observed(args)
    p = report["payload"]
    assert p["observed_claim_count"] == 5
    assert p["profiles"][0]["state"] == "consistent_incomplete"
    assert p["profiles"][0]["missing_origins"] == ["core-dependencies.json"]
    assert p["payload_pair_observations"][0]["state"] == "receipt_missing"
    assert not p["all_release_claims_complete_and_consistent"]
    assert not pins.reconcile(*ready_plan(prepared, args, report),
                              authorized=True)["payload"]["canonical_citation_ci_plan_available"]


def test_conflicting_within_profile_claims_are_not_silently_resolved(prepared, tmp_path):
    def edit(reader):
        def change(raw, expected):
            documents = payload.read_archive(raw, expected)
            docs = documents["core-dependencies.json"]
            documents["core-dependencies.json"] = reseal(docs, lambda p: p.update(release_id="e"*64))
            return archive(documents.items())
        replace_archive(reader, "payload.zip", change)
    args = inputs(prepared, tmp_path, edit=edit)
    report = observed(args)
    p = report["payload"]
    assert p["observed_claim_count"] == 6
    assert p["profiles"][0]["state"] == "conflicting"
    assert len(p["profiles"][0]["distinct_observed_release_ids"]) == 2
    assert p["profiles"][0]["single_observed_release_id"] is None
    assert p["payload_pair_observations"][0]["state"] == "release_id_conflict"
    assert "profile_release_claims_conflicting:core" in p["identity_reconciliation_blockers"]
    result = pins.reconcile(*ready_plan(prepared, args, report), authorized=True)["payload"]
    assert not result["canonical_citation_ci_plan_available"]
    assert [row["origin"] for row in result["claim_mismatches"]] == ["core-dependencies.json"]


def test_unstable_ci_metadata_retains_claims_but_refuses_canonical_plan(prepared, tmp_path):
    def edit(reader):
        reader.ci_export["before"]["run"].update(status="in_progress", conclusion=None)
    args = inputs(prepared, tmp_path, edit=edit)
    report = observed(args)
    p = report["payload"]
    assert p["observed_claim_count"] == 6
    assert not p["projected_ci_snapshots_identical"]
    assert p["identity_reconciliation_blockers"] == ["retained_ci_snapshots_differ"]
    assert not pins.reconcile(*ready_plan(prepared, args, report),
                              authorized=True)["payload"]["canonical_citation_ci_plan_available"]


def test_failed_workflow_is_not_hidden_by_successful_release_id_match(prepared, tmp_path):
    def edit(reader):
        for side in ("before", "after"):
            reader.ci_export[side]["run"].update(status="completed", conclusion="failure")
    args = inputs(prepared, tmp_path, edit=edit)
    report = observed(args)
    assert report["payload"]["all_release_claims_complete_and_consistent"]
    assert "workflow_success_not_observed" in report["payload"]["original_ci_observation_blockers"]
    p = pins.reconcile(*ready_plan(prepared, args, report), authorized=True)["payload"]
    assert p["canonical_citation_ci_plan_available"]
    assert "workflow_success_not_observed" in p["canonical_citation_blockers"]
    assert "original_ci:workflow_success_not_observed" in p["canonical_release_blockers"]


@pytest.mark.parametrize("kind", ["source", "authority", "bad_digest"])
def test_malformed_supplied_receipt_refused_not_reclassified_missing(prepared, tmp_path, kind):
    def edit(reader):
        def change(raw, expected):
            docs = payload.read_archive(raw, expected)
            key = "core-application.json"
            if kind == "bad_digest":
                docs[key]["sha256"] = "f"*64
            else:
                update = {"source_commit": "f"*40} if kind == "source" else {"merge_authorized": True}
                docs[key] = reseal(docs[key], lambda p: p.update(update))
            return archive(docs.items())
        replace_archive(reader, "payload.zip", change)
    args = inputs(prepared, tmp_path, edit=edit)
    with pytest.raises(gate.GateError):
        observed(args)


@pytest.mark.parametrize("position", [1, 3, 5])
def test_wrong_input_pin_refused(ready, position):
    args, _ = ready
    changed = list(args)
    changed[position] = "f"*64
    with pytest.raises(gate.GateError):
        observed(changed)


def test_resealed_observation_cannot_replace_original_claims(prepared, ready):
    args, report = ready
    p = copy.deepcopy(report["payload"])
    p["claims"][0]["observed_release_id"] = "e"*64
    forged = gate.seal(pins.OBSERVATION, p)
    reconciliation = ready_plan(prepared, args, forged)
    with pytest.raises(gate.GateError, match="does not reproduce"):
        pins.reconcile(*reconciliation, authorized=True)


def test_resealed_reconciliation_cannot_authorize_release(prepared, ready):
    args, report = ready
    reconciliation = ready_plan(prepared, args, report)
    result = pins.reconcile(*reconciliation, authorized=True)
    forged = gate.seal(pins.REPORT, dict(result["payload"], merge_authorized=True))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        pins.verify(forged, forged["sha256"], *reconciliation, authorized=True)


def test_duplicate_operator_ids_refused(ready):
    args, report = ready
    with pytest.raises(gate.GateError, match="distinct independently retained"):
        pins.freeze(args[1], report["sha256"], args[3], args[5], {"core": "a"*64, "signing": "a"*64})


def test_cli_roundtrip_produces_native_assembly_input(prepared, ready, tmp_path, capsys):
    args, report = ready
    root, cp, ci_plan, cip, roster, rp = args
    core_path, roster_path = tmp_path / "core.json", tmp_path / "roster.json"
    gate.write_json(core_path, ci_plan)
    gate.write_json(roster_path, roster)
    obs, plan, rec, out = (tmp_path / name for name in ("obs.json", "plan.json", "reconciliation.json", "citation.json"))
    common = ["--confirm-private-custody"]
    assert pins.main(["observe", "--collection", str(root), "--collection-sha256", cp,
                      "--ci-plan", str(core_path), "--ci-plan-sha256", cip, "--roster", str(roster_path),
                      "--roster-sha256", rp, "--output", str(obs), *common]) == 0
    op = capsys.readouterr().out.strip()
    assert op == report["sha256"]
    assert pins.main(["freeze", "--collection-sha256", cp, "--observation-sha256", op,
                      "--ci-plan-sha256", cip, "--roster-sha256", rp,
                      "--core-release-id", prepared[7]["core_release_id"],
                      "--signing-release-id", prepared[7]["signing_release_id"],
                      "--output", str(plan), *common]) == 0
    pp = capsys.readouterr().out.strip()
    flags = ["--collection", str(root), "--ci-plan", str(core_path), "--roster", str(roster_path),
             "--observation", str(obs), "--plan", str(plan), "--plan-sha256", pp, *common]
    assert pins.main(["reconcile", *flags, "--output", str(rec)]) == 0
    qp = capsys.readouterr().out.strip()
    assert pins.main(["export-plan", *flags, "--report", str(rec), "--report-sha256", qp,
                      "--output", str(out)]) == 0
    assert capsys.readouterr().out.strip() == citation.pin_plan(prepared[7])
    assert gate.read_json(out) == prepared[7]
