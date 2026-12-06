"""Private queue export byte custody and full native replay are distinct."""
import copy
import csv
import io
import os

import pytest

from tools import issue160_cross_pr_review_queue as queue
from tools import issue160_cross_pr_review_queue_directory as directory
from tools import issue160_integration_gate as gate
from tools import issue160_private_combined_replay as bundle
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph
from tests_unit.test_issue160_cross_pr_review_queue import ready


def synthetic():
    pin = "1"*64
    requirement = queue._task(pin, "current_requirement", {"requirement_id": "r001"},
                              ["current_requirement_independent_review"],
                              {"source_state": "present", "remaining_gap": "\u200b=1+1",
                               "review_wave": 1})
    source = queue._task(pin, "candidate_path", {"path": "tests_unit/test_example.py"},
                         ["exact_candidate_path_changed"], {"current_requirement_ids": ["r001"]})
    test = queue._task(pin, "test_path_environment",
                       {"path": "tests_unit/test_example.py", "python_version": "3.9"},
                       ["current_path_observation:zero_reported_outcomes"],
                       {"current_requirement_ids": ["r001"], "current_source_state": "present",
                        "current_path_observation_state": "zero_reported_outcomes",
                        "current_receipt_state": "receipt_reconciled",
                        "current_required_success_observed": True})
    tasks = [requirement, source, test]
    links = queue._link_tasks(tasks)
    identity = {"repository": "KAVentures/clinical-ai-eval", "repository_id": 13,
                "pr_number": 168, "head_sha": "a"*40, "base_sha": "b"*40,
                "checkout_sha": "c"*40, "checkout_tree_sha": "d"*40, "run_id": 5, "run_attempt": 1}
    return gate.seal(queue.REPORT, {
        "plan_sha256": pin, "test_assurance_sha256": "2"*64, "changed_tests_sha256": "3"*64,
        "capability_delta_sha256": "4"*64, "native_acceptance_sha256": "5"*64,
        "source_handoff_sha256": "6"*64, "current_matrix_sha256": "7"*64,
        "previous_identity": identity, "current_identity": dict(identity, pr_number=170, run_id=6),
        "task_count": len(tasks), "task_group_counts": {
            group: sum(row["group"] == group for row in tasks) for group in queue.GROUPS},
        "tasks": tasks, "navigation_link_count": len(links), "navigation_links": links,
        "unique_candidate_changed_path_count": 1, "unique_changed_test_path_count": 1,
        "current_native_observation_complete": False, "current_supplemental_observation_complete": True,
        "current_native_blockers": [], "current_supplemental_blockers": [],
        "all_declared_input_observations_reproduced": True, "private_custody_required": True,
        "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(queue.FLAGS, False), "limitations": list(queue.LIMITATIONS),
    })


@pytest.fixture
def retained(tmp_path):
    value = synthetic()
    manifest, files = directory.build(value, value["sha256"], authorized=True)
    root = tmp_path / "retained"
    root.mkdir()
    for name, raw in files.items():
        (root / name).write_bytes(raw)
    return root, value, manifest, files


def test_custody_roundtrip_exact_bytes_and_no_native_replay(retained, monkeypatch):
    root, value, manifest, files = retained
    monkeypatch.setattr(queue, "verify", lambda *a, **k: pytest.fail("byte custody invoked native replay"))
    out = directory.inspect_custody(root, manifest["sha256"], value["sha256"], authorized=True)
    p = out["payload"]
    assert p["retained_bytes_match"] and p["derived_navigation_views_regenerated"]
    assert not p["native_replay_performed"]
    assert p["member_count"] == 5
    assert p["total_retained_bytes"] == sum(map(len, files.values()))
    assert all(not p[key] for key in directory.FLAGS)
    assert directory.build(value, value["sha256"], authorized=True) == (manifest, files)


def test_csv_formula_safety_and_exact_json_values(retained):
    _, value, _, files = retained
    rows = list(csv.DictReader(io.StringIO(files[directory.TASKS_NAME].decode("utf-8"))))
    assert len(rows) == value["payload"]["task_count"]
    assert rows[0]["remaining_gap"] == "'\u200b=1+1"
    assert bundle._json(files[directory.QUEUE_NAME])["payload"]["tasks"][0]["context"]["remaining_gap"] == "\u200b=1+1"
    assert rows[2]["job_required_success_observed"] == "yes"
    assert rows[2]["task_closed"] == "no"
    edges = list(csv.DictReader(io.StringIO(files[directory.LINKS_NAME].decode("utf-8"))))
    assert edges == value["payload"]["navigation_links"]
    summary = list(csv.DictReader(io.StringIO(files[directory.SUMMARY_NAME].decode("utf-8"))))
    assert len(summary) == len(queue.GROUPS)
    assert sum(int(row["task_count"]) for row in summary) == 3


@pytest.mark.parametrize("kind", ["changed_bytes", "extra", "missing", "symlink",
                                  "wrong_manifest_pin", "wrong_queue_pin", "unauthorized"])
def test_corrupt_custody_refused(retained, tmp_path, kind):
    root, value, manifest, _ = retained
    pin, qp = manifest["sha256"], value["sha256"]
    authorized = True
    if kind == "changed_bytes":
        path = root / directory.TASKS_NAME
        path.write_bytes(path.read_bytes() + b"x")
    elif kind == "extra":
        (root / "unexpected.json").write_text("{}")
    elif kind == "missing":
        (root / directory.LINKS_NAME).unlink()
    elif kind == "symlink":
        member = root / directory.QUEUE_NAME
        extra = tmp_path / "outside.json"
        extra.write_bytes(member.read_bytes())
        member.unlink()
        member.symlink_to(extra)
    elif kind == "wrong_manifest_pin":
        pin = "f"*64
    elif kind == "wrong_queue_pin":
        qp = "f"*64
    else:
        authorized = 1
    with pytest.raises(gate.GateError):
        directory.inspect_custody(root, pin, qp, authorized=authorized)


@pytest.mark.parametrize("kind", ["closed", "role", "task_id", "duplicate", "count", "edge",
                                  "order", "authority", "reasons"])
def test_resealed_invalid_queue_cannot_be_exported(kind):
    value = synthetic()
    p = copy.deepcopy(value["payload"])
    if kind == "closed":
        p["tasks"][0]["task_closed"] = True
    elif kind == "role":
        p["tasks"][0]["role_proposed"] = "actual approved reviewer"
    elif kind == "task_id":
        p["tasks"][0]["task_id"] = "f"*64
    elif kind == "duplicate":
        p["tasks"][1] = p["tasks"][0]
    elif kind == "count":
        p["task_count"] += 1
    elif kind == "edge":
        p["navigation_links"][0]["relation"] = "proves_requirement"
    elif kind == "order":
        p["tasks"].reverse()
    elif kind == "authority":
        p["historical_review_transferred"] = True
    else:
        p["tasks"][0]["reasons"] = []
    bad = gate.seal(queue.REPORT, p)
    with pytest.raises(gate.GateError):
        directory.build(bad, bad["sha256"], authorized=True)


def test_resealed_manifest_cannot_hide_modified_csv(retained):
    root, value, manifest, files = retained
    p = copy.deepcopy(manifest["payload"])
    raw = files[directory.TASKS_NAME].replace(b"source integration reviewer", b"approved source reviewer")
    assert raw != files[directory.TASKS_NAME]
    item = next(row for row in p["members"] if row["name"] == directory.TASKS_NAME)
    item.update(size_bytes=len(raw), sha256=bundle._sha(raw))
    forged = gate.seal(directory.MANIFEST, p)
    (root / directory.TASKS_NAME).write_bytes(raw)
    (root / directory.MANIFEST_NAME).write_bytes(directory._json(forged))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        directory.inspect_custody(root, forged["sha256"], value["sha256"], authorized=True)


def test_prepare_and_verify_original_native_inputs(ready, tmp_path):
    args, _, _ = ready
    value = queue.capture(*args, authorized=True)
    output = tmp_path / "review-output"
    manifest = directory.prepare(output, value, value["sha256"], *args, authorized=True)
    assert directory.inspect_custody(output, manifest["sha256"], value["sha256"],
                                     authorized=True)["payload"]["retained_bytes_match"]
    assert directory.verify(output, manifest["sha256"], value, value["sha256"], *args,
                            authorized=True) == manifest
    if os.name == "posix":
        assert output.stat().st_mode & 0o077 == 0
        assert all(path.stat().st_mode & 0o077 == 0 for path in output.iterdir())
    with pytest.raises(gate.GateError):
        directory.prepare(output, value, value["sha256"], *args, authorized=True)
    with pytest.raises(gate.GateError):
        directory.prepare(args[0] / "unsafe", value, value["sha256"], *args, authorized=True)


def test_manifest_written_last_and_no_partial_directory_is_complete(tmp_path, monkeypatch):
    value = synthetic()
    output = tmp_path / "interrupted"
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(queue, "verify", lambda *a, **k: value)
    original = bundle._write_private
    def fail(path, data):
        if path.name == directory.TASKS_NAME:
            raise OSError("synthetic write interruption")
        return original(path, data)
    monkeypatch.setattr(bundle, "_write_private", fail)
    with pytest.raises(OSError):
        directory.prepare(output, value, value["sha256"], repo, authorized=True)
    assert output.is_dir()
    assert not (output / directory.MANIFEST_NAME).exists()
    with pytest.raises(gate.GateError):
        directory.inspect_custody(output, "f"*64, value["sha256"], authorized=True)


def test_cli_custody_only_requires_independent_pins_and_fresh_output(retained, tmp_path, capsys):
    root, value, manifest, _ = retained
    out = tmp_path / "custody.json"
    flags = ["inspect", "--directory", str(root), "--queue-sha256", value["sha256"],
             "--manifest-sha256", manifest["sha256"], "--output", str(out)]
    assert directory.main(flags) == 2
    assert directory.main([*flags, "--confirm-private-custody"]) == 0
    receipt = gate.read_json(out)
    assert capsys.readouterr().out.strip() == receipt["sha256"]
    assert receipt["payload"]["native_replay_performed"] is False
    assert directory.main([*flags, "--confirm-private-custody"]) == 2


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_queue_custody_refuses_mutation_after_last_read(retained, tmp_path, monkeypatch, kind):
    root, value, manifest, files = retained
    original = bundle._read_regular
    reads = []

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == len(files):
            victim = root / directory.MANIFEST_NAME
            if kind == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif kind == "removed":
                victim.unlink()
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return raw

    monkeypatch.setattr(bundle, "_read_regular", mutate)
    with pytest.raises(gate.GateError):
        directory.inspect_custody(root, manifest["sha256"], value["sha256"], authorized=True)
    assert len(reads) == len(files)


@pytest.mark.parametrize("kind", ["changed_member_size", "aggregate"])
def test_manifest_directory_preflight_refuses_before_payload_reads(retained, monkeypatch, kind):
    root, _, value, files = retained
    manifest_name = directory.MANIFEST_NAME
    if kind == "changed_member_size":
        victim = root / next(name for name in sorted(files) if name != manifest_name)
        victim.write_bytes(victim.read_bytes() + b"x")
    else:
        monkeypatch.setattr(directory, "MAX_BYTES", sum(map(len, files.values())) - 1)
    original = directory.bundle._read_regular
    reads = []

    def spy(path, maximum):
        reads.append(path.name)
        assert path.name == manifest_name, "payload read before full size preflight"
        return original(path, maximum)

    monkeypatch.setattr(directory.bundle, "_read_regular", spy)
    with pytest.raises(gate.GateError):
        directory._read(root, value["sha256"])
    assert reads == ([manifest_name] if kind == "changed_member_size" else [])
