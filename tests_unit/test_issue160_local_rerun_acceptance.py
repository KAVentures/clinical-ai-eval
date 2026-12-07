"""End-to-end acceptance of the directly consumable private batch directory.

All evidence is synthetic. Test coverage here concerns the canonical
review tooling, not clinical validity or authentication of reviewers.
"""
import copy
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as batch
from tools import issue160_local_rerun_batch_directory as assembly
from tools import issue160_local_rerun_handoff as supplement
from tools import issue160_local_rerun_inspection as inspect
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_directory as directory
from tools import issue160_private_review_notes as notes
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_changed_test_evidence import ready
from tests_unit.test_issue160_local_rerun_handoff import bound
from tests_unit.test_issue160_local_rerun_batch import roster
from tests_unit.test_issue160_local_rerun_batch_directory import prepared_batch
from tests_unit.test_issue160_private_review_notes import cli_files


@pytest.fixture
def published(prepared_batch, bound, tmp_path):
    inputs, items = prepared_batch
    manifest = assembly.publish(tmp_path / "batch", *inputs, authorized=True)
    root = tmp_path / "batch"
    _, plan, retained = assembly.read(root, manifest["sha256"], authorized=True)
    assert retained == items
    journal, jp, report, rp, *_ = inputs
    note_inputs = bound[-1]
    native = (note_inputs[-1], note_inputs[2], note_inputs[0])
    flags, events = cli_files(native, tmp_path, note_inputs[4])
    archives = tmp_path / "archives"
    archives.mkdir()
    for version, raw in bound[13].items():
        (archives / ("pytest-" + version + ".zip")).write_bytes(raw)
    for name, value, pin in (("journal", journal, jp), ("changed-test-report", report, rp)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    flags += ["--archives", str(archives)]
    directory_flags = ["--batch-directory", str(root), "--batch-manifest-sha256", manifest["sha256"]]
    loose_flags = ["--batch-plan", str(root / assembly.PLAN), "--batch-plan-sha256", plan["sha256"],
                   "--responses", str(root / assembly.RESPONSES)]
    return SimpleNamespace(
        root=root, manifest=manifest, plan=plan, items=items, flags=flags,
        directory_flags=directory_flags, loose_flags=loose_flags,
        common=(journal, jp, report, rp), native=(bound[13], note_inputs),
        events=events, repository=note_inputs[-1][0],
    )


def cli(action, published, output, *extra, loose=False):
    mode = published.loose_flags if loose else published.directory_flags
    return batch.main([action, *published.flags, *mode, *extra, "--output", str(output)])


def test_published_directory_and_loose_inputs_produce_identical_native_proposal(published, tmp_path):
    direct = tmp_path / "direct.json"
    loose = tmp_path / "loose.json"
    assert cli("capture", published, direct) == 0
    assert cli("capture", published, loose, loose=True) == 0
    expected = batch.capture(published.plan, published.plan["sha256"], *published.common,
                             published.items, *published.native, authorized=True)
    assert gate.read_json(direct) == gate.read_json(loose) == expected
    assert expected["payload"]["response_count"] == 2
    assert expected["payload"]["distinct_local_inspection_count"] == 1
    assert expected["payload"]["proposed_event_count"] == 2
    assert expected["payload"]["closed_task_count"] == 0
    assert not list(published.events.iterdir())
    assert git(published.repository, "status", "--porcelain") == ""


def test_directory_mode_reproduces_canonical_snapshot_without_mutating_sources(published, tmp_path, capsys):
    before = {path.relative_to(published.root).as_posix(): path.read_bytes()
              for path in published.root.rglob("*") if path.is_file()}
    proposal = tmp_path / "proposal.json"
    assert cli("capture", published, proposal) == 0
    value = gate.read_json(proposal)
    args = ["--proposal", str(proposal), "--proposal-sha256", value["sha256"]]
    checked = tmp_path / "checked.json"
    assert cli("verify", published, checked, *args) == 0
    assert gate.read_json(checked) == value
    snapshot = tmp_path / "snapshot.json"
    candidate = tmp_path / "candidate"
    args += ["--candidate-directory", str(candidate)]
    assert cli("prepare-snapshot", published, snapshot, *args) == 0
    receipt = gate.read_json(snapshot)
    assert notes._read_events(candidate, receipt["payload"]["event_sha256"]) == (
        value["payload"]["ordinary_batch_proposal"]["payload"]["proposed_events"])
    verified = tmp_path / "verified-snapshot.json"
    assert cli("verify-snapshot", published, verified, *args, "--snapshot", str(snapshot),
               "--snapshot-sha256", receipt["sha256"]) == 0
    assert gate.read_json(verified) == receipt
    after = {path.relative_to(published.root).as_posix(): path.read_bytes()
             for path in published.root.rglob("*") if path.is_file()}
    assert after == before
    assert not list(published.events.iterdir())
    output = capsys.readouterr().out
    assert all(item["response_input"][0]["note"] not in output for item in published.items)


@pytest.mark.parametrize("kind", ["missing_manifest", "missing_directory", "mixed", "loose_missing_pin",
                                  "loose_missing_responses", "bad_manifest_pin", "bad_loose_pin", "empty"])
def test_mode_requires_complete_exclusive_pins_before_opening_inputs(published, tmp_path, monkeypatch, kind):
    direct, loose = published.directory_flags, published.loose_flags
    flags = {
        "missing_manifest": direct[:2],
        "missing_directory": direct[2:],
        "mixed": direct + loose,
        "loose_missing_pin": loose[:2] + loose[4:],
        "loose_missing_responses": loose[:4],
        "bad_manifest_pin": direct[:3] + ["HEAD"],
        "bad_loose_pin": loose[:3] + ["HEAD"] + loose[4:],
        "empty": [],
    }[kind]
    monkeypatch.setattr(assembly, "read", lambda *a, **k: pytest.fail("invalid mode opened package"))
    monkeypatch.setattr(batch, "_read_items", lambda *a, **k: pytest.fail("invalid mode read loose inputs"))
    out = tmp_path / "refused.json"
    assert batch.main(["capture", *published.flags, *flags, "--output", str(out)]) == 2
    assert not out.exists()


@pytest.mark.parametrize("kind", ["wrong_manifest_pin", "plan_bytes", "response_bytes", "extra_member"])
def test_direct_mode_rejects_transport_damage_before_native_replay(published, tmp_path, monkeypatch, kind):
    flags = list(published.directory_flags)
    if kind == "wrong_manifest_pin":
        flags[-1] = "f"*64
    elif kind == "extra_member":
        (published.root / "extra.json").write_text("{}")
    else:
        path = (published.root / assembly.PLAN if kind == "plan_bytes" else
                published.root / assembly.RESPONSES / "response-002.json")
        path.write_bytes(path.read_bytes() + b" ")
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("bad directory reached native replay"))
    out = tmp_path / "refused.json"
    assert batch.main(["capture", *published.flags, *flags, "--output", str(out)]) == 2
    assert not out.exists()


@pytest.mark.parametrize("target", [assembly.MANIFEST, assembly.PLAN, "new.json", "responses/new.json"])
def test_direct_mode_protects_entire_batch_input_root(published, monkeypatch, target):
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("invalid output reached native replay"))
    out = published.root / target
    prior = out.read_bytes() if out.is_file() else None
    assert cli("capture", published, out) == 2
    if prior is None:
        assert not out.exists()
    else:
        assert out.read_bytes() == prior


def test_direct_mode_refuses_candidate_directory_inside_input_package(published, tmp_path, monkeypatch):
    # The proposal path is intentionally absent: the protected directory
    # boundary must fail before attempting to open a proposal.
    candidate = published.root / "candidate"
    out = tmp_path / "receipt.json"
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("invalid destination reached native replay"))
    assert cli("prepare-snapshot", published, out, "--proposal", str(tmp_path / "absent.json"),
               "--proposal-sha256", "a"*64, "--candidate-directory", str(candidate)) == 2
    assert not candidate.exists()
    assert not out.exists()


def recommit_directory(published, items):
    """Simulate a malicious but self-consistent set of outer byte commitments.

    Recalculate the local plan, numbered files and manifest; do not make
    their inner evidence true simply by regenerating the outer digests.
    """
    plan = batch.freeze(*published.common, roster(items), authorized=True)
    plan_raw = directory._json(plan)
    raws = [directory._json(item) for item in items]
    pins = published.manifest["payload"]["ordered_prepared_response_sha256"]
    manifest = assembly._manifest(plan, plan_raw, pins, items, raws)
    (published.root / assembly.PLAN).write_bytes(plan_raw)
    for index, raw in enumerate(raws, 1):
        (published.root / assembly.RESPONSES / assembly._name(index)).write_bytes(raw)
    (published.root / assembly.MANIFEST).write_bytes(directory._json(manifest))
    return manifest


@pytest.mark.parametrize("field", ["inspection", "receipt", "rerun_plan", "handoff", "supplement", "response"])
def test_directory_checks_inner_envelopes_not_just_claimed_sha_strings(published, field, monkeypatch):
    items = copy.deepcopy(published.items)
    # Leave the inner envelope's claimed digest unchanged. The earlier
    # directory implementation could accept this with recomputed outer
    # item and byte digests, even though native replay would later fail.
    items[1][field]["payload"]["unexpected"] = True
    forged = recommit_directory(published, items)
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("custody ran native replay"))
    with pytest.raises(ValueError):
        assembly.read(published.root, forged["sha256"], authorized=True)


def test_directory_rejects_resealed_response_that_disagrees_with_explicit_note(published):
    items = copy.deepcopy(published.items)
    items[1]["response"] = reseal(items[1]["response"], lambda p: p["observations"][0].update(note="Altered"))
    forged = recommit_directory(published, items)
    with pytest.raises(ValueError, match="response does not reproduce"):
        assembly.read(published.root, forged["sha256"], authorized=True)


def test_directory_rejects_resealed_supplement_with_forged_inspection_counts(published):
    items = copy.deepcopy(published.items)
    def edit(p):
        row = p["associations"][0]
        row["local_reported_outcome_counts"]["passed"] += 1
        row["local_minus_original_outcome_counts"]["passed"] += 1
    item = items[1]
    value = reseal(item["supplement"], edit)
    item["supplement"] = value
    h = item["handoff"]
    item["response"] = supplement.seal_response(value, value["sha256"], h, h["sha256"],
                                               "reviewer-d", item["response_input"], authorized=True)
    forged = recommit_directory(published, items)
    with pytest.raises(ValueError, match="supplement does not reproduce inspection outcomes"):
        assembly.read(published.root, forged["sha256"], authorized=True)


def test_directory_custody_still_does_not_execute_or_replay_original_sources(published, monkeypatch):
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("custody replayed original evidence"))
    monkeypatch.setattr(inspect, "verify", lambda *a, **k: pytest.fail("custody replayed Git evidence"))
    receipt = assembly.inspect_custody(published.root, published.manifest["sha256"], authorized=True)
    p = receipt["payload"]
    assert p["canonical_item_roster_commitments_checked"]
    assert not p["native_batch_replayed"]
    assert not p["prepared_response_authors_authenticated"]
    assert not p["directory_safe_to_disclose"]
    assert p["closed_task_count"] == 0



def test_prepared_document_validation_runs_once_per_item(prepared_batch, monkeypatch):
    from tools import issue160_local_rerun_return as returned

    inputs, items = prepared_batch
    original = returned.project_parts
    seen = []

    def counted(value, pin, **kwargs):
        seen.append(pin)
        return original(value, pin, **kwargs)

    monkeypatch.setattr(returned, "project_parts", counted)
    _, _, observed = assembly.build(*inputs, authorized=True)
    assert observed == items
    assert seen == inputs[-1]


def test_actual_python_module_entrypoint_accepts_verified_directory(published, tmp_path):
    root = Path(batch.__file__).resolve().parents[1]
    direct = tmp_path / "subprocess-direct.json"
    # The graph fixture replaces the curated citation extension with one
    # synthetic row in the parent interpreter. The unmodified production
    # CLI must reject that fixture; it is not a real release evidence graph.
    command = [sys.executable, "-m", "tools.issue160_local_rerun_batch", "capture",
               *published.flags, *published.directory_flags, "--output", str(direct)]
    production = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=180)
    assert production.returncode == 2
    assert not direct.exists()
    assert not production.stdout
    # Exercise the actual module entrypoint with only the same test-only
    # citation registry installed in a fresh child process. All Git,
    # package, native replay and CLI operations execute normally.
    child = (
        "import runpy, sys; "
        "from pytest import MonkeyPatch; "
        "from tests_unit.test_issue160_citation_traceability import install_synthetic_citation_registry; "
        "patch = MonkeyPatch(); install_synthetic_citation_registry(patch); "
        "sys.argv = ['tools.issue160_local_rerun_batch', *sys.argv[1:]]; "
        "runpy.run_module('tools.issue160_local_rerun_batch', run_name='__main__')"
    )
    command = [sys.executable, "-c", child, *command[3:]]
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, "documented module command failed"
    value = gate.read_json(direct)
    assert result.stdout.strip() == value["sha256"]
    assert value["payload"]["response_count"] == 2
    assert not result.stderr.strip()
    for item in published.items:
        assert item["response_input"][0]["note"] not in result.stdout
        assert item["response_input"][0]["note"] not in result.stderr
    # The actual module invocation must also refuse a wrong independent
    # manifest pin without leaving a partial output or exposing note text.
    refused = tmp_path / "refused.json"
    command[command.index("--batch-manifest-sha256") + 1] = "f"*64
    command[-1] = str(refused)
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=60)
    assert result.returncode == 2
    assert not refused.exists()
    assert not result.stdout
    assert result.stderr.strip() == "Private local rerun batch unavailable; no review conclusion."


@pytest.mark.parametrize("kind", ["file", "directory", "symlink", "unexpected"])
def test_declared_member_roster_rejects_nonregular_or_unexpected_response_members(tmp_path, kind):
    root = tmp_path / "responses"
    root.mkdir()
    target = root / "response-001.json"
    if kind == "file":
        gate.write_json(target, {"synthetic": True})
        assert batch._read_items(root, 1) == [{"synthetic": True}]
        return
    if kind == "directory":
        target.mkdir()
    elif kind == "symlink":
        outside = tmp_path / "outside.json"
        gate.write_json(outside, {"synthetic": True})
        try:
            target.symlink_to(outside)
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
    else:
        gate.write_json(target, {"synthetic": True})
        gate.write_json(root / "unrelated.json", {})
    with pytest.raises(ValueError):
        batch._read_items(root, 1)


def test_loose_read_actual_bytes_respect_aggregate_budget(tmp_path, monkeypatch):
    root = tmp_path / "responses"
    root.mkdir()
    for i in (1, 2):
        gate.write_json(root / ("response-%03d.json" % i), {"content": "x"*100})
    size = (root / "response-001.json").stat().st_size
    monkeypatch.setattr(batch, "MAX_INPUT_BYTES", 2*size - 1)
    original = bundle._read_regular
    limits = []

    def counted(path, limit):
        limits.append(limit)
        return original(path, limit)

    monkeypatch.setattr(bundle, "_read_regular", counted)
    with pytest.raises(ValueError, match="aggregate byte budget"):
        batch._read_items(root, 2)
    assert limits == []
    monkeypatch.setattr(batch, "MAX_INPUT_BYTES", 2*size)
    assert batch._read_items(root, 2) == [{"content": "x"*100}]*2
    assert limits == [2*size, size]


def test_prepared_read_actual_bytes_respect_aggregate_budget(tmp_path, monkeypatch):
    root = tmp_path / "prepared"
    root.mkdir()
    for i in (1, 2):
        gate.write_json(root / ("prepared-%03d.json" % i), {"content": "x"*100})
    size = (root / "prepared-001.json").stat().st_size
    monkeypatch.setattr(assembly, "MAX_PLAN_BYTES", 1)
    monkeypatch.setattr(batch, "MAX_INPUT_BYTES", 2*size - 2)
    original = bundle._read_regular
    limits = []

    def counted(path, limit):
        limits.append(limit)
        return original(path, limit)

    monkeypatch.setattr(bundle, "_read_regular", counted)
    with pytest.raises(ValueError, match="aggregate byte budget"):
        assembly._prepared(root, ["a"*64, "b"*64])
    assert limits == []
    monkeypatch.setattr(batch, "MAX_INPUT_BYTES", 2*size - 1)
    assert assembly._prepared(root, ["a"*64, "b"*64]) == [{"content": "x"*100}]*2
    assert limits == [2*size, size]



@pytest.mark.parametrize("kind", ["loose", "prepared"])
@pytest.mark.parametrize("mutation", ["grow", "shrink", "replace"])
def test_loose_and_prepared_budget_rechecked_after_metadata_preflight(tmp_path, monkeypatch, kind, mutation):
    # The complete initial metadata roster fits exactly. Change the second
    # member only after the first actual bounded read has succeeded.
    root = tmp_path / "input"
    root.mkdir()
    prefix = "response" if kind == "loose" else "prepared"
    value = {"content": "x"*100}
    for i in (1, 2):
        gate.write_json(root / ("%s-%03d.json" % (prefix, i)), value)
    victim = root / ("%s-002.json" % prefix)
    before = victim.read_bytes()
    size = len(before)
    assert (root / ("%s-001.json" % prefix)).stat().st_size == size
    if kind == "loose":
        monkeypatch.setattr(batch, "MAX_INPUT_BYTES", 2*size)
        read = lambda: batch._read_items(root, 2)
    else:
        monkeypatch.setattr(assembly, "MAX_PLAN_BYTES", 1)
        monkeypatch.setattr(batch, "MAX_INPUT_BYTES", 2*size - 1)
        read = lambda: assembly._prepared(root, ["a"*64, "b"*64])
    assert read() == [value, value]
    original = bundle._read_regular
    limits = []

    def interrupted(path, limit):
        limits.append(limit)
        data = original(path, limit)
        if len(limits) == 1:
            if mutation == "grow":
                victim.write_bytes(before + b" ")
            elif mutation == "shrink":
                victim.write_bytes(before.replace(b"x"*100, b"x"*99))
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(before)
                replacement.replace(victim)
        return data

    monkeypatch.setattr(bundle, "_read_regular", interrupted)
    diagnostic = "member size or type refused" if mutation == "grow" else "directory changed during read"
    with pytest.raises(gate.GateError, match=diagnostic):
        read()
    assert limits == [2*size, size]


def test_invalid_directory_member_is_rejected_without_opening_retained_json(tmp_path, monkeypatch):
    root = tmp_path / "batch"
    root.mkdir()
    (root / assembly.RESPONSES).mkdir()
    gate.write_json(root / assembly.PLAN, {})
    gate.write_json(root / assembly.MANIFEST, {})
    gate.write_json(root / "unrelated.json", {})
    monkeypatch.setattr(bundle, "_read_regular", lambda *a, **k: pytest.fail("unexpected roster opened JSON"))
    with pytest.raises(ValueError):
        assembly.read(root, "a"*64, authorized=True)
