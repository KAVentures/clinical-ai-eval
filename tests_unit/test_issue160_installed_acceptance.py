"""Local orchestration tests; no actual clinical package or hospital claims."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import types

import pytest

from tools import issue160_installed_acceptance as runner
from tools import issue160_integration_gate as gate


def sealed(schema, payload):
    return {"schema": schema, "payload": payload,
            "sha256": hashlib.sha256(schema.encode("ascii") + b"\x00" + gate.canonical(payload)).hexdigest()}


def native_fixture(stage):
    if stage == "hospital-launch":
        return copy.deepcopy(runner.HOSPITAL)
    if stage == "native-mcp":
        return {**runner.MCP, "n_verified_packages": 2}
    common = {"fixture_kind": "synthetic_disposable_native_workspace", "all_checks_passed": True,
              "native_accounts_and_database_exercised": True, "native_router_mounted_and_http_tested": False,
              "network_model_execution_performed": False, "real_clinical_data_used": False,
              "bytewise_deterministic_replay_claimed": False, "clinical_validation": False,
              "decision_grade": False, "deployment_authorized": False}
    if stage == "protected-handoff":
        return sealed(runner.HANDOFF_SCHEMA, {**common, "actual_institutional_security_acceptance": False,
            "checks": [{"check_id": name, "passed": True} for name in runner.HANDOFF_CHECKS]})
    preset = stage[len("federation-"):]
    counts = dict(zip(("site_receipt_not_received", "review_missing", "adverse_or_unresolved_review",
                       "two_favorable_attestations"), {"complete": (0, 0, 0, 3),
        "missing_and_revoked": (1, 0, 1, 1), "source_discrepancy": (0, 0, 1, 2),
        "missing_review": (0, 1, 0, 2)}[preset]))
    releases = {"released_registered_frame": 1, "withheld_unreconciled_frame": 1,
                "not_received" if preset == "missing_and_revoked" else "suppressed_small_cells": 1}
    return sealed(runner.FEDERATION_SCHEMA, {**common, "preset": preset,
        "actual_hospital_it_acceptance": False, "trusted_external_time_verified": False,
        "native_final_association_state": "acknowledged_metadata_only" if preset == "complete" else "withdrawn",
        "native_withdrawal_performed": preset != "complete", "native_registrations": 1,
        "native_report_admissions": 1, "native_withdrawals": int(preset != "complete"),
        "checks": [{"check_id": name, "passed": True} for name in runner.FEDERATION_CHECKS],
        "site_release_counts": releases, "custody_review_state_counts": counts})


@pytest.mark.parametrize("stage", runner.STAGES)
def test_exact_receipt(stage):
    raw = gate.canonical(native_fixture(stage))
    assert runner.receipt_digest(stage, raw) == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize("stage", runner.STAGES)
@pytest.mark.parametrize("mutation", ["extra", "missing", "wrong_type", "authority", "wrong_schema"])
def test_resealed_overclaiming_or_malformed_receipt(stage, mutation):
    doc = native_fixture(stage)
    payload = doc.get("payload", doc)
    if mutation == "extra":
        payload["private_text"] = "PRIVATE"
    elif mutation == "missing":
        payload.pop(next(iter(payload)))
    elif mutation == "wrong_type":
        field = next(k for k, v in payload.items() if v is False)
        payload[field] = 0
    elif mutation == "authority":
        field = next(k for k, v in payload.items() if v is False)
        payload[field] = True
    else:
        doc["schema"] = "unexpected"
    if "payload" in doc:
        doc = sealed(doc["schema"], payload)
    with pytest.raises(gate.GateError):
        runner.receipt_digest(stage, gate.canonical(doc))


@pytest.mark.parametrize("stage", runner.STAGES[2:])
@pytest.mark.parametrize("mutation", ["duplicate", "wrong_order", "bool_as_int", "missing", "wrong_name", "false"])
def test_exact_native_check_roster(stage, mutation):
    doc = native_fixture(stage)
    rows = doc["payload"]["checks"]
    if mutation == "duplicate":
        rows[-1] = rows[0]
    elif mutation == "wrong_order":
        rows.reverse()
    elif mutation == "bool_as_int":
        rows[0]["passed"] = 1
    elif mutation == "missing":
        rows.pop()
    elif mutation == "wrong_name":
        rows[0]["check_id"] = "invented"
    else:
        rows[0]["passed"] = False
    forged = sealed(doc["schema"], doc["payload"])
    with pytest.raises(gate.GateError):
        runner.receipt_digest(stage, gate.canonical(forged))


@pytest.mark.parametrize("stage", runner.STAGES[3:])
@pytest.mark.parametrize("mutation", ["wrong_preset", "wrong_release_category", "wrong_review_category",
                                      "wrong_total", "wrong_withdrawal", "bool_count", "wrong_pin"])
def test_exact_federation_state(stage, mutation):
    doc = native_fixture(stage)
    p = doc["payload"]
    if mutation == "wrong_preset":
        p["preset"] = "missing_review" if p["preset"] != "missing_review" else "complete"
    elif mutation == "wrong_release_category":
        p["site_release_counts"]["invented"] = p["site_release_counts"].pop("released_registered_frame")
    elif mutation == "wrong_review_category":
        p["custody_review_state_counts"]["invented"] = p["custody_review_state_counts"].pop("review_missing")
    elif mutation == "wrong_total":
        p["custody_review_state_counts"]["review_missing"] += 1
    elif mutation == "wrong_withdrawal":
        p["native_withdrawal_performed"] = not p["native_withdrawal_performed"]
    elif mutation == "bool_count":
        p["native_registrations"] = True
    if mutation == "wrong_pin":
        doc["sha256"] = "0" * 64
    else:
        doc = sealed(doc["schema"], p)
    with pytest.raises(gate.GateError):
        runner.receipt_digest(stage, gate.canonical(doc))


@pytest.mark.parametrize("raw", [b"", b"{", b'{"x":1,"x":2}', b'{"x":NaN}', b"\xff", b"[]"])
def test_invalid_json(raw):
    with pytest.raises(gate.GateError):
        runner.receipt_digest("hospital-launch", raw)


@pytest.fixture
def fake_python(tmp_path):
    if os.name != "posix":
        pytest.skip("installed acceptance subprocess runner requires POSIX")
    # Real subprocesses using a deliberately synthetic executable. It emits
    # fixture receipts to test process orchestration, not package functionality.
    script = tmp_path / "fake-python"
    fixtures = {stage: native_fixture(stage) for stage in runner.STAGES}
    script.write_text("#!" + sys.executable + "\n" + '''import json, sys, os, time
assert sys.argv[1:3] == ["-I", "-m"]
assert "OPENAI_API_KEY" not in os.environ and "PYTHONPATH" not in os.environ
assert os.environ["HOME"] == os.getcwd()
fixtures = json.loads(''' + repr(json.dumps(fixtures)) + ''')
module = sys.argv[3]
if "hospital_launch" in module: stage = "hospital-launch"
elif "native_mcp" in module: stage = "native-mcp"
elif "institution_acceptance" in module: stage = "protected-handoff"
else: stage = "federation-" + sys.argv[sys.argv.index("--preset") + 1]
raw = json.dumps(fixtures[stage])
if "--output" in sys.argv:
    with open(sys.argv[sys.argv.index("--output") + 1], "x") as f: f.write(raw)
else: print(raw)
''')
    script.chmod(0o700)
    return script


@pytest.mark.parametrize("stage", runner.STAGES)
def test_actual_subprocess_stage_execution(fake_python, tmp_path, stage, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-secret-never-inherited")
    monkeypatch.setenv("PYTHONPATH", "/untrusted")
    root = tmp_path / "work"
    root.mkdir()
    result = runner._execute(fake_python, stage, 10, root)
    assert result["state"] == "passed" and result["exit_code"] == 0
    gate._digest(result["receipt_sha256"])
    assert "synthetic-secret" not in json.dumps(result)


@pytest.mark.parametrize("code,expected", [("exit 9", "nonzero_exit"), ("exit 0", "invalid_receipt"),
                                         ("sleep 30", "timeout"), ("echo '{}'", "invalid_receipt")])
def test_actual_subprocess_failure_states(tmp_path, code, expected):
    if os.name != "posix":
        pytest.skip("installed acceptance subprocess runner requires POSIX")
    script = tmp_path / "fake-python"
    script.write_text("#!/bin/sh\n" + code + "\n")
    script.chmod(0o700)
    root = tmp_path / "work"
    root.mkdir()
    result = runner._execute(script, "protected-handoff", 1, root)
    assert result["state"] == expected and result["receipt_sha256"] is None


def fake_bundle(monkeypatch, tmp_path, fake_python, *, source="1" * 40, signing=True):
    calls = []
    def verify(bundle, pin):
        calls.append("verify")
        return {"source_commit": source, "version": "0.1.0",
                "wheels": {"fixture.whl": {"name": "cryptography" if signing else "other"}}}
    def check_install(bundle, pin, installed):
        calls.append("check_install")
        return {"source_commit": source, "rechecked": True}
    monkeypatch.setitem(sys.modules, "tools.offline_release", types.SimpleNamespace(
        verify=verify, check_install=check_install))
    import tools
    monkeypatch.setattr(tools, "offline_release", sys.modules["tools.offline_release"], raising=False)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    installed = tmp_path / "installed"
    bindir = installed / "venv" / "bin"
    bindir.mkdir(parents=True)
    (bindir / "python").symlink_to(fake_python)
    return bundle, installed, calls


def test_end_to_end_runner_and_pin_validation(fake_python, tmp_path, monkeypatch):
    bundle, installed, calls = fake_bundle(monkeypatch, tmp_path, fake_python)
    report = runner.run(bundle, "2" * 64, installed, "1" * 40, 10, confirmed=True)
    p = runner.validate(report, report["sha256"])
    assert calls == ["verify", "check_install"]
    assert p["all_synthetic_stages_passed"] and len(p["stages"]) == len(runner.STAGES)
    assert all(p[k] is False for k in runner.FLAGS)
    assert "fixture.whl" not in json.dumps(report)
    with pytest.raises(gate.GateError):
        runner.validate(report, "0" * 64)
    for change in (lambda x: x["stages"].reverse(), lambda x: x["stages"].pop(),
                   lambda x: x["stages"][0].update(exit_code=False),
                   lambda x: x.update(clinical_validation=True),
                   lambda x: x.update(all_synthetic_stages_passed=False),
                   lambda x: x["stages"][0].update(state="timeout")):
        payload = copy.deepcopy(p)
        change(payload)
        forged = gate.seal(runner.SCHEMA, payload)
        with pytest.raises(gate.GateError):
            runner.validate(forged, forged["sha256"])


@pytest.mark.parametrize("signing,source,confirm", [(False, "1" * 40, True),
    (True, "3" * 40, True), (True, "1" * 40, False)])
def test_preexecution_approval_source_and_signing_gates(fake_python, tmp_path, monkeypatch, signing, source, confirm):
    bundle, installed, calls = fake_bundle(monkeypatch, tmp_path, fake_python, signing=signing)
    with pytest.raises(gate.GateError):
        runner.run(bundle, "2" * 64, installed, source, 10, confirmed=confirm)
    assert "check_install" not in calls


def test_retention_replays_original_validated_bytes(fake_python, tmp_path, monkeypatch):
    bundle, installed, calls = fake_bundle(monkeypatch, tmp_path, fake_python)
    directory = tmp_path / "retained"
    report = runner.run(bundle, "2" * 64, installed, "1" * 40, 10, confirmed=True,
                        receipt_directory=directory)
    payload = runner.validate(report, report["sha256"])
    assert sorted(p.name for p in directory.iterdir()) == sorted(s + ".json" for s in runner.STAGES)
    for row in payload["stages"]:
        raw = (directory / (row["stage"] + ".json")).read_bytes()
        assert runner.receipt_digest(row["stage"], raw) == row["receipt_sha256"]
    assert directory.stat().st_mode & 0o777 == 0o700
    assert calls == ["verify", "check_install"]
    with pytest.raises(gate.GateError):
        runner.run(bundle, "2" * 64, installed, "1" * 40, 10, confirmed=True,
                   receipt_directory=directory)


def test_failed_stage_retains_no_receipt(tmp_path):
    if os.name != "posix":
        pytest.skip("POSIX subprocess runner required")
    script = tmp_path / "fake-python"
    script.write_text("#!/bin/sh\nexit 9\n")
    script.chmod(0o700)
    work, retained = tmp_path / "work", tmp_path / "retained"
    work.mkdir()
    retained.mkdir()
    result = runner._execute(script, "protected-handoff", 1, work, retained)
    assert result["state"] == "nonzero_exit"
    assert list(retained.iterdir()) == []


def test_receipt_write_is_exclusive(tmp_path):
    raw = gate.canonical(native_fixture("hospital-launch"))
    runner._retain_receipt(tmp_path, "hospital-launch", raw)
    with pytest.raises(FileExistsError):
        runner._retain_receipt(tmp_path, "hospital-launch", b"changed")
    assert (tmp_path / "hospital-launch.json").read_bytes() == raw
    assert sorted(p.name for p in tmp_path.iterdir()) == ["hospital-launch.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX subprocess runner")
@pytest.mark.parametrize("stage", ["hospital-launch", "protected-handoff"])
def test_stage_stdout_overflow_has_no_exit_or_receipt_authority(tmp_path, monkeypatch, stage):
    script = tmp_path / "fake-python"
    script.write_text("#!" + sys.executable + "\n"
                      "import sys,time\n"
                      "sys.stdout.buffer.write(b'x' * 1025)\n"
                      "sys.stdout.flush()\n"
                      "time.sleep(20)\n")
    script.chmod(0o700)
    work, retained = tmp_path / "work", tmp_path / "retained"
    work.mkdir()
    retained.mkdir()
    monkeypatch.setattr(runner, "MAX_OUTPUT", 1024)
    monkeypatch.setattr(runner, "MAX_STAGE_STDOUT", 1024)
    row = runner._execute(script, stage, 10, work, retained)
    assert row == runner._row(stage, "execution_error")
    assert list(retained.iterdir()) == []
    assert not (work / stage / "stdout").exists()
    assert not (work / stage / "stderr").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX subprocess runner")
def test_stage_discards_stderr_and_preserves_exact_stdout_receipt(tmp_path):
    raw = json.dumps(native_fixture("hospital-launch"), indent=2).encode("utf-8") + b"\n"
    script = tmp_path / "fake-python"
    script.write_text("#!" + sys.executable + "\nimport sys\n"
                      "sys.stderr.buffer.write(b'private diagnostic' * 200000)\n"
                      "sys.stdout.buffer.write(" + repr(raw) + ")\n")
    script.chmod(0o700)
    work, retained = tmp_path / "work", tmp_path / "retained"
    work.mkdir()
    retained.mkdir()
    row = runner._execute(script, "hospital-launch", 10, work, retained)
    assert row == runner._row("hospital-launch", "passed", code=0,
                              digest=runner.receipt_digest("hospital-launch", raw))
    assert (retained / "hospital-launch.json").read_bytes() == raw
    assert not (work / "hospital-launch" / "stderr").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX subprocess runner")
def test_successful_stage_terminates_descendant_with_closed_stdout(tmp_path):
    import time
    script = tmp_path / "fake-python"
    raw = json.dumps(native_fixture("hospital-launch")).encode("utf-8")
    child = "import time; from pathlib import Path; time.sleep(2); Path('leaked-child').touch()"
    script.write_text("#!" + sys.executable + "\nimport subprocess,sys\n"
                      "subprocess.Popen([sys.executable,'-c'," + repr(child) + "],"
                      "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
                      "sys.stdout.buffer.write(" + repr(raw) + ")\n")
    script.chmod(0o700)
    work = tmp_path / "work"
    work.mkdir()
    row = runner._execute(script, "hospital-launch", 10, work)
    assert row["state"] == "passed"
    time.sleep(2.2)
    assert not (work / "hospital-launch" / "leaked-child").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX subprocess runner")
def test_completed_stage_stops_descendant_retaining_stdout_and_keeps_receipt(tmp_path):
    import time
    script = tmp_path / "fake-python"
    raw = json.dumps(native_fixture("hospital-launch")).encode("utf-8")
    child = "import time; from pathlib import Path; time.sleep(2); Path('leaked-child').touch()"
    script.write_text("#!" + sys.executable + "\nimport subprocess,sys\n"
                      "subprocess.Popen([sys.executable,'-c'," + repr(child) + "])\n"
                      "sys.stdout.buffer.write(" + repr(raw) + ")\n")
    script.chmod(0o700)
    work, retained = tmp_path / "work", tmp_path / "retained"
    work.mkdir()
    retained.mkdir()
    row = runner._execute(script, "hospital-launch", 1, work, retained)
    assert row["state"] == "passed"
    assert (retained / "hospital-launch.json").read_bytes() == raw
    time.sleep(2.2)
    assert not (work / "hospital-launch" / "leaked-child").exists()
