"""Private cross-PR review exports: exact custody, safe CSV and native replay."""
import copy
import csv
import hashlib
import io
import subprocess
import sys

import pytest

from tools import issue160_cross_pr_review_directory as directory
from tools import issue160_cross_pr_review_worklist as worklist
from tools import issue160_cross_pr_source_handoff as handoff
from tools import issue160_dependency_branch_audit as audit
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_cross_pr_review_worklist import inputs
from tests_unit.test_issue160_cross_pr_source_handoff import scenario
from tests_unit.test_issue160_dependency_branch_audit import commit, git, put


def csv_rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def test_native_private_directory_matches_canonical_worklist(scenario, tmp_path):
    args = inputs(scenario)
    manifest, files = directory.build(*args, authorized=True)
    p = manifest["payload"]
    value = gate.open_envelope(worklist.capture(*args, authorized=True),
                               worklist.SCHEMA, p["worklist_sha256"])
    assert p["csv_row_counts"] == {
        directory.BRANCHES: 4, directory.PROPOSALS: 8, directory.DELTAS: 3, directory.LINKS: 3}
    assert p["worklist_sha256"] == worklist.capture(*args, authorized=True)["sha256"]
    assert value["candidate_delta_outside_all_proposals_count"] == 1
    assert set(files) == set(directory.LIMITS)
    assert all(not p[k] for k in directory.FLAGS)
    for name in directory.HEADERS:
        rows = csv_rows(files[name])
        assert len(rows) == p["csv_row_counts"][name]
        assert list(rows[0]) == list(directory.HEADERS[name])
    branches = csv_rows(files[directory.BRANCHES])
    assert [row["dependency_pr"] for row in branches] == ["1", "2", "4", "168"]
    proposals = csv_rows(files[directory.PROPOSALS])
    common = next(row for row in proposals if row["dependency_pr"] == "1" and row["path"] == "common.py")
    assert common["previous_candidate_state"] == "matches_proposal"
    assert common["current_candidate_state"] == "matches_fork_base"
    assert common["previous_path_task_id"] == "Not observed"
    assert common["current_path_task_id"] != "Not observed"
    assert common["historical_resolution_transferred"] == "no"
    changes = {row["path"]: row for row in csv_rows(files[directory.DELTAS])}
    assert changes["additional.py"]["outside_all_declared_proposals"] == "yes"
    assert changes["common.py"]["proposal_reference_count"] == "2"
    links = csv_rows(files[directory.LINKS])
    assert {row["dependency_pr"] for row in links if row["path"] == "common.py"} == {"1", "168"}
    target = tmp_path / "review"
    published = directory.prepare(target, *args, authorized=True)
    assert published == manifest
    assert {path.name: path.read_bytes() for path in target.iterdir()} == files
    assert directory.verify(target, manifest["sha256"], *args, authorized=True) == manifest
    assert git(scenario[0], "status", "--porcelain") == ""


def test_formula_like_paths_are_safe_in_csv_and_exact_in_json(scenario):
    root, old, new = scenario
    new = copy.deepcopy(new)
    git(root, "checkout", "-b", "formula", new["candidate_commit"])
    name = "=SUM(1,2).txt"
    put(root, name, "synthetic path only\n")
    new["candidate_commit"] = commit(root, "formula-like path")
    args = inputs((root, old, new))
    manifest, files = directory.build(*args, authorized=True)
    rows = csv_rows(files[directory.DELTAS])
    assert any(row["path"] == "'" + name for row in rows)
    canonical = worklist.capture(*args, authorized=True)
    assert any(row["path"] == name for row in canonical["payload"]["candidate_changes"])
    assert manifest["payload"]["csv_is_canonical_source_evidence"] is False


def test_empty_delta_csv_retains_header(scenario):
    root, old, new = scenario
    new = copy.deepcopy(new)
    new["candidate_commit"] = old["candidate_commit"]
    manifest, files = directory.build(*inputs((root, old, new)), authorized=True)
    assert manifest["payload"]["csv_row_counts"][directory.DELTAS] == 0
    assert manifest["payload"]["csv_row_counts"][directory.LINKS] == 0
    assert csv_rows(files[directory.DELTAS]) == []
    assert csv_rows(files[directory.LINKS]) == []
    assert len(files[directory.DELTAS]) > 0


def test_custody_is_not_native_replay(scenario, tmp_path, monkeypatch):
    args = inputs(scenario)
    target = tmp_path / "review"
    value = directory.prepare(target, *args, authorized=True)
    def unexpected(*a, **k):
        pytest.fail("custody inspection must not invoke native capture")
    monkeypatch.setattr(worklist, "capture", unexpected)
    receipt = directory.inspect_custody(target, value["sha256"], authorized=True)
    p = receipt["payload"]
    assert p["retained_bytes_match"] and not p["native_git_replayed"]
    assert p["member_count"] == len(directory.LIMITS)-1
    assert all(not p[k] for k in directory.FLAGS)
    with pytest.raises(gate.GateError):
        directory.inspect_custody(target, value["sha256"], authorized=1)


@pytest.mark.parametrize("kind", ["changed", "extra", "missing", "symlink", "noncanonical", "wrong_pin"])
def test_corrupt_custody_fails_before_native_replay(scenario, tmp_path, monkeypatch, kind):
    args = inputs(scenario)
    target = tmp_path / "review"
    value = directory.prepare(target, *args, authorized=True)
    pin = value["sha256"]
    if kind == "changed":
        member = target / directory.BRANCHES
        member.write_bytes(member.read_bytes() + b"\n")
    elif kind == "extra":
        (target / "uncommitted.txt").write_text("extra")
    elif kind == "missing":
        (target / directory.PROPOSALS).unlink()
    elif kind == "symlink":
        member = target / directory.DELTAS
        alternate = tmp_path / "alternate.csv"
        alternate.write_bytes(member.read_bytes())
        member.unlink()
        member.symlink_to(alternate)
    elif kind == "noncanonical":
        member = target / directory.MANIFEST
        member.write_bytes(member.read_bytes() + b"\n")
    else:
        pin = "0" * 64
    def unexpected(*a, **k):
        pytest.fail("invalid custody must not invoke native capture")
    monkeypatch.setattr(worklist, "capture", unexpected)
    with pytest.raises(gate.GateError):
        directory.verify(target, pin, *args, authorized=True)


def test_resealed_changed_csv_can_match_custody_but_not_native_replay(scenario, tmp_path):
    args = inputs(scenario)
    target = tmp_path / "review"
    value = directory.prepare(target, *args, authorized=True)
    member = target / directory.BRANCHES
    data = member.read_bytes().replace(b'"retained"', b'"altered"', 1)
    member.write_bytes(data)
    p = copy.deepcopy(value["payload"])
    for row in p["members"]:
        if row["name"] == directory.BRANCHES:
            row["size_bytes"] = len(data)
            row["sha256"] = hashlib.sha256(data).hexdigest()
    forged = gate.seal(directory.SCHEMA, p)
    (target / directory.MANIFEST).write_bytes(directory._json(forged))
    # A new matching pin attests only byte custody, not native content.
    receipt = directory.inspect_custody(target, forged["sha256"], authorized=True)
    assert not receipt["payload"]["native_git_replayed"]
    with pytest.raises(gate.GateError, match="does not reproduce"):
        directory.verify(target, forged["sha256"], *args, authorized=True)
    with pytest.raises(gate.GateError):
        directory.verify(target, value["sha256"], *args, authorized=True)


def test_exclusive_publication_protects_existing_paths(scenario, tmp_path):
    args = inputs(scenario)
    target = tmp_path / "review"
    target.mkdir()
    with pytest.raises(gate.GateError):
        directory.prepare(target, *args, authorized=True)
    assert list(target.iterdir()) == []
    with pytest.raises(gate.GateError):
        directory.prepare(scenario[0] / "unsafe", *args, authorized=True)
    assert not (scenario[0] / "unsafe").exists()
    with pytest.raises(gate.GateError):
        directory.prepare(tmp_path / "unapproved", *args, authorized=False)
    assert not (tmp_path / "unapproved").exists()


def test_interrupted_publication_has_no_completion_manifest(scenario, tmp_path, monkeypatch):
    target = tmp_path / "review"
    def fail(*a, **k):
        raise OSError("synthetic write failure")
    monkeypatch.setattr(directory.bundle, "_write_private", fail)
    with pytest.raises(OSError):
        directory.prepare(target, *inputs(scenario), authorized=True)
    assert target.is_dir()
    assert not (target / directory.MANIFEST).exists()
    with pytest.raises(gate.GateError):
        directory.inspect_custody(target, "0" * 64, authorized=True)


def test_cli_native_directory_roundtrip(scenario, tmp_path):
    value, pin, root, old, old_pin, new, new_pin = inputs(scenario)
    paths = [tmp_path / name for name in ("handoff.json", "old.json", "new.json")]
    for path, obj in zip(paths, (value, old, new)):
        gate.write_json(path, obj)
    target = tmp_path / "review"
    common = ["--repository", str(root), "--handoff", str(paths[0]), "--handoff-sha256", pin,
              "--previous-roster", str(paths[1]), "--previous-roster-sha256", old_pin,
              "--current-roster", str(paths[2]), "--current-roster-sha256", new_pin,
              "--directory", str(target)]
    def run(action, *extra):
        return subprocess.run([sys.executable, "-m", "tools.issue160_cross_pr_review_directory",
                               action, *common, *extra], capture_output=True, text=True, check=False)
    assert run("prepare").returncode == 2
    assert not target.exists()
    first = run("prepare", "--confirm-private-custody")
    assert first.returncode == 0, first.stderr
    digest = first.stdout.strip()
    assert digest == gate.read_json(target / directory.MANIFEST)["sha256"]
    assert run("prepare", "--confirm-private-custody").returncode == 2
    assert run("verify", "--confirm-private-custody").returncode == 2
    second = run("verify", "--confirm-private-custody", "--manifest-sha256", digest)
    assert second.returncode == 0, second.stderr
    assert second.stdout.strip() == digest


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement"])
def test_cross_pr_custody_refuses_mutation_after_last_read(scenario, tmp_path, monkeypatch, kind):
    manifest, files = directory.build(*inputs(scenario), authorized=True)
    root = tmp_path / "review"
    root.mkdir()
    for name, raw in files.items():
        (root / name).write_bytes(raw)
    original = directory.bundle._read_regular
    reads = []

    def mutate(path, maximum):
        raw = original(path, maximum)
        reads.append(path)
        if len(reads) == len(files):
            victim = root / directory.MANIFEST
            if kind == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif kind == "removed":
                victim.unlink()
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return raw

    monkeypatch.setattr(directory.bundle, "_read_regular", mutate)
    with pytest.raises(gate.GateError):
        directory.inspect_custody(root, manifest["sha256"], authorized=True)
    assert len(reads) == len(files)


@pytest.mark.parametrize("kind", ["changed_member_size", "aggregate"])
def test_manifest_directory_preflight_refuses_before_payload_reads(scenario, tmp_path, monkeypatch, kind):
    value, files = directory.build(*inputs(scenario), authorized=True)
    root = tmp_path / "review"
    root.mkdir()
    for name, raw in files.items():
        (root / name).write_bytes(raw)
    manifest_name = directory.MANIFEST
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
