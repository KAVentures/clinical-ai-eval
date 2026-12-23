"""Private bootstrap handoff exactly replays original acquisition and local Git."""
import pytest

from tools import issue160_bootstrap_handoff as handoff
from tools import issue160_bootstrap_provider_acquisition as acquisition
from tools import issue160_ci_evidence as ci
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tools import issue160_private_provider_collection as collection
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_bootstrap_provider_acquisition import ready
from tests_unit.test_issue160_provider_roster import raw


@pytest.fixture
def acquired(prepared, ready, tmp_path):
    reader, plan, pin = ready
    root = tmp_path / "acquired"
    manifest = acquisition.prepare(root, plan, pin, reader=reader, authorized=True, network_authorized=True)
    return prepared[0], root, manifest["sha256"], plan, pin


def test_handoff_matches_canonical_collector_input_contract(acquired, prepared, tmp_path):
    root = tmp_path / "handoff"
    value = handoff.prepare(root, *acquired, authorized=True)
    p = value["payload"]
    roster = gate.read_json(root / "source-roster.json")
    core = gate.read_json(root / "core-ci-plan.json")
    assert roster == prepared[3]
    assert core == prepared[7]["ci_plan"]
    assert audit.pin_roster(roster) == p["source_roster_sha256"] == prepared[4]
    assert ci.pin_plan(core) == p["core_ci_plan_sha256"]
    assert collection._scope(core, p["core_ci_plan_sha256"], roster, p["source_roster_sha256"])[0] == p["identity"]
    assert (root / "provider-export.json").read_bytes() == (acquired[1] / "provider-export.json").read_bytes()
    assert p["local_git_binding_replayed"] and p["acquisition_replayed"]
    assert p["provider_scope_blockers"] == []
    assert p["closed_requirement_count"] == 0
    assert all(not p[key] for key in handoff.FLAGS)
    assert handoff.verify(root, value["sha256"], *acquired, authorized=True) == value


def test_unclassified_scope_remains_open_in_handoff(prepared, ready, tmp_path):
    reader, plan, pin = ready
    extra = raw(199, reader.identity["base_sha"], "9"*40)
    for side in ("before", "after"):
        reader.provider_export[side]["pages"][0]["items"].append(extra)
    reader.provider_export["details"].append(extra)
    directory = tmp_path / "acquired"
    result = acquisition.prepare(directory, plan, pin, reader=reader, authorized=True, network_authorized=True)
    value, files = handoff.build(prepared[0], directory, result["sha256"], plan, pin, authorized=True)
    assert value["payload"]["unclassified_open_pr_count"] == 1
    assert "unclassified_open_pr:199" in value["payload"]["provider_scope_blockers"]
    assert not value["payload"]["source_roster_independently_approved"]


@pytest.mark.parametrize("kind", ["changed", "extra", "missing", "symlink", "wrong_pin"])
def test_handoff_custody_refused(acquired, tmp_path, kind):
    root = tmp_path / "handoff"
    value = handoff.prepare(root, *acquired, authorized=True)
    pin = value["sha256"]
    path = root / "source-roster.json"
    if kind == "changed":
        path.write_bytes(path.read_bytes()+b" ")
    elif kind == "extra":
        (root / "extra.json").write_text("{}")
    elif kind == "missing":
        path.unlink()
    elif kind == "symlink":
        outside = tmp_path / "outside.json"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
    else:
        pin = "f"*64
    with pytest.raises(gate.GateError):
        handoff.verify(root, pin, *acquired, authorized=True)


def test_handoff_cannot_write_into_original_repository_or_acquisition(acquired):
    for directory in (acquired[0] / "unsafe", acquired[1] / "unsafe"):
        with pytest.raises(gate.GateError):
            handoff.prepare(directory, *acquired, authorized=True)


def test_cli_handoff_prepare_and_verify(acquired, tmp_path, capsys):
    repository, original, ap, plan, pp = acquired
    plan_path = tmp_path / "plan.json"
    gate.write_json(plan_path, plan)
    root = tmp_path / "handoff"
    flags = ["--repository", str(repository), "--acquisition", str(original), "--acquisition-sha256", ap,
             "--plan", str(plan_path), "--plan-sha256", pp, "--directory", str(root)]
    assert handoff.main(["prepare", *flags]) == 2
    assert handoff.main(["prepare", *flags, "--confirm-private-custody"]) == 0
    pin = capsys.readouterr().out.strip()
    output = tmp_path / "replay.json"
    assert handoff.main(["verify", *flags, "--confirm-private-custody",
                         "--manifest-sha256", pin, "--output", str(output)]) == 0
    assert capsys.readouterr().out.strip() == pin
    assert gate.read_json(output)["sha256"] == pin
