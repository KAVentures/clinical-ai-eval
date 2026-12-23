"""Filesystem operator acceptance for the native transport intake.

Use actual pinned native export fixtures, not mock success receipts.
All files remain in pytest's private temporary directory.
"""
import json
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_private_directory as private
from caeval import citation_retained_detached_workflow as workflow
from caeval import citation_retained_detached_workflow_cli as dossier_cli
from caeval import citation_retained_detached_workflow_intake as intake
from caeval import citation_retained_detached_workflow_intake_cli as cli
from caeval import citation_retained_detached_workflow_plan as plan
from caeval import citation_retained_study_bundle_cli as native
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_detached_workflow import native_history, reseal
from tests_unit.test_citation_retained_detached_workflow_intake import (
    prepared_intake, source_fields,
)


def put(root, name, value):
    path = root / name
    private.write_private_file(path, value)
    return path


def publish_export(root, name, snapshot):
    index, _, files = snapshot
    target = root / name
    private.publish_indexed_directory(target, files, index, native.MAX_DIRECTORY_BYTES)
    return str(target)


@pytest.fixture
def prepared(tmp_path, prepared_intake):
    tmp_path.chmod(0o700)
    fixture, expected, files = prepared_intake
    spec, snapshots, computation, changes = fixture
    spec_path = put(tmp_path, "source.json", spec)
    first = publish_export(tmp_path, "export-a", snapshots[0])
    second = publish_export(tmp_path, "export-b", snapshots[1])
    joint_path = put(tmp_path, "joint.json", computation)
    change_path = put(tmp_path, "change.json", changes[0])
    args = ["--source-spec", str(spec_path), "--source-spec-pin", spec["sha256"]]
    transport = ["--snapshot-dir", first, "--snapshot-dir", second,
                 "--snapshot-dir", first, "--snapshot-dir", second,
                 "--joint-spec", str(joint_path),
                 "--native-change", "1", str(change_path),
                 "--native-change", "3", str(change_path)]
    directory = tmp_path / "intake"
    private.publish_indexed_directory(directory, files, expected, intake.LIMIT)
    return {
        "spec": spec, "spec_path": spec_path, "source": args, "transport": transport,
        "first": first, "second": second, "change_path": change_path, "joint_path": joint_path,
        "expected": expected, "files": files, "directory": directory,
    }


def retained_flags(p):
    return [*p["source"], "--intake-dir", str(p["directory"]),
            "--intake-index-pin", p["expected"]["sha256"]]


def replace(args, flag, value):
    changed = list(args)
    changed[changed.index(flag) + 1] = str(value)
    return changed


def block_raw(monkeypatch):
    monkeypatch.setattr(native, "_pre_inputs", lambda *a, **kw: pytest.fail("raw study inputs opened"))
    monkeypatch.setattr(native, "_reference_inputs", lambda *a, **kw: pytest.fail("raw reference inputs opened"))


def test_freeze_source_receipt_matches_in_memory_spec(prepared, tmp_path):
    p = prepared
    raw = put(tmp_path, "source-fields.json", source_fields(p["spec"]))
    out = tmp_path / "source-frozen.json"
    assert cli.main(["freeze-source", "--spec", str(raw), "--out", str(out)]) == 0
    assert private.read_private_file(out) == p["spec"]


def test_derive_from_pinned_exports_publishes_exact_preparation(prepared, tmp_path, monkeypatch, capsys):
    p = prepared
    block_raw(monkeypatch)
    out = tmp_path / "derived"
    assert cli.main(["derive", *p["source"], *p["transport"], "--out-dir", str(out)]) == 0
    assert private.read_private_file(out / "index.json") == p["expected"]
    assert set(x.name for x in out.iterdir()) == {"index.json", *(r + ".json" for r in p["files"])}
    for role, value in p["files"].items():
        assert private.read_private_file(out / (role + ".json")) == value
    stdout = capsys.readouterr()
    assert str(tmp_path) not in stdout.out + stdout.err
    assert "Synthetic" not in stdout.out + stdout.err
    assert json.loads(stdout.out)["sha256"] == p["expected"]["sha256"]


def test_source_replay_reproduces_held_intake_pin(prepared, tmp_path, monkeypatch):
    p = prepared
    block_raw(monkeypatch)
    out = tmp_path / "source-replay.json"
    assert cli.main(["replay-source", *p["source"], *p["transport"],
                     "--intake-index-pin", p["expected"]["sha256"], "--out", str(out)]) == 0
    value = private.read_private_file(out)["payload"]
    assert value["source_transports_independently_inspected_in_this_operation"]
    assert value["intake_derivation_reproduced"]
    assert not value["original_scientific_replay_established"]


def test_metadata_inspection_and_dossier_build_do_not_reopen_original_transports(prepared, tmp_path, monkeypatch):
    p = prepared
    block_raw(monkeypatch)
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("source transport opened"))
    out = tmp_path / "intake-inspection.json"
    assert cli.main(["inspect-intake", *retained_flags(p), "--out", str(out)]) == 0
    assert private.read_private_file(out) == intake.inspect(p["expected"], p["expected"]["sha256"],
                                                             p["spec"], p["spec"]["sha256"], p["files"])
    destination = tmp_path / "dossier"
    assert cli.main(["build-dossier", *retained_flags(p), "--out-dir", str(destination)]) == 0
    index = private.read_private_file(destination / "index.json")
    frozen = p["files"]["plan"]
    # Preserve the derived plan separately before downstream verification.
    retained_plan = put(tmp_path, "retained-plan.json", frozen)
    checked = tmp_path / "dossier-verification.json"
    assert dossier_cli.main(["verify", "--plan", str(retained_plan), "--plan-pin", frozen["sha256"],
                             "--dossier-dir", str(destination), "--index-pin", index["sha256"],
                             "--out", str(checked)]) == 0
    result = private.read_private_file(checked)["payload"]
    assert result["all_selected_metadata_calculations_independently_replayed"]
    assert not result["original_scientific_replay_established"]


def test_source_spec_pin_refused_before_transport_directory_open(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("transport opened"))
    args = replace(p["source"], "--source-spec-pin", d("different source"))
    out = tmp_path / "refused"
    assert cli.main(["derive", *args, *p["transport"], "--out-dir", str(out)]) == 2
    assert not out.exists()


def test_source_spec_syntax_refused_before_metadata_read(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("metadata read"))
    out = tmp_path / "refused"
    args = replace(p["source"], "--source-spec-pin", "bad")
    assert cli.main(["derive", *args, *p["transport"], "--out-dir", str(out)]) == 2


def test_missing_transport_path_refused_before_first_native_read(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("transport opened"))
    out = tmp_path / "refused"
    assert cli.main(["derive", *p["source"], *p["transport"][2:], "--out-dir", str(out)]) == 2
    assert not out.exists()


@pytest.mark.parametrize("position", ["0", "2", "03", "-1", "x", "4"])
def test_unknown_native_change_position_refused_before_transport_reads(prepared, tmp_path, monkeypatch, position):
    p = prepared
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("transport opened"))
    args = replace(p["transport"], "--native-change", position)
    out = tmp_path / "refused"
    assert cli.main(["derive", *p["source"], *args, "--out-dir", str(out)]) == 2
    assert not out.exists()


def test_duplicate_native_change_position_refused_before_transport_reads(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("transport opened"))
    args = [*p["transport"], "--native-change", "1", str(p["change_path"])]
    out = tmp_path / "refused"
    assert cli.main(["derive", *p["source"], *args, "--out-dir", str(out)]) == 2
    assert not out.exists()


def test_wrong_joint_spec_refused_before_transport_read(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(native, "_read_export", lambda *a, **kw: pytest.fail("transport opened"))
    bad = reseal(p["files"]["joint_spec"], lambda q: q.update(research_only=False))
    path = put(tmp_path, "bad-joint.json", bad)
    args = replace(p["transport"], "--joint-spec", path)
    out = tmp_path / "refused"
    assert cli.main(["derive", *p["source"], *args, "--out-dir", str(out)]) == 2
    assert not out.exists()


def test_wrong_export_order_refuses_before_native_change_file_is_opened(prepared, tmp_path, monkeypatch):
    p = prepared
    original = private.read_private_file
    reads = []
    def track(path):
        reads.append(str(path))
        if str(path) == str(p["change_path"]):
            pytest.fail("native change file opened under wrong snapshot")
        return original(path)
    monkeypatch.setattr(private, "read_private_file", track)
    out = tmp_path / "refused"
    args = replace(p["transport"], "--snapshot-dir", p["second"])
    assert cli.main(["derive", *p["source"], *args, "--out-dir", str(out)]) == 2
    assert str(p["change_path"]) not in reads
    assert not out.exists()


def test_wrong_source_replay_pin_does_not_publish_success_receipt(prepared, tmp_path):
    p = prepared
    out = tmp_path / "refused.json"
    assert cli.main(["replay-source", *p["source"], *p["transport"],
                     "--intake-index-pin", d("wrong"), "--out", str(out)]) == 2
    assert not out.exists()


def test_wrong_intake_index_pin_refused_before_member_callback(prepared, tmp_path, monkeypatch):
    p = prepared
    monkeypatch.setattr(workflow, "check_member", lambda *a: pytest.fail("intake member checked"))
    out = tmp_path / "refused.json"
    args = replace(retained_flags(p), "--intake-index-pin", d("wrong intake index"))
    assert cli.main(["inspect-intake", *args, "--out", str(out)]) == 2
    assert not out.exists()


def test_resealed_index_cannot_promote_original_replay_authority(prepared, tmp_path, monkeypatch):
    p = prepared
    bad = reseal(p["expected"], lambda q: q.update(original_scientific_replay_established=True))
    (p["directory"] / "index.json").unlink()
    put(p["directory"], "index.json", bad)
    monkeypatch.setattr(workflow, "check_member", lambda *a: pytest.fail("intake member checked"))
    out = tmp_path / "refused.json"
    args = replace(retained_flags(p), "--intake-index-pin", bad["sha256"])
    assert cli.main(["inspect-intake", *args, "--out", str(out)]) == 2
    assert not out.exists()


def test_tampered_member_stops_later_metadata_reads(prepared, tmp_path, monkeypatch):
    p = prepared
    role = "snapshot_02"
    (p["directory"] / (role + ".json")).unlink()
    put(p["directory"], role + ".json", p["files"]["snapshot_01"])
    seen = []
    original = workflow.check_member
    def track(role, value, entries):
        seen.append(role)
        return original(role, value, entries)
    monkeypatch.setattr(workflow, "check_member", track)
    out = tmp_path / "refused.json"
    assert cli.main(["inspect-intake", *retained_flags(p), "--out", str(out)]) == 2
    assert seen == ["source_spec", "plan", "history", "snapshot_01", "snapshot_02"]
    assert not out.exists()


def test_missing_intake_member_refused_before_dossier_publication(prepared, tmp_path):
    p = prepared
    (p["directory"] / "sensitivity_02.json").unlink()
    out = tmp_path / "refused"
    assert cli.main(["build-dossier", *retained_flags(p), "--out-dir", str(out)]) == 2
    assert not out.exists()


def test_extra_intake_member_refused_before_dossier_publication(prepared, tmp_path):
    p = prepared
    put(p["directory"], "extra.json", {"unused": True})
    out = tmp_path / "refused"
    assert cli.main(["build-dossier", *retained_flags(p), "--out-dir", str(out)]) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX symbolic-link semantics")
def test_symlink_intake_member_refused(prepared, tmp_path):
    p = prepared
    file = p["directory"] / "snapshot_01.json"
    file.unlink()
    file.symlink_to(p["directory"] / "snapshot_03.json")
    out = tmp_path / "refused"
    assert cli.main(["build-dossier", *retained_flags(p), "--out-dir", str(out)]) == 2
    assert not out.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission semantics")
def test_nonprivate_intake_member_refused(prepared, tmp_path):
    p = prepared
    (p["directory"] / "history.json").chmod(0o644)
    out = tmp_path / "refused"
    assert cli.main(["build-dossier", *retained_flags(p), "--out-dir", str(out)]) == 2
    assert not out.exists()


@pytest.mark.parametrize("action", ["derive", "build-dossier"])
def test_existing_destination_rejected_before_source_spec_read(prepared, tmp_path, monkeypatch, action):
    p = prepared
    out = tmp_path / "occupied"
    out.mkdir(mode=0o700)
    marker = out / "marker"
    marker.write_text("unchanged", encoding="utf-8")
    monkeypatch.setattr(private, "read_private_file", lambda *a: pytest.fail("source spec read"))
    args = [*p["source"], *p["transport"]] if action == "derive" else retained_flags(p)
    assert cli.main([action, *args, "--out-dir", str(out)]) == 2
    assert marker.read_text(encoding="utf-8") == "unchanged"
