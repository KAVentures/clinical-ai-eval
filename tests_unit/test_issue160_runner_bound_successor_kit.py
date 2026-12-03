"""End-to-end runner-bound successor review kit and custody regressions."""
import copy
import csv
import io
import os

import pytest

from tools import issue160_candidate_successor_handoff as handoff
from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate
from tools import issue160_runner_bound_successor_kit as kit
from tools import issue160_runner_plan_preparation as runner
from tests_unit.test_issue160_candidate_successor_handoff import successor_plan, prepared, graph
from tests_unit.test_issue160_combined_candidate_evidence import export_ci, reseal
from tests_unit.test_issue160_runner_plan_preparation import inputs, scope_of, capture


@pytest.fixture
def ready(prepared, tmp_path):
    root, old = prepared[0], prepared[7]["ci_plan"]
    new = successor_plan(root, old)
    scratch = tmp_path / "new-runner"
    scratch.mkdir()
    cp, _, run, jobs, artifacts, raw, _, _ = export_ci(new["identity"], root, scratch)
    assert cp["ci_plan"] == new
    first = inputs(root, scope_of(old), *prepared[10:14])
    second = inputs(root, scope_of(new), run, jobs, artifacts, raw)
    previous, successor = capture(first), capture(second)
    return (root, previous, previous["sha256"], first[1:],
            successor, successor["sha256"], second[1:])


def build(args):
    return kit.build(*args, authorized=True)


def test_native_runner_bound_kit_contains_exact_plan_and_worklist(ready):
    value, files = build(ready)
    p = value["payload"]
    assert sorted(files) == sorted(kit.MEMBERS)
    assert p["previous_runner_preparation_sha256"] == ready[2]
    assert p["successor_runner_preparation_sha256"] == ready[5]
    assert p["successor_assessment_state"] == "not_supplied"
    assert p["current_blocker_count"] is None
    assert p["source_review_task_count"] == 1
    assert all(p[key] is False for key in kit.FLAGS)
    for name in kit.DOCUMENTS:
        row = next(item for item in p["members"] if item["name"] == name)
        assert row["size_bytes"] == len(files[name])
        import json
        doc = json.loads(files[name])
        assert row["canonical_pin"] == (
            ci.pin_plan(doc) if name.endswith("ci-plan.json") else doc["sha256"])
    rows = list(csv.DictReader(io.StringIO(files["worklist.csv"].decode("utf-8"))))
    assert len(rows) == p["task_count"]
    assert all(row["action_executed"] == "no" for row in rows)
    assert not any(name.endswith(".zip") for name in files)


def test_publish_and_verify_exact_bytes(ready, tmp_path):
    output = tmp_path / "review"
    manifest = kit.publish(output, *ready, authorized=True)
    assert manifest == build(ready)[0]
    assert sorted(path.name for path in output.iterdir()) == sorted((*kit.MEMBERS, kit.MANIFEST))
    assert kit.verify(output, manifest["sha256"], *ready, authorized=True) == manifest
    if os.name == "posix":
        assert output.stat().st_mode & 0o077 == 0
        assert all(path.stat().st_mode & 0o077 == 0 for path in output.iterdir())


@pytest.mark.parametrize("kind", ["extra", "missing", "content", "pin", "symlink", "authority", "bad_size"])
def test_tampered_kit_is_refused_before_native_reproduction(ready, tmp_path, monkeypatch, kind):
    output = tmp_path / "review"
    manifest = kit.publish(output, *ready, authorized=True)
    pin = manifest["sha256"]
    path = output / "worklist.csv"
    if kind == "extra":
        (output / "unexpected.json").write_text("{}")
    elif kind == "missing":
        path.unlink()
    elif kind == "content":
        path.write_bytes(path.read_bytes()+b" ")
    elif kind == "pin":
        pin = "f"*64
    elif kind == "symlink":
        path.unlink()
        try:
            path.symlink_to(output / "source.json")
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
    else:
        def edit(p):
            if kind == "authority":
                p["merge_authorized"] = True
            else:
                p["members"][0]["size_bytes"] = True
        forged = reseal(manifest, edit)
        (output / kit.MANIFEST).write_bytes(gate.canonical(forged)+b"\n")
        pin = forged["sha256"]
    monkeypatch.setattr(kit, "build", lambda *a, **k: pytest.fail("invalid kit reached native reproduction"))
    with pytest.raises((ValueError, OSError)):
        kit.verify(output, pin, *ready, authorized=True)


def test_resealed_member_and_manifest_digests_cannot_replace_reproduction(ready, tmp_path):
    output = tmp_path / "review"
    value = kit.publish(output, *ready, authorized=True)
    path = output / "worklist.csv"
    path.write_bytes(path.read_bytes()+b"altered\n")
    import hashlib
    def edit(p):
        row = next(item for item in p["members"] if item["name"] == "worklist.csv")
        raw = path.read_bytes()
        row.update(size_bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    changed = reseal(value, edit)
    (output / kit.MANIFEST).write_bytes(gate.canonical(changed)+b"\n")
    with pytest.raises(ValueError, match="does not reproduce"):
        kit.verify(output, changed["sha256"], *ready, authorized=True)


def test_invalid_preparation_pin_prevents_publication(ready, tmp_path):
    args = list(ready)
    args[5] = "f"*64
    target = tmp_path / "new"
    with pytest.raises(ValueError):
        kit.publish(target, *args, authorized=True)
    assert not target.exists()


def test_no_candidate_plan_when_original_archive_not_supplied(ready, tmp_path):
    args = list(ready)
    scope, _, run, jobs, artifacts, _ = args[6]
    missing = inputs(args[0], scope["payload"]["scope"], run, jobs, artifacts, None)
    value = capture(missing)
    args[4:7] = [value, value["sha256"], missing[1:]]
    target = tmp_path / "review"
    with pytest.raises(ValueError, match="not available"):
        kit.publish(target, *args, authorized=True)
    assert not target.exists()


def test_output_boundary_and_explicit_authorization(ready, tmp_path):
    target = tmp_path / "review"
    with pytest.raises(ValueError):
        kit.publish(target, *ready)
    assert not target.exists()
    with pytest.raises(ValueError):
        kit.publish(ready[0] / "forbidden", *ready, authorized=True)
    target.mkdir()
    with pytest.raises(ValueError):
        kit.publish(target, *ready, authorized=True)


def original_directory(root, report, values):
    root.mkdir()
    scope, _, run, jobs, artifacts, archive = values
    for name, value in (("preparation.json", report), ("scope.json", scope),
                        ("run.json", run), ("jobs.json", jobs), ("artifacts.json", artifacts)):
        gate.write_json(root / name, value)
    (root / "installed.zip").write_bytes(archive)
    return root


def test_cli_exact_original_rosters_and_private_kit_verification(ready, tmp_path, capsys):
    root, old, op, oi, new, np, ni = ready
    previous = original_directory(tmp_path / "old-originals", old, oi)
    successor = original_directory(tmp_path / "new-originals", new, ni)
    output = tmp_path / "review"
    common = ["--repository", str(root), "--directory", str(output),
              "--previous-originals", str(previous), "--previous-preparation-sha256", op,
              "--previous-scope-sha256", oi[1], "--successor-originals", str(successor),
              "--successor-preparation-sha256", np, "--successor-scope-sha256", ni[1],
              "--confirm-private-custody"]
    assert kit.main(["publish", *common]) == 0
    manifest = gate.read_json(output / kit.MANIFEST)
    assert capsys.readouterr().out.strip() == manifest["sha256"]
    checked = tmp_path / "checked.json"
    assert kit.main(["verify", *common, "--manifest-sha256", manifest["sha256"],
                     "--output", str(checked)]) == 0
    assert gate.read_json(checked) == manifest
    assert kit.main(["verify", *common, "--manifest-sha256", manifest["sha256"],
                     "--output", str(successor / "forbidden.json")]) == 2
    (successor / "extra.json").write_text("{}")
    assert kit.main(["verify", *common, "--manifest-sha256", manifest["sha256"],
                     "--output", str(tmp_path / "bad.json")]) == 2
