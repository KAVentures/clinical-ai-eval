"""Initial bootstrap acquisition is independent of an already-built source roster."""
import copy

import pytest

from tools import issue160_bootstrap_provider_acquisition as acquisition
from tools import issue160_candidate_bootstrap as bootstrap
from tools import issue160_integration_gate as gate
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_provider_collection as collection
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_candidate_bootstrap import inputs
from tests_unit.test_issue160_private_provider_collection import FakeReader


@pytest.fixture
def ready(prepared):
    plan, pin, _, _ = inputs(prepared)
    return FakeReader(prepared), plan, pin


def test_acquisition_without_existing_roster_and_no_archives(ready):
    reader, plan, pin = ready
    value, files = acquisition.collect(reader, plan, pin, authorized=True)
    p = value["payload"]
    assert p["proposal_available"] and p["proposal_blockers"] == []
    assert p["projected_ci_snapshots_identical"] and p["current_required_job_success_observed"]
    assert all(not row["endpoint"].endswith("/zip") for row in p["requests"])
    assert [row["endpoint"] for row in p["requests"]] == reader.calls
    assert all(name.endswith(".json") for name in files)
    exported = bundle._json(files["provider-export.json"])
    observed = bundle._json(files["bootstrap-observation.json"])
    assert bootstrap.verify(observed, p["bootstrap_observation_sha256"], plan, pin, exported,
                            p["provider_export_sha256"], authorized=True) == observed
    assert all(not p[key] for key in acquisition.FLAGS)


def test_exact_initial_acquisition_replay_and_local_binding(ready, prepared, tmp_path, monkeypatch):
    reader, plan, pin = ready
    root = tmp_path / "acquired"
    value = acquisition.prepare(root, plan, pin, reader=reader, authorized=True, network_authorized=True)
    monkeypatch.setattr(collection, "GhReader", lambda *a: pytest.fail("offline replay accessed network"))
    assert acquisition.inspect(root, value["sha256"], plan, pin, authorized=True) == value
    binding = acquisition.bind(prepared[0], root, value["sha256"], plan, pin, authorized=True)
    assert binding["payload"]["source_audit_replayed"]
    assert binding["payload"]["source_roster"] == prepared[3]
    assert binding["payload"]["core_ci_plan"] == prepared[7]["ci_plan"]


def test_disagreement_is_retained_and_binding_refuses(ready, prepared, tmp_path):
    reader, plan, pin = ready
    def moved(endpoint, data):
        if "/pulls?" in endpoint:
            next(row for row in data if row["number"] == 1)["head"]["sha"] = "9"*40
        elif endpoint.endswith("/pulls/1"):
            data["head"]["sha"] = "9"*40
        return data
    reader.modify = moved
    root = tmp_path / "acquired"
    result = acquisition.prepare(root, plan, pin, reader=reader, authorized=True, network_authorized=True)
    assert not result["payload"]["proposal_available"]
    assert "dependency:1:frozen_boundary_differs:head_sha" in result["payload"]["proposal_blockers"]
    assert acquisition.inspect(root, result["sha256"], plan, pin, authorized=True) == result
    with pytest.raises(gate.GateError, match="exact native proposal unavailable"):
        acquisition.bind(prepared[0], root, result["sha256"], plan, pin, authorized=True)


def test_in_progress_attempt_is_not_completion(ready):
    reader, plan, pin = ready
    reader.ci_export["before"]["run"].update(status="in_progress", conclusion=None)
    value, _ = acquisition.collect(reader, plan, pin, authorized=True)
    assert not value["payload"]["projected_ci_snapshots_identical"]
    assert value["payload"]["proposal_available"]
    assert not value["payload"]["full_repository_ci_independently_reproduced"]


@pytest.mark.parametrize("kind", ["wrong_pin", "network", "custody", "output_exists"])
def test_preflight_refusal_before_any_request(ready, tmp_path, kind):
    reader, plan, pin = ready
    root = tmp_path / "acquired"
    network = private = True
    if kind == "wrong_pin":
        pin = "f"*64
    elif kind == "network":
        network = False
    elif kind == "custody":
        private = False
    else:
        root.mkdir()
    with pytest.raises(gate.GateError):
        acquisition.prepare(root, plan, pin, reader=reader, authorized=private, network_authorized=network)
    assert reader.calls == []


@pytest.mark.parametrize("kind", ["extra_file", "altered_response", "forged_request", "forged_authority"])
def test_retained_custody_and_request_order_refusal(ready, tmp_path, kind):
    reader, plan, pin = ready
    root = tmp_path / "acquired"
    value = acquisition.prepare(root, plan, pin, reader=reader, authorized=True, network_authorized=True)
    vp = value["sha256"]
    if kind == "extra_file":
        (root / "unexpected.json").write_text("{}")
    elif kind == "altered_response":
        path = root / "provider-export.json"
        path.write_bytes(path.read_bytes() + b" ")
    else:
        p = copy.deepcopy(value["payload"])
        if kind == "forged_request":
            p["requests"][0]["endpoint"] += "?page=2"
        else:
            p["scope_independently_approved"] = True
        bad = gate.seal(acquisition.SCHEMA, p)
        (root / acquisition.MANIFEST).write_bytes(collection._canonical(bad))
        vp = bad["sha256"]
    with pytest.raises(gate.GateError):
        acquisition.inspect(root, vp, plan, pin, authorized=True)


@pytest.mark.parametrize("endpoint", ["repos/KAVentures/clinical-ai-eval/actions/secrets",
                                      "repos/KAVentures/clinical-ai-eval/pulls/1/../../secrets",
                                      "repos/KAVentures/clinical-ai-eval/pulls?per_page=100",
                                      "https://api.github.com/repos/KAVentures/clinical-ai-eval",
                                      "repos/other/repo/pulls/1"])
def test_fixed_read_only_endpoint_allowlist(endpoint):
    with pytest.raises(gate.GateError):
        collection._allowed_endpoint(endpoint)
