"""Independent selected-byte replay: synthetic Git, wheels and CI evidence.

The fixture application is never imported. These are software checks, not
clinical qualification, independent runner attestation or external CI tests.
"""
import copy
import hashlib
import shutil
import sys

import pytest

from tools import issue160_ci_evidence as ci
from tools import issue160_integration_gate as gate
from tools import issue160_independent_replay as replay
from tools import issue160_release_evidence as combined
from tools import issue160_payload_receipts as receipts
from tools import issue160_release_payload as app
from tools import issue160_dependency_payload as dep
from tools import offline_release as release
from tests_unit.test_issue160_release_payload import DIST, wheel
from tests_unit.test_issue160_dependency_payload import make_wheel
from tests_unit.test_issue160_release_payload_integration import (
    git, put, source_repository, unpack_known_fixture,
)
from tests_unit.test_issue160_ci_evidence import archive, receipt, native_receipts, receipt_members
from tests_unit.test_issue160_payload_receipts import reports, pack, SOURCE, RELEASES


def test_exact_projection_and_receipt_reproduction(reports):
    p = replay.reconcile(reports, copy.deepcopy(reports), {"checkout_sha": SOURCE}, RELEASES)
    assert p["all_receipts_exactly_reproduced"] is True
    assert p["all_selected_projections_reproduced"] is True
    assert p["blockers"] == []
    assert len(p["receipt_comparisons"]) == 4
    assert all(r["state"] == "exact_receipt_reproduced" for r in p["receipt_comparisons"])


@pytest.mark.parametrize("mask", range(16))
def test_missing_historical_receipts_are_not_promoted(reports, mask):
    old = {n: reports[n] for i, n in enumerate(receipts.REPORT_NAMES) if mask & (1 << i)}
    p = replay.reconcile(old, reports, {"checkout_sha": SOURCE}, RELEASES)
    assert p["all_selected_projections_reproduced"] is (mask == 15)
    assert sum(r["state"] == "historical_receipt_missing" for r in p["receipt_comparisons"]) == 4 - len(old)


@pytest.mark.parametrize("name", receipts.REPORT_NAMES)
def test_missing_local_receipt_is_invalid(reports, name):
    current = dict(reports)
    current.pop(name)
    with pytest.raises(ValueError):
        replay.reconcile(reports, current, {"checkout_sha": SOURCE}, RELEASES)


def _profile_receipts(directory, repo, source, pin, installed, profile):
    return {profile + "-application.json": app.capture(repo, directory, pin, source, installed),
            profile + "-dependencies.json": dep.capture(directory, pin, installed)}


@pytest.fixture
def actual(tmp_path):
    repo = tmp_path / "source"
    source_repository(repo)
    git(repo, "checkout", "-b", "candidate")
    put(repo, "docs/candidate.txt", b"candidate")
    put(repo, "tests_unit/test_fixture.py", b"def test_fixture(): pass\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "candidate")
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "main")
    put(repo, "docs/base.txt", b"base")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "merge", "--no-ff", "candidate", "-m", "synthetic merge")
    source = git(repo, "rev-parse", "HEAD")
    identity = {"repository": "example/clinical", "repository_id": 13, "pr_number": 162,
                "head_sha": head, "base_sha": base, "checkout_sha": source,
                "checkout_tree_sha": git(repo, "rev-parse", "HEAD^{tree}"), "run_id": 51, "run_attempt": 2}
    # The replay must not require HEAD to still point at the pinned merge.
    git(repo, "checkout", "candidate")
    profiles, releases, old_reports, sites = {}, {}, {}, {}
    common_wheel = tmp_path / "clinical_ai_eval-0.22.1-py3-none-any.whl"
    wheel(common_wheel)
    for profile in receipts.PROFILES:
        bundle = tmp_path / (profile + "-bundle")
        bundle.mkdir()
        shutil.copyfile(common_wheel, bundle / common_wheel.name)
        make_wheel(bundle, "fixture_dependency", {"fixture_dependency/core.so": b"fixture native bytes"})
        if profile == "signing":
            make_wheel(bundle, "cryptography", {"cryptography/__init__.py": b"# fixture only"})
        pin = release.prepare(bundle, "0.22.1", source)["release_id"]
        installed = tmp_path / (profile + "-installed")
        import os
        env = installed / "venv"
        site = env / ("Lib" if os.name == "nt" else "lib/python%d.%d" % sys.version_info[:2]) / "site-packages"
        site.mkdir(parents=True)
        unpack_known_fixture(bundle, site)
        profiles[profile] = {"bundle": bundle, "installed": installed}
        sites[profile] = site
        releases[profile] = pin
        old_reports.update(_profile_receipts(bundle, repo, source, pin, installed, profile))
    ci_plan = {"schema": ci.PLAN, "identity": identity, "workflow_id": 23}
    plan = combined.freeze(ci_plan, ci.pin_plan(ci_plan), releases)
    run = {"id": 51, "run_attempt": 2, "workflow_id": 23, "head_sha": head,
           "repository": {"id": 13, "full_name": "example/clinical"}, "path": ci.WORKFLOW,
           "event": "pull_request", "status": "completed", "conclusion": "success",
           "pull_requests": [{"number": 162, "head": {"sha": head},
                              "base": {"sha": base, "ref": "main", "repo": {"id": 13}}}]}
    rows = []
    for i, (name, steps) in enumerate(ci.REQUIRED_STEPS.items(), 1):
        if name == "wheel":
            steps = tuple(steps) + combined.STEPS
        rows.append({"id": i, "name": name, "run_id": 51, "run_attempt": 2, "head_sha": head,
                     "status": "completed", "conclusion": "success",
                     "steps": [{"number": j, "name": step, "status": "completed", "conclusion": "success"}
                               for j, step in enumerate(steps, 1)]})
    jobs = {"total_count": len(rows), "jobs": rows}
    native = receipt(identity)
    native = gate.seal(native["schema"], dict(native["payload"], release_id=releases["signing"]))
    native_docs = native_receipts(native)
    installed_archive = archive([("manifest.json", ci.make_manifest(identity, native, native_docs)),
                                 ("report.json", native)] + receipt_members(native_docs))
    payload_archive = pack(old_reports.items())
    def asset(number, name, raw):
        return {"id": number, "name": name, "expired": False,
                "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
                "workflow_run": {"id": 51, "repository_id": 13, "head_sha": head}}
    artifacts = {"total_count": 2, "artifacts": [
        asset(85, ci.artifact_name(identity), installed_archive),
        asset(86, combined.artifact_name(identity), payload_archive)]}
    args = (plan, plan["sha256"], run, jobs, artifacts, installed_archive, payload_archive)
    historical = combined.assess(*args)
    return {"args": (repo, profiles, historical, historical["sha256"], *args),
            "repo": repo, "profiles": profiles, "sites": sites, "identity": identity}


def test_native_independent_replay_and_no_authority(actual):
    report = replay.capture(*actual["args"])
    p = report["payload"]
    assert p["required_local_and_historical_evidence_observed"] is True
    assert p["comparison"]["all_receipts_exactly_reproduced"] is True
    assert p["local_merge"]["commit"] == actual["identity"]["checkout_sha"]
    assert p["local_merge"]["tree"] == actual["identity"]["checkout_tree_sha"]
    assert git(actual["repo"], "rev-parse", "HEAD") == actual["identity"]["head_sha"]
    assert all(p[k] is False for k in replay.FLAGS)
    assert replay.verify(report, report["sha256"], *actual["args"]) == report
    assert str(actual["repo"]) not in gate.canonical(report).decode()


@pytest.mark.parametrize("profile", receipts.PROFILES)
@pytest.mark.parametrize("mutation", ["stable_change", "stable_missing", "unexpected_file", "record_missing", "startup_hook"])
def test_adverse_local_change_is_visible(actual, profile, mutation):
    site = actual["sites"][profile]
    if mutation == "stable_change":
        put(site, "caeval/analysis.py", b"altered fixture")
    elif mutation == "stable_missing":
        (site / "fixture_dependency/core.so").unlink()
    elif mutation == "unexpected_file":
        put(site, "caeval/extra.py", b"unexpected")
    elif mutation == "record_missing":
        (site / DIST / "RECORD").unlink()
    else:
        put(site, "unexpected.pth", b"fixture startup hook")
    p = replay.capture(*actual["args"])["payload"]
    assert p["required_local_and_historical_evidence_observed"] is False
    assert any(r["state"] == "selected_projection_diverged" for r in p["comparison"]["receipt_comparisons"]
               if r["profile"] == profile)
    assert all(p[k] is False for k in replay.FLAGS)


@pytest.mark.parametrize("profile", receipts.PROFILES)
def test_unverified_metadata_roster_change_is_not_exact_replay(actual, profile):
    site = actual["sites"][profile]
    put(site, "caeval/__pycache__/new.cpython-312.pyc", b"not examined")
    p = replay.capture(*actual["args"])["payload"]
    assert p["required_local_and_historical_evidence_observed"] is True
    assert p["comparison"]["all_receipts_exactly_reproduced"] is False
    assert p["comparison"]["all_selected_projections_reproduced"] is True
    assert all(r["state"] == "stable_projection_reproduced" for r in p["comparison"]["receipt_comparisons"]
               if r["profile"] == profile)
    assert p["installed_runtime_integrity_verified"] is False


def test_unverified_file_content_change_not_a_runtime_integrity_result(actual):
    site = actual["sites"]["core"]
    put(site, "caeval/__pycache__/analysis.cpython-312.pyc", b"different bytes not examined")
    p = replay.capture(*actual["args"])["payload"]
    assert p["comparison"]["all_receipts_exactly_reproduced"] is True
    assert p["installed_runtime_integrity_verified"] is False


@pytest.mark.parametrize("field", ["checkout_sha", "checkout_tree_sha", "head_sha", "base_sha"])
def test_local_merge_scope_mismatch(actual, field):
    forged = dict(actual["identity"], **{field: "f" * 40})
    with pytest.raises(ValueError):
        replay.local_merge_identity(actual["repo"], forged)


def test_roots_and_report_pin_refused(actual):
    profiles = copy.deepcopy(actual["profiles"])
    profiles["signing"]["installed"] = profiles["core"]["installed"]
    with pytest.raises(ValueError):
        replay.local_roots(actual["repo"], profiles)
    nested = profiles["core"]["bundle"] / "nested"
    nested.mkdir()
    try:
        profiles["signing"]["installed"] = nested
        with pytest.raises(ValueError):
            replay.local_roots(actual["repo"], profiles)
    finally:
        nested.rmdir()
    report = replay.capture(*actual["args"])
    forged = gate.seal(replay.SCHEMA, dict(report["payload"], clinical_validation=True))
    with pytest.raises(ValueError):
        replay.verify(forged, forged["sha256"], *actual["args"])
    put(actual["sites"]["core"], "caeval/analysis.py", b"changed")
    with pytest.raises(ValueError):
        replay.verify(report, report["sha256"], *actual["args"])
