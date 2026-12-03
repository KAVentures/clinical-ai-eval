"""Replay both release payload tools using real Git objects and approved synthetic wheels.

The fixture application contains an exception on import. The tools must inspect
bytes without executing the fixture, using the existing release and source gates.
"""
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from tools import issue160_dependency_payload as dep
from tools import issue160_integration_gate as gate
from tools import issue160_release_payload as app
from tools import offline_release as release
from tests_unit.test_issue160_release_payload import APP, DIST, META, wheel
from tests_unit.test_issue160_dependency_payload import make_wheel


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], stderr=subprocess.DEVNULL
    ).decode("ascii").strip()


def put(root, path, raw):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)


def source_repository(root):
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.email", "fixture@example.invalid")
    git(root, "config", "user.name", "Fixture")
    for path, raw in APP.items():
        put(root, path.removeprefix("caeval/_data/"), raw)
    # Private qualification material must not become an expected wheel file.
    put(root, "casepacks/patient/private_qualification/fixture.json", b"private synthetic fixture")
    git(root, "add", ".")
    git(root, "commit", "-m", "exact synthetic application source")
    return git(root, "rev-parse", "HEAD")


def unpack_known_fixture(bundle, site):
    """Only extracts our own generated fixture archives; not a runtime tool."""
    for path in sorted(bundle.glob("*.whl")):
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                assert not name.startswith("/") and ".." not in name.split("/")
                raw = archive.read(name)
                put(site, name, b"installer-generated RECORD" if name.endswith("/RECORD") else raw)
    put(site, DIST + "/INSTALLER", b"pip\n")
    put(site, DIST + "/direct_url.json", b'{"url":"private-fixture-location"}')
    put(site, "caeval/__pycache__/analysis.cpython-312.pyc", b"unverified fixture bytecode")


@pytest.fixture
def prepared(tmp_path):
    repo = tmp_path / "source"
    source = source_repository(repo)
    bundle = tmp_path / "approved"
    bundle.mkdir()
    wheel(bundle / "clinical_ai_eval-0.22.1-py3-none-any.whl")
    make_wheel(bundle, "fixture_dependency", {"fixture_dependency/core.so": b"synthetic native bytes"})
    pin = release.prepare(bundle, "0.22.1", source)["release_id"]
    installed = tmp_path / "installed"
    env = installed / "venv"
    import os
    site = env / ("Lib" if os.name == "nt" else "lib/python%d.%d" % sys.version_info[:2]) / "site-packages"
    site.mkdir(parents=True)
    unpack_known_fixture(bundle, site)
    return repo, bundle, pin, source, installed, site


def test_native_capture_and_independently_pinned_replay(prepared):
    repo, bundle, pin, source, installed, _ = prepared
    a = app.capture(repo, bundle, pin, source, installed)
    d = dep.capture(bundle, pin, installed)
    assert a["payload"]["source_payload_matches"] is True
    assert a["payload"]["installed_stable_payload_matches"] is True
    assert d["payload"]["approved_stable_site_payload_matches"] is True
    assert a["payload"]["release_id"] == d["payload"]["release_id"] == pin
    assert a["payload"]["source_commit"] == d["payload"]["source_commit"] == source
    row = next(r for r in d["payload"]["distributions"] if r["distribution"] == "clinical-ai-eval")
    assert a["payload"]["wheel_sha256"] == row["wheel_sha256"]
    assert a["payload"]["unverified_bytecode_count"] == 1
    assert d["payload"]["unverified_bytecode_count"] == 1
    assert "private-fixture-location" not in gate.canonical(a).decode()
    assert "private synthetic fixture" not in gate.canonical(d).decode()
    assert app.verify(a, a["sha256"], repo, bundle, pin, source, installed) == a
    assert dep.verify(d, d["sha256"], bundle, pin, installed) == d


def test_bundle_only_keeps_installed_comparison_unavailable(prepared):
    repo, bundle, pin, source, _, _ = prepared
    a = app.capture(repo, bundle, pin, source)
    d = dep.capture(bundle, pin)
    assert a["payload"]["installed_rows"] is None
    assert a["payload"]["installed_stable_payload_matches"] is None
    assert d["payload"]["installed_rows"] is None
    assert d["payload"]["installed_roots"] is None
    assert d["payload"]["approved_stable_site_payload_matches"] is None


@pytest.mark.parametrize("kind", ["application", "dependency"])
def test_changed_installation_refuses_previous_exact_report(prepared, kind):
    repo, bundle, pin, source, installed, site = prepared
    if kind == "application":
        old = app.capture(repo, bundle, pin, source, installed)
        put(site, "caeval/analysis.py", b"modified")
        current = app.capture(repo, bundle, pin, source, installed)
        assert current["payload"]["installed_stable_payload_matches"] is False
        with pytest.raises(app.PayloadError):
            app.verify(old, old["sha256"], repo, bundle, pin, source, installed)
    else:
        old = dep.capture(bundle, pin, installed)
        put(site, "fixture_dependency/core.so", b"modified")
        current = dep.capture(bundle, pin, installed)
        assert current["payload"]["approved_stable_site_payload_matches"] is False
        with pytest.raises(dep.DependencyError):
            dep.verify(old, old["sha256"], bundle, pin, installed)


def test_declared_new_source_commit_does_not_make_old_wheel_match(prepared):
    repo, bundle, _, _, installed, _ = prepared
    put(repo, "caeval/analysis.py", b"new source generation")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "changed source")
    next_commit = git(repo, "rev-parse", "HEAD")
    (bundle / release.MANIFEST).unlink()
    new_pin = release.prepare(bundle, "0.22.1", next_commit)["release_id"]
    report = app.capture(repo, bundle, new_pin, next_commit, installed)
    assert report["payload"]["source_payload_matches"] is False
    assert report["payload"]["installed_stable_payload_matches"] is True
    assert any(r["path"] == "caeval/analysis.py" and r["state"] == "changed_wheel_file"
               for r in report["payload"]["source_rows"])


@pytest.mark.parametrize("field", ["clinical_validation", "merge_authorized", "deployment_authorized"])
def test_resealed_overclaiming_report_does_not_replay(prepared, field):
    repo, bundle, pin, source, installed, _ = prepared
    a = app.capture(repo, bundle, pin, source, installed)
    forged = gate.seal(app.SCHEMA, dict(a["payload"], **{field: True}))
    with pytest.raises(app.PayloadError):
        app.verify(forged, forged["sha256"], repo, bundle, pin, source, installed)
    d = dep.capture(bundle, pin, installed)
    forged = gate.seal(dep.SCHEMA, dict(d["payload"], **{field: True}))
    with pytest.raises(dep.DependencyError):
        dep.verify(forged, forged["sha256"], bundle, pin, installed)


def test_pin_and_commit_identity_refused(prepared):
    repo, bundle, pin, source, installed, _ = prepared
    with pytest.raises(release.ReleaseError):
        app.capture(repo, bundle, "0" * 64, source, installed)
    with pytest.raises(app.PayloadError):
        app.capture(repo, bundle, pin, "0" * 40, installed)
    with pytest.raises(release.ReleaseError):
        dep.capture(bundle, "0" * 64, installed)


def test_cli_exact_reports_exclusive_and_read_only(prepared, tmp_path):
    repo, bundle, pin, source, installed, site = prepared
    before = git(repo, "status", "--porcelain")
    original_manifest = (bundle / release.MANIFEST).read_bytes()
    base = ["--bundle", str(bundle), "--approve-release", pin, "--installed", str(installed)]
    source_args = ["--repository", str(repo), "--source-commit", source, *base]
    for tool, args, kind in ((app, source_args, "application"), (dep, base, "dependency")):
        out = tmp_path / (kind + ".json")
        assert tool.main([*args, "--output", str(out)]) == 0
        saved = gate.read_json(out)
        replay = tmp_path / (kind + "-replay.json")
        assert tool.main([*args, "--output", str(replay), "--verify-report", str(out),
                          "--report-sha256", saved["sha256"]]) == 0
        assert out.read_bytes() == replay.read_bytes()
        assert tool.main([*args, "--output", str(out)]) == 2
        assert tool.main([*args, "--output", str(bundle / "unsafe.json")]) == 2
        assert not (bundle / "unsafe.json").exists()
        assert tool.main([*args, "--output", str(installed / "unsafe.json")]) == 2
        assert not (installed / "unsafe.json").exists()
        assert tool.main([*args, "--output", str(tmp_path / "bad.json"), "--verify-report", str(out)]) == 2
    assert app.main([*source_args, "--output", str(repo / "unsafe.json")]) == 2
    assert git(repo, "status", "--porcelain") == before
    assert (bundle / release.MANIFEST).read_bytes() == original_manifest
    assert not (site / "caeval/__pycache__/analysis.cpython-312.pyc").read_bytes() == b"modified"
    put(site, "caeval/analysis.py", b"changed")
    assert app.main([*source_args, "--output", str(tmp_path / "bad-application.json")]) == 3
    assert dep.main([*base, "--output", str(tmp_path / "bad-dependency.json")]) == 3


def test_missing_installation_is_unavailable_not_success(prepared, tmp_path):
    repo, bundle, pin, source, _, _ = prepared
    absent = tmp_path / "not-installed"
    base = ["--bundle", str(bundle), "--approve-release", pin, "--installed", str(absent),
            "--output", str(tmp_path / "unavailable.json")]
    assert dep.main(base) == 2
    assert app.main(["--repository", str(repo), "--source-commit", source, *base]) == 2
    assert not (tmp_path / "unavailable.json").exists()
