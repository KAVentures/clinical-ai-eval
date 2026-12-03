"""Operator-level acceptance for consuming a published private batch directory.

All evidence is synthetic. The test exercises the actual CLI and native
canonical replay; transport integrity never implies journal acceptance.
"""
import copy
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import issue160_integration_gate as gate
from tools import issue160_local_rerun_batch as batch
from tools import issue160_local_rerun_batch_directory as assembly
from tools import issue160_native_changed_test_evidence as changed
from tools import issue160_private_combined_replay as bundle
from tools import issue160_private_review_directory as directory
from tools import issue160_private_review_notes as notes
from tests_unit.test_issue160_combined_candidate_evidence import prepared, reseal
from tests_unit.test_issue160_citation_traceability import graph, git
from tests_unit.test_issue160_native_changed_test_evidence import ready
from tests_unit.test_issue160_local_rerun_handoff import bound
from tests_unit.test_issue160_local_rerun_batch_directory import prepared_batch
from tests_unit.test_issue160_private_review_notes import cli_files


@pytest.fixture
def operator(prepared_batch, bound, tmp_path):
    inputs, items = prepared_batch
    journal, jp, report, rp, _, _ = inputs
    root = tmp_path / "published-batch"
    manifest = assembly.publish(root, *inputs, authorized=True)
    _, plan, retained = assembly.read(root, manifest["sha256"], authorized=True)
    assert retained == items
    native = (bound[-1][-1], bound[-1][2], bound[-1][0])
    flags, events_dir = cli_files(native, tmp_path, bound[-1][4])
    archives = tmp_path / "archives"
    archives.mkdir()
    for version, raw in bound[13].items():
        (archives / ("pytest-" + version + ".zip")).write_bytes(raw)
    flags += ["--archives", str(archives)]
    for name, value, pin in (("journal", journal, jp), ("changed-test-report", report, rp)):
        path = tmp_path / (name + ".json")
        gate.write_json(path, value)
        flags += ["--" + name, str(path), "--" + name + "-sha256", pin]
    published = ["--input-directory", str(root), "--input-manifest-sha256", manifest["sha256"]]
    explicit = ["--batch-plan", str(root / assembly.PLAN), "--batch-plan-sha256", plan["sha256"],
                "--responses", str(root / assembly.RESPONSES)]
    return SimpleNamespace(root=root, manifest=manifest, plan=plan, items=items, flags=flags,
                           published=published, explicit=explicit, journal=journal, report=report,
                           events_dir=events_dir, native=bound[-1], archives=archives)


def invoke(operator, action, flags, output, *extra):
    return batch.main([action, *operator.flags, *flags, *extra, "--output", str(output)])


def files(root):
    return {str(path.relative_to(root)): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def test_published_input_produces_exact_same_canonical_proposal_as_explicit(operator, tmp_path, capsys):
    before = files(operator.root)
    old_events = files(operator.events_dir)
    a, b = tmp_path / "published.json", tmp_path / "explicit.json"
    assert invoke(operator, "capture", operator.published, a) == 0
    assert invoke(operator, "capture", operator.explicit, b) == 0
    left, right = gate.read_json(a), gate.read_json(b)
    assert left == right
    assert a.read_bytes() == b.read_bytes()
    assert left["payload"]["response_count"] == 2
    assert left["payload"]["local_batch_plan_sha256"] == operator.plan["sha256"]
    assert left["payload"]["closed_task_count"] == 0
    assert capsys.readouterr().out.splitlines()[-2:] == [left["sha256"], left["sha256"]]
    assert files(operator.root) == before
    assert files(operator.events_dir) == old_events
    assert git(operator.native[-1][0], "status", "--porcelain") == ""


def test_published_directory_acceptance_roundtrip_uses_existing_canonical_snapshot(operator, tmp_path):
    before = files(operator.root)
    old = files(operator.events_dir)
    proposed = tmp_path / "proposal.json"
    assert invoke(operator, "capture", operator.published, proposed) == 0
    value = gate.read_json(proposed)
    args = ["--proposal", str(proposed), "--proposal-sha256", value["sha256"]]
    verified = tmp_path / "verified.json"
    assert invoke(operator, "verify", operator.published, verified, *args) == 0
    assert gate.read_json(verified) == value
    candidate = tmp_path / "candidate"
    args += ["--candidate-directory", str(candidate)]
    receipt_path = tmp_path / "snapshot.json"
    assert invoke(operator, "prepare-snapshot", operator.published, receipt_path, *args) == 0
    receipt = gate.read_json(receipt_path)
    ordinary = value["payload"]["ordinary_batch_proposal"]["payload"]
    assert notes._read_events(candidate, receipt["payload"]["event_sha256"]) == ordinary["proposed_events"]
    assert receipt["payload"]["event_count"] == 2
    assert receipt["payload"]["preserved_event_count"] == 0
    assert receipt["payload"]["candidate_journal"]["payload"]["closed_task_count"] == 0
    checked = tmp_path / "snapshot-checked.json"
    assert invoke(operator, "verify-snapshot", operator.published, checked, *args,
                  "--snapshot", str(receipt_path), "--snapshot-sha256", receipt["sha256"]) == 0
    assert gate.read_json(checked) == receipt
    assert files(operator.root) == before
    assert files(operator.events_dir) == old
    assert invoke(operator, "prepare-snapshot", operator.published, tmp_path / "again.json", *args) == 2


@pytest.mark.parametrize("kind", ["both", "partial-published", "partial-explicit", "empty",
                                  "invalid-manifest-pin", "invalid-plan-pin"])
def test_mode_preflight_before_reading_any_native_inputs(operator, monkeypatch, tmp_path, kind):
    if kind == "both":
        flags = operator.published + operator.explicit
    elif kind == "partial-published":
        flags = operator.published[:2]
    elif kind == "partial-explicit":
        flags = operator.explicit[:4]
    elif kind == "empty":
        flags = []
    elif kind == "invalid-manifest-pin":
        flags = operator.published[:-1] + ["HEAD"]
    else:
        flags = operator.explicit[:3] + ["HEAD"] + operator.explicit[4:]
    monkeypatch.setattr(gate, "read_json", lambda *a: pytest.fail("invalid input mode read native JSON"))
    output = tmp_path / "invalid.json"
    assert invoke(operator, "capture", flags, output) == 2
    assert not output.exists()


@pytest.mark.parametrize("kind", ["manifest-pin", "plan-bytes", "response-bytes", "manifest-bytes",
                                  "extra-member", "missing-member", "symlink", "wrong-root"])
def test_manifest_integrity_checked_at_actual_native_invocation(operator, monkeypatch, tmp_path, kind):
    flags = list(operator.published)
    if kind == "manifest-pin":
        flags[-1] = "f"*64
    elif kind == "plan-bytes":
        path = operator.root / assembly.PLAN
        path.write_bytes(path.read_bytes() + b" ")
    elif kind == "response-bytes":
        path = operator.root / assembly.RESPONSES / "response-001.json"
        path.write_bytes(path.read_bytes() + b" ")
    elif kind == "manifest-bytes":
        path = operator.root / assembly.MANIFEST
        path.write_bytes(path.read_bytes() + b" ")
    elif kind == "extra-member":
        (operator.root / "unrelated.json").write_text("{}")
    elif kind == "missing-member":
        (operator.root / assembly.RESPONSES / "response-002.json").unlink()
    elif kind == "symlink":
        path = operator.root / assembly.RESPONSES / "response-002.json"
        path.unlink()
        try:
            path.symlink_to(operator.root / assembly.RESPONSES / "response-001.json")
        except (OSError, NotImplementedError):
            pytest.skip("symlink support required")
    else:
        flags[1] = str(operator.root / assembly.RESPONSES)
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("invalid custody reached native replay"))
    monkeypatch.setattr(batch, "capture", lambda *a, **k: pytest.fail("invalid custody reached batch"))
    output = tmp_path / "invalid.json"
    assert invoke(operator, "capture", flags, output) == 2
    assert not output.exists()


@pytest.mark.parametrize("member", ["root", "responses"])
def test_published_mode_protects_complete_directory_not_just_response_files(operator, monkeypatch, member):
    root = operator.root if member == "root" else operator.root / assembly.RESPONSES
    before = files(operator.root)
    monkeypatch.setattr(assembly, "read", lambda *a, **k: pytest.fail("unsafe output reached input read"))
    assert invoke(operator, "capture", operator.published, root / "forbidden.json") == 2
    assert files(operator.root) == before


def test_published_candidate_directory_cannot_overlap_original_inputs(operator, tmp_path, monkeypatch):
    prior = files(operator.root)
    target = tmp_path / "snapshot.json"
    monkeypatch.setattr(assembly, "read", lambda *a, **k: pytest.fail("unsafe candidate reached input read"))
    args = ["--proposal", str(tmp_path / "missing.json"), "--proposal-sha256", "a"*64]
    for root in (operator.root, operator.root / assembly.RESPONSES, operator.events_dir, operator.archives):
        candidate = root / "forbidden-candidate"
        assert invoke(operator, "prepare-snapshot", operator.published, target, *args,
                      "--candidate-directory", str(candidate)) == 2
        assert not candidate.exists()
    assert not target.exists()
    assert files(operator.root) == prior


def test_published_snapshot_receipt_cannot_be_candidate_path(operator, tmp_path, monkeypatch):
    path = tmp_path / "candidate"
    monkeypatch.setattr(assembly, "read", lambda *a, **k: pytest.fail("unsafe candidate reached input read"))
    assert invoke(operator, "prepare-snapshot", operator.published, path,
                  "--proposal", str(tmp_path / "missing.json"), "--proposal-sha256", "a"*64,
                  "--candidate-directory", str(path)) == 2
    assert not path.exists()


def test_directory_member_enumeration_is_fail_fast(tmp_path, monkeypatch):
    root = tmp_path / "directory"
    root.mkdir()
    original = Path.iterdir

    def unexpected_then_fail(self):
        if self == root:
            yield root / "unrelated"
            pytest.fail("enumerated beyond an unexpected member")
        else:
            yield from original(self)

    monkeypatch.setattr(Path, "iterdir", unexpected_then_fail)
    with pytest.raises(ValueError, match="unexpected"):
        assembly._exact_members(root, ["manifest.json"], "unexpected roster")


def test_published_directory_does_not_bypass_original_report_pin(operator, tmp_path, monkeypatch):
    flags = list(operator.flags)
    index = flags.index("--changed-test-report-sha256") + 1
    flags[index] = "f"*64
    monkeypatch.setattr(changed, "verify", lambda *a, **k: pytest.fail("wrong report reached native replay"))
    target = tmp_path / "wrong-report.json"
    assert batch.main(["capture", *flags, *operator.published, "--output", str(target)]) == 2
    assert not target.exists()
