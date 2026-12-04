"""Installed interface contracts for the detached research operator lane."""
import argparse
import importlib
from pathlib import Path

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_workflow_capabilities as inventory
from caeval import citation_retained_detached_workflow_capabilities_cli as cli
from caeval import citation_retained_study_bundle_cli as native
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import reseal

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def result():
    return inventory.inspect()


def test_installed_interfaces_are_reproducible_without_research_data(result, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("research data accessed during software inventory")
    monkeypatch.setattr(native, "_read_export", forbidden)
    monkeypatch.setattr(native, "_pre_inputs", forbidden)
    monkeypatch.setattr(native, "_reference_inputs", forbidden)
    assert inventory.inspect() == result
    assert inventory.verify(result, result["sha256"]) == result
    p = result["payload"]
    assert p["installed_interface_contracts_checked"]
    assert not p["tests_executed_by_inventory"]
    assert not p["merged_main_verified_by_inventory"]
    assert not p["clinical_validation"]
    assert not p["hospital_deployment_verified"]
    assert p["classification"] == "software_interface_inventory_only"


def test_inventory_counts_reconcile_with_exact_declared_roster(result):
    p = result["payload"]
    entries = p["capabilities"]
    assert p["capability_count"] == len(entries) == len(inventory.ENTRIES)
    assert p["cli_subcommand_count"] == sum(len(r["commands"]) for r in entries)
    assert p["api_callable_count"] == sum(len(a["callables"]) for r in entries for a in r["api_entry_points"])
    assert p["regression_target_count"] == len({path for r in entries for path in r["regression_target_paths"]})
    seen = set()
    for r in entries:
        assert r["capability_id"] not in seen
        assert set(r["dependency_capability_ids"]) <= seen
        seen.add(r["capability_id"])
        assert r["installed_parser_and_callable_contract_checked"]
        assert not r["tests_executed_by_inventory"]
        assert not r["merged_main_verified_by_inventory"]
        assert not r["clinical_validation"]
        assert r["known_limitation"]


@pytest.mark.parametrize("entry", inventory.ENTRIES, ids=lambda r: r["id"])
def test_declared_docs_and_regression_targets_exist_in_source_checkout(entry):
    for path in (*entry["documentation"], *entry["regression_targets"]):
        assert (ROOT / path).is_file(), path


@pytest.mark.parametrize("entry", inventory.ENTRIES, ids=lambda r: r["id"])
def test_actual_cli_contract_matches_inventory_and_help_without_running_command(entry, capsys):
    module = importlib.import_module(entry["cli_module"])
    parser = module.parser()
    rows = inventory._parser_contract(parser, entry["commands"])
    assert [r["command"] for r in rows] == list(entry["commands"])
    for row in rows:
        with pytest.raises(SystemExit) as exc:
            module.main([row["command"], "--help"])
        assert exc.value.code == 0
        printed = capsys.readouterr()
        assert row["private_output_option"] in printed.out
        assert not printed.err
        required = {opt for arg in row["arguments"] if arg["required"] for opt in arg["options"]}
        assert row["private_output_option"] in required
        assert len(required) == row["required_option_count"]
        assert row["argument_count"] == len(row["arguments"])


def test_interface_metadata_preserves_pinned_source_replay_header_option(result):
    rows = {r["capability_id"]: r for r in result["payload"]["capabilities"]}
    commands = {r["command"]: r for r in rows["native_intake"]["commands"]}
    args = {a["destination"]: a for a in commands["replay-source"]["arguments"]}
    assert args["retained_intake_index"]["options"] == ["--retained-intake-index"]
    assert not args["retained_intake_index"]["required"]
    assert args["intake_index_pin"]["required"]
    assert args["snapshot_dir"]["kind"] == "append"
    assert args["snapshot_dir"]["required"]
    assert args["native_change"]["nargs"] == 2


def test_continuity_selection_policy_is_explicit_in_contract(result):
    row = next(r for r in result["payload"]["capabilities"] if r["capability_id"] == "dossier_continuity")
    for command in row["commands"]:
        arg = next(a for a in command["arguments"] if a["destination"] == "selection_mode")
        assert arg["choices"] == ["preserve", "disclose_changes"]
        assert arg["default"] == "preserve"


def parser_with_command(name="inspect", required=True, out_required=True):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=required)
    command = sub.add_parser(name)
    command.add_argument("--out", required=out_required)
    return p, command


def test_missing_declared_command_is_not_silently_removed():
    p, _ = parser_with_command()
    with pytest.raises(ValueError, match="subcommand roster"):
        inventory._parser_contract(p, ("inspect", "verify"))


def test_unlisted_command_is_not_silently_ignored():
    p, _ = parser_with_command("unlisted")
    with pytest.raises(ValueError, match="subcommand roster"):
        inventory._parser_contract(p, ("inspect",))


def test_command_must_be_explicitly_required():
    p, _ = parser_with_command(required=False)
    with pytest.raises(ValueError, match="selection must be required"):
        inventory._parser_contract(p, ("inspect",))


def test_private_output_is_required_not_implicit_stdout():
    p, _ = parser_with_command(out_required=False)
    with pytest.raises(ValueError, match="private output"):
        inventory._parser_contract(p, ("inspect",))


def test_ambiguous_two_output_modes_are_refused():
    p, command = parser_with_command()
    command.add_argument("--out-dir", required=True)
    with pytest.raises(ValueError, match="private output"):
        inventory._parser_contract(p, ("inspect",))


def test_undeclared_positional_argument_is_refused():
    p, command = parser_with_command()
    command.add_argument("unlisted")
    with pytest.raises(ValueError, match="positional"):
        inventory._parser_contract(p, ("inspect",))


def test_unknown_converter_is_refused():
    p, command = parser_with_command()
    command.add_argument("--custom", type=lambda x: x)
    with pytest.raises(ValueError, match="converter"):
        inventory._parser_contract(p, ("inspect",))


def test_missing_module_refuses_entire_inventory(monkeypatch):
    original = importlib.import_module
    def load(name):
        if name == inventory.ENTRIES[-1]["cli_module"]:
            raise ImportError("unavailable")
        return original(name)
    monkeypatch.setattr(importlib, "import_module", load)
    with pytest.raises(ImportError):
        inventory.inspect()


def test_dependency_order_is_not_inferred_from_untrusted_files(monkeypatch):
    monkeypatch.setattr(inventory, "ENTRIES", tuple(reversed(inventory.ENTRIES)))
    with pytest.raises(ValueError, match="dependency order"):
        inventory.inspect()


@pytest.mark.parametrize("flag", [
    "tests_executed_by_inventory", "merged_main_verified_by_inventory",
    "hospital_deployment_verified", "clinical_validation", "decision_grade", "deployment_authorized",
])
def test_inventory_resealed_authority_claim_refuses_before_import(result, monkeypatch, flag):
    bad = reseal(result, lambda p: p.update({flag: True}))
    monkeypatch.setattr(importlib, "import_module", lambda *a: pytest.fail("unexpected import"))
    with pytest.raises(ValueError, match="unestablished authority"):
        inventory.verify(bad, bad["sha256"])


def test_resealed_inventory_cannot_omit_a_command_or_acceptance_target(result):
    for mutate in (
        lambda p: p["capabilities"][0]["commands"].pop(),
        lambda p: p["capabilities"][-1]["regression_target_paths"].clear(),
        lambda p: p.update(api_callable_count=999),
    ):
        bad = reseal(result, mutate)
        with pytest.raises(ValueError, match="does not reproduce"):
            inventory.verify(bad, bad["sha256"])


def test_private_cli_replays_interface_inventory(tmp_path, result, capsys):
    tmp_path.chmod(0o700)
    out = tmp_path / "inventory.json"
    assert cli.main(["inspect", "--out", str(out)]) == 0
    assert private.read_private_file(out) == result
    verified = tmp_path / "verified.json"
    assert cli.main(["verify", "--receipt", str(out), "--receipt-pin", result["sha256"],
                     "--out", str(verified)]) == 0
    assert private.read_private_file(verified) == result
    assert str(tmp_path) not in capsys.readouterr().out


def test_cli_failed_interface_import_does_not_publish_success(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    out = tmp_path / "refused.json"
    def unavailable(*a):
        raise ImportError("unavailable")
    monkeypatch.setattr(importlib, "import_module", unavailable)
    assert cli.main(["inspect", "--out", str(out)]) == 2
    assert not out.exists()


def test_cli_existing_destination_refused_before_import(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    out = tmp_path / "occupied.json"
    out.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(importlib, "import_module", lambda *a: pytest.fail("unexpected import"))
    assert cli.main(["inspect", "--out", str(out)]) == 2
    assert out.read_text(encoding="utf-8") == "unchanged"
