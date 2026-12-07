"""Native assembly reuses the established source, CI and test verifiers."""
import copy
import shutil

import pytest

from tools import issue160_ci_pytest_matrix as tested
from tools import issue160_integration_gate as gate
from tools import issue160_native_collection_assembly as assembly
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_provider_collection as collection
from tools import issue160_cross_pr_test_assurance as assurance
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_private_provider_collection import FakeReader


def inputs(prepared, tmp_path, *, download=True, mutate=None):
    reader = FakeReader(prepared)
    if mutate is not None:
        mutate(reader)
    root = tmp_path / "collection"
    manifest = collection.prepare(root, *reader.inputs(), reader=reader, download=download,
                                  authorized=True, network_authorized=True)
    return (prepared[0], root, manifest["sha256"], *reader.inputs(),
            prepared[7], prepared[8], prepared[5], prepared[6], prepared[9])


@pytest.fixture
def ready(prepared, tmp_path):
    return inputs(prepared, tmp_path)


def test_native_assembly_replays_original_collection_and_native_package(ready, tmp_path):
    root = tmp_path / "assembled"
    value = assembly.prepare(root, *ready, authorized=True)
    p = value["payload"]
    assert p["original_collection_replayed"]
    assert p["native_combined_observation_replayed"]
    assert p["native_matrix_and_supplemental_replayed"]
    assert p["native_observation_complete"]
    assert p["native_observation_blockers"] == []
    assert p["provider_scope_blockers"] == []
    assert p["supplied_native_archives"] == sorted(bundle.ARCHIVES)
    assert p["supplied_test_versions"] == []
    assert not p["all_declared_environment_receipts_reconciled"]
    assert all("pytest_receipt_unavailable:" + version in p["supplemental_observation_blockers"]
               for version in tested.VERSIONS)
    raw = (root / "native-package.zip").read_bytes()
    assert bundle._sha(raw) == p["package_sha256"]
    native = bundle.replay(ready[0], raw, p["package_manifest_sha256"],
                           authorized=True, expected_package_sha256=p["package_sha256"])
    assert native["payload"]["retained_observation_reproduced"]
    observed, matrix, archives = assurance._read_side(root / "supplemental")
    assert matrix["sha256"] == p["matrix_sha256"]
    assert observed["sha256"] == p["supplemental_observation_sha256"]
    assert archives == {}
    assert assembly.verify(root, value["sha256"], *ready, authorized=True) == value
    assert all(not p[key] for key in assembly.FLAGS)
    assert p["closed_requirement_count"] == 0


def test_metadata_only_collection_preserves_missing_archives(prepared, tmp_path):
    args = inputs(prepared, tmp_path, download=False)
    value, files = assembly.build(*args, authorized=True)
    p = value["payload"]
    assert not p["native_observation_complete"]
    assert p["supplied_native_archives"] == []
    assert set(p["native_observation_blockers"]) == {
        "ci:installed_receipt_archive_not_supplied", "ci:citation_receipt_archive_not_supplied",
        "release:payload_comparison_archive_not_supplied"}
    assert p["native_combined_observation_replayed"]
    assert not p["historical_ci_transferred"]
    assert "native-package.zip" in files


def test_unstable_ci_collection_cannot_be_used_as_normalized_native_inputs(prepared, tmp_path, monkeypatch):
    def mutate(reader):
        reader.ci_export["before"]["run"].update(status="in_progress", conclusion=None)
    args = inputs(prepared, tmp_path, mutate=mutate)
    monkeypatch.setattr(assembly.combined, "assess", lambda *a: pytest.fail("unstable input reached native replay"))
    with pytest.raises(gate.GateError, match="no consistent native projection"):
        assembly.build(*args, authorized=True)


@pytest.mark.parametrize("position", [2, 4, 6, 8, 10])
def test_bad_input_pin_refused_before_assembly(ready, position):
    args = list(ready)
    args[position] = "f"*64
    with pytest.raises(gate.GateError):
        assembly.build(*args, authorized=True)


def test_citation_release_plan_must_bind_exact_core_ci_plan(ready):
    args = list(ready)
    plan = copy.deepcopy(args[7])
    plan["ci_plan"]["workflow_id"] += 1
    args[7], args[8] = plan, assembly.citation.pin_plan(plan)
    with pytest.raises(gate.GateError, match="citation and collection CI plan differs"):
        assembly.build(*args, authorized=True)


@pytest.mark.parametrize("kind", ["changed_bytes", "extra", "missing", "symlink", "wrong_manifest", "authority"])
def test_corrupt_assembly_refused(ready, tmp_path, kind):
    root = tmp_path / "assembled"
    value = assembly.prepare(root, *ready, authorized=True)
    pin = value["sha256"]
    path = root / "supplemental" / "matrix.json"
    if kind == "changed_bytes":
        path.write_bytes(path.read_bytes() + b" ")
    elif kind == "extra":
        (root / "unexpected.json").write_text("{}")
    elif kind == "missing":
        path.unlink()
    elif kind == "symlink":
        outside = tmp_path / "outside.json"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
    elif kind == "wrong_manifest":
        pin = "f"*64
    else:
        p = dict(value["payload"], merge_authorized=True)
        changed = gate.seal(assembly.SCHEMA, p)
        (root / assembly.MANIFEST).write_bytes(assembly._json(changed))
        pin = changed["sha256"]
    with pytest.raises((gate.GateError, OSError)):
        assembly.verify(root, pin, *ready, authorized=True)


def test_private_output_requires_explicit_custody_and_separate_location(ready, tmp_path):
    with pytest.raises(gate.GateError):
        assembly.prepare(tmp_path / "unauthorized", *ready, authorized=1)
    with pytest.raises(gate.GateError):
        assembly.prepare(ready[1] / "unsafe", *ready, authorized=True)
    with pytest.raises(gate.GateError):
        assembly.prepare(ready[0] / "unsafe", *ready, authorized=True)


def synthetic_roster(root, versions=()):
    root.mkdir()
    (root / "supplemental" / "archives").mkdir(parents=True)
    for name in assembly.FIXED:
        (root / name).write_bytes(b"synthetic")
    for version in versions:
        (root / "supplemental" / "archives" / ("pytest-" + version + ".zip")).write_bytes(b"fixture")


@pytest.mark.parametrize("versions", [(), ("3.9",), tested.VERSIONS])
def test_nested_assembly_roster_preserves_optional_archives(tmp_path, versions):
    root = tmp_path / "synthetic"
    synthetic_roster(root, versions)
    entries, before, snapshot = assembly._capture_roster(root, published=False)
    expected = set(assembly.FIXED) | {"supplemental/archives/pytest-" + v + ".zip" for v in versions}
    assert set(entries) == expected
    assert {name for name, _ in snapshot[1]} == expected
    assembly._confirm_roster(root, expected, before, published=False)


@pytest.mark.parametrize("kind", ["root_extra", "nested_extra", "archive_extra", "directory_leaf",
                                  "symlink_directory", "symlink_leaf", "missing_directory"])
def test_nested_assembly_roster_refuses_unsafe_members(tmp_path, kind):
    root = tmp_path / "synthetic"
    synthetic_roster(root)
    leaf = root / "supplemental" / "matrix.json"
    archives = root / "supplemental" / "archives"
    if kind == "root_extra":
        (root / "extra").write_bytes(b"x")
    elif kind == "nested_extra":
        (root / "supplemental" / "extra").write_bytes(b"x")
    elif kind == "archive_extra":
        (archives / "other.zip").write_bytes(b"x")
    elif kind == "directory_leaf":
        leaf.unlink()
        leaf.mkdir()
    elif kind == "symlink_directory":
        archives.rmdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        archives.symlink_to(outside, target_is_directory=True)
    elif kind == "symlink_leaf":
        leaf.unlink()
        leaf.symlink_to(root / "combined-plan.json")
    else:
        archives.rmdir()
    with pytest.raises(gate.GateError):
        assembly._capture_roster(root, published=False)


@pytest.mark.parametrize("kind", ["root_leaf_replace", "nested_leaf_replace", "archive_replace", "archive_add"])
def test_nested_assembly_observes_changes_in_all_levels(tmp_path, kind):
    root = tmp_path / "synthetic"
    synthetic_roster(root, ("3.9",))
    entries, before, _ = assembly._capture_roster(root, published=False)
    if kind == "archive_add":
        (root / "supplemental/archives/pytest-3.12.zip").write_bytes(b"fixture")
    else:
        name = {"root_leaf_replace": "combined-plan.json", "nested_leaf_replace": "supplemental/matrix.json",
                "archive_replace": "supplemental/archives/pytest-3.9.zip"}[kind]
        victim = root / name
        replacement = tmp_path / "replacement"
        replacement.write_bytes(victim.read_bytes())
        replacement.replace(victim)
    with pytest.raises(gate.GateError):
        assembly._confirm_roster(root, entries, before, published=False)


def test_native_assembly_read_detects_change_after_last_member(ready, tmp_path, monkeypatch):
    root = tmp_path / "assembled"
    value = assembly.prepare(root, *ready, authorized=True)
    count = 1 + len(value["payload"]["members"])
    original = bundle._read_regular
    reads = []

    def interrupted(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == count:
            victim = root / "supplemental" / "matrix.json"
            replacement = tmp_path / "replacement"
            replacement.write_bytes(victim.read_bytes())
            replacement.replace(victim)
        return raw

    monkeypatch.setattr(bundle, "_read_regular", interrupted)
    with pytest.raises(gate.GateError):
        assembly._read(root, value["sha256"])
    assert len(reads) == count


@pytest.mark.parametrize("level", ["supplemental", "archives"])
def test_nested_assembly_refuses_replaced_directory_before_enumerating_it(tmp_path, monkeypatch, level):
    root = tmp_path / "synthetic"
    synthetic_roster(root, ("3.9",))
    victim = root / ("supplemental" if level == "supplemental" else "supplemental/archives")
    original = bundle._capture_directory
    scandir = gate.os.scandir
    replaced = []

    def interrupted(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        parent_label = "assembly root" if level == "supplemental" else "assembly supplemental"
        if kwargs["label"] == parent_label:
            old = tmp_path / "previous"
            victim.rename(old)
            shutil.copytree(old, victim)
            replaced.append(victim)
        return result

    def guarded_scan(path):
        assert not replaced or path != victim, "replaced directory was enumerated"
        return scandir(path)

    monkeypatch.setattr(bundle, "_capture_directory", interrupted)
    monkeypatch.setattr(gate.os, "scandir", guarded_scan)
    with pytest.raises(gate.GateError, match="differs from parent observation"):
        assembly._capture_roster(root, published=False)
    assert replaced == [victim]


@pytest.mark.parametrize("level", ["root", "supplemental"])
def test_nested_assembly_rechecks_earlier_directories_after_archive_scan(tmp_path, monkeypatch, level):
    root = tmp_path / "synthetic"
    synthetic_roster(root, ("3.9",))
    original = bundle._capture_directory

    def interrupted(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if kwargs["label"] == "assembly archives":
            parent = root if level == "root" else root / "supplemental"
            (parent / "late-extra").write_bytes(b"synthetic")
        return result

    monkeypatch.setattr(bundle, "_capture_directory", interrupted)
    with pytest.raises(gate.GateError, match="changed during nested enumeration"):
        assembly._capture_roster(root, published=False)


@pytest.mark.parametrize("published", [False, True])
def test_nested_assembly_payload_budget_excludes_manifest_allowance(tmp_path, monkeypatch, published):
    root = tmp_path / "synthetic"
    synthetic_roster(root, ("3.9",))
    total = sum((root / name).stat().st_size for name in assembly.FIXED) + len(b"fixture")
    if published:
        (root / assembly.MANIFEST).write_bytes(b"small manifest")
    monkeypatch.setattr(assembly, "MAX_TOTAL", total)
    entries, before, _ = assembly._capture_roster(root, published=published)
    assembly._confirm_roster(root, entries, before, published=published)
    monkeypatch.setattr(assembly, "MAX_TOTAL", total - 1)
    monkeypatch.setattr(bundle, "_read_regular", lambda *a, **k: pytest.fail("over-budget assembly member read"))
    with pytest.raises(gate.GateError, match="aggregate"):
        if published:
            assembly._read(root, "a"*64)
        else:
            assembly._capture_roster(root, published=False)
