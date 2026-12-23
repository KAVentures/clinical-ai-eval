"""Private directory contract for the integrated research dossier.

These tests use the same matched native fixtures as the in-memory
acceptance suite, with real canonical files and independent pins.
They exercise early rejection rather than only success-path equality.
"""
import json
import os
from pathlib import Path

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_cli as cli
from caeval import citation_retained_detached_workflow_plan as plan
from caeval import citation_retained_study_bundle_cli as native_cli
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import (
    native_history, fixture, build, reseal, spec_of,
)


def put(root, name, value):
    path = root / name
    private.write_private_file(path, value)
    return path


def input_dir(root, inputs):
    directory = root / "inputs"
    directory.mkdir(mode=0o700)
    for role, value in inputs.items():
        put(directory, role + ".json", value)
    return directory


def common_args(plan_file, value):
    return ["--plan", str(plan_file), "--plan-pin", value["sha256"]]


@pytest.fixture
def prepared(tmp_path, native_history):
    tmp_path.chmod(0o700)
    value, inputs = fixture(native_history, selected=False, exact=False)
    plan_file = put(tmp_path, "plan.json", value)
    source = input_dir(tmp_path, inputs)
    return value, inputs, plan_file, source


def publish(root, prepared, name="dossier"):
    value, inputs, plan_file, source = prepared
    index, files = build(value, inputs)
    target = root / name
    private.publish_indexed_directory(target, files, index, workflow.LIMIT)
    return target, index, files


def command_build(prepared, destination):
    value, _, plan_file, source = prepared
    return ["build", *common_args(plan_file, value),
            "--input-dir", str(source), "--out-dir", str(destination)]


def command_verify(prepared, directory, pin, out):
    value, _, plan_file, _ = prepared
    return ["verify", *common_args(plan_file, value), "--dossier-dir", str(directory),
            "--index-pin", pin, "--out", str(out)]


def test_freeze_plan_from_private_spec(prepared, tmp_path):
    value, _, _, _ = prepared
    spec = put(tmp_path, "spec.json", spec_of(value))
    out = tmp_path / "frozen.json"
    assert cli.main(["freeze-plan", "--spec", str(spec), "--out", str(out)]) == 0
    assert private.read_private_file(out) == value


def test_build_and_verify_cli_match_in_memory_pipeline(prepared, tmp_path, monkeypatch, capsys):
    value, inputs, _, _ = prepared
    monkeypatch.setattr(native_cli, "_read_export", lambda *a, **kw: pytest.fail("native transport read"))
    monkeypatch.setattr(native_cli, "_pre_inputs", lambda *a: pytest.fail("raw study read"))
    monkeypatch.setattr(native_cli, "_reference_inputs", lambda *a: pytest.fail("raw reference read"))
    expected_index, expected_files = build(value, inputs)
    directory = tmp_path / "dossier"
    assert cli.main(command_build(prepared, directory)) == 0
    assert set(p.name for p in directory.iterdir()) == {"index.json", *(r + ".json" for r in expected_files)}
    assert private.read_private_file(directory / "index.json") == expected_index
    for role, item in expected_files.items():
        assert private.read_private_file(directory / (role + ".json")) == item
    out = tmp_path / "verified.json"
    assert cli.main(command_verify(prepared, directory, expected_index["sha256"], out)) == 0
    assert private.read_private_file(out) == workflow.verify(
        expected_index, expected_index["sha256"], value, value["sha256"], expected_files)
    printed = capsys.readouterr()
    assert str(tmp_path) not in printed.out + printed.err
    assert "Synthetic" not in printed.out + printed.err


def test_wrong_plan_pin_refuses_before_input_directory_open(prepared, tmp_path, monkeypatch):
    value, _, plan_file, source = prepared
    monkeypatch.setattr(private, "read_directory", lambda *a, **kw: pytest.fail("input directory opened"))
    out = tmp_path / "refused"
    assert cli.main(["build", "--plan", str(plan_file), "--plan-pin", d("wrong"),
                     "--input-dir", str(source), "--out-dir", str(out)]) == 2
    assert not out.exists()


def test_existing_destination_refused_before_any_private_input_read(prepared, tmp_path, monkeypatch):
    out = tmp_path / "occupied"
    out.mkdir(mode=0o700)
    marker = out / "marker"
    marker.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("input read"))
    assert cli.main(command_build(prepared, out)) == 2
    assert marker.read_text(encoding="utf-8") == "unchanged"


def test_invalid_input_pin_syntax_refused_before_reading_plan(prepared, tmp_path, monkeypatch):
    value, _, plan_file, source = prepared
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("input read"))
    assert cli.main(["build", "--plan", str(plan_file), "--plan-pin", "bad",
                     "--input-dir", str(source), "--out-dir", str(tmp_path / "refused")]) == 2


def test_missing_input_file_refused_without_output(prepared, tmp_path):
    _, _, _, source = prepared
    (source / "snapshot_02.json").unlink()
    out = tmp_path / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert not out.exists()


def test_unexpected_input_file_refused_without_output(prepared, tmp_path):
    _, _, _, source = prepared
    put(source, "unselected.json", {"unused": True})
    out = tmp_path / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert not out.exists()


def test_substituted_sensitivity_file_is_refused(prepared, tmp_path):
    _, inputs, _, source = prepared
    path = source / "sensitivity_02.json"
    path.unlink()
    put(source, "sensitivity_02.json", inputs["sensitivity_01"])
    out = tmp_path / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert not out.exists()


def test_bad_history_pin_prevents_later_member_processing(prepared, tmp_path, monkeypatch):
    _, inputs, _, source = prepared
    path = source / "history.json"
    path.unlink()
    put(source, "history.json", reseal(inputs["history"], lambda p: p.update(clinical_validation=True)))
    seen = []
    original = plan.Preflight.add
    def track(self, role, value):
        seen.append(role)
        return original(self, role, value)
    monkeypatch.setattr(plan.Preflight, "add", track)
    out = tmp_path / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert seen == ["history"]
    assert not out.exists()


def test_bad_snapshot_commitment_prevents_later_sensitivity_processing(prepared, tmp_path, monkeypatch):
    _, inputs, _, source = prepared
    path = source / "snapshot_02.json"
    path.unlink()
    put(source, "snapshot_02.json", inputs["snapshot_01"])
    seen = []
    original = plan.Preflight.add
    def track(self, role, value):
        seen.append(role)
        return original(self, role, value)
    monkeypatch.setattr(plan.Preflight, "add", track)
    out = tmp_path / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert seen == ["history", "snapshot_01", "snapshot_02"]
    assert not out.exists()


def test_wrong_dossier_index_pin_refused_before_member_callback(prepared, tmp_path, monkeypatch):
    directory, index, _ = publish(tmp_path, prepared)
    monkeypatch.setattr(workflow, "check_member", lambda *a: pytest.fail("member checked under wrong index pin"))
    out = tmp_path / "refused.json"
    assert cli.main(command_verify(prepared, directory, d("wrong"), out)) == 2
    assert not out.exists()


def test_index_authority_claim_refused_before_members_even_when_rehashed(prepared, tmp_path, monkeypatch):
    directory, index, _ = publish(tmp_path, prepared)
    bad = reseal(index, lambda p: p.update(original_scientific_replay_established=True))
    (directory / "index.json").unlink()
    put(directory, "index.json", bad)
    monkeypatch.setattr(workflow, "check_member", lambda *a: pytest.fail("member checked under forged index"))
    out = tmp_path / "refused.json"
    assert cli.main(command_verify(prepared, directory, bad["sha256"], out)) == 2
    assert not out.exists()


def test_missing_published_member_refused_without_receipt(prepared, tmp_path):
    directory, index, _ = publish(tmp_path, prepared)
    (directory / "sensitivity_history.json").unlink()
    out = tmp_path / "refused.json"
    assert cli.main(command_verify(prepared, directory, index["sha256"], out)) == 2
    assert not out.exists()


def test_extra_published_member_refused_without_receipt(prepared, tmp_path):
    directory, index, _ = publish(tmp_path, prepared)
    put(directory, "unlisted.json", {"untrusted": True})
    out = tmp_path / "refused.json"
    assert cli.main(command_verify(prepared, directory, index["sha256"], out)) == 2
    assert not out.exists()


def test_modified_derivative_member_refused_before_full_replay(prepared, tmp_path, monkeypatch):
    directory, index, files = publish(tmp_path, prepared)
    path = directory / "report.json"
    path.unlink()
    put(directory, "report.json", reseal(files["report"], lambda p: p.update(decision_grade=True)))
    monkeypatch.setattr(workflow, "verify", lambda *a: pytest.fail("full replay under tampered member"))
    out = tmp_path / "refused.json"
    assert cli.main(command_verify(prepared, directory, index["sha256"], out)) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission semantics")
def test_public_input_file_is_refused(prepared, tmp_path):
    _, _, _, source = prepared
    (source / "history.json").chmod(0o644)
    out = tmp_path / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission semantics")
def test_public_destination_parent_is_refused(prepared, tmp_path):
    parent = tmp_path / "public"
    parent.mkdir(mode=0o755)
    parent.chmod(0o755)
    out = parent / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX symbolic-link semantics")
def test_symlink_input_member_is_refused(prepared, tmp_path):
    _, _, _, source = prepared
    path = source / "snapshot_01.json"
    path.unlink()
    path.symlink_to(source / "snapshot_03.json")
    out = tmp_path / "refused"
    assert cli.main(command_build(prepared, out)) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX symbolic-link semantics")
def test_symlink_published_index_is_refused(prepared, tmp_path):
    directory, index, _ = publish(tmp_path, prepared)
    other = put(tmp_path, "other-index.json", index)
    path = directory / "index.json"
    path.unlink()
    path.symlink_to(other)
    out = tmp_path / "refused.json"
    assert cli.main(command_verify(prepared, directory, index["sha256"], out)) == 2
    assert not out.exists()


def test_existing_verification_output_refused_even_when_dossier_is_valid(prepared, tmp_path, monkeypatch):
    directory, index, _ = publish(tmp_path, prepared)
    out = tmp_path / "occupied.json"
    out.write_text("retain", encoding="utf-8")
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("unexpected plan read"))
    assert cli.main(command_verify(prepared, directory, index["sha256"], out)) == 2
    assert out.read_text(encoding="utf-8") == "retain"
