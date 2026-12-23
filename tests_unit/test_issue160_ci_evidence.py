"""Synthetic CI custody tests; no actual GitHub runner attestation."""
import copy
import hashlib
import io
import subprocess
import zipfile

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate
from tools import issue160_installed_acceptance as acceptance
from tests_unit.test_issue160_installed_acceptance import native_fixture


def identity():
    return {"repository": "example/clinical", "repository_id": 13, "pr_number": 162,
            "head_sha": "1" * 40, "base_sha": "2" * 40, "checkout_sha": "3" * 40,
            "checkout_tree_sha": "4" * 40, "run_id": 51, "run_attempt": 2}


def receipt(i, failed=False):
    stages = [{"stage": s, "state": "passed", "exit_code": 0,
               "receipt_sha256": hashlib.sha256(gate.canonical(native_fixture(s))).hexdigest()}
              for s in acceptance.STAGES]
    if failed:
        stages[-1].update(state="timeout", exit_code=None, receipt_sha256=None)
    return gate.seal(acceptance.SCHEMA, {
        "release_id": "b" * 64, "source_commit": i["checkout_sha"], "version": "0.22.1",
        "stage_timeout_seconds": 300, "stages": stages, "all_synthetic_stages_passed": not failed,
        "approved_bundle_rechecked": True, **{k: False for k in acceptance.FLAGS},
    })


def native_receipts(report):
    return {row["stage"]: gate.canonical(native_fixture(row["stage"]))
            for row in report["payload"]["stages"] if row["state"] == "passed"}


def receipt_members(receipts):
    return [("receipts/" + name + ".json", raw) for name, raw in receipts.items()]


def archive(docs):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, doc in docs:
            z.writestr(name, doc if isinstance(doc, bytes) else gate.canonical(doc))
    return data.getvalue()


def bundle(failed=False):
    i = identity()
    plan = {"schema": ci.PLAN, "identity": i, "workflow_id": 23}
    run = {"id": i["run_id"], "run_attempt": i["run_attempt"], "workflow_id": 23,
           "head_sha": i["head_sha"], "repository": {"id": 13, "full_name": i["repository"]},
           "path": ci.WORKFLOW, "event": "pull_request", "status": "completed", "conclusion": "success",
           "pull_requests": [{"number": 162, "head": {"sha": i["head_sha"]},
                              "base": {"sha": i["base_sha"], "ref": "main", "repo": {"id": 13}}}]}
    rows = []
    for n, (name, steps) in enumerate(ci.REQUIRED_STEPS.items(), 1):
        rows.append({"id": n, "name": name, "run_id": 51, "run_attempt": 2,
                     "head_sha": i["head_sha"], "status": "completed", "conclusion": "success",
                     "steps": [{"number": k, "name": s, "status": "completed", "conclusion": "success"}
                               for k, s in enumerate(steps, 1)]})
    jobs = {"total_count": len(rows), "jobs": rows}
    report = receipt(i, failed)
    receipts = native_receipts(report)
    raw = archive([("manifest.json", ci.make_manifest(i, report, receipts)), ("report.json", report)]
                  + receipt_members(receipts))
    artifacts = {"total_count": 1, "artifacts": [
        {"id": 85, "name": ci.artifact_name(i), "expired": False,
         "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
         "workflow_run": {"id": 51, "repository_id": 13, "head_sha": i["head_sha"]}}]}
    return [plan, ci.pin_plan(plan), run, jobs, artifacts, raw]


def assess(args):
    return ci.assess(*args)["payload"]


def test_complete_evidence_replay():
    args = bundle()
    report = ci.assess(*args)
    assert report["payload"]["required_success_evidence_observed"] is True
    assert report["payload"]["blockers"] == []
    assert all(report["payload"][k] is False for k in ci.AUTHORITY)
    assert ci.verify(report, report["sha256"], *args) == report


def test_failed_installed_receipt():
    result = assess(bundle(failed=True))
    assert result["blockers"] == ["installed_synthetic_stage_failure"]


@pytest.mark.parametrize("state", ["queued", "in_progress", "requested", "waiting", "pending"])
def test_pending_workflow(state):
    args = bundle()
    args[2].update(status=state, conclusion=None)
    args[3] = {"total_count": 0, "jobs": []}
    args[4] = {"total_count": 0, "artifacts": []}
    args[5] = None
    result = assess(args)
    assert len(result["jobs"]) == 7
    assert len(result["blockers"]) == 9
    assert not result["required_success_evidence_observed"]


@pytest.mark.parametrize("conclusion", [x for x in ci.CONCLUSIONS if x != "success"])
def test_workflow_terminal_non_success(conclusion):
    args = bundle()
    args[2]["conclusion"] = conclusion
    assert "workflow_success_not_observed" in assess(args)["blockers"]


@pytest.mark.parametrize("name", sorted(ci.REQUIRED_STEPS))
@pytest.mark.parametrize("change", ["missing", "skipped", "failed", "absent_step", "extra_failed_step", "queued"])
def test_each_required_job_fail_closed(name, change):
    args = bundle()
    rows = args[3]["jobs"]
    row = next(j for j in rows if j["name"] == name)
    if change == "missing":
        rows.remove(row)
        args[3]["total_count"] -= 1
    elif change == "absent_step":
        row["steps"].pop()
    elif change == "extra_failed_step":
        row["steps"].append({"number": 99, "name": "other", "status": "completed", "conclusion": "failure"})
    elif change == "queued":
        row.update(status="queued", conclusion=None)
    else:
        row["steps"][-1]["conclusion"] = "skipped" if change == "skipped" else "failure"
    result = assess(args)
    assert "required_job_success_not_observed:" + name in result["blockers"]


@pytest.mark.parametrize("change", ["attempt", "run", "sha", "duplicate_job", "duplicate_step", "pagination", "unknown_job"])
def test_job_integrity(change):
    args = bundle()
    rows = args[3]["jobs"]
    if change == "attempt":
        rows[0]["run_attempt"] = 1
    elif change == "run":
        rows[0]["run_id"] = 52
    elif change == "sha":
        rows[0]["head_sha"] = "5" * 40
    elif change == "duplicate_job":
        rows[1]["name"] = rows[0]["name"]
    elif change == "duplicate_step":
        rows[0]["steps"] += [dict(rows[0]["steps"][0], number=99)]
    elif change == "pagination":
        args[3]["total_count"] += 1
    else:
        rows[0]["name"] = "unknown"
    with pytest.raises(gate.GateError):
        assess(args)


@pytest.mark.parametrize("key,value", [
    ("id", 1), ("run_attempt", 1), ("workflow_id", 9), ("head_sha", "4" * 40),
    ("path", ".github/workflows/another.yml"), ("event", "push"),
    ("repository", {"id": 99, "full_name": "example/clinical"}), ("pull_requests", []),
])
def test_run_identity(key, value):
    args = bundle()
    args[2][key] = value
    with pytest.raises(gate.GateError):
        assess(args)


def test_archive_unavailable():
    args = bundle()
    args[5] = None
    assert assess(args)["blockers"] == ["installed_receipt_archive_not_supplied"]


@pytest.mark.parametrize("change", ["expired", "digest", "other_run", "other_head", "duplicate", "pagination"])
def test_artifact_metadata_refuses_mismatch(change):
    args = bundle()
    row = args[4]["artifacts"][0]
    if change == "expired":
        row["expired"] = True
    elif change == "digest":
        row["digest"] = "sha256:" + "f" * 64
    elif change == "other_run":
        row["workflow_run"]["id"] = 52
    elif change == "other_head":
        row["workflow_run"]["head_sha"] = "9" * 40
    elif change == "duplicate":
        args[4]["artifacts"].append(dict(row, id=86))
        args[4]["total_count"] += 1
    else:
        args[4]["total_count"] += 1
    with pytest.raises(gate.GateError):
        assess(args)


@pytest.mark.parametrize("change", ["extra_file", "missing_file", "unsafe_name", "wrong_manifest",
                                   "wrong_report", "wrong_checkout", "authority", "bad_json"])
def test_rehashed_archive_still_requires_exact_custody(change):
    args = bundle()
    report = receipt(args[0]["identity"])
    receipts = native_receipts(report)
    manifest = ci.make_manifest(args[0]["identity"], report, receipts)
    if change == "extra_file":
        docs = [("report.json", report), ("manifest.json", manifest), ("secret.json", {})]
    elif change == "missing_file":
        docs = [("report.json", report)]
    elif change == "unsafe_name":
        docs = [("../report.json", report), ("manifest.json", manifest)]
    else:
        if change == "wrong_manifest":
            manifest = gate.seal(ci.MANIFEST, dict(manifest["payload"], runner_job="test"))
        elif change == "wrong_report":
            report["sha256"] = "f" * 64
        elif change == "wrong_checkout":
            report = gate.seal(acceptance.SCHEMA, dict(report["payload"], source_commit="f" * 40))
        elif change == "authority":
            report = gate.seal(acceptance.SCHEMA, dict(report["payload"], clinical_validation=True))
        docs = [("report.json", report), ("manifest.json", manifest)]
    raw = archive(docs + receipt_members(receipts))
    if change == "bad_json":
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            z.writestr("report.json", '{"schema":1,"schema":2}')
            z.writestr("manifest.json", gate.canonical(manifest))
            for name, native in receipt_members(receipts):
                z.writestr(name, native)
        raw = data.getvalue()
    args[5] = raw
    args[4]["artifacts"][0]["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    with pytest.raises(gate.GateError):
        assess(args)


def test_plan_pin_and_resealed_report():
    args = bundle()
    report = ci.assess(*args)
    forged = gate.seal(ci.REPORT, dict(report["payload"], merge_authorized=True))
    with pytest.raises(gate.GateError):
        ci.verify(forged, forged["sha256"], *args)
    args[0]["identity"]["pr_number"] = 163
    with pytest.raises(gate.GateError):
        assess(args)


def test_real_local_git_checkout(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], stderr=subprocess.DEVNULL).decode().strip()
    git("init", "-b", "main")
    git("config", "user.email", "fixture@example.invalid")
    git("config", "user.name", "Fixture")
    git("commit", "--allow-empty", "-m", "root")
    git("checkout", "-b", "candidate")
    git("commit", "--allow-empty", "-m", "candidate")
    head = git("rev-parse", "HEAD")
    git("checkout", "main")
    git("commit", "--allow-empty", "-m", "base")
    base = git("rev-parse", "HEAD")
    git("merge", "--no-ff", "candidate", "-m", "synthetic merge")
    checkout = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    env = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_JOB": "wheel",
           "GITHUB_RUN_ID": "51", "GITHUB_RUN_ATTEMPT": "2", "GITHUB_REPOSITORY_ID": "13",
           "GITHUB_REPOSITORY": "example/clinical", "GITHUB_SHA": checkout}
    event = {"number": 162, "repository": {"id": 13, "full_name": "example/clinical"},
             "pull_request": {"number": 162, "head": {"sha": head},
                              "base": {"sha": base, "ref": "main", "repo": {"id": 13}}}}
    result = ci.capture_identity(tmp_path, env, event)
    assert result == dict(identity(), head_sha=head, base_sha=base, checkout_sha=checkout, checkout_tree_sha=tree)
    forged = copy.deepcopy(event)
    forged["pull_request"]["base"]["sha"] = head
    with pytest.raises(gate.GateError):
        ci.capture_identity(tmp_path, env, forged)
    with pytest.raises(gate.GateError):
        ci.capture_identity(tmp_path, dict(env, GITHUB_SHA=head), event)


def test_cli_pending_roundtrip(tmp_path):
    args = bundle()
    args[5] = None
    files = {}
    for key, doc in zip(("plan", "run", "jobs", "artifacts"), (args[0], args[2], args[3], args[4])):
        path = tmp_path / (key + ".json")
        gate.write_json(path, doc)
        files[key] = str(path)
    common = ["--plan", files["plan"], "--plan-sha256", args[1], "--run", files["run"],
              "--jobs", files["jobs"], "--artifacts", files["artifacts"]]
    report = tmp_path / "report.json"
    assert ci.main(["assess", *common, "--output", str(report)]) == 3
    saved = gate.read_json(report)
    assert saved["payload"]["blockers"] == ["installed_receipt_archive_not_supplied"]
    assert ci.main(["verify", *common, "--report", str(report), "--report-sha256", saved["sha256"],
                    "--output", str(tmp_path / "replay.json")]) == 3
    assert ci.main(["assess", *common, "--output", str(report)]) == 2


@pytest.mark.parametrize("stage", acceptance.STAGES)
@pytest.mark.parametrize("mutation", ["missing", "changed_bytes", "invalid_native", "swapped", "duplicate"])
def test_original_native_receipt_replay(stage, mutation):
    args = bundle()
    report = receipt(args[0]["identity"])
    receipts = native_receipts(report)
    manifest = ci.make_manifest(args[0]["identity"], report, receipts)
    extra = []
    if mutation == "missing":
        del receipts[stage]
    elif mutation == "changed_bytes":
        # Identical JSON semantics but not the original bytes.
        receipts[stage] += b"\n"
    elif mutation == "invalid_native":
        receipts[stage] = b"{}"
    elif mutation == "swapped":
        other = next(s for s in acceptance.STAGES if s != stage)
        receipts[stage] = receipts[other]
    else:
        extra = [("receipts/" + stage + ".json", receipts[stage])]
    raw = archive([("report.json", report), ("manifest.json", manifest)] + receipt_members(receipts) + extra)
    args[5] = raw
    args[4]["artifacts"][0]["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    with pytest.raises(gate.GateError):
        assess(args)


def test_failed_stage_cannot_retain_passing_receipt():
    args = bundle(failed=True)
    report = receipt(args[0]["identity"], failed=True)
    receipts = native_receipts(report)
    assert len(receipts) == len(acceptance.STAGES) - 1
    manifest = ci.make_manifest(args[0]["identity"], report, receipts)
    receipts[acceptance.STAGES[-1]] = gate.canonical(native_fixture(acceptance.STAGES[-1]))
    raw = archive([("report.json", report), ("manifest.json", manifest)] + receipt_members(receipts))
    args[5] = raw
    args[4]["artifacts"][0]["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    with pytest.raises(gate.GateError):
        assess(args)


def test_valid_receipt_directory_and_symlink_refusal(tmp_path):
    i = identity()
    report = receipt(i)
    receipts = native_receipts(report)
    directory = tmp_path / "receipts"
    directory.mkdir()
    for stage, raw in receipts.items():
        acceptance._retain_receipt(directory, stage, raw)
    assert ci.read_receipt_directory(directory, report, i) == receipts
    stage = acceptance.STAGES[0]
    target = directory / (stage + ".json")
    foreign = tmp_path / "foreign.json"
    foreign.write_bytes(target.read_bytes())
    target.unlink()
    target.symlink_to(foreign)
    with pytest.raises(gate.GateError):
        ci.read_receipt_directory(directory, report, i)


def test_extra_retained_file_rejected(tmp_path):
    i = identity()
    report = receipt(i)
    for stage, raw in native_receipts(report).items():
        acceptance._retain_receipt(tmp_path, stage, raw)
    (tmp_path / "unexpected.json").write_text("{}")
    with pytest.raises(gate.GateError):
        ci.read_receipt_directory(tmp_path, report, i)


def test_zip_symlink_refused():
    args = bundle()
    report = receipt(args[0]["identity"])
    receipts = native_receipts(report)
    manifest = ci.make_manifest(args[0]["identity"], report, receipts)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("manifest.json", gate.canonical(manifest))
        z.writestr("report.json", gate.canonical(report))
        for index, (name, raw) in enumerate(receipt_members(receipts)):
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = (0o120777 if index == 0 else 0o100600) << 16
            z.writestr(entry, raw)
    args[5] = out.getvalue()
    args[4]["artifacts"][0]["digest"] = "sha256:" + hashlib.sha256(args[5]).hexdigest()
    with pytest.raises(gate.GateError):
        assess(args)


def test_required_step_order_mismatch():
    args = bundle()
    wheel = next(j for j in args[3]["jobs"] if j["name"] == "wheel")
    wheel["steps"][0]["number"], wheel["steps"][1]["number"] = 2, 1
    with pytest.raises(gate.GateError):
        assess(args)


def test_completed_job_with_unfinished_optional_step_blocked():
    args = bundle()
    job = args[3]["jobs"][0]
    job["steps"].append({"number": 99, "name": "post-check", "status": "in_progress", "conclusion": None})
    assert "required_job_success_not_observed:" + job["name"] in assess(args)["blockers"]


def test_zip_nul_truncation_not_accepted():
    args = bundle()
    i = args[0]["identity"]
    report = receipt(i)
    receipts = native_receipts(report)
    raw = archive([("manifest.jsonXhidden", ci.make_manifest(i, report, receipts)),
                   ("report.json", report)] + receipt_members(receipts))
    # Python's ZipInfo.filename silently truncates a NUL in a raw ZIP name.
    # An otherwise valid, provider-rehashed archive must still be rejected.
    raw = raw.replace(b"manifest.jsonXhidden", b"manifest.json\x00hidden")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.infolist()[0].filename == "manifest.json"
        assert z.infolist()[0].orig_filename != z.infolist()[0].filename
    args[5] = raw
    args[4]["artifacts"][0]["digest"] = "sha256:" + hashlib.sha256(raw).hexdigest()
    with pytest.raises(gate.GateError):
        assess(args)


@pytest.mark.parametrize("kind", ["extra", "removed", "identical_replacement", "hardlink"])
def test_installed_receipt_directory_refuses_mutation_after_last_read(tmp_path, monkeypatch, kind):
    i = identity()
    report = receipt(i)
    receipts = native_receipts(report)
    root = tmp_path / "receipts"
    root.mkdir()
    for stage, raw in receipts.items():
        acceptance._retain_receipt(root, stage, raw)
    original = acceptance._read
    seen = []

    def interrupted(path):
        raw = original(path)
        seen.append(path)
        if len(seen) == len(receipts):
            victim = root / (acceptance.STAGES[0] + ".json")
            if kind == "extra":
                (root / "unexpected.json").write_bytes(b"{}")
            elif kind == "removed":
                victim.unlink()
            elif kind == "hardlink":
                import os
                os.link(victim, tmp_path / "alias")
            else:
                replacement = tmp_path / "replacement"
                replacement.write_bytes(victim.read_bytes())
                replacement.replace(victim)
        return raw

    monkeypatch.setattr(acceptance, "_read", interrupted)
    with pytest.raises(gate.GateError):
        ci.read_receipt_directory(root, report, i)
    assert len(seen) == len(receipts)
