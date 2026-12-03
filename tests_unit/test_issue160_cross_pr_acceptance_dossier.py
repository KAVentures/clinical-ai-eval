"""Private acceptance dossier custody is not proof of native replay."""
import copy
from types import SimpleNamespace

import pytest

from tools import issue160_cross_pr_acceptance_dossier as dossier
from tools import issue160_cross_pr_native_acceptance as native
from tools import issue160_cross_pr_provider_review as review
from tools import issue160_integration_gate as gate
from tools import issue160_private_combined_replay as bundle
from tests_unit.test_issue160_cross_pr_provider_review import ready, capture
from tests_unit.test_issue160_combined_candidate_evidence import prepared
from tests_unit.test_issue160_citation_traceability import graph


def fixture_data(ready):
    root, plan, plan_pin, native_plan, accepted, pair, old, new, left, right = ready
    result = capture(ready)
    docs = {
        dossier.NATIVE_PLAN: native_plan, dossier.ACCEPTANCE: accepted, dossier.HANDOFF: pair,
        dossier.PROVIDER_PLAN: plan, dossier.PROVIDER_REPORT: result,
    }
    for side, triple in (("previous", left), ("current", right)):
        for name, value in zip(("plan", "observation", "export"), triple):
            docs[side + "-provider-" + name + ".json"] = value
    data = {name: gate.canonical(value) + b"\n" for name, value in docs.items()}
    data.update({dossier.PREVIOUS_PACKAGE: old, dossier.CURRENT_PACKAGE: new})
    return root, data, plan_pin, result["sha256"]


@pytest.fixture
def retained(ready, tmp_path):
    root, data, plan_pin, report_pin = fixture_data(ready)
    directory = tmp_path / "private-dossier"
    directory.mkdir()
    for name, raw in data.items():
        (directory / name).write_bytes(raw)
    manifest = dossier.build(data, plan_pin, report_pin, authorized=True)
    return root, directory, manifest, manifest["sha256"], plan_pin, report_pin, data


def inputs(retained):
    return retained[:6]


def test_exact_dossier_byte_custody_and_native_replay(retained):
    root, directory, manifest, pin, plan_pin, report_pin, data = retained
    assert dossier.capture(directory, plan_pin, report_pin, authorized=True) == manifest
    p = manifest["payload"]
    assert p["private_custody_required"]
    assert p["encrypted_by_tool"] is False
    assert p["native_replay_performed"] is False
    assert [row["name"] for row in p["members"]] == list(dossier.NAMES)
    assert len(p["members"]) == len(data) == 13
    for row in p["members"]:
        raw = data[row["name"]]
        assert row["size_bytes"] == len(raw)
        assert row["sha256"] == bundle._sha(raw)
    receipt = dossier.inspect_custody(directory, manifest, pin, plan_pin, report_pin, authorized=True)
    assert receipt["payload"]["retained_bytes_match"]
    assert not receipt["payload"]["native_replay_performed"]
    value = dossier.replay(*inputs(retained), authorized=True)
    q = value["payload"]
    assert q["retained_provider_review_reproduced"] and q["native_replay_performed"]
    assert q["provider_review_sha256"] == report_pin
    assert q["previous_identity"] == p["previous_identity"]
    assert q["current_identity"] == p["current_identity"]
    assert q["no_reported_current_combined_or_provider_blockers"]
    assert q["closed_requirement_count"] == 0
    assert all(not q[key] for key in dossier.FLAGS)
    assert dossier.verify(value, value["sha256"], *inputs(retained), authorized=True) == value


def test_custody_inspection_never_invokes_native_replay(retained, monkeypatch):
    def unexpected(*a, **k):
        pytest.fail("byte custody invoked native evidence replay")
    monkeypatch.setattr(review, "verify", unexpected)
    _, directory, manifest, pin, plan_pin, report_pin, _ = retained
    value = dossier.inspect_custody(directory, manifest, pin, plan_pin, report_pin, authorized=True)
    assert not value["payload"]["native_replay_performed"]
    with pytest.raises(gate.GateError):
        dossier.inspect_custody(directory, manifest, pin, plan_pin, report_pin, authorized=1)


@pytest.mark.parametrize("kind", ["changed_bytes", "extra", "missing", "symlink",
                                  "wrong_manifest_pin", "wrong_plan_pin", "wrong_report_pin"])
def test_custody_corruption_refused_before_native_replay(retained, tmp_path, monkeypatch, kind):
    root, directory, manifest, pin, plan_pin, report_pin, _ = retained
    if kind == "changed_bytes":
        member = directory / dossier.CURRENT_PACKAGE
        member.write_bytes(member.read_bytes() + b"x")
    elif kind == "extra":
        (directory / "unexpected.json").write_text("{}")
    elif kind == "missing":
        (directory / dossier.NATIVE_PLAN).unlink()
    elif kind == "symlink":
        member = directory / dossier.PROVIDER_REPORT
        other = tmp_path / "other.json"
        other.write_bytes(member.read_bytes())
        member.unlink()
        member.symlink_to(other)
    elif kind == "wrong_manifest_pin":
        pin = "f"*64
    elif kind == "wrong_plan_pin":
        plan_pin = "f"*64
    else:
        report_pin = "f"*64
    monkeypatch.setattr(review, "verify", lambda *a, **k: pytest.fail("invalid custody replayed"))
    with pytest.raises(gate.GateError):
        dossier.replay(root, directory, manifest, pin, plan_pin, report_pin, authorized=True)


def test_different_json_bytes_require_different_manifest(retained):
    _, _, manifest, _, plan_pin, report_pin, data = retained
    new = dict(data)
    new[dossier.PROVIDER_PLAN] += b" "
    changed = dossier.build(new, plan_pin, report_pin, authorized=True)
    assert changed["sha256"] != manifest["sha256"]
    assert changed["payload"]["provider_review_plan_sha256"] == plan_pin
    assert changed["payload"]["provider_review_sha256"] == report_pin


def test_resealed_changed_provider_report_cannot_replace_independent_pin(retained):
    _, _, _, _, plan_pin, report_pin, data = retained
    new = dict(data)
    doc = bundle._json(data[dossier.PROVIDER_REPORT])
    forged = gate.seal(review.REPORT, dict(doc["payload"], current_blocker_count=999))
    new[dossier.PROVIDER_REPORT] = gate.canonical(forged) + b"\n"
    with pytest.raises(gate.GateError):
        dossier.build(new, plan_pin, report_pin, authorized=True)
    # A new independently pinned report may have byte-consistent custody,
    # but does not acquire native validity by being resealed.
    altered_manifest = dossier.build(new, plan_pin, forged["sha256"], authorized=True)
    assert not altered_manifest["payload"]["native_replay_performed"]


@pytest.mark.parametrize("kind", ["extra", "missing", "budget", "package_swap", "authority"])
def test_invalid_dossier_build_refused(retained, monkeypatch, kind):
    _, _, _, _, plan_pin, report_pin, data = retained
    new = dict(data)
    allowed = True
    if kind == "extra":
        new["extra.json"] = b"{}"
    elif kind == "missing":
        del new[dossier.CURRENT_PACKAGE]
    elif kind == "budget":
        monkeypatch.setattr(dossier, "MAX_BYTES", 1)
    elif kind == "package_swap":
        new[dossier.PREVIOUS_PACKAGE], new[dossier.CURRENT_PACKAGE] = (
            new[dossier.CURRENT_PACKAGE], new[dossier.PREVIOUS_PACKAGE])
    else:
        allowed = 1
    with pytest.raises(gate.GateError):
        dossier.build(new, plan_pin, report_pin, authorized=allowed)


@pytest.mark.parametrize("kind", ["authority", "order", "size", "digest", "scope"])
def test_resealed_manifest_cannot_hide_custody_changes(retained, kind):
    _, directory, manifest, _, plan_pin, report_pin, _ = retained
    p = copy.deepcopy(manifest["payload"])
    if kind == "authority":
        p["native_replay_performed"] = True
    elif kind == "order":
        p["members"].reverse()
    elif kind == "size":
        p["members"][0]["size_bytes"] += 1
    elif kind == "digest":
        p["members"][0]["sha256"] = "f"*64
    else:
        p["current_identity"]["pr_number"] = p["previous_identity"]["pr_number"]
    forged = gate.seal(dossier.MANIFEST, p)
    with pytest.raises(gate.GateError):
        dossier.inspect_custody(directory, forged, forged["sha256"], plan_pin, report_pin,
                                authorized=True)


def test_resealed_native_replay_is_not_an_independent_reproduction(retained):
    value = dossier.replay(*inputs(retained), authorized=True)
    forged = gate.seal(dossier.REPLAY, dict(value["payload"], current_blocker_count=999))
    with pytest.raises(gate.GateError, match="does not reproduce"):
        dossier.verify(forged, forged["sha256"], *inputs(retained), authorized=True)


def test_cli_manifest_inspect_replay_verify_roundtrip(retained, tmp_path, capsys):
    root, directory, manifest, pin, plan_pin, report_pin, _ = retained
    frozen, custody, report, replay = (
        tmp_path / name for name in ("manifest.json", "custody.json", "replay.json", "verified.json"))
    common = ["--repository", str(root), "--directory", str(directory),
              "--provider-plan-sha256", plan_pin, "--provider-report-sha256", report_pin]
    def run(action, target, *extra):
        code = dossier.main([action, *common, "--output", str(target), *extra])
        output = capsys.readouterr()
        return SimpleNamespace(returncode=code, stdout=output.out, stderr=output.err)
    assert run("capture", frozen).returncode == 2
    assert not frozen.exists()
    assert run("capture", directory / "unsafe.json", "--confirm-private-custody").returncode == 2
    first = run("capture", frozen, "--confirm-private-custody")
    assert first.returncode == 0, first.stderr
    assert first.stdout.strip() == pin
    assert gate.read_json(frozen) == manifest
    flags = ["--manifest", str(frozen), "--manifest-sha256", pin, "--confirm-private-custody"]
    second = run("inspect", custody, *flags)
    assert second.returncode == 0, second.stderr
    assert not gate.read_json(custody)["payload"]["native_replay_performed"]
    third = run("replay", report, *flags)
    assert third.returncode == 0, third.stderr
    assert run("replay", report, *flags).returncode == 2
    fourth = run("verify", replay, *flags, "--report", str(report), "--report-sha256", third.stdout.strip())
    assert fourth.returncode == 0, fourth.stderr
    assert replay.read_bytes() == report.read_bytes()
