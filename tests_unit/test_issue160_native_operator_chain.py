"""Exercise the actual Stage A operator chain through canonical native assembly.

All network reads are synthetic fixture bytes. Git objects, wheel archives,
canonical native validators, private directory custody and replay are real.
No test claims historical provider authenticity or clinical qualification.
"""
import pytest

from tools import issue160_bootstrap_handoff as handoff
from tools import issue160_bootstrap_provider_acquisition as acquisition
from tools import issue160_cross_pr_test_assurance as assurance
from tools import issue160_integration_gate as gate
from tools import issue160_native_collection_assembly as assembly
from tools import issue160_native_wheelhouse_review as wheelhouse
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_provider_collection as collection
from tools import issue160_release_pin_reconciliation as pins
from tests_unit.test_issue160_candidate_bootstrap import inputs as bootstrap_inputs
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_wheelhouse_review import approved_profiles, rebind_prepared
from tests_unit.test_issue160_private_provider_collection import FakeReader


def create_chain(value, tmp_path, *, edit_initial=None, edit_collection=None, download=True,
                 independent_ids=None, prepare_assembly=True):
    """Use only the exact independently pinned inputs of the native APIs."""
    repository = value[0]
    boot, boot_pin, _, _ = bootstrap_inputs(value)
    first = FakeReader(value)
    if edit_initial is not None:
        edit_initial(first)
    initial = tmp_path / "initial-acquisition"
    first_result = acquisition.prepare(initial, boot, boot_pin, reader=first,
                                       authorized=True, network_authorized=True)
    handoff_root = tmp_path / "handoff"
    hp = handoff.prepare(handoff_root, repository, initial, first_result["sha256"],
                         boot, boot_pin, authorized=True)
    h = hp["payload"]
    roster = gate.read_json(handoff_root / "source-roster.json")
    core = gate.read_json(handoff_root / "core-ci-plan.json")
    core_pin, roster_pin = h["core_ci_plan_sha256"], h["source_roster_sha256"]
    second = FakeReader(value)
    if edit_collection is not None:
        edit_collection(second)
    native_collection = tmp_path / "native-collection"
    cp = collection.prepare(native_collection, core, core_pin, roster, roster_pin,
                            reader=second, download=download, authorized=True, network_authorized=True)
    original = (native_collection, cp["sha256"], core, core_pin, roster, roster_pin)
    observation = pins.observe(*original, authorized=True)
    ids = independent_ids or {p: value[7][p + "_release_id"] for p in pins.PROFILES}
    plan = pins.freeze(cp["sha256"], observation["sha256"], core_pin, roster_pin, ids)
    reconciliation = (plan, plan["sha256"], observation, native_collection, core, roster)
    result = pins.reconcile(*reconciliation, authorized=True)
    state = {"bootstrap_plan": boot, "initial_acquisition": first_result, "handoff": hp,
             "collection": cp, "release_observation": observation, "release_reconciliation": result,
             "repository": repository, "handoff_directory": handoff_root,
             "collection_directory": native_collection, "reconciliation_inputs": reconciliation}
    if not prepare_assembly:
        return state
    citation_plan = pins.export_plan(result, result["sha256"], *reconciliation, authorized=True)
    citation_pin = result["payload"]["canonical_citation_ci_plan_sha256"]
    out = tmp_path / "native-assembly"
    args = (repository, native_collection, cp["sha256"], core, core_pin, roster, roster_pin,
            citation_plan, citation_pin, value[5], value[6], value[9])
    assembled = assembly.prepare(out, *args, authorized=True)
    state.update(assembly=assembled, assembly_directory=out, assembly_inputs=args)
    return state


def test_complete_workflow_from_frozen_identity_to_original_native_package(prepared, tmp_path):
    state = create_chain(prepared, tmp_path)
    manifests = [state[key]["payload"] for key in ("initial_acquisition", "handoff", "collection",
                                                   "release_observation", "release_reconciliation", "assembly")]
    identity = prepared[1]["payload"]["identity"]
    assert all(p["identity"] == identity for p in manifests)
    assert manifests[1]["source_roster_sha256"] == manifests[2]["source_roster_sha256"] == prepared[4]
    assert manifests[1]["core_ci_plan_sha256"] == manifests[2]["ci_plan_sha256"] == manifests[3]["core_ci_plan_sha256"]
    assert manifests[3]["all_release_claims_complete_and_consistent"]
    assert manifests[4]["canonical_citation_ci_plan_sha256"] == prepared[8]
    p = manifests[-1]
    assert p["native_observation_complete"]
    assert p["native_observation_blockers"] == []
    assert p["provider_scope_blockers"] == []
    assert not p["all_declared_environment_receipts_reconciled"]
    assert p["supplied_native_archives"] == sorted(bundle.ARCHIVES)
    assert p["supplied_test_versions"] == []
    assert p["closed_requirement_count"] == 0
    root = state["assembly_directory"]
    raw = (root / "native-package.zip").read_bytes()
    assert bundle._sha(raw) == p["package_sha256"]
    replay = bundle.replay(prepared[0], raw, p["package_manifest_sha256"],
                           authorized=True, expected_package_sha256=p["package_sha256"])
    assert replay["payload"]["native_assessment_recomputed"]
    assert replay["payload"]["retained_observation_reproduced"]
    assert replay["payload"]["ci_export_provenance_replayed"]
    observed, matrix, archives = assurance._read_side(root / "supplemental")
    assert matrix["sha256"] == p["matrix_sha256"] and observed["sha256"] == p["supplemental_observation_sha256"]
    assert archives == {}
    assert assembly.verify(root, state["assembly"]["sha256"], *state["assembly_inputs"],
                           authorized=True) == state["assembly"]
    assert git(prepared[0], "status", "--porcelain") == ""


def test_metadata_only_collection_stops_before_plan_export(prepared, tmp_path):
    state = create_chain(prepared, tmp_path, download=False, prepare_assembly=False)
    assert state["handoff"]["payload"]["local_git_binding_replayed"]
    assert state["release_observation"]["payload"]["observed_claim_count"] == 0
    rec = state["release_reconciliation"]
    assert not rec["payload"]["canonical_citation_ci_plan_available"]
    assert not (tmp_path / "native-assembly").exists()
    with pytest.raises(gate.GateError, match="exact citation CI plan unavailable"):
        pins.export_plan(rec, rec["sha256"], *state["reconciliation_inputs"], authorized=True)


def test_wrong_release_pin_stops_before_native_assembly(prepared, tmp_path):
    state = create_chain(prepared, tmp_path, independent_ids={
        "core": "e"*64, "signing": prepared[7]["signing_release_id"]}, prepare_assembly=False)
    assert state["release_observation"]["payload"]["all_release_claims_complete_and_consistent"]
    p = state["release_reconciliation"]["payload"]
    assert not p["canonical_citation_ci_plan_available"]
    assert len(p["claim_mismatches"]) == 3
    assert not (tmp_path / "native-assembly").exists()


def test_unstable_later_ci_snapshots_do_not_replace_frozen_initial_identity(prepared, tmp_path):
    def edit(reader):
        reader.ci_export["before"]["run"].update(status="in_progress", conclusion=None)
    state = create_chain(prepared, tmp_path, edit_collection=edit, prepare_assembly=False)
    assert state["initial_acquisition"]["payload"]["projected_ci_snapshots_identical"]
    assert not state["collection"]["payload"]["projected_ci_snapshots_identical"]
    p = state["release_reconciliation"]["payload"]
    assert not p["canonical_citation_ci_plan_available"]
    assert p["identity_reconciliation_blockers"] == ["retained_ci_snapshots_differ"]


def test_provider_drift_after_initial_handoff_remains_blocker_in_native_assembly(prepared, tmp_path):
    def edit(reader):
        def modify(endpoint, data):
            if "/pulls?" in endpoint:
                next(row for row in data if row["number"] == 1)["head"]["sha"] = "9"*40
            elif endpoint.endswith("/pulls/1"):
                data["head"]["sha"] = "9"*40
            return data
        reader.modify = modify
    state = create_chain(prepared, tmp_path, edit_collection=edit)
    assert state["handoff"]["payload"]["provider_scope_blockers"] == []
    assert state["collection"]["payload"]["provider_scope_blockers"]
    assert state["assembly"]["payload"]["provider_scope_blockers"] == state["collection"]["payload"]["provider_scope_blockers"]
    assert state["assembly"]["payload"]["native_observation_complete"]
    # Independent provider blockers do not mutate the frozen source roster.
    assert state["handoff"]["payload"]["source_roster_sha256"] == state["assembly"]["payload"]["source_roster_sha256"]


def test_actual_approved_wheelhouse_review_after_complete_native_assembly(prepared, tmp_path):
    profiles, ids = approved_profiles(prepared, tmp_path)
    exact = rebind_prepared(prepared, ids)
    state = create_chain(exact, tmp_path, independent_ids=ids)
    p = state["assembly"]["payload"]
    raw = (state["assembly_directory"] / "native-package.zip").read_bytes()
    plan = wheelhouse.freeze(p["package_manifest_sha256"], p["package_sha256"], ids)
    result = wheelhouse.capture(prepared[0], profiles, plan, plan["sha256"], raw, authorized=True)
    assert result["payload"]["all_selected_source_wheel_observations_exact"]
    assert result["payload"]["native_observation_blockers"] == []
    assert result["payload"]["exact_historical_comparison_count"] == 4
    assert result["payload"]["installed_runtime_replay_required_separately"]
    assert all(not result["payload"][key] for key in wheelhouse.FLAGS)
