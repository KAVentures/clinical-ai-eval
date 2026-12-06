"""Supplementary exact CI custody for the installed citation rehearsal."""
import copy
import hashlib
import io
import zipfile

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_citation_ci_evidence as citation
from tools import issue160_citation_wheel_acceptance as acceptance
from tools import issue160_integration_gate as gate
from tests_unit.test_issue160_ci_evidence import bundle, archive
from tests_unit.test_issue160_citation_wheel_acceptance import make_report


def fixture():
    original, _, run, jobs, artifacts, original_raw = bundle()
    identity = original["identity"]
    report = make_report()
    payload = dict(report["payload"], source_commit=identity["checkout_sha"],
                   version="0.22.1")
    report = gate.seal(acceptance.SCHEMA, payload)
    plan = {"schema": citation.PLAN, "ci_plan": original, "core_release_id": payload["release_id"],
            "signing_release_id": "b" * 64}
    wheel = next(row for row in jobs["jobs"] if row["name"] == "wheel")
    last = max(step["number"] for step in wheel["steps"])
    wheel["steps"].extend({"number": last + i, "name": name, "status": "completed", "conclusion": "success"}
                          for i, name in enumerate(citation.STEPS, 1))
    manifest = citation.make_manifest(identity, report)
    raw = archive([("manifest.json", manifest), ("report.json", report)])
    artifacts["artifacts"].append({
        "id": 86, "name": citation.artifact_name(identity), "expired": False,
        "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "workflow_run": {"id": identity["run_id"], "repository_id": identity["repository_id"],
                         "head_sha": identity["head_sha"]},
    })
    artifacts["total_count"] += 1
    return [plan, citation.pin_plan(plan), run, jobs, artifacts, original_raw, raw], report, manifest


def wheel(args):
    return next(row for row in args[3]["jobs"] if row["name"] == "wheel")


def artifact(args):
    return next(row for row in args[4]["artifacts"] if row["name"].startswith("issue160-citation-"))


def rearchive(args, docs):
    args[6] = archive(docs)
    artifact(args)["digest"] = "sha256:" + hashlib.sha256(args[6]).hexdigest()


def test_complete_supplementary_evidence_reproduces_without_changing_original_gate():
    args, report, manifest = fixture()
    result = citation.assess(*args)
    p = result["payload"]
    assert p["required_success_evidence_observed"]
    assert p["blockers"] == []
    assert p["citation_acceptance"]["report_sha256"] == report["sha256"]
    assert p["citation_acceptance"]["manifest_sha256"] == manifest["sha256"]
    assert p["citation_acceptance"]["scopes"] == report["payload"]["scopes"]
    assert p["original_ci_evidence"]["payload"]["required_success_evidence_observed"]
    assert p["original_ci_evidence_sha256"] == p["original_ci_evidence"]["sha256"]
    assert all(p[k] is False for k in citation.AUTHORITY)
    assert citation.verify(result, result["sha256"], *args) == result


def test_old_successful_ci_is_incomplete_for_new_citation_acceptance():
    args, _, _ = fixture()
    wheel(args)["steps"] = [s for s in wheel(args)["steps"] if s["name"] not in citation.STEPS]
    args[4]["artifacts"].remove(artifact(args))
    args[4]["total_count"] -= 1
    args[6] = None
    p = citation.assess(*args)["payload"]
    assert p["original_ci_evidence"]["payload"]["required_success_evidence_observed"]
    assert not p["required_success_evidence_observed"]
    assert set(p["blockers"]) == {"citation_receipt_artifact_not_observed", *(
        "citation_step_success_not_observed:" + name for name in citation.STEPS)}


@pytest.mark.parametrize("name", citation.STEPS)
@pytest.mark.parametrize("state", ["missing", "skipped", "failure", "in_progress"])
def test_each_citation_step_requires_success(name, state):
    args, _, _ = fixture()
    steps = wheel(args)["steps"]
    row = next(r for r in steps if r["name"] == name)
    if state == "missing":
        steps.remove(row)
    elif state == "in_progress":
        row.update(status="in_progress", conclusion=None)
    else:
        row["conclusion"] = state
    p = citation.assess(*args)["payload"]
    assert not p["required_success_evidence_observed"]
    assert "citation_step_success_not_observed:" + name in p["blockers"]


def test_citation_success_cannot_replace_original_installed_acceptance():
    args, _, _ = fixture()
    args[5] = None
    p = citation.assess(*args)["payload"]
    assert "installed_receipt_archive_not_supplied" in p["blockers"]
    assert p["citation_acceptance"]["all_synthetic_stages_passed"]
    assert not p["required_success_evidence_observed"]


@pytest.mark.parametrize("change", ["duplicate", "reordered", "before_original"])
def test_exact_step_identity_and_order(change):
    args, _, _ = fixture()
    rows = wheel(args)["steps"]
    one = next(row for row in rows if row["name"] == citation.STEPS[0])
    two = next(row for row in rows if row["name"] == citation.STEPS[1])
    if change == "duplicate":
        rows.append(dict(one, number=100))
    elif change == "reordered":
        one["number"], two["number"] = two["number"], one["number"]
    else:
        original = rows[0]
        one["number"], original["number"] = original["number"], one["number"]
    with pytest.raises(ValueError):
        citation.assess(*args)


def test_missing_citation_archive_is_explicit_blocker():
    args, _, _ = fixture()
    args[6] = None
    p = citation.assess(*args)["payload"]
    assert p["citation_acceptance"] is None
    assert "citation_receipt_archive_not_supplied" in p["blockers"]


def test_archive_without_matching_artifact_refused():
    args, _, _ = fixture()
    args[4]["artifacts"].remove(artifact(args))
    args[4]["total_count"] -= 1
    with pytest.raises(ValueError, match="no provider artifact"):
        citation.assess(*args)


@pytest.mark.parametrize("change", ["expired", "duplicate", "wrong_run", "wrong_head", "wrong_repository", "no_digest", "page"])
def test_artifact_identity_is_not_inferred_from_its_name(change):
    args, _, _ = fixture()
    row = artifact(args)
    if change == "expired":
        row["expired"] = True
    elif change == "duplicate":
        args[4]["artifacts"].append(dict(row, id=99))
        args[4]["total_count"] += 1
    elif change == "wrong_run":
        row["workflow_run"]["id"] += 1
    elif change == "wrong_head":
        row["workflow_run"]["head_sha"] = "f"*40
    elif change == "wrong_repository":
        row["workflow_run"]["repository_id"] += 1
    elif change == "no_digest":
        del row["digest"]
    else:
        args[4]["total_count"] += 1
    with pytest.raises(ValueError):
        citation.assess(*args)


@pytest.mark.parametrize("change", ["extra", "missing", "traversal", "duplicate", "manifest", "report", "authority", "source", "release"])
def test_rehashed_archive_still_requires_exact_citation_custody(change):
    args, report, manifest = fixture()
    if change == "extra":
        docs = [("manifest.json", manifest), ("report.json", report), ("extra.json", {})]
    elif change == "missing":
        docs = [("manifest.json", manifest)]
    elif change == "traversal":
        docs = [("manifest.json", manifest), ("../report.json", report)]
    elif change == "duplicate":
        with pytest.warns(UserWarning):
            rearchive(args, [("manifest.json", manifest), ("manifest.json", manifest)])
        with pytest.raises(ValueError):
            citation.assess(*args)
        return
    else:
        if change == "manifest":
            manifest = gate.seal(citation.MANIFEST, dict(manifest["payload"], runner_job="test"))
        elif change == "report":
            report["sha256"] = "f"*64
        elif change == "authority":
            report = gate.seal(acceptance.SCHEMA, dict(report["payload"], clinical_validation=True))
        elif change == "source":
            report = gate.seal(acceptance.SCHEMA, dict(report["payload"], source_commit="f"*40))
        elif change == "release":
            report = gate.seal(acceptance.SCHEMA, dict(report["payload"], release_id="f"*64))
            manifest = citation.make_manifest(args[0]["ci_plan"]["identity"], report)
        docs = [("manifest.json", manifest), ("report.json", report)]
    rearchive(args, docs)
    with pytest.raises(ValueError):
        citation.assess(*args)


def test_provider_archive_digest_must_match():
    args, _, _ = fixture()
    artifact(args)["digest"] = "sha256:" + "f"*64
    with pytest.raises(ValueError, match="archive digest differs"):
        citation.assess(*args)


def test_duplicate_json_keys_refused():
    args, _, manifest = fixture()
    rearchive(args, [("manifest.json", manifest), ("report.json", b'{"a":1,"a":2}')])
    with pytest.raises(ValueError):
        citation.assess(*args)


def test_symlink_archive_member_refused():
    args, report, manifest = fixture()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("manifest.json", gate.canonical(manifest))
        entry = zipfile.ZipInfo("report.json")
        entry.create_system = 3
        entry.external_attr = (0o120777 << 16)
        z.writestr(entry, gate.canonical(report))
    args[6] = buffer.getvalue()
    artifact(args)["digest"] = "sha256:" + hashlib.sha256(args[6]).hexdigest()
    with pytest.raises(ValueError):
        citation.assess(*args)


def test_archive_read_is_bounded_and_refuses_symlink(tmp_path, monkeypatch):
    path = tmp_path / "artifact.zip"
    path.write_bytes(b"fixture")
    assert citation.archive_bytes(path) == b"fixture"
    link = tmp_path / "link.zip"
    link.symlink_to(path)
    with pytest.raises(gate.GateError):
        citation.archive_bytes(link)
    monkeypatch.setattr(citation, "MAX_ARCHIVE", 4)
    with pytest.raises(ValueError):
        citation.archive_bytes(path)


@pytest.mark.parametrize("key", citation.AUTHORITY)
def test_resealed_citation_observation_cannot_promote_authority(key):
    args, _, _ = fixture()
    result = citation.assess(*args)
    forged = gate.seal(citation.REPORT, dict(result["payload"], **{key: True}))
    with pytest.raises(ValueError, match="unestablished authority"):
        citation.verify(forged, forged["sha256"], *args)


def test_resealed_observation_does_not_replace_replay():
    args, _, _ = fixture()
    result = citation.assess(*args)
    forged = gate.seal(citation.REPORT, dict(result["payload"], citation_steps=[]))
    with pytest.raises(ValueError, match="does not reproduce"):
        citation.verify(forged, forged["sha256"], *args)


def test_independent_plan_pin_binds_core_release_and_original_ci_plan():
    args, _, _ = fixture()
    args[0]["core_release_id"] = "f"*64
    with pytest.raises(ValueError, match="plan pin differs"):
        citation.assess(*args)


def test_cli_assess_and_verify_exact_synthetic_artifacts(tmp_path, capsys):
    args, _, _ = fixture()
    flags = []
    for key, value in zip(("plan", "run", "jobs", "artifacts"), (args[0], args[2], args[3], args[4])):
        path = tmp_path / (key + ".json")
        gate.write_json(path, value)
        flags += ["--" + key, str(path)]
    for key, raw in zip(("original-archive", "citation-archive"), args[5:]):
        path = tmp_path / (key + ".zip")
        path.write_bytes(raw)
        flags += ["--" + key, str(path)]
    flags += ["--plan-sha256", args[1]]
    out = tmp_path / "assessment.json"
    assert citation.main(["assess", *flags, "--output", str(out)]) == 0
    report = gate.read_json(out)
    assert report == citation.assess(*args)
    verified = tmp_path / "verified.json"
    assert citation.main(["verify", *flags, "--report", str(out), "--report-sha256", report["sha256"],
                          "--output", str(verified)]) == 0
    assert gate.read_json(verified) == report
    assert str(tmp_path) not in capsys.readouterr().out


def test_capture_uses_canonical_runner_identity_without_external_api(tmp_path, monkeypatch):
    args, report, manifest = fixture()
    event = tmp_path / "event.json"
    gate.write_json(event, {})
    report_file = tmp_path / "report.json"
    gate.write_json(report_file, report)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setattr(ci, "capture_identity", lambda *a: args[0]["ci_plan"]["identity"])
    out = tmp_path / "manifest.json"
    assert citation.main(["capture", "--report", str(report_file), "--output", str(out)]) == 0
    assert gate.read_json(out) == manifest


def test_capture_refuses_mismatched_checkout(tmp_path, monkeypatch):
    args, report, _ = fixture()
    event = tmp_path / "event.json"
    gate.write_json(event, {})
    report_file = tmp_path / "report.json"
    gate.write_json(report_file, report)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setattr(ci, "capture_identity", lambda *a: dict(args[0]["ci_plan"]["identity"], checkout_sha="f"*40))
    out = tmp_path / "manifest.json"
    assert citation.main(["capture", "--report", str(report_file), "--output", str(out)]) == 2
    assert not out.exists()


def test_original_archive_must_bind_independently_pinned_signing_release():
    args, report, _ = fixture()
    # Core and signing intentionally have distinct release IDs. An
    # otherwise valid newly pinned plan cannot substitute signing scope.
    args[0]["signing_release_id"] = "c"*64
    args[1] = citation.pin_plan(args[0])
    with pytest.raises(ValueError, match="original installed signing release pin differs"):
        citation.assess(*args)


def test_same_release_id_cannot_hide_different_installed_version():
    args, report, _ = fixture()
    changed = gate.seal(acceptance.SCHEMA, dict(report["payload"], version="99.0"))
    manifest = citation.make_manifest(args[0]["ci_plan"]["identity"], changed)
    rearchive(args, [("manifest.json", manifest), ("report.json", changed)])
    with pytest.raises(ValueError, match="installed versions differ"):
        citation.assess(*args)


def test_original_release_pin_checked_even_without_citation_artifact_bytes():
    args, _, _ = fixture()
    args[0]["signing_release_id"] = "c"*64
    args[1] = citation.pin_plan(args[0])
    args[6] = None
    with pytest.raises(ValueError, match="original installed signing release pin differs"):
        citation.assess(*args)


def test_original_and_citation_acceptance_require_distinct_approved_release_profiles():
    args, report, _ = fixture()
    result = citation.assess(*args)["payload"]
    assert result["core_release_id"] == report["payload"]["release_id"]
    assert result["signing_release_id"] == "b"*64
    assert result["original_ci_evidence"]["payload"]["installed"]["release_id"] == result["signing_release_id"]
    assert result["citation_acceptance"]["release_id"] == result["core_release_id"]
    assert result["core_release_id"] != result["signing_release_id"]
    args[0]["signing_release_id"] = args[0]["core_release_id"]
    with pytest.raises(ValueError, match="distinct approved"):
        citation.pin_plan(args[0])
